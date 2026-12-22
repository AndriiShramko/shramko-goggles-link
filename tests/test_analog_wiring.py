"""1.7.1 lane 171-analog stage 6a: wiring and safety (lead decisions after wave 1, items 1-6).

1 the PC screen's Start asks the panel's gate (gui/stream.py), the slot owner is set before the PC screen is asked;
2 the launcher's reach path restarts no adb server while an analog step runs; 3 `close_assistant=False` (the panel
never closes DJI Assistant 2); 4 the shutdown block through the window's thread and every exit waits for the analog
step (gui/host.py); 5 `/data/vendor/tinkerglass` in the write allowlist; 6 Cancel during a download, the Update flow,
the band and channel of a `needs_channel` version. Fakes only: no goggles, no adb, no network, no window.
"""
import threading
import time
import types

import pytest

import test_adb_not_seen as ans          # puts orchestrator/ on sys.path; its Clock and fake adb
import test_analog_read as tar
import test_analog_runner as tr
from analog import panel as an
from analog import channel as ch
from analog import runner as ar
from gui import host
from gui import stream

import goggles_usb  # noqa: E402
import hand_over  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402
import tinkerglass_guard  # noqa: E402
import winpnp  # noqa: E402

kit = tr.kit


class Gate:
    def __init__(self, why):
        self.why = why

    def pc_screen_gate(self):
        return self.why


# -- 1. the PC screen's Start ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize('why', ['analog_busy', 'after_try'])
def test_pc_screen_start_refused_while_the_panel_holds_the_goggles(monkeypatch, why):
    monkeypatch.setattr(an, 'ACTIVE', Gate(why))
    s = stream.Session(core=None)
    r = s.run_session('picture', [])
    assert r['ok'] is False and r['error']['code'] == 'analog_busy'
    assert not s.busy() and s.last_options == []
    want = stream.ANALOG_AFTER_TRY_TEXT if why == 'after_try' else stream.ANALOG_BUSY_TEXT
    assert r['error']['text'] == want


def test_pc_screen_start_refused_by_a_live_journal_without_a_panel(monkeypatch):
    monkeypatch.setattr(an, 'ACTIVE', None)
    monkeypatch.setattr(ar, 'journal_live', lambda base=None: {'pid': 1, 'verb': 'install'})
    r = stream.Session(core=None).run_session('picture', [])
    assert r['ok'] is False and r['error']['code'] == 'analog_busy'


def test_pc_screen_gate_of_a_real_panel_during_a_run(tmp_path, monkeypatch):
    w = tar.World(tmp_path, script={'install': {'polls': 40}})
    monkeypatch.setattr(an, 'ACTIVE', w.api)
    w.api.check()
    assert an.pc_screen_gate() is None
    w.api.install(consent=True)
    r = stream.Session(core=None).run_session('picture', [])
    assert r['ok'] is False and r['error']['code'] == 'analog_busy'
    w.wait_state('installed')
    assert an.pc_screen_gate() == 'keep'             # 7b blocker: after Keep the PC screen waits for a remove
    r = stream.Session(core=None).run_session('picture', [])
    # 172-keep-screen: the P1 question (Continue / Cancel in the page), not the Remove text; nothing starts
    assert r['ok'] is False and r['error']['code'] == 'analog_pause' and 'Remove' not in r['error']['text']


def test_slot_owner_is_set_before_the_pc_screen_is_asked():
    s, owner, seen = an.UsbSlot(), object(), []
    assert s.take(owner, busy=lambda: seen.append(s.holder()) or False)
    assert seen == [owner] and s.holder() is owner
    s2 = an.UsbSlot()
    assert not s2.take(owner, busy=lambda: True) and s2.holder() is None


# -- 2. no kill-server under an analog step ---------------------------------------------------------------------------------
def _launcher_fakes(monkeypatch, nodes):
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: None)
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: None)
    monkeypatch.setattr(tinkerglass_guard, 'present', lambda **k: False)
    monkeypatch.setattr(winpnp, 'list_goggles', lambda *a, **k: list(nodes))
    monkeypatch.setattr(winpnp, '_processes', lambda: [])
    monkeypatch.setattr(hand_over, 'active', lambda *a, **k: False)
    clock = ans.Clock(1.0)
    monkeypatch.setattr(sl, 'time', clock)
    return ans.Adb(clock)


@pytest.mark.parametrize('bind', [False, True])
@pytest.mark.parametrize('live', [True, False])
def test_reach_restarts_no_adb_server_while_an_analog_step_runs(monkeypatch, bind, live):
    nodes = [ans.PARENT, dict(ans.MI_02, service='')] if bind else list(ans.NODES)
    adb = _launcher_fakes(monkeypatch, nodes)
    monkeypatch.setattr(sl, '_bind_allowed', lambda n: True)
    monkeypatch.setattr(sl, 'setup_winusb', lambda *a, **k: True)
    monkeypatch.setattr(sl, 'adb_evidence', lambda *a, **k: None)
    monkeypatch.setattr(sl, 'adb_wait_text', lambda *a, **k: 'gave up')
    monkeypatch.setattr(sl, '_analog_run_live', lambda: live)
    with pytest.raises(sl.Fatal):
        sl.reach_service_mode(adb)
    assert (adb.restarts == []) is live, adb.restarts


# -- 3. DJI Assistant 2 is never closed for the panel ----------------------------------------------------------------------
class _BusyGoggles:
    adb_mode = False
    driver = 'WinUSB'
    iface_summary = ['MI_00']

    def detect(self):
        raise goggles_usb.UsbBusy('claimed by another program')


class _Stop(Exception):
    pass


@pytest.mark.parametrize('close', [True, False])
def test_reach_never_closes_dji_assistant(monkeypatch, close):
    # Merge of train-171 into lane 171-assistant (PR #342, owner: "never end DJI Assistant 2 by force; ask before
    # closing it"): no round of reach_service_mode closes Assistant, whatever close_assistant says. assistant_gate()
    # at the top of every round raises AssistantOpen (a Fatal) before the goggles are opened. The old [True] case
    # pinned a close without a question (`closed == [1]`), the behaviour #342 removes.
    adb = _launcher_fakes(monkeypatch, [ans.PARENT])
    monkeypatch.setattr(winpnp, 'mode', lambda nodes: 'stock')
    monkeypatch.setattr(goggles_usb.Goggles, 'open', staticmethod(lambda *a, **k: _BusyGoggles()))
    monkeypatch.setattr(winpnp, 'dji_assistant_processes', lambda: [(4242, 'DJI Assistant 2.exe', 'C:/x')])
    closed = []

    def close_it():
        closed.append(1)
        raise _Stop()
    monkeypatch.setattr(winpnp, 'close_dji_assistant', close_it)
    opened = []
    monkeypatch.setattr(goggles_usb.Goggles, 'open', staticmethod(lambda *a, **k: opened.append(1) or _BusyGoggles()))
    with pytest.raises(sl.Fatal) as e:
        if close:
            sl.reach_service_mode(adb)
        else:
            sl.reach_service_mode(adb, close_assistant=False)
    assert isinstance(e.value, sl.AssistantOpen), type(e.value)
    assert closed == [] and opened == [] and 'DJI Assistant 2' in str(e.value)


def test_the_panels_reach_passes_close_assistant_false(monkeypatch):
    got = []

    def fake(adb, first=True, close_assistant=True):
        got.append(close_assistant)
        raise sl.Fatal('busy claim')
    monkeypatch.setattr(sl, 'reach_service_mode', fake)
    monkeypatch.setattr(winpnp, 'dji_assistant_processes', lambda: [(4242, 'DJI Assistant 2.exe', 'C:/x')])
    with pytest.raises(an.NotRead) as e:
        an._default_reach(object())
    assert got == [False] and e.value.why == 'dji_assistant'


def test_check_refuses_with_its_own_row_when_reach_meets_dji_assistant(tmp_path):
    w = tar.World(tmp_path)

    def reach(adb):
        raise an.NotRead('dji_assistant', 'busy claim')
    w.api._reach = reach
    r = w.api.check()
    assert not r['ok'] and r['code'] == 'dji_assistant' and r['row']['row'] == 'dji_assistant'
    assert w.fp.verbs == [] and w.adb.shells == []


# -- 4. shutdown block on the window's thread, every exit waits -----------------------------------------------------------
class _K32:
    def __init__(self):
        self.calls = []

    def SetThreadExecutionState(self, flags):
        self.calls.append(flags)
        return 1


def test_shutdown_block_runs_on_the_window_thread_for_the_active_panels_runner(monkeypatch):
    monkeypatch.setattr(an, '_SHUTDOWN', [None, None])
    monkeypatch.setattr(an, 'ACTIVE', None)
    seen, window_threads = [], []

    class U32:
        def ShutdownBlockReasonCreate(self, hwnd, reason):
            seen.append(('create', hwnd, reason, threading.get_ident()))
            return 1

        def ShutdownBlockReasonDestroy(self, hwnd):
            seen.append(('destroy', hwnd, threading.get_ident()))
            return 1

    def on_window_thread(fn):
        t = threading.Thread(target=lambda: (window_threads.append(threading.get_ident()), fn(4242)))
        t.start()
        t.join()

    block = host.wire_analog_shutdown(on_window_thread)
    assert block is not None
    block._user32 = U32()
    power = ar.PowerBlock(kernel32=_K32())
    an.set_active(types.SimpleNamespace(_runner=types.SimpleNamespace(power=power)))
    power.begin('Shramko Goggles Link: analog install is writing to the goggles')
    power.end()
    assert [s[0] for s in seen] == ['create', 'destroy']
    assert seen[0][1:3] == (4242, 'Shramko Goggles Link: analog install is writing to the goggles')
    assert seen[0][3] == window_threads[0] and seen[1][2] == window_threads[1]
    assert seen[0][3] != threading.get_ident()


def test_every_exit_waits_for_the_analog_step(monkeypatch):
    calls = []

    class Api:
        def closing(self, timeout=None):
            calls.append(('analog', timeout))
            return True

    class Sess:
        def clean_stop(self, reason):
            calls.append(('stop', reason))

    monkeypatch.setattr(an, 'ACTIVE', Api())
    p = host.Program(Sess(), desktop=None, bus=types.SimpleNamespace(sinks=[]))
    p.at_exit()
    p.on_signal(15)
    assert calls == [('stop', 'exit'), ('analog', None), ('stop', 'signal'), ('analog', None)]


def test_window_close_during_try_stops_once_and_waits(tmp_path, monkeypatch):
    w = tar.World(tmp_path, script={'try': {'until_stop': True}})
    monkeypatch.setattr(an, 'ACTIVE', w.api)
    w.api.check()
    assert w.api.start(consent=True)['ok']
    while not (w.runner.current and w.runner.current.verb == 'try'):
        time.sleep(0.005)
    assert host.analog_closing() is True
    assert w.fp.verbs.count('end') == 1 and not w.runner.busy()


# -- 5. the write allowlist -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize('path, allowed', [
    ('/data/vendor/tinkerglass', True), ('/data/vendor/tinkerglass/bin/tgd', True),
    ('/data/vendor', False), ('/data/vendor/other', False), ('/data/vendor/tinkerglass2', False),
    ('/data/vendor/tinkerglass/../wifi', False), ('/vendor/etc', False),
])
def test_data_vendor_tinkerglass_and_nothing_else_is_added(path, allowed):
    assert ch.write_allowed(path) is allowed


# -- 6. Cancel, Update, needs_channel ---------------------------------------------------------------------------------------
def test_download_cancel_keeps_nothing(tmp_path):
    data = kit.make_zip()
    o = kit.offer(data)
    store = ch.PackageStore(tmp_path / 'pkgs', urlopen=kit.FakeNet({o['zip_url']: data}))
    store._chunk = 1000
    asked = []
    with pytest.raises(ch.PackageError) as e:
        store.prepare(o, progress=lambda d, t: None, cancel=lambda: asked.append(1) or len(asked) > 2)
    assert e.value.why == 'cancelled' and len(asked) == 3
    assert not [p for p in (tmp_path / 'pkgs').rglob('*') if p.is_file()]


class _SlowPackages(tar.FakePackages):
    def prepare(self, offer, view=None, progress=None, cancel=None):
        self.calls.append(('prepare', offer['version']))
        progress(1, 10)
        t0 = time.monotonic()
        while not cancel():
            assert time.monotonic() - t0 < 5, 'no cancel'
            time.sleep(0.005)
        raise ch.PackageError('cancelled', 'by the person')


def test_cancel_during_the_checks_download_runs_nothing(tmp_path):
    w = tar.World(tmp_path)
    w.pk = w.api._packages = _SlowPackages(tmp_path)
    assert w.api.cancel()['code'] == 'nothing_to_cancel'
    out = []
    t = threading.Thread(target=lambda: out.append(w.api.check()))
    t.start()
    while w.api.status()['state'] != 'downloading':
        time.sleep(0.002)
    assert w.api.cancel()['pending'] is True
    t.join(5)
    assert out and not out[0]['ok'] and out[0]['code'] == 'cancelled'
    assert out[0]['state'] == 'idle' and out[0]['row']['row'] == 'not_read'
    assert w.fp.verbs == [] and not [c for c in w.pk.calls if c[0] == 'prepare_installed']
    assert w.api._slot.holder() is None


def _installed_world(tmp_path):
    w = tar.World(tmp_path)
    w.fp.state = 'on_at_power_on'
    w.pk._installed['0' * 64] = {'version': 'v0.5.0-alpha', 'key': 'e3t_zv902/38460', 'at': 1,
                                 'writes': ['/vendor/tinkerglass']}
    return w


def test_update_removes_waits_for_the_power_cycle_then_installs(tmp_path, monkeypatch):
    monkeypatch.setattr(an, 'POLL_S', 0.005)
    w = _installed_world(tmp_path)
    r = w.api.check()
    assert r['row']['row'] == 'update' and r['row']['params']['new'] == 'v0.5.1-alpha'
    assert w.api.update(consent=False)['code'] == 'consent'
    assert w.api.update(consent=True)['ok']
    w.wait_state('power_cycle')
    st = w.api.status()
    assert st['step']['n'] == 1 and st['step']['m'] == 2 and st['step']['new'] == 'v0.5.1-alpha'
    assert w.api.pc_screen_gate() == 'analog_busy'           # the slot stays taken between the two steps
    time.sleep(0.05)
    assert w.fp.verbs == ['status', 'status', 'remove', 'status']   # nothing more before the goggles went off
    w.nodes = []
    time.sleep(0.05)
    w.nodes = list(tar.G3)
    w.wait_state('installed')
    assert w.fp.verbs == ['status', 'status', 'remove', 'status', 'status', 'install', 'status', 'usb-off']
    assert len(w.reached) == 2 and ('mark_installed', 'v0.5.1-alpha') in w.pk.calls
    assert w.api._update is None and w.api.pc_screen_gate() == 'keep'     # Keep again after the Update


def test_update_cancel_during_the_wait_installs_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(an, 'POLL_S', 0.005)
    w = _installed_world(tmp_path)
    w.api.check()
    # the remove leaves nothing in memory (review 7m, D8: with needs_power_cycle true the goggles wait for a power
    # cycle and a stock Check, test_analog_facts_1412b.py)
    w.fp.script['remove'] = {'final': tr.final('remove', 'not_installed', stock_now=True, needs_power_cycle=False)}
    assert w.api.update(consent=True)['ok']
    w.wait_state('power_cycle')
    assert w.api.cancel()['state'] == 'removed'
    w.nodes = []
    time.sleep(0.05)
    w.nodes = list(tar.G3)
    time.sleep(0.05)
    assert 'install' not in w.fp.verbs and w.api.pc_screen_gate() is None


def test_update_needs_a_newer_keep_version(tmp_path):
    w = tar.World(tmp_path)
    w.api.check()
    r = w.api.update(consent=True)
    assert not r['ok'] and r['code'] == 'not_startable' and w.fp.verbs == ['status']


# -- 7. the `analog` event is pushed while a run is under way (issue #302 item 1) ------------------------------------------
def test_the_panel_pushes_the_analog_event_while_a_run_is_under_way(tmp_path):
    """The drawer needs no analog.status() polling: every run status the panel reaches is pushed as the `analog`
    event (gui/jsapi.EVENTS), including the runner's still_working status (analog/panel.py AnalogApi._on_event)."""
    events = []
    ticks = iter(range(0, 10 ** 6, 400))          # a fake clock: each runner poll advances it 400 s
    w = tar.World(tmp_path, script={'install': {'polls': 8}}, emit=lambda name, payload: events.append((name, payload)),
                  runner_kw={'clock': lambda: next(ticks)})
    w.api.check()
    assert w.api.install(consent=True)['ok']
    w.wait_state('installed')
    analog = [p for name, p in events if name == 'analog']
    assert analog, 'the panel pushed no analog event during the run'
    # the run's own states went out as pushes, and the still_working status reached the window too
    assert any(p.get('state') == 'writing' for p in analog)
    assert any(p.get('still_working') is True for p in analog)


# needs_channel / --channel: gone in 6b-1 (contract 1 has neither); tests/test_analog_release.py item 4
