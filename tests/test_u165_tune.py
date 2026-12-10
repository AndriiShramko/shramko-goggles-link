"""Lane u165-tune: the automatic quality must not cycle 100 -> 50 -> 100 (issue #153, Mac 1.6.4 testers, 07.12).

Replays the testers' session with a fake clock and fake stats, the way the sender drives the plan (tests/
test_step_policy.py: `step_down`, else `step_up`, once a second; a stats window every 3 s; `session_start` at the
connection, `picture_confirmed` a moment later). avfoundation sends a steady ~89.5 fps at 100 asked and 50 at 50.
Before the lane: down at 21 s, up 60 s later, down 30 s after that, again and again (4 downs in 300 s). Now: one
failed step up, then 50 fps for the rest of the session, with one plain line saying so. A step up that holds, heat
steps and the warm-up stay as they were.

Since 1.6.7 (tests/test_step_low_rate.py) 89.5 on a hardware encoder with nothing late is no reason for a step at
all; the cycle guard is tested here on libx264, where the 95 % bar stays."""
import autotune
from capture_base import Pipeline


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def mac_rate(t, target):
    """#153: send 88.5-90.5 (avg 89.5) at 100 asked, ~50 at 50."""
    w = (t // 3) % 3
    return (88.5, 89.5, 90.5)[w] if target == 100 else (49.8, 50.0, 50.1)[w]


def run(seconds, fps_of, temp_of=lambda t, fps: None, encoder='libx264', fps=100, mbit=30,
        kind='desktop', events=None):
    """Session loop (one call a second, a window every 3 s). `events` {t: fn(plan)} = a sender event at t.
    Returns (changes [(t, fps, mbit, reason)], final plan)."""
    clock = Clock()
    state = {}
    temps = lambda: {} if state.get('temp') is None else {'NVIDIA GeForce RTX 4060 Laptop GPU': state['temp']}
    plan = autotune.Plan(preset='quality', pipelines=[Pipeline('avfoundation', encoder=encoder)], fps=fps,
                         mbit=mbit, vbv_frames=2, keyframe_s=1)
    plan.policy = autotune.StepPolicy(fps, mbit, encoder=encoder, temps=temps, clock=clock)
    events = dict(events or {})
    events.setdefault(0, lambda p: p.session_start(kind))
    events.setdefault(2, lambda p: p.picture_confirmed())
    stats = {'sent': 0, 'paused': False}
    changes = []
    for s in range(0, seconds + 1):
        clock.t = float(s)
        state['temp'] = temp_of(s, plan.fps)
        if s in events:
            events[s](plan)
        if s and s % 3 == 0:
            stats['sent_prev'] = s
            stats['send_fps'] = fps_of(s, plan.fps)
        new = plan.step_down(stats) or plan.step_up(stats)
        if new is not None:
            plan = new
            changes.append((s, plan.fps, plan.mbit, plan.messages[-1]))
    return changes, plan


def counts(changes, until=None):
    ch = [c for c in changes if until is None or c[0] <= until]
    return (sum(1 for c in ch if c[3].startswith('step-down')), sum(1 for c in ch if c[3].startswith('step-up')))


def test_mac_replay_one_failed_up_one_late_try_then_steady_50():
    changes, plan = run(900, mac_rate)
    downs5, ups5 = counts(changes, until=300)
    # main: 4 downs and 3 ups in the first 300 s (21, 84, 114, 177, 207, 270, 300), 10 and 9 in 900 s
    assert downs5 <= 2 and ups5 <= 1, 'downs=%d ups=%d in 300 s: %s' % (downs5, ups5, [c[:2] for c in changes])
    downs, ups = counts(changes)
    assert (downs, ups) == (3, 2), 'downs=%d ups=%d in 900 s: %s' % (downs, ups, [c[:2] for c in changes])
    # m1: the late try comes 300 s after the failed down (114 + 300), then 50 fps for the connection
    assert [c[:2] for c in changes] == [(21, 50), (84, 100), (114, 50), (414, 100), (444, 50)], changes
    assert plan.fps == 50 and plan.mbit == 30
    assert 'did not hold' not in changes[0][3]
    assert changes[2][3].endswith('fps 100 to 50; 100 fps did not hold; next try in 5 min -> 50 fps 30.0 Mbit/s'), \
        changes[2][3]
    last = changes[-1][3]
    assert last.startswith('step-down: low send fps ') and '/95 over 2 windows' in last, last
    assert last.endswith('fps 100 to 50; 100 fps did not hold twice, staying at 50 fps for this connection '
                         '-> 50 fps 30.0 Mbit/s'), last


def test_windows_hybrid_nvenc_quality_same_rule():
    # hybrid laptop, quality preset NVENC 50 Mbit: below 55 at 100 asked, the GPU cool (a reading, not hot)
    changes, plan = run(900, lambda t, f: 52.0 if f == 100 else 50.0, temp_of=lambda t, f: 70,
                        encoder='h264_nvenc', mbit=50)
    downs, ups = counts(changes)
    assert (downs, ups) == (3, 2) and plan.fps == 50, [c[:2] for c in changes]
    assert 'GPU 70 C' in changes[-1][3] and 'did not hold twice' in changes[-1][3]


def test_single_dip_after_a_good_up_gets_100_back():
    # review 36 m1: a game start (89 for the first minute), 100 holds after the up, then ONE short dip (windows at
    # 111 and 114 s): counted as a failed up, but the late try at 414 s brings 100 back and it holds to 900 s
    def rate(t, f):
        if f != 100:
            return 50.0
        return 89.0 if t < 60 or 110 <= t <= 114 else 99.5
    changes, plan = run(900, rate)
    assert [c[:2] for c in changes] == [(21, 50), (84, 100), (114, 50), (414, 100)], [c[:2] for c in changes]
    assert 'next try in 5 min' in changes[2][3] and plan.fps == 100


def test_an_up_that_held_resets_the_count():
    # a failed up (114 s), the late try holds (414 s), a long load much later (600-660 s): an ordinary down; the
    # next up then fails once more: the first failure of a new count ("next try"), not "twice"
    def rate(t, f):
        if f != 100:
            return 50.0
        return 89.0 if t < 60 or 110 <= t <= 114 or t >= 600 else 99.5
    changes, plan = run(1300, rate)
    ts = [c[:2] for c in changes]
    assert ts[:5] == [(21, 50), (84, 100), (114, 50), (414, 100), (603, 50)], ts
    assert 'did not hold' not in changes[4][3]
    assert ts[5:7] == [(666, 100), (696, 50)] and 'next try in 5 min' in changes[6][3], ts
    assert ts[7:] == [(996, 100), (1026, 50)] and 'did not hold twice' in changes[8][3], ts


def test_step_up_that_holds_stays_up_and_a_later_load_steps_as_before():
    # a game for the first minute; 100 holds after the up; a new load at 400-430 s steps down again (an
    # ordinary down: the up held far longer than STEP_UP_HOLD_S) and comes back up after 60 s stable
    def rate(t, f):
        if f != 100:
            return 50.0
        return 89.0 if t < 60 or 400 <= t < 430 else 99.5
    changes, plan = run(900, rate)
    assert [c[:2] for c in changes] == [(21, 50), (84, 100), (405, 50), (468, 100)], [c[:2] for c in changes]
    assert not any('did not hold' in c[3] for c in changes)
    assert plan.fps == 100


def test_heat_cycle_is_not_counted():
    # NVENC: 88 C whenever it runs 100 fps, 70 C at 50: heat steps and ups go on as before (87/80 C hysteresis)
    changes, plan = run(600, lambda t, f: 99.5 if f == 100 else 50.0, temp_of=lambda t, f: 88 if f == 100 else 70,
                        encoder='h264_nvenc', mbit=50)
    downs, ups = counts(changes)
    assert downs >= 3 and ups >= 3, [c[:2] for c in changes]
    assert all('temperature 88 C' in c[3] for c in changes if c[3].startswith('step-down'))
    assert not any('did not hold' in c[3] for c in changes)


def test_low_after_heat_is_not_the_same_reason():
    # entered 50 by heat; after the up 100 fails on send fps: a different reason, so ups stay allowed
    def temp(t, f):
        return 88 if t < 10 else 70
    changes, plan = run(600, lambda t, f: 52.0 if f == 100 and t > 60 else 99.5 if f == 100 else 50.0,
                        temp_of=temp, encoder='h264_nvenc', mbit=50)
    assert changes[0][3].startswith('step-down: temperature 88 C'), changes[0]
    assert 'did not hold' not in changes[2][3], changes[2]
    downs, ups = counts(changes)
    assert ups >= 2, [c[:2] for c in changes]


def test_failure_window_is_60_s_not_30():
    # review 36 m3: after the up at 84 s, 100 holds until 120 s, then drops (windows 120, 123 s): the down at 123 s
    # (39 s after the up, inside 60 s, past the 30 s gap) is a failed up. A 30 s window would call it ordinary.
    changes, _ = run(300, lambda t, f: (99.5 if t < 120 else 89.0) if f == 100 and t > 60 else
                     89.0 if f == 100 else 50.0)
    assert [c[:2] for c in changes][:3] == [(21, 50), (84, 100), (123, 50)], changes
    assert 'next try in 5 min' in changes[2][3], changes[2][3]
    # the other edge: a drop 66 s after the up (down at 150 s) held past the window: an ordinary down
    changes, _ = run(300, lambda t, f: (99.5 if t < 147 else 89.0) if f == 100 and t > 60 else
                     89.0 if f == 100 else 50.0)
    assert [c[:2] for c in changes][:3] == [(21, 50), (84, 100), (150, 50)], changes
    assert 'did not hold' not in changes[2][3], changes[2][3]


def test_late_try_is_300_s_after_the_failed_down():
    # review 36 m3: 50 fps is stable all the time after the failed down at 114 s; the next up comes at 414 s, not at
    # 174 s (60 s stable) nor any time between
    changes, _ = run(500, mac_rate)
    ups = [c[0] for c in changes if c[3].startswith('step-up')]
    assert ups == [84, 414] and 414 - 114 == autotune.STEP_RETRY_S == 300, changes


def restart(at):
    """A capture-pipeline restart inside the same connection: `_stream_one` re-enters `session()` (reason
    'restart'), which calls `session_start` on the SAME plan, then the picture comes back."""
    return {at: lambda p: p.session_start('desktop'), at + 2: lambda p: p.picture_confirmed()}


def test_pipeline_restart_keeps_the_late_try_time_and_the_pinned_level():
    # review 36 m2: a restart at 200 s (between the first failure and the late try) does not bring the try forward
    # (stable again from 219 s, so 279 s without the count); a restart at 600 s (after the pin) brings no new up.
    # The first down still waits for the 15 s warm-up (21 s = first two judged windows).
    changes, plan = run(1200, mac_rate, events={**restart(200), **restart(600)})
    ts = [c[:2] for c in changes]
    assert ts == [(21, 50), (84, 100), (114, 50), (414, 100), (444, 50)], ts
    assert 'staying at 50 fps for this connection' in changes[-1][3] and plan.fps == 50


def test_reconnect_is_a_new_plan_and_starts_fresh():
    # review 36 m2: a reconnect re-runs `_run`, which builds a new plan (`load_plan`) with a new StepPolicy: the
    # count of the old connection is gone, its first failed up is a first failure again ("next try")
    old, old_plan = run(900, mac_rate)
    assert 'did not hold twice' in old[-1][3] and old_plan.fps == 50
    new, plan = run(300, mac_rate)
    assert [c[:2] for c in new] == [(21, 50), (84, 100), (114, 50)], new
    assert 'next try in 5 min' in new[-1][3] and plan.policy is not old_plan.policy
