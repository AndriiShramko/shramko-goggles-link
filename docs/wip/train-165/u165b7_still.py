"""u165-look B7 item 4 (review 3 m2): goggles lying still vs worn, measured on the recorded raw poses.

For each recording: 1.5 s windows (goggles clock, step 0.1 s, never across a gap > 0.1 s); per window
- spread = the largest rotation angle (deg) between a pose of the window and the window's first pose (pole-safe);
- axis = the largest (max - min) of the raw yaw (unwrapped), pitch, roll.
Desk = lying still; worn = on the head. Prints percentiles, the extreme windows and the separation.

Usage: python -X utf8 docs/wip/train-165/u165b7_still.py [--win 1.5] [--pickup]
"""
import argparse
import csv
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
EV = 'U:/Temp/goggles-video/train-165/b6'
DATA = os.path.join(REPO, 'tests', 'data')
RUN2_GO_ROW = 256       # journal-run2.txt: GO = raw pose moved 15.6 deg within 2 s (row 256)

DESK = {'run1 stand (L36-4, noGO)': (os.path.join(EV, 'web360-pose-run1-stand-noGO.csv'), None)}
WORN = {'run2 after GO (L36-4)': (os.path.join(EV, 'web360-pose-run2.csv'), RUN2_GO_ROW)}
for _n in ('lp4', 'run2', 's1o', 'l364'):
    WORN['fixture u165_%s' % _n] = (os.path.join(DATA, 'u165_%s.csv' % _n), None)


def load(path, start=None, stop=None):
    with open(path, encoding='utf-8') as f:
        rows = list(csv.DictReader(ln for ln in f if not ln.startswith('#')))
    rows = rows[start or 0:stop]
    t = np.array([float(r['t_dev_us']) for r in rows]) / 1e6
    a = np.array([[float(r['yaw']), float(r['pitch']), float(r['roll'])] for r in rows])
    return t, a


def matrices(a):
    y, p, r = np.radians(a).T
    cy, sy, cp, sp, cr, sr = np.cos(y), np.sin(y), np.cos(p), np.sin(p), np.cos(r), np.sin(r)
    ry = np.zeros((len(a), 3, 3)); ry[:, 0, 0] = cy; ry[:, 0, 2] = sy; ry[:, 1, 1] = 1; ry[:, 2, 0] = -sy; ry[:, 2, 2] = cy
    rx = np.zeros_like(ry); rx[:, 0, 0] = 1; rx[:, 1, 1] = cp; rx[:, 1, 2] = -sp; rx[:, 2, 1] = sp; rx[:, 2, 2] = cp
    rz = np.zeros_like(ry); rz[:, 0, 0] = cr; rz[:, 0, 1] = -sr; rz[:, 1, 0] = sr; rz[:, 1, 1] = cr; rz[:, 2, 2] = 1
    return ry @ rx @ rz


def angle(m0, ms):
    tr = np.einsum('ij,nij->n', m0, ms)          # trace(m0^T m)
    return np.degrees(np.arccos(np.clip((tr - 1.0) / 2.0, -1.0, 1.0)))


def windows(t, a, win, step=0.1, gap=0.1):
    """(t0, spread, axis) per window."""
    m = matrices(a)
    yaw = np.degrees(np.unwrap(np.radians(a[:, 0])))
    breaks = np.where(np.diff(t) > gap)[0] + 1
    out = []
    for seg in np.split(np.arange(len(t)), breaks):
        if len(seg) < 2 or t[seg[-1]] - t[seg[0]] < win:
            continue
        ts = t[seg]
        start = ts[0]
        while start + win <= ts[-1]:
            i0, i1 = np.searchsorted(ts, start), np.searchsorted(ts, start + win, 'right')
            idx = seg[i0:i1]
            spread = angle(m[idx[0]], m[idx]).max()
            axis = max(np.ptp(yaw[idx]), np.ptp(a[idx, 1]), np.ptp(a[idx, 2]))
            out.append((t[idx[0]], spread, axis))
            start += step
    return out


PCT = (0, 1, 5, 50, 95, 99, 100)


def show(name, w):
    s = np.array([x[1] for x in w]); ax = np.array([x[2] for x in w])
    print('%-28s n=%6d spread %s | axis %s' % (name, len(w), ' '.join('%.3f' % v for v in np.percentile(s, PCT)),
                                                ' '.join('%.3f' % v for v in np.percentile(ax, PCT))))
    return s, ax


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--win', type=float, default=1.5)
    ap.add_argument('--pickup', action='store_true', help='print run2 from the start to GO+6 s: speed and pitch')
    o = ap.parse_args()
    print('window %.1f s; percentiles %s of spread (deg) | axis range (deg)' % (o.win, PCT))
    desk, worn = [], []
    for name, (path, start) in DESK.items():
        t, a = load(path, start)
        print('%s: %d rows, %.1f s' % (name, len(t), t[-1] - t[0]))
        w = windows(t, a, o.win)
        desk.append((name, w)); show(name, w)
        top = sorted(w, key=lambda x: -x[1])[:3]
        print('  largest desk windows (t from start s, spread, axis):', [(round(x[0] - t[0], 1), round(x[1], 3),
                                                                           round(x[2], 3)) for x in top])
    for name, (path, start) in WORN.items():
        t, a = load(path, start)
        w = windows(t, a, o.win)
        worn.append((name, w)); show(name, w)
        low = sorted(w, key=lambda x: x[1])[:2]
        print('  stillest worn windows (t from start s, spread, axis):', [(round(x[0] - t[0], 1), round(x[1], 3),
                                                                            round(x[2], 3)) for x in low])
    ds = np.concatenate([[x[1] for x in w] for _, w in desk]); ws = np.concatenate([[x[1] for x in w] for _, w in worn])
    da = np.concatenate([[x[2] for x in w] for _, w in desk]); wa = np.concatenate([[x[2] for x in w] for _, w in worn])
    print('ALL desk  spread max %.4f p99 %.4f | axis max %.4f' % (ds.max(), np.percentile(ds, 99), da.max()))
    print('ALL worn  spread min %.4f p1 %.4f p5 %.4f | axis min %.4f (n=%d windows)'
          % (ws.min(), np.percentile(ws, 1), np.percentile(ws, 5), wa.min(), len(ws)))
    print('RATIO worn min / desk max: spread %.1f, axis %.1f; geometric middle spread %.3f deg'
          % (ws.min() / ds.max(), wa.min() / da.max(), (ws.min() * ds.max()) ** 0.5))
    if o.pickup:
        t, a = load(WORN['run2 after GO (L36-4)'][0], 0, RUN2_GO_ROW + 600)
        m = matrices(a)
        print('run2 start: rows 0..%d; t rel. GO, pitch, speed deg/s over 0.1 s, spread from row 0' % (len(t) - 1))
        for i in range(0, len(t) - 10, 10):
            sp = angle(m[i], m[i + 10:i + 11])[0] / (t[i + 10] - t[i])
            print('  %6.2f  pitch %7.2f  speed %7.1f  from start %6.2f' % (t[i] - t[RUN2_GO_ROW], a[i, 1], sp,
                                                                          angle(m[0], m[i:i + 1])[0]))


if __name__ == '__main__':
    main()
