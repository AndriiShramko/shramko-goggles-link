"""Camera latency stand analyzer (tools/latcam) on synthetic clips made with ffmpeg + numpy.

Part of Shramko Goggles Link (AGPL-3.0-or-later).
Each clip takes ~15 s to render and analyze; clips are shared per module.
"""
import os
import sys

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
    assert ph.count('k') == 8 and ph.count('e') == pattern.SHORT['edges']
    assert pattern.selftest()


def test_delay_regions_lamp_and_pacing(work):
    tr, rep = run(work, 'base', **INJ)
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
    st = rep['staircase']
    assert tr['stair']['repeats'] >= 4 and tr['stair']['drops'] >= 4
    assert (st['repeats'], st['drops']) == (tr['stair']['repeats'], tr['stair']['drops'])
    assert 'not end-to-end' in rep['summary']
    assert any('monitor' in s for s in rep['not_included'])
    assert os.path.exists(os.path.join(work, 'base_out', 'regions.png'))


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
