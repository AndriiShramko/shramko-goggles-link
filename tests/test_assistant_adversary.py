"""Adversary of lane 171-assistant (13.12.2026), after PR #342: two holes of the rule "DJI Assistant 2 is never ended
by force, and nothing reaches the goggles while it runs". Fakes only: no USB device, no process list of this PC, no
goggles-bridge engine (a stand-in engine drives the real run_bridge in its simulated mode).

- the Goggles 2 / Integra path checks for Assistant once (bridge_path); the engine's reconnect then reopens the goggles
  and sends the identity request and the stream again, while the Goggles 3 path checks at every round;
- DJI Assistant 2's own program with a window that does not show (IsWindowVisible) counts as "no window left", and
  the second yes ends it with TerminateProcess: close, then kill.
"""
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))
sys.path.insert(0, str(ROOT / 'eyepiece-pc'))
sys.path.insert(0, str(ROOT))

import bridge_goggles2 as bridge  # noqa: E402
import duml  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402
import winpnp  # noqa: E402

FLAG = '--experimental-bridge'
ASSISTANT = [(4321, 'DJI Assistant 2.exe', 'C:/Program Files (x86)/DJI Product/DJI Assistant 2/DJI Assistant 2.exe')]


def dev():
    return dict(bus_name='e3t', instance_id='USB\\VID_2CA3&PID_0020\\SIM', port='Port_#0003.Hub_#0002', code=None,
                verdict='not_zv902', layout={4: 'ff/43/01'}, nodes=[{'id': 'SIM-MI04', 'mi': 4}])


def reply(text, seq):
    body = bytes([0x3C, 0x2A, seq & 0xFF, seq >> 8, 0xC0, 0x00, 0xFF, 0x00]) + text
    return bytes(duml.frame(body))


class Link:
    """A fake inner transport: records writes, answers each identity request with ZV901 (Integra: no consent)."""

    def __init__(self):
        self.writes, self.pending, self.closed = [], [], False

    def write(self, data):
        data = bytes(data)
        self.writes.append(data)
        if data[9:11] == b'\x00\xff':
            self.pending.append(reply(b'E3T ZV901 AC', data[6] | data[7] << 8))

    def read(self, timeout_ms=100):
        return self.pending.pop(0) if self.pending else b''

    def close(self):
        self.closed = True


class UsbError(Exception):
    """Stands for goggles_bridge.usb_transport.UsbTransportError (the engine retries it)."""


def test_a_bridge_reconnect_opens_nothing_once_assistant_runs(monkeypatch, tmp_path):
    """The Goggles 3 path asks winpnp at the top of every reach_service_mode round ("it may have been opened after
    the start, to update the goggles"). The bridge path asks once, before run_bridge; every reconnect of the engine
    (a replug, a power cycle) then opens the goggles again and sends the identity request, heartbeats, simulator mode
    and video, with DJI Assistant 2 running. A reconnect after Assistant was opened must open nothing."""
    import device_profiles
    running = []
    monkeypatch.setattr(winpnp, 'dji_assistant_processes', lambda: list(running))
    monkeypatch.setattr(winpnp, 'dji_devices', lambda *a: [dev()])
    monkeypatch.setattr(winpnp, 'close_dji_assistant', lambda *a, **k: pytest.fail('nothing is closed on this path'))
    monkeypatch.setattr(sl, 'say', lambda text='': None)
    monkeypatch.setattr(sl, 'log_only', lambda text: None)
    monkeypatch.setattr(sl, 'environment_report', lambda: '')
    monkeypatch.setattr(bridge, 'wait_for_device', lambda *a, **k: dev())
    monkeypatch.setattr(device_profiles, 'dispatch', lambda code, verdict, experimental=False: 'bridge')
    monkeypatch.setitem(sys.modules, 'eyepiece_pc', types.SimpleNamespace(find_ffmpeg=lambda: 'C:/ff/ffmpeg.exe'))
    links, seen = [], {}

    def open_link(dll):
        links.append(Link())
        return links[-1]

    class Engine:
        """The upstream engine as far as this test needs it: a session, the goggles drop, it reconnects."""

        def __init__(self, settings, log_path, stop_event=None, **kw):
            self.open = kw['transport_factory']

        def run(self):
            self.open('x.dll')                     # the first open of the session: no Assistant
            running.extend(ASSISTANT)              # the person opens Assistant to update these goggles
            try:
                self.open('x.dll')                 # the engine's reconnect after a replug
            except Exception as e:  # noqa: BLE001 - a refusal is the expected answer
                seen['refused'] = e
    up = types.SimpleNamespace(root=Path('.'), usb=types.SimpleNamespace(UsbTransportError=UsbError),
                               session=types.SimpleNamespace(SessionError=type('SE', (Exception,), {})))
    up.engine = types.SimpleNamespace(
        BridgeEngine=Engine,
        BridgeSettings=lambda dll, ffmpeg, **kw: types.SimpleNamespace(windows=True, fps=60, bitrate_mbps=16,
                                                                       capture='gfxcapture', encoder='nvenc'),
        encoder_command=lambda s: ['ffmpeg', '-c:v', 'h264_nvenc', '-bf', '0', '-bufsize', '100000'])
    real_run = bridge.run_bridge

    def run_bridge(d, argv, say, log_only, **kw):       # bridge_path's own arguments, plus the simulated upstream
        kw.update(log_dir=tmp_path, up=up, transport=open_link, console_close=lambda on_close: (lambda: None))
        return real_run(d, argv, say, log_only, **kw)
    monkeypatch.setattr(bridge, 'run_bridge', run_bridge)
    try:
        sl.bridge_path([FLAG])
    except sl.Fatal:
        pass                                            # stopping the run is an answer too
    assert len(links) >= 1 and links[0].writes, 'the first open did not happen: the rig is broken'
    assert len(links) == 1, 'the reconnect opened the goggles and sent the identity request while DJI Assistant 2 ran'


class Clock:
    def __init__(self):
        self.t = 0.0

    def monotonic(self):
        return self.t

    def sleep(self, s):
        self.t += s


@pytest.fixture
def hidden_window(monkeypatch):
    """DJI Assistant 2's own program runs, its window does not show (in the tray, or hidden by its close handler
    while an update finishes): _windows_of() lists only visible windows."""
    ended = []
    monkeypatch.setattr(winpnp, 'time', Clock())
    monkeypatch.setattr(winpnp, 'dji_assistant_processes', lambda: list(ASSISTANT))
    monkeypatch.setattr(winpnp, '_windows_of', lambda pids: [])
    monkeypatch.setattr(winpnp, '_post_wm_close', lambda pids: 0)
    monkeypatch.setattr(winpnp, '_terminate', lambda pid: ended.append(pid) or True)
    monkeypatch.setattr(sl, 'say', lambda text='': None)
    monkeypatch.setattr(sl, 'log_only', lambda text: None)
    return ended


def test_two_yeses_at_the_console_never_end_assistants_own_program(hidden_window):
    with pytest.raises(sl.AssistantOpen):
        sl.assistant_gate(lambda question: True)       # yes to "Close it?", yes to "End it?"
    assert hidden_window == [], 'DJI Assistant 2.exe was ended with TerminateProcess (close, then kill)'


def test_two_yeses_in_the_window_never_end_assistants_own_program(hidden_window):
    from gui import home
    api = home.HomeApi(types.SimpleNamespace(busy=lambda: False), types.SimpleNamespace(last={}, emit=lambda *a: None))
    api.close_assistant(False)
    api.close_assistant(True)
    assert hidden_window == [], 'DJI Assistant 2.exe was ended with TerminateProcess (close, then kill)'


# Round 3 (14.12.2026, M3): main() skipped the DJI Assistant 2 gate whenever '--selfcheck' was in argv, but the N3 modes
# and --restore-usb are dispatched BEFORE --selfcheck and check_argv accepts the pair, so `--selfcheck
# --experimental-n3-adb` opened the N3's DUML port and switched its USB gadget while Assistant ran, no question.
# Copied from intake 1314/test_assistant_selfcheck_modes.py (the adversary's failing test).

class SelfcheckPC:
    def __init__(self, monkeypatch):
        self.procs = [(21, 'DJI Assistant 2.exe', 'C:/DJI Assistant 2/DJI Assistant 2.exe')]
        self.events = []
        monkeypatch.setattr(winpnp, 'dji_assistant_processes', lambda: list(self.procs))
        monkeypatch.setattr(winpnp, 'close_dji_assistant',
                            lambda *a, **k: self.events.append(('close', a, k)) or 'window')
        monkeypatch.setattr(winpnp, '_terminate', lambda pid: self.events.append(('terminate', pid)) or True)
        monkeypatch.setattr(winpnp, 'is_admin', lambda: False)


@pytest.fixture
def selfcheck_rig(monkeypatch):
    pc = SelfcheckPC(monkeypatch)
    ran = []
    for name in ('say', 'log_only', 'start_log', 'show_start_notice', 'feedback_start', 'environment_report',
                 'update_check_at_start', 'display_check_at_start', 'sim_cap_leftover'):
        monkeypatch.setattr(sl, name, lambda *a, **k: '')
    monkeypatch.setattr(sl, 'cli_console', lambda: sl.CONSOLE.update(state='had', stdout=False))
    monkeypatch.setattr(sl, '_stdin_is_console', lambda: False)      # nobody to ask: a gate that runs refuses
    monkeypatch.setattr(sl, 'take_instance_guard', lambda argv: object())
    monkeypatch.setattr(sl, 'take_analog_lock', lambda: ran.append('analog lock'))

    def mode(name):
        return lambda *a, **k: ran.append(name) or 0
    for name in ('n3_report_mode', 'n3_check_mode', 'n3_adb_mode', 'n3_sweep_mode', 'n3_stream_mode',
                 'restore_usb', 'selfcheck'):
        monkeypatch.setattr(sl, name, mode(name))
    return pc, ran


@pytest.mark.parametrize('flag', [sl.N3_ADB_FLAG, sl.N3_SWEEP_FLAG, sl.N3_STREAM_FLAG, sl.N3_CHECK_FLAG,
                                  sl.N3_REPORT_FLAG, '--restore-usb'])
def test_selfcheck_next_to_a_goggles_mode_does_not_skip_the_assistant_gate(selfcheck_rig, flag):
    pc, ran = selfcheck_rig
    argv = ['--cli', '--selfcheck', flag]
    assert sl.check_argv(argv) is None              # the pair is accepted: it reaches main()'s dispatch
    with pytest.raises(sl.AssistantOpen):           # the gate runs, nobody to ask: refused
        sl.main(argv)
    contact = [r for r in ran if r not in ('selfcheck', 'analog lock')]
    assert contact == [], f'{flag} ran while DJI Assistant 2 runs, no question asked: {contact}'
    assert pc.events == []                          # and nothing was closed or ended


def test_selfcheck_alone_still_runs_while_assistant_runs(selfcheck_rig):
    """The fix must not block the read-only selfcheck (it opens no link while Assistant runs)."""
    pc, ran = selfcheck_rig
    with pytest.raises(SystemExit):
        sl.main(['--cli', '--selfcheck'])
    assert ran == ['selfcheck'] and pc.events == []


# ---- adversary round 4 (14.12.2026), lead decision A2 ---------------------------------------------------------------
# "End it?" is offered only when neither DJI Assistant 2.exe nor DJIBrowser.exe runs and DJIService.exe is the only DJI
# program left. close_dji_assistant decides that from dji_assistant_processes(), which keeps a DJIBrowser.exe or
# DJIServiceCore.exe only when its folder says "assistant" (or cannot be read): one that runs from another DJI folder
# is not seen, DJIService.exe looks alone and is ended after two yeses while a program that can show the Assistant
# window still runs. Fixed in step 17 (names over every process of the PC, any folder): the xfail(strict=True)
# markers are removed.
# The twins without the marker hold what already works. Fakes only: no process of this PC is listed or ended.

R4_REAL_ASSISTANT_PROCESSES = winpnp.dji_assistant_processes   # the real check, before conftest's fake replaces it
R4_DJI = 'C:\\Program Files (x86)\\DJI Product\\'
R4_SERVICE = ('DJIService.exe', R4_DJI + 'DJI Assistant 2 For FPV\\DJIService\\DJIService.exe')
R4_BROWSER_INSIDE = ('DJIBrowser.exe', R4_DJI + 'DJI Assistant 2 For FPV\\DJIBrowser\\DJIBrowser.exe')
R4_BROWSER_ELSEWHERE = ('DJIBrowser.exe', R4_DJI + 'DJIBrowser\\DJIBrowser.exe')
R4_CORE_ELSEWHERE = ('DJIServiceCore.exe', R4_DJI + 'Common\\DJIServiceCore.exe')
R4_A2_PATH = ('adversary r4: close_dji_assistant decides "DJIService alone" on the path-filtered list; a DJIBrowser.exe '
              'or DJIServiceCore.exe outside an "assistant" folder is not seen (lead decision A2)')


class R4PC:
    """The programs of one PC under the real dji_assistant_processes and close_dji_assistant. No window shows (the
    Assistant window hidden in the tray, or by its own close handler while an update finishes)."""

    def __init__(self, monkeypatch):
        self.procs, self.ended = {}, []
        monkeypatch.setattr(winpnp, 'dji_assistant_processes', R4_REAL_ASSISTANT_PROCESSES)
        monkeypatch.setattr(winpnp, '_processes',
                            lambda fail_closed=False: [(pid, name) for pid, (name, _path) in self.procs.items()])
        monkeypatch.setattr(winpnp, '_process_path', lambda pid: self.procs[pid][1] if pid in self.procs else '')
        monkeypatch.setattr(winpnp, '_windows_of', lambda pids: [], raising=False)
        monkeypatch.setattr(winpnp, '_post_wm_close', lambda pids: 0)
        monkeypatch.setattr(winpnp, '_terminate', self.terminate)
        monkeypatch.setattr(winpnp, 'time', Clock())
        monkeypatch.setattr(sl, 'log_only', lambda text: None)

    def terminate(self, pid):
        self.ended.append(self.procs[pid][0])
        del self.procs[pid]
        return True


def r4_answers(*replies):
    asked, left = [], list(replies)

    def ask(question):
        asked.append(question)
        return left.pop(0)
    ask.asked = asked
    return ask


@pytest.fixture
def r4_pc(monkeypatch):
    return R4PC(monkeypatch)


@pytest.mark.parametrize('other', [R4_BROWSER_ELSEWHERE, R4_CORE_ELSEWHERE], ids=['browser', 'service_core'])
def test_djiservice_is_not_ended_while_another_dji_program_runs_outside_an_assistant_folder(r4_pc, other):
    r4_pc.procs.update({11: other, 12: R4_SERVICE})
    assert winpnp.close_dji_assistant() in ('window', 'kept')
    assert winpnp.close_dji_assistant(end_background=True) in ('window', 'kept')
    assert r4_pc.ended == [] and set(r4_pc.procs) == {11, 12}


def test_two_yeses_at_the_console_never_end_djiservice_next_to_a_djibrowser_elsewhere(r4_pc):
    r4_pc.procs.update({11: R4_BROWSER_ELSEWHERE, 12: R4_SERVICE})
    ask = r4_answers(True, True)
    with pytest.raises(sl.AssistantOpen):
        sl.assistant_gate(ask)
    assert len(ask.asked) == 1                                    # "End it?" is never asked
    assert r4_pc.ended == [] and set(r4_pc.procs) == {11, 12}


def test_djiservice_is_not_ended_next_to_a_djibrowser_inside_the_assistant_folder(r4_pc):
    r4_pc.procs.update({11: R4_BROWSER_INSIDE, 12: R4_SERVICE})
    assert winpnp.close_dji_assistant() == 'window'
    assert winpnp.close_dji_assistant(end_background=True) == 'window'
    assert r4_pc.ended == [] and set(r4_pc.procs) == {11, 12}


def test_djiservice_alone_is_ended_only_after_the_second_yes(r4_pc):
    r4_pc.procs.update({12: R4_SERVICE})
    ask = r4_answers(True, True)
    sl.assistant_gate(ask)
    assert len(ask.asked) == 2 and r4_pc.ended == ['DJIService.exe'] and r4_pc.procs == {}


@pytest.mark.parametrize('other', [R4_BROWSER_ELSEWHERE, R4_CORE_ELSEWHERE], ids=['browser', 'service_core'])
def test_two_clicks_in_the_window_never_end_djiservice_next_to_another_dji_program_elsewhere(r4_pc, other):
    from gui import home
    r4_pc.procs.update({11: other, 12: R4_SERVICE})
    api = home.HomeApi(types.SimpleNamespace(busy=lambda: False), types.SimpleNamespace(last={}, emit=lambda *a: None))
    first, second = api.close_assistant(False), api.close_assistant(True)
    for r in (first, second):                                     # the window's "End it" dialog is never offered
        assert not r['ok'] and r['error']['code'] in ('assistant_window', 'assistant_kept')
    assert r4_pc.ended == [] and set(r4_pc.procs) == {11, 12}


# ---- lead decision A5 (14.12.2026, wave 2f) --------------------------------------------------------------------------
# The start gate (dji_assistant_processes and every caller of it) also refuses while DJI Assistant 2.exe or
# DJIBrowser.exe runs from ANY folder, by name (a false positive only refuses a start). Before A5 a DJIBrowser.exe
# outside an "assistant" folder was not seen: the goggles were opened while it could show the Assistant window. The
# refusal names the program's file name, never its folder. Fakes only: no process of this PC is listed or ended.

A5_MAIN_ELSEWHERE = ('DJI Assistant 2.exe', 'D:\\Portable\\DJI Assistant 2 For FPV\\DJI Assistant 2.exe')


def a5_names_the_file_not_the_folder(text, program):
    return program[0] in text and program[1] not in text and '\\' not in text and 'Portable' not in text


@pytest.mark.parametrize('program', [R4_BROWSER_ELSEWHERE, A5_MAIN_ELSEWHERE], ids=['browser', 'main'])
def test_the_console_gate_refuses_a_window_program_from_any_folder_and_names_its_file(r4_pc, monkeypatch, program):
    r4_pc.procs[7] = program
    assert [p[:2] for p in winpnp.dji_assistant_processes()] == [(7, program[0])]
    said = []
    monkeypatch.setattr(sl, 'say', lambda text='': said.append(text))
    for name in ('keys_stop', 'set_phase', 'feedback_end', '_run_end'):
        monkeypatch.setattr(sl, name, lambda *a, **k: None)
    ask = r4_answers(False)
    monkeypatch.setattr(sl, 'main', lambda: sl.assistant_gate(ask))
    assert sl.run() == sl.ASSISTANT_OPEN_RC                       # before A5: no refusal for a DJIBrowser.exe elsewhere
    assert len(ask.asked) == 1 and r4_pc.ended == [] and set(r4_pc.procs) == {7}
    shown = '\n'.join(said)
    assert sl.ASSISTANT_OPEN_TEXT in shown and a5_names_the_file_not_the_folder(shown, program)
    with pytest.raises(sl.AssistantOpen) as e:                    # nobody to ask: the same refusal, the same names
        sl.assistant_gate(None)
    assert str(e.value) == sl.ASSISTANT_OPEN_TEXT and e.value.programs == (program[0],)


def test_the_window_and_the_bridge_refuse_a_djibrowser_from_any_folder(r4_pc):
    from gui import stream
    r4_pc.procs[7] = R4_BROWSER_ELSEWHERE

    class Core:
        def launcher(self):
            return sl
    started = []
    session = stream.Session(Core(), emit=lambda n, p: started.append(n))
    r = session.run_session('picture', [])
    assert r['ok'] is False and r['error']['code'] == 'assistant_open' and 'firmware' in r['error']['text']
    assert a5_names_the_file_not_the_folder(r['error']['text'], R4_BROWSER_ELSEWHERE)
    assert not session.busy() and started == []
    dev = dict(bus_name='e3t', instance_id='USB\\VID_2CA3&PID_0020\\SIM', port='Port_#0003.Hub_#0002', code=None,
               verdict='not_zv902', layout={4: 'ff/43/01'}, nodes=[{'id': 'SIM-MI04', 'mi': 4}])
    up = types.SimpleNamespace(usb=types.SimpleNamespace(UsbTransportError=OSError))
    factory = bridge.transport_factory(up, 'e3t', 'Port_#0003.Hub_#0002', None, pnp=lambda *a: [dev],
                                       open_inner=lambda dll: pytest.fail('opened'))
    with pytest.raises(bridge.AssistantRefused):
        factory('x.dll')
    assert r4_pc.ended == []


def test_a_djiservicecore_elsewhere_alone_still_does_not_stop_a_start(r4_pc):
    """A5 names DJI Assistant 2.exe and DJIBrowser.exe only: DJIServiceCore.exe of another folder stays as before."""
    r4_pc.procs[7] = R4_CORE_ELSEWHERE
    assert winpnp.dji_assistant_processes() == [] and sl.assistant_gate(None) is None
