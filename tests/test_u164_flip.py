"""u164-flip (lead 34, 06.12): looking far down, the view must not jump. S1o on the owner's laptop: the goggles'
yaw and roll turned by ~180 when the head went past straight down (an Euler branch flip at the pole; the rotation
itself is continuous), and the PC's per-angle math (R pitch zero, prediction) turned that into a visible jump.
Fixture: tests/data/u164_flip_s1o_lookdown.csv, cut from the S1o web360 pose log (a second level, the look-down
phase with two passes beside the pole and a 450 ms hole, a second level)."""
import math
import os
import re
import threading
import time

import pytest

from vr360 import player as vplayer
from vr360 import view_math as vm
from vr360.pose_predict import PosePredictor
from web360 import predict, session, sites

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'u164_flip_s1o_lookdown.csv')
SLOW = 2.0          # deg of head rotation between two poses (100 Hz): "the head moves slowly"
MAX_STEP = 20.0     # deg: the most yaw or roll may move between two poses of a slow head
MAX_EXCESS = 5.0    # deg: the view may move this much more than the head between two poses


def _rot_angle(a, b):
    """Angle in degrees between two rotation matrices (own copy: the chain tests also run on the code before)."""
    tr = sum(a[k][i] * b[k][i] for i in range(3) for k in range(3))
    return math.degrees(math.acos(max(-1.0, min(1.0, (tr - 1.0) / 2.0))))


def _load():
    out = []
    with open(FIXTURE, encoding='utf-8') as f:
        for line in f:
            if line.startswith('#') or line.startswith('t_dev_us'):
                continue
            t, y, p, r = line.strip().split(',')
            out.append((int(t), float(y), float(p), float(r)))
    return out


POSES = _load()
RAW = [(y, p, r) for _, y, p, r in POSES]
HEAD = [vm.rotation_matrix(*a) for a in RAW]
HEAD_STEP = [0.0] + [_rot_angle(HEAD[k - 1], HEAD[k]) for k in range(1, len(HEAD))]


def _feed(seq):
    f = vm.PoleSafe()
    return [f.feed(*a) for a in seq]


def _steps(seq):
    """[(k, yaw step, roll step)] for the poses where the head moved slowly."""
    return [(k, abs(vm.wrap180(seq[k][0] - seq[k - 1][0])), abs(vm.wrap180(seq[k][2] - seq[k - 1][2])))
            for k in range(1, len(seq)) if HEAD_STEP[k] < SLOW]


def _forward(a):
    m = vm.rotation_matrix(*a)
    return (m[0][2], m[1][2], m[2][2])


def _angle(u, v):
    return math.degrees(math.acos(max(-1.0, min(1.0, sum(x * y for x, y in zip(u, v))))))


def test_the_fixture_has_the_flip():
    assert len(POSES) == 657 and min(p for _, p, _ in RAW) < -89.0
    assert max(max(s[1], s[2]) for s in _steps(RAW)) > 80.0             # raw: yaw and roll swing at a slow head
    assert sum(1 for _, p, r in RAW if p < -60.0 and abs(r) > 150.0) > 200  # past straight down: roll ~180


def test_no_yaw_or_roll_jump_while_the_head_is_slow():
    out = _feed(RAW)
    worst = max(_steps(out), key=lambda s: max(s[1], s[2]))
    assert max(worst[1], worst[2]) <= MAX_STEP, worst
    # the view direction from the angles is continuous: it moves with the head (no more than the hold allows)
    fo = [_forward(a) for a in out]
    excess = max(_angle(fo[k - 1], fo[k]) - HEAD_STEP[k] for k in range(1, len(fo)) if HEAD_STEP[k] < SLOW)
    assert excess <= 2.0
    # and the angles are still the head: the same rotation within the hold's bound
    err = max(_rot_angle(vm.rotation_matrix(*a), h) for a, h in zip(out, HEAD))
    assert err <= vm.POLE_MAX_ERR
    # past straight down (pitch beyond -90) the yaw stays near the face direction, the level yaw (-12 before, -17
    # after); 3 deg from the pole on it is within -8..-21 on these poses, raw it was 166..172
    past = [a for a in out if a[1] < -90.0]
    assert len(past) > 300 and all(-25.0 < a[0] < -5.0 for a in past if a[1] < -93.0)


def test_poses_away_from_the_pole_are_unchanged():
    out = _feed(RAW)
    level = [(a, b) for a, b in zip(RAW, out) if abs(a[1]) < vm.POLE_ZONE]
    assert len(level) > 150 and all(a == b for a, b in level)
    # a worn head looking down to -85 and back slowly, small roll: the same angles all the way (no hold)
    sweep = [(10.0 + 5.0 * math.sin(k / 30.0), -85.0 * math.sin(math.pi * k / 400.0), 3.0 * math.cos(k / 50.0))
             for k in range(401)]
    for a, b in zip(sweep, _feed(sweep)):
        assert abs(vm.wrap180(a[0] - b[0])) < 0.01 and abs(a[1] - b[1]) < 0.01 and abs(vm.wrap180(a[2] - b[2])) < 0.01


def test_pole_fade_and_lead_pitch():
    assert vm.pole_fade(0.0) == 1.0 and vm.pole_fade(-59.9) == 1.0 and vm.pole_fade(90.0) < 1e-9
    assert vm.pole_fade(-100.0) == 0.0
    assert vm.lead_pitch(85.0, 10.0) == 90.0 and vm.lead_pitch(-85.0, -10.0) == -90.0
    # past the pole: the lead never goes further past it, back towards level it goes
    assert vm.lead_pitch(-100.0, -2.0) == -100.0 and vm.lead_pitch(-100.0, 5.0) == -95.0


class _Rec:
    def __init__(self):
        self.got = []

    def set(self, yaw, pitch, roll=0.0, extra=''):
        self.got.append((yaw, pitch, roll))


def _excess(views, idx):
    """Largest view step beyond the head's own step, over the poses `idx` (fixture indices)."""
    return max(_rot_angle(views[j - 1], views[j]) - HEAD_STEP[idx[j]] for j in range(1, len(views)))


@pytest.mark.parametrize('predict_ms', ['50', '0'])
def test_web360_view_does_not_jump_looking_down(predict_ms):
    """The real session path (`_send`: pose -> prediction -> PoseMap with the R pitch zero -> the site): a worn
    head whose level reads 10 deg down, R pressed there, then the S1o look-down. Before u164-flip: 14 deg jumps."""
    t0 = POSES[0][0]
    s = session.Web360Session('https://deovr.com/00ypyv', {'pose_event': threading.Event(), 'pose': None},
                              say=lambda *_: None, status_every=1e9)
    s.predict = predict.Predict(predict_ms, say=lambda *_: None)
    a = _Rec()
    assert s._send((RAW[0][0], -10.0, 0.0, {'t_dev_us': t0 - 2000000}), adapter=a, pt=time.perf_counter())
    s._key('recentre')
    assert s.pose_map.pitch0 == pytest.approx(-10.0)
    a.got.clear()
    for (t, y, p, r) in POSES:
        assert s._send((y, p, r, {'t_dev_us': t}), adapter=a, pt=time.perf_counter())
    sy, sp, sr = sites.HEAD_TO_SITE
    views = [vm.rotation_matrix(sy * y, sp * p, sr * r) for y, p, r in a.got]   # site -> head convention
    assert len(views) == len(POSES)
    assert all(-90.0 <= p <= 90.0 for _, p, _ in a.got)
    assert _excess(views, range(len(POSES))) <= MAX_EXCESS


def test_vr360_view_does_not_jump_looking_down():
    """The 360 player's path (`_take_pose` -> prediction 50 ms -> Recenter with the R pitch zero)."""
    p3 = object.__new__(vplayer.Player360)
    if hasattr(vm, 'PoleSafe'):
        p3._pole = vm.PoleSafe()
    p3._predictor = PosePredictor()
    p3._recenter = vm.Recenter()
    p3._last_pose = None
    p3._last_pose_t = 0.0
    p3._pose_rx = []
    p3.predict_ms = 50.0
    t0 = POSES[0][0]
    p3._take_pose({'t_dev_us': t0 - 2000000, 'yaw': RAW[0][0], 'pitch': -10.0, 'roll': 0.0}, 0.0, 0.0)
    p3._recenter.reset()
    p3._view_pose(0.0)
    assert p3._recenter.pitch0 == pytest.approx(-10.0)
    views = []
    for (t, y, p, r) in POSES:
        mono = (t - t0) / 1e6 + 10.0
        p3._take_pose({'t_dev_us': t, 'yaw': y, 'pitch': p, 'roll': r}, mono, mono)
        views.append(vm.rotation_matrix(*p3._view_pose(mono)))
    assert _excess(views, range(len(POSES))) <= MAX_EXCESS


# ---- F4: what the pages get from the fixed angles ----

def _site_angles():
    """Site angles of the fixed chain for the fixture (no prediction, R at a level that reads -10 deg)."""
    pole, pm = vm.PoleSafe(), sites.PoseMap()
    pm.recentre(RAW[0][0], -10.0)
    return [pm.site(*pole.feed(*a)) for a in RAW]


def _w3c(alpha, beta, gamma):
    """W3C deviceorientation rotation Z-X'-Y'' (the DeoVR gyroscope fallback's convention)."""
    def rx(t):
        c, s = math.cos(t), math.sin(t)
        return ((1, 0, 0), (0, c, -s), (0, s, c))

    def ry(t):
        c, s = math.cos(t), math.sin(t)
        return ((c, 0, s), (0, 1, 0), (-s, 0, c))

    def rz(t):
        c, s = math.cos(t), math.sin(t)
        return ((c, -s, 0), (s, c, 0), (0, 0, 1))
    d = math.radians
    return rz(d(alpha)), rx(d(beta)), ry(d(gamma))


def _mul3(*ms):
    out = ms[0]
    for m in ms[1:]:
        out = tuple(tuple(sum(out[i][k] * m[k][j] for k in range(3)) for j in range(3)) for i in range(3))
    return out


def _to_euler(y, p, r):
    """Python copy of `sites.DeoVRGyro.JS` g.toEuler (site angles -> alpha, beta, gamma)."""
    rz, rx, ry = _w3c(y, p, r)
    rx90 = _w3c(0, 90, 0)[1]
    m = _mul3(rz, rx, ry, rx90)
    b0 = math.degrees(math.asin(max(-1.0, min(1.0, m[2][1]))))
    want = 90 + p
    b = b0 if abs(b0 - want) <= abs(180 - b0 - want) else 180 - b0
    cb = math.cos(math.radians(b))
    if abs(cb) < 1e-6:
        return None
    a = math.degrees(math.atan2(-m[0][1] / cb, m[1][1] / cb))
    gm = math.degrees(math.atan2(-m[2][0] / cb, m[2][2] / cb))
    return a % 360.0, b - 360.0 if b > 180 else b, gm, m


def test_sim_contract_and_deovr_get_the_view_of_the_fixed_angles():
    site = _site_angles()
    assert all(-180.0 <= y <= 180.0 and -90.0 <= p <= 90.0 and -180.0 <= r <= 180.0 for y, p, r in site)
    # the simulator's contract event: head angles back from the site angles, the same rotation as view_math renders
    sy, sp, sr = sites.HEAD_TO_SITE
    worst = 0.0
    for y, p, r in site:
        js = sites.sim_event_js(y, p, r)
        got = [float(x) for x in re.search(r'yaw:(\S+?),pitch:(\S+?),roll:(\S+?),', js).groups()]
        worst = max(worst, _rot_angle(vm.rotation_matrix(*got), vm.rotation_matrix(sy * y, sp * p, sr * r)))
    assert worst < 0.01
    # DeoVR fallback (gyroscope): its alpha, beta, gamma compose back to the rotation it was given, on every pose
    worst = 0.0
    for y, p, r in site:
        e = _to_euler(y, p, r)
        if e is None:
            continue
        rz, rx, ry = _w3c(*e[:3])
        worst = max(worst, _rot_angle(_mul3(rz, rx, ry), e[3]))
    assert worst < 1e-4         # degrees (acos of the trace resolves ~1e-6)
    # DeoVR direct: alpha = yaw, beta = 90 + pitch, gamma = roll, continuous at a slow head and beta within 0..180
    direct = [(y % 360.0, 90.0 + p, r) for y, p, r in site]
    assert all(0.0 <= b <= 180.0 for _, b, _ in direct)
    worst = max(max(abs(vm.wrap180(direct[k][0] - direct[k - 1][0])), abs(vm.wrap180(direct[k][2] - direct[k - 1][2])))
                for k in range(1, len(direct)) if HEAD_STEP[k] < SLOW)
    assert worst <= MAX_STEP
