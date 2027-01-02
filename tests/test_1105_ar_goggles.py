"""The goggles between this window and the AR program (gui/argates_goggles.py): the ask, the answer, who has them when.
Fakes only: no goggles, no adb, no USB."""
import json
import os
import subprocess
import sys
import threading
import time
import types

import pytest
from test_analog_read import G3, G3_TG, INTEGRA, OTHER, FakeAdb, World, node

import gui.analog as analog
import gui.argates_app as app
import gui.argates_goggles as gg
import gui.stream as stream

ID = 'ab12cd34ef56'
ADB_MODE = [node('USB\\VID_2CA3&PID_0020\\0123456789ABCDEF', 'ZV902-1234')]


@pytest.fixture
def base(tmp_path, monkeypatch):
    """The AR program's folder, as every part of the window finds it."""
    b = tmp_path / 'ShramkoFpvAr'
    (b / 'goggles').mkdir(parents=True)
    (b / 'data' / 'ar').mkdir(parents=True)
    monkeypatch.setattr(app, 'default_base', lambda: b)
    return b


def ask(base, **more):
    (base / 'goggles' / 'ask.json').write_text(json.dumps(dict({'v': 1, 'id': ID, 'pid': os.getpid(), 'lang': 'en'}, **more)),
                                               encoding='utf-8')


def answer(base):
    p = base / 'goggles' / 'answer.json'
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else None


# ---- the ask ----------------------------------------------------------------------------------------------------------------

def test_an_ask_is_answered_at_once_and_again_when_it_is_done(base):
    seen = []
    door = gg.Door(base, lend=lambda: seen.append(answer(base)))
    assert door.look() is False and answer(base) is None
    ask(base)
    assert door.look() is True
    assert seen == [{'v': 1, 'id': ID, 'state': 'working', 'text': gg.TEXTS['working']}]
    assert answer(base) == {'v': 1, 'id': ID, 'state': 'ready', 'text': gg.TEXTS['ready']}
    assert sorted(os.listdir(base / 'goggles')) == ['answer.json'] and door.look() is False


@pytest.mark.parametrize('why', ['picture', 'receiving', 'analog', 'assistant', 'none', 'many', 'closed'])
def test_a_no_has_its_sentence_in_the_language_of_the_one_who_asks(base, why):
    ask(base, lang='ru')
    gg.Door(base, lend=lambda: why).look()
    a = answer(base)
    table = json.loads((app.Path(app.__file__).parent / 'ui' / 'i18n' / 'ru.json').read_text(encoding='utf-8'))
    assert (a['state'], a['code'], a['text']) == ('no', why, table['py.argates.goggles_' + why])


@pytest.mark.parametrize('fault', [RuntimeError('x'), SystemExit('adb not found')])
def test_whatever_breaks_gets_an_answer(base, fault):
    def breaks():
        raise fault
    ask(base, lang=5)
    gg.Door(base, lend=breaks).look()
    assert answer(base)['code'] == 'closed'


@pytest.mark.parametrize('more', [{'v': 2}, {'id': '../../x'}, {'id': 5}, {'id': 'AB12CD34'}, {'pid': '5'}, {'pid': True},
                                  {'x': 'y' * 5000}])
def test_a_strange_ask_is_thrown_away(base, more):
    ask(base, **more)
    assert gg.Door(base, lend=lambda: pytest.fail('the goggles were touched')).look() is False
    assert os.listdir(base / 'goggles') == []


@pytest.mark.parametrize('raw', [b'', b'{', b'[]', b'"x"', b'\xff\xfe', b'null', b'[' * 4000])
def test_a_broken_ask_is_thrown_away(base, raw):
    (base / 'goggles' / 'ask.json').write_bytes(raw)
    assert gg.Door(base, lend=lambda: pytest.fail('the goggles were touched')).look() is False and answer(base) is None


def test_an_ask_nobody_waits_for_any_more_never_touches_the_goggles(base):
    touched = lambda: pytest.fail('the goggles were touched')  # noqa: E731
    ask(base)                                           # left by a program that is gone
    assert gg.Door(base, lend=touched, alive=lambda _p: False).look() is False
    ask(base)                                           # left yesterday, before this window was opened
    assert gg.Door(base, lend=touched, now=lambda: time.time() + gg.ASK_S + 1).look() is False
    assert answer(base) is None and os.listdir(base / 'goggles') == []


def test_the_window_looks_by_itself_until_it_ends(base, monkeypatch):
    monkeypatch.setattr(gg, 'POLL_S', 0.01)
    door = gg.Door(base, lend=lambda: None)
    t = threading.Thread(target=door.run, daemon=True)
    t.start()
    ask(base)
    end = time.monotonic() + 10
    while (answer(base) or {}).get('state') != 'ready':
        assert time.monotonic() < end
        time.sleep(0.01)
    door.end.set()
    t.join(5)
    assert not t.is_alive()


def test_a_newer_ask_during_the_work_is_told_so_at_once_and_gets_the_result(base, monkeypatch):
    monkeypatch.setattr(gg, 'POLL_S', 0.01)
    begun, go, lent, newer = threading.Event(), threading.Event(), [], 'ffffffffffff'

    def lend():
        lent.append(threading.current_thread().daemon)
        begun.set()
        go.wait(20)

    def alive(pid):
        if pid == 5:
            raise OverflowError('a strange number')
        return pid != 4

    def until(what):
        end = time.monotonic() + 5
        while not what():
            assert time.monotonic() < end, answer(base)
            time.sleep(0.005)
    door = gg.Door(base, lend=lend, alive=alive)
    ask(base)
    t = threading.Thread(target=door.look, daemon=True)
    t.start()
    try:
        assert begun.wait(5) and answer(base)['id'] == ID
        ask(base, id=newer)
        until(lambda: answer(base)['id'] == newer)
        assert answer(base)['state'] == 'working'
        for pid in (4, 5):                              # its process is gone; its number breaks the look
            ask(base, id='0000000000', pid=pid)
            until(lambda: not (base / 'goggles' / 'ask.json').exists())
        ask(base, id='1111111111')                      # written long ago
        os.utime(base / 'goggles' / 'ask.json', (1, 1))
        until(lambda: not (base / 'goggles' / 'ask.json').exists())
        assert t.is_alive() and answer(base)['id'] == newer
    finally:
        go.set()
        t.join(10)
    assert answer(base) == {'v': 1, 'id': newer, 'state': 'ready', 'text': gg.TEXTS['ready']}
    assert lent == [True] and door.look() is False      # one work, on a thread that ends with the window


@pytest.mark.parametrize('fault', [RuntimeError('x'), SystemExit('x')])
def test_one_look_that_breaks_does_not_shut_the_door(base, monkeypatch, fault):
    monkeypatch.setattr(gg, 'POLL_S', 0.01)
    door, seen = gg.Door(base), []

    def look():
        seen.append(1)
        if len(seen) == 1:
            raise fault
        door.end.set()
    door.look = look
    door.run()
    assert len(seen) == 2


# ---- the work: gui/analog.py lend() --------------------------------------------------------------------------------------------

def test_the_goggles_are_opened_with_the_given_adb_and_nothing_else_is_done(tmp_path, base):
    w = World(tmp_path)
    got, order = [], []
    w.api._adb_factory = lambda p: got.append(p) or w.adb
    w.api._reach = lambda adb, *_limit: order.append(('reach', w.api._slot.holder() is w.api, w.api._state))
    assert w.api.lend('copy.exe', before=lambda: order.append('before')) is None
    assert got == ['copy.exe'] and order == ['before', ('reach', True, 'checking')]
    assert w.fp.calls == [] and ('kill_server',) not in w.adb.calls
    assert [c[2] for c in w.adb.shells] == ['getprop ro.product.device']
    assert w.api._slot.holder() is None and w.api._state == 'idle' and w.api._adb is None


@pytest.mark.parametrize('nodes, code', [([], 'none'), (INTEGRA + OTHER, 'none'), (OTHER, 'none'), (G3 + G3_TG, 'many')])
def test_other_goggles_are_never_touched(tmp_path, base, nodes, code):
    w = World(tmp_path, nodes)
    why = w.api.lend('copy.exe', before=lambda: pytest.fail('before'))
    assert gg.WHY[why] == code and w.reached == [] and w.adb.calls == []


@pytest.mark.parametrize('set_up, code', [
    (lambda w: setattr(w, 'busy', True), 'picture'), (lambda w: w.assistant.append('DJI Assistant 2.exe'), 'assistant'),
    (lambda w: setattr(w.api, '_state', 'writing'), 'analog'), (lambda w: w.api._slot.take('other'), 'picture')])
def test_goggles_in_use_are_not_taken(tmp_path, base, set_up, code):
    w = World(tmp_path)
    set_up(w)
    assert gg.WHY[w.api.lend('copy.exe')] == code and w.reached == [] and w.adb.calls == []


def test_goggles_that_did_not_open_are_said_and_the_panel_is_free_again(tmp_path, base):
    w = World(tmp_path, adb=FakeAdb(online=False))
    assert w.api.lend('copy.exe') == 'no_adb' and 'no_adb' not in gg.WHY
    w2 = World(tmp_path / 'b', adb=FakeAdb(device='other\r\n'))
    assert w2.api.lend('copy.exe') == 'not_goggles3'

    def breaks(_adb, *_limit):
        raise RuntimeError('x')
    w2.api._reach = breaks
    assert w2.api.lend('copy.exe') == 'error' and w2.api._state == 'idle' and w2.api._slot.holder() is None


def test_the_windows_own_way_asks_everybody(tmp_path, base, monkeypatch):
    import shramko_goggles_link as sl
    w, seen = World(tmp_path), []
    w.api.lend = lambda path, before=None: seen.append((path, before)) or 'usb_two'
    monkeypatch.setattr(app, 'our_adb', lambda: 'copy.exe')
    monkeypatch.setattr(analog, 'ACTIVE', w.api)
    monkeypatch.setattr(stream, '_receiving', lambda: True)
    assert gg._lend() == 'receiving' and seen == []
    monkeypatch.setattr(stream, '_receiving', lambda: False)
    assert gg._lend() == 'many' and seen == [('copy.exe', sl._stop_bundled_adb)]
    monkeypatch.setattr(analog, 'ACTIVE', None)
    assert gg._lend() == 'closed'


class Clock:
    """The launcher's `time`: two minutes take no time here. After an hour the wait is broken off."""
    strftime, localtime, time = staticmethod(time.strftime), staticmethod(time.localtime), staticmethod(time.time)

    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    perf_counter = monotonic

    def sleep(self, s):
        self.now += s
        if self.now > 3600:
            raise RuntimeError('an hour')


@pytest.fixture
def asleep(tmp_path, base, monkeypatch):
    """Goggles 3 on the cable that answer nothing until `wakes`, and the launcher's own reach on a simulated clock."""
    import goggles_usb
    import tinkerglass_guard
    import winpnp

    import shramko_goggles_link as sl
    w = World(tmp_path, adb=FakeAdb(online=False))
    s = types.SimpleNamespace(w=w, clock=Clock(), wakes=300.0, mode='stock', answered=[], switched=[])

    class Goggles:
        adb_mode, driver, iface_summary, asked, pnp_device = False, 'x', [], False, None

        def detect(self):
            s.clock.now += 15.0                                  # so long it takes with goggles that are silent
            up = s.clock.now >= s.wakes
            if up:
                s.answered.append(s.clock.now)
            return {'handshake_ok': up, 'device_id': 'zv902' if up else None, 'model': 'DJI Goggles 3', 'firmware': 'x'}

        def enable(self, log=None):
            s.switched.append(s.clock.now)
            w.adb.is_online = True
            return True
    for where, name, fake in ((sl, 'time', s.clock), (sl, 'assistant_gate', lambda *_a: None),
                              (sl, '_stop_bundled_adb', lambda: None),
                              (tinkerglass_guard, 'present', lambda *_a, **_k: False),
                              (winpnp, 'list_goggles', lambda *_a: list(G3)), (winpnp, 'mode', lambda _n: s.mode),
                              (winpnp, 'usb_devices', lambda *_a: {}), (winpnp, 'usb_nodes', lambda *_a, **_k: []),
                              (winpnp, 'known_goggles', lambda *_a: []), (winpnp, 'dji_assistant_processes', lambda: []),
                              (goggles_usb.Goggles, 'open', staticmethod(lambda *_a, **_k: Goggles())),
                              (app, 'our_adb', lambda: 'copy.exe'), (analog, 'ACTIVE', w.api),
                              (stream, '_receiving', lambda: False), (gg, 'POLL_S', 0.01)):
        monkeypatch.setattr(where, name, fake)
    w.api._reach = analog._default_reach
    return s


@pytest.mark.parametrize('mode, wakes', [('stock', 300.0), ('absent', 300.0), ('stock', 118.0)])
def test_goggles_that_sleep_or_are_gone_hold_the_window_two_minutes_and_not_longer(asleep, base, mode, wakes):
    """118: they wake up in the last round, whose look ends after the limit: nothing is sent to them any more."""
    import shramko_goggles_link as sl
    asleep.mode, asleep.wakes = mode, wakes
    ask(base)
    assert gg.Door(base).look() is True
    assert answer(base) == {'v': 1, 'id': ID, 'state': 'no', 'code': 'closed', 'text': gg.TEXTS['closed']}
    assert asleep.switched == [] and bool(asleep.answered) is (wakes < 120)
    assert 120 <= asleep.clock.now < 140
    assert asleep.w.api._slot.holder() is None and asleep.w.api._state == 'idle' and gg.lending() is False
    assert set(sl.REACH_DEADLINE.values()) == {None}


def test_goggles_that_wake_up_in_time_are_opened(asleep, base):
    asleep.wakes = 60.0
    ask(base)
    gg.Door(base).look()
    assert answer(base)['state'] == 'ready' and len(asleep.switched) == 1


def test_the_panels_own_check_waits_as_before(asleep):
    """The person sits at this window: no limit."""
    asleep.w.api.check()
    assert len(asleep.switched) == 1 and asleep.switched[0] >= 300


@pytest.fixture
def tab(tmp_path, base, monkeypatch):
    """The window with its tab Goggles -> PC; `did`: what the tab went on to; `during[step]()` runs in that step."""
    import shramko_goggles_link as sl
    from gui.recv import api as recv
    w, did, during = World(tmp_path), [], {}

    def step(name, out=None):
        def f(*_a, **_k):
            did.append(name)
            if name in during:
                during[name]()
            return out
        return f

    def link():
        did.append('source')
        raise RuntimeError('no goggles in a test')
    monkeypatch.setattr(app, 'our_adb', lambda: 'copy.exe')
    monkeypatch.setattr(sl, '_stop_bundled_adb', lambda: None)
    monkeypatch.setattr(analog, 'ACTIVE', w.api)
    s = types.SimpleNamespace(w=w, recv=recv, did=did, during=during, usb={'bus': 'Goggles3-X', 'why': ''})
    s.rx = recv.ReceiveApi(None, None, net_status=lambda: 'needs_setup', net_setup=step('net', {'result': 'cancelled'}),
                           make_source=link, make_adb_source=link, make_screencast=link, service_goggles=step('adb'),
                           normal_goggles=lambda: s.usb, reach_service=step('reach'), tg_present=lambda: False,
                           ffmpeg=lambda: None, folder=tmp_path / 'v', settings_base=tmp_path, platform='win32')
    yield s
    s.rx._close(wait=10)
    if s.rx._reach_thread is not None:
        s.rx._reach_thread.join(10)


@pytest.mark.parametrize('source', ['live', 'screencast'])
def test_start_of_goggles_to_pc_refuses_while_the_goggles_are_opened_for_the_ar_program(tab, source):
    got = []
    tab.w.api._reach = lambda _adb, *_limit: got.append(tab.rx.start({'consent': True, 'source': source}))
    assert gg._lend() is None
    assert got == [{'ok': False, 'message': tab.recv.AR_BUSY, 'detail': ''}] and tab.did == []
    assert gg.lending() is False and tab.recv.working() is False


@pytest.mark.parametrize('step, usb', [('adb', True), ('reach', True), ('net', True), ('net', False), ('net', None)])
def test_the_goggles_are_not_opened_while_goggles_to_pc_is_on_its_way_to_them(tab, step, usb):
    """Its look with adb, its service-mode step, its network step: after that one, without it, and by its own button."""
    got = []
    tab.usb = {'bus': 'Goggles3-X', 'why': ''} if usb else None
    tab.during[step] = lambda: got.append(gg._lend())
    if usb is None:
        tab.rx.setup_network()
    else:
        tab.rx.start({'consent': True})
        if usb:
            tab.rx._reach_thread.join(10)
    assert got and set(got) == {'receiving'} and tab.w.reached == []
    assert stream._receiving() is False
    assert gg._lend() is None and len(tab.w.reached) == 1       # it is over: the goggles can be had


def test_each_of_the_two_marks_itself_before_it_asks_the_other(tab, monkeypatch):
    seen, hold = [], tab.recv._Hold()
    monkeypatch.setattr(gg, 'lending', lambda: seen.append(tab.recv.working()) or True)
    assert tab.rx.start({'consent': True})['message'] == tab.recv.AR_BUSY and seen == [True]
    monkeypatch.undo()
    seen.clear()

    def over():                                                  # Start ends between the two questions: it receives by then
        seen.append(gg.lending())
        hold.claim()
        return False
    monkeypatch.setattr(tab.recv, 'working', over)
    try:
        assert gg._lend() == 'receiving' and seen == [True]
    finally:
        hold.release()


# ---- while the AR program flies ---------------------------------------------------------------------------------------------------

@pytest.fixture
def flight(base):
    """Another process with the lock of a flight, taken as ar.py takes it."""
    (base / 'data' / 'ar' / 'ours.json').write_text('{}', encoding='utf-8')
    code = ('import sys\nf = open(sys.argv[1], "a+b")\nf.seek(0)\n'
            'try:\n    import msvcrt\n    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)\n'
            'except ImportError:\n    import fcntl\n    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)\n'
            'print("has it", flush=True)\nsys.stdin.read()')
    p = subprocess.Popen([sys.executable, '-c', code, str(base / 'data' / 'ar' / 'fly.lock')], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE)
    assert p.stdout.readline().strip() == b'has it'
    yield p
    p.stdin.close()
    p.wait(20)
    p.stdout.close()


@pytest.mark.skipif(os.name != 'nt', reason='the AR program is for Windows')
def test_while_it_flies_start_and_the_panel_refuse_and_afterwards_all_is_ours_again(tmp_path, base, flight):
    import shramko_goggles_link as sl
    w = World(tmp_path)
    assert gg.flying() is True and sl._analog_run_live() is True
    r = w.api.check()
    assert r['code'] == 'lock_held' and w.adb.calls == [] and w.reached == []
    assert w.api.lend('copy.exe') is None                        # its own ask, after the goggles went off and on in the flight
    s = stream.Session(lambda *_a: None)
    r = s.run_session('bridge', [])
    assert r['error']['code'] == 'ar_busy' and not s.busy()
    flight.stdin.close()
    flight.wait(20)                                              # however it ended
    assert gg.flying() is False and sl._analog_run_live() is False
    assert w.api.check()['ok']


@pytest.mark.skipif(os.name != 'nt', reason='the AR program is for Windows')
def test_while_it_flies_goggles_to_pc_refuses_with_the_same_sentence(tmp_path, base, flight):
    from gui.recv import api as recv
    looked = []

    def link():
        looked.append('source')
        raise RuntimeError('no goggles in a test')
    rx = recv.ReceiveApi(None, None, net_status=lambda: 'ready', net_setup=lambda *_a: looked.append('net'), make_source=link,
                         make_adb_source=link, service_goggles=lambda: looked.append('adb'),
                         normal_goggles=lambda: looked.append('usb'), reach_service=lambda *_a, **_k: looked.append('reach'),
                         tg_present=lambda: False, ffmpeg=lambda: None, folder=tmp_path / 'v', settings_base=tmp_path)
    try:
        r = rx.start({'consent': True})
        assert r == {'ok': False, 'message': stream._KNOWN[stream.AR_BUSY_TEXT], 'detail': ''} and looked == []
        assert rx._begin('live', True, False, own=True)['message'] == r['message'] and looked == []   # a flight since Start
        flight.stdin.close()
        flight.wait(20)
        with pytest.raises(RuntimeError):
            rx.start({'consent': True})
        assert 'adb' in looked and looked[-1] == 'source'         # the flight is over: it goes to the goggles again
    finally:
        rx._close(wait=10)


@pytest.mark.skipif(os.name != 'nt', reason='the AR program is for Windows')
@pytest.mark.parametrize('argv', (['--cli'], ['--cli', '--experimental-bridge'], ['--cli', '--experimental-n3-stream'],
                                  ['--cli', '--uninstall']))
def test_while_it_flies_the_console_refuses_with_the_same_sentence(base, flight, monkeypatch, argv):
    import shramko_goggles_link as sl

    class WentOn(Exception):
        pass

    class Hooks:
        instance_guard = staticmethod(lambda _argv: None)

    def went_on(*_a, **_k):
        raise WentOn
    for name in ('start_log', 'sim_cap_leftover', 'display_check_at_start'):
        monkeypatch.setattr(sl, name, lambda *_a: None)
    monkeypatch.setattr(sl, 'assistant_gate', went_on)           # the last step before anything that talks to goggles
    with pytest.raises(sl.Fatal) as e:
        sl.main(argv, Hooks())
    assert str(e.value).splitlines()[0] == stream.AR_BUSY_TEXT
    flight.stdin.close()
    flight.wait(20)
    with pytest.raises(WentOn):
        sl.main(argv, Hooks())


def test_no_note_or_no_lock_is_no_flight(base):
    d = base / 'data' / 'ar'
    assert gg.flying() is False
    (d / 'fly.lock').write_bytes(b'')
    assert gg.flying() is False                                  # the lock file stays between flights
    (d / 'ours.json').write_text('{}', encoding='utf-8')
    assert gg.flying() is False                                  # a crash left the note: the program takes it back itself
    (d / 'fly.lock').unlink()
    assert gg.flying() is False


def test_the_texts_are_the_tables():
    table = json.loads((app.Path(app.__file__).parent / 'ui' / 'i18n' / 'en.json').read_text(encoding='utf-8'))
    for code, text in gg.TEXTS.items():
        assert table['py.argates.goggles_' + code] == text, code
    for code, text in app.TEXTS.items():
        assert table['py.argates.app_' + code] == text, code
    assert table['py.stream.ar_busy'] == stream.AR_BUSY_TEXT and stream._KNOWN[stream.AR_BUSY_TEXT] == 'py.stream.ar_busy'
    assert set(gg.WHY.values()) <= set(gg.TEXTS)


def test_a_build_without_the_ar_program_has_no_flight(tmp_path, base, monkeypatch):
    """The Mac app carries gui/analog.py without gui/argates_goggles.py: the panel works, and its adb server is not kept."""
    import gui
    import shramko_goggles_link as sl
    monkeypatch.setitem(sys.modules, 'gui.argates_goggles', None)
    monkeypatch.delattr(gui, 'argates_goggles')
    from gui.recv import api as recv
    assert analog._ar_flies() is False and sl._analog_run_live() is False and sl._ar_flies() is False and recv._ar_flies() is False
    assert World(tmp_path).api.check()['ok']
