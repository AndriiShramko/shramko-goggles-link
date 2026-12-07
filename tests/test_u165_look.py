"""u165-look (train 165, lane plan docs/wip/train-165/u165-look.md): looking far down never jumps the view.

The owner, 06.12 (Goggles 3 worn, looked far down and turned his head): "Да, перескакивал." 1.6.3 turned the goggles'
own Euler flip at the pole into a ~150 deg view jump; the u164-flip branch filter (017135e, reverted) made it worse.
Fixtures: tests/data/u165_lp4.csv (R5 c4 lp4, GO+40..+100 s, R pose in the header), u165_run2.csv (R5 c4 run 2, the
segments with |pitch| > 60), u165_s1o.csv (S1o, the same cut); the replay harness: tests/u165_replay.py.

Acceptance (plan): 1 no view step > 20 deg while the head turns < 2 deg between two poses, every fixture, the page
angles (prediction on and off) and the 360 player's view; 2 where |raw pitch| < 60 the view is 1.6.3's within 0.5 deg
(tests/data/u165_ref163.csv, written once on main 56ac368; a predicted path may differ more only where its guess is
not farther from the real head 50 ms later than 1.6.3's, mean and p95 + 0.05 deg: lead 35, 07.12), R and Shift+R as
in 1.6.3; 4 the check catches 1.6.3."""
import bisect
import math
import os
import threading
import time

import pytest

import u165_replay as rp

CASES = [(f, p) for f in rp.FIXTURES for p in rp.ALL_PATHS]
IDS = ['%s-%s' % (f, p.replace(' ', '-')) for f, p in CASES]
SAME_DEG = 0.5      # acceptance 2: away from the poles the view may move this much from 1.6.3's
TRUTH_AHEAD_US = 50000   # acceptance 2, predicted paths: the real head this much later is what the guess aims at
TRUTH_SLACK_DEG = 0.05   # ... and the new guess may be this much farther from it than 1.6.3's (mean and p95)
_FX = {}


def _fx(name):
    if name not in _FX:
        _FX[name] = rp.load(name)
    return _FX[name]


# ---- fixtures and the goggles' convention ----

def test_fixtures_are_small_text_with_the_look_down():
    for name in rp.FIXTURES:
        path = os.path.join(rp.DATA, 'u165_%s.csv' % name)
        assert os.path.getsize(path) < 400 * 1024, name
        fx = _fx(name)
        assert sum(1 for row in fx.rows if row[3] < -80.0) >= 40, name
        assert all(math.isfinite(v) for row in fx.rows for v in row), name
    lp4 = _fx('lp4')
    assert lp4.recentre == pytest.approx((-1.1807, -6.0508, -10.8087))
    assert len(rp.raw_flips(lp4.rows)) == 2


def _rx(t):
    c, s = math.cos(math.radians(t)), math.sin(math.radians(t))
    return ((1.0, 0.0, 0.0), (0.0, c, s), (0.0, -s, c))


def _ry(t):
    c, s = math.cos(math.radians(t)), math.sin(math.radians(t))
    return ((c, 0.0, s), (0.0, 1.0, 0.0), (-s, 0.0, c))


def _rz(t):
    c, s = math.cos(math.radians(t)), math.sin(math.radians(t))
    return ((c, s, 0.0), (-s, c, 0.0), (0.0, 0.0, 1.0))


def _roll_mirrored(y, p, r):
    return rp.head_matrix(y, p, -r)


def _roll_first(y, p, r):
    return rp._mul(_rz(r), rp._mul(_rx(p), _ry(y)))


def test_the_goggles_angles_are_one_rotation_yaw_pitch_roll():
    """The convention stage B builds on: R = Ryaw * Rpitch * Rroll (intrinsic yaw, pitch, roll; view_math's). At the
    two raw flips of lp4 (yaw and roll each turn by ~150 deg, pitch -89.7) both Euler forms are one rotation: the head
    step there is as small as its neighbours' (0.60 and 0.29 deg); read with roll mirrored or roll applied first, the
    same two poses are 58 / 142 deg apart."""
    lp4 = _fx('lp4')
    flips = rp.raw_flips(lp4.rows)
    steps = rp.head_steps(lp4.rows)
    for k in flips:
        assert lp4.rows[k][3] < -89.0
        assert steps[k] < 1.0
        assert steps[k] <= max(steps[k - 2:k] + steps[k + 1:k + 3]) + 0.5
        for other in (_roll_mirrored, _roll_first):
            a, b = (other(*lp4.rows[j][2:]) for j in (k - 1, k))
            assert rp.rot_angle(a, b) > 30.0, other.__name__
    for name in rp.FIXTURES:
        rows = _fx(name).rows
        steps = rp.head_steps(rows)
        near = [steps[k] for k in range(1, len(rows))
                if abs(rows[k][3]) > 75.0 and rows[k][0] - rows[k - 1][0] < 50000]
        assert near and max(near) < 2.0, name


# ---- acceptance 1: no jump while the head is slow ----

@pytest.mark.parametrize('name,path', CASES, ids=IDS)
def test_no_view_jump_while_the_head_is_slow(name, path):
    fx = _fx(name)
    found = rp.jumps(fx, path)
    assert not found, '%d view jumps over %.0f deg: %s' % (len(found), rp.JUMP_DEG, rp.describe(fx, found))


# ---- acceptance 2: away from the poles nothing changes ----

_REF = {}


def _ref():
    if not _REF:
        _REF.update(rp.load_ref163())
    return _REF


@pytest.mark.parametrize('name,path', CASES, ids=IDS)
def test_away_from_the_poles_the_view_is_163s(name, path):
    fx = _fx(name)
    ref = _ref()[(name, rp.ref_path(path))]     # 1.6.3 sent the same numbers to every page
    assert sorted(ref) == rp.ref163_rows(fx)
    out = rp.views(fx, path)
    worst = (0.0, None)
    for k, old in ref.items():
        new = out[k]
        if path.startswith('web360'):
            d = rp.page_step(old, new)
        else:
            d = rp.player_step(old, new)
        if d > worst[0]:
            worst = (d, k)
    msg = 'pose %s: %.2f deg from 1.6.3 (raw %s)' % (
        worst[1], worst[0], fx.rows[worst[1]][2:] if worst[1] is not None else None)
    if worst[0] <= SAME_DEG or not path.endswith('predict'):
        assert worst[0] <= SAME_DEG, msg
        return
    # A predicted view is a guess of where the head will be (lead 35, 07.12): where it moved over 0.5 deg from 1.6.3's,
    # it passes only if it is not farther from the real head 50 ms later than 1.6.3's guess (mean and p95, + 0.05 deg).
    # The real head = this output's raw path (no prediction) at the first pose >= t + 50 ms.
    f = rp.page_step if path.startswith('web360') else rp.player_step
    truth = rp.views(fx, path.replace('predict', 'raw'))
    ts = [r[0] for r in fx.rows]
    e_old, e_new = [], []
    for k, old in sorted(ref.items()):
        if f(old, out[k]) <= SAME_DEG:
            continue
        j = bisect.bisect_left(ts, ts[k] + TRUTH_AHEAD_US)
        assert j < len(ts), msg + '; no head pose 50 ms later to judge it by'
        e_old.append(f(old, truth[j]))
        e_new.append(f(out[k], truth[j]))
    old_m, new_m = sum(e_old) / len(e_old), sum(e_new) / len(e_new)
    old_p, new_p = _p95(e_old), _p95(e_new)
    assert new_m <= old_m + TRUTH_SLACK_DEG and new_p <= old_p + TRUTH_SLACK_DEG, (
        '%s; %d poses over %.1f deg: error to the head 50 ms later mean %.2f p95 %.2f, 1.6.3 mean %.2f p95 %.2f' % (
            msg, len(e_new), SAME_DEG, new_m, new_p, old_m, old_p))


def _p95(v):
    s = sorted(v)
    return s[min(len(s) - 1, int(round(0.95 * (len(s) - 1))))]


# ---- B3 (lead 35 after review HOLD): picture level ----

@pytest.mark.parametrize('name,page', [(f, p) for f in rp.FIXTURES for p in rp.ROT_PAGES])
def test_whole_rotation_pages_show_the_head(name, page):
    """YouTube and DeoVR direct rebuild the whole rotation (yaw * pitch * roll, `sites.Adapter.rotation`), each by its
    own camera as measured live (B4a: DeoVR Rz(-roll), YouTube Rz(+roll) of what it gets, `rp.PAGE_CAMERA_ROLL`): both
    show the recentred head exactly, the same rotation as the 360 player, on every pose (the numbers may flip at the
    pole, the picture does not; on YouTube 1.6.3 and b535bff showed the head's roll mirrored). Against the head after R
    as 1.6.3 defines it (`rp.head_after_r`): 0.00 deg on run2 and S1o (no R). lp4 has R at pitch -6.05: its pitch zero
    is a tilt about the horizontal axis square to the heading, and past straight down (lp4 goes 26 deg past) the
    head's continuous heading (the top of the head) and the forward vector's heading point opposite ways: the picture
    is 2 x 6.05 = 12.1 deg from 1.6.3's tilt there (the player as well)."""
    fx = _fx(name)
    path = 'web360 %s raw' % page
    web, vr = rp.views(fx, path), rp.views(fx, 'vr360 raw')
    same = max(rp.rot_angle(rp.page_matrix(a), rp.page_matrix(b, web=False)) for a, b in zip(web, vr))
    assert same < 0.01, '%s %s: the page and the 360 player differ by %.3f deg' % (name, page, same)
    err = max(e[0] for e in rp.picture_errors(fx, path, out=web))
    limit = 2.0 * abs(fx.recentre[1]) + 0.1 if fx.recentre else 0.01
    assert err <= limit, '%s: picture %.2f deg from the head after R (limit %.2f)' % (name, err, limit)


# Review 35 M1, measured on B3 (07.12): where a yaw / pitch page (DeoVR gyroscope fallback, the simulator) looks, against
# where the head looks (after R), over |raw pitch| > 60: max 64.5 / 53.7 / 42.9, p95 46.6 / 43.9 / 42.4 deg (lp4 / run2
# / S1o; e5287dd: 64.5 / 53.6 / 42.9). Unavoidable for a page that takes angles only and must not jump: past straight
# down its yaw turns from the top of the head's heading back to the goggles' own (the topology of the angles). Where
# |raw pitch| <= 60 and the head is not bent past the pole: 0 (1.6.3's numbers). Bounds = these numbers + 1 deg.
M1_FORWARD_MAX = {'lp4': 65.5, 'run2': 54.7, 's1o': 43.9}
M1_FORWARD_P95 = {'lp4': 47.6, 'run2': 44.9, 's1o': 43.4}


@pytest.mark.parametrize('name', rp.FIXTURES)
def test_yaw_pitch_page_looks_where_the_head_looks_as_measured(name):
    fx = _fx(name)
    err = rp.picture_errors(fx, 'web360 raw')
    far = sorted(e[1] for e, row in zip(err, fx.rows) if abs(row[3]) > 60.0)
    near = [e[1] for e, row in zip(err, fx.rows) if abs(row[3]) <= 30.0]
    assert max(near) < 0.01, name
    assert far[-1] <= M1_FORWARD_MAX[name] and _p95(far) <= M1_FORWARD_P95[name], (
        '%s: forward max %.1f p95 %.1f' % (name, far[-1], _p95(far)))


class _Page:
    def __init__(self):
        self.got = []

    def set(self, yaw, pitch, roll=0.0, extra=''):
        self.got.append((yaw, pitch, roll))


def test_recentre_keys_and_lines_as_in_163():
    from web360 import session, sites
    assert session.KEYS['KeyR'] == 'recentre'
    assert session.SIM_KEYS == {'KeyR': '+recentre', 'Shift+KeyR': 'recentre'}
    lines, page = [], _Page()
    s = session.Web360Session('https://deovr.com/00ypyv', {'pose_event': threading.Event(), 'pose': None},
                              say=lines.append, status_every=1e9, predict_ms='0')
    s.pose_map.recentre(10.0)
    assert s._send((10.0, -6.0, 3.0, {'t_dev_us': 1000000}), adapter=page, pt=time.perf_counter())
    s._key('recentre')
    assert lines[-1] == 'web360: centre reset (yaw and pitch; head pitch from level -6.0 deg)'
    sy, sp, sr = sites.HEAD_TO_SITE
    for t, head, want in ((1010000, (10.0, -6.0, 3.0), (0.0, 0.0, 3.0)),
                          (1020000, (40.0, 4.0, 3.0), (30.0, 10.0, 3.0)),
                          (1030000, (-20.0, -36.0, -5.0), (-30.0, -30.0, -5.0))):
        assert s._send(head + ({'t_dev_us': t},), adapter=page, pt=time.perf_counter())
        assert rp.page_step(page.got[-1], (sy * want[0], sp * want[1], sr * want[2])) <= SAME_DEG, (head, page.got[-1])
    p3 = rp.new_player(0.0)
    p3._take_pose({'t_dev_us': 1000000, 'yaw': 10.0, 'pitch': -6.0, 'roll': 3.0}, 1.0, 1.0)
    assert p3._view_pose(1.0) == pytest.approx((0.0, -6.0, 3.0))       # start: yaw zero only, pitch from level
    assert p3.handle_key('r') is not False
    for t, head, want in ((1010000, (10.0, -6.0, 3.0), (0.0, 0.0, 3.0)),
                          (1020000, (40.0, 4.0, 3.0), (30.0, 10.0, 3.0)),
                          (1030000, (-20.0, -36.0, -5.0), (-30.0, -30.0, -5.0))):
        p3._take_pose({'t_dev_us': t, 'yaw': head[0], 'pitch': head[1], 'roll': head[2]}, 2.0, 2.0)
        assert rp.player_step(p3._view_pose(2.0), want) <= SAME_DEG, head


# ---- acceptance 4: the check catches 1.6.3 (a frozen copy of its page angles, prediction off) ----

def test_the_check_catches_163_on_lp4():
    """1.6.3's page angles (PoseMap.site: -wrap(yaw - yaw0), pitch - pitch0 clamped, roll; R zero from the header):
    the two ~150 deg jumps the owner saw at GO+48.18 s and GO+73.64 s are found, at the raw flips."""
    fx = _fx('lp4')
    y0, p0 = fx.recentre[0], fx.recentre[1]
    old = [(-rp.wrap180(y - y0), max(-90.0, min(90.0, p - p0)), r) for _, _, y, p, r in fx.rows]
    found = rp.jumps(fx, 'web360 raw', out=old)
    big = [k for k, s, _ in found if s > 100.0]
    assert big == rp.raw_flips(fx.rows)
    assert [round((fx.rows[k][0] - fx.rows[0][0]) / 1e6 + 40.0, 1) for k in big] == [48.2, 73.6]
