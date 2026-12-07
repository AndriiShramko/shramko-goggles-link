"""u165-look replay harness (train 165, stage A; grown from train 164's flip-replay/replay.py): the owner's worn head
poses (tests/data/u165_*.csv) through the program's own pose paths, pose by pose, as the session and the player get
them.

- web360: `Web360Session._send` (pose -> prediction -> PoseMap -> the page's yaw, pitch, roll). Start as the pump
  engages: `pose_map.recentre(first yaw)` (the front; B6: no pitch zero anywhere, up/down follows gravity). A fixture
  with a recentre line gets the R key instead: that pose sent, then `_key('recentre')` (B6: the front only).
- vr360: `Player360._take_pose` then `_view_pose` (prediction -> Recenter), R = `recenter()`. The player is built by
  its own constructor (no file probe, no GL, nothing started).

Head step = the angle of the relative rotation between two consecutive raw poses in the goggles' own convention:
R = Ryaw(yaw) * Rpitch(pitch) * Rroll(roll), intrinsic yaw (about up), pitch (about right, + up), roll (about forward,
+ right shoulder down); the convention of `vr360/view_math.rotation_matrix`, own copy here so the measure does not
move with the product code. Stage A checked it on these fixtures (lane file Status).
"""
import math
import os
import re
import threading
import time

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')
FIXTURES = ('lp4', 'run2', 's1o')
REF163 = os.path.join(DATA, 'u165_ref163.csv')
SLOW_DEG = 2.0       # the head moved less than this between two poses
JUMP_DEG = 20.0      # a view step larger than this while the head is slow is a jump
WEB_PREDICT = ('auto', '0')          # the session's default (on) and off
VR_PREDICT = (50.0, 0.0)             # the player's default (PREDICT360_DEFAULT_MS) and off
PATHS = ('web360 predict', 'web360 raw', 'vr360 predict', 'vr360 raw')
# u165-look B3: 'web360 X' = a page that takes yaw / pitch (/ clamped roll) as numbers (DeoVR gyroscope, the simulator):
# its numbers are measured. 'web360 deovr X' / 'web360 youtube X' = a page that rebuilds the whole rotation from them
# (DeoVR direct, YouTube, `sites.Adapter.rotation`): the rotation it rebuilds (the picture) is measured, each page by
# its own camera as measured live (B4a, `PAGE_CAMERA_ROLL`). 1.6.3 had one web path for all.
ROT_PATHS = ('web360 deovr predict', 'web360 deovr raw', 'web360 youtube predict', 'web360 youtube raw')
ROT_PAGES = {'deovr': 'DeoVRDirect', 'youtube': 'YouTube'}
# u165-look B4a, measured live 07.12 (docs/wip/train-165/u165b4_live.py): the camera each page builds from the numbers
# its adapter puts on the wire (`__ggl.s(y, p, r)`), in the page's frame: DeoVR direct Ry(alpha) Rx(beta - 90)
# Rz(-gamma) of its JS's alpha = y, beta = 90 + p, gamma = r, i.e. Ry(y) Rx(p) Rz(-r) (residual 0.000 over 192
# poses); YouTube setSphericalProperties Ry(y) Rx(p) Rz(+r). The roll sign of each, and the JS that passes the wire
# numbers on as modelled (checked on every replay, so a sign moved into the JS cannot hide from the model).
PAGE_CAMERA_ROLL = {'DeoVRDirect': -1.0, 'YouTube': +1.0}
PAGE_JS = {'DeoVRDirect': '90+p,r,0]', 'YouTube': 'pitch:p,roll:r,'}
# Review 36 m4: the site angles (what an adapter gets) back to the head, as measured on the sites 2026-12-03 (recon 24
# of 24: + site yaw moves the picture right = the view turns left, + site pitch = the view turns up) and with the head
# on 07.12 (B4a: DeoVR direct = the head with these signs). The model's own literal, NOT `sites.SITE_TO_CONTRACT`:
# a joint wrong change of `HEAD_TO_SITE` and `SITE_TO_CONTRACT` must fail the picture tests.
SITE_TO_HEAD = (-1.0, +1.0, +1.0)
# Review 36 m3: the predicted paths also at the live horizon, `web360.predict.AUTO_CAP_MS` (R5 lp4 ran at it: "head
# pose 60 ms ahead"); 'auto' in a replay is the conservative 50. 'X@60' = path X with the prediction 60 ms ahead.
LIVE_MS = 60
LIVE_PATHS = ('web360 predict@60', 'web360 deovr predict@60', 'web360 youtube predict@60', 'vr360 predict@60')
REF163_LIVE = os.path.join(DATA, 'u165_ref163_60.csv')     # 1.6.3 at 60 ms, made like REF163 (stage B5)
ALL_PATHS = PATHS + ROT_PATHS + LIVE_PATHS
R_GAP_US = 2000000   # the R pose goes this much goggles time before the fixture: a fresh prediction history


class Fixture:
    def __init__(self, name, rows, recentre):
        self.name = name
        self.rows = rows            # [(t_dev_us, age_ms, yaw, pitch, roll)]
        self.recentre = recentre    # (yaw, pitch, roll) of the R key, or None (session start only)


def load(name):
    rows, rc = [], None
    with open(os.path.join(DATA, 'u165_%s.csv' % name), encoding='utf-8') as f:
        for line in f:
            if line.startswith('# recentre: yaw'):
                w = line.split()
                rc = (float(w[3]), float(w[5]), float(w[7]))
            if line.startswith('#') or line.startswith('t_dev_us'):
                continue
            t, age, y, p, r = line.strip().split(',')
            rows.append((int(t), float(age), float(y), float(p), float(r)))
    return Fixture(name, rows, rc)


def wrap180(a):
    return (a + 180.0) % 360.0 - 180.0


def head_matrix(yaw, pitch, roll):
    """Camera -> world rotation (row tuples), world x right, y up, z forward; same numbers as view_math's."""
    y, p, r = math.radians(yaw), math.radians(pitch), math.radians(roll)
    cy, sy, cp, sp, cr, sr = math.cos(y), math.sin(y), math.cos(p), math.sin(p), math.cos(r), math.sin(r)
    rz = ((cr, sr, 0.0), (-sr, cr, 0.0), (0.0, 0.0, 1.0))
    rx = ((1.0, 0.0, 0.0), (0.0, cp, sp), (0.0, -sp, cp))
    ry = ((cy, 0.0, sy), (0.0, 1.0, 0.0), (-sy, 0.0, cy))
    return _mul(ry, _mul(rx, rz))


def _mul(a, b):
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def rot_angle(a, b):
    """Angle in degrees of the rotation between two rotation matrices."""
    tr = sum(a[k][i] * b[k][i] for i in range(3) for k in range(3))
    return math.degrees(math.acos(max(-1.0, min(1.0, (tr - 1.0) / 2.0))))


def head_steps(rows, matrix=head_matrix):
    m = [matrix(y, p, r) for _, _, y, p, r in rows]
    return [0.0] + [rot_angle(m[k - 1], m[k]) for k in range(1, len(m))]


def raw_flips(rows):
    """Indices where the goggles' yaw AND roll both turned by more than 90 deg between two poses."""
    return [k for k in range(1, len(rows)) if abs(wrap180(rows[k][2] - rows[k - 1][2])) > 90.0
            and abs(wrap180(rows[k][4] - rows[k - 1][4])) > 90.0]


class _Page:
    def __init__(self, rotation=False):
        self.got = []
        self.rotation = rotation

    def set(self, yaw, pitch, roll=0.0, extra=''):
        self.got.append((yaw, pitch, roll))


class _Wire:
    """A CDP stand-in for a real adapter: keeps the numbers its `set` puts on the wire (`__ggl.s(y, p, r)`)."""
    NUM = re.compile(r'__ggl\.s\((-?[\d.]+),(-?[\d.]+),(-?[\d.]+)\)')

    def __init__(self):
        self.got = []

    def send_nowait(self, method, params):
        m = self.NUM.search(params.get('expression', ''))
        if m:
            self.got.append(tuple(float(v) for v in m.groups()))


class _RealPage:
    """The product's own adapter class (`sites.DeoVRDirect` / `sites.YouTube`) on a `_Wire`. `got` = the numbers in the
    head's roll sign: the picture its page builds from the wire numbers (`PAGE_CAMERA_ROLL`) is the picture DeoVR
    builds from these, and DeoVR's picture of site angles is `page_matrix` (= the head, B4a)."""

    def __init__(self, cls_name):
        from web360 import sites
        self.wire = _Wire()
        self.adapter = getattr(sites, cls_name)(self.wire)
        assert PAGE_JS[cls_name] in self.adapter.JS, '%s: the page JS no longer passes y, p, r as modelled' % cls_name
        self.k = PAGE_CAMERA_ROLL[cls_name]
        self.rotation = getattr(self.adapter, 'rotation', False)

    def set(self, yaw, pitch, roll=0.0, extra=''):
        self.adapter.set(yaw, pitch, roll, extra=extra)

    @property
    def got(self):
        return [(y, p, -self.k * r) for y, p, r in self.wire.got]


def web360_views(fx, predict_ms, lines=None, page=None):
    """The page's (yaw, pitch, roll) for every fixture pose, through the session's own `_send`. `page` None = a yaw /
    pitch page (its numbers); 'deovr' / 'youtube' = that whole-rotation page through the product's adapter."""
    from web360 import session
    say = lines.append if lines is not None else (lambda *_: None)
    s = session.Web360Session('https://deovr.com/00ypyv', {'pose_event': threading.Event(), 'pose': None},
                              say=say, status_every=1e9, predict_ms=predict_ms)
    page = _RealPage(ROT_PAGES[page]) if page else _Page(False)
    t0 = fx.rows[0][0]
    if fx.recentre:
        y, p, r = fx.recentre
        s.pose_map.recentre(y)
        assert s._send((y, p, r, {'t_dev_us': t0 - R_GAP_US}), adapter=page, pt=time.perf_counter())
        s._key('recentre')
    else:
        s.pose_map.recentre(fx.rows[0][2])
    getattr(page, 'wire', page).got.clear()
    for t, age, y, p, r in fx.rows:
        assert s._send((y, p, r, {'t_dev_us': t}), adapter=page, pt=time.perf_counter() - age / 1000.0)
    assert len(page.got) == len(fx.rows)
    return page.got


def new_player(predict_ms, lines=None):
    from vr360 import player
    return player.Player360('u165-replay.mp4', predict_ms=predict_ms, ffmpeg='ffmpeg', info={'u165': 'no probe'},
                            view_factory=lambda: None, log=lines.append if lines is not None else None)


def vr360_views(fx, predict_ms):
    """The player's view pose (yaw, pitch, roll; the renderer turns it into `view_math.rotation_matrix`)."""
    p3 = new_player(predict_ms)
    t0 = fx.rows[0][0]
    if fx.recentre:
        y, p, r = fx.recentre
        p3._take_pose({'t_dev_us': t0 - R_GAP_US, 'yaw': y, 'pitch': p, 'roll': r}, 8.0, 8.0)
        p3._view_pose(8.0)
        p3.recenter()
        p3._view_pose(8.0)
    else:   # B6: a fixture is a cut, not a film start (S1o starts at pitch -69, where the player's own start front is
        # provisional): its front = the first pose's yaw, the same as the web360 replay's `recentre` and 1.6.3's
        p3._recenter.set(fx.rows[0][2])
    out = []
    for t, _, y, p, r in fx.rows:
        mono = (t - t0) / 1e6 + 10.0
        p3._take_pose({'t_dev_us': t, 'yaw': y, 'pitch': p, 'roll': r}, mono, mono)
        out.append(tuple(p3._view_pose(mono)))
    return out


def views(fx, path):
    """One of ALL_PATHS for the fixture."""
    if '@' in path:
        base, ms = path.split('@')
        if base.startswith('vr360'):
            return vr360_views(fx, float(ms))
        return web360_views(fx, ms, page=base.split()[1] if base in ROT_PATHS else None)
    if path == 'web360 predict':
        return web360_views(fx, WEB_PREDICT[0])
    if path == 'web360 raw':
        return web360_views(fx, WEB_PREDICT[1])
    if path in ROT_PATHS:
        _, page, kind = path.split()
        return web360_views(fx, WEB_PREDICT[kind == 'raw'], page=page)
    if path == 'vr360 predict':
        return vr360_views(fx, VR_PREDICT[0])
    if path == 'vr360 raw':
        return vr360_views(fx, VR_PREDICT[1])
    raise ValueError(path)


def page_step(a, b):
    """The page's angles: the largest of the yaw, pitch and roll steps (pages that ignore roll still turn by yaw)."""
    return max(abs(wrap180(a[0] - b[0])), abs(a[1] - b[1]), abs(wrap180(a[2] - b[2])))


def player_step(a, b):
    from vr360 import view_math as vm
    return rot_angle(vm.rotation_matrix(*a), vm.rotation_matrix(*b))


def picture_step(a, b):
    """A whole-rotation page: the angle between the two rotations it rebuilds (`page_matrix`)."""
    return rot_angle(page_matrix(a), page_matrix(b))


def horizon_us(path):
    """A predicted path's horizon in goggles time (us): 'X@ms' or the replay's 50 ms ('auto' / the player's 50)."""
    return int(float(path.split('@')[1]) * 1000) if '@' in path else 50000


def step_fn(path):
    if path.split('@')[0] in ROT_PATHS:
        return picture_step
    return page_step if path.startswith('web360') else player_step


def ref_path(path):
    """The 1.6.3 reference path of `path` (1.6.3 had one web path: the numbers are compared). A whole-rotation page's
    numbers are in the head's roll sign (`_RealPage.got`): 1.6.3's numbers as the head, the picture 1.6.3 meant (on
    YouTube 1.6.3 showed its mirror; that difference is the fix, not a change for people)."""
    base, at, ms = path.partition('@')
    return ('web360 ' + base.split()[-1] if base in ROT_PATHS else base) + at + ms


def page_matrix(view, web=True):
    """The head-frame rotation a page rebuilds from its angles: the site angles back to the head's convention
    (`SITE_TO_HEAD`, as measured on the sites; review 36 m4), then yaw * pitch * roll."""
    if not web:
        return head_matrix(*view)
    return head_matrix(*(s * a for s, a in zip(SITE_TO_HEAD, view)))


def head_after_r(fx):
    """The head's rotation after the front, on the goggles' numbers: yaw zero = the first pose's yaw (or the R
    pose's); B6 (lead 36 after L36-4, the owner's words 07.12): no pitch zero, up/down and tilt follow gravity (1.6.3
    and u164-pose zeroed the pitch at R): head_matrix(yaw - yaw0, pitch, roll)."""
    y0 = fx.recentre[0] if fx.recentre else fx.rows[0][2]
    return [head_matrix(y - y0, p, r) for _, _, y, p, r in fx.rows]


def _fwd(m):
    return (m[0][2], m[1][2], m[2][2])


def picture_errors(fx, path, out=None):
    """Per pose (whole angle, forward angle) in degrees between the picture and the head after R: the whole
    rotation (`rot_angle`) and the view direction only (review 35 M1: where a yaw / pitch page looks vs the head)."""
    out = views(fx, path) if out is None else out
    web = path.startswith('web360')
    res = []
    for m, v in zip(head_after_r(fx), out):
        pm = page_matrix(v, web)
        a, b = _fwd(m), _fwd(pm)
        dot = max(-1.0, min(1.0, sum(x * y for x, y in zip(a, b))))
        res.append((rot_angle(m, pm), math.degrees(math.acos(dot))))
    return res


def jumps(fx, path, out=None, steps=None):
    """[(k, view step, head step)]: view steps over JUMP_DEG between two poses where the head moved < SLOW_DEG."""
    out = views(fx, path) if out is None else out
    steps = head_steps(fx.rows) if steps is None else steps
    f = step_fn(path)
    return [(k, f(out[k - 1], out[k]), steps[k]) for k in range(1, len(out))
            if steps[k] < SLOW_DEG and f(out[k - 1], out[k]) > JUMP_DEG]


def describe(fx, found, limit=6):
    t0 = fx.rows[0][0]
    return ' '.join('+%.2fs(view %.0f, head %.1f; raw pitch %.0f roll %.0f)'
                    % ((fx.rows[k][0] - t0) / 1e6, s, h, fx.rows[k][3], fx.rows[k][4]) for k, s, h in found[:limit])


def ref163_rows(fx):
    """Indices compared with 1.6.3 (acceptance 2): every 4th pose with |raw pitch| < 60."""
    return [k for k, row in enumerate(fx.rows) if k % 4 == 0 and abs(row[3]) < 60.0]


def load_ref163():
    """{(fixture, path): {k: (yaw, pitch, roll)}} from tests/data/u165_ref163.csv and u165_ref163_60.csv (made on
    1.6.3's pose path); the paths are read from each file's header. B6: 1.6.3 zeroed the pitch at R (lp4: -6.05 deg);
    the program never does now (Quest behaviour, the owner 07.12): each reference gets that zero back (+ p0 on the
    pitch, in the site sign for web360), so the comparison still means "nothing else changed"."""
    p0s = {name: (load(name).recentre or (0.0, 0.0))[1] for name in FIXTURES}
    out = {}
    for fn in (REF163, REF163_LIVE):
        with open(fn, encoding='utf-8') as f:
            paths = None
            for line in f:
                if line.startswith('#'):
                    continue
                w = line.strip().split(',')
                if line.startswith('fixture'):
                    paths = [c.rsplit(' ', 1)[0] for c in w[2::3]]
                    continue
                name, k, vals = w[0], int(w[1]), [float(x) for x in w[2:]]
                for j, path in enumerate(paths):
                    y, p, r = vals[3 * j:3 * j + 3]
                    p += (SITE_TO_HEAD[1] if path.startswith('web360') else 1.0) * p0s[name]
                    out.setdefault((name, path), {})[k] = (y, p, r)
    return out


def write_ref163(path=REF163, note='', paths=PATHS):
    """Made once on 1.6.3's pose path (main 56ac368, stage A of u165-look; the 60 ms file: git archive 02d7928, the
    same eyepiece-pc, stage B5); never regenerate on changed code."""
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('# u165-look: the 1.6.3 pose path (%s) on the u165 fixtures, every 4th pose with |raw pitch| < 60;\n'
                % note)
        f.write('# per path the view (yaw, pitch, roll): web360 = the page angles, vr360 = the player view pose\n')
        f.write('fixture,k,' + ','.join('%s %s' % (p, a) for p in paths for a in ('yaw', 'pitch', 'roll')) + '\n')
        for name in FIXTURES:
            fx = load(name)
            outs = [views(fx, p) for p in paths]
            for k in ref163_rows(fx):
                f.write('%s,%d,%s\n' % (name, k, ','.join('%.2f' % v for o in outs for v in o[k])))
