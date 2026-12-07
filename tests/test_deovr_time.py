"""DeoVR time (owner 05.12.2026: "Было бы хорошо узнать, сколько они там времени проводят"): the 360 session counts how
long its browser was open and how long a DeoVR player turned with the head (web360.session.DeoVRTime); after a Watch
DeoVR 360 click a watcher waits for THAT session to end and sends the seconds in one GET (gui/goggles.deovr_watch,
time_path). Our own PCs (SHRAMKO_GOGGLES_LINK_TEST_PC=1) mark both GETs with &t=1. No network, no browser, no device.
"""
import pytest

from gui import jsapi as js
from test_gui_goggles import FakeSession, make_api
from test_gui_web360_args import Conn


class Clock:
    def __init__(self, t=0.0):
        self.t = t

    def __call__(self):
        return self.t


def test_deovr_time_counts_open_and_head_tracked_seconds():
    from web360.session import DeoVRTime
    c = Clock()
    d = DeoVRTime(clock=c)
    assert d.seconds() == (0, 0)                        # before the start
    d.track_on('deovr')                                 # no start yet: nothing
    d.start(); c.t = 5.0
    d.track_on('youtube')                               # another site is not DeoVR time
    c.t = 10.0
    d.track_on('deovr'); c.t = 70.0
    d.track_off()                                       # 60 s of a DeoVR video with head tracking
    c.t = 100.0
    d.track_on('deovr'); d.track_on('deovr')            # twice: the first start counts
    c.t = 130.0
    assert d.seconds() == (130, 90)                     # still tracking: counted up to now
    c.t = 150.5
    d.end()
    assert d.seconds() == (150, 110)
    c.t = 999.0
    d.track_on('deovr')                                 # after the end: nothing more
    assert d.seconds() == (150, 110)
    d.end()                                             # twice: the first end counts
    assert d.seconds() == (150, 110)


def test_track_never_exceeds_open():
    from web360.session import DeoVRTime
    c = Clock()
    d = DeoVRTime(clock=c)
    d.start(); d.track_on('deovr'); c.t = 30.0
    d.track_s = 500.0                                   # a broken clock step cannot report more than the session
    assert d.seconds() == (30, 30)


def test_session_wires_the_timer():
    from web360.session import DeoVRTime, Web360Session
    s = Web360Session('deovr', lambda: None, headless=True, say=lambda line: None)
    assert isinstance(s.deovr_time, DeoVRTime) and s.deovr_time.t0 is None
    c = Clock(1.0)
    s.deovr_time = DeoVRTime(clock=c)
    s.deovr_time.start(); s.deovr_time.track_on('deovr'); c.t = 21.0
    s._disengage()                                      # leaving the player (navigation, an advertisement) stops it
    assert s.deovr_time.track_t0 is None and s.deovr_time.track_s == 20.0 and s.state == 'search'


def test_time_path_exact_and_bounded():
    from gui.goggles import time_path
    assert time_path('1.6.2', 127.9, 94) == '/go/deovr-time?from=goggles-app&v=1.6.2&open=127&track=94'
    assert time_path('1.6.2', 60, 600) == '/go/deovr-time?from=goggles-app&v=1.6.2&open=60&track=60'
    assert time_path('1.6.2', -5, -1) == '/go/deovr-time?from=goggles-app&v=1.6.2&open=0&track=0'
    assert time_path('1.6 rc&x', 1, 1) == '/go/deovr-time?from=goggles-app&v=1.6%20rc%26x&open=1&track=1'
    assert js.DEOVR_TIME_PATH.startswith('/go/deovr-time?from=goggles-app')


@pytest.mark.parametrize('value, marked', [('1', True), (' 1 ', True), ('0', False), ('', False), ('yes', False), (None, False)])
def test_own_pc_marks_both_gets(monkeypatch, value, marked):
    from gui.goggles import TEST_PC_ENV, count_path, time_path
    if value is None:
        monkeypatch.delenv(TEST_PC_ENV, raising=False)
    else:
        monkeypatch.setenv(TEST_PC_ENV, value)
    assert count_path('1.6.2').endswith('&t=1') is marked
    assert time_path('1.6.2', 10, 5).endswith('&t=1') is marked
    assert count_path('1.6.2').startswith('/go/deovr?from=goggles-app&v=1.6.2')


def test_send_count_takes_the_time_path():
    from gui.goggles import send_count
    Conn.made = []
    assert send_count('1.6.2', connect=Conn, path='/go/deovr-time?from=goggles-app&v=1.6.2&open=1&track=0') == 302
    assert Conn.made[0].requests[0][:2] == ('GET', '/go/deovr-time?from=goggles-app&v=1.6.2&open=1&track=0')
    assert Conn.made[0].closed


class FakeWeb360:
    def __init__(self, clock):
        from web360.session import DeoVRTime
        self.alive = True
        self.deovr_time = DeoVRTime(clock=clock)
        self.deovr_time.start()


def _world(script):
    """A fake session list driven by `script(step, clock, sessions)`, called on every sleep."""
    clock, sessions, sent, steps = Clock(), [], [], [0]

    def sleep(s):
        clock.t += s
        steps[0] += 1
        script(steps[0], clock, sessions)
    return clock, sessions, sent, sleep


def test_watch_waits_for_this_clicks_session_and_sends_once_after_it_ended():
    from gui.goggles import deovr_watch
    old = object()                                      # a session open before the click (no timer): never this one
    box = {}

    def script(step, clock, sessions):
        if step == 3:
            box['s'] = FakeWeb360(clock)
            sessions.append(box['s'])
        if step == 5:
            box['s'].deovr_time.track_on('deovr')
        if step == 9:
            box['s'].deovr_time.end()
            box['s'].alive = False
    clock, sessions, sent, sleep = _world(script)
    sessions.append(old)
    got = deovr_watch('1.6.2', before={id(old)}, sessions=lambda: list(sessions), send=sent.append, poll_s=10.0,
                      appear_s=120.0, clock=clock, sleep=sleep)
    # appeared at t=30, tracked from t=50, ended at t=90: open 60, track 40
    assert got == (60, 40)
    assert sent == ['/go/deovr-time?from=goggles-app&v=1.6.2&open=60&track=40']


def test_watch_ends_when_the_session_leaves_the_list():
    from gui.goggles import deovr_watch

    def script(step, clock, sessions):
        if step == 1:
            sessions.append(FakeWeb360(clock))
        if step == 4:
            sessions.clear()                            # Web360Link._close removed it (stop joined the thread)
    clock, sessions, sent, sleep = _world(script)
    got = deovr_watch('1.6.2', sessions=lambda: list(sessions), send=sent.append, poll_s=1.0, clock=clock, sleep=sleep)
    assert got == (3, 0) and len(sent) == 1


def test_no_session_no_get():
    from gui.goggles import deovr_watch
    clock, sessions, sent, sleep = _world(lambda *a: None)
    assert deovr_watch('1.6.2', sessions=lambda: list(sessions), send=sent.append, poll_s=1.0, appear_s=5.0,
                       clock=clock, sleep=sleep) is None
    assert sent == [] and clock.t <= 6.0


def test_a_failing_send_never_raises():
    from gui.goggles import deovr_watch

    def script(step, clock, sessions):
        if step == 1:
            s = FakeWeb360(clock); s.alive = False
            sessions.append(s)

    def boom(path):
        raise OSError('no network')
    clock, sessions, sent, sleep = _world(script)
    assert deovr_watch('1.6.2', sessions=lambda: list(sessions), send=boom, poll_s=1.0, clock=clock, sleep=sleep) is None


def test_window_starts_the_watch_only_for_a_started_deovr_session():
    watched = []
    api, session = make_api([], count=lambda v: None, version='1.6.2', time_watch=lambda v, before: watched.append((v, before)))
    assert api.watch_web360('deovr', None)['ok'] is True
    api.watch_web360('youtube', None)
    api.watch_web360('https://deovr.com/x', None)
    assert len(watched) == 1 and watched[0][0] == '1.6.2' and isinstance(watched[0][1], set)
    api2, _ = make_api([], session=FakeSession(result=js.fail('busy', 'A session is already running.')), count=lambda v: None,
                       time_watch=lambda v, before: watched.append(v))
    api2.watch_web360('deovr', None)
    assert len(watched) == 1                            # refused: no watch


@pytest.fixture(autouse=True)
def _browser_already_used(monkeypatch):
    """The first-browser hint depends on this machine's profile (a fresh CI runner has none); these tests are about the time watch."""
    from gui import goggles
    monkeypatch.setattr(goggles, '_browser_not_used_yet', lambda: False)


def test_a_failing_watch_start_never_stops_the_session():
    def boom(v, before):
        raise RuntimeError('no thread')
    api, session = make_api([], count=lambda v: None, version='1.6.2', time_watch=boom)
    assert api.watch_web360('deovr', None) == js.ok(kind='web360') and session.calls[0][0] == 'web360'


def test_injected_count_never_starts_the_real_watcher(monkeypatch):
    import gui.goggles as g
    started = []
    monkeypatch.setattr(g, 'start_deovr_watch', lambda v, before: started.append(v))
    api, _ = make_api([], count=lambda v: None, version='1.6.2')       # a test's count: the real watcher stays off
    api.watch_web360('deovr', None)
    assert started == []
