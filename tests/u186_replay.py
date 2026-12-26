"""Lane 186-queue-freeze replay harness: arrival times of pictures through the sender's own FreshQueue, on a clock of
its own (no thread, no sleep, no ffmpeg, no goggles).

    python -X utf8 tests/u186_replay.py --old c1ffce3d        the table old code against this tree's

Models. The link's numbers are measured on the 94 recorded rig runs of 19.-22.12.2026 (302,000 pictures), the receiver
is read from its source (natartos f51ba1d, mods/eyepiece/bridge), not measured on goggles:
- the sender picks PICK_S after a picture was read, one send takes SEND_S + size / SEND_BPS; a write that meets a
  stall of the link ends when the stall ends;
- eyepiece_bridge.c q_push: 16 pictures; a key picture throws away what waits when more than one waits; a 17th picture
  throws all of it away and waits for a key; the decoder takes DECODE_S a picture (sim/fake_hal.c: 2.9 ms);
- hwdec.c cb_frame_full + dispout.c dispout_push: a decoded picture goes into the display queue at once: DISPLAY_CAP
  places, a push into a full one is refused (-1001) and that picture is never seen, though the next ones still refer to
  it. The panel takes one per refresh in order; nothing skips ahead;
- every 600 pushes the receiver writes "dispout: pushed N, returned N, ..." to the PC (dispout_push).

A recorded gap (tests/data/u186_gaps.csv, cut from the runs' sends.csv) has no rows for the pictures the queue dropped.
`filled` puts them back: the encoder kept its 60 a second through every gap, so the pictures are known by number, not by
time. MADE UP is how the first ones came: `together` of them at once at the end of a hole that long, as in the 21 gaps
with a hole right before them.
"""
import csv
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, 'data', 'u186_gaps.csv')
PICK_S, SEND_S, SEND_BPS, DECODE_S, RECV_CAP = 0.00065, 0.0004, 500e6, 0.0029, 16
DISPLAY_CAP, PANEL_HZ = 6, 100.079
P_BYTES, KEY_BYTES = 40_000, 450_000


def recorded():
    """{run: [(t in s, bytes, key)]}, as sent."""
    runs = {}
    with open(DATA, encoding='utf-8') as f:
        for r in csv.DictReader(f):
            runs.setdefault(r['run'], []).append((int(r['t_us']) / 1e6, int(r['bytes']), r['key'] == '1'))
    return runs


def filled(rows, fps=60, together=4):
    """(rows with the dropped pictures of the one gap put back, time the burst came)."""
    i = max(range(1, len(rows)), key=lambda k: rows[k][0] - rows[k - 1][0])
    a, b = rows[i - 1][0], rows[i][0]
    assert rows[i][2], 'every recorded gap ends on a key picture'
    n = round((b - a) * fps) - 1
    size = sorted(r[1] for r in rows if not r[2])[len(rows) // 2]
    step = (b - a) / (n + 1)
    burst = a + together * step
    lost = [(max(a + k * step, burst), size, False) for k in range(1, n + 1)]
    return rows[:i] + lost + rows[i:], burst


def steady(fps, seconds, phase=0.0, key_s=1.0):
    """Pictures at `fps`, a key every key_s, the first key `phase` s before the start of the time."""
    every = round(fps * key_s)
    first = round(phase * fps)
    return [(k / fps, KEY_BYTES if (k + first) % every == 0 or k == 0 else P_BYTES, (k + first) % every == 0 or k == 0)
            for k in range(round(fps * seconds))]


def with_hole(rows, at, hole, together):
    """A hole of `hole` s in the capture at `at`, then `together` pictures at once (the owed ones), then as before. The
    owed pictures the hole had room for and `together` leaves out were never made."""
    inside = [r for r in rows if at < r[0] <= at + hole]
    keep = inside[-together:]
    more = [r for r in rows if r[0] > at + hole][:max(0, together - len(keep))]
    burst = [(at + hole, r[1], r[2]) for r in keep + more]
    return [r for r in rows if r[0] <= at] + burst + [r for r in rows if r[0] > at + hole][len(more):]


class Goggles:
    """The receiver, fed with (arrival, row) in order; `shown` = [(refresh that shows it first, read at)]."""

    def __init__(self, hz=PANEL_HZ, log=None):
        self.shown, self.waiting, self.need_key, self.decoder = [], [], True, 0.0
        self.display, self.tick, self.n, self.hz, self.log = [], 0.0, 0, hz, log
        self.pushed = self.refused = self.reclaimed = 0
        self.flying = []

    def run(self, until):
        """Everything up to `until`, in the order of time."""
        while True:
            arrives = self.flying[0][0] if self.flying else 1e18
            decoded = max(self.decoder, self.waiting[0][0]) + DECODE_S if self.waiting else 1e18
            if min(arrives, decoded) > until:
                break
            if arrives < decoded:
                self.arrived(*self.flying.pop(0))
                continue
            row = self.waiting.pop(0)[1]
            self.decoder = decoded
            self.refresh(self.decoder)
            if len(self.display) >= DISPLAY_CAP:
                self.refused += 1
                continue
            self.display.append(row[0])
            self.pushed += 1
            if self.pushed % 600 == 0 and self.log is not None:
                returned = self.pushed - len(self.display) - 1          # the one on the panel is not back yet
                self.log('dispout: pushed %d, returned %d, reclaimed (display drops) 0, errors %d'
                         % (self.pushed, returned, self.refused), self.decoder)
        self.refresh(until)

    def refresh(self, until):
        while self.tick <= until:
            if self.display:
                self.shown.append((self.tick, self.display.pop(0)))
            elif until - self.tick > 1.0:                                # nothing to show for long: jump
                self.n += int((until - self.tick) * self.hz) - 1
            self.n += 1
            self.tick = self.n / self.hz

    def take(self, at, row):
        """Bytes on their way: complete there at `at`."""
        self.flying.append((at, row))

    def arrived(self, at, row):
        if self.need_key and not row[2]:
            return
        self.need_key = False
        if row[2] and len(self.waiting) > 1:
            self.waiting.clear()
        if len(self.waiting) >= RECV_CAP:
            self.waiting.clear()
            self.need_key = True
            return
        self.waiting.append((at, row))


def replay(e, rows, fps, stall=None, send_s=None, hz=PANEL_HZ, model=True, link=None, calm=0.0):
    """rows through e.FreshQueue(fps), the link and the goggles -> [(shown at, read at)] and the queue.
    stall = (from, to): the link takes nothing. send_s(t, size): another link; link(t, size) -> (the write returns, the
    bytes are there): one with a buffer. model=False: without the panel's count, which is the rule of 1.8.5. calm: so many
    seconds without a late picture came before (the budget is saved up while the stream runs)."""
    q = e.FreshQueue(fps, 1, clock=lambda: 0.0)
    panel = e.PanelLead() if model and hasattr(e, 'PanelLead') else None
    if panel is not None:
        q.panel = panel
        q.late_left = max(q.late_left, min(fps, calm * fps * e.LATE_SHARE))
    goggles = Goggles(hz, log=panel.report if panel is not None else None)
    t, i, q.longest_wait, q.lost = 0.0, 0, 0.0, []

    def send(t, size):
        if stall is not None and stall[0] <= t < stall[1]:
            t = stall[1]
        end = t + (send_s(t, size) if send_s is not None else SEND_S + size / SEND_BPS)
        return end + stall[1] - stall[0] if stall is not None and t < stall[0] < end else end

    while i < len(rows) or q.items:
        if not q.items:
            t = max(t, rows[i][0] + PICK_S)
        while i < len(rows) and rows[i][0] <= t:
            q.put(rows[i], rows[i][2], t=rows[i][0])
            i += 1
        goggles.run(t)                              # its log line arrives before the next picture goes
        got = q.pick(t)
        if got is not None:
            q.longest_wait = max(q.longest_wait, t - got[0][0])
            t, there = link(t, got[0][1]) if link is not None else (send(t, got[0][1]),) * 2
            goggles.take(there, got[0])
            if not q.items:
                q.pick(t)                           # the sender asks again at once and then waits
    goggles.run(t + 1.0)
    q.goggles = goggles
    return goggles.shown, q


def measure(shown, fps, event):
    """From the event's end (the burst came, the link takes data again): (longest time without a new picture around it,
    read to panel of the latest picture shown after it, time until every picture shown is at most 3.5 periods or 35 ms
    old), all in ms."""
    gaps = [(b[0] - a[0]) for a, b in zip(shown, shown[1:]) if b[0] >= event - 1e-9]
    after = [(t, t - read) for t, read in shown if t >= event]
    normal = max(3.5 / fps, 0.035)
    late = [k for k, (_t, age) in enumerate(after) if age > normal]
    back = after[late[-1] + 1][0] if late and late[-1] + 1 < len(after) else after[0][0]
    return max(gaps) * 1e3, max(age for _t, age in after) * 1e3, (back - event) * 1e3


def summary(shown, seconds):
    """Read to panel: median, p95, p99 in ms; time stood still for over 100 ms, scaled to a minute, in s; longest still
    picture in ms. A still picture = from one new picture on the panel to the next."""
    glass = sorted((t - read) * 1e3 for t, read in shown if t > 2.0)
    gaps = [b[0] - a[0] for a, b in zip(shown, shown[1:]) if b[0] > 2.0]

    def pct(p):
        return glass[int((len(glass) - 1) * p)]
    return pct(0.5), pct(0.95), pct(0.99), 60.0 / seconds * sum(g for g in gaps if g > 0.1), max(gaps) * 1e3


def holes_a_minute(fps, seconds, per_minute, hole, seed=1, jitter=0.002, wobble=0):
    """steady() with holes at random times, each followed by the pictures it owed; every read up to `jitter` late; keys
    up to `wobble` pictures off their time."""
    rnd = random.Random(seed)
    rows = steady(fps, seconds, rnd.random())
    if wobble:
        moved = {max(0, k + (rnd.randint(-wobble, wobble) if k else 0)) for k, r in enumerate(rows) if r[2]}
        rows = [(t, KEY_BYTES if k in moved else P_BYTES, k in moved) for k, (t, _n, _k) in enumerate(rows)]
    starts, t = [], 2.0
    while per_minute:
        t += rnd.expovariate(per_minute / 60.0)
        if t > seconds - 2:
            break
        starts.append(t)
        t += hole
    out, k = [], 0
    for r in rows:
        while k < len(starts) and starts[k] + hole <= r[0]:
            k += 1
        inside = k < len(starts) and starts[k] < r[0]
        out.append((max(starts[k] + hole if inside else r[0] + rnd.random() * jitter, out[-1][0] if out else 0.0),) + r[1:])
    return out


PHASES = (0.05, 0.25, 0.5, 0.75, 0.95)          # how long before the event the last key picture came
HOLES = ((0.064, 4), (0.100, 6), (0.150, 8), (0.250, 8))
STALLS = (0.3, 1.0, 3.0)
CALM = 30.0


def bursts(e, fps, hole, together):
    """measure() for every phase of the key pictures."""
    out = []
    for phase in PHASES:
        rows = with_hole(steady(fps, 4.0, phase), 1.0, hole, together)
        out.append(measure(replay(e, rows, fps, calm=CALM)[0], fps, 1.0 + hole))
    return out


def stalls(e, fps, length):
    out = []
    for phase in PHASES:
        rows = steady(fps, 3.5 + length, phase)
        out.append(measure(replay(e, rows, fps, stall=(1.0, 1.0 + length), calm=CALM)[0], fps, 1.0 + length))
    return out


def recorded_gap(e, name, rows, together=4):
    full, burst = filled(rows, together=together)
    return measure(replay(e, full, 60, calm=CALM)[0], 60, burst)


def load_old(ref):
    """eyepiece_pc of another commit, with this tree's modules around it."""
    import importlib.util
    import subprocess
    import tempfile
    root = os.path.dirname(HERE)
    src = subprocess.run(['git', '-C', root, 'show', ref + ':eyepiece-pc/eyepiece_pc.py'], capture_output=True,
                         check=True).stdout
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 'eyepiece_pc_old.py')
        with open(path, 'wb') as f:
            f.write(src)
        spec = importlib.util.spec_from_file_location('eyepiece_pc_old', path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    return mod


def worst(rows):
    return tuple(max(r[k] for r in rows) for k in range(3))


def cases(seconds=300):
    """(name, fps, rows, keywords of replay) of the review's table."""
    for fps in (100, 60):
        steady_rows = holes_a_minute(fps, seconds, 0, 0)
        yield '%d fps, no holes' % fps, fps, steady_rows, {}
        yield '%d fps, one burst of 60 ms' % fps, fps, with_hole(holes_a_minute(fps, 60, 0, 0), 10.2, 0.060, 6 * fps // 100), {}
        for n in (43, 193):
            yield '%d fps, %d holes a minute of 64 ms' % (fps, n), fps, holes_a_minute(fps, seconds, n, 0.064), {}
        for load in (1.1, 1.3, 1.6, 1.9):
            yield ('%d fps, link %.1f periods a picture' % (fps, load), fps, holes_a_minute(fps, 60, 0, 0),
                   dict(send_s=lambda t, _n, d=load / fps: d))
        for stall in STALLS:
            yield ('%d fps, link stalls %.1f s' % (fps, stall), fps, holes_a_minute(fps, 60, 0, 0),
                   dict(stall=(10.2, 10.2 + stall)))


def main():
    """python -X utf8 tests/u186_replay.py [--old REF ...]: every case with each REF's code and this tree's."""
    root = os.path.dirname(HERE)
    sys.path[:0] = [os.path.join(root, 'eyepiece-pc'), root]
    import eyepiece_pc
    refs = sys.argv[sys.argv.index('--old') + 1:] if '--old' in sys.argv else ['c1ffce3d', 'ba1de7c4']
    codes = [(r, load_old(r)) for r in refs] + [('this tree', eyepiece_pc)]
    print('read to panel median / p95 / p99 ms; stood still s a minute; longest still ms')
    for name, fps, rows, kw in cases():
        print(name)
        for ref, code in codes:
            shown, q = replay(code, rows, fps, **kw)
            print('   %-10s %5.1f / %5.1f / %5.1f   %5.1f   %5.0f   dropped %d, refused by the display %d'
                  % ((ref,) + summary(shown, rows[-1][0]) + (q.dropped, q.goggles.refused)), flush=True)


if __name__ == '__main__':
    main()
