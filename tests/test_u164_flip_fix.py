"""u164-flip fix stage after review HOLD (06.12). m2: the first pose after `PoleSafe.reset()` (the web360 pump resets it
after every pause) takes its branch from the face direction. Before, a head past straight down went out raw (the
goggles' flipped branch) and the next pose stepped to the face branch: a one-pose view step of the distance past the
pole (3 deg past: ~3 deg, 35 deg past: ~30 deg once the head came back into the pole zone)."""
import math
import threading
import time

import pytest

from vr360 import view_math as vm
from web360 import predict, session, sites

MAX_EXCESS = 1.0    # deg: the view may move this much more than the head between two poses
STILL = 30          # poses the head holds still past the pole after the reset
MAX_SPREAD = 0.5    # deg: how far the view may wander meanwhile (before: slewing to the face branch, ~the distance past)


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


def _rise(past):
    """The head `past` deg beyond straight down (face -11, nod plane 1 deg off vertical), still for STILL poses, then
    rising slowly (3 s) to level."""
    face, side = vm.rotation_matrix(-11.0, 0.0, 0.0), vm.rotation_matrix(0.0, 0.0, 1.0)
    start = -90.0 - past
    return [_mul(face, _mul(side, vm.rotation_matrix(0.0, start * (1 + math.cos(math.pi * k / 300)) / 2, 0.0)))
            for k in [0] * STILL + list(range(301))]


def _excess(head, views):
    return max(_rot_angle(views[k - 1], views[k]) - _rot_angle(head[k - 1], head[k]) for k in range(1, len(views)))


def _spread(views):
    return max(_rot_angle(views[0], v) for v in views[:STILL])


@pytest.mark.parametrize('past', [3.0, 20.0, 35.0])
def test_first_pose_after_reset_past_the_pole_takes_the_face_branch(past):
    head = _rise(past)
    pole = vm.PoleSafe()
    for _ in range(3):
        pole.feed(-11.0, 0.0, 0.0)
    pole.reset()
    views = []
    for m in head:
        y, p, r = pole.feed(*_goggles(m))
        views.append(vm.rotation_matrix(y, max(-90.0, min(90.0, p)), r))    # the consumers clamp the pitch
    assert _excess(head, views) <= MAX_EXCESS and _spread(views) <= MAX_SPREAD


@pytest.mark.parametrize('past', [3.0, 35.0])
def test_web360_pause_ending_past_the_pole_no_view_step(past):
    """The real session path: level poses, R, then a pause (the pump resets prediction and PoleSafe) that ends while
    the head is past straight down."""
    head = _rise(past)
    s = session.Web360Session('https://deovr.com/00ypyv', {'pose_event': threading.Event(), 'pose': None},
                              say=lambda *_: None, status_every=1e9)
    s.predict = predict.Predict('0', say=lambda *_: None)

    class Rec:
        got = []

        def set(self, yaw, pitch, roll=0.0, extra=''):
            self.got.append((yaw, pitch, roll))

    a = Rec()
    t = 10 ** 10
    assert s._send((-11.0, 0.0, 0.0, {'t_dev_us': t}), adapter=a, pt=time.perf_counter())
    s._key('recentre')
    s.predict.reset()       # what the pump does after a pause (session.py, state != 'track')
    s.pole.reset()
    a.got.clear()
    for k, m in enumerate(head):
        y, p, r = _goggles(m)
        assert s._send((y, p, r, {'t_dev_us': t + 3000000 + k * 10000}), adapter=a, pt=time.perf_counter())
    sy, sp, sr = sites.HEAD_TO_SITE
    views = [vm.rotation_matrix(sy * y, sp * p, sr * r) for y, p, r in a.got]
    assert _excess(head, views) <= MAX_EXCESS and _spread(views) <= MAX_SPREAD


def test_level_first_pose_after_reset_passes_raw():
    pole = vm.PoleSafe()
    for a in ((-11.0, -5.0, 3.0), (170.0, 59.9, -40.0), (20.0, -50.0, 100.0), (0.0, 10.0, 179.0)):
        pole.reset()
        assert pole.feed(*a) == a
