"""u165-look stage B5 (lead 36 after the second review, 07.12): the prediction near the poles (M1), the live horizon
(m3), the picture model's own conventions (m4), a NaN pose in the 360 player (m5), R pressed past the goggles' flip
looking straight down (m2). The acceptance paths at 60 ms are in test_u165_look.py ('X@60', `rp.LIVE_PATHS`)."""
import math
import threading
import time

import pytest

import u165_replay as rp


def test_live_horizon_is_the_auto_cap():
    """m3: the replay's live paths run at the cap the live session's 'auto' reaches (R5 lp4: 60 ms ahead)."""
    from web360 import predict
    assert rp.LIVE_MS == predict.AUTO_CAP_MS
    assert all(p.endswith('@%g' % rp.LIVE_MS) for p in rp.LIVE_PATHS)


# ---- M1: the prediction fades out near straight down / up ----

def test_prediction_fade_is_smooth_and_on_the_forward_vector():
    from vr360 import view_math as vm
    a, b = vm.PREDICT_FADE_FROM, vm.PREDICT_FADE_TO
    assert (a, b) == (60.0, 70.0) and a == vm.POLE_FROM
    for p in (0.0, 30.0, -45.0, 59.9, -60.0):
        assert vm.predict_fade(30.0, p, 10.0) == 1.0, p     # away from the poles: the prediction as before
    for p in (70.0, -70.5, 85.0, -90.0):
        assert vm.predict_fade(30.0, p, 10.0) == pytest.approx(0.0, abs=1e-12), p
    # smooth: no step over 0.01 per 0.05 deg of elevation (smoothstep slope 1.5 / 10 deg)
    prev = vm.predict_fade(0.0, 0.0, 0.0)
    for i in range(1, 1801):
        f = vm.predict_fade(0.0, -i * 0.05, 0.0)
        assert abs(f - prev) < 0.01
        prev = f
    # the rotation, not the Euler numbers: the other form of the same head (yaw + 180, -180 - pitch, roll + 180, the
    # goggles' flip) gives the same share; a head bent past straight down (roll 180) as an upright one
    for y, p, r in ((30.0, -64.0, 5.0), (-100.0, 66.5, -128.0), (10.0, -75.0, 180.0)):
        assert vm.predict_fade(y + 180.0, -180.0 - p, r + 180.0) == pytest.approx(vm.predict_fade(y, p, r), abs=1e-9)
    assert vm.predict_fade(30.0, float('nan'), 0.0) == 0.0


def test_fade_leaves_the_prediction_alone_away_from_the_poles():
    """Below the band the session's prediction is the one without the fade, to the bit (acceptance 2 unchanged); in
    the band the share of the lead, beyond it the raw pose."""
    from web360 import predict
    a = predict.Predict('60', say=lambda *_: None)
    lead = 0.0
    for k in range(40):
        t, y, p = 1000000 + 10000 * k, 179.0 + 3.0 * k, -50.0 + 0.2 * k
        ahead = a.pose(y, p, 4.0, t, 5.0)
        assert predict.faded((y, p, 4.0), ahead, predict.predict_fade(y, p, 4.0)) == ahead
        lead = max(lead, abs(predict.wrap180(ahead[0] - y)))
    assert lead > 5.0                       # the prediction was on
    raw, ahead = (179.0, -65.0, 4.0), (-178.0, -66.0, 4.0)     # 3 deg ahead across +-180
    assert predict.faded(raw, ahead, 0.0) == raw
    half = predict.faded(raw, ahead, 0.5)
    assert predict.wrap180(half[0]) == pytest.approx(-179.5) and half[1] == pytest.approx(-65.5)


# ---- m4: the picture model does not move with the product's sign tables ----

def test_a_joint_wrong_site_sign_change_fails_the_picture_check(monkeypatch):
    """HEAD_TO_SITE and SITE_TO_CONTRACT changed together (yaw sign flipped in both): the product stays consistent
    with itself, but DeoVR and YouTube (measured 2026-12-03 and 07.12) would turn the picture the wrong way. The
    picture model takes its own literal (`rp.SITE_TO_HEAD`), so the check sees it."""
    from web360 import sites
    wrong = (+1.0, +1.0, +1.0)
    monkeypatch.setattr(sites, 'HEAD_TO_SITE', wrong)
    monkeypatch.setattr(sites, 'SITE_TO_CONTRACT', wrong)
    monkeypatch.setattr(sites.PoseMap.__init__, '__defaults__', (wrong,))
    fx = rp.load('run2')
    for page in rp.ROT_PAGES:
        err = max(e[0] for e in rp.picture_errors(fx, 'web360 %s raw' % page))
        assert err > 30.0, '%s: a mirrored yaw passed the picture check (%.2f deg)' % (page, err)
    monkeypatch.undo()
    assert max(e[0] for e in rp.picture_errors(fx, 'web360 deovr raw')) < 0.01


# ---- m5: a NaN pose in the 360 player with prediction on ----

def test_player_holds_the_view_on_a_pose_that_is_not_a_number():
    p3 = rp.new_player(50.0)
    mono = 10.0
    for k in range(8):                      # a head turning right 100 deg/s at pitch -20: the prediction is on
        mono = 10.0 + 0.01 * k
        p3._take_pose({'t_dev_us': 1000000 + 10000 * k, 'yaw': 1.0 * k, 'pitch': -20.0, 'roll': 5.0}, mono, mono)
    before = p3._view_pose(mono)
    nan = float('nan')
    for k, (y, p, r) in enumerate(((nan, -20.0, 5.0), (8.0, nan, 5.0), (8.0, -20.0, nan)), start=8):
        p3._take_pose({'t_dev_us': 1000000 + 10000 * k, 'yaw': y, 'pitch': p, 'roll': r}, mono + 0.01, mono + 0.01)
        got = p3._view_pose(mono)
        assert all(map(math.isfinite, got)) and got == before, (y, p, r, got)
    p3._take_pose({'t_dev_us': 1110000, 'yaw': 11.0, 'pitch': -20.0, 'roll': 5.0}, mono + 0.04, mono + 0.04)
    assert abs(p3._view_pose(mono + 0.04)[1] + 20.0) < 1.0        # the next real pose is taken as usual


# ---- m2: R pressed past the goggles' flip looking straight down ----

def _down_and_up():
    """Heading 30: level -> straight down, one pose past the goggles' flip (head 2 deg past straight down, where R is
    pressed), back up to level (review 36 scratch chk.py)."""
    rows = [(30.0, -i * 0.99, 0.0) for i in range(91)]
    rows.append((210.0, -88.0, 180.0))
    r_at = len(rows) - 1
    rows += [(210.0, -88.0, 180.0)] + [(30.0, -float(i), 0.0) for i in range(87, -1, -1)]
    return rows, r_at


def _web(rows, r_at):
    from web360 import session
    s = session.Web360Session('https://deovr.com/00ypyv', {'pose_event': threading.Event(), 'pose': None},
                              say=lambda *_: None, status_every=1e9, predict_ms='0')
    page = rp._RealPage('DeoVRDirect')
    s.pose_map.recentre(rows[0][0])
    for k, (y, p, r) in enumerate(rows):
        assert s._send((y, p, r, {'t_dev_us': 10000 * k}), adapter=page, pt=time.perf_counter())
        if k == r_at:
            s._key('recentre')
    return page.got


def _vr(rows, r_at):
    p3 = rp.new_player(0.0)
    out = []
    for k, (y, p, r) in enumerate(rows):
        mono = 10.0 + 0.01 * k
        p3._take_pose({'t_dev_us': 10000 * k, 'yaw': y, 'pitch': p, 'roll': r}, mono, mono)
        p3._view_pose(mono)
        if k == r_at:
            p3.recenter()
        out.append(tuple(p3._view_pose(mono)))
    return out


def test_r_past_the_flip_looking_down_then_level_turns_the_front_only():
    """B6 (lead 36 after L36-4; was m2 "kept as the lane has it": the R pitch zero -88 made the level head look at the
    sky behind, (180, 88, 0), the L36-4 failure). R past the flip looking down turns the front only, to the continuous
    head's heading (30: the top of the head): right after R the picture is the head turned by -30 (still looking
    down), and lifted to level it is level and straight ahead."""
    from web360 import sites
    rows, r_at = _down_and_up()
    y0 = sites.PoseMap.head(*rows[r_at])[0]
    assert abs(rp.wrap180(y0 - 30.0)) < 0.01, y0
    y, p, r = rows[r_at + 1]
    for name, out, web in (('web deovr', _web(rows, r_at), True), ('vr360', _vr(rows, r_at), False)):
        after_r = rp.page_matrix(out[r_at + 1], web)
        assert rp.rot_angle(after_r, rp.head_matrix(rp.wrap180(y - y0), p, r)) < 0.5, (name, out[r_at + 1])
        assert rp.rot_angle(rp.page_matrix(out[-1], web), rp.head_matrix(0.0, 0.0, 0.0)) < 0.5, (name, out[-1])
