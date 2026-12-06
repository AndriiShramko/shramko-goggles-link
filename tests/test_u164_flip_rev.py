"""Review of u164-flip (06.12): a head that goes more than 30 deg past the goggles' straight down leaves the pole zone
(raw |pitch| < POLE_ZONE) on the flipped branch (yaw + 180, roll ~180). PoleSafe then hands the raw flipped angles
through again, while one pose earlier its own output was clamped to straight down by the consumer: the view jumps by
the head's distance past the pole minus 90 (about 30 deg at the zone border, 40 with R at a level that reads -10,
up to 57 with prediction). Before u164-flip the same bend with no R and no prediction had no jump at all.
Expected to FAIL on the lane head 81294c1 and to PASS on the code before it (a regression, not a negative control)."""
import math

import pytest

from vr360 import player as vplayer
from vr360 import view_math as vm
from vr360.pose_predict import PosePredictor
from web360 import sites

MAX_EXCESS = 5.0    # deg: the view may move this much more than the head between two poses (as test_u164_flip)


def _mul(a, b):
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def _goggles(m):
    """The goggles' angles of a rotation (R = Ry Rx Rz, pitch = asin within +-90): the raw branch."""
    p = math.degrees(math.asin(max(-1.0, min(1.0, m[1][2]))))
    y = math.degrees(math.atan2(m[0][2], m[2][2]))
    n = _mul(vm.rotation_matrix(0.0, -p, 0.0), _mul(vm.rotation_matrix(-y, 0.0, 0.0), m))
    return y, p, math.degrees(math.atan2(n[0][1], n[0][0]))


def _rot_angle(a, b):
    tr = sum(a[k][i] * b[k][i] for i in range(3) for k in range(3))
    return math.degrees(math.acos(max(-1.0, min(1.0, (tr - 1.0) / 2.0))))


def _bend(peak):
    """A slow bend (6 s) from level to `peak` deg below level and back, face -11, the nod plane 1 deg off vertical."""
    face, side = vm.rotation_matrix(-11.0, 0.0, 0.0), vm.rotation_matrix(0.0, 0.0, 1.0)
    return [_mul(face, _mul(side, vm.rotation_matrix(0.0, -peak * math.sin(math.pi * k / 600), 0.0)))
            for k in range(601)]


def _excess(head, views):
    return max(_rot_angle(views[k - 1], views[k]) - _rot_angle(head[k - 1], head[k]) for k in range(1, len(views)))


@pytest.mark.parametrize('peak', [125.0, 140.0])
def test_web360_site_view_no_jump_bending_far_past_straight_down(peak):
    head = _bend(peak)
    pole, pm = (vm.PoleSafe() if hasattr(vm, 'PoleSafe') else None), sites.PoseMap()
    pm.recentre(-11.0)
    sy, sp, sr = sites.HEAD_TO_SITE
    views = []
    for m in head:
        a = _goggles(m)
        y, p, r = pm.site(*(pole.feed(*a) if pole else a))
        views.append(vm.rotation_matrix(sy * y, sp * p, sr * r))
    assert _excess(head, views) <= MAX_EXCESS


def test_vr360_view_no_jump_bending_far_past_straight_down():
    head = _bend(140.0)
    p3 = object.__new__(vplayer.Player360)
    if hasattr(vm, 'PoleSafe'):
        p3._pole = vm.PoleSafe()
    p3._predictor = PosePredictor()
    p3._recenter = vm.Recenter()
    p3._last_pose = None
    p3._last_pose_t = 0.0
    p3._pose_rx = []
    p3.predict_ms = 0.0
    views = []
    for k, m in enumerate(head):
        y, p, r = _goggles(m)
        p3._take_pose({'t_dev_us': 10 ** 10 + k * 10000, 'yaw': y, 'pitch': p, 'roll': r}, k / 100.0, k / 100.0)
        views.append(vm.rotation_matrix(*p3._view_pose(k / 100.0)))
    assert _excess(head, views) <= MAX_EXCESS
