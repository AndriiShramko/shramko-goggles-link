"""u165-look stage B4a: measure the LIVE camera conventions of deovr.com (direct hook) and YouTube 360.

Measurement only, nothing of the product changes. Built on `scripts/web360_selftest.py`: the same headless Chrome or
Edge with a TEMPORARY profile (`web360.browser`, closed by `Browser.close`, profile removed), the same page addresses,
the same cookie handling and the product's adapters (`sites.open_adapter`, DeoVR direct hook armed as the product arms
it). Never the user's Chrome, never the product's `web360-profile`, no sign-in, no ad skipping.

DeoVR: the player's camera function `{cam}` is quoted from the page source; a TOOL-ONLY condition at the same hook
location also stores the camera quaternion after the copy (`window.__gglB4`); a grid of sent (yaw, pitch, roll) is read
back and fitted against candidate formulas in three.js axes (x right, y up, camera looks along -z); a pair test sends
both Euler forms of one head rotation past straight down; a picture check compares screenshots with the prediction.
YouTube: pictures on a paused frame (roll about the view centre or not, its sign), `getSphericalProperties()` read
back, the pair test as far as the clamp allows, and the player script searched for its spherical camera.

Usage: python -X utf8 docs/wip/train-165/u165b4_live.py [deovr] [youtube] [--visible] | fit FILE.json
Evidence JSON and log: U:/Temp/goggles-video/train-165/b4/
"""
import base64
import json
import math
import os
import re
import shutil
import sys
import tempfile
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.dirname(os.path.dirname(os.path.dirname(_HERE)))
sys.path.insert(0, os.path.join(_REPO, 'scripts'))
sys.path.insert(0, os.path.join(_REPO, 'eyepiece-pc'))

import web360_selftest as st                       # noqa: E402
from web360 import browser as wb                   # noqa: E402
from web360 import cdp_ws, proof, session, sites   # noqa: E402

OUT = 'U:/Temp/goggles-video/train-165/b4'
os.makedirs(OUT, exist_ok=True)


def say(*a):
    s = ' '.join(str(x) for x in a)
    print(s, flush=True)
    with open(os.path.join(OUT, 'u165b4_live.log'), 'a', encoding='utf-8') as f:
        f.write(time.strftime('%H:%M:%S ') + s + '\n')


# ---- quaternions (w, x, y, z); three.js arrays are [x, y, z, w] ----

def qaxis(ax, deg):
    h = math.radians(deg) / 2.0
    s = math.sin(h)
    return (math.cos(h), s if ax == 'x' else 0.0, s if ax == 'y' else 0.0, s if ax == 'z' else 0.0)


def qmul(a, b):
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (aw * bw - ax * bx - ay * by - az * bz, aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx, aw * bz + ax * by - ay * bx + az * bw)


def qinv(a):
    return (a[0], -a[1], -a[2], -a[3])


def qang(a, b):
    d = abs(sum(u * v for u, v in zip(a, b)))
    return math.degrees(2.0 * math.acos(min(1.0, d)))


def from3(arr):
    x, y, z, w = arr
    n = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
    return (w / n, x / n, y / n, z / n)


def q_seq(seq, angles):
    q = (1.0, 0.0, 0.0, 0.0)
    for ax, a in zip(seq, angles):
        q = qmul(q, qaxis(ax, a))
    return q


def rotvec(q):
    """Rotation vector (deg) of q, angle in [0, 180]."""
    if q[0] < 0:
        q = tuple(-v for v in q)
    s = math.sqrt(q[1] ** 2 + q[2] ** 2 + q[3] ** 2)
    if s < 1e-12:
        return (0.0, 0.0, 0.0)
    ang = math.degrees(2.0 * math.atan2(s, q[0]))
    return tuple(ang * v / s for v in q[1:])


def q_from_matrix(e):
    """three.js matrixWorld.elements (column-major) -> (quaternion of the rotation part, determinant sign)."""
    cols = [e[0:3], e[4:7], e[8:11]]
    norms = [math.sqrt(sum(v * v for v in c)) or 1.0 for c in cols]
    cols = [[v / n for v in c] for c, n in zip(cols, norms)]
    m = [[cols[j][i] for j in range(3)] for i in range(3)]
    det = (m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
           + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]))
    if det < 0:                       # mirrored: take the rotation of -M (report the sign)
        m = [[-v for v in r] for r in m]
    tr = m[0][0] + m[1][1] + m[2][2]
    if tr > 0:
        s = 0.5 / math.sqrt(tr + 1.0)
        q = (0.25 / s, (m[2][1] - m[1][2]) * s, (m[0][2] - m[2][0]) * s, (m[1][0] - m[0][1]) * s)
    elif m[0][0] > m[1][1] and m[0][0] > m[2][2]:
        s = 2.0 * math.sqrt(1.0 + m[0][0] - m[1][1] - m[2][2])
        q = ((m[2][1] - m[1][2]) / s, 0.25 * s, (m[0][1] + m[1][0]) / s, (m[0][2] + m[2][0]) / s)
    elif m[1][1] > m[2][2]:
        s = 2.0 * math.sqrt(1.0 + m[1][1] - m[0][0] - m[2][2])
        q = ((m[0][2] - m[2][0]) / s, (m[0][1] + m[1][0]) / s, 0.25 * s, (m[1][2] + m[2][1]) / s)
    else:
        s = 2.0 * math.sqrt(1.0 + m[2][2] - m[0][0] - m[1][1])
        q = ((m[1][0] - m[0][1]) / s, (m[0][2] + m[2][0]) / s, (m[1][2] + m[2][1]) / s, 0.25 * s)
    n = math.sqrt(sum(v * v for v in q))
    return tuple(v / n for v in q), (1 if det >= 0 else -1)


# ---- candidate formulas (sent numbers y, p, r = what `adapter.set` gets) ----

NAMED = {
    'A+ Ry(y)Rx(p)Rz(+r) (fixture model)': lambda y, p, r: q_seq('yxz', (y, p, r)),
    'A- Ry(y)Rx(p)Rz(-r)': lambda y, p, r: q_seq('yxz', (y, p, -r)),
    'B+ Ry(y)Rx(p)Ry(+r)': lambda y, p, r: q_seq('yxy', (y, p, r)),
    'B- Ry(y)Rx(p)Ry(-r)': lambda y, p, r: q_seq('yxy', (y, p, -r)),
    'C DeviceOrientationControls(a=y,b=90+p,g=r): Ry(a)Rx(b)Rz(-g)Rx(-90)':
        lambda y, p, r: q_seq('yxzx', (y, 90.0 + p, -r, -90.0)),
}


def generic():
    out = {}
    for a1 in 'xyz':
        for a2 in 'xyz':
            for a3 in 'xyz':
                if a1 == a2 or a2 == a3:
                    continue
                for s1 in (1, -1):
                    for s2 in (1, -1):
                        for s3 in (1, -1):
                            for off in (0.0, 90.0):
                                for post in (0.0, 90.0, -90.0):
                                    name = 'R%s(%sy)R%s(%sp%s)R%s(%sr)%s' % (
                                        a1, '+-'[s1 < 0], a2, '+-'[s2 < 0], '+90' if off else '', a3, '+-'[s3 < 0],
                                        'Rx(%+d)' % post if post else '')
                                    out[name] = (lambda a1, a2, a3, s1, s2, s3, off, post: lambda y, p, r: q_seq(
                                        a1 + a2 + a3 + 'x', (s1 * y, s2 * (p + off), s3 * r, post)))(
                                        a1, a2, a3, s1, s2, s3, off, post)
    return out


def fit(rows, f, key='q'):
    """Max residual (deg): raw, with a constant left offset, with a constant right offset (both from (0,0,0))."""
    rows = [r for r in rows if r.get(key)]
    base = next((r for r in rows if r['s'] == [0, 0, 0] or r['s'] == [0.0, 0.0, 0.0]), rows[0])
    qb = from3(base[key]) if key == 'q' else tuple(base[key])
    L = qmul(qb, qinv(f(*base['s'])))
    R = qmul(qinv(f(*base['s'])), qb)
    raw = offl = offr = 0.0
    for r in rows:
        qm = from3(r[key]) if key == 'q' else tuple(r[key])
        c = f(*r['s'])
        raw = max(raw, qang(qm, c))
        offl = max(offl, qang(qm, qmul(L, c)))
        offr = max(offr, qang(qm, qmul(c, R)))
    return round(raw, 3), round(offl, 3), round(offr, 3)


def fit_all(rows, key='q'):
    named = {n: fit(rows, f, key) for n, f in NAMED.items()}
    gen = generic()
    g = sorted(((min(v), n, v) for n, v in ((n, fit(rows, f, key)) for n, f in gen.items())))
    return named, [(n, v) for _, n, v in g[:8]]


def report_fit(d):
    out = {}
    for key in ('q', 'qw'):
        rows = [r for r in d.get('grid') or () if r.get(key)]
        if not rows:
            continue
        named, top = fit_all(rows, key)
        out[key] = {'named': named, 'generic_top8': top}
        say('fit on %s (%d points): residual max deg (raw, left offset, right offset)' % (key, len(rows)))
        for n, v in named.items():
            say('   %-72s %s' % (n, v))
        for n, v in top:
            say('   generic %-64s %s' % (n, v))
    return out


# ---- pictures ----

def snap(c, rect, px=160):
    s = min(rect['w'], rect['h']) * 0.7
    clip = {'x': rect['x'] + rect['w'] / 2 - s / 2, 'y': rect['y'] + rect['h'] / 2 - s / 2, 'width': s, 'height': s,
            'scale': px / s}
    png = base64.b64decode(c.send('Page.captureScreenshot', {'format': 'png', 'clip': clip}, timeout=10.0)['data'])
    _, _, rows = proof.png_decode(png)
    n = min(len(rows), len(rows[0]))
    return [r[:n] for r in rows[:n]]


def lum(A):
    return min(min(r) for r in A), max(max(r) for r in A)


def rot_ncc(A, B, th):
    """NCC of B against A rotated counter-clockwise ON SCREEN by `th` degrees about the centre (central disc)."""
    n = len(A)
    cx = cy = (n - 1) / 2.0
    rad2 = (0.45 * n) ** 2
    ct, sn = math.cos(math.radians(th)), math.sin(math.radians(th))
    xs, ys = [], []
    for v in range(0, n, 2):
        Y = cy - v
        for u in range(0, n, 2):
            X = u - cx
            if X * X + Y * Y > rad2:
                continue
            ua = int(round(cx + X * ct + Y * sn))
            va = int(round(cy - (-X * sn + Y * ct)))
            if 0 <= ua < n and 0 <= va < n:
                xs.append(A[va][ua])
                ys.append(B[v][u])
    k = len(xs)
    mx, my = sum(xs) / k, sum(ys) / k
    sxy = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    sxx = sum((a - mx) ** 2 for a in xs)
    syy = sum((b - my) ** 2 for b in ys)
    return sxy / math.sqrt(sxx * syy) if sxx > 0 and syy > 0 else 0.0


def rot_est(A, B, lo=-45.0, hi=45.0, step=1.0):
    best = max((rot_ncc(A, B, lo + i * step), lo + i * step) for i in range(int((hi - lo) / step) + 1))
    fine = max((rot_ncc(A, B, best[1] + d * step / 5.0), best[1] + d * step / 5.0) for d in range(-5, 6))
    return round(fine[1], 2), round(fine[0], 3), round(rot_ncc(A, B, 0.0), 3)


def shifts(g, a, b, f):
    sx, sy = g.shift(a, b)
    return round(proof.px_to_deg(sx, f), 2), round(proof.px_to_deg(sy, f), 2)


def predicted(qa, qb):
    """Picture change of a camera going qa -> qb: (shift right deg, shift down deg, picture rotation ccw deg)."""
    rv = rotvec(qmul(qinv(qa), qb))
    return round(rv[1], 2), round(rv[0], 2), round(-rv[2], 2)


# ---- page ----

class Page:
    def __init__(self, kind, out, headless=True):
        self.kind, self.out, self.headless = kind, out, headless
        self.b = self.c = self.adapter = None
        self.scripts = []
        self.tmp = tempfile.mkdtemp(prefix='b4-%s-' % kind, dir=OUT)

    def _on_script(self, m):
        if m.get('method') == 'Debugger.scriptParsed':
            self.scripts.append(m['params'])

    def open(self, reach_s=st.REACH_S):
        out, kind = self.out, self.kind
        extra = () if self.headless else ('--window-position=-2400,-2400',)
        try:
            self.b = wb.Browser.launch(os.path.join(self.tmp, 'profile'), headless=self.headless,
                                       exe=wb.find_browser(), window_size=st.WINDOW, extra_args=extra)
            c = self.c = self.b.connect_page()
            out['browser'] = (c.send('Browser.getVersion', timeout=5.0) or {}).get('product')
            c.send('Page.enable', timeout=5.0)
            c.send('Runtime.enable', timeout=5.0)
            js = session.PAGE_JS % (session.IDLE_S * 1000, '{}', '{}', json.dumps(''))
            c.send('Page.addScriptToEvaluateOnNewDocument', {'source': js}, timeout=5.0)
            url = session.start_url(st.SITES[kind])
            out['url'] = url
            if kind == 'youtube':
                c.send('Network.setCookie', {'name': 'SOCS', 'value': st.SOCS_REJECT, 'domain': '.youtube.com',
                                             'path': '/', 'secure': True}, timeout=5.0)
                out['harness'].append('cookie question pre-answered "Reject all" (SOCS cookie)')
            c.listeners.append(self._on_script)
            nav = c.send('Page.navigate', {'url': url}, timeout=30.0) or {}
            if nav.get('errorText'):
                raise st.Blocked('network: %s' % nav['errorText'])
            out['detect'] = st._reach(c, kind, reach_s, out)
        except (cdp_ws.CDPError, OSError) as e:
            raise st.Blocked('browser or network: %s' % str(e)[:160])
        c = self.c
        if kind == 'deovr':
            out['fullscreen'] = st._fullscreen(c, kind)
            time.sleep(1.0)
        a, notice, info = sites.open_adapter(c, direct=True)
        self.adapter = a
        if a is None:
            raise RuntimeError('player found, no adapter (%s)' % str(info)[:200])
        out['adapter'] = a.name
        d = info.get('direct')
        if d is not None:
            out['direct_hook'] = {'used': isinstance(a, sites.DeoVRDirect), 'reason': d.get('reason'),
                                  'tries': [st._try(t) for t in d.get('attempts') or ()]}
        if kind == 'youtube':
            out['fullscreen'] = st._fullscreen(c, kind, a)
            c.evaluate(st.PLAY_ALL)
            time.sleep(2.0)
        return a

    def pause(self):
        c = self.c
        c.evaluate(st.PAUSE_ALL)
        time.sleep(0.5)
        if c.evaluate(st.PLAYING) and self.kind == 'deovr':
            bar = sites.deovr_bar(c, proof.canvas_rect(c))
            if bar:
                sites.click(c, bar[0]['x'], bar[0]['y'])
                time.sleep(0.8)
        self.out['paused'] = not c.evaluate(st.PLAYING)
        st._move_away(c)
        time.sleep(3.5)

    def close(self):
        try:
            if self.adapter is not None:
                self.adapter.close()
        except Exception:
            pass
        if self.c is not None:
            try:
                self.c.listeners.remove(self._on_script)
            except ValueError:
                pass
            self.c.close()
        if self.b is not None:
            self.b.close()
            self.out['left_processes'] = len(self.b.pids())
        shutil.rmtree(self.tmp, ignore_errors=True)


# ---- DeoVR ----

EXT = ('(window.__gglHits=(window.__gglHits|0)+1,window.__gglTp&&({cam}(!1,window.__gglTp),{cp}({eased},{target}),'
       '{cp}({obj}.object.quaternion,{eased}),(()=>{{try{{window.__gglB4={{u:window.__gglTp.slice(),'
       'q:Array.from({obj}.object.quaternion),t:Array.from({target}),m:Array.from({obj}.object.matrixWorld),'
       'n:window.__gglHits}}}}catch(e){{window.__gglB4e=String(e)}}}})()),false)')
# the player's camera is not a three.js object (2026-12-07): quaternion and matrixWorld are plain arrays

GRID_YAW = (0.0, 30.0, 120.0, -150.0)
GRID_PITCH = (-89.0, -80.0, -60.0, -30.0, 0.0, 30.0, 60.0, 80.0)
GRID_ROLL = (0.0, 15.0, -15.0, 30.0, 90.0, 180.0)


def cam_defs(src, name, at):
    n = re.escape(name)
    pats = [r'function\s+%s\s*\(' % n, r'(?<![\w$.])%s\s*=\s*(?:function\b|\([^()]*\)\s*=>|[\w$]+\s*=>)' % n,
            r'(?<![\w$.])%s\s*\([\w$,]*\)\s*\{' % n]
    found = sorted({m.start() for p in pats for m in re.finditer(p, src)}, key=lambda i: abs(i - at))[:4]
    return [{'at': i, 'dist': i - at, 'text': src[i:i + 1600]} for i in found]


def read_cam(c, y, p, r, tries=6):
    want = [((y % 360) + 360) % 360, 90.0 + p, r]
    for _ in range(tries):
        proof.wait_frames(c, 3)
        v = c.evaluate('window.__gglB4||null', timeout=5.0)
        if v and v.get('u') and all(abs(a - b) < 1e-3 for a, b in zip(v['u'][:3], want)):
            if len(v.get('m') or ()) == 16:
                qw, det = q_from_matrix(v['m'])
                v['qw'] = list(qw)
                v['det'] = det
            return v
    read_cam.last = {'v': v, 'err': c.evaluate('window.__gglB4e||null', timeout=5.0), 'hits':
                     c.evaluate('window.__gglHits|0', timeout=5.0), 'want': want}
    return None


def run_deovr(res, headless=True):
    out = res['deovr'] = {'harness': [], 'headless': headless}
    pg = Page('deovr', out, headless)
    try:
        a = pg.open()
        if not isinstance(a, sites.DeoVRDirect):
            out['status'] = 'direct hook not used (%s)' % out.get('direct_hook')
            say('deovr:', out['status'])
            return
        c = pg.c
        sid = src = m = None
        for s in reversed(pg.scripts):
            if s.get('url') != a.script_url:
                continue
            try:
                txt = c.send('Debugger.getScriptSource', {'scriptId': s['scriptId']})['scriptSource']
            except Exception:
                continue
            found = list(sites.DEOVR_SHAPE.finditer(txt))
            if len(found) == 1:
                sid, src, m = s['scriptId'], txt, found[0]
                break
        if m is None:
            out['status'] = 'hook script not found again'
            return
        g = m.groupdict()
        out['names'] = g
        out['script_url'] = a.script_url
        out['hook_context'] = src[max(0, m.start() - 800):m.end() + 400]
        out['cam_defs'] = cam_defs(src, g['cam'], m.start())
        say('deovr: hook names', g, 'cam defs found', len(out['cam_defs']))
        c.send('Debugger.removeBreakpoint', {'breakpointId': a.breakpoint})
        line, col = a.location['asked']
        r = c.send('Debugger.setBreakpoint', {'location': {'scriptId': sid, 'lineNumber': line, 'columnNumber': col},
                                              'condition': EXT.format(**g)})
        a.breakpoint = r.get('breakpointId')
        out['ext_location'] = r.get('actualLocation')
        pg.pause()
        grid = out['grid'] = []
        miss = 0
        for y in GRID_YAW:
            for p in GRID_PITCH:
                for rl in GRID_ROLL:
                    a.set(y, p, rl)
                    v = read_cam(c, y, p, rl)
                    if v is None:
                        miss += 1
                        continue
                    grid.append({'s': [y, p, rl], 'q': v['q'], 'qw': v['qw'], 'det': v['det'], 't': v.get('t'),
                                 'o': v.get('o'), 'pm': v.get('pm')})
        out['grid_missed'] = miss
        out['last_miss'] = getattr(read_cam, 'last', None)
        say('deovr: grid %d points, %d missed%s' % (len(grid), miss, (' last miss %s' % str(out['last_miss'])[:300])
                                                     if miss else ''))
        if not grid:
            raise RuntimeError('no camera read back')
        out['fit'] = report_fit(out)
        # pair test: both Euler forms of one head rotation past straight down, as page numbers
        sy, sp, sr = sites.HEAD_TO_SITE
        pairs = out['pairs'] = []
        hy = 30.0
        for p in (-89.9, -95.0, -100.0, -110.0, -120.0):
            for rl in (0.0, 10.0, 30.0):
                if p == -89.9:          # the goggles' own flip: (y, -89.9, r) -> (y+180, -89.9, r+180), 0.2 deg apart
                    fa, fb = (hy, p, rl), (hy + 180.0, p, rl + 180.0)
                else:
                    fa, fb = (hy, p, rl), (hy + 180.0, -180.0 - p, rl + 180.0)
                qs = []
                for hy_, hp_, hr_ in (fa, fb):
                    s3 = (sy * sites.wrap180(hy_), sp * hp_, sr * sites.wrap180(hr_))
                    a.set(*s3)
                    v = read_cam(c, *s3)
                    qs.append((s3, v))
                if qs[0][1] and qs[1][1]:
                    ang = qang(from3(qs[0][1]['q']), from3(qs[1][1]['q']))
                    angw = qang(tuple(qs[0][1]['qw']), tuple(qs[1][1]['qw']))
                    pairs.append({'head_a': fa, 'head_b': fb, 'page_a': qs[0][0], 'page_b': qs[1][0],
                                  'angle_q': round(ang, 2), 'angle_world': round(angw, 2)})
                    say('deovr pair head pitch %6.1f roll %4.0f: page %s vs %s -> %.2f deg (world %.2f)'
                        % (p, rl, tuple(round(x, 1) for x in qs[0][0]), tuple(round(x, 1) for x in qs[1][0]),
                           ang, angw))
        # picture check: screenshots vs the measured camera's predicted picture change
        rect = proof.canvas_rect(c)
        gr = proof.Grabber(c, rect)
        f = gr.focal(a.hfov(rect))
        pics = out['pictures'] = []
        # last row: the pair (head 30, -100, 10) as page numbers in both Euler forms: the same picture or not
        pa = (sy * 30.0, sp * -100.0, sr * 10.0)
        pb = (sy * sites.wrap180(210.0), sp * -80.0, sr * sites.wrap180(190.0))
        for s0, s1 in (((0.0, 0.0, 0.0), (0.0, 0.0, 10.0)), ((0.0, 0.0, 0.0), (0.0, 5.0, 0.0)),
                       ((0.0, 0.0, 0.0), (5.0, 0.0, 0.0)), ((0.0, -60.0, 0.0), (0.0, -60.0, 10.0)), (pa, pb)):
            a.set(*s0)
            v0 = read_cam(c, *s0)
            time.sleep(0.3)
            A, ba = snap(c, rect), gr.grab()
            a.set(*s1)
            v1 = read_cam(c, *s1)
            time.sleep(0.3)
            B, bb = snap(c, rect), gr.grab()
            row = {'from': s0, 'to': s1, 'pred_world': predicted(tuple(v0['qw']), tuple(v1['qw'])) if v0 and v1
                   else None, 'shift_deg': shifts(gr, ba, bb, f),
                   'rot': rot_est(A, B) if s0 != pa else rot_est(A, B, -180.0, 178.0, 3.0), 'luma': (lum(A), lum(B))}
            pics.append(row)
            say('deovr picture %s -> %s: predicted (right, down, ccw) %s; measured shift %s, rotation ccw %s'
                % (s0, s1, row['pred_world'], row['shift_deg'], row['rot']))
        out['status'] = 'measured'
    except st.Blocked as e:
        out['status'] = 'blocked: %s' % e
        say('deovr blocked:', e)
        raise
    except Exception as e:
        out['status'] = 'error %s: %s' % (type(e).__name__, str(e)[:300])
        say('deovr', out['status'])
    finally:
        pg.close()
        say('deovr: browser closed, processes left %s' % out.get('left_processes'))


# ---- YouTube ----

YT_SEARCH = r"""(async()=>{const u=[...document.scripts].map(s=>s.src).filter(s=>/base\.js/.test(s))[0];
 if(!u)return null;const t=await (await fetch(u)).text();const out=[];const re=/roll/g;let m,last=-1e9;
 while((m=re.exec(t))&&out.length<10){if(m.index-last<600)continue;const s=t.slice(Math.max(0,m.index-300),m.index+300);
  if(/pitch/.test(s)){out.push([m.index,s]);last=m.index}}
 return {u,n:t.length,out}})()"""
# the first run (09:34) drew uniform pictures after the first rolls (quality switched up while paused): hold 480p
YT_QUALITY = ("(()=>{const mp=document.getElementById('movie_player');if(mp&&mp.setPlaybackQualityRange)"
              "mp.setPlaybackQualityRange('large','large');return mp&&mp.getPlaybackQuality?mp.getPlaybackQuality():null})()")


def run_youtube(res, headless=True):
    out = res['youtube'] = {'harness': [], 'headless': headless}
    pg = Page('youtube', out, headless)
    try:
        a = pg.open()
        c = pg.c
        out['quality_asked'] = c.evaluate(YT_QUALITY)
        time.sleep(4.0)
        out['quality'] = c.evaluate(YT_QUALITY)
        pg.pause()

        def setter(y, p, r=0.0):
            a.set(y, p, r, extra=st.REDRAW)
            time.sleep(0.6)
            proof.wait_frames(c, 3)
            return a.read()

        rect = proof.canvas_rect(c)
        gr = proof.Grabber(c, rect)

        def shot():
            A = snap(c, rect)
            if lum(A)[1] - lum(A)[0] >= 8:
                return A, gr.grab(), False
            c.evaluate(st.PLAY_ALL)             # not drawn: a short play, pause, redraw (the frame moves ~0.4 s)
            time.sleep(0.4)
            c.evaluate(st.PAUSE_ALL)
            c.evaluate(st.REDRAW)
            time.sleep(0.8)
            proof.wait_frames(c, 3)
            return snap(c, rect), gr.grab(), True

        rolls = out['roll'] = []
        for p in (0.0, -60.0, 60.0):
            f = gr.focal(a.hfov())
            back0 = setter(0.0, p, 0.0)
            A, ba, re0 = shot()
            for rl in (30.0, -30.0):
                back = setter(0.0, p, rl)
                B, bb, re1 = shot()
                row = {'from': (0.0, p, 0.0), 'to': (0.0, p, rl), 'back0': back0, 'back': back,
                       'shift_deg': shifts(gr, ba, bb, f), 'rot': rot_est(A, B), 'luma': (lum(A), lum(B)),
                       'replayed': (re0, re1)}
                rolls.append(row)
                say('youtube roll pitch %.0f roll %+.0f: read back %s; shift %s, rotation ccw %s, luma %s replayed %s'
                    % (p, rl, back, row['shift_deg'], row['rot'], row['luma'], row['replayed']))
        a.set_view(100.0)
        f = gr.focal(a.hfov())
        pairs = out['pairs'] = []
        for p in (-89.0, -90.0, 89.0, 90.0):
            fa, fb = (30.0, p, 10.0), (210.0, p, -170.0)
            ra = setter(*fa)
            A, ba, re0 = shot()
            setter(0.0, 0.0, 0.0)
            ra2 = setter(*fa)
            A2, _, re1 = shot()
            rb = setter(*fb)
            B, bb, re2 = shot()
            row = {'a': fa, 'b': fb, 'back_a': ra, 'back_a2': ra2, 'back_b': rb, 'fov': a.hfov(),
                   'same_a_again_rot': rot_est(A, A2, -10, 10, 1.0), 'rot_a_b': rot_est(A, B, -180.0, 178.0, 3.0),
                   'shift_a_b': shifts(gr, ba, bb, f), 'luma': (lum(A), lum(A2), lum(B)), 'replayed': (re0, re1, re2)}
            pairs.append(row)
            say('youtube pair %s vs %s: back %s / %s; a vs a again %s; a vs b rotation ccw %s, shift %s, luma %s, '
                'replayed %s' % (fa, fb, ra, rb, row['same_a_again_rot'], row['rot_a_b'], row['shift_a_b'],
                                 row['luma'], row['replayed']))
        try:
            out['player_js'] = c.evaluate(YT_SEARCH, await_promise=True, timeout=60.0)
            pj = out['player_js'] or {}
            say('youtube player js %s: %s chars, %d roll snippets' % (pj.get('u'), pj.get('n'), len(pj.get('out') or ())))
        except Exception as e:
            out['player_js'] = 'error %s' % str(e)[:200]
        out['status'] = 'measured'
    except st.Blocked as e:
        out['status'] = 'blocked: %s' % e
        say('youtube blocked:', e)
        raise
    except Exception as e:
        out['status'] = 'error %s: %s' % (type(e).__name__, str(e)[:300])
        say('youtube', out['status'])
    finally:
        pg.close()
        say('youtube: browser closed, processes left %s' % out.get('left_processes'))


def goggles_roll_sign():
    """Which page roll sign is the head: consecutive-sample rotation steps of the owner's worn fixtures built as the
    DeoVR page (Ry(-y)Rx(p)Rz(-r), 1.6.3 signs) and as the YouTube page (Ry(-y)Rx(p)Rz(+r)). A head at 100 Hz never
    turns 20 deg in one sample: the right convention has no such steps (the goggles' yaw / roll swing near the pole)."""
    import csv
    for name in ('u165_lp4', 'u165_run2', 'u165_s1o'):
        path = os.path.join(_REPO, 'tests', 'data', name + '.csv')
        rows = [r for r in csv.reader(line for line in open(path, encoding='utf-8') if not line.startswith('#'))][1:]
        poses = [tuple(float(v) for v in r[2:5]) for r in rows]
        for label, s in (('DeoVR page Rz(-r)', -1), ('YouTube page Rz(+r)', 1)):
            qs = [q_seq('yxz', (-y, p, s * r)) for y, p, r in poses]
            st_ = sorted(qang(a, b) for a, b in zip(qs, qs[1:]))
            big = sum(1 for v in st_ if v > 20.0)
            say('%s %-20s samples %d: steps > 20 deg %d, max %.2f, p99.9 %.2f'
                % (name, label, len(qs), big, st_[-1], st_[int(0.999 * (len(st_) - 1))]))


def main(argv):
    if argv[:1] == ['conv']:
        goggles_roll_sign()
        return 0
    if argv[:1] == ['fit']:
        d = json.load(open(argv[1], encoding='utf-8'))
        report_fit(d.get('deovr', d))
        return 0
    kinds = [k for k in argv if k in ('deovr', 'youtube')] or ['deovr', 'youtube']
    res = {'when': time.strftime('%Y-%m-%d %H:%M:%S'), 'tool': 'u165b4_live.py'}
    path = os.path.join(OUT, 'u165b4_live-%s-%s.json' % ('-'.join(kinds), time.strftime('%Y%m%d-%H%M%S')))
    for k in kinds:
        run = run_deovr if k == 'deovr' else run_youtube
        say('==== %s (headless) ====' % k)
        try:
            run(res, headless='--visible' not in argv)
        except st.Blocked:
            say('==== %s blocked headless: once visible but off screen, same temporary profile kind ====' % k)
            try:
                run(res, headless=False)
            except st.Blocked:
                pass
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(res, fh, ensure_ascii=False, indent=1)
    say('json: %s' % path)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
