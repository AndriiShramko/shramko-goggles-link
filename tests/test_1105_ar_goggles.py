"""The goggles between this window and the AR program (gui/argates_goggles.py): the ask, the answer, who has them when.
Fakes only: no goggles, no adb, no USB."""
import json
import os
import subprocess
import sys
import threading
import time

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
    w.api._reach = lambda adb: order.append(('reach', w.api._slot.holder() is w.api, w.api._state))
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

    def breaks(_adb):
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
