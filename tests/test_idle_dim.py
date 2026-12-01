"""Stage 8 idle dim: scripted input and pose timelines."""
import eyepiece_pc
from health import IdleWatch


class Timeline:
    """Input idle seconds as a function of the current time: input events at the given times."""

    def __init__(self, inputs):
        self.inputs = inputs
        self.now = 0.0

    def idle(self):
        last = max([t for t in self.inputs if t <= self.now], default=0.0)
        return self.now - last


def drive(watch, tl, poses, end, step=1.0):
    """poses: function t -> (yaw, pitch) or None (no pose message). Returns times paused changed."""
    changes = []
    t = 0.0
    while t <= end:
        tl.now = t
        p = poses(t)
        if p is not None:
            watch.pose({'yaw': p[0], 'pitch': p[1]}, t)
        if watch.poll(t):
            changes.append((t, watch.paused))
        t += step
    return changes


def noisy_still(t):
    # head on a desk: +-0.8 deg jitter around a fixed pose, wraps around yaw 180
    return (179.5 + 0.8 * ((int(t) * 7919) % 3 - 1), 3.0 + 0.5 * ((int(t) * 104729) % 3 - 1))


def test_dims_after_10_min_still_and_no_input():
    tl = Timeline([0.0])
    w = IdleWatch(10, input_idle_s=tl.idle, log=lambda s: None)
    assert drive(w, tl, noisy_still, 700) == [(600.0, True)]


def test_mouse_resumes_at_once():
    tl = Timeline([0.0, 650.0])
    w = IdleWatch(10, input_idle_s=tl.idle, log=lambda s: None)
    assert drive(w, tl, noisy_still, 700) == [(600.0, True), (650.0, False)]


def test_head_motion_resumes_and_restarts_the_count():
    tl = Timeline([0.0])
    w = IdleWatch(10, input_idle_s=tl.idle, log=lambda s: None)
    poses = lambda t: (179.5, 3.0) if t < 650 else (-176.0, 3.0)  # 4.5 deg across the wrap
    assert drive(w, tl, poses, 1300) == [(600.0, True), (650.0, False), (1250.0, True)]


def test_slow_drift_below_threshold_still_dims_input_keeps_it_on():
    tl = Timeline([float(t) for t in range(0, 1000, 120)])  # a key every 2 min
    w = IdleWatch(10, input_idle_s=tl.idle, log=lambda s: None)
    assert drive(w, tl, noisy_still, 1000) == []


def test_no_pose_or_no_input_info_never_dims():
    tl = Timeline([0.0])
    w = IdleWatch(10, input_idle_s=tl.idle, log=lambda s: None)
    assert drive(w, tl, lambda t: None, 1300) == []
    w2 = IdleWatch(10, input_idle_s=lambda: None, log=lambda s: None)
    assert drive(w2, tl, noisy_still, 1300) == []
    # pose stops arriving (head tracking lost) -> resumes within POSE_FRESH_S
    w3 = IdleWatch(10, input_idle_s=tl.idle, log=lambda s: None)
    assert drive(w3, tl, lambda t: noisy_still(t) if t < 700 else None, 720) == [(600.0, True), (705.0, False)]


def test_zero_minutes_disables():
    tl = Timeline([0.0])
    w = IdleWatch(0, input_idle_s=tl.idle, log=lambda s: None)
    assert drive(w, tl, noisy_still, 100) == []


def test_cli_option():
    assert eyepiece_pc.parse_args(['--idle-minutes', '0']).idle_minutes == 0
    assert eyepiece_pc.parse_args([]).idle_minutes == 10
