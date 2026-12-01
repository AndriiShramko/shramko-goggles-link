"""Camera latency stand analyzer (tools/latcam) on synthetic clips made with ffmpeg + numpy.

Part of Shramko Goggles Link (AGPL-3.0-or-later).
Each clip takes ~15 s to render and analyze; clips are shared per module.
"""
import os
import sys
import time

import numpy as np
import pytest

_LATCAM = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools', 'latcam')
sys.path.insert(0, _LATCAM)

import analyze  # noqa: E402
import pattern  # noqa: E402
import synth  # noqa: E402

FPS = 240.0
QUARTER_FRAME_MS = 1000.0 / FPS / 4
# realistic eyepiece: small, out of focus, dim (light step ~12 DN against 4 DN sensor noise)
REAL = dict(goggles_gain=0.06, goggles_blur=0.02, exposure_ms=4.1, noise=4.0)
INJ = dict(drop_at_ms=(500, 1200, 1900), hold_at_ms=(800, 1500, 2200, 2600))
# the pattern before the eye-safety change: fast calibrate runs and a full-screen 100 Hz staircase.
# Not playable any more (check_safe refuses it); the analyzer must still read such logs.
LEGACY = dict(pattern.SHORT, lead_ms=600, calib_s=4.0, calib_run_ms=[60, 250], edges=40,
              edge_hold_ms=[220, 420], stair_s=3.0, tail_ms=600)


@pytest.fixture(scope='module')
def work(tmp_path_factory):
    return str(tmp_path_factory.mktemp('latcam'))


_cache = {}


def run(work, name, **kw):
    if name not in _cache:
        tr = synth.make_clip(work, name, **dict(REAL, **kw))
        rep = analyze.analyze(tr['clip'], tr['pattern'], os.path.join(work, name + '_out'))
        _cache[name] = (tr, rep)
    return _cache[name]


def _inside(bbox, pt):
    return bbox[0] <= pt[0] <= bbox[2] and bbox[1] <= pt[1] <= bbox[3]


def test_pattern_log_roundtrip_and_selftest():
    a = pattern.build_schedule(5, pattern.SHORT)
    assert a == pattern.build_schedule(5, pattern.SHORT)
    assert a != pattern.build_schedule(6, pattern.SHORT)
    ph = ''.join(s[2] for s in a)
    assert ph.count('k') == 0 and ph.count('s') == 0 and ph.count('e') == pattern.SHORT['edges']
    assert pattern.selftest()


def test_pattern_is_eye_safe():
    """At most 3 screen changes in any 1 s, for many seeds of both schedules; the old pattern (fast
    calibrate runs, 100 Hz staircase) is refused before any surface shows anything."""
    for params in (pattern.DEFAULTS, pattern.SHORT):
        for seed in range(200):
            sched = pattern.build_schedule(seed, params)
            assert pattern.check_safe(sched) > 20
            ch = [s[0] for i, s in enumerate(sched) if i and s[1] != sched[i - 1][1]]
            assert min(np.diff(ch)) >= pattern.MIN_HOLD_MS * 1e6
    for bad in (dict(pattern.SHORT, calib_run_ms=[60, 250]), LEGACY):
        with pytest.raises(ValueError, match='unsafe'):
            pattern.check_safe(pattern.build_schedule(1, bad))

    class Rec(pattern.NullSurface):
        shown = 0
        closed = False

        def show(self, level):
            Rec.shown += 1

        def close(self):
            Rec.closed = True
    with pytest.raises(ValueError):
        pattern.run_pattern(os.devnull, 1, LEGACY, surface=Rec())
    assert Rec.shown == 0


def test_window_closes_on_escape_and_on_error(tmp_path):
    class Esc(pattern.NullSurface):
        polls = 0
        closed = False

        def poll(self):
            self.polls += 1

        def stopped(self):
            return self.polls >= 30  # Escape pressed ~0.3 s in, during a hold

        def close(self):
            self.closed = True
    s = Esc()
    t0 = time.monotonic()
    doc = pattern.run_pattern(str(tmp_path / 'p.json'), 3, pattern.SHORT, surface=s)
    assert s.closed and not doc['complete'] and time.monotonic() - t0 < 3.0

    class Boom(Esc):
        def show(self, level):
            raise RuntimeError('draw failed')
    b = Boom()
    with pytest.raises(RuntimeError):
        pattern.run_pattern(str(tmp_path / 'q.json'), 3, pattern.SHORT, surface=b)
    assert b.closed


def test_delay_regions_lamp_and_pacing(work):
    tr, rep = run(work, 'base')
    assert rep['ok'], rep.get('summary')
    err = rep['delay_ms']['p50'] - float(np.median(tr['edges_ms']))
    assert abs(err) < QUARTER_FRAME_MS, err
    pe = np.array(rep['delay_ms']['per_edge'])
    assert len(pe) == len(tr['edges_ms'])
    assert np.percentile(np.abs(pe - np.array(tr['edges_ms'])), 95) < 2 * QUARTER_FRAME_MS
    reg = rep['regions']
    mon = tr['monitor']
    assert _inside(reg['monitor']['bbox_frac'], ((mon[0] + mon[2]) / 2, (mon[1] + mon[3]) / 2))
    assert _inside(reg['goggles']['bbox_frac'], tr['goggles'][:2])
    # the flickering lamp follows nothing: it is in no region
    assert not _inside(reg['monitor']['bbox_frac'], tr['lamp'][:2])
    assert not _inside(reg['goggles']['bbox_frac'], tr['lamp'][:2])
    assert reg['ignored_blocks_following_pattern'] == 0
    assert rep['staircase'] == {'error': 'no staircase in the log'}  # the safe pattern has none
    assert 'not end-to-end' in rep['summary']
    assert any('monitor' in s for s in rep['not_included'])
    assert os.path.exists(os.path.join(work, 'base_out', 'regions.png'))


def test_staircase_of_an_older_log_still_counted(work):
    tr, rep = run(work, 'legacy', params=LEGACY, **INJ)
    assert rep['ok'], rep.get('summary')
    assert abs(rep['delay_ms']['p50'] - float(np.median(tr['edges_ms']))) < QUARTER_FRAME_MS
    st = rep['staircase']
    assert tr['stair']['repeats'] >= 4 and tr['stair']['drops'] >= 4
    assert (st['repeats'], st['drops']) == (tr['stair']['repeats'], tr['stair']['drops'])


def test_regions_found_after_camera_move(work):
    place = dict(monitor=(0.45, 0.40, 0.95, 0.95), goggles=(0.18, 0.25, 0.04), lamp=(0.2, 0.8, 0.05))
    tr, rep = run(work, 'moved', delay_ms=180.0, **place)
    assert rep['ok'], rep.get('summary')
    assert abs(rep['delay_ms']['p50'] - float(np.median(tr['edges_ms']))) < QUARTER_FRAME_MS
    assert _inside(rep['regions']['goggles']['bbox_frac'], place['goggles'][:2])
    assert _inside(rep['regions']['monitor']['bbox_frac'], (0.7, 0.67))
    # rolling shutter: goggles above the monitor -> negative correction
    assert rep['rolling_shutter']['correction_ms'] < 0


def _refused(rep):
    return rep.get('refused', {}).get('code')


def test_refuses_clip_without_the_pattern(work):
    _, rep = run(work, 'foreign', foreign_pattern=True)
    assert _refused(rep) == 'no_pattern', rep['summary']
    assert rep['refused']['hint']


def test_refuses_one_region(work):
    _, rep = run(work, 'nogog', goggles=None)
    assert _refused(rep) == 'one_region', rep['summary']


def test_refuses_shake(work):
    _, rep = run(work, 'shake', shake_px=8.0)  # ~2 grid blocks rms; 1 block still measures fine
    assert _refused(rep) == 'camera_shake', rep['summary']


def test_refuses_move_during_clip(work):
    _, rep = run(work, 'movemid', move_at_s=8.0, move_px=(3, 2))
    assert _refused(rep) == 'camera_moved', rep['summary']


def test_refuses_touching_regions(work):
    _, rep = run(work, 'touch', goggles=(0.53, 0.5, 0.04))
    assert _refused(rep) == 'regions_touch', rep['summary']


def _lag_map(gog_spill_touches, eyepiece_touches=False):
    """Block map like live run-01: monitor plus desk it lights (lag 100), a separate eyepiece and
    goggles light spilled on the desk (lag 124) that touches the monitor-lit desk."""
    shape = (20, 30)
    rho = np.zeros(shape)
    lag = np.zeros(shape, dtype=np.int64)
    rho[2:12, 2:14] = 0.99
    lag[2:12, 2:14] = 100                      # monitor
    rho[12:20, 0:16] = 0.9
    lag[12:20, 0:16] = 100                     # desk lit by the monitor
    x0 = 14 if eyepiece_touches else 20
    rho[4:8, x0:x0 + 4] = 0.98
    lag[4:8, x0:x0 + 4] = 124                  # eyepiece
    if gog_spill_touches:
        rho[15:20, 16:30] = 0.9
        lag[15:20, 16:30] = 124                # goggles light on the desk, next to the monitor's
    return rho.ravel(), lag.ravel(), shape


def test_spill_touching_the_monitor_does_not_hide_a_separate_eyepiece():
    rho, lag, shape = _lag_map(gog_spill_touches=True)
    mon, gog, other = analyze.find_regions(rho, lag, shape, FPS, dict(analyze.OPTS))
    assert gog.sum() == 16 and gog[4:8, 20:24].all()       # the eyepiece only
    assert other[15:20, 16:30].all() and not mon[15:20, 16:30].any()
    assert not (other & gog).any() and other.sum() == 5 * 14


def test_heavier_spill_at_another_lag_and_a_stray_do_not_take_the_eyepiece():
    """live run-07: the spill (heavier, a few frames apart in lag) and two stray shelf blocks."""
    rho, lag, shape = _lag_map(gog_spill_touches=True)
    r, g = rho.reshape(shape), lag.reshape(shape)
    g[15:20, 16:30] = 120
    g[4:8, 20:24] = 127
    r[0, 25:27], g[0, 25:27] = 0.7, 120
    mon, gog, other = analyze.find_regions(r.ravel(), g.ravel(), shape, FPS, dict(analyze.OPTS))
    assert gog.sum() == 16 and gog[4:8, 20:24].all()
    assert other[0, 25:27].all() and other[15:20, 16:30].all()


def test_stray_early_blocks_do_not_take_the_monitor_lag():
    rho, lag, shape = _lag_map(gog_spill_touches=False)
    r, g = rho.reshape(shape), lag.reshape(shape)
    for y, x in ((0, 0), (0, 29), (19, 29)):   # three isolated blocks 140 frames early
        r[y, x], g[y, x] = 0.7, -40
    r[0:2, 16:19], g[0:2, 16:19] = 0.7, 60     # a small connected group 40 frames early (run-05)
    mon, gog, other = analyze.find_regions(r.ravel(), g.ravel(), shape, FPS, dict(analyze.OPTS))
    assert mon[2:12, 2:14].all() and gog[4:8, 20:24].all()


def test_eyepiece_touching_the_monitor_still_refused():
    rho, lag, shape = _lag_map(gog_spill_touches=False, eyepiece_touches=True)
    with pytest.raises(analyze.Refuse) as e:
        analyze.find_regions(rho, lag, shape, FPS, dict(analyze.OPTS))
    assert e.value.code == 'regions_touch'
