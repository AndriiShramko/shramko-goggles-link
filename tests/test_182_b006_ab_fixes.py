"""Lane 182-b006, A/B fixes 20.12: what the live A/B of the train build (build-7968783 against 1.8.1 build-9dba308,
19.12.2026) found, fixed without goggles. No ffmpeg, no Edge, no goggles.

1. Mid-start freeze (4 of 6 train runs, 0.23-0.64 s, 3.7-7.3 s after the start): the sender's own drop. ffmpeg gave
   its full 60 pictures a second, the drop-old queue threw one away as late and every picture after it up to the next
   keyframe by time. Annex-B pictures carry their read time; pictures read from the pipe together were each counted
   one period older than the one behind them, so 3 read in one go made the oldest "late". On the ffmpeg path (no key
   on demand) that guess must now pass CHAIN_FRESH_PERIODS; a picture's own age keeps FRESH_PERIODS.
2. Latency: Auto (latency) and Smooth (fps) back at 1.8.1's 30 Mbit/s; Sharpest stays 50.
3. "largest picture": the Quality rows count it at the rate the stream captures at on this screen, as Home >
   Current settings does while streaming (922 KB on every row against 878 KB on Home).
"""
from types import SimpleNamespace

import pytest

import autotune
import eyepiece_pc as e
from gui import home, stream
from web360.display import Mode

P60 = 1 / 60


def _q(native=False):
    q = e.FreshQueue(60, 1, clock=lambda: 0.0)
    if native:
        q.on_need_idr = lambda: None
    return q


# 1. read bursts -------------------------------------------------------------------------------------------------------

def test_three_pictures_read_together_all_go_out_on_the_ffmpeg_path():
    q = _q()
    for name in ('P1', 'P2', 'P3'):
        q.put(name, False, t=1.0)                       # one read of ffmpeg's pipe: the same read time
    assert [q.pick(1.0005) for _ in range(3)] == [('P1', False), ('P2', False), ('P3', False)]
    assert (q.dropped, q.need_idr) == (0, False)


def test_a_start_key_read_with_two_pictures_goes_out():
    # r7 / r11: the start key at ~3.8 s was missing and the picture stood 0.23 s, one start-key period
    q = _q()
    q.put('K', True, t=2.0)
    q.put('P1', False, t=2.0)
    q.put('P2', False, t=2.0)
    assert q.pick(2.001) == ('K', True)
    assert q.pick(2.001) == ('P1', False) and q.pick(2.001) == ('P2', False)
    assert q.dropped == 0


def test_four_queued_are_still_a_backlog_and_dropped_up_to_the_key():
    q = _q()
    for name in ('P1', 'P2', 'P3', 'P4'):
        q.put(name, False, t=1.0)
    assert q.pick(1.0005) is None                       # 3 newer = 50 ms at 60 Hz: past CHAIN_FRESH_PERIODS
    assert q.need_idr and q.late_dropped == 1 and q.chain_dropped == 3
    q.put('K', True, t=1.02)
    assert q.pick(1.021) == ('K', True)


def test_own_age_keeps_two_periods():
    q = _q()
    q.put('P1', False, t=0.0)
    assert q.pick(0.035) is None and q.late_dropped == 1            # 35 ms old alone: late as before


def test_the_native_helper_keeps_two_periods_for_the_guess():
    q = _q(native=True)
    for name in ('P1', 'P2', 'P3'):
        q.put(name, False, t=1.0)
    assert q.pick(1.0005) is None and q.late_dropped == 1            # it asks for a key at once instead


def test_constants():
    # adversary of 0c45977f: 3 periods let the queue alone reach 60 ms at 50 Hz; the lead's rule is 1.8.1's
    # 2 periods + at most 10 ms; the A/B's read-together groups went out at most 2.68 ms after their read
    assert (e.FRESH_PERIODS, e.BURST_MARGIN_S, e.BURST_MARGIN_MAX_S) == (2, 0.003, 0.010)
    assert not hasattr(e, 'CHAIN_FRESH_PERIODS')


@pytest.mark.parametrize('hz, bound_ms', [(30, 69.7), (50, 43.0), (60, 36.3), (100, 23.0)])
def test_the_burst_bound_is_two_periods_and_3_ms_at_each_rate(hz, bound_ms):
    q = e.FreshQueue(hz, 1, clock=lambda: 0.0)
    assert round(q.chain_limit * 1000, 1) == bound_ms
    assert q.chain_limit - 2 / hz <= 0.010 + 1e-12                                   # the lead's rule
    assert q.chain_limit < 0.060 or 2 / hz > 0.060      # Andrii's 60 ms (30 Hz: 1.8.1's own 2 periods are 66.7 ms)
    for delay, dropped in ((0.0025, 0), (0.0035, 1)):          # 3 read together, picked 2.5 / 3.5 ms after the read
        q = e.FreshQueue(hz, 1, clock=lambda: 0.0)
        for name in ('P1', 'P2', 'P3'):
            q.put(name, False, t=1.0)
        q.pick(1.0 + delay)
        assert q.late_dropped == dropped, (hz, delay)
    q = e.FreshQueue(hz, 1, clock=lambda: 0.0)                  # 4 queued: dropped even with no time at all passed
    for name in ('P1', 'P2', 'P3', 'P4'):
        q.put(name, False, t=1.0)
    assert q.pick(1.0) is None and q.late_dropped == 1


# 2. presets -----------------------------------------------------------------------------------------------------------

def test_auto_and_smooth_are_back_at_30_mbit_sharpest_stays_50():
    lat = autotune.limits(autotune.Options())
    fps = autotune.limits(autotune.Options(), hybrid=True)
    assert (lat.preset, lat.fps, lat.mbit) == ('latency', 100, 30)
    assert (fps.preset, fps.fps, fps.mbit) == ('fps', 100, 30)
    assert autotune.limits(autotune.Options(preset='quality')).mbit == 50
    assert autotune.PRESETS['latency']['mbit_cap'] == autotune.PRESETS['fps']['mbit_cap'] == 30


# 3. "largest picture" on the Quality rows and on Home ------------------------------------------------------------------

def _plan(preset, fps, mbit, enc='h264_nvenc', capture='ddagrab'):
    return SimpleNamespace(preset=preset, fps=fps, mbit=mbit, vbv_frames=2, vbv_frames_set=False,
                           pipelines=[SimpleNamespace(encoder=enc, capture=capture)], encoder_preset={},
                           source='static')


def _home(fps, mbit, enc='h264_nvenc'):
    """Home > Current settings while streaming at `fps` (the `settings` event of gui/stream.Events)."""
    ev = stream.Events.__new__(stream.Events)
    ev._now, ev._change, ev._steps = dict.fromkeys(stream.SETTINGS_KEYS), None, stream.STEPS
    ev._buffer_for = (_plan('quality', 100, mbit, enc), enc)          # the plan the stream started from
    sent = []
    ev._emit = lambda name, payload: sent.append(payload)
    ev._settings(fps=fps, mbit=mbit, encoder=enc)
    return sent[-1]


def test_sharpest_row_on_a_60_hz_screen_is_homes_878_kb():
    row = home.plan_row(_plan('quality', 100, 50.0), screen_hz=60)
    live = _home(60, 50.0)                              # the train's G8: capture at 60 Hz, NVENC at 48
    assert row['vbv_bytes'] == live['vbv_bytes'] == 898576       # 878 KB, was 943,718 (922 KB) on the row
    assert row['encoder_mbit'] == live['encoder_mbit'] == 48.0


def test_rows_follow_the_preset():
    rows = {p: home.plan_row(_plan(p, 100, mbit), screen_hz=60)['vbv_bytes']
            for p, mbit in (('latency', 30.0), ('fps', 30.0), ('quality', 50.0))}
    assert rows == {'latency': 937500, 'fps': 937500, 'quality': 898576}      # 916, 916, 878 KB
    assert _home(60, 30.0)['vbv_bytes'] == 937500


def _hz(w, h, hz, modes=(), base=()):
    """The refresh the stream captures at (home.stream_hz) with the monitor's own mode list `modes` (w, h, hz)."""
    return home.stream_hz({'name': 'X', 'width': w, 'height': h, 'refresh_hz': hz}, list(base),
                          [Mode(mw, mh, mhz, 0) for mw, mh, mhz in modes])


@pytest.fixture
def auto(monkeypatch):
    monkeypatch.setattr(home, 'match_display_choice', lambda base=None: None)     # never set: the launcher's 'auto'


def _row(preset, mbit, hz):
    return home.plan_row(_plan(preset, 100, mbit), screen_hz=hz)


def test_a_1080p_screen_at_50_hz_or_the_switch_off_runs_at_50(auto):
    # adversary of 0c45977f: every screen under 60 Hz was counted as 60
    for hz in (_hz(1920, 1080, 50, [(1920, 1080, 60)]), _hz(1920, 1080, 50, base=[home.NO_MATCH_FLAG])):
        assert hz == 50
        assert _row('latency', 30.0, hz)['vbv_bytes'] == _home(50, 30.0)['vbv_bytes'] == 936076      # 914 KB
        sharp = _row('quality', 50.0, hz)
        assert (sharp['mbit'], sharp['encoder_mbit']) == (50.0, 40.0)                                 # 40 (set 50)
        assert sharp['vbv_bytes'] == _home(50, 50.0)['vbv_bytes'] == 898576


def test_a_1080p_screen_at_30_hz_stays_at_100_fps(auto):
    hz = _hz(1920, 1080, 30, [(1920, 1080, 60)])            # already 1920x1080: the switch does nothing ('same')
    assert hz == 30 and _row('quality', 50.0, hz)['vbv_bytes'] == 943718 and _row('quality', 50.0, hz)['encoder_mbit'] is None


def test_the_switch_picks_the_highest_1080p_mode(auto):
    assert _hz(2560, 1440, 50, [(2560, 1440, 50), (1920, 1080, 60), (1920, 1080, 144)]) == 144
    assert _row('quality', 50.0, 144)['vbv_bytes'] == 943718
    # the rig: 3840x2160 at 30 Hz, the stream at 1920x1080 at 60 Hz = Home's 878 KB
    rig = [(3840, 2160, 30), (1920, 1080, 60)]
    assert _hz(3840, 2160, 30, rig) == 60 and _row('quality', 50.0, 60)['vbv_bytes'] == 898576
    assert _hz(3840, 2160, 30, rig, base=[home.NO_MATCH_FLAG]) == 30                 # switch off: 30 Hz, 100 fps
    assert _hz(3840, 2160, 30, []) == 30                                             # no 1080p mode offered
    assert _hz(1600, 900, 60, [(1920, 1080, 75)]) == 60                              # auto: a smaller 16:9 stays
    # --match-display switches it, and at 60 Hz the monitor keeps its own refresh (only the desktop changes)
    assert _hz(1600, 900, 60, [(1920, 1080, 75)], base=[home.MATCH_FLAG]) == 60


def _hz_keeps(w, h, hz, modes, keeps):
    return home.stream_hz({'name': 'X', 'width': w, 'height': h, 'refresh_hz': hz}, [],
                          [Mode(mw, mh, mhz, 0) for mw, mh, mhz in modes], keeps)


def test_a_monitor_at_60_hz_or_more_keeps_its_refresh_as_the_switch_does(auto):
    # re-review of d4c10e46: the rows took the 1080p mode's refresh; DisplayHold.apply keeps the monitor's own
    # (tests/test_display_keep_signal.py, the same two monitors)
    uhd = [(1920, 1080, 60), (1920, 1080, 120), (3840, 2160, 60)]
    assert _hz(3840, 2160, 60, uhd) == 60
    sharp = _row('quality', 50.0, 60)
    assert (sharp['vbv_bytes'], sharp['encoder_mbit']) == (898576, 48.0)              # Home: 878 KB, "48 (set 50)"
    assert sharp['vbv_bytes'] == _home(60, 50.0)['vbv_bytes']
    qhd = [(1920, 1080, 60), (2560, 1440, 60), (2560, 1440, 144)]
    assert _hz(2560, 1440, 144, qhd) == 144 and _row('quality', 50.0, 144)['vbv_bytes'] == 943718    # Home: 922 KB
    # a backend without the kept signal sets the 1080p mode itself
    assert _hz_keeps(3840, 2160, 60, uhd, keeps=False) == 120 and _hz_keeps(2560, 1440, 144, qhd, keeps=False) == 60


def test_the_rows_and_the_switch_share_one_function():
    from web360 import display
    for cur, modes in (((3840, 2160, 60), [(1920, 1080, 120)]), ((3840, 2160, 30), [(1920, 1080, 60)]),
                       ((2560, 1440, 50), [(1920, 1080, 144)]), ((1920, 1080, 50), [(1920, 1080, 60)])):
        c, ms = Mode(*cur, 32), [Mode(*m, 32) for m in modes]
        aimed = display.match_target(c, ms)
        assert e.planned_stream_hz(c, ms, True) == (aimed.hz if aimed else c.hz)


def test_a_fast_screen_or_another_grabber_keeps_the_plans_rate():
    assert _row('quality', 50.0, 144)['vbv_bytes'] == 943718
    assert home.plan_row(_plan('quality', 100, 50.0, capture='gdigrab'), screen_hz=60)['vbv_bytes'] == 943718
    assert home.plan_row(_plan('quality', 100, 50.0))['vbv_bytes'] == 943718              # refresh unknown
    assert home.stream_hz({'width': 1920, 'height': 1080}) is None
    assert e.refresh_capture_fps(100, 59) == 60 and e.refresh_capture_fps(50, 60) == 50
    assert not hasattr(e, 'planned_capture_fps')
