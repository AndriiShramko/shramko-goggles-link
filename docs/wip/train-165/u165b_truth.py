"""Acceptance 2 on the predict paths, measured against the head 50 ms later (the prediction's target).
Truth = the raw path's view at the first pose >= t + 50 ms. Per fixture and predict path:
- the poses where the new view is > 0.5 deg from 1.6.3's: error to the truth of 1.6.3 and of the new (mean, p95);
- all poses of the 1.6.3 reference (|raw pitch| < 60): the same error, mean and p95;
- vr360 only: the view step at the poses where the player switches predictor (|raw pitch| crosses 60) against the
  largest step elsewhere on a slow head (< 2 deg)."""
import bisect
import sys
sys.path[:0] = ['C:/dev/ggl-wt/u165-look/tests', 'C:/dev/ggl-wt/u165-look/eyepiece-pc']
import u165_replay as rp
from vr360 import view_math as vm


def p95(v):
    s = sorted(v)
    return s[min(len(s) - 1, int(round(0.95 * (len(s) - 1))))]


def stats(v):
    return 'mean %.2f p95 %.2f' % (sum(v) / len(v), p95(v)) if v else '-'


ref = rp.load_ref163()
for n in rp.FIXTURES:
    fx = rp.load(n)
    ts = [r[0] for r in fx.rows]
    steps = rp.head_steps(fx.rows)
    for path, rawp in (('web360 predict', 'web360 raw'), ('vr360 predict', 'vr360 raw')):
        out, raw = rp.views(fx, path), rp.views(fx, rawp)
        f = rp.step_fn(path)
        r163 = ref[(n, path)]
        err = {}
        for k in r163:
            j = bisect.bisect_left(ts, ts[k] + 50000)
            if j < len(ts):
                err[k] = (f(r163[k], raw[j]), f(out[k], raw[j]))
        bad = [k for k in r163 if f(r163[k], out[k]) > 0.5 and k in err]
        print('%s %-14s over 0.5: %d of %d | bad poses: 1.6.3 %s, new %s | all: 1.6.3 %s, new %s' % (
            n, path, len(bad), len(r163), stats([err[k][0] for k in bad]), stats([err[k][1] for k in bad]),
            stats([e[0] for e in err.values()]), stats([e[1] for e in err.values()])))
        if path.startswith('vr360'):
            pole = [abs(r[3]) > vm.POLE_FROM for r in fx.rows]
            sw = [k for k in range(1, len(out)) if pole[k] != pole[k - 1]]
            sw_steps = [f(out[k - 1], out[k]) for k in sw]
            other = [f(out[k - 1], out[k]) for k in range(1, len(out)) if k not in sw and steps[k] < rp.SLOW_DEG]
            print('    switches %d: view step max %.2f (head step there max %.2f); elsewhere slow-head max %.2f' % (
                len(sw), max(sw_steps) if sw_steps else 0, max(steps[k] for k in sw) if sw else 0, max(other)))
