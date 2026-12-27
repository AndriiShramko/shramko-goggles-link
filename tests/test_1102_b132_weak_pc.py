"""B-132 (1.10.2): a PC whose screen capture gives far fewer than 50 pictures a second gets an even 30 instead.

The report (1.10.0, Goggles 3, Intel HD Graphics 5500, 4 threads): at 50 asked the 3 s windows had 2.2 to 49 captured
pictures a second, all of them sent, and the policy stayed at 50. The order of its windows is not known: REPORT is a mix
between the two ends. Clock and numbers are fed in: no encoder, no graphics card, no goggles.
"""
import json
from pathlib import Path
from types import SimpleNamespace

import autotune
import eyepiece_pc as ep
import pytest
from capture_base import Pipeline
from gui import jsapi, stream

ROOT = Path(__file__).resolve().parent.parent
REPORT = (2.2, 31.0, 12.5, 49.0, 24.0, 8.0, 37.0, 19.0)


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


def drive(capture, seconds=600, fps=100, encoder='h264_qsv', grabber='ddagrab', kind='desktop', late=None, paused=None,
          confirm_at=1, holds=(), tell=True):
    """A session: `capture(t, asked)` = pictures a second out of the capture in the window that ends at t; `late(t)` =
    late pictures of the window; `paused(t)`; `holds` = times of hold_steps(). -> [(t, fps, mbit, message)]."""
    clock = Clock()
    plan = autotune.Plan(preset='latency', pipelines=[Pipeline(grabber, encoder=encoder)], fps=fps, mbit=30,
                         vbv_frames=2, keyframe_s=1)
    plan.policy = autotune.StepPolicy(fps, 30, encoder=encoder, temps=lambda: {}, clock=clock)
    plan.session_start(kind)
    stats, steps, dropped = {'sent': 0, 'paused': False, 'capture': grabber, 'encoder': encoder}, [], 0
    for s in range(1, seconds + 1):
        clock.t = float(s)
        if s == confirm_at:
            plan.picture_confirmed()
        if s in holds:
            plan.hold_steps()
        stats['paused'] = bool(paused and paused(s))
        if s % 3 == 0:
            rate = min(capture(s, plan.fps), plan.fps)
            lost = late(s) if late else 0
            dropped += lost
            stats.update(sent_prev=s, send_fps=rate - lost / 3.0, stale_dropped=dropped)
            if tell:
                stats['captured_fps'] = rate
        new = plan.step_down(stats) or plan.step_up(stats)
        if new is not None:
            plan, dropped = new, 0
            steps.append((s, plan.fps, plan.mbit, plan.messages[-1]))
    return steps


def report(t, asked):
    return REPORT[t // 3 % len(REPORT)]


def numbers(steps):
    return [s[1:3] for s in steps]


# ---- the new step ----------------------------------------------------------------------------------------------------

def test_the_reports_windows_lead_to_an_even_30_at_the_same_bitrate():
    steps = drive(report, seconds=900)
    assert numbers(steps)[:2] == [(50, 30), (30, 30)], steps
    assert steps[1][0] - steps[0][0] >= autotune.STEP_MIN_GAP_S      # the step to 50 had its time to help
    assert min(f for f, _ in numbers(steps)) == 30                   # nothing lower
    why = steps[1][3]
    assert 'capturing and encoding the screen gave only ' in why and ' of 50 pictures a second over 6 windows of 3 s' in why
    assert 'an even 30 looks smoother; fps 50 to 30' in why and why.endswith(' -> 30 fps 30.0 Mbit/s')


def test_after_the_bitrate_step_of_the_report_the_rate_still_goes_down():
    # as in the report: late pictures at 50 cost bits first (22.5 Mbit/s), then the capture falls far below 50
    steps = drive(lambda t, asked: 45.0 if t < 60 else report(t, asked), late=lambda t: 2 if t < 60 else 0)
    assert numbers(steps)[:3] == [(50, 30), (50, 22.5), (30, 22.5)], steps


def test_a_plan_that_starts_at_50_on_the_processor_gets_it_too():
    steps = drive(report, fps=50, encoder='libx264')
    assert (30, 30) in numbers(steps) or (30, 22.5) in numbers(steps), steps


def test_gdigrab_gets_it_too():
    assert 30 in [f for f, _ in numbers(drive(report, grabber='gdigrab'))]


def test_30_is_a_rate_the_goggles_took():
    assert autotune.STEP_EVEN_FPS in ep.PROVEN_RATES


# ---- no new step -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('rate', [100.0, 72.0, 56.8])
def test_a_pc_that_holds_more_than_50_makes_no_step(rate):
    assert drive(lambda t, asked: rate, seconds=900) == []


@pytest.mark.parametrize('rate', [50.0, 49.4, 40.0, 34.6])
def test_a_steady_rate_that_30_would_lower_stays_at_50(rate):
    # exactly today's steps (tell=False: the policy without the captured number): 34 or 40 even pictures are more than 30
    steps = drive(lambda t, asked: rate, seconds=900)
    assert steps == drive(lambda t, asked: rate, seconds=900, tell=False) and min(f for f, _ in numbers(steps)) == 50


@pytest.mark.parametrize('windows, more', [(1, False), (2, False), (3, False), (4, False), (6, True)])
def test_a_short_dip_makes_no_new_step(windows, more):
    # 50 asked and held, every 90 s a dip to 5 (a level that loads, a change to full screen); 6 windows are no dip
    def dips(t, asked):
        return 5.0 if t > 60 and t % 90 < 3 * windows else 50.0
    steps = drive(dips, seconds=900, fps=50)
    assert (30 in [f for f, _ in numbers(steps)]) is more, steps


def test_a_pause_makes_no_new_step():
    assert drive(lambda t, asked: 1.0 if t > 60 else 50.0, fps=50, paused=lambda t: t > 60) == []


def test_the_warm_up_after_a_start_makes_no_new_step():
    # nothing captured until the picture is confirmed at 60 s and for the 15 s after the start
    assert drive(lambda t, asked: 2.0 if t <= 60 else 50.0, fps=50, confirm_at=60) == []
    assert drive(lambda t, asked: 2.0 if t <= 15 else 50.0, fps=50) == []


def test_a_held_change_of_the_screen_starts_the_count_again():
    # four low windows, a hold of 15 s (its windows are low too), four low windows: never six judged ones in a row
    assert drive(lambda t, asked: 4.0 if 60 < t <= 102 else 50.0, fps=50, holds=(73,)) == []
    assert 30 in [f for f, _ in numbers(drive(lambda t, asked: 4.0 if 60 < t <= 102 else 50.0, fps=50))]      # control


@pytest.mark.parametrize('grabber', ['native', 'pipewire', 'x11grab', 'avfoundation'])
def test_a_grabber_that_may_wait_for_the_screen_keeps_todays_steps(grabber):
    assert min(f for f, _ in numbers(drive(report, grabber=grabber))) == 50


@pytest.mark.parametrize('kind', ['web360', 'play360'])
def test_360_sessions_keep_todays_steps(kind):
    assert min(f for f, _ in numbers(drive(report, kind=kind))) == 50


def test_without_the_captured_number_nothing_changes():
    assert numbers(drive(report, seconds=900, tell=False)) == [(50, 30)]


@pytest.mark.parametrize('fps, mbit, kind, want', [
    (100, 30.0, 'desktop', [(100, 30.0), (50, 30.0), (50, 22.5)]),
    (100, 50.0, 'desktop', [(100, 50.0), (50, 50.0), (50, 37.5)]),
    (100, 30.0, 'web360', [(100, 30.0), (100, 22.5), (50, 22.5)]),
    (50, 30.0, 'desktop', [(50, 30.0), (50, 22.5)])])
def test_the_step_tables_of_the_presets_are_unchanged(fps, mbit, kind, want):
    pol = autotune.StepPolicy(fps, mbit, temps=lambda: {}, clock=Clock())
    pol.session_start(kind)
    assert pol.steps() == want


# ---- the way back up -------------------------------------------------------------------------------------------------

def test_the_way_back_up_goes_to_50_and_then_to_the_top():
    steps = drive(lambda t, asked: report(t, asked) if t < 120 else 100.0)
    assert numbers(steps) == [(50, 30), (30, 30), (50, 30), (100, 30)], steps
    up50, up100 = steps[2][0], steps[3][0]
    assert up50 - 120 >= autotune.STEP_STABLE_S and up100 - up50 >= autotune.STEP_STABLE_S
    assert steps[2][3].startswith('step-up: 60 s stable')


def test_50_that_does_not_hold_is_tried_twice_and_then_30_stays():
    # u165-tune's rule: next try after 5 minutes, then no more in this connection
    steps = drive(lambda t, asked: 30.0 if asked == 30 else 20.0, seconds=3600)
    assert [s[1] for s in steps] == [50, 30, 50, 30, 50, 30], steps
    assert '50 fps did not hold; next try in 5 min' in steps[3][3]
    assert steps[4][0] - steps[3][0] >= autotune.STEP_RETRY_S
    assert '50 fps did not hold twice, staying at 30 fps for this connection' in steps[5][3]


def test_30_that_is_not_held_makes_no_step_up():
    assert numbers(drive(lambda t, asked: 12.0, seconds=1800)) == [(50, 30), (30, 30)]


def test_a_picture_over_1_mib_at_30_keeps_30():
    clock = Clock()
    pol = autotune.StepPolicy(50, 30, encoder='h264_qsv', temps=lambda: {}, clock=clock)
    for s in range(3, 40, 3):
        clock.t = float(s)
        got = pol.down({'sent_prev': s, 'send_fps': 9.0, 'captured_fps': 9.0, 'capture': 'ddagrab'}, 50, 30)
        if got:
            break
    assert got and got[:2] == (30, 30)
    assert pol.down({'sent_prev': 99, 'send_fps': 30.0, 'idr_over_cap': 1}, 30, 30)[:2] == (30, 27.0)


# ---- the sender ------------------------------------------------------------------------------------------------------

def test_the_flow_window_hands_the_captured_rate_to_the_policy():
    fc, fw = ep.FlowCounters(), ep.FlowWatch(clock=lambda: 100.0)
    for i in range(51):
        fc.add(1000, i == 0)
    stats = {'flow_counters': fc, 'sent': 51}
    line = fw.window(stats, SimpleNamespace(late_dropped=0, chain_dropped=0), 3.0, 50, 30)[0]
    assert 'captured 17.0/50 fps' in line and stats['captured_fps'] == 17.0


def test_a_60_hz_screen_leaves_the_30_alone_and_gets_its_60_back(monkeypatch):
    monkeypatch.setattr(ep, 'display_mode', lambda display: (1920, 1080, 59))
    args = SimpleNamespace(source='desktop', web360=None, plan=None)
    log = []
    assert [ep.capture_rate(args, 'ddagrab', 0, f, log.append) for f in (100, 50, 30, 50, 100)] == [60, 50, 30, 50, 60]


# ---- the sentence ----------------------------------------------------------------------------------------------------

class Got:
    def __init__(self):
        self.got = []

    def _emit(self, name, payload):
        self.got.append((name, payload))


def test_the_log_line_becomes_one_notice_and_a_settings_change():
    msg = drive(report)[1][3]
    line = ep.step_line('autotune step-down', 50, 30.0, 30, 30.0, SimpleNamespace(messages=[msg]))
    assert line.startswith('autotune step-down: 50 fps 30.0 Mbit/s -> 30 fps 30.0 Mbit/s, restarting the encoder in the '
                           'same connection (reason: capturing and encoding the screen gave only ')
    s = Got()
    ev = stream.Events(s, 'receiver')
    ev.line(line)
    ev.line(line)
    notes = [p for n, p in s.got if n == 'notice']
    assert [(p['id'], p['of'], p['fps']) for p in notes] == [('capture_low', 50, 30)] and 2 < notes[0]['n'] < 33
    sets = [p for n, p in s.got if n == 'settings']
    assert sets[-1]['fps'] == 30 and sets[-1]['change']['why'] == 'step_down'
    assert sets[-1]['change']['from'] == {'fps': 50, 'mbit': 30.0} and sets[-1]['change']['to'] == {'fps': 30, 'mbit': 30.0}


def test_home_says_what_was_lowered_and_why_in_every_language():
    home = (ROOT / 'gui' / 'ui' / 'screens' / 'home.html').read_text(encoding='utf-8')
    assert "capture_low: ['home-pic-capturelow', 'home.capture_low']" in home and 'id="home-pic-capturelow"' in home
    assert 'id="home-pic-capturelow-text"' in home and 'of: p.of' in home
    assert "!(id === 'game_load' && notes.capture_low)" in home      # not two rates at once
    assert "'capture_low'" in jsapi.EVENTS['notice'] and 'home.capture_low' in jsapi.EVENTS['notice']
    for p in (ROOT / 'gui' / 'ui' / 'i18n').glob('*.json'):
        text = json.loads(p.read_text(encoding='utf-8'))['home.capture_low']
        assert all(x in text for x in ('{of}', '{fps}', '{n}')), p.name
    en = json.loads((ROOT / 'gui' / 'ui' / 'i18n' / 'en.json').read_text(encoding='utf-8'))['home.capture_low']
    assert 'capturing and encoding the screen gave only {n} per second' in en and 'this PC' not in en and 'too slow' not in en
