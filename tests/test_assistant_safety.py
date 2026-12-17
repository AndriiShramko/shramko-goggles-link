"""DJI Assistant 2 also updates the goggles' firmware.

13.12.2026: a headless `--cli --scan-report` run found it open, asked it to close, waited 5 s and ended it in the
middle of an update. These tests hold the rule: nothing is closed without the person's yes, a program of Assistant
that has a window is never ended, and while Assistant runs nothing reaches the goggles. All of it runs on fakes: no
process of this PC is listed, closed or ended, and no USB is opened."""
import ast
import builtins
import types
from pathlib import Path

import pytest

import shramko_goggles_link as app

ROOT = Path(__file__).resolve().parent.parent


class Clock:
    """winpnp's `time`: a wait ends at once."""

    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, s):
        self.now += s


class PC:
    """The processes of one PC. `window` = a window that shows; `obeys` = that window goes away when its close button
    is pressed (DJI Assistant 2 in an update does not)."""

    def __init__(self, monkeypatch):
        import winpnp
        self.procs, self.events = {}, []
        monkeypatch.setattr(winpnp, 'time', Clock())
        monkeypatch.setattr(winpnp, 'dji_assistant_processes', self.listing)
        monkeypatch.setattr(winpnp, '_windows_of', self.windows_of, raising=False)
        monkeypatch.setattr(winpnp, '_post_wm_close', self.close_button)
        monkeypatch.setattr(winpnp, '_terminate', self.terminate)

    def add(self, pid, name, window=False, obeys=True):
        self.procs[pid] = dict(name=name, window=window, obeys=obeys)

    def listing(self):
        return [(pid, p['name'], 'C:/DJI Assistant 2/' + p['name']) for pid, p in self.procs.items()]

    def windows_of(self, pids):
        return [pid for pid in pids if self.procs.get(pid, {}).get('window')]

    def close_button(self, pids):
        with_window = self.windows_of(pids)
        if with_window:
            self.events.append(('close button', tuple(with_window)))
        for pid in with_window:
            if self.procs[pid]['obeys']:
                del self.procs[pid]
        return len(with_window)

    def terminate(self, pid):
        self.events.append(('terminate', pid))
        self.procs.pop(pid, None)
        return True

    def ended(self):
        return [e for e in self.events if e[0] == 'terminate']


@pytest.fixture
def pc(monkeypatch):
    monkeypatch.setattr(app, 'say', lambda text='': None)
    monkeypatch.setattr(app, 'log_only', lambda text: None)
    return PC(monkeypatch)


def updating(pc):
    """As on 13.12: a window that stays open when asked to close, and the program behind it."""
    pc.add(11, 'DJIBrowser.exe', window=True, obeys=False)
    pc.add(12, 'DJIService.exe')


def answers(*replies):
    asked, left = [], list(replies)

    def ask(question):
        asked.append(question)
        return left.pop(0)
    ask.asked = asked
    return ask


# ---- winpnp: what "close" may do ------------------------------------------------------------------------------------

def test_a_window_that_stays_is_never_ended(pc):
    import winpnp
    updating(pc)
    assert winpnp.close_dji_assistant() == 'window'
    assert winpnp.close_dji_assistant(end_background=True) == 'window'       # not even with the second yes
    assert pc.ended() == [] and set(pc.procs) == {11, 12}


def test_a_program_without_a_window_is_ended_only_on_the_second_call(pc):
    import winpnp
    pc.add(11, 'DJIBrowser.exe', window=True)
    pc.add(12, 'DJIService.exe')
    assert winpnp.close_dji_assistant() == 'background'
    assert pc.ended() == []
    assert winpnp.close_dji_assistant(end_background=True) == 'closed'
    assert pc.ended() == [('terminate', 12)]


def test_a_window_that_closes_needs_nothing_more(pc):
    import winpnp
    pc.add(11, 'DJI Assistant 2.exe', window=True)
    assert winpnp.close_dji_assistant() == 'closed'
    assert pc.events == [('close button', (11,))]


# ---- the launcher's question ----------------------------------------------------------------------------------------

def test_no_assistant_no_question(pc):
    ask = answers()
    app.assistant_gate(ask)
    assert ask.asked == [] and pc.events == []


def test_with_nobody_to_ask_nothing_is_closed(pc):
    updating(pc)
    with pytest.raises(app.AssistantOpen) as e:
        app.assistant_gate(None)
    assert 'firmware' in str(e.value) and 'close DJI Assistant 2' in str(e.value)
    assert pc.events == []


def test_no_is_no(pc):
    pc.add(11, 'DJI Assistant 2.exe', window=True)
    ask = answers(False)
    with pytest.raises(app.AssistantOpen):
        app.assistant_gate(ask)
    assert len(ask.asked) == 1 and 'firmware' in ask.asked[0] and '[y/N]' in ask.asked[0]
    assert pc.events == []


def test_yes_presses_the_close_button(pc):
    pc.add(11, 'DJI Assistant 2.exe', window=True)
    app.assistant_gate(answers(True))
    assert pc.events == [('close button', (11,))] and pc.procs == {}


def test_yes_never_forces_a_window_that_stays(pc):
    updating(pc)
    ask = answers(True)
    with pytest.raises(app.AssistantOpen) as e:
        app.assistant_gate(ask)
    assert 'was not forced to close' in str(e.value)
    assert len(ask.asked) == 1 and pc.ended() == []


@pytest.mark.parametrize('second', [False, True])
def test_a_program_left_without_a_window_needs_its_own_yes(pc, second):
    pc.add(11, 'DJIBrowser.exe', window=True)
    pc.add(12, 'DJIService.exe')
    ask = answers(True, second)
    if second:
        app.assistant_gate(ask)
        assert pc.ended() == [('terminate', 12)]
    else:
        with pytest.raises(app.AssistantOpen):
            app.assistant_gate(ask)
        assert pc.ended() == []
    assert len(ask.asked) == 2 and 'firmware' in ask.asked[1]


# ---- review 13.12 minors: the console's last line is true once no window is left ------------------------------------

def test_no_to_end_it_does_not_send_the_person_to_a_window(pc):
    pc.add(11, 'DJIBrowser.exe', window=True)
    pc.add(12, 'DJIService.exe')
    ask = answers(True, False)
    with pytest.raises(app.AssistantOpen) as e:
        app.assistant_gate(ask)
    text = str(e.value)
    assert 'no window left' in text and 'Nothing was ended' in text and 'does not touch the goggles' in text
    assert 'Look at its window' not in text
    assert len(ask.asked) == 2 and pc.ended() == [] and set(pc.procs) == {12}


def test_a_background_program_windows_does_not_let_end_is_said_so(pc, monkeypatch):
    import winpnp
    pc.add(11, 'DJIBrowser.exe', window=True)
    pc.add(12, 'DJIService.exe')              # runs elevated: TerminateProcess is refused
    tried = []
    monkeypatch.setattr(winpnp, '_terminate', lambda pid: tried.append(pid) and False)
    ask = answers(True, True)
    with pytest.raises(app.AssistantOpen) as e:
        app.assistant_gate(ask)
    text = str(e.value)
    assert tried == [12] and set(pc.procs) == {12}
    assert 'did not let this program end it' in text and 'Restart the PC' in text
    assert 'does not touch the goggles' in text
    assert 'was not forced to close' not in text and 'Look at its window' not in text


# ---- who is "a person at the console"-------------------------------------------------------------------------------

@pytest.mark.parametrize('typed, yes', [('y', True), (' YES ', True), ('n', False), ('', False), ('close', False)])
def test_only_y_or_yes_is_yes(monkeypatch, typed, yes):
    monkeypatch.setattr(app, '_stdin_is_console', lambda: True)
    monkeypatch.setattr(app, 'log_only', lambda text: None)
    monkeypatch.setitem(app.CONSOLE, 'state', 'allocated')
    monkeypatch.setitem(app.CONSOLE, 'stdout', True)
    monkeypatch.setattr(builtins, 'input', lambda prompt='': typed)
    assert app.console_person()('Close? [y/N] ') is yes


def test_a_closed_input_is_no(monkeypatch):
    def eof(prompt=''):
        raise EOFError
    monkeypatch.setattr(app, '_stdin_is_console', lambda: True)
    monkeypatch.setitem(app.CONSOLE, 'state', 'allocated')
    monkeypatch.setitem(app.CONSOLE, 'stdout', True)
    monkeypatch.setattr(builtins, 'input', eof)
    assert app.console_person()('Close? [y/N] ') is False


@pytest.mark.parametrize('stdin, shown', [(False, True), (True, False), (False, False)])
def test_redirected_input_or_output_is_nobody(monkeypatch, stdin, shown):
    # the analog launchers: `ShramkoGogglesLink-Setup.exe --cli --scan-report ... > goggles_link.txt`
    monkeypatch.setattr(app, '_stdin_is_console', lambda: stdin)
    monkeypatch.setitem(app.CONSOLE, 'state', 'allocated')
    monkeypatch.setitem(app.CONSOLE, 'stdout', shown)
    assert app.console_person() is None


# ---- the launcher: the run of 13.12 ---------------------------------------------------------------------------------

class Stop(KeyboardInterrupt):
    """Ends a run that went further than it should have."""


@pytest.fixture
def goggles(monkeypatch, pc):
    """Stock goggles on USB whose link is busy while Assistant runs. `touched` = every contact with them."""
    import goggles_usb
    import winpnp
    touched = []
    node = dict(id='SIM', mi=None, problem=0, service='usbccgp')

    class Link:
        adb_mode, driver, iface_summary = False, 'simulated', ['4 ff/43/01']

        def detect(self):
            touched.append('detect')
            if not pc.procs or len(touched) > 6:
                raise Stop
            raise goggles_usb.UsbBusy('claim_interface: the requested resource is in use')

    def opened():
        touched.append('open')
        return Link()

    def find():
        touched.append('adb')
        return False
    monkeypatch.setattr(goggles_usb.Goggles, 'open', staticmethod(opened))
    monkeypatch.setattr(winpnp, 'list_goggles', lambda *a: [node])
    monkeypatch.setattr(winpnp, 'mode', lambda nodes: 'stock')
    monkeypatch.setattr(app.time, 'sleep', lambda s: None)
    return types.SimpleNamespace(touched=touched, adb=types.SimpleNamespace(find_goggles=find, kill_server=lambda: None))


def test_the_headless_scan_report_of_13_12_ends_nothing_and_sends_nothing(monkeypatch, pc, goggles):
    import deploy_goggles3 as deploy
    said = []
    updating(pc)
    monkeypatch.setattr(app.sys, 'argv', ['setup.exe', '--cli', '--scan-report', '--no-update-check'])
    monkeypatch.setattr(app, 'say', lambda text='': said.append(text))
    for name in ('start_log', 'show_start_notice', 'feedback_start', 'environment_report', '_stop_bundled_adb',
                 'keys_stop', 'update_check_at_start'):
        monkeypatch.setattr(app, name, lambda *a, **k: '')
    monkeypatch.setattr(app, 'cli_console', lambda: app.CONSOLE.update(state='had', stdout=False))
    monkeypatch.setattr(app, '_stdin_is_console', lambda: False)
    monkeypatch.setattr(app, 'take_instance_guard', lambda argv: object())
    monkeypatch.setattr(deploy, 'find_adb', lambda: 'adb')
    monkeypatch.setattr(deploy, 'Adb', lambda path: goggles.adb)
    monkeypatch.setattr(deploy, 'scan_report', lambda *a, **k: goggles.touched.append('scan'))
    monkeypatch.setitem(app.LOG, 'path', None)
    monkeypatch.setitem(app.FB, 'state', None)
    code = app.run()
    assert pc.ended() == [] and pc.events == []          # before the fix: DJIService ended, the window "closed"
    assert goggles.touched == []
    assert code == app.ASSISTANT_OPEN_RC == 4
    assert any('firmware' in line for line in said)


def test_a_busy_link_never_closes_anything(monkeypatch, pc, goggles):
    updating(pc)
    with pytest.raises(app.Fatal):                       # AssistantOpen is a Fatal
        app.reach_service_mode(goggles.adb)
    assert pc.ended() == [] and goggles.touched == []


def test_assistant_opened_while_waiting_stops_before_the_next_contact(monkeypatch, pc, goggles):
    import winpnp
    seen = []

    def list_goggles(*a):
        seen.append(1)
        if len(seen) == 1:
            updating(pc)                                 # opened while the program waits for the goggles
            return []
        return [dict(id='SIM', mi=None, problem=0, service='usbccgp')]
    monkeypatch.setattr(winpnp, 'list_goggles', list_goggles)
    monkeypatch.setattr(winpnp, 'mode', lambda nodes: 'stock' if nodes else 'absent')
    monkeypatch.setattr(app, 'AbsentWait', lambda *a, **k: types.SimpleNamespace(tick=lambda: None))
    with pytest.raises(app.AssistantOpen):
        app.reach_service_mode(goggles.adb)
    assert len(seen) == 1 and 'open' not in goggles.touched and 'detect' not in goggles.touched
    assert pc.events == []


# ---- the window -----------------------------------------------------------------------------------------------------

def test_the_window_starts_no_session_while_assistant_runs(pc):
    from gui import stream
    updating(pc)
    started = []

    class Core:
        def launcher(self):
            return app
    session = stream.Session(Core(), emit=lambda n, p: started.append(n))
    for kind in ('picture', 'web360', 'play360', 'bridge', 'uninstall', 'restore_usb', 'n3_report'):
        r = session.run_session(kind, [])
        assert r['ok'] is False and r['error']['code'] == 'assistant_open' and 'firmware' in r['error']['text']
    assert not session.busy() and started == [] and pc.events == []


def window_home(busy=False):
    from gui import home
    session = types.SimpleNamespace(busy=lambda: busy)
    return home.HomeApi(session, types.SimpleNamespace(last={}, emit=lambda *a: None))


def code(r):
    return r['error']['code'] if not r['ok'] else 'ok'


def test_the_windows_yes_never_forces_a_window_that_stays(pc):
    updating(pc)
    api = window_home()
    assert code(api.close_assistant(False)) == 'assistant_window'
    assert code(api.close_assistant(True)) == 'assistant_window'
    assert pc.ended() == []


def test_the_windows_second_yes_must_be_a_true(pc):
    pc.add(12, 'DJIService.exe')
    api = window_home()
    assert code(api.close_assistant(False)) == 'assistant_background'
    assert code(api.close_assistant('yes')) == 'assistant_background'
    assert pc.ended() == []
    assert code(api.close_assistant(True)) == 'ok'
    assert pc.ended() == [('terminate', 12)]


# ---- adversary 13.12: DJI Assistant 2's own program whose window does not show (tray, or hidden by its own close
# handler while an update finishes); _windows_of() lists only windows that show. Close, then kill, is never allowed.

def hidden_assistant(pc):
    pc.add(11, 'DJI Assistant 2.exe', window=False)
    pc.add(12, 'DJIService.exe')


def test_assistants_own_program_with_a_hidden_window_is_never_ended(pc):
    import winpnp
    hidden_assistant(pc)
    assert winpnp.close_dji_assistant() == 'window'
    assert winpnp.close_dji_assistant(end_background=True) == 'window'
    assert pc.ended() == [] and set(pc.procs) == {11, 12}     # not its background program either: it may be updating


def test_two_yeses_at_the_console_never_end_assistants_own_program(pc):
    hidden_assistant(pc)
    ask = answers(True, True)
    with pytest.raises(app.AssistantOpen) as e:
        app.assistant_gate(ask)
    assert 'was not forced to close' in str(e.value)
    assert pc.ended() == [] and set(pc.procs) == {11, 12}
    assert len(ask.asked) == 1                                   # "End it?" is never asked while it runs


def test_two_yeses_in_the_window_never_end_assistants_own_program(pc):
    hidden_assistant(pc)
    api = window_home()
    assert code(api.close_assistant(False)) == 'assistant_window'
    assert code(api.close_assistant(True)) == 'assistant_window'
    assert pc.ended() == [] and set(pc.procs) == {11, 12}


def test_nothing_is_closed_while_a_session_runs(pc):
    updating(pc)
    assert code(window_home(busy=True).close_assistant(False)) == 'busy'
    assert pc.events == []


def test_closing_needs_a_click_of_its_own():
    from gui import host
    assert 'home.close_assistant' in host.START_METHODS      # a replayed POST never closes anything


def test_the_window_says_the_launchers_words():
    from gui import texts
    assert texts.ASSISTANT_OPEN_TEXT == app.ASSISTANT_OPEN_TEXT
    assert texts.ASSISTANT_STAYS_TEXT == app.ASSISTANT_STAYS_TEXT


# ---- no other way to it ---------------------------------------------------------------------------------------------

def test_only_the_two_questions_close_and_only_winpnp_ends():
    callers = {}
    files = [ROOT / 'shramko_goggles_link.py', *(ROOT / 'orchestrator').glob('*.py'), *(ROOT / 'gui').glob('*.py'),
             *(ROOT / 'eyepiece-pc').glob('**/*.py')]
    for path in files:
        for fn in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if not isinstance(fn, ast.FunctionDef):
                continue
            for n in ast.walk(fn):
                if isinstance(n, ast.Call):
                    name = getattr(n.func, 'attr', getattr(n.func, 'id', ''))
                    if name in ('close_dji_assistant', '_terminate', '_post_wm_close'):
                        callers.setdefault(name, set()).add('%s:%s' % (path.name, fn.name))
    assert callers['close_dji_assistant'] == {'shramko_goggles_link.py:assistant_gate', 'home.py:close_assistant'}
    assert callers['_terminate'] == {'winpnp.py:close_dji_assistant'}
    assert callers['_post_wm_close'] == {'winpnp.py:close_dji_assistant'}


# ---- lead decision A1 (14.12): a process list that cannot be read is handled as "DJI Assistant 2 runs" ---------------

import winpnp as _winpnp  # noqa: E402 - the real check, before conftest's fake replaces it for each test

REAL_ASSISTANT_PROCESSES = _winpnp.dji_assistant_processes
UNKNOWN = 'Could not check whether DJI Assistant 2 is running. Close it if it is open, then start again.'


def kernel32(monkeypatch, *plan):
    """Windows as winpnp's process list sees it: each CreateToolhelp32Snapshot takes the next item of `plan`: None =
    Windows gives no snapshot, a list of (pid, exe) = a snapshot of those programs, ended by Windows' "no more"
    (ERROR_NO_MORE_FILES, 18); dict(rows=[...], error=N) = a walk of those programs that then fails with error N. The
    real check runs on it; no program of this PC is read."""
    import ctypes
    import winpnp
    left, rows, tries, error = list(plan), [], [], [0]

    def snapshot(flags, pid):
        tries.append(flags)
        item = left.pop(0) if left else None
        if item is None:
            return winpnp.INVALID_HANDLE
        cut = isinstance(item, dict)
        rows[:] = list(item['rows'] if cut else item)
        error[0] = item['error'] if cut else 18
        return 1000 + len(tries)

    def walk(handle, ref):
        if not rows:
            return False
        ref._obj.th32ProcessID, ref._obj.szExeFile = rows.pop(0)
        return True
    k32 = types.SimpleNamespace(CreateToolhelp32Snapshot=snapshot, Process32FirstW=walk, Process32NextW=walk,
                                CloseHandle=lambda h: True, OpenProcess=lambda *a: 0,
                                QueryFullProcessImageNameW=lambda *a: False)
    monkeypatch.setattr(ctypes, 'WinDLL', lambda name, use_last_error=False: k32, raising=False)
    monkeypatch.setattr(ctypes, 'get_last_error', lambda: error[0], raising=False)
    monkeypatch.setattr(winpnp, 'dji_assistant_processes', REAL_ASSISTANT_PROCESSES)
    return tries


def test_a_process_list_that_cannot_be_read_is_read_once_more_then_unknown(pc, monkeypatch):
    import winpnp
    tries = kernel32(monkeypatch, None, None)
    with pytest.raises(Exception) as e:            # before A1: [] ("nothing runs"), and the goggles were opened
        winpnp.dji_assistant_processes()
    assert type(e.value) is winpnp.AssistantUnknown and len(tries) == 2
    kernel32(monkeypatch, None, None)
    assert winpnp._processes() == []               # adb.exe lookups and reports: as before


def test_a_process_list_that_fails_once_is_read_again(pc, monkeypatch):
    import winpnp
    tries = kernel32(monkeypatch, None, [(4, 'System'), (11, 'DJIBrowser.exe')])
    assert winpnp.dji_assistant_processes() == [(11, 'DJIBrowser.exe', '')] and len(tries) == 2


def test_a_process_list_cut_short_is_read_once_more_then_unknown(pc, monkeypatch):
    """Lead decision A4 (adversary round 4, R4-2): Process32NextW fails with an error other than ERROR_NO_MORE_FILES
    (18) before the list ends, so DJI Assistant 2 further down was never seen. Before A4: [] ("nothing runs")."""
    import winpnp
    cut = dict(rows=[(4, 'System')], error=31)              # ERROR_GEN_FAILURE half way
    tries = kernel32(monkeypatch, cut, dict(cut))
    with pytest.raises(Exception) as e:
        winpnp.dji_assistant_processes()
    assert type(e.value) is winpnp.AssistantUnknown and len(tries) == 2
    tries = kernel32(monkeypatch, cut, [(4, 'System'), (9, 'DJI Assistant 2.exe')])
    assert winpnp.dji_assistant_processes() == [(9, 'DJI Assistant 2.exe', '')] and len(tries) == 2
    tries = kernel32(monkeypatch, [(4, 'System')])           # Windows' "no more" (18): the list is whole
    assert winpnp.dji_assistant_processes() == [] and len(tries) == 1
    kernel32(monkeypatch, cut, dict(cut))
    ask = answers()
    with pytest.raises(app.AssistantOpen) as e:             # the console: nothing asked, nothing sent
        app.assistant_gate(ask)
    assert str(e.value) == UNKNOWN and ask.asked == [] and pc.events == []


def test_the_console_touches_nothing_when_the_process_list_cannot_be_read(pc, monkeypatch, goggles):
    kernel32(monkeypatch, None, None)
    ask = answers()
    with pytest.raises(app.AssistantOpen) as e:    # handled like AssistantOpen: ASSISTANT_OPEN_RC, no end-state reads
        app.assistant_gate(ask)
    assert str(e.value) == UNKNOWN
    kernel32(monkeypatch, None, None)
    with pytest.raises(app.AssistantOpen):         # every reach_service_mode round
        app.reach_service_mode(goggles.adb)
    assert ask.asked == [] and pc.events == [] and goggles.touched == []


def test_the_bridge_opens_nothing_when_the_process_list_cannot_be_read(pc, monkeypatch):
    import bridge_goggles2 as bridge
    kernel32(monkeypatch, None, None)
    opened = []
    dev = dict(bus_name='e3t', instance_id='USB\\VID_2CA3&PID_0020\\SIM', port='Port_#0003.Hub_#0002', code=None,
               verdict='not_zv902', layout={4: 'ff/43/01'}, nodes=[{'id': 'SIM-MI04', 'mi': 4}])
    up = types.SimpleNamespace(usb=types.SimpleNamespace(UsbTransportError=OSError))
    factory = bridge.transport_factory(up, 'e3t', 'Port_#0003.Hub_#0002', None, pnp=lambda *a: [dev],
                                       open_inner=lambda dll: opened.append(dll) or pytest.fail('opened'))
    with pytest.raises(bridge.AssistantRefused):    # its engine then sets stop
        factory('x.dll')
    assert opened == [] and pc.events == []


def test_the_window_starts_and_ends_nothing_when_the_process_list_cannot_be_read(pc, monkeypatch):
    from gui import stream, texts
    kernel32(monkeypatch, None, None)
    started = []

    class Core:
        def launcher(self):
            return types.SimpleNamespace(main=lambda *a, **k: started.append('main'))
    session = stream.Session(Core(), emit=lambda n, p: started.append(n))
    r = session.run_session('picture', [])
    assert r['ok'] is False and r['error']['code'] == 'assistant_unknown'   # no "close it?" question follows
    assert r['error']['text'] == stream.shown(texts.ASSISTANT_OPEN_TEXT)
    assert not session.busy() and started == []
    kernel32(monkeypatch, None, None)
    r = window_home().close_assistant(True)
    assert code(r) == 'assistant_unknown' and r['error']['text'] == texts.localize(texts.ASSISTANT_OPEN_TEXT)
    assert pc.events == []


def test_the_windows_session_shows_the_known_words_when_the_check_fails(monkeypatch):
    from gui import stream, texts
    lines = []

    class Fatal(Exception):
        pass

    class Unchecked(Fatal):
        pass

    def main(argv=None, hooks=None):            # a reach_service_mode round of the window's run: the check failed
        raise Unchecked(UNKNOWN)
    sl = types.SimpleNamespace(main=main, Fatal=Fatal, AssistantUnchecked=Unchecked, log_only=lines.append)
    monkeypatch.setattr(stream, 'WindowHooks', lambda *a, **k: object())
    rc, text = stream.LauncherCore(guard='g', launcher=sl).run([], None)
    assert text == texts.ASSISTANT_OPEN_TEXT and rc == 1          # the words the window has in every language
    assert '\nProblem: ' + texts.ASSISTANT_OPEN_TEXT in lines
    assert app.ASSISTANT_UNKNOWN_TEXT == UNKNOWN and issubclass(app.AssistantUnchecked, app.AssistantOpen)


# ---- lead decision A2 (14.12): DJIBrowser.exe shows the Assistant window too: never ended, visible or hidden; "End
# it?" only when DJIService.exe is the only DJI program left --------------------------------------------------------

def hidden_browser(pc):
    """The 13.12 rig with the window hidden (tray, or its own close handler while an update finishes)."""
    pc.add(11, 'DJIBrowser.exe', window=False)
    pc.add(12, 'DJIService.exe')


def service_core(pc):
    pc.add(13, 'DJIServiceCore.exe')
    pc.add(12, 'DJIService.exe')


@pytest.mark.parametrize('rig', [hidden_browser, service_core])
def test_only_djiservice_alone_may_be_ended(pc, rig):
    import winpnp
    rig(pc)
    before = set(pc.procs)
    assert winpnp.close_dji_assistant() in ('window', 'kept')
    assert winpnp.close_dji_assistant(end_background=True) in ('window', 'kept')
    assert pc.ended() == [] and set(pc.procs) == before


@pytest.mark.parametrize('rig', [hidden_browser, service_core])
def test_two_yeses_at_the_console_end_nothing_but_djiservice_alone(pc, rig):
    rig(pc)
    before = set(pc.procs)
    ask = answers(True, True)
    with pytest.raises(app.AssistantOpen) as e:
        app.assistant_gate(ask)
    assert len(ask.asked) == 1                                   # "End it?" is never asked
    assert pc.ended() == [] and set(pc.procs) == before
    text = str(e.value)
    assert ('Nothing was ended' in text) if rig is service_core else ('was not forced to close' in text)


@pytest.mark.parametrize('rig', [hidden_browser, service_core])
def test_two_clicks_in_the_window_end_nothing_but_djiservice_alone(pc, rig):
    rig(pc)
    before = set(pc.procs)
    api = window_home()
    first = api.close_assistant(False)
    assert code(first) != 'assistant_background'                 # the window's "End it" dialog is never offered
    assert code(api.close_assistant(True)) == code(first)
    assert pc.ended() == [] and set(pc.procs) == before
    if rig is service_core:                                      # its window is gone: the text sends nobody to it
        from gui import texts
        assert code(first) == 'assistant_kept' and first['error']['text'] == texts.localize(texts.ASSISTANT_OPEN_TEXT)


def test_djiservice_alone_still_needs_two_yeses(pc):
    pc.add(12, 'DJIService.exe')
    ask = answers(True, True)
    app.assistant_gate(ask)
    assert len(ask.asked) == 2 and 'firmware' in ask.asked[1] and pc.ended() == [('terminate', 12)]


# ---- lead decision A6 (14.12): only the Assistant folder's programs are closed or ended -----------------------------

REAL_TERMINATE = _winpnp._terminate
ASSISTANT_DIR = 'C:\\Program Files\\DJI Assistant 2\\'
# stage 14 finding: folders that only say "assistant" somewhere are not the DJI Assistant 2 folder
ONLY_SAY_ASSISTANT = [
    'C:\\Users\\assistant\\AppData\\Local\\Temp\\DJIService.exe',     # a Windows user named "assistant"
    'C:\\Tools\\VoiceAssistant\\DJIService.exe',
    'D:\\Assistant-backup\\x\\DJIBrowser.exe',
    'D:\\Assistant-backup\\x\\DJIService.exe']


def terminate_k32(monkeypatch, path, opens=True, query_ok=True):
    """kernel32 for _terminate: OpenProcess gives a handle, QueryFullProcessImageNameW on that handle gives `path`."""
    import ctypes
    calls = []

    def query(h, flags, buf, size):
        calls.append(('query', h))
        buf.value = path
        return query_ok
    k32 = types.SimpleNamespace(
        OpenProcess=lambda access, inherit, pid: calls.append(('open', access, pid)) or (77 if opens else 0),
        QueryFullProcessImageNameW=query,
        TerminateProcess=lambda h, code: calls.append(('terminate', h)) or True,
        CloseHandle=lambda h: calls.append(('close', h)) or True)
    monkeypatch.setattr(ctypes, 'WinDLL', lambda name, use_last_error=False: k32, raising=False)
    return calls


def test_terminate_opens_with_query_right_and_ends_only_the_assistants_djiservice(monkeypatch):
    calls = terminate_k32(monkeypatch, ASSISTANT_DIR + 'DJIService.exe')
    assert REAL_TERMINATE(12) is True
    assert calls[0] == ('open', 0x0001 | 0x1000, 12) and ('query', 77) in calls and ('terminate', 77) in calls
    assert calls[-1] == ('close', 77)


@pytest.mark.parametrize('path, query_ok', [
    ('C:\\Temp\\DJIService.exe', True),                       # another folder
    (ASSISTANT_DIR + 'DJI Assistant 2.exe', True),            # the Assistant's own window program: never ended
    (ASSISTANT_DIR + 'DJIBrowser.exe', True),
    ('C:\\Temp\\DJI Assistant 2\\notepad.exe', True),         # a pid reused by another program
    ('', False),                                              # folder not readable
    *[(p, True) for p in ONLY_SAY_ASSISTANT]])                # "assistant" in the path, not the Assistant folder
def test_terminate_ends_nothing_else(monkeypatch, path, query_ok):
    calls = terminate_k32(monkeypatch, path, query_ok=query_ok)
    assert REAL_TERMINATE(12) is False
    assert not [c for c in calls if c[0] == 'terminate'] and calls[-1] == ('close', 77)


def test_terminate_with_no_handle_ends_nothing(monkeypatch):
    calls = terminate_k32(monkeypatch, ASSISTANT_DIR + 'DJIService.exe', opens=False)
    assert REAL_TERMINATE(12) is False and [c[0] for c in calls] == ['open']


def test_the_close_button_goes_only_to_programs_of_the_assistant_folder(pc, monkeypatch):
    import winpnp
    rows = [(11, 'DJIBrowser.exe', ASSISTANT_DIR + 'DJIBrowser.exe'),
            (12, 'DJIBrowser.exe', 'C:\\Temp\\DJIBrowser.exe'),
            (13, 'DJI Assistant 2.exe', 'C:\\Temp\\DJI Assistant 2.exe'),     # name says assistant, folder does not
            (14, 'DJI Assistant 2.exe', ''),                                  # folder not readable
            (15, 'DJIService.exe', ASSISTANT_DIR + 'DJIService.exe')]
    sent = []
    monkeypatch.setattr(winpnp, 'dji_assistant_processes', lambda: rows)
    monkeypatch.setattr(winpnp, 'dji_named_processes', lambda: [(p, n) for p, n, _x in rows])
    monkeypatch.setattr(winpnp, '_post_wm_close', lambda pids: sent.append(sorted(pids)) or 0)
    assert winpnp.close_dji_assistant() == 'window'
    assert sent == [[11, 15]]
    assert winpnp.program_names(rows) == ('DJI Assistant 2.exe', 'DJIBrowser.exe', 'DJIService.exe')


@pytest.mark.parametrize('path', ONLY_SAY_ASSISTANT)
def test_a_folder_that_only_says_assistant_gets_no_close_button_and_nothing_ended(pc, monkeypatch, path):
    """'assistant' anywhere in the path refuses a start (dji_assistant_processes), but closing and ending need the
    DJI Assistant 2 folder itself: no WM_CLOSE after the first yes, no TerminateProcess after the second."""
    import ntpath
    import winpnp
    rows = [(21, ntpath.basename(path), path)]
    sent, ended = [], []
    monkeypatch.setattr(winpnp, 'dji_assistant_processes', lambda: rows)
    monkeypatch.setattr(winpnp, 'dji_named_processes', lambda: [(p, n) for p, n, _x in rows])
    monkeypatch.setattr(winpnp, '_post_wm_close', lambda pids: sent.append(sorted(pids)) or 0)
    monkeypatch.setattr(winpnp, '_terminate', lambda pid: ended.append(pid) or True)
    assert winpnp.close_dji_assistant() in ('window', 'background')
    assert winpnp.close_dji_assistant(end_background=True) in ('window', 'background')
    assert sent == [] and ended == []


@pytest.mark.parametrize('path, inside', [
    (ASSISTANT_DIR + 'DJIService.exe', True),
    ('C:/Program Files/DJI Assistant 2/DJIService.exe', True),
    ('C:\\Program Files (x86)\\DJI Product\\DJI Assistant 2 For Mavic\\DJIService.exe', True),     # an edition
    ('C:\\Program Files\\dji assistant 2 (Consumer Drones Series)\\bin\\DJIService.exe', True),   # a subfolder
    ('C:\\Temp\\DJI Assistant 2.exe', False),                                  # the file name does not count
    ('DJIService.exe', False),
    ('', False),
    (None, False),
    *[(p, False) for p in ONLY_SAY_ASSISTANT]])
def test_in_assistant_folder_needs_a_folder_named_dji_assistant_2(path, inside):
    assert _winpnp.in_assistant_folder(path) is inside


def test_djiservice_of_an_unreadable_or_other_folder_is_not_ended_and_still_refuses(pc, monkeypatch):
    import winpnp
    for path in ('', 'C:\\Temp\\DJIService.exe'):
        rows = [(15, 'DJIService.exe', path)]
        asked = []
        monkeypatch.setattr(winpnp, 'dji_assistant_processes', lambda rows=rows: rows)
        monkeypatch.setattr(winpnp, 'dji_named_processes', lambda rows=rows: [(p, n) for p, n, _x in rows])
        monkeypatch.setattr(winpnp, '_terminate', lambda pid: asked.append(pid) or True)
        monkeypatch.setattr(winpnp, '_post_wm_close', lambda pids: asked.append(('close', pids)) or 0)
        assert winpnp.close_dji_assistant(end_background=True) == 'background' and asked == []


# ---- lead decision A7 (14.12 night, stage 15) -------------------------------------------------------------------------

REAL_POST = _winpnp._post_wm_close


def wm_close_k32(monkeypatch, paths):
    """kernel32 + user32 for the real _post_wm_close: `paths` = {pid: image path read on that pid's handle}."""
    import ctypes
    log = []

    def query(h, flags, buf, size):
        log.append(('query', h))
        buf.value = paths[h - 1000]
        return bool(buf.value)
    k32 = types.SimpleNamespace(
        OpenProcess=lambda access, inherit, pid: log.append(('open', access, pid)) or (1000 + pid if pid in paths else 0),
        QueryFullProcessImageNameW=query, CloseHandle=lambda h: log.append(('close', h)) or True)
    u32 = types.SimpleNamespace(PostMessageW=lambda hwnd, msg, w, lp: log.append(('post', hwnd, msg)) or True)
    monkeypatch.setattr(ctypes, 'WinDLL', lambda name, use_last_error=False: k32 if name == 'kernel32' else u32,
                        raising=False)
    monkeypatch.setattr(_winpnp, '_windows_of', lambda pids: [5000 + p for p in pids])
    return log


def test_wm_close_checks_the_folder_on_an_open_handle_and_keeps_it_open_while_posting(monkeypatch):
    log = wm_close_k32(monkeypatch, {11: ASSISTANT_DIR + 'DJIBrowser.exe', 12: 'C:\\Temp\\DJIBrowser.exe',
                                     13: ''})
    assert REAL_POST([11, 12, 13, 14]) == 1
    assert [c for c in log if c[0] == 'open'] == [('open', 0x1000, p) for p in (11, 12, 13, 14)]
    assert [c for c in log if c[0] == 'post'] == [('post', 5011, 0x0010)]
    kinds = [c[0] for c in log]
    assert kinds.index('post') < kinds.index('close')                      # handles are open while posting
    assert sorted(c[1] for c in log if c[0] == 'close') == [1011, 1012, 1013]     # all closed (pid 14: no handle)


def test_wm_close_closes_the_handles_when_posting_fails(monkeypatch):
    log = wm_close_k32(monkeypatch, {11: ASSISTANT_DIR + 'DJIBrowser.exe'})
    monkeypatch.setattr(_winpnp, '_windows_of', lambda pids: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        REAL_POST([11])
    assert ('close', 1011) in log


def stubborn_service(monkeypatch, path):
    import winpnp
    rows = [(15, 'DJIService.exe', path)]
    monkeypatch.setattr(winpnp, 'dji_assistant_processes', lambda: rows)
    monkeypatch.setattr(winpnp, 'dji_named_processes', lambda: [(p, n) for p, n, _x in rows])
    monkeypatch.setattr(winpnp, '_terminate', lambda pid: False)
    monkeypatch.setattr(winpnp, '_post_wm_close', lambda pids: 0)


@pytest.mark.parametrize('path', ['', 'C:\\Temp\\DJIService.exe'])
def test_the_windows_second_yes_that_ended_nothing_says_not_ended_and_never_asks_again(monkeypatch, pc, path):
    from gui import texts
    stubborn_service(monkeypatch, path)
    api = window_home()
    assert code(api.close_assistant(False)) == 'assistant_background'
    second = api.close_assistant(True)
    assert code(second) == 'assistant_not_ended'
    assert second['error']['text'] == texts.localize(texts.ASSISTANT_NOT_ENDED_TEXT)
    assert 'did not let this program end it' in texts.ASSISTANT_NOT_ENDED_TEXT


@pytest.mark.parametrize('path', ['', 'C:\\Temp\\DJIService.exe'])
def test_the_console_second_yes_that_ended_nothing_says_not_ended_and_assistant_gate_still_refuses(monkeypatch, pc, path):
    stubborn_service(monkeypatch, path)
    ask = answers(True, True)
    with pytest.raises(app.AssistantOpen) as e:
        app.assistant_gate(ask)
    assert len(ask.asked) == 2 and str(e.value) == app.ASSISTANT_NOT_ENDED_TEXT
    assert 'End it?' not in str(e.value)
