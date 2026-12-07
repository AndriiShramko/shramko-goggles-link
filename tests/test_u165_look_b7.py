"""u165-look B7 (review 3 of B6, 07.12): the film's front comes by itself and never turns mid-film by itself.

Andrey, 07.12: «…чтобы не нужно было пользователя заставлять еще что-то нажимать, чтобы видео корректно открывали.»
- M1: back on the same page after a mid-roll advertisement is the same film: the front is not taken again (a pre-roll
  advertisement still lets the film take its front).
- m1: a stale pose (the stream stalled: goggles asleep or reconnecting) does not set the front; it stays due.
- m6: FRONT_PITCH_MAX is one constant (vr360.view_math), imported by web360.sites.
"""
import threading
import time

import pytest

from test_web360_simpose import SIM_URL, LoopCDP, _event, _send
from vr360 import view_math
from web360 import session, sites


class AdLoopCDP(LoopCDP):
    """LoopCDP whose detect also says whether an advertisement shows (the session's own AD path)."""
    ad = False

    def evaluate(self, expr, timeout=30.0, **_k):
        got = super().evaluate(expr, timeout, **_k)
        if expr.startswith("document.readyState==='complete'?") and self.ad:
            return {'site': None, 'ad': True}
        return got


def _session(monkeypatch, head):
    for name in ('deovr_fullscreen', 'deovr_zoom_min', 'deovr_quality_top', 'deovr_bar'):
        monkeypatch.setattr(sites, name, lambda *a, **k: pytest.fail('DeoVR step on the simulator page'))
    monkeypatch.setattr(session, 'POLL_S', 0.02)
    stats = {'pose_event': threading.Event(),
             'pose': {'yaw': head[0], 'pitch': head[1], 'roll': head[2], 't_dev_us': 1}}
    lines = []
    s = session.Web360Session(SIM_URL, stats, say=lines.append, status_every=1e9)
    s.predict.pose = lambda y, p, r, *a: (y, p, r)        # raw pose: exact numbers below
    return s, stats, lines


def _run(s, steps):
    s.cdp = cdp = AdLoopCDP(s, steps)
    s.state = 'search'
    s._control()
    return cdp


def _head(stats, yaw, pitch=0.0, roll=0.0):
    def step():
        stats['pose'] = {'yaw': yaw, 'pitch': pitch, 'roll': roll, 't_dev_us': 9}
    return step


def test_a_mid_roll_advertisement_keeps_the_films_front(monkeypatch):
    """M1: the film engaged with the head at 30; the head turns to 150 and stays there through a mid-roll
    advertisement; after it the picture is where it was (page yaw 120), no key pressed, nothing turned."""
    s, stats, lines = _session(monkeypatch, (30.0, 0.0, 0.0))
    got = {}

    def ad(on):
        def step():
            s.cdp.ad = on
        return step

    def look(key):
        def step():
            got[key] = _event(_send(s, 150.0, 0.0, 0.0))['yaw']
        return step

    _run(s, [lambda: None, _head(stats, 150.0), look('before'), ad(True), lambda: None, ad(False), lambda: None,
             look('after'), lambda: None])
    assert lines.count(session.AD_LINE) == 1 and lines.count(session.AD_AGAIN_LINE) == 1, lines
    assert got == {'before': 120.0, 'after': 120.0}, got
    assert s.pose_map.yaw0 == 30.0 and s.pose_map.front == 'set'
    assert not [ln for ln in lines if 'reset' in ln]


def test_a_pre_roll_advertisement_lets_the_film_take_its_front(monkeypatch):
    """The advertisement shows before the film's player is found: the front is where the head faces at the film."""
    s, stats, lines = _session(monkeypatch, (30.0, 0.0, 0.0))
    got = []

    def ad(on):
        def step():
            s.cdp.ad = on
        return step

    AdLoopCDP.ad = True             # from the first poll: the class default, the instance turns it off
    try:
        _run(s, [lambda: None, _head(stats, 150.0), ad(False), lambda: None,
                 lambda: got.append(_event(_send(s, 150.0, 0.0, 0.0))['yaw'])])
    finally:
        AdLoopCDP.ad = False
    assert session.AD_LINE in lines and session.AD_AGAIN_LINE not in lines, lines
    assert s.pose_map.yaw0 == 150.0 and got == [0.0]


def test_a_stale_pose_does_not_set_the_front(monkeypatch):
    """m1: at engage the newest pose is 2 s old (the stream stalled): the front stays due; the pump's stale pose does
    not take it either; the first fresh pose does."""
    s, stats, lines = _session(monkeypatch, (-90.0, 0.0, 0.0))
    stats['pose_pt'] = time.perf_counter() - 2.0
    s.cdp = LoopCDP(s, [])
    s._engage(sites.SIM_SITE)
    assert s.state == 'track' and s.pose_map.front == 'due'
    old = stats['pose']
    s._send((old['yaw'], old['pitch'], old['roll'], old), None, stats['pose_pt'])
    assert s.pose_map.front == 'due'
    fresh = {'yaw': 40.0, 'pitch': -5.0, 'roll': 0.0, 't_dev_us': 3}
    s._send((40.0, -5.0, 0.0, fresh), None, time.perf_counter() - 0.02)
    assert s.pose_map.front == 'set' and s.pose_map.yaw0 == pytest.approx(40.0)
    assert _event(s.cdp.nowait[-1][1]['expression']) == {'yaw': 0.0, 'pitch': -5.0, 'roll': 0.0}


def test_a_fresh_pose_at_engage_sets_the_front(monkeypatch):
    """Positive control of m1: a pose 0.1 s old at engage takes the front at once."""
    s, stats, lines = _session(monkeypatch, (-90.0, 0.0, 0.0))
    stats['pose_pt'] = time.perf_counter() - 0.1
    s.cdp = LoopCDP(s, [])
    s._engage(sites.SIM_SITE)
    assert s.pose_map.front == 'set' and s.pose_map.yaw0 == pytest.approx(-90.0)
    assert session.FRONT_POSE_AGE_S == 0.5


def test_front_pitch_max_is_one_constant():
    """m6: defined in vr360.view_math only; web360.sites uses that object."""
    assert sites.FRONT_PITCH_MAX is view_math.FRONT_PITCH_MAX == 60.0
    import inspect
    assert 'FRONT_PITCH_MAX =' not in inspect.getsource(sites)
