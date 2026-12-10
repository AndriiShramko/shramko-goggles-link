"""u165-look stage C adversary (review 35): head paths a few degrees off the three fixtures.

The singular circle of `view_math.head_pose` (the blend vector of forward and up heading is zero) sits at |raw pitch|
61.7, |roll| 180: the head bent 28.3 deg past straight down (or past straight up). The owner's own heads went 26.3
(lp4) and 27.0 (run2) deg past straight down, nearest pose 3.9 / 4.3 deg from the circle. These tests replay the
owner's motion with the goggles sitting 2 deg lower on the face, slow nods past the poles, and the vr360 player after R
taken while looking down; each counts acceptance-1 jumps (view step > 20 deg while the head moved < 2 deg) with the
lane's own harness (`tests/u165_replay.py`). Every head pose is built as a rotation in the goggles' convention and
read back as the goggles' own numbers (pitch in [-90, 90]) by an own inverse, so nothing here leans on product code.
"""
import math

import pytest

import u165_replay as rp

DT_US = 10000            # 100 Hz, the goggles' pose rate
T0_US = 10_000_000


def _angles(m):
    """(yaw, pitch, roll) with rp.head_matrix(yaw, pitch, roll) == m, pitch in [-90, 90]: the goggles' numbers."""
    fx, fy, fz = m[0][2], m[1][2], m[2][2]
    y = math.degrees(math.atan2(fx, fz))
    p = math.degrees(math.atan2(fy, math.hypot(fx, fz)))
    f = rp.head_matrix(y, p, 0.0)
    rz = tuple(tuple(sum(f[k][i] * m[k][j] for k in range(3)) for j in range(3)) for i in range(3))
    return y, p, math.degrees(math.atan2(rz[0][1], rz[0][0]))


def _fixture(name, mats, recentre=None):
    rows = [(T0_US + k * DT_US, 0.0) + _angles(m) for k, m in enumerate(mats)]
    return rp.Fixture(name, rows, recentre)


def _lin(a, b, n):
    return [a + (b - a) * k / (n - 1) for k in range(n)]


def _worn_lower(fx, deg):
    """The same head motion with the goggles pitched `deg` lower on the face (a head-frame offset)."""
    off = rp.head_matrix(0.0, -deg, 0.0)
    rows = [(t, a) + _angles(rp._mul(rp.head_matrix(y, p, r), off)) for t, a, y, p, r in fx.rows]
    rc = _angles(rp._mul(rp.head_matrix(*fx.recentre), off)) if fx.recentre else None
    return rp.Fixture(fx.name, rows, rc)


def _report(fx, found):
    k, vs, hs = max(found, key=lambda e: e[1])
    return '%d jumps, max %.1f deg at k=%d (raw pitch %.1f roll %.1f, head step %.2f deg)' % (
        len(found), vs, k, fx.rows[k][3], fx.rows[k][4], hs)


def test_own_inverse_is_exact():
    """The helper itself: the goggles' numbers read back give the same rotation, also past the pole."""
    for yaw, th, rho in ((20, -40, 0), (20, -118, 5), (-150, 75, -170), (0, -90, 30), (33, 130, 0)):
        m = rp.head_matrix(yaw, th, rho)
        y, p, r = _angles(m)
        assert -90.0 <= p <= 90.0
        assert rp.rot_angle(rp.head_matrix(y, p, r), m) < 1e-6


@pytest.mark.parametrize('name,path', [('run2', 'web360 raw'), ('run2', 'web360 predict'), ('lp4', 'web360 raw')])
def test_owner_motion_with_the_goggles_2_deg_lower_does_not_jump(name, path):
    """B1: the owner's motion (the fixtures pass) with the goggles sitting 2 deg lower on the face. On e5287dd
    run2 web360 raw: 5 jumps, max 70.8 deg at raw pitch -61.7 roll -170.6 with the head moving 0.22 deg (1.6.3 on
    the same input: 0 jumps); lp4: 2 jumps, max 22.7."""
    fx = _worn_lower(rp.load(name), 2.0)
    found = rp.jumps(fx, path)
    assert not found, '%s %s, goggles 2 deg lower: %s' % (name, path, _report(fx, found))


@pytest.mark.parametrize('roll', [0.0, 5.0, 20.0])
def test_slow_nod_30_deg_past_straight_down_does_not_jump_the_page(roll):
    """B1: a slow nod (20 deg/s, 0.2 deg per pose) from 40 deg down to 30 deg past straight down, head roll 0 / 5 /
    20. On e5287dd the page steps 180 / 112 / 30 deg at raw pitch -61.6 (the owner went 26-27 deg past)."""
    fx = _fixture('nod', [rp.head_matrix(20.0, th, roll) for th in _lin(-40.0, -120.0, 401)])
    found = rp.jumps(fx, 'web360 raw')
    assert not found, 'nod past straight down, roll %.0f: %s' % (roll, _report(fx, found))


def test_lying_back_30_deg_past_straight_up_does_not_jump_the_page():
    """B1, the upper pole: lying on the back and tilting the head back 30 deg past the ceiling (20 deg/s). On e5287dd
    the page steps 180 deg at raw pitch +61.6."""
    fx = _fixture('lie', [rp.head_matrix(0.0, th, 0.0) for th in _lin(40.0, 120.0, 401)])
    found = rp.jumps(fx, 'web360 raw')
    assert not found, 'lying back past straight up: %s' % _report(fx, found)


def test_player_after_r_looking_down_nod_past_does_not_jump():
    """B1 on the 360 player: R taken while looking 20 deg down (pitch zero -20), then a slow nod to 30 deg past
    straight down. The pitch zero tilts about the axis square to the continuous yaw, which turns 180 at the circle:
    on e5287dd the view steps 40.2 deg (= 2 x 20) at raw pitch -61.6, head 0.2 deg."""
    fx = _fixture('rnod', [rp.head_matrix(20.0, th, 0.0) for th in _lin(-40.0, -120.0, 401)], (20.0, -20.0, 0.0))
    found = rp.jumps(fx, 'vr360 raw')
    assert not found, 'vr360 after R at -20, nod past: %s' % _report(fx, found)
