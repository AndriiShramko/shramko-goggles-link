"""Full-screen light pattern for the camera latency stand (tools/latcam).

Part of Shramko Goggles Link (AGPL-3.0-or-later).

What it shows (the whole screen is one colour at any moment, so the out-of-focus eyepiece of the
goggles, of which the camera often sees only the light, carries the same signal as the sharp monitor):

  x  lead       dark, so the clip starts from a known state
  c  calibrate  seeded random black/white runs (a random telegraph). Runs are 60..250 ms long: at
                240 fps that is 14..60 camera frames per run, so blur, a 100 Hz panel and the 60..100
                fps capture of the stream cannot hide a run. The analyzer correlates every block of
                the camera picture with this sequence to find the monitor and the eyepiece by
                themselves (no fixed coordinates) and their coarse lags.
  e  edges      black/white flips at random hold times (250..600 ms). Each flip is one delay sample.
                Holds are random so the flips never lock to the 100 Hz panel or the capture rate, and
                long so that a goggles delay jitter below 0.45 x the shortest hold (110 ms) still
                pairs every flip with the right one in the goggles.
  k  key        each staircase grey level held 150 ms, in order, so the analyzer learns how bright
                every level looks in the eyepiece through the camera (no gamma assumptions).
  s  staircase  the grey level steps to the next of K=8 levels on every displayed frame (default every
                10 ms = the 100 Hz of the goggles panel). In the goggles one panel frame shows one
                level, so a level that stays = a repeated frame, a skipped level = a dropped frame.
                8 levels make jumps of up to 6 dropped steps unambiguous.
  x  tail       dark.

Every change is logged with time.perf_counter_ns right after the window update and DwmFlush (the
moment the compositor took the frame, as in the recon prototype L4b), and the log is written with the
seed and the plan to one JSON file. The analyzer needs only that file and the clip.

Player: tkinter (in the standard library), a borderless top-most window covering the primary screen.
Esc stops it. In this stage only the hidden self-test runs (`--selftest`): it plays a short schedule on
a null surface, so no window is ever created.
"""
import argparse
import json
import os
import random
import sys
import tempfile
import time

FORMAT = 'latcam-pattern/1'

DEFAULTS = {
    'lead_ms': 1500,
    'calib_s': 8.0,
    'calib_run_ms': [60, 250],
    'edges': 80,
    'edge_hold_ms': [250, 600],
    'stair_levels': 8,
    'key_hold_ms': 150,
    'stair_s': 5.0,
    'stair_step_ms': 10.0,
    'tail_ms': 1500,
}

# Short schedule for tests and the self-test (same structure, ~20 s).
SHORT = dict(DEFAULTS, lead_ms=600, calib_s=4.0, edges=40, edge_hold_ms=[220, 420], stair_s=3.0,
             tail_ms=600)


def stair_codes(k):
    """K grey codes evenly spaced in linear light from 0.12 to 1.0 (sRGB-like gamma 2.2)."""
    out = []
    for i in range(k):
        lin = 0.12 + (1.0 - 0.12) * i / (k - 1)
        out.append(int(round(255 * lin ** (1 / 2.2))))
    return out


def build_schedule(seed, params=None):
    """Planned changes: list of (offset_ns, level 0..255, phase char, idx)."""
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


class NullSurface:
    """Draws nothing (self-test and tests)."""
    name = 'null'

    def show(self, level):
        pass

    def flush(self):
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
        self.root.overrideredirect(True)
        w, h = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.size = (w, h)
        self.root.geometry('%dx%d+0+0' % (w, h))
        self.root.attributes('-topmost', True)
        self.root.configure(bg='#000000', cursor='none')
        self.root.bind('<Escape>', lambda e: self._set_stop())
        self.root.update()

    def _set_stop(self):
        self._stop = True

    def show(self, level):
        self.root.configure(bg='#%02x%02x%02x' % (level, level, level))

    def flush(self):
        self.root.update()
        if self._dwm is not None:
            self._dwm()

    def stopped(self):
        return self._stop

    def close(self):
        self.root.destroy()


def play(schedule, surface, clock=time.perf_counter_ns):
    """Show the schedule; return (t_ns list, late_ns list). Stops early if the surface says so."""
    t_ns, late = [], []
    start = clock() + 50_000_000
    for off, level, _ph, _i in schedule:
        target = start + off
        while True:
            now = clock()
            if now >= target:
                break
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
    params = dict(DEFAULTS if params is None else params)
    seed = random.SystemRandom().randrange(1, 2 ** 31) if seed is None else seed
    sched = build_schedule(seed, params)
    surf = surface if surface is not None else TkSurface()
    try:
        t_ns, late = play(sched, surf)
    finally:
        surf.close()
    return write_log(out_json, seed, params, sched, t_ns, late, surf.name, getattr(surf, 'size', None))


def selftest():
    """Hidden: short schedule on the null surface, check the log. No window is created."""
    params = dict(SHORT, calib_s=0.5, edges=4, stair_s=0.2)
    path = os.path.join(tempfile.mkdtemp(prefix='latcam-st-'), 'pattern.json')
    doc = run_pattern(path, seed=12345, params=params, surface=NullSurface())
    back = load_log(path)
    ok = (back['complete'] and back['t_ns'] == sorted(back['t_ns'])
          and back['phase'].count('k') == params['stair_levels']
          and back['level'] == [s[1] for s in build_schedule(12345, params)])
    print('SELFTEST %s changes=%d late_p95_ms=%.3f log=%s'
          % ('OK' if ok else 'FAIL', len(doc['t_ns']), doc['late_p95_ms'], path))
    return ok


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--out', help='pattern log JSON to write (plays full screen)')
    ap.add_argument('--seed', type=int)
    ap.add_argument('--short', action='store_true', help='~20 s schedule instead of ~40 s')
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
