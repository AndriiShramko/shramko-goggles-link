import sys
sys.path[:0] = ['C:/dev/ggl-wt/u165-look/tests', 'C:/dev/ggl-wt/u165-look/eyepiece-pc']
import u165_replay as rp
from vr360 import view_math as vm

ref = rp.load_ref163()
fxs = {n: rp.load(n) for n in rp.FIXTURES}
steps = {n: rp.head_steps(fxs[n].rows) for n in rp.FIXTURES}
configs = [tuple(float(x) for x in a.split(',')) for a in sys.argv[1:]]
for to, past, k in configs:
    vm.POLE_TO, vm.POLE_TO_PAST, vm.POLE_K = to, past, k
    line = []
    for n in rp.FIXTURES:
        fx = fxs[n]
        for path in rp.PATHS:
            out = rp.views(fx, path)
            f = rp.step_fn(path)
            js = rp.jumps(fx, path, out=out, steps=steps[n])
            a2 = max(f(ref[(n, path)][kk], out[kk]) for kk in ref[(n, path)])
            allstep = max(f(out[i - 1], out[i]) for i in range(1, len(out)) if steps[n][i] < rp.SLOW_DEG)
            line.append('%s/%s j%d s%.0f a%.2f' % (n, path.replace('web360 ', 'w').replace('vr360 ', 'v'), len(js), allstep, a2))
    print('TO %g PAST %g K %g: ' % (to, past, k) + ' | '.join(line), flush=True)
