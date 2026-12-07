"""u165-look stage B5, review 36 round 2 minor: the 360 file player itself fades the prediction near the poles
(`view_math.predict_fade` on the head's forward vector, 60-70 deg from the horizon, applied in
`Player360._view_pose`), driven through the real pose entry (`_take_pose` -> `_view_pose`), not only the fade's own
unit test in test_u165_look_b5.py."""
import math

import pytest

import u165_replay as rp


def _angle(a, b):
    """Rotation angle (deg) between two view poses as the renderer turns them into rotations."""
    from vr360 import view_math as vm
    ra, rb = vm.rotation_matrix(*a), vm.rotation_matrix(*b)
    tr = sum(ra[i][k] * rb[i][k] for i in range(3) for k in range(3))
    return math.degrees(math.acos(max(-1.0, min(1.0, (tr - 1.0) / 2.0))))


def _lead_by_pitch(sign):
    """A head pitching 100 deg/s from level to 84 deg up (sign +1) or down (-1) while turning right 40 deg/s, 100 Hz;
    roll 0, so the forward vector's elevation is the raw pitch. Returns (raw pitch, angle between the view of a
    50 ms player and of a 0 ms player at the same pose) per sample: the lead the prediction puts into the view."""
    p50, p0 = rp.new_player(50.0), rp.new_player(0.0)
    out = []
    for k in range(85):
        mono = 10.0 + 0.01 * k
        pose = {'t_dev_us': 1000000 + 10000 * k, 'yaw': 0.4 * k, 'pitch': sign * 1.0 * k, 'roll': 0.0}
        p50._take_pose(dict(pose), mono, mono)
        p0._take_pose(dict(pose), mono, mono)
        out.append((pose['pitch'], _angle(p50._view_pose(mono), p0._view_pose(mono))))
    return out


@pytest.mark.parametrize('sign', [1, -1], ids=['up', 'down'])
def test_player_fades_the_prediction_near_the_poles(sign):
    rows = _lead_by_pitch(sign)
    level = [lead for p, lead in rows if 10.0 <= abs(p) <= 50.0]
    band = [(abs(p), lead) for p, lead in rows if 60.0 <= abs(p) <= 70.0]
    pole = [(p, lead) for p, lead in rows if abs(p) >= 70.0]
    # away from the poles the player predicts: ~5 deg of pitch (100 deg/s x 50 ms) ahead of the 0 ms view
    assert min(level) > 3.0, min(level)
    # beyond 70 deg from the horizon the fade is 0: the view is the head, as with no prediction at all
    assert len(pole) >= 14 and max(lead for _, lead in pole) < 0.01, pole
    # in the band the lead goes down smoothly from the full one to none
    leads = [lead for _, lead in sorted(band)]
    assert leads[0] > 3.0 and leads[-1] < 0.01, band
    assert all(b <= a + 1e-9 for a, b in zip(leads, leads[1:])), band
    mid = [lead for p, lead in band if 64.0 <= p <= 66.0]
    assert mid and all(0.2 * min(level) < lead < 0.8 * max(level) for lead in mid), (mid, band)
