"""Lane fix-a of 1.6.7 (P-16): 100 -> 50 only when the PC is late, not when the screen changes less often.

ddagrab gives a picture when the screen changed, else it repeats the last one after a wait: 100 asked of an idle
desktop gives 64 a second on an RTX 4090. A menu, or a game that draws 70-94 a second, stayed under the old bar of 95
as well, so ten strong PCs were stepped down (reports 07-10.12). The rates below are the ones of those reports.
"""
import autotune
import eyepiece_pc as ep
import pytest
from capture_base import Pipeline


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


def drive(rate, seconds=180, encoder='h264_nvenc', late=0, kind='desktop', fps=100, stats_encoder=None, rate50=None,
          capture='ddagrab'):
    """A session of `seconds` at `rate` pictures a second (number or f(t)); `late` = late pictures per 3 s window.
    -> [(t, fps, mbit, message)] of the steps."""
    clock = Clock()
    plan = autotune.Plan(preset='latency', pipelines=[Pipeline('ddagrab', encoder=encoder)], fps=fps, mbit=30,
                         vbv_frames=2, keyframe_s=1)
    plan.policy = autotune.StepPolicy(fps, 30, encoder=encoder, temps=lambda: {}, clock=clock)
    plan.session_start(kind)
    stats, steps, dropped = {'sent': 0, 'paused': False, 'capture': capture}, [], 0
    if stats_encoder:
        stats['encoder'] = stats_encoder
    for s in range(1, seconds + 1):
        clock.t = float(s)
        if s == 1:
            plan.picture_confirmed()
        if s % 3 == 0:
            r = rate(s) if callable(rate) else rate
            stats['sent_prev'] = s
            stats['send_fps'] = r if plan.fps == 100 else min(rate50 or r, plan.fps)
            dropped += late(s) if callable(late) else late
            stats['stale_dropped'] = dropped
        new = plan.step_down(stats) or plan.step_up(stats)
        if new is not None:
            plan, dropped = new, 0                # a new encoder starts a new queue: its count starts at 0
            steps.append((s, plan.fps, plan.mbit, plan.messages[-1]))
    return steps


REPORTED = (66.2, 72.3, 71.3, 76.8, 74.0, 56.8, 89.5, 92.1, 94.0)


@pytest.mark.parametrize('encoder', ['h264_nvenc', 'h264_amf', 'h264_qsv', 'h264_videotoolbox'])
@pytest.mark.parametrize('rate', REPORTED)
def test_a_game_or_a_desktop_under_95_keeps_100(rate, encoder):
    assert drive(rate, encoder=encoder) == []


def test_the_mac_of_153_keeps_100():
    assert drive(lambda t: (88.5, 89.5, 90.5)[t // 3 % 3], seconds=900, encoder='h264_videotoolbox') == []


@pytest.mark.parametrize('rate', [49.4, 34.6])
def test_under_55_goes_to_50_and_never_loses_bits(rate):
    steps = drive(rate, seconds=80)
    assert [s[:3] for s in steps] == [(21, 50, 30)]
    assert 'low send fps %.1f/55 over 2 windows' % rate in steps[0][3]
    assert all(s[2] == 30 for s in drive(rate, seconds=900))       # fewer bits do not make a slow game faster


@pytest.mark.parametrize('rate', [72.0, 94.0])
def test_late_pictures_still_step_down(rate):
    steps = drive(rate, seconds=80, late=2)
    assert steps and steps[0][:3] == (21, 50, 30)
    assert 'low send fps %.1f/95 with late pictures over 2 windows' % rate in steps[0][3]


def test_late_pictures_at_50_still_cost_bits():
    steps = drive(40.0, seconds=200, late=2)
    assert [s[1:3] for s in steps][:2] == [(50, 30), (50, 22.5)]


def test_one_late_moment_is_not_a_late_pc():
    # late pictures in one window only (a game loading), then none: the count stays where it is and does not grow
    assert drive(72.0, late=lambda t: 5 if t == 60 else 0) == []
    # late while 100 a second arrive: nothing is low
    assert drive(100.0, late=2) == []


def test_x264_keeps_the_old_bar():
    steps = drive(86.0, seconds=80, encoder='libx264')
    assert [s[:3] for s in steps] == [(21, 50, 30)] and 'low send fps 86.0/95 over 2 windows' in steps[0][3]


def test_x264_after_the_first_choice_did_not_open_keeps_the_old_bar():
    # report A-20261207-0009: the plan's first pipeline was NVENC, the sender ran on the processor
    steps = drive(86.0, seconds=80, encoder='h264_nvenc', stats_encoder='libx264')
    assert [s[:3] for s in steps] == [(21, 50, 30)]


def test_the_session_names_the_encoder_in_use():
    import inspect
    src = inspect.getsource(ep.session)
    stats = src[src.index('stats = dict('):src.index('stats.update(')]
    assert 'encoder=encoder,' in stats and 'capture=capture,' in stats


@pytest.mark.parametrize('capture', ['x11grab', 'gdigrab', 'pipewire'])
def test_a_grabber_whose_pictures_queue_in_ffmpeg_keeps_the_old_bar(capture):
    # an ffmpeg input slower than asked: pictures 175 ms old at 100 asked, 23 ms at 50, and none counted as late
    steps = drive(72.0, seconds=80, encoder='h264_vaapi', capture=capture)
    assert [s[:3] for s in steps] == [(21, 50, 30)] and 'low send fps 72.0/95 over 2 windows' in steps[0][3]
    assert drive(72.0, seconds=80, encoder='h264_vaapi', capture='ddagrab') == []


def test_a_mac_at_a_steady_89_stays_at_100_and_a_mac_that_is_really_slow_steps():
    # #153: avfoundation sends a steady 89.5 at 100 asked; it is an ffmpeg input, so a rate far below that may queue
    assert drive(89.5, seconds=120, encoder='h264_videotoolbox', capture='avfoundation') == []
    steps = drive(72.0, seconds=80, encoder='h264_videotoolbox', capture='avfoundation')
    assert steps[0][1] == 50 and 'low send fps 72.0/80' in steps[0][3]
    assert [s[1] for s in drive(45.0, seconds=300, encoder='h264_videotoolbox', capture='avfoundation')] == [50]


@pytest.mark.parametrize('kind', ['web360', 'play360'])
def test_360_keeps_the_old_bar(kind):
    steps = drive(72.0, seconds=60, kind=kind)
    assert steps and steps[0][:3] == (27, 100, 22.5) and 'low send fps 72.0/95 over 4 windows' in steps[0][3]


def test_an_earlier_step_goes_back_up_and_stays():
    # 40 a second for the first half minute (a game loading), then 72: one step down, one up, 100 stays
    steps = drive(lambda t: 40.0 if t < 30 else 72.0, seconds=600)
    assert [s[:2] for s in steps] == [(21, 50), (90, 100)], steps


def test_a_40_fps_game_at_50_is_neither_low_nor_stable():
    # nothing to win at 100: no step up, no bits taken, no restart after the first step
    assert [s[:2] for s in drive(40.0, seconds=900)] == [(21, 50)]


def test_heat_still_steps_down():
    clock = Clock()
    pol = autotune.StepPolicy(100, 30, encoder='h264_nvenc', temps=lambda: {'x': 88}, clock=clock)
    r = pol.down({'send_fps': 72.0, 'sent_prev': 1, 'paused': False}, 100, 30)
    assert r and r[0] == 50 and 'temperature 88 C' in r[2]


def test_the_windows_word_for_the_step_does_not_blame_the_pc_alone():
    import json
    from pathlib import Path
    ui = Path(autotune.__file__).resolve().parents[1] / 'gui' / 'ui'
    en = json.loads((ui / 'i18n' / 'en.json').read_text(encoding='utf-8'))['picture.change_step_down']
    # true for a game that draws little (the PC is fine) and for x264 (the processor is not): no culprit named
    assert 'could not keep' not in en and 'from the screen' not in en and 'too few pictures a second' in en
    assert en in (ui / 'shell.html').read_text(encoding='utf-8')
