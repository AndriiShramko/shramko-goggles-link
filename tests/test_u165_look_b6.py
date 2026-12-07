"""u165-look B6 (lead 36 after the worn check L36-4, 07.12): like Oculus Quest, the user presses nothing.

- Up/down and tilt always follow gravity: no pitch zero anywhere (R, Shift+R, the start, a new film, the simulator).
- The front (yaw zero) comes by itself whenever head tracking comes on for a film (`Web360Session._engage`: a new film
  or page, a reload after a player error; B7: not back on the same page after a mid-roll advertisement), taken in the head's continuous yaw
  (`sites.PoseMap.head`); with the head near straight down or up then (|pitch| >= 60) it is provisional and the first
  pose under 60 takes it again.
- R is optional and turns the front only, as Quest's recentre; the simulator's R / Shift+R the same; the 360 player's R
  the same.

L36-4 run 2 (Andrey wearing Goggles 3 on DeoVR, candidate 1.6.5 no. 1 = b66eff5's pose path): the tester pressed R at
GO+20 s with his head at pitch -87.6; that became the pitch zero, and from then on the level head saw the page ~87 deg
higher: 17 picture jumps > 20 deg while the head moved < 2 deg, |page pitch - head pitch| at level median 86.7.
Andrey: «Нахрена какие-то центрирования нажимать? Я знаю, что в Oculus Quest всегда видео работает корректно.»
"""
import statistics

import pytest

import u165_replay as rp
from test_web360_simpose import _engaged, _event, _send
from web360 import session, sites

LEVEL_DEG = 15.0        # head level: |raw pitch| <= 15 (the tester's 1276 rows of L36-4 after the R)
LEVEL_MEDIAN_DEG = 2.0  # page pitch = head pitch at level: median |page pitch - head pitch|
# the live DeoVR path (direct, 60 ms ahead) and the others the same head reaches
L364_PATHS = ('web360 deovr predict@60', 'web360 deovr raw', 'web360 youtube predict@60', 'web360 predict@60',
              'web360 raw', 'vr360 predict@60', 'vr360 raw')
NADIR_R = (-125.3892, -87.6236, 110.0076)       # the head when the tester pressed R (L36-4, 14:21:25.99)

_FX = {}


def _l364():
    if not _FX:
        _FX['l364'] = rp.load('l364')
    return _FX['l364']


def test_l364_fixture_is_the_r_at_the_nadir():
    fx = _l364()
    assert fx.recentre == pytest.approx(NADIR_R)
    assert len(fx.rows) == 6496 and sum(1 for row in fx.rows if abs(row[3]) <= LEVEL_DEG) == 1276


# A page that takes yaw / pitch numbers only (DeoVR gyroscope fallback, the simulator): the head bent far past straight
# down (raw pitch -48 roll -178, i.e. ~130 deg below level) has no jump-free numbers there (review 35 M1, the
# topology of the angles); measured on this fixture with the R yaw only (= no R at all for these steps): 15 each.
# Not the R's: a yaw-only front is a constant turn. Bound = the measured count (must not grow).
YAW_PITCH_JUMPS = {'web360 predict@60': 15, 'web360 raw': 15}


@pytest.mark.parametrize('path', L364_PATHS)
def test_r_at_the_nadir_as_pressed_moves_no_picture_and_keeps_the_pitch(path):
    """b66eff5 (web360 deovr predict@60): 17 jumps, level median 86.7 deg (the tester's replay, the same here)."""
    fx = _l364()
    out = rp.views(fx, path)
    found = rp.jumps(fx, path, out=out)
    sp = rp.SITE_TO_HEAD[1] if path.startswith('web360') else 1.0
    d = [abs(sp * out[k][1] - row[3]) for k, row in enumerate(fx.rows) if abs(row[3]) <= LEVEL_DEG]
    assert len(found) <= YAW_PITCH_JUMPS.get(path, 0) and statistics.median(d) <= LEVEL_MEDIAN_DEG, (
        '%s: %d picture jumps over %.0f deg (%s); level |page pitch - head pitch| median %.1f max %.1f' % (
            path, len(found), rp.JUMP_DEG, rp.describe(fx, found, 3), statistics.median(d), max(d)))


# ---- R: the front only ----

def test_r_turns_the_front_only_and_says_so(monkeypatch):
    s, cdp, lines = _engaged(monkeypatch, head=(30.0, 4.0, 1.0))
    _send(s, 42.0, -14.0, 1.5)                     # worn: the head 14 deg down
    s._key('recentre')
    assert lines[-1] == session.FRONT_LINE == 'web360: front reset (turn only; up/down and tilt follow gravity)'
    assert _event(_send(s, 42.0, -14.0, 1.5)) == {'yaw': 0.0, 'pitch': -14.0, 'roll': 1.5}
    assert _event(_send(s, 52.0, 0.0, 0.0)) == {'yaw': 10.0, 'pitch': 0.0, 'roll': 0.0}
    for ln in (session.KEYS_LINE, session.SIM_ON_LINE, session.__doc__, sites.PoseMap.__doc__):
        assert 'turn only' in ln, ln


def test_r_near_straight_down_takes_the_heading_of_the_continuous_head(monkeypatch):
    """The L36-4 R: the front = the continuous head's yaw (the top of the head), at once; the pitch stays gravity's."""
    s, cdp, lines = _engaged(monkeypatch, head=(30.0, 4.0, 1.0))
    _send(s, *NADIR_R)
    s._key('recentre')
    assert s.pose_map.yaw0 == pytest.approx(sites.PoseMap.head(*NADIR_R)[0])
    assert not hasattr(s.pose_map, 'pitch0')
    hy = s.pose_map.yaw0
    assert _event(_send(s, hy + 20.0, -50.0, 0.0)) == {'yaw': pytest.approx(20.0, abs=1e-3), 'pitch': -50.0, 'roll': 0.0}


# ---- the front by itself ----

def _again(s, head):
    """Head tracking comes on again for the next film (a new film or page, a reload after a player error: every one
    is `_disengage` then `_engage`; the same page after a mid-roll advertisement keeps its front: test_u165_look_b7)."""
    s.pose_source['pose'] = {'yaw': head[0], 'pitch': head[1], 'roll': head[2], 't_dev_us': 5}
    s._disengage()
    s._engage(sites.SIM_SITE)
    assert s.state == 'track'


def test_the_front_comes_by_itself_at_each_head_tracking_on(monkeypatch):
    s, cdp, lines = _engaged(monkeypatch, head=(30.0, -10.0, 1.0))
    assert _event(_send(s, 30.0, -10.0, 1.0)) == {'yaw': 0.0, 'pitch': -10.0, 'roll': 1.0}
    assert _event(_send(s, 100.0, 5.0, 0.0))['yaw'] == 70.0
    _again(s, (100.0, 5.0, 0.0))                    # the next film: its front is where the head faces now
    assert _event(_send(s, 100.0, 5.0, 0.0)) == {'yaw': 0.0, 'pitch': 5.0, 'roll': 0.0}
    _again(s, (-170.0, -20.0, 0.0))
    assert _event(_send(s, 175.0, -20.0, 0.0)) == {'yaw': pytest.approx(-15.0), 'pitch': -20.0, 'roll': 0.0}
    assert not [ln for ln in lines if 'reset' in ln]       # nobody pressed anything


@pytest.mark.parametrize('pole', [-1.0, 1.0], ids=['down', 'up'])
def test_the_front_waits_while_the_head_is_near_straight_down_or_up(monkeypatch, pole):
    s, cdp, lines = _engaged(monkeypatch, head=(30.0, 0.0, 0.0))
    head = (-125.4, pole * 87.6, 110.0)
    _again(s, head)
    provisional = sites.PoseMap.head(*head)[0]      # the continuous heading, until the head comes away from the pole
    assert s.pose_map.yaw0 == pytest.approx(provisional)
    for y, p in ((-120.0, 80.0), (-100.0, 70.0), (-90.0, 61.0)):
        _send(s, y, pole * p, 0.0)
        assert s.pose_map.yaw0 == pytest.approx(provisional), (y, p)
    assert _event(_send(s, 40.0, pole * 59.0, 0.0)) == {'yaw': 0.0, 'pitch': pole * 59.0, 'roll': 0.0}
    assert _event(_send(s, 50.0, pole * 10.0, 0.0)) == {'yaw': 10.0, 'pitch': pole * 10.0, 'roll': 0.0}
    _send(s, 60.0, pole * 85.0, 0.0)               # back near the pole: the front stays
    assert _event(_send(s, 70.0, 0.0, 0.0))['yaw'] == 30.0


def test_r_while_the_front_waits_is_final(monkeypatch):
    s, cdp, lines = _engaged(monkeypatch, head=(30.0, 0.0, 0.0))
    _again(s, NADIR_R)
    _send(s, *NADIR_R)
    s._key('recentre')
    y0 = s.pose_map.yaw0
    _send(s, 40.0, -30.0, 0.0)
    assert s.pose_map.yaw0 == y0


def test_pose_map_has_no_pitch_zero_and_takes_no_nan_front():
    pm = sites.PoseMap()
    assert pm.site(0.0, -14.0, 1.5)[1] == pytest.approx(-14.0)
    pm.recentre(20.0)
    assert pm.site(20.0, -14.0, 1.5) == (pytest.approx(0.0), pytest.approx(-14.0), pytest.approx(1.5))
    pm.front_due()
    assert pm.follow_front(float('nan'), 0.0) is False and pm.follow_front(5.0, float('nan')) is False
    assert pm.yaw0 == 20.0
    assert pm.follow_front(5.0, 0.0) is True and pm.yaw0 == 5.0
    assert pm.follow_front(9.0, 0.0) is False and pm.yaw0 == 5.0


# ---- the 360 player ----

def _pose(p3, head, t):
    p3._take_pose({'t_dev_us': t, 'yaw': head[0], 'pitch': head[1], 'roll': head[2]}, t / 1e6, t / 1e6)
    return p3._view_pose(t / 1e6)


def test_the_player_r_turns_the_front_only():
    p3 = rp.new_player(0.0)
    assert _pose(p3, (10.0, -14.0, 1.5), 1000000) == pytest.approx((0.0, -14.0, 1.5))    # start: front, gravity
    assert p3.handle_key('r') is not False
    assert _pose(p3, (40.0, -14.0, 1.5), 1010000) == pytest.approx((0.0, -14.0, 1.5))    # R: front only
    assert _pose(p3, (50.0, 0.0, 0.0), 1020000) == pytest.approx((10.0, 0.0, 0.0))


def test_the_player_start_near_a_pole_takes_the_front_under_60():
    p3 = rp.new_player(0.0)
    _pose(p3, NADIR_R, 1000000)
    _pose(p3, (-100.0, -70.0, 0.0), 1010000)
    assert _pose(p3, (40.0, -59.0, 0.0), 1020000) == pytest.approx((0.0, -59.0, 0.0))
    assert _pose(p3, (50.0, -10.0, 0.0), 1030000) == pytest.approx((10.0, -10.0, 0.0))
    assert p3.handle_key('r') is not False                         # R near the pole: final at once
    _pose(p3, NADIR_R, 1040000)
    y = _pose(p3, (40.0, -30.0, 0.0), 1050000)[0]
    assert _pose(p3, (50.0, -30.0, 0.0), 1060000)[0] == pytest.approx(y + 10.0)
