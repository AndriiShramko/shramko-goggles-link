"""Review 36 (second read of lane u165-look, 07.12): the live prediction horizon on the whole-rotation pages.

The lane's tests run the web predictor at 'auto', which a replay resolves to the conservative 50 ms; the live session
caps 'auto' at `predict.AUTO_CAP_MS` = 60 ms and R5 lp4 ran at 60 ("head pose 60 ms ahead"). Stage B4b measured that
1.6.3's worst picture step on the measured DeoVR camera at 60 ms is an 18 deg snap at the goggles' flip (no step over
20), the lane's own candidate for what the owner called "перескакивал". On DeoVR direct and YouTube the lane's picture
without prediction is exact (max step 1.35 deg while the head moves < 2 deg); any snap there is the predictor's.
SNAP_DEG: 1.6.3 away from the poles at 60 ms stays <= 3.31 deg on all fixtures, the lane's run2 / S1o <= 4.92; a
predictor that stops extrapolating Euler rates where `head_pose` has a residual reaches <= 7.9 on all three (review 36
scratch measurement), so 10 is reachable and still well under the 16-18 deg snaps.
"""
import pytest

import u165_replay as rp

SNAP_DEG = 10.0


def _live_ms():
    from web360 import predict
    return '%g' % predict.AUTO_CAP_MS


@pytest.mark.parametrize('name,page', [(f, p) for f in rp.FIXTURES for p in rp.ROT_PAGES],
                         ids=['%s-%s' % (f, p) for f in rp.FIXTURES for p in rp.ROT_PAGES])
def test_rotation_pages_do_not_snap_at_the_live_horizon(name, page):
    """Review 36 M1: DeoVR direct / YouTube at the live 60 ms: no picture step > SNAP_DEG while the head moves < 2."""
    fx = rp.load(name)
    steps = rp.head_steps(fx.rows)
    out = rp.web360_views(fx, _live_ms(), page=page)
    found = [(k, rp.picture_step(out[k - 1], out[k]), steps[k]) for k in range(1, len(out))
             if steps[k] < rp.SLOW_DEG and rp.picture_step(out[k - 1], out[k]) > SNAP_DEG]
    assert not found, '%s %s at %s ms: %d picture snaps > %g deg while the head is slow: %s' % (
        name, page, _live_ms(), len(found), SNAP_DEG, rp.describe(fx, found))
