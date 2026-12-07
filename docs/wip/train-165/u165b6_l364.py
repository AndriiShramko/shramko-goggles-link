"""u165-look B6: the L36-4 worn run (Andrey, Goggles 3, DeoVR, R pressed at GO+20 with the head at pitch -87.6).

  python -X utf8 docs/wip/train-165/u165b6_l364.py [--write] [--cut A B]

- the worn pitch: the head pitch while Andrey looked straight ahead (GO .. GO+20 s and the still, level phases);
- the replay of the run from the R on through the program's own pose path (tests/u165_replay.py), every path:
  picture steps > 20 deg while the head moved < 2 deg, and |page pitch - head pitch| where the head is level;
- --write: the trimmed fixture tests/data/u165_l364.csv (the R pose in the header, rows A .. B s after the R).
Source: U:/Temp/goggles-video/train-165/b6/web360-pose-run2.csv (copied from the tester's L36-4-out).
"""
import argparse
import datetime
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path[:0] = [os.path.join(REPO, 'tests'), os.path.join(REPO, 'eyepiece-pc')]
import u165_replay as rp  # noqa: E402

SRC = 'U:/Temp/goggles-video/train-165/b6/web360-pose-run2.csv'
OFFSET_S = 1796523021.375        # clock-anchor.txt: wall = perf + offset (t_pc_* are perf microseconds)
GO_ROW = 256                     # journal: GO at row 256 (yaw -23.6 pitch -30.7 roll 4.5)
R_POSE = (-125.4, -87.6, 110.0)  # analysis-run2.txt: the pose at the R (14:21:26)
STILL_DEG = 5.0                  # a still head: turned < this within 1 s
LEVEL_DEG = 15.0                 # head level: |raw pitch| <= this (the tester's 1276 rows over the whole run after R)
OUT = os.path.join(REPO, 'tests', 'data', 'u165_l364.csv')


def clock(t_us):
    return datetime.datetime.fromtimestamp(t_us / 1e6 + OFFSET_S).strftime('%H:%M:%S.%f')[:-4]


def load():
    rows = []
    with open(SRC, encoding='utf-8') as f:
        next(f)
        for line in f:
            t, rx, tx, y, p, r = line.strip().split(',')
            rows.append((int(t), float(rx), float(tx), float(y), float(p), float(r)))
    return rows


def pct(v, q):
    s = sorted(v)
    return s[min(len(s) - 1, int(round(q * (len(s) - 1))))]


def worn_pitch(rows, go, r_at):
    print('GO row %d %s pose %.1f %.1f %.1f; R row %d %s pose %.1f %.1f %.1f (GO+%.2f s)' % (
        go, clock(rows[go][1]), *rows[go][3:], r_at, clock(rows[r_at][1]), *rows[r_at][3:],
        (rows[r_at][0] - rows[go][0]) / 1e6))
    for a, b in ((0, 3), (0, 5), (0, 10), (0, 20)):
        seg = [x[4] for x in rows if 0 <= (x[0] - rows[go][0]) / 1e6 - a < b - a]
        print('  GO+%d..%d s: pitch median %.1f p10 %.1f p90 %.1f min %.1f max %.1f (%d rows)' % (
            a, b, statistics.median(seg), pct(seg, 0.1), pct(seg, 0.9), min(seg), max(seg), len(seg)))
    # still and level: 1 s windows where the head turned < STILL_DEG from the window's first pose, |pitch| < 25
    phases, cur = [], None
    for k in range(go, len(rows) - 100, 50):
        m0 = rp.head_matrix(*rows[k][3:])
        still = max(rp.rot_angle(m0, rp.head_matrix(*rows[j][3:])) for j in range(k, k + 100, 5)) < STILL_DEG
        level = abs(rows[k][4]) < 25.0
        if still and level:
            if cur and cur[1] >= k:
                cur[1] = k + 100
            else:
                cur = [k, k + 100]
                phases.append(cur)
    allp = []
    for a, b in phases:
        seg = [x[4] for x in rows[a:b]]
        rl = [x[5] for x in rows[a:b]]
        allp += seg
        print('  still+level %s GO+%5.1f s, %.1f s: pitch median %.1f (min %.1f max %.1f), roll median %.1f' % (
            clock(rows[a][1]), (rows[a][0] - rows[go][0]) / 1e6, (rows[b - 1][0] - rows[a][0]) / 1e6,
            statistics.median(seg), min(seg), max(seg), statistics.median(rl)))
    if allp:
        print('  all still+level phases: %d rows, pitch median %.1f p10 %.1f p90 %.1f, IQR %.1f..%.1f' % (
            len(allp), statistics.median(allp), pct(allp, 0.1), pct(allp, 0.9), pct(allp, 0.25), pct(allp, 0.75)))


def fixture(rows, r_at, a=0.0, b=1e9):
    t0 = rows[r_at][0]
    keep = [(t, round((tx - rx) / 1000.0, 1), y, p, r) for t, rx, tx, y, p, r in rows[r_at + 1:]
            if a <= (t - t0) / 1e6 < b]
    return rp.Fixture('l364', keep, rows[r_at][3:])


def measure(fx, paths):
    level = [k for k, row in enumerate(fx.rows) if abs(row[3]) <= LEVEL_DEG]
    print('fixture: %d rows, %.1f s; head level (|pitch| <= %.0f): %d rows' % (
        len(fx.rows), (fx.rows[-1][0] - fx.rows[0][0]) / 1e6, LEVEL_DEG, len(level)))
    for path in paths:
        out = rp.views(fx, path)
        found = rp.jumps(fx, path, out=out)
        if path.startswith('web360'):
            d = [abs(rp.SITE_TO_HEAD[1] * out[k][1] - fx.rows[k][3]) for k in level]
        else:
            d = [abs(out[k][1] - fx.rows[k][3]) for k in level]
        print('  %-26s jumps > 20 deg: %3d | level: |page pitch - head pitch| median %.1f max %.1f | %s' % (
            path, len(found), statistics.median(d), max(d), rp.describe(fx, found, 3)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--cut', nargs=2, type=float, default=(0.0, 1e9))
    ap.add_argument('--paths', default='web360 deovr predict@60')
    ap.add_argument('--fixture', action='store_true', help='measure tests/data/u165_l364.csv instead of the source')
    a = ap.parse_args()
    rows = load()
    print('rows %d, %s .. %s' % (len(rows), clock(rows[0][1]), clock(rows[-1][1])))
    r_at = min(range(len(rows)), key=lambda k: sum(abs(u - v) for u, v in zip(rows[k][3:], R_POSE)))
    worn_pitch(rows, GO_ROW, r_at)
    fx = rp.load('l364') if a.fixture else fixture(rows, r_at, *a.cut)
    paths = rp.ALL_PATHS if a.paths == 'all' else [] if a.paths == 'none' else a.paths.split(';')
    if paths:
        measure(fx, paths)
    if a.write:
        with open(OUT, 'w', encoding='utf-8', newline='\n') as f:
            f.write('# u165-look fixture l364 (B6): raw head pose of the owner wearing Goggles 3 on DeoVR, L36-4 run 2 '
                    '(07.12), cut from %s\n' % SRC.replace('U:/Temp/goggles-video/train-165/b6/', 'L36-4-out/'))
            f.write('# rows %.1f .. %.1f s after the R the tester pressed at GO+20 s (%s) with the head looking '
                    'almost straight down\n' % (a.cut[0], min(a.cut[1], (fx.rows[-1][0] - rows[r_at][0]) / 1e6),
                                                clock(rows[r_at][1])))
            f.write('# recentre: yaw %.4f pitch %.4f roll %.4f\n' % rows[r_at][3:])
            f.write('# columns: t_dev_us = goggles clock; age_ms = PC receive -> send; yaw, pitch, roll = the '
                    "goggles' own degrees\n")
            f.write('t_dev_us,age_ms,yaw,pitch,roll\n')
            for t, age, y, p, r in fx.rows:
                f.write('%d,%.1f,%.4f,%.4f,%.4f\n' % (t, age, y, p, r))
        print('wrote %s (%d bytes)' % (OUT, os.path.getsize(OUT)))


if __name__ == '__main__':
    main()
