"""Acceptance 2 on the predict paths: where the new view is > 0.5 deg from 1.6.3's, which one is nearer the head
50 ms later (the prediction's target)? Truth = the raw path's view at the first pose >= t + 50 ms."""
import bisect
import sys
sys.path[:0] = ['C:/dev/ggl-wt/u165-look/tests', 'C:/dev/ggl-wt/u165-look/eyepiece-pc']
import u165_replay as rp

ref = rp.load_ref163()
for n in rp.FIXTURES:
    fx = rp.load(n)
    ts = [r[0] for r in fx.rows]
    for path, rawp in (('web360 predict', 'web360 raw'), ('vr360 predict', 'vr360 raw')):
        out, raw = rp.views(fx, path), rp.views(fx, rawp)
        f = rp.step_fn(path)
        bad = [k for k in ref[(n, path)] if f(ref[(n, path)][k], out[k]) > 0.5]
        e_old, e_new, nearer = [], [], 0
        for k in bad:
            j = bisect.bisect_left(ts, ts[k] + 50000)
            if j >= len(ts):
                continue
            eo, en = f(ref[(n, path)][k], raw[j]), f(out[k], raw[j])
            e_old.append(eo)
            e_new.append(en)
            nearer += en < eo
        if bad:
            print('%s %-14s over 0.5: %d poses (of %d); error to the head 50 ms later: 1.6.3 mean %.2f max %.2f, new '
                  'mean %.2f max %.2f; new nearer in %d' % (n, path, len(bad), len(ref[(n, path)]), sum(e_old) / len(e_old),
                                                            max(e_old), sum(e_new) / len(e_new), max(e_new), nearer))
        else:
            print('%s %-14s over 0.5: 0' % (n, path))
