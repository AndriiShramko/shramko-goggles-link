"""The test screen for one slow-motion film of the PC screen and one goggles eyepiece, and the driver of its runs.

Part of Shramko Goggles Link (AGPL-3.0-or-later). Developer tool, not in the installer. Standard library only.

  python -X utf8 tools/latcam/film_show.py --config film-runs.json --out DIR             the film (goggles, by the lead)
  python -X utf8 tools/latcam/film_show.py --config film-runs.json --out DIR --rehearse  the same runs, nobody films
  python -X utf8 tools/latcam/film_show.py --dry-run --out DIR                           no program, no window

One person starts a phone film (240 pictures a second, both screens in it) and touches nothing until "STOP FILMING". The
runs of the config follow by themselves: start the program, wait for its READY line, show the test, wait until the program
has ended by itself (its command must carry --bridge-seconds). A run may name words that the program must say (says) or must
not say (says_not) before READY; otherwise it is marked as not the run of its label. film_read.py reads the film with the log
written here.

What the screen shows in a run (about 25 s), everywhere at once, because the camera sees only a part of the
eyepiece, often as a blurred disc of light:
  flips    the whole screen changes between black and white at random times, at most 3 times in any second (EYE SAFETY, as in
           the camera stand of December 2026: check_safe() before any window). Each change is one delay. Light is read, not
           digits: a blurred eyepiece still has it.
  motion   white bars move to the right on dark grey, one third of the screen apart, one step of that a second: does the
           picture move, and is anything left behind a bar.
  tiles    six times the same: the label of the run, the number of the flip, and in the motion part a running time in ms, for
           a person who stops the film.

The driver touches the goggles only through the program's own command from the config. It takes no lock: the caller holds
C:/dev/.goggles-lock. Escape ends the test.
"""
import argparse
import json
import os
import random
import re
import signal
import subprocess
import sys
import time

FORMAT = 'latcam-film/1'
READY = 'READY: the first frame was sent to the goggles'      # bridge_goggles2.READY_TEXT
MAX_CHANGES_PER_S = 3
MIN_HOLD_MS = 340                  # 3 holds > 1 s, so at most 3 changes fit in any second
PLAN = dict(lead_ms=1000, calib=4, flips=34, hold_ms=(MIN_HOLD_MS, 560), pause_ms=700, motion_ms=7000, tail_ms=500)
BARS = 3                           # bars on the screen: their distance is 1/3 of its width ...
BAR_SHARE = 0.25                   # ... a bar covers this much of the distance ...
BAR_HZ = 1.0                       # ... and moves one distance in a second: 2 changes a second at any place
DARK, GREY, TEXT = 0, 60, 128      # levels: dark, the ground of the motion part, the tiles in the flip part
START_S = 20.0                     # the words START FILMING NOW
SETTLE_S = 2.0                     # from READY to the test
READY_S = 60.0                     # no READY by then: the run counts as failed, the next one follows
END_S = 25.0                       # after the test the program must have ended by itself within this
GAP_S = 5.0                        # Integra takes a new session about 3 s after the last (docs/wip/185-b082-d6.md)


# ---------------------------------------------------------------- the plan of one run

def build_run(seed, plan=PLAN):
    """[(offset_ms, level, phase)], phase x dark, c / e flips (c only helps to find the run), m motion; ends with x."""
    rnd = random.Random(seed)
    t, level, out = float(plan['lead_ms']), 255, [(0.0, DARK, 'x')]
    for phase, count in (('c', plan['calib']), ('e', plan['flips'])):
        for _ in range(count):
            out.append((t, level, phase))
            t += rnd.uniform(*plan['hold_ms'])
            level = 255 - level
    out.append((t, DARK, 'x'))
    t += plan['pause_ms']
    out.append((t, GREY, 'm'))
    t += plan['motion_ms']
    out.append((t, DARK, 'x'))
    out.append((t + plan['tail_ms'], DARK, 'x'))
    return out


def run_seconds(plan=PLAN):
    """The longest a run of the test can take."""
    return (plan['lead_ms'] + (plan['calib'] + plan['flips']) * plan['hold_ms'][1] + plan['pause_ms'] + plan['motion_ms']
            + plan['tail_ms']) / 1000.0


def check_safe(schedule):
    """ValueError when the screen changes its light more than MAX_CHANGES_PER_S times in any second, or a place the bars
    pass does."""
    at = [b[0] for a, b in zip(schedule, schedule[1:]) if a[1] != b[1]]
    for i, t in enumerate(at):
        n = sum(1 for u in at[:i + 1] if t - u < 1000.0)
        if n > MAX_CHANGES_PER_S:
            raise ValueError('unsafe: %d changes of the screen within 1 s at %.2f s' % (n, t / 1000.0))
    if 2 * BAR_HZ > MAX_CHANGES_PER_S:
        raise ValueError('unsafe: the bars change a place %.1f times a second' % (2 * BAR_HZ))
    return len(at)


# ---------------------------------------------------------------- the config

def load_config(path, live, plan=PLAN):
    with open(path, encoding='utf-8') as f:
        runs = json.load(f)['runs']
    names = [r['name'] for r in runs]
    if not runs or len(set(names)) != len(names) or not all(re.fullmatch('[a-z0-9-]+', n) for n in names):
        raise ValueError('each run needs its own name of a-z, 0-9 and -')
    need = SETTLE_S + run_seconds(plan)
    for r in runs:
        r.setdefault('env', {})
        words = list(r['cmd']) + list(r['env'].values())
        if not r.get('label') or not r['cmd'] or not all(isinstance(w, str) for w in words):
            raise ValueError('%s: label, cmd (a list of words) and env (text values)' % r['name'])
        if not all(isinstance(r.get(k, ''), str) for k in ('says', 'says_not')):
            raise ValueError('%s: says and says_not are texts' % r['name'])
        if not live:
            continue
        if any(re.search('<.*>', w) for w in words):
            raise ValueError('%s: the command is not filled in yet' % r['name'])
        left = [int(w.split('=')[1]) for w in r['cmd'] if re.fullmatch(r'--bridge-seconds=\d+', w)]
        if not left or not need <= left[0] <= 120:
            raise ValueError('%s: the command needs --bridge-seconds=N, N from %d to 120, so that it ends by itself'
                             % (r['name'], int(need) + 1))
    return runs


# ---------------------------------------------------------------- the screen

class NoScreen:
    """Draws nothing: --dry-run and tests. `log` holds what would be shown."""
    size, hz = (1920, 1080), None

    def __init__(self):
        self.log = []

    def card(self, text, small=''):
        self.log.append(('card', text, small))

    def flip(self, level, label, count):
        self.log.append(('flip', level, label, count))

    def motion(self, x, label, ms):
        self.log.append(('motion', x, label, ms))

    def poll(self):
        return True

    def close(self):
        pass


class TkScreen:
    """A borderless top-most window over the primary screen. `hidden`: the window is never shown (test)."""

    def __init__(self, hidden=False):
        import ctypes
        import tkinter as tk
        self.flush = lambda: None
        if sys.platform == 'win32' and not hidden:
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
            except Exception:  # noqa: BLE001 - already set
                pass
            self.flush = ctypes.windll.dwmapi.DwmFlush
        self.stopped, self.started, self.mode = False, False, None
        self.hz = None
        if sys.platform == 'win32':
            dc = ctypes.windll.user32.GetDC(0)
            self.hz = ctypes.windll.gdi32.GetDeviceCaps(dc, 116)       # VREFRESH
            ctypes.windll.user32.ReleaseDC(0, dc)
        self.root = tk.Tk()
        try:
            self.root.withdraw()
            w, h = self.size = (1920, 1080) if hidden else (self.root.winfo_screenwidth(), self.root.winfo_screenheight())
            self.canvas = tk.Canvas(self.root, width=w, height=h, highlightthickness=0, bg='#000000')
            self.canvas.pack()
            if not hidden:
                self.root.overrideredirect(True)
                self.root.geometry('%dx%d+0+0' % (w, h))
                self.root.attributes('-topmost', True)
                self.root.configure(cursor='none')
                self.root.bind('<Escape>', lambda e: setattr(self, 'stopped', True))
                self.root.bind('<space>', lambda e: setattr(self, 'started', True))
                self.root.deiconify()
                self.root.focus_force()
            c, bar = self.canvas, w / BARS * BAR_SHARE
            self.bars = [c.create_rectangle(0, 0, bar, h, fill='#ffffff', outline='', state='hidden') for _ in range(BARS + 1)]
            self.tiles = []
            for row in range(2):
                for col in range(3):
                    x, y = (col + 0.5) * w / 3, (row + 0.5) * h / 2
                    box = c.create_rectangle(x - w * 0.145, y - h * 0.12, x + w * 0.145, y + h * 0.12, fill='#000000',
                                             outline='', state='hidden')
                    name = c.create_text(x, y - h * 0.05, font=('Segoe UI', -int(h * 0.05), 'bold'), state='hidden')
                    count = c.create_text(x, y + h * 0.045, font=('Consolas', -int(h * 0.09), 'bold'), state='hidden')
                    self.tiles.append((box, name, count))
            self.big = c.create_text(w / 2, h * 0.42, font=('Segoe UI', -int(h * 0.1), 'bold'), width=w * 0.92, justify='center')
            self.small = c.create_text(w / 2, h * 0.68, font=('Segoe UI', -int(h * 0.05)), width=w * 0.92, justify='center')
            self.root.update()
        except BaseException:
            self.close()
            raise

    def _set(self, mode, label=''):
        if self.mode == (mode, label):
            return
        self.mode, c = (mode, label), self.canvas
        for i in self.bars:
            c.itemconfigure(i, state='normal' if mode == 'motion' else 'hidden')
        for box, name, count in self.tiles:
            c.itemconfigure(box, state='normal' if mode == 'motion' else 'hidden')
            colour = '#ffffff' if mode == 'motion' else '#%02x%02x%02x' % (TEXT, TEXT, TEXT)
            for i in (name, count):
                c.itemconfigure(i, state='hidden' if mode == 'card' else 'normal', fill=colour)
            c.itemconfigure(name, text=label)
        for i in (self.big, self.small):
            c.itemconfigure(i, state='normal' if mode == 'card' else 'hidden', fill='#b0b0b0')

    def _count(self, text):
        for _box, _name, count in self.tiles:
            self.canvas.itemconfigure(count, text=text)

    def _show(self):
        self.root.update()
        self.flush()

    def card(self, text, small=''):
        self._set('card')
        self.canvas.configure(bg='#202020')
        self.canvas.itemconfigure(self.big, text=text)
        self.canvas.itemconfigure(self.small, text=small)
        self._show()

    def flip(self, level, label, count):
        self._set('flip', label)
        self.canvas.configure(bg='#%02x%02x%02x' % (level, level, level))
        self._count(count)
        self._show()

    def motion(self, x, label, ms):
        """`x`: how far the bars have moved, in distances between two bars."""
        self._set('motion', label)
        self.canvas.configure(bg='#%02x%02x%02x' % (GREY, GREY, GREY))
        w, h = self.size
        step = w / BARS
        for k, bar in enumerate(self.bars):
            left = (x % 1.0 + k - 1) * step
            self.canvas.coords(bar, left, 0, left + step * BAR_SHARE, h)
        self._count('%05d' % ms)
        self._show()

    def poll(self):
        self.root.update()
        return not self.stopped

    def close(self):
        root, self.root = getattr(self, 'root', None), None
        if root is not None:
            root.destroy()


class Stopped(Exception):
    """Escape, or a program that does not end: no further run."""


def play(screen, schedule, label, clock=time.perf_counter_ns, sleep=time.sleep):
    """Show one run; its rows for the log. t_ns is taken right after the compositor has the change."""
    flips = sum(row[2] in 'ce' for row in schedule)
    out = dict(t_ns=[], level=[], phase='', motion_t0_ns=None, motion_frames=0)
    start, n = clock() + 50_000_000, 0
    for k, (at, level, phase) in enumerate(schedule):
        target = start + int(at * 1e6)
        while clock() < target:
            if target - clock() > 20_000_000 and not screen.poll():
                raise Stopped()
            if target - clock() > 2_000_000:
                sleep(0.001)
        n += phase in 'ce'
        if phase == 'm':
            t0, end = clock(), start + int(schedule[k + 1][0] * 1e6)
            now = t0
            while now < end:
                screen.motion((now - t0) / 1e9 * BAR_HZ, label, (now - start) // 1_000_000)
                out['motion_frames'] += 1
                if not screen.poll():
                    raise Stopped()
                now = clock()
            out['motion_t0_ns'] = t0
            stamp = t0
        else:
            screen.flip(level, label, '%d / %d' % (n, flips))
            stamp = clock()
        out['t_ns'].append(stamp)
        out['level'].append(level)
        out['phase'] += phase
    return out


# ---------------------------------------------------------------- the program

# Runs in a process of its own: whoever attaches to a console leaves its old one. rc 0 = sent, 2 = that process has no console,
# 4 = it is this driver's console, where a Ctrl+C would end the driver too.
CTRL_C = '''
import ctypes, sys
k = ctypes.windll.kernel32
k.FreeConsole()
if not k.AttachConsole(int(sys.argv[1])):
    sys.exit(2)
pids = (ctypes.c_ulong * 256)()
if int(sys.argv[2]) in pids[:k.GetConsoleProcessList(pids, 256)]:
    sys.exit(4)
k.SetConsoleCtrlHandler(None, True)
sys.exit(0 if k.GenerateConsoleCtrlEvent(0, 0) else 3)
'''


def process_tree(pid):
    """`pid` and what it started, from the process list of Windows (the one-file program: a starter and the program)."""
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [('size', wintypes.DWORD), ('usage', wintypes.DWORD), ('pid', wintypes.DWORD), ('heap', ctypes.c_size_t),
                    ('module', wintypes.DWORD), ('threads', wintypes.DWORD), ('parent', wintypes.DWORD),
                    ('priority', wintypes.LONG), ('flags', wintypes.DWORD), ('exe', wintypes.WCHAR * 260)]
    k = ctypes.WinDLL('kernel32')
    k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    snap = ctypes.c_void_p(k.CreateToolhelp32Snapshot(2, 0))      # TH32CS_SNAPPROCESS
    entry, rows = Entry(size=ctypes.sizeof(Entry)), []
    more = k.Process32FirstW(snap, ctypes.byref(entry))
    while more:
        rows.append((entry.pid, entry.parent))
        more = k.Process32NextW(snap, ctypes.byref(entry))
    k.CloseHandle(snap)
    tree = [pid]
    for p in tree:
        tree += [child for child, parent in rows if parent == p and child not in tree]
    return tree


def own_console_ctrl_c(pid):
    """Ctrl+C into the console of the program `pid` or of what it started; False when none of them has one of its own."""
    return sys.platform == 'win32' and any(
        subprocess.run([sys.executable, '-I', '-c', CTRL_C, str(p), str(os.getpid())]).returncode == 0 for p in process_tree(pid))


class Program:
    """One run of the program, its output in `path` (a file and not a pipe, as the bench rig starts the built program). It
    ends by itself; stop() is for a run that does not."""

    def __init__(self, cmd, env, path):
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == 'win32' else 0
        self.path, self.out = path, open(path, 'wb')
        self.proc = subprocess.Popen(cmd, env=dict(os.environ, PYTHONUNBUFFERED='1', **env), stdin=subprocess.DEVNULL,
                                     stdout=self.out, stderr=subprocess.STDOUT, creationflags=flags)

    def lines(self):
        """What it has said so far, whole lines."""
        with open(self.path, 'rb') as f:
            return f.read().decode('utf-8', 'replace').splitlines()

    def ready(self):
        return any(READY in line for line in self.lines())

    def over(self):
        return self.proc.poll() is not None

    def stop(self):
        """Asks the program to end, its own way out and never a kill. Returns what was needed. Ctrl+Break reaches a program
        that shares this console (the source). The built program is windowed and opens a console of its own, where only a
        Ctrl+C from inside that console arrives."""
        if self.over():
            return 'ended by itself'
        self.proc.send_signal(signal.CTRL_BREAK_EVENT if sys.platform == 'win32' else signal.SIGINT)
        for name, seconds in (('Ctrl+Break', 4), ('Ctrl+C in its own console', 15)):
            if name != 'Ctrl+Break' and not own_console_ctrl_c(self.proc.pid):
                break
            try:
                self.proc.wait(seconds)
                return 'ended after ' + name
            except subprocess.TimeoutExpired:
                pass
        return 'LEFT RUNNING: end it by hand, then look at the goggles'

    def close(self):
        self.out.close()


def wait(screen, seconds, until=lambda: False):
    """True when `until` came, False after `seconds`."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if until():
            return True
        if not screen.poll():
            raise Stopped()
        time.sleep(0.02)
    return until()


def drive(runs, screen, out_dir, plan=PLAN, start_s=START_S, end_s=15.0, seed=None, times=None, rehearse=False):
    """All runs, one after the other; writes and returns the log. A run that fails is noted and the next one follows."""
    t = {'settle': SETTLE_S, 'ready': READY_S, 'end': END_S, 'gap': GAP_S, **(times or {})}
    seed = random.SystemRandom().randrange(1, 2 ** 31) if seed is None else seed
    plans = [build_run(seed + k, plan) for k in range(len(runs))]
    for p in plans:
        check_safe(p)
    doc = dict(format=FORMAT, seed=seed, clock='time.perf_counter_ns after the window update and DwmFlush', rehearse=rehearse,
               screen=list(screen.size), screen_hz=screen.hz, bars=BARS, bar_share=BAR_SHARE, bar_hz=BAR_HZ, plan=dict(plan), runs=[],
               stopped=False)
    path = os.path.join(out_dir, 'film-log.json')

    def save():
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(doc, f, indent=1)
    program = None
    try:
        first = time.monotonic()
        while time.monotonic() - first < start_s and not getattr(screen, 'started', False):
            left = start_s - (time.monotonic() - first)
            screen.card('REHEARSAL, no film' if rehearse else 'START FILMING NOW',
                        'The test begins in %d s and runs by itself.' % left)
            if not screen.poll():
                raise Stopped()
            time.sleep(0.05)
        for k, (run, p) in enumerate(zip(runs, plans)):
            row = dict(name=run['name'], label=run['label'], ok=False, note='')
            doc['runs'].append(row)
            screen.card(run['label'], 'Run %d of %d is starting. Keep filming.' % (k + 1, len(runs)))
            began = time.monotonic()
            program = Program(run['cmd'], run['env'], os.path.join(out_dir, 'program-%s.txt' % run['name']))
            wait(screen, t['ready'], lambda: program.ready() or program.over())
            ready, row['said'] = program.ready(), []
            told = '\n'.join(program.lines())
            other = run.get('says', '') not in told or bool(run.get('says_not')) and run['says_not'] in told
            row['ready_s'] = round(time.monotonic() - began, 1) if ready else None
            if not ready:
                row['note'] = 'no picture: the program ' + ('ended' if program.over() else 'gave no READY line')
            else:
                wait(screen, t['settle'])
                before = len(program.lines())
                row.update(play(screen, p, run['label']))
                row['said'] = program.lines()[before:][:20]      # a changed rate, a restarted capture: not one test
                row['ok'] = not program.over() and not other
                if program.over():
                    row['note'] = 'the program ended before the test did'
                elif other:                   # e.g. a program without the switch: the card, under the label of the processor
                    row['note'] = 'NOT THE RUN OF ITS LABEL: the program did not say what this run must say'
                screen.card(run['label'], 'done')
                wait(screen, t['end'], program.over)
            row['end'], row['rc'] = program.stop(), program.proc.poll()
            left = not program.over()
            program.close()
            program = None
            save()
            if left:
                raise Stopped()
            wait(screen, t['gap'] if k + 1 < len(runs) else 0)
        screen.card('REHEARSAL OVER' if rehearse else 'STOP FILMING. Thank you.')
        wait(screen, end_s)
    except Stopped:
        doc['stopped'] = True
    finally:
        if program is not None:
            doc['runs'][-1]['end'] = program.stop()
            program.close()
        screen.close()
        save()
    return doc


def stand_in(seconds):
    """--dry-run: a process that says READY and ends by itself."""
    return [sys.executable, '-c', 'import time; print(%r, flush=True); time.sleep(%r)' % (READY + ' (stand-in)', seconds)]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--config', help='the runs: tools/latcam/film-runs.example.json with its commands filled in')
    ap.add_argument('--out', required=True, help='folder for film-log.json and the output of the program')
    ap.add_argument('--rehearse', action='store_true', help='the same runs with other words on the screen')
    ap.add_argument('--dry-run', action='store_true', help='stand-ins for the program, nothing on the screen')
    a = ap.parse_args(argv)
    example = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'film-runs.example.json')
    if not a.config and not a.dry_run:
        ap.error('--config is required')
    try:
        runs = load_config(a.config or example, live=not a.dry_run)
    except (OSError, KeyError, ValueError) as e:
        print('film_show: %s' % e)
        return 2
    os.makedirs(a.out, exist_ok=True)
    if a.dry_run:
        runs = [dict(r, cmd=stand_in(SETTLE_S + run_seconds() + 1), env={}, says='', says_not='') for r in runs]
    doc = drive(runs, NoScreen() if a.dry_run else TkScreen(), a.out, start_s=1.0 if a.dry_run else START_S,
                end_s=0.0 if a.dry_run else 15.0, rehearse=a.rehearse)
    for r in doc['runs']:
        print('%-10s %s, READY after %s s, %s%s' % (r['name'], 'ok' if r['ok'] else 'FAILED', r.get('ready_s'), r.get('end'),
                                                    ', ' + r['note'] if r['note'] else ''))
        for line in r.get('said', ()):
            print('           said in the test: %s' % line[:200])
    good = not doc['stopped'] and len(doc['runs']) == len(runs) and all(r['ok'] for r in doc['runs'])
    print('PC screen %s x %s at %s Hz' % (*doc['screen'], doc['screen_hz']))
    print('log: %s' % os.path.join(a.out, 'film-log.json'))
    return 0 if good else 1


if __name__ == '__main__':
    sys.exit(main())
