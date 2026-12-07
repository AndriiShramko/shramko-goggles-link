"""u165-look B3: picture-level numbers per fixture and path, plus the review's synthetic and worn-offset paths.

Usage: python u165b3_measure.py [fixtures] [synthetic] [old]   ("old" = the e5287dd blend start: 60 for every head)
Per path: jumps (view step > 20 while the head < 2), max view step while the head < 2, and the picture against the
head after R (`u165_replay.picture_errors`): whole angle and forward angle, max and p95 over |raw pitch| > 60.
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path[:0] = [os.path.join(ROOT, 'tests'), os.path.join(ROOT, 'eyepiece-pc')]
import u165_replay as rp  # noqa: E402
from vr360 import view_math as vm  # noqa: E402
import test_u165_look_adv as adv  # noqa: E402


def p95(v):
    s = sorted(v)
    return s[min(len(s) - 1, int(round(0.95 * (len(s) - 1))))] if s else 0.0


def line(fx, path, pole=60.0):
    out = rp.views(fx, path)
    steps = rp.head_steps(fx.rows)
    f = rp.step_fn(path)
    slow = [f(out[k - 1], out[k]) for k in range(1, len(out)) if steps[k] < rp.SLOW_DEG]
    found = rp.jumps(fx, path, out=out, steps=steps)
    err = rp.picture_errors(fx, path, out=out)
    far = [e for e, row in zip(err, fx.rows) if abs(row[3]) > pole]
    whole, fwd = [e[0] for e in far], [e[1] for e in far]
    return ('%-7s %-19s jumps %d  slow-step max %6.2f  picture max %6.2f p95 %6.2f  forward max %6.2f p95 %6.2f'
            '  (all poses: picture max %6.2f forward max %6.2f)' % (
                fx.name, path, len(found), max(slow) if slow else 0.0, max(whole or [0]), p95(whole),
                max(fwd or [0]), p95(fwd), max(e[0] for e in err), max(e[1] for e in err)))


def synthetic():
    lin = adv._lin
    cases = []
    for roll in (0.0, 5.0, 20.0):
        cases.append(adv._fixture('nod30-roll%g' % roll, [rp.head_matrix(20.0, th, roll) for th in lin(-40.0, -120.0, 401)]))
    cases.append(adv._fixture('nod45', [rp.head_matrix(20.0, th, 0.0) for th in lin(-40.0, -135.0, 476)]))
    cases.append(adv._fixture('lie30', [rp.head_matrix(0.0, th, 0.0) for th in lin(40.0, 120.0, 401)]))
    cases.append(adv._fixture('rnod-20', [rp.head_matrix(20.0, th, 0.0) for th in lin(-40.0, -120.0, 401)],
                              (20.0, -20.0, 0.0)))
    cases.append(adv._fixture('spin-89', [rp.head_matrix(a, -89.0, 0.0) for a in lin(0.0, 360.0, 401)]))
    cases.append(adv._fixture('roll-80', [rp.head_matrix(0.0, -80.0, r) for r in lin(-90.0, 90.0, 401)]))
    return cases


def worn(names=rp.FIXTURES, degs=(2.0, 4.0, 6.0)):
    out = []
    for n in names:
        fx = rp.load(n)
        for d in degs:
            for sgn in (1, -1):
                w = adv._worn_lower(fx, sgn * d)
                w.name = '%s%+gx' % (n, sgn * d)
                out.append(w)
    return out


if __name__ == '__main__':
    args = sys.argv[1:] or ['fixtures']
    if 'old' in args:
        vm.POLE_FROM_PAST = vm.POLE_FROM
    if 'fixtures' in args:
        for n in rp.FIXTURES:
            fx = rp.load(n)
            for path in rp.ALL_PATHS:
                print(line(fx, path))
    if 'synthetic' in args:
        for fx in synthetic():
            for path in ('web360 raw', 'web360 deovr raw', 'web360 youtube raw', 'vr360 raw', 'vr360 predict'):
                print(line(fx, path, pole=0.0))
    if 'worn' in args:
        for fx in worn():
            for path in ('web360 raw', 'web360 predict', 'web360 deovr predict', 'web360 youtube predict', 'vr360 predict'):
                found = rp.jumps(fx, path)
                print('%-9s %-19s jumps %d %s' % (fx.name, path, len(found),
                                                  adv._report(fx, found) if found else ''))
    ys = [(th / 100.0, vm.head_pose(0.0, -th / 100.0, 180.0)[0][0]) for th in range(3000, 9000)]
    flip = [a for (a, y0), (_, y1) in zip(ys, ys[1:]) if abs(vm.wrap180(y1 - y0)) > 90.0]
    print('circle (roll 180, c = -1): continuous yaw turns 180 at raw |pitch| %s (%s deg past the pole)'
          % (flip, ['%.1f' % (90.0 - a) for a in flip]))
    _ = math
