"""u165-look B4b (lead 36, decision 3 and 4): the owner's worn fixtures through a version's DeoVR direct path into the
DeoVR camera as measured live (B4a: Ry(alpha) Rx(beta - 90) Rz(-gamma) of the adapter's numbers, `rp.PAGE_CAMERA_ROLL`).

    python -X utf8 u165b4b_replay.py CODE_DIR LABEL      # CODE_DIR = a version's eyepiece-pc (1.6.3: git archive 02d7928)
    python -X utf8 u165b4b_replay.py steps               # decision 4: the single big head steps in run2 / S1o

Per fixture and variant (R zeros on / off, prediction on / off): picture steps > 20 deg while the head turned < 2 deg
between two poses (`rp.jumps` on 'web360 deovr *'), their max, and the largest picture step anywhere. The page numbers
are what the version's own `sites.DeoVRDirect.set` puts on the wire, after its own `Web360Session._send` (PoseMap.site
with the R zeros, the predictor), as the session sent them in R5.
"""
import copy
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


def replay(code, label):
    sys.path[:0] = [os.path.join(ROOT, 'tests'), code]
    import u165_replay as rp
    from web360 import sites
    print('%s: web360 from %s' % (label, os.path.dirname(sites.__file__)))
    for name in rp.FIXTURES:
        fx = rp.load(name)
        steps = rp.head_steps(fx.rows)
        variants = [('R on', fx)]
        if fx.recentre:
            off = copy.copy(fx)
            off.recentre = None
            variants.append(('R off', off))
        for rlabel, f in variants:
            # 'auto' in a replay = the conservative 50 ms; R5 lp4 ran at 60 ms (console: "head pose 60 ms ahead")
            for kind, ms in (('pred50', rp.WEB_PREDICT[0]), ('pred60', '60'), ('raw', rp.WEB_PREDICT[1])):
                out = rp.web360_views(f, ms, page='deovr')
                found = rp.jumps(f, 'web360 deovr predict', out=out, steps=steps)
                pic = [rp.picture_step(a, b) for a, b in zip(out, out[1:])]
                slow = [s for s, h in zip(pic, steps[1:]) if h < rp.SLOW_DEG]
                t0 = f.rows[0][0]
                big = sorted(((s, k + 1) for k, s in enumerate(pic) if steps[k + 1] < rp.SLOW_DEG and s > 10.0),
                             reverse=True)
                where = ' '.join('GO+%.2fs(%.1f, head %.1f, raw p %.0f y %.0f r %.0f)' % (
                    (f.rows[k][0] - t0) / 1e6 + 40.0 * (name == 'lp4'), s, steps[k], f.rows[k][3], f.rows[k][2],
                    f.rows[k][4]) for s, k in big[:3])
                print('%-5s %-5s %-7s jumps %d, max picture step (head < 2) %.2f, max anywhere %.2f; > 10 deg %d %s' % (
                    name, rlabel, kind, len(found), max(slow), max(pic), len(big), where))


def big_steps():
    sys.path[:0] = [os.path.join(ROOT, 'tests'), os.path.join(ROOT, 'eyepiece-pc')]
    import u165_replay as rp
    for name in ('run2', 's1o'):
        fx = rp.load(name)
        steps = rp.head_steps(fx.rows)
        dts = [(b[0] - a[0]) / 1000.0 for a, b in zip(fx.rows, fx.rows[1:])]
        med = statistics.median(dts)
        for k in sorted(range(1, len(steps)), key=lambda i: -steps[i])[:2]:
            r0, r1 = fx.rows[k - 1], fx.rows[k]
            back = rp.rot_angle(rp.head_matrix(*fx.rows[k - 1][2:]), rp.head_matrix(*fx.rows[k + 1][2:])) \
                if k + 1 < len(fx.rows) else float('nan')
            print('%-4s k %d: head step %.2f deg, dt %.1f ms (median %.1f), %.0f deg/s; poses %s -> %s; k-1 to k+1 '
                  '%.2f; next step %.2f' % (name, k, steps[k], dts[k - 1], med, steps[k] / max(dts[k - 1], 1e-3) * 1e3,
                                          tuple(round(v, 1) for v in r0[2:]), tuple(round(v, 1) for v in r1[2:]),
                                          back, steps[k + 1] if k + 1 < len(steps) else float('nan')))


if __name__ == '__main__':
    if sys.argv[1:2] == ['steps']:
        big_steps()
    else:
        replay(os.path.abspath(sys.argv[1]), sys.argv[2])
