"""Lane u166-8k: an 8K 60 fps film stutters in the goggles (laptop L36-7: 36 % of the film's frames dropped at a
165 Hz screen, 6 % at 60 Hz). The heavy-film mode lowers only the refresh of the 360 screen to the lowest mode that
still shows every film frame, once per program, and the owner's mode comes back at the end; plus the hidden
measurement knob SHRAMKO_STREAM_FPS_CAP.

Every Windows call goes to a fake user32 / kernel32 (the real backend refuses to switch inside pytest). No browser,
no adb, no USB, no goggles.
"""
import json
import os
import sys
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, 'eyepiece-pc'), ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pytest  # noqa: E402

import eyepiece_pc as ep_pc  # noqa: E402
from gui import stream  # noqa: E402
from web360 import display as d  # noqa: E402
from web360 import session as ws  # noqa: E402
from web360 import videoq  # noqa: E402

D1 = '\\\\.\\DISPLAY1'
# the laptop tester L36-7 after the 1.6.4 size switch: 1920x1080 at 165 Hz; its panel also offers 60 and 120 Hz
LAPTOP_1080 = [(1280, 720, 60), (1920, 1080, 60), (1920, 1080, 120), (1920, 1080, 165)]
LAPTOP_1440 = LAPTOP_1080 + [(2560, 1440, 60), (2560, 1440, 165)]


class FakeUser32:
    def __init__(self, cur, modes):
        self.mon = dict(cur=cur, modes=list(modes), registry=cur)
        self.calls = []
        self.refuse = None

    def EnumDisplaySettingsW(self, name, i, ref):
        if name != D1:
            return 0
        if i == d.ENUM_CURRENT:
            m = self.mon['cur']
        elif i < len(self.mon['modes']):
            m = self.mon['modes'][i]
        else:
            return 0
        dm = ref._obj
        dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency = m
        dm.dmBitsPerPel = 32
        return 1

    def ChangeDisplaySettingsExW(self, name, ref, hwnd, flags, lparam):
        if ref is None:
            self.calls.append('registry')
            self.mon['cur'] = self.mon['registry']
            return 0
        dm = ref._obj
        want = (dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency)
        self.calls.append(want)
        if self.refuse is not None:
            return self.refuse
        self.mon['cur'] = want
        return 0


class FakeKernel32:
    def SetConsoleCtrlHandler(self, handler, add):
        return 1


@pytest.fixture
def state(tmp_path, monkeypatch):
    path = str(tmp_path / 'web360-display.json')
    monkeypatch.setattr(ep_pc, 'DISPLAY_STATE_PATH', path)
    monkeypatch.setattr(ep_pc, '_DISPLAY_STARTUP', [])
    return path


def _args(**k):
    a = SimpleNamespace(web360='deovr', web360_display='auto', display=ep_pc.DdaOutput(0, name=D1),
                        display_kernel32=FakeKernel32(), match_display=False, display_kept=False,
                        capture_follows_refresh=True)
    for key, v in k.items():
        setattr(a, key, v)
    return a


def _pick(cur, modes, fps):
    m = d.choose_film(d.Mode(*cur, 32), [d.Mode(*m, 32) for m in modes], fps)
    return m and m[:3]


# ---- the choice: the lowest refresh that still shows every film frame, the size never changes --------------------

@pytest.mark.parametrize('cur, modes, fps, want', [
    ((1920, 1080, 165), LAPTOP_1080, 59.94, (1920, 1080, 60)),      # the laptop, the 8K 60 fps film
    ((1920, 1080, 165), LAPTOP_1080 + [(1920, 1080, 50)], 50.1, (1920, 1080, 50)),   # a 50 fps film: 50 Hz
    ((1920, 1080, 165), LAPTOP_1080, 50, (1920, 1080, 60)),         # no 50 Hz mode: the next one up
    ((1920, 1080, 165), [(1920, 1080, 59), (1920, 1080, 60), (1920, 1080, 165)], 60, (1920, 1080, 60)),
    ((1920, 1080, 60), LAPTOP_1080, 60, None),                      # already at the film's rate
    ((1920, 1080, 165), [(1920, 1080, 165), (1280, 720, 60)], 60, None),   # 60 Hz only at another size: no
    ((1920, 1080, 165), LAPTOP_1080, None, None),                   # film rate unknown
], ids=['laptop', '50fps', 'no-50hz', '59-or-60', 'already', 'other-size-only', 'unknown'])
def test_choice(cur, modes, fps, want):
    assert _pick(cur, modes, fps) == want


def test_heavy_reading_rule():
    assert videoq.heavy({'ok': True, 'film': 59.9, 'dropped': 0.36})
    assert not videoq.heavy({'ok': True, 'film': 59.9, 'dropped': 0.06})      # the 60 Hz state of the laptop
    assert not videoq.heavy({'ok': True, 'film': 30.0, 'dropped': 0.40})      # a 30 fps film is never heavy
    assert not videoq.heavy({'ok': False, 'film': None, 'dropped': None})


# ---- the session: two heavy readings ~20 s apart ask once ---------------------------------------------------------

def _reading(film, dropped, secs=6.0):
    total = round(film * secs)
    return {'dt': secs, 'c0': 10.0, 'c1': 10.0 + secs, 'q0': [0, 0], 'q1': [total, round(total * dropped)],
            'paused': False, 'ended': False, 'seeking': False, 'ready': 4, 'rate': 1, 'w': 7680, 'h': 3840,
            'mime': 'video/mp4; codecs="hvc1"', 'src': 'blob'}


class PageCDP:
    dead = False

    def __init__(self, reads):
        self.reads = list(reads)

    def evaluate(self, expr, timeout=30.0, **_k):
        if expr == videoq.START_JS:
            return {'w': 7680, 'h': 3840}
        if expr == videoq.READ_JS:
            return self.reads.pop(0) if len(self.reads) > 1 else self.reads[0]
        return None

    def send_nowait(self, method, params=None, session_id=None):
        return 1


def _run_session(reads, until=130.0, on=True):
    asked, lines = [], []
    clock = [0.0]
    s = ws.Web360Session('deovr', {}, say=lines.append, status_every=1e9,
                         heavy_film=(lambda fps, dropped: asked.append((clock[0], fps, dropped))) if on else None)
    s.cdp = PageCDP(reads)
    s._vq = videoq.Measure(0.0, confirm=s._film_wanted())
    while clock[0] <= until:
        s._video_tick(clock[0])
        clock[0] += ws.POLL_S
    return asked, lines


def test_heavy_60fps_film_asks_once_about_20_s_after_engaging():
    asked, lines = _run_session([_reading(60, 0.36)])
    assert len(asked) == 1, asked
    t, fps, dropped = asked[0]
    assert 20.0 <= t <= 35.0 and round(fps) == 60 and round(dropped, 2) == 0.36
    assert sum(x.startswith('web360 video: 3840p film 60/s') for x in lines) >= 2


def test_no_ask_for_a_30fps_film_a_light_film_or_one_heavy_reading():
    assert _run_session([_reading(30, 0.40)])[0] == []                   # 30 fps: decodes fully on the laptop
    assert _run_session([_reading(60, 0.06)])[0] == []                   # the 60 Hz state: 6 %
    assert _run_session([_reading(60, 0.36), _reading(60, 0.03)])[0] == []   # the player settled: no switch


def test_mode_off_keeps_the_minute_schedule():
    asked, lines = _run_session([_reading(60, 0.36)], until=70.0, on=False)
    assert asked == [] and sum(x.startswith('web360 video:') for x in lines) == 2    # at ~7 s and ~67 s


# ---- the sender: switch once, restore on exit, the note --------------------------------------------------------------

def test_switch_once_and_the_165_hz_mode_comes_back(monkeypatch, state):
    u = FakeUser32((1920, 1080, 165), LAPTOP_1080)
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    lines = []
    a = _args()
    assert ep_pc.web360_display_switch(a, lines.append) is False and u.calls == []     # 1080p 165 Hz: kept
    assert ep_pc.heavy_film_on(a)
    assert ep_pc.web360_heavy_film(a, 59.94, 0.36, lines.append) is True
    assert u.calls == [(1920, 1080, 60)]
    assert ('the 60 fps film loses 36 % of its frames' in lines[-1]
            and 'goes from 1920x1080 at 165 Hz to 1920x1080 at 60 Hz' in lines[-1]
            and 'comes back when the session ends' in lines[-1])
    note = json.load(open(state, encoding='utf-8'))
    assert note['before'][:3] == [1920, 1080, 165] and note['set'][:3] == [1920, 1080, 60]
    assert ep_pc.web360_heavy_film(a, 59.94, 0.36, lines.append) is False and u.calls == [(1920, 1080, 60)]
    ep_pc.web360_stop(a)
    assert u.mon['cur'] == (1920, 1080, 165) and 'back at 1920x1080 at 165 Hz' in lines[-1]
    assert not os.path.exists(state)


def test_on_top_of_the_size_switch_the_owners_mode_comes_back(monkeypatch, state):
    u = FakeUser32((2560, 1440, 165), LAPTOP_1440)
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    lines = []
    a = _args()
    assert ep_pc.web360_display_switch(a, lines.append) is True and u.mon['cur'] == (1920, 1080, 165)
    assert ep_pc.web360_heavy_film(a, 60, 0.34, lines.append) is True and u.mon['cur'] == (1920, 1080, 60)
    assert json.load(open(state, encoding='utf-8'))['before'][:3] == [2560, 1440, 165]
    ep_pc.web360_stop(a)
    assert u.mon['cur'] == (2560, 1440, 165) and 'back at 2560x1440 at 165 Hz' in lines[-1]


def test_killed_session_the_next_start_puts_165_hz_back(monkeypatch, state):
    u = FakeUser32((1920, 1080, 165), LAPTOP_1080)
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    a = _args()
    assert ep_pc.web360_heavy_film(a, 60, 0.36, lambda line: None) is True
    lines = []
    assert d.restore_stale(d.Win32Display(u), state, say=lines.append, pid=1, alive=lambda pid: False) is True
    assert u.mon['cur'] == (1920, 1080, 165) and not os.path.exists(state)


def test_refused_refresh_keeps_the_mode_and_drops_the_note(monkeypatch, state):
    u = FakeUser32((1920, 1080, 165), LAPTOP_1080)
    u.refuse = -2
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    lines = []
    a = _args()
    assert ep_pc.web360_heavy_film(a, 60, 0.36, lines.append) is False
    assert u.mon['cur'] == (1920, 1080, 165) and not a.web360_display_hold.active and not os.path.exists(state)
    assert 'did not change the refresh' in lines[-1]


class LandsAt120(FakeUser32):
    """Windows says yes to 60 Hz, the screen shows 120 Hz (the reported mode differs from the one picked)."""

    def ChangeDisplaySettingsExW(self, name, ref, hwnd, flags, lparam):
        code = super().ChangeDisplaySettingsExW(name, ref, hwnd, flags, lparam)
        if self.mon['cur'] == (1920, 1080, 60):
            self.mon['cur'] = (1920, 1080, 120)
        return code


def test_m1_refresh_not_taken_on_top_of_the_size_switch_keeps_the_size_switch(monkeypatch, state):
    u = LandsAt120((2560, 1440, 165), LAPTOP_1440)
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    lines = []
    a = _args()
    assert ep_pc.web360_display_switch(a, lines.append) is True
    assert ep_pc.web360_heavy_film(a, 60, 0.34, lines.append) is False
    hold = a.web360_display_hold
    assert u.mon['cur'] == (1920, 1080, 165) and hold.active and hold.target[:3] == (1920, 1080, 165)
    note = json.load(open(state, encoding='utf-8'))
    assert note['before'][:3] == [2560, 1440, 165] and note['set'][:3] == [1920, 1080, 165]
    assert 'the refresh is back at 1920x1080 at 165 Hz' in lines[-1]
    ep_pc.web360_stop(a)
    assert u.mon['cur'] == (2560, 1440, 165) and not os.path.exists(state)


class ExitDuringSwitch(FakeUser32):
    """The exit restore (web360_stop / atexit / deadman, another thread) runs while Windows changes the refresh."""
    hold = None
    landed_first = False

    def ChangeDisplaySettingsExW(self, name, ref, hwnd, flags, lparam):
        film = ref is not None and ref._obj.dmDisplayFrequency == 60
        if film and not self.landed_first:
            self.hold.restore()
        code = super().ChangeDisplaySettingsExW(name, ref, hwnd, flags, lparam)
        if film and self.landed_first:
            self.hold.restore()
        return code


def test_m3_no_film_switch_after_the_exit_restore(monkeypatch, state):
    u = FakeUser32((1920, 1080, 165), LAPTOP_1080)
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    a = _args()
    assert ep_pc.web360_display_switch(a, lambda line: None) is False      # 1080p 165: the hold exists, not held
    ep_pc.web360_stop(a)                                                     # the run ends (a no-op restore)
    assert ep_pc.web360_heavy_film(a, 60, 0.36) is False
    assert u.calls == [] and u.mon['cur'] == (1920, 1080, 165) and not os.path.exists(state)


@pytest.mark.parametrize('start, landed_first', [((1920, 1080, 165), False), ((1920, 1080, 165), True),
                                                 ((2560, 1440, 165), False), ((2560, 1440, 165), True)],
                         ids=['1080-before', '1080-after', 'size-switch-before', 'size-switch-after'])
def test_m3_exit_restore_during_the_switch_the_owners_mode_wins(monkeypatch, state, start, landed_first):
    u = ExitDuringSwitch(start, LAPTOP_1440)
    u.landed_first = landed_first
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    lines = []
    a = _args()
    ep_pc.web360_display_switch(a, lines.append)
    u.hold = a.web360_display_hold
    assert ep_pc.web360_heavy_film(a, 60, 0.36, lines.append) is False
    assert u.mon['cur'] == start and not u.hold.active and not os.path.exists(state)
    ep_pc.web360_stop(a)
    assert u.mon['cur'] == start


def test_m7_a_mode_changed_by_somebody_else_is_said_and_left(monkeypatch, state):
    u = FakeUser32((2560, 1440, 165), LAPTOP_1440)
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    lines = []
    a = _args()
    assert ep_pc.web360_display_switch(a, lines.append) is True
    u.mon['cur'] = (1920, 1080, 120)                         # another program changed the refresh
    assert ep_pc.web360_heavy_film(a, 60, 0.36, lines.append) is False
    assert u.calls == [(1920, 1080, 165)] and u.mon['cur'] == (1920, 1080, 120)
    assert 'changed by something else during the session (now 1920x1080 at 120 Hz)' in lines[-1]


class Killed(BaseException):
    pass


class DiesInTheSwitch(FakeUser32):
    """The process is killed while Windows changes the refresh: the note is written, 60 Hz never lands."""

    def ChangeDisplaySettingsExW(self, name, ref, hwnd, flags, lparam):
        if ref is not None and ref._obj.dmDisplayFrequency == 60:
            raise Killed()
        return super().ChangeDisplaySettingsExW(name, ref, hwnd, flags, lparam)


def test_m2_killed_before_the_refresh_lands_the_next_start_puts_the_owners_mode_back(monkeypatch, state):
    u = DiesInTheSwitch((2560, 1440, 165), LAPTOP_1440)
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    a = _args()
    assert ep_pc.web360_display_switch(a, lambda line: None) is True
    with pytest.raises(Killed):
        ep_pc.web360_heavy_film(a, 60, 0.36, lambda line: None)
    assert u.mon['cur'] == (1920, 1080, 165) and json.load(open(state, encoding='utf-8'))['set'][2] == 60
    lines = []
    assert d.restore_stale(d.Win32Display(u), state, say=lines.append, pid=1, alive=lambda pid: False) is True
    assert u.mon['cur'] == (2560, 1440, 165) and not os.path.exists(state)
    assert 'left at 1920x1080 at 165 Hz' in lines[-1]


def test_m2_a_note_without_prev_set_and_a_damaged_prev_set(monkeypatch, state):
    u = FakeUser32((1920, 1080, 120), LAPTOP_1440)
    for extra, want in (({}, False), ({'prev_set': [1920, 1080, 120]}, 'damaged')):
        note = dict(monitor=D1, before=[2560, 1440, 165, 32], set=[1920, 1080, 60, 32], pid=0, **extra)
        json.dump(note, open(state, 'w', encoding='utf-8'))
        lines = []
        assert d.restore_stale(d.Win32Display(u), state, say=lines.append) is False
        assert u.mon['cur'] == (1920, 1080, 120) and not os.path.exists(state)
        assert (want == 'damaged') == any('damaged' in x for x in lines)


def test_m4_no_switch_when_the_capture_does_not_follow_the_refresh(monkeypatch, state):
    u = FakeUser32((1920, 1080, 165), LAPTOP_1080)
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    lines = []
    a = _args(capture_follows_refresh=False)
    assert ep_pc.web360_heavy_film(a, 60, 0.36, lines.append) is False
    assert u.calls == [] and 'does not follow a lower refresh' in lines[-1] and not os.path.exists(state)


def test_m4_which_capture_follows_the_refresh(monkeypatch):
    import inspect
    monkeypatch.setattr(ep_pc, 'CAPTURE_AT_REFRESH', True)
    mon = ep_pc.DdaOutput(0, name=D1)
    a = SimpleNamespace(web360='deovr', source='desktop')
    assert ep_pc.capture_follows_refresh(a, 'ddagrab', mon)
    assert not ep_pc.capture_follows_refresh(a, 'gdigrab', mon)                     # the probe fallback
    assert not ep_pc.capture_follows_refresh(SimpleNamespace(web360='deovr', source='test'), 'ddagrab', mon)
    assert not ep_pc.capture_follows_refresh(SimpleNamespace(web360=None), 'ddagrab', mon)
    monkeypatch.setattr(ep_pc, 'CAPTURE_AT_REFRESH', False)
    assert not ep_pc.capture_follows_refresh(a, 'ddagrab', mon)
    # the session sets it for the capture it runs (no session harness here: the line is checked in the source)
    assert 'args.capture_follows_refresh = capture_follows_refresh(args, capture, display)' in inspect.getsource(
        ep_pc.session)


# ---- review m5: the exit paths of a film switch on the not-held path (no 1.6.4 size switch before it) --------------

class RecKernel32:
    def __init__(self):
        self.handlers = []

    def SetConsoleCtrlHandler(self, handler, add):
        self.handlers.append(handler)
        return 1


class FakeDeadman:
    def __init__(self):
        self.steps = []

    def add_before_exit(self, step):
        self.steps.append(step)

    def remove_before_exit(self, step):
        self.steps.remove(step)


@pytest.mark.parametrize('way', ['atexit', 'console-close'])
def test_m5_ctrl_c_and_console_close_restore_after_a_film_switch(monkeypatch, state, way):
    if way == 'console-close' and sys.platform != 'win32':
        pytest.skip('the console-close handler is Windows only (ctypes.WINFUNCTYPE)')
    import atexit
    registered = []
    monkeypatch.setattr(atexit, 'register', registered.append)
    monkeypatch.setattr(d, '_deadman', lambda: None)
    u = FakeUser32((1920, 1080, 165), LAPTOP_1080)
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    k = RecKernel32()
    a = _args(display_kernel32=k)
    assert ep_pc.web360_display_switch(a, lambda line: None) is False
    assert registered == [] and k.handlers == []
    assert ep_pc.web360_heavy_film(a, 60, 0.36, lambda line: None) is True and u.mon['cur'] == (1920, 1080, 60)
    hold = a.web360_display_hold
    assert registered == [hold.restore]
    assert len(k.handlers) == (1 if sys.platform == 'win32' else 0)     # the console handler exists on Windows only
    if way == 'atexit':
        registered[0]()
    else:
        assert k.handlers[0](d.CTRL_CLOSE_EVENT) == 0      # no deadman: the handler restores within its budget
    assert u.mon['cur'] == (1920, 1080, 165) and not hold.active and not os.path.exists(state)


def test_m5_the_deadman_exit_restores_after_a_film_switch(monkeypatch, state):
    import atexit
    monkeypatch.setattr(atexit, 'register', lambda fn: None)
    dm = FakeDeadman()
    monkeypatch.setattr(d, '_deadman', lambda: dm)
    u = FakeUser32((1920, 1080, 165), LAPTOP_1080)
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    a = _args()
    assert ep_pc.web360_heavy_film(a, 60, 0.36, lambda line: None) is True
    hold = a.web360_display_hold
    assert dm.steps == [hold._exit_step]
    dm.steps[0]()                                            # deadman's step after the goggles' stop request
    assert u.mon['cur'] == (1920, 1080, 165) and dm.steps == [] and not os.path.exists(state)


def test_m5_refused_refresh_on_top_of_the_size_switch_keeps_the_size_switch_and_its_note(monkeypatch, state):
    u = FakeUser32((2560, 1440, 165), LAPTOP_1440)
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    lines = []
    a = _args()
    assert ep_pc.web360_display_switch(a, lines.append) is True
    u.refuse = -2
    assert ep_pc.web360_heavy_film(a, 60, 0.36, lines.append) is False
    hold = a.web360_display_hold
    assert u.mon['cur'] == (1920, 1080, 165) and hold.active and hold.target[:3] == (1920, 1080, 165)
    note = json.load(open(state, encoding='utf-8'))
    assert note['before'][:3] == [2560, 1440, 165] and note['set'][:3] == [1920, 1080, 165]
    u.refuse = None
    ep_pc.web360_stop(a)
    assert u.mon['cur'] == (2560, 1440, 165) and not os.path.exists(state)


@pytest.mark.parametrize('choice', [dict(web360_display='keep'), dict(web360_display='size'),
                                    dict(match_display=True), dict(display_kept=True)],
                         ids=['keep', 'size', 'match-display', 'no-match-display'])
def test_an_explicit_display_choice_is_never_lowered(monkeypatch, state, choice):
    u = FakeUser32((1920, 1080, 165), LAPTOP_1080)
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    a = _args(**choice)
    assert not ep_pc.heavy_film_on(a)
    assert ep_pc.web360_heavy_film(a, 60, 0.36) is False and u.calls == []


def test_options_size_and_no_match_display(monkeypatch):
    import web360.browser
    monkeypatch.setattr(web360.browser, 'find_browser', lambda: 'C:/fake/chrome.exe')
    a = ep_pc.parse_args(['--web360', '--web360-display=size'])
    assert a.web360_display == 'size' and not ep_pc.heavy_film_on(a)
    assert ep_pc.heavy_film_on(ep_pc.parse_args(['--web360']))
    b = ep_pc.parse_args(['--web360', '--no-match-display'])
    assert b.match_display is False and b.display_kept is True and not ep_pc.heavy_film_on(b)


def test_the_session_gets_the_callback_only_when_the_mode_is_on(monkeypatch):
    got = []

    class Fake:
        def __init__(self, target, pose, **kw):
            got.append(kw.get('heavy_film'))

        def start(self):
            return True

        def stop(self):
            pass
    monkeypatch.setattr(ep_pc, 'WEB360_FACTORY', Fake)
    monkeypatch.setattr(ep_pc, '_WEB360_OPEN', [object()])
    for a in (_args(), _args(web360_display='size')):
        ep_pc.Web360Link(a, lambda line: None).picture({})
    assert callable(got[0]) and got[1] is None


# ---- the window: one notice ------------------------------------------------------------------------------------------

class Rec:
    def __init__(self):
        self.events = []

    def _emit(self, name, payload):
        self.events.append((name, payload))


def test_window_gets_one_heavy_film_notice_and_the_english_text_exists():
    rec = Rec()
    ev = stream.Events(rec, 'web360')
    line = d.FILM_LINE % (60, 36, D1, '1920x1080 at 165 Hz', '1920x1080 at 60 Hz')
    ev.line('12:00:01 ' + line)
    ev.line(line)
    notes = [p for n, p in rec.events if n == 'notice']
    assert len(notes) == 1 and notes[0]['id'] == 'heavy_film' and (notes[0]['n'], notes[0]['fps'],
                                                                     notes[0]['dropped']) == (60, 60, 36)
    en = json.load(open(os.path.join(ROOT, 'gui', 'ui', 'i18n', 'en.json'), encoding='utf-8'))
    assert all(p in en['video360.heavy_film'] for p in ('{fps}', '{dropped}', '{hz}'))


# ---- SHRAMKO_STREAM_FPS_CAP ---------------------------------------------------------------------------------------

@pytest.mark.parametrize('cap, hz, want', [(None, 165, 100), ('60', 165, 60), ('80', 60, 60), ('abc', 165, 100),
                                           ('5', 165, 100)],
                         ids=['unset', 'cap-60-at-165hz', 'refresh-60-wins', 'not-a-number', 'out-of-range'])
def test_stream_fps_cap(monkeypatch, cap, hz, want):
    monkeypatch.setattr(ep_pc, 'display_mode', lambda display: (1920, 1080, hz))
    monkeypatch.setattr(ep_pc, '_FPS_CAP_SAID', [])
    if cap is None:
        monkeypatch.delenv(ep_pc.FPS_CAP_ENV, raising=False)
    else:
        monkeypatch.setenv(ep_pc.FPS_CAP_ENV, cap)
    lines = []
    a = SimpleNamespace(web360='deovr', source='desktop')
    assert ep_pc.capture_rate(a, 'ddagrab', 0, 100, lines.append) == want
    if want == 60 and hz == 165:
        assert ep_pc.FPS_CAP_ENV in lines[-1] and a.refresh_lowered == (100, 60)
    assert ep_pc.capture_rate(a, 'ddagrab', 0, want, lines.append) == want     # the next start re-reads it
