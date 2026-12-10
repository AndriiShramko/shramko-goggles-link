"""Stage 6 of lane t2-b: step-down under load (`Plan.step_down(stats)` / `Plan.step_up(stats)`).

Scripted stats timelines drive a plan the way the session does (t2-a stage 7: `step_down` once a second,
the stats keys `send_fps`, `sent_prev`, `paused`, `idr_over_cap` updated every 3 s window) with a fake
clock and fake GPU temperatures -> one step down, no flapping (at most one change per 30 s), one step up
after recovery. The base (stage 4 stub) never steps, so every test here fails on it."""
import json

import autotune
from capture_base import Pipeline


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def make_plan(clock, temps, fps=100, mbit=50, encoder='h264_nvenc'):
    plan = autotune.Plan(preset='quality', pipelines=[Pipeline('ddagrab', encoder=encoder)], fps=fps,
                         mbit=mbit, vbv_frames=2, keyframe_s=1)
    plan.policy = autotune.StepPolicy(fps, mbit, encoder=encoder, temps=temps, clock=clock)
    return plan


def run(seconds, fps_of, temp_of=lambda t, fps: None, encoder='h264_nvenc', fps=100, mbit=50,
        paused_of=lambda t: False, idr_at=(), busy_of=None):
    """Session loop: one call a second, a stats window every 3 s. `fps_of(t, target)` is the send rate.
    `busy_of(t, target)`: a `--capture native` session, whose helper was busy that share of the window
    (None = no reading). Returns (changes [(t, fps, mbit)], final plan)."""
    clock = Clock()
    state = {}
    temps = lambda: {} if state.get('temp') is None else {'NVIDIA GeForce RTX 3070 Laptop GPU': state['temp']}
    plan = make_plan(clock, temps, fps, mbit, encoder)
    stats = {'sent': 0, 'paused': False}
    if busy_of is not None:
        stats.update(capture_on_change=True, helper_busy=None)       # as eyepiece_pc.session sets them
    changes = []
    for s in range(1, seconds + 1):
        clock.t = float(s)
        state['temp'] = temp_of(s, plan.fps)
        if s % 3 == 0:
            stats['sent_prev'] = s          # a new window, as `_run` sets it every 3 s
            stats['send_fps'] = fps_of(s, plan.fps)
            stats['paused'] = paused_of(s)
            if busy_of is not None:
                stats['helper_busy'] = busy_of(s, plan.fps)
        if s in idr_at:
            stats['idr_over_cap'] = stats.get('idr_over_cap', 0) + 1
        new = plan.step_down(stats) or plan.step_up(stats)
        if new is not None:
            plan = new
            changes.append((s, plan.fps, plan.mbit))
    return changes, plan


def gaps_ok(changes):
    ts = [c[0] for c in changes]
    return all(b - a >= 30 for a, b in zip(ts, ts[1:]))


def test_low_fps_two_windows_one_step_to_50():
    # x264 at 86.5 fps from t=10; 50 fps then holds 50 (a hardware encoder: tests/test_step_low_rate.py)
    changes, plan = run(40, lambda t, f: 86.5 if f == 100 and t >= 10 else f, encoder='libx264')
    assert changes == [(15, 50, 50)]          # windows at 12 and 15 low -> one step, bitrate kept
    assert plan.fps == 50 and 'step-down' in plan.messages[-1]


def test_one_low_window_is_not_enough():
    changes, _ = run(60, lambda t, f: 80 if t == 12 else f)
    assert changes == []


def test_then_bitrate_minus_25_not_before_30_s():
    # the link stays short even at 50 fps: second step is bitrate x0.75, 30 s after the first, then none
    changes, plan = run(200, lambda t, f: 40 if t >= 10 else f, encoder='libx264')
    assert changes[0] == (15, 50, 50)
    assert changes[1][1:] == (50, 37.5) and changes[1][0] - changes[0][0] >= 30
    assert len(changes) == 2 and plan.mbit == 37.5


def test_hot_gpu_steps_down_and_recovers_once():
    # 89 C (stage 7 NVENC under load) from 10 s to 40 s, then cools to 75 C; fps fine all along
    temp = lambda t, f: 89 if 10 <= t < 40 else 75
    changes, plan = run(200, lambda t, f: f, temp)
    assert changes[0] == (12, 50, 50)          # the first window at >= 87 C
    assert changes[1][1:] == (100, 50)         # one step back up
    # up only after 60 s of good windows at <= 80 C (from 42 s) and 30 s after the step down
    assert changes[1][0] >= 42 + 60
    assert len(changes) == 2 and plan.fps == 100


def test_warm_gpu_blocks_step_up():
    # 84 C: below the 87 C trigger, above the 80 C step-up line -> stays down
    temp = lambda t, f: 89 if t < 20 else 84
    changes, _ = run(300, lambda t, f: f, temp)
    assert changes == [(3, 50, 50)]


def test_no_temperature_fails_open():
    # nvml missing (empty dict) and nvml raising: no step-down from temperature, fps fine -> nothing
    assert run(120, lambda t, f: f, lambda t, f: None)[0] == []
    clock = Clock()

    def broken():
        raise OSError('nvml.dll not found')
    plan = make_plan(clock, broken)
    for s in range(1, 60):
        clock.t = float(s)
        assert plan.step_down({'send_fps': 100.0, 'sent_prev': s // 3, 'paused': False}) is None


def test_qsv_ignores_the_game_gpu_heat():
    # the RTX at 89 C belongs to the game; the encoder is Intel QSV -> no step
    changes, _ = run(120, lambda t, f: f, lambda t, f: 89, encoder='h264_qsv')
    assert changes == []


def test_no_flapping_under_a_fluttering_load():
    # load comes and goes every 9 s for 5 minutes, GPU hot on and off
    fps_of = lambda t, f: 70 if (t // 9) % 2 else f
    temp_of = lambda t, f: 88 if (t // 21) % 2 else 70
    changes, _ = run(300, fps_of, temp_of)
    assert changes and gaps_ok(changes)
    ups = [c for a, c in zip(changes, changes[1:]) if c[1] > a[1]]
    assert ups == []                           # never 60 s stable in this script: no step up


def test_paused_windows_do_not_count():
    # a heat/idle pause sends no video: send_fps 0 is not a short link
    changes, _ = run(60, lambda t, f: 0.0 if t >= 6 else f, paused_of=lambda t: t >= 6)
    assert changes == []


def test_idr_over_cap_steps_bitrate_not_fps_at_once():
    changes, plan = run(20, lambda t, f: f, idr_at=(4, 7))
    assert [c[1] for c in changes] == [100, 100]   # fps kept
    assert changes[0] == (4, 100, 45.0) and changes[1] == (7, 100, 40.5)   # 10 % each, no 30 s wait
    assert plan.policy.level == 0


def test_idr_over_cap_stops_at_a_floor_and_says_so_once():
    """Review bb r1 #3: a stream of oversized pictures never walks the bitrate toward zero."""
    changes, plan = run(60, lambda t, f: f, idr_at=tuple(range(2, 60)))
    floor = 50 * autotune.STEP_IDR_FLOOR
    assert min(c[2] for c in changes) >= floor - 1e-6
    assert changes[-1][2] == floor and plan.mbit == floor
    assert len(changes) <= 8                       # 0.9^7 < 0.5: at most 7 steps, then nothing
    clock = Clock()
    p = make_plan(clock, lambda: {})
    reasons, stats = [], {}
    for n in range(1, 30):
        stats['idr_over_cap'] = n
        r = p.policy.down(stats, p.fps, p.mbit)
        if r:
            reasons.append(r[2])
    assert sum('floor' in r for r in reasons) == 1 and 'floor' in reasons[-1]


def test_shared_state_and_plain_dict():
    clock = Clock()
    plan = make_plan(clock, lambda: {'x': 90})
    clock.t = 3
    new = plan.step_down({'send_fps': 100.0, 'sent_prev': 1, 'paused': False})
    assert new is not None and new.policy is plan.policy and plan.fps == 100
    d = new.to_dict()
    assert 'policy' not in d and d['fps'] == 50
    json.dumps({k: v for k, v in d.items() if k != 'pipelines'})


# --capture native (PR #160, after the first live run): the helper makes a picture when the screen changes, so
# its rate follows the screen. A low send rate counts as load only when the helper was busy (`helper_busy`).
def test_native_quiet_screen_makes_no_step():
    # the live run: 10 pictures a second on a still desktop (the helper's 100 ms repeat), the helper busy 7 %
    # of the time. Before: 100 -> 50 fps at 6 s and bitrate x0.75 at 36 s, whatever the PC could do.
    assert run(300, lambda t, f: 10.2, busy_of=lambda t, f: 0.07)[0] == []
    assert run(60, lambda t, f: 10.2)[0][0] == (6, 50, 50)        # the same rate from ffmpeg is load, as before


def test_native_busy_helper_steps_down():
    # a PC that cannot keep up: the helper makes pictures all the time and still gets 40 a second
    changes, plan = run(200, lambda t, f: 40, busy_of=lambda t, f: 0.97)
    assert changes[0] == (6, 50, 50)
    assert changes[1][1:] == (50, 37.5) and changes[1][0] - changes[0][0] >= 30
    assert len(changes) == 2
    # 1.6.4's wording of the reason (S2), with the helper's part after it
    want = 'low send fps 40.0/48 over 2 windows of 3 s, the capture helper busy (>= 85 % of the time)'
    assert want in plan.messages[-1], plan.messages


def test_native_busy_share_is_judged_at_85_percent():
    assert run(120, lambda t, f: 40, busy_of=lambda t, f: 0.84)[0] == []
    assert run(120, lambda t, f: 40, busy_of=lambda t, f: 0.85)[0][0] == (6, 50, 50)


def test_native_low_rate_without_a_busy_reading_is_not_load():
    # a helper built before --stats-ms, or a window in which no STAT line came: no step (fail open)
    assert run(120, lambda t, f: 10.2, busy_of=lambda t, f: None)[0] == []


def test_native_busy_helper_at_the_target_rate_is_not_load():
    # 99 % busy and the rate holds: the PC keeps up
    assert run(120, lambda t, f: f, busy_of=lambda t, f: 0.99)[0] == []


def test_native_two_busy_windows_must_follow_each_other():
    # busy in every other window: a quiet window in between starts the count again
    busy = lambda t, f: 0.97 if (t // 3) % 2 else 0.07
    assert run(120, lambda t, f: 40, busy_of=busy)[0] == []


def test_native_quiet_screen_does_not_block_the_step_up():
    # hot for the first 20 s (one step down), then cool; the screen is still all along at 10 pictures a second.
    # Before, that rate was a low window and the plan never went back up.
    temp = lambda t, f: 89 if t < 20 else 75
    changes, plan = run(200, lambda t, f: 10.2, temp, busy_of=lambda t, f: 0.07)
    assert changes[0] == (3, 50, 50)
    assert len(changes) == 2 and changes[1][1:] == (100, 50) and changes[1][0] >= 21 + 60
    # the same without the helper's account (ffmpeg): the rate keeps it at 50 (1.6.7: no bits taken for it)
    changes, _ = run(200, lambda t, f: 10.2, temp)
    assert [c[1] for c in changes] == [50]


def test_native_heat_and_big_pictures_still_step():
    # the other two rules do not look at the send rate: they hold for the helper as for ffmpeg
    changes, _ = run(40, lambda t, f: 10.2, lambda t, f: 89, busy_of=lambda t, f: 0.07)
    assert changes[0] == (3, 50, 50)
    changes, plan = run(20, lambda t, f: 10.2, idr_at=(4,), busy_of=lambda t, f: 0.07)
    assert changes == [(4, 100, 45.0)]
