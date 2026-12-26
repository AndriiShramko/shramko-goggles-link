"""Lane 186-queue-freeze: is anybody worse off than with 1.8.5? Random patterns through both queues (u186_replay.py).

    python -X utf8 tests/u186_search.py [--runs 600] [--jobs 6] [--old c1ffce3d] [--first-seed 1] [--grid] [--worst 5]

A pattern: 60 s at 60 or 100 pictures a second; holes in the capture of 12 to 250 ms, 0 to 200 a minute, with the pictures
they owe coming together; reads up to 6 ms late; key pictures up to 3 off their time; and a link: good, slow but fast
enough, through a socket buffer, standing still at times (the write waits), holding bytes back (the write does not
notice), or now and then slow. Every link here carries the stream on average: the lead's rule is for those.

Worse, by the lead's rule: more than 1 s a minute more still picture (gaps over 100 ms), or a p95 from read to panel more
than 5 ms higher and over 35 ms. --grid: holes of 20 to 100 ms in steps of 5, 10 / 43 / 193 a minute, a good link.
"""
import argparse
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), 'eyepiece-pc'), os.path.dirname(HERE)]
import u186_replay as rp  # noqa: E402

STILL_MORE, P95_MORE, P95_FREE = 1.0, 5.0, 35.0
SECONDS = 60


def good(t, size):
    end = t + rp.SEND_S + size / rp.SEND_BPS
    return end, end


class Slow:
    """Every picture takes `load` periods and its share of the bytes."""

    def __init__(self, fps, load):
        self.p, self.k = load / fps * 0.5, load / fps * 0.5 / rp.P_BYTES

    def __call__(self, t, size):
        end = t + self.p + min(size, 4 * rp.P_BYTES) * self.k
        return end, end


class Buffered:
    """A socket buffer of `cap` bytes, emptied at `margin` times the stream's rate."""

    def __init__(self, fps, cap, margin):
        self.rate = margin * (rp.P_BYTES * (fps - 1) + rp.KEY_BYTES)
        self.cap, self.empty = cap, 0.0

    def __call__(self, t, size):
        self.empty = max(self.empty, t) + size / self.rate
        return max(t + 0.0002, self.empty - self.cap / self.rate), self.empty


class Stands:
    """A good link that stands still at random times, for `shortest` to `length` s. held: the write returns, the bytes
    come later. The times do not hang on what is sent: both queues meet the same link."""

    def __init__(self, per_minute, shortest, length, seconds, seed, held=False):
        rnd = random.Random(seed)
        self.at = sorted((rnd.uniform(2, seconds), rnd.uniform(shortest, length)) for _ in range(round(per_minute * seconds / 60)))
        self.held, self.last = held, 0.0

    def __call__(self, t, size):
        end = there = good(t, size)[0]
        for at, length in self.at:
            if at < there and at + length > t:
                there = max(there, at + length)
        there = self.last = max(there, self.last)
        return (end if self.held else there), there


def pattern(seed, fps):
    r = random.Random('%d-%d' % (seed, fps))
    p = dict(fps=fps, seed=seed, per=r.choice((0, 3, 10, 20, 43, 90, 120, 193)), jitter=r.choice((0.0005, 0.002, 0.006)),
             hole=round(r.choice((r.uniform(.012, .06), r.uniform(.02, .1), r.uniform(.05, .25))), 3), wobble=r.choice((0, 0, 1, 2, 3)),
             link=r.choice(('good', 'good', 'slow', 'buffered', 'stands', 'held', 'lumpy')))
    if p['link'] == 'slow':
        p['x'] = (round(r.uniform(0.2, 0.95), 2),)
    elif p['link'] == 'buffered':
        p['x'] = (r.choice((65536, 262144, 1048576)), round(r.uniform(1.1, 3), 2))
    elif p['link'] in ('stands', 'held'):
        p['x'] = (r.choice((3, 10, 43, 120)), round(r.uniform(0.02, 0.15), 3))
    elif p['link'] == 'lumpy':
        p['x'] = (r.choice((30, 100, 300, 600)), round(r.uniform(0.01, 0.06), 3))
    return p


def link(p):
    x = p.get('x')
    if p['link'] == 'slow':
        return Slow(p['fps'], *x)
    if p['link'] == 'buffered':
        return Buffered(p['fps'], *x)
    if p['link'] in ('stands', 'held'):
        return Stands(x[0], x[1], x[1], SECONDS, p['seed'] + 1, p['link'] == 'held')
    if p['link'] == 'lumpy':
        return Stands(x[0], 0.003, x[1], SECONDS, p['seed'] + 1)
    return good


def grid():
    return [dict(fps=fps, seed=seed, per=per, jitter=0.002, hole=hole / 1000, wobble=0, link='good')
            for fps in (60, 100) for per in (10, 43, 193) for hole in range(20, 101, 5) for seed in (1, 2, 3)]


def both(p, old, new):
    rows = rp.holes_a_minute(p['fps'], SECONDS, p['per'], p['hole'], seed=p['seed'], jitter=p['jitter'], wobble=p['wobble'])
    return p, [rp.summary(rp.replay(e, rows, p['fps'], link=link(p), hz=p.get('hz', rp.PANEL_HZ))[0], SECONDS) for e in (old, new)]


def worse(o, n):
    """-> (more still, higher p95) by the lead's rule."""
    return n[3] > o[3] + STILL_MORE, n[1] > o[1] + P95_MORE and n[1] > P95_FREE


CODES = []


def start(ref, consts):
    import eyepiece_pc
    CODES[:] = [rp.load_old(ref), eyepiece_pc]
    for name, value in consts.items():
        assert hasattr(eyepiece_pc, name), name
        setattr(eyepiece_pc, name, value)
    if os.name == 'nt':
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x4000)     # below normal: others work here


def job(p):
    return both(p, *CODES)


def search(patterns, jobs=6, ref='c1ffce3d', consts=None):
    import multiprocessing
    with multiprocessing.Pool(jobs, start, (ref, consts or {})) as pool:
        return pool.map(job, patterns, chunksize=8)


def report(name, found, worst):
    text = '%.0f/%.0f/%.0f still %.1f longest %.0f'
    still = [(n[3] - o[3], p, o, n) for p, (o, n) in found if worse(o, n)[0]]
    p95 = [(n[1] - o[1], p, o, n) for p, (o, n) in found if worse(o, n)[1]]
    mean = [sum(r[k][i] for _p, r in found) / len(found) for k in (0, 1) for i in (3, 1)]
    print('%s: %d runs | worse in still %d, in p95 %d | mean still %.1f -> %.1f s a minute, mean p95 %.0f -> %.0f ms'
          % (name, len(found), len(still), len(p95), mean[0], mean[2], mean[1], mean[3]), flush=True)
    for what, rows in (('still', still), ('p95', p95)):
        for d, p, o, n in sorted(rows, key=lambda r: -r[0])[:worst]:
            print('   %-5s +%.1f  %s | old %s | new %s'
                  % (what, d, {k: v for k, v in p.items() if k not in ('fps', 'hz')}, text % o, text % n), flush=True)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('--runs', type=int, default=600)
    a.add_argument('--first-seed', type=int, default=1)
    a.add_argument('--jobs', type=int, default=6)
    a.add_argument('--old', default='c1ffce3d')
    a.add_argument('--fps', type=int, nargs='*', default=[60, 100])
    a.add_argument('--grid', action='store_true')
    a.add_argument('--worst', type=int, default=3)
    a.add_argument('--panel', type=float, default=rp.PANEL_HZ, help='refreshes a second of the panel')
    a.add_argument('--set', nargs='*', default=[], metavar='NAME=VALUE', help='a constant of eyepiece_pc to try')
    a = a.parse_args()
    consts = {k: float(v) for k, v in (c.split('=') for c in a.set)}
    if a.grid:
        found = search(grid(), a.jobs, a.old, consts)
        for fps in a.fps:
            for per in (10, 43, 193):
                report('%d fps, grid, %d a minute' % (fps, per),
                       [f for f in found if f[0]['fps'] == fps and f[0]['per'] == per], a.worst)
    if a.runs:
        for fps in a.fps:
            report('%d fps, random' % fps, search([dict(pattern(s, fps), hz=a.panel) for s in range(a.first_seed, a.first_seed + a.runs)],
                                                  a.jobs, a.old, consts), a.worst)


if __name__ == '__main__':
    main()
