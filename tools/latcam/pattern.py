"""Full-screen light pattern for the camera latency stand (tools/latcam).

Part of Shramko Goggles Link (AGPL-3.0-or-later).

EYE SAFETY (binding; a person sits next to this monitor in a dark room): the screen changes between
light and dark at most 3 times in any 1 s (every hold >= MIN_HOLD_MS = 340 ms, so three holds span more
than 1 s; WCAG 2.x "three flashes" limit). check_safe() verifies every schedule before a window opens;
run_pattern() refuses an unsafe one. The window closes on Escape (checked every ~10 ms, also during
long holds), by itself at the end, and in a `finally` on any error.

No staircase. The old per-frame grey staircase (8 levels, a new level every 10 ms = a 12.5 Hz ramp) is
left out: to be safe it would have to be limited to a window of <= 1/4 of the screen and to a contrast
span that is not a flash (linear 0.80..1.00), and then the out-of-focus eyepiece, whose light is the
screen mean, sees steps of ~2 codes. Synthetic check (synth.py + analyze.py, 01.12.2026): a quarter
window at 0.80..1.00 gave "grey levels not separable" with the realistic eyepiece and with one 3 x
brighter; only the unsafe quarter window at full contrast with the bright eyepiece decoded. So repeats
and drops are not measured by this pattern. analyze.py still decodes a staircase in older logs.

What it shows (the whole screen is one colour at any moment, so the out-of-focus eyepiece of the
goggles, of which the camera often sees only the light, carries the same signal as the sharp monitor):

  x  lead       dark, so the clip starts from a known state
  c  calibrate  seeded random black/white runs (a random telegraph), runs 340..900 ms. The analyzer
                correlates every block of the camera picture with this sequence to find the monitor
                and the eyepiece by themselves (no fixed coordinates) and their coarse lags.
  e  edges      black/white flips at random hold times (340..800 ms). Each flip is one delay sample.
                Holds are random so the flips never lock to the 100 Hz panel or the capture rate, and
                long so that a goggles delay jitter below 0.45 x the shortest hold (150 ms) still pairs
                every flip with the right one in the goggles.
  x  tail       dark.

Log format `latcam-pattern/1` is unchanged (stair_codes and the k/s phases are simply absent from the
schedule), so analyze.py reads old and new logs alike.

Every change is logged with time.perf_counter_ns right after the window update and DwmFlush (the
moment the compositor took the frame, as in the recon prototype L4b), and the log is written with the
seed and the plan to one JSON file. The analyzer needs only that file and the clip.

Player: tkinter (in the standard library), a borderless top-most window covering the primary screen.
`--selftest` plays a short schedule on a null surface, so no window is ever created.
"""
import argparse
import json
import os
import random
import sys
import tempfile
import time

FORMAT = 'latcam-pattern/1'

MAX_CHANGES_PER_S = 3      # light/dark changes of the screen in any 1 s window
MIN_HOLD_MS = 340          # 3 holds > 1 s, so at most 3 changes fit in any second
POLL_MS = 10               # Escape is seen within this, also during long holds

DEFAULTS = {
    'lead_ms': 1500,
    'calib_s': 10.0,
    'calib_run_ms': [MIN_HOLD_MS, 900],
    'edges': 60,
    'edge_hold_ms': [MIN_HOLD_MS, 800],
    'stair_levels': 8,       # kept for the log format; the staircase is off (stair_s = 0)
    'key_hold_ms': 150,
    'stair_s': 0.0,
    'stair_step_ms': 10.0,
    'tail_ms': 1500,
}

# Short schedule for tests and the self-test (same structure, ~20 s).
SHORT = dict(DEFAULTS, lead_ms=600, calib_s=5.0, edges=30, edge_hold_ms=[MIN_HOLD_MS, 560], tail_ms=600)


def stair_codes(k):
    """K grey codes evenly spaced in linear light from 0.12 to 1.0 (sRGB-like gamma 2.2)."""
    out = []
    for i in range(k):
        lin = 0.12 + (1.0 - 0.12) * i / (k - 1)
        out.append(int(round(255 * lin ** (1 / 2.2))))
    return out


def build_schedule(seed, params=None):
    """Planned changes: list of (offset_ns, level 0..255, phase char, idx).
    A staircase (k/s phases) is built only if params['stair_s'] > 0; such a schedule fails check_safe
    and is for synthetic clips only (analyzer tests of older logs)."""
    p = dict(DEFAULTS if params is None else params)
    rnd = random.Random(seed)
    ms = 1_000_000
    t = 0.0
    out = [(0, 0, 'x', 0)]
    t += p['lead_ms']
    level = 255
    end = t + p['calib_s'] * 1000
    while t < end:
        out.append((int(t * ms), level, 'c', 0))
        t += rnd.uniform(*p['calib_run_ms'])
        level = 255 - level
    for _ in range(p['edges']):
        out.append((int(t * ms), level, 'e', 0))
        t += rnd.uniform(*p['edge_hold_ms'])
        level = 255 - level
    out.append((int(t * ms), 0, 'x', 0))
    if p.get('stair_s', 0) > 0:
        t += 300
        codes = stair_codes(p['stair_levels'])
        for i, c in enumerate(codes):
            out.append((int(t * ms), c, 'k', i))
            t += p['key_hold_ms']
        n = int(round(p['stair_s'] * 1000 / p['stair_step_ms']))
        for i in range(n):
            j = i % len(codes)
            out.append((int(t * ms), codes[j], 's', j))
            t += p['stair_step_ms']
        out.append((int(t * ms), 0, 'x', 0))
    t += p['tail_ms']
    out.append((int(t * ms), 0, 'x', 0))
    return out


def check_safe(schedule, max_per_s=MAX_CHANGES_PER_S):
    """Raise ValueError if the full screen changes level more than `max_per_s` times in any 1 s.
    Every change of the screen level counts (the whole screen is one colour)."""
    ch = [schedule[i][0] for i in range(1, len(schedule)) if schedule[i][1] != schedule[i - 1][1]]
    j = 0
    for i in range(len(ch)):
        while ch[i] - ch[j] >= 1_000_000_000:
            j += 1
        if i - j + 1 > max_per_s:
            raise ValueError('unsafe pattern: %d screen changes within 1 s at %.3f s (max %d)'
                             % (i - j + 1, ch[i] / 1e9, max_per_s))
    return len(ch)


class NullSurface:
    """Draws nothing (self-test and tests)."""
    name = 'null'

    def show(self, level):
        pass

    def flush(self):
        pass

    def poll(self):
        pass

    def stopped(self):
        return False

    def close(self):
        pass


class TkSurface:
    """Borderless full-screen top-most window on the primary screen. Esc stops."""
    name = 'tk'

    def __init__(self):
        import ctypes
        import tkinter as tk
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass
        try:
            self._dwm = ctypes.windll.dwmapi.DwmFlush
        except Exception:
            self._dwm = None
        self._stop = False
        self.root = tk.Tk()
        try:
            self.root.overrideredirect(True)
            w, h = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
            self.size = (w, h)
            self.root.geometry('%dx%d+0+0' % (w, h))
            self.root.attributes('-topmost', True)
            self.root.configure(bg='#000000', cursor='none')
            self.root.bind('<Escape>', lambda e: self._set_stop())
            self.root.protocol('WM_DELETE_WINDOW', self._set_stop)
            self.root.focus_force()
            self.root.update()
        except BaseException:
            self.close()
            raise

    def _set_stop(self):
        self._stop = True

    def show(self, level):
        self.root.configure(bg='#%02x%02x%02x' % (level, level, level))

    def flush(self):
        self.root.update()
        if self._dwm is not None:
            self._dwm()

    def poll(self):
        self.root.update()

    def stopped(self):
        return self._stop

    def close(self):
        root, self.root = getattr(self, 'root', None), None
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass


def play(schedule, surface, clock=time.perf_counter_ns):
    """Show the schedule; return (t_ns list, late_ns list). Stops early if the surface says so
    (Escape), checked every POLL_MS also while waiting for the next change."""
    t_ns, late = [], []
    start = clock() + 50_000_000
    poll_ns = POLL_MS * 1_000_000
    last_poll = clock()
    for off, level, _ph, _i in schedule:
        target = start + off
        while True:
            now = clock()
            if now >= target:
                break
            if target - now > 2 * poll_ns and now - last_poll >= poll_ns:
                surface.poll()
                last_poll = clock()
                if surface.stopped():
                    return t_ns, late
            if target - now > 2_000_000:
                time.sleep(0.001)
        surface.show(level)
        surface.flush()
        t = clock()
        t_ns.append(t)
        late.append(t - target)
        if surface.stopped():
            break
    return t_ns, late


def write_log(path, seed, params, schedule, t_ns, late, surface_name, screen=None):
    n = len(t_ns)
    doc = {
        'format': FORMAT,
        'seed': seed,
        'params': params,
        'stair_codes': stair_codes(params['stair_levels']),
        'surface': surface_name,
        'screen': screen,
        'clock': 'time.perf_counter_ns after window update + DwmFlush',
        'complete': n == len(schedule),
        't_ns': t_ns,
        'planned_ns': [s[0] for s in schedule[:n]],
        'level': [s[1] for s in schedule[:n]],
        'phase': ''.join(s[2] for s in schedule[:n]),
        'idx': [s[3] for s in schedule[:n]],
        'late_p95_ms': (sorted(late)[int(0.95 * (n - 1))] / 1e6) if n else None,
    }
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f)
    return doc


def load_log(path):
    with open(path, encoding='utf-8') as f:
        doc = json.load(f)
    if doc.get('format') != FORMAT:
        raise ValueError('not a latcam pattern log: %s' % path)
    return doc


def run_pattern(out_json, seed=None, params=None, surface=None):
    """Check the schedule is eye-safe, then play it; the surface is closed whatever happens."""
    params = dict(DEFAULTS if params is None else params)
    seed = random.SystemRandom().randrange(1, 2 ** 31) if seed is None else seed
    sched = build_schedule(seed, params)
    check_safe(sched)  # before any window exists
    surf = surface if surface is not None else TkSurface()
    try:
        t_ns, late = play(sched, surf)
    finally:
        surf.close()
    return write_log(out_json, seed, params, sched, t_ns, late, surf.name, getattr(surf, 'size', None))


def selftest():
    """Hidden: short schedule on the null surface, check the log. No window is created."""
    params = dict(SHORT, calib_s=1.5, edges=4)
    path = os.path.join(tempfile.mkdtemp(prefix='latcam-st-'), 'pattern.json')
    doc = run_pattern(path, seed=12345, params=params, surface=NullSurface())
    back = load_log(path)
    ok = (back['complete'] and back['t_ns'] == sorted(back['t_ns'])
          and 'k' not in back['phase'] and 's' not in back['phase']
          and back['level'] == [s[1] for s in build_schedule(12345, params)])
    print('SELFTEST %s changes=%d late_p95_ms=%.3f log=%s'
          % ('OK' if ok else 'FAIL', len(doc['t_ns']), doc['late_p95_ms'], path))
    return ok


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--out', help='pattern log JSON to write (plays full screen)')
    ap.add_argument('--seed', type=int)
    ap.add_argument('--short', action='store_true', help='~20 s schedule instead of ~47 s')
    ap.add_argument('--selftest', action='store_true', help='hidden self-test, no window')
    a = ap.parse_args(argv)
    if a.selftest:
        return 0 if selftest() else 1
    if not a.out:
        ap.error('--out is required')
    doc = run_pattern(a.out, a.seed, SHORT if a.short else DEFAULTS)
    print('pattern done: %d changes, complete=%s, late p95 %.2f ms -> %s'
          % (len(doc['t_ns']), doc['complete'], doc['late_p95_ms'], a.out))
    return 0


if __name__ == '__main__':
    sys.exit(main())
