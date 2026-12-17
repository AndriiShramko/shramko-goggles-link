"""The native Windows capture helper (windows-native/sgl-capture-win.exe) as a sender pipeline.

The helper does Desktop Duplication -> GPU scale/colour -> NVENC (or a Media Foundation hardware
encoder) in one process with no copy to the CPU, and writes one SGLF record per access unit with its
capture time on the QueryPerformanceCounter clock (= time.perf_counter on Windows). See
windows-native/README.md. This module builds its command line, probes it, and talks to it on stdin
(`--control`): an IDR on request instead of a pipeline restart, a picture budget from the goggles'
EP_CREDIT, and the head pose for pan mode. It also reads what the helper says on stderr (HelperLines):
its start and RESULT lines for the session log, and its STAT counters, from which the step policy
learns how busy the helper was.

Nothing here runs unless the helper exists and `--capture native` asks for it; the ffmpeg pipelines
stay as they are and stay the default.

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import os
import re
import subprocess
import sys
import threading
import time

NATIVE = 'native'                     # Pipeline.capture / --capture value
NATIVE_ENCODER = 'native'             # the helper picks NVENC, else a Media Foundation hardware encoder
HELPER_NAME = 'sgl-capture-win.exe'
HELPER_ENV = 'SHRAMKO_NATIVE_HELPER'  # full path of the helper; '0' or 'off' turns the native path off
# Goggles 3 draw the colour of a 4:2:0 picture left of and above its brightness: 2.25 px and 0.5 px, measured by eye
# on firmware 01.00.1400 (windows-native/README.md, Colours). The helper takes each colour sample from where it
# will be drawn (--chroma-shift X,Y). A tester's switch: 'off', or other numbers as 'X,Y'.
GOGGLES3_CHROMA_SHIFT = (2.25, 0.5)
# By goggles model: one pair's reading on one firmware. A model that is not here gets no shift until it is measured.
CHROMA_SHIFTS = {'goggles3': GOGGLES3_CHROMA_SHIFT}
CHROMA_SHIFT_ENV = 'SHRAMKO_NATIVE_CHROMA_SHIFT'
CHROMA_SHIFT_MAX = 8.0                # the helper refuses more
# Goggles 3 show every strong red and every strong blue as the same colour: their display cuts Cr and Cb above about
# 0.31 (#199, firmware 01.00.1400; red from about 70 % of pure red, blue from about 75 %). --red-knee K,C presses Cr
# above K into K..C, --blue-knee K,C does the same for Cb, so that strong colours keep their steps under that cut, for
# some of their saturation (pure red goes out as about (171, 25, 0), pure blue as about (0, 10, 156)). K 0.15 is just
# above skin (Cr 0.13), which stays as it is; from there the knee keeps 0.4 of each step, so every step of the
# colour scale stays about 10 code values or more. Read blind on one pair: off until a second pair shows the same.
# Testers' switches: 'on' for the model's numbers, or 'K,C'.
GOGGLES3_RED_KNEE = (0.15, 0.29)
RED_KNEES = {'goggles3': GOGGLES3_RED_KNEE}
RED_KNEE_ENV = 'SHRAMKO_NATIVE_RED_KNEE'
GOGGLES3_BLUE_KNEE = (0.15, 0.29)
BLUE_KNEES = {'goggles3': GOGGLES3_BLUE_KNEE}
BLUE_KNEE_ENV = 'SHRAMKO_NATIVE_BLUE_KNEE'
PROBE_TIMEOUT_S = 15
PACING_MAX = 30                       # --pacing: access units in flight asked of the bridge (0 = off)
REF_EVERY_MAX = 16                    # --ref-every: the helper accepts 1..16 (sgl-capture-win.cpp); 0 = auto
# Key pictures, tuned in live runs on DJI Goggles 3 (2026-12-06; #195):
# - No key picture every second: each one was a twitch in the goggles on a still screen. The helper makes one when
#   the sender asks (its own late drop and the end of a pause, EP_NEEDKEY, a rise of the receiver's `dropped`
#   counter, the stock receiver's log line "waiting for next keyframe", or KEY_SILENCE_S without a shown picture
#   while pictures go out), at most one request in KEY_REQUEST_GAP_S, and one by time every NATIVE_KEY_SAFETY_MS.
#   --keyframe-seconds / --keyframe-interval do not apply to the native path.
# - The bytes a key picture may take (the helper's --key-bytes, NVENC with a one-picture VBV, where the ultra-low-
#   latency tuning gives a key picture the bytes of one ordinary picture): 450 KB at 50 fps (key pictures of
#   410-560 KB went over the USB link with no late picture), in proportion to the frame period at another rate,
#   and never over the 1 MiB rule of the encoder buffers (eyepiece_pc.vbv_cap_bytes).
KEY_PICTURE_BYTES_AT_50 = 450_000
NATIVE_KEY_SAFETY_MS = 60_000
KEY_REQUEST_GAP_S = 1.0
KEY_SILENCE_S = 0.3
_DDA_DEVICE = re.compile(r'd3d11va=dda:(\d+)')


def helper_path(env=None, frozen=None, here=None):
    """Path of the helper, or None. Order: $SHRAMKO_NATIVE_HELPER, next to the frozen app, the repo build."""
    env = os.environ if env is None else env
    forced = env.get(HELPER_ENV, '')
    if forced.lower() in ('0', 'off', 'no'):
        return None
    if forced:
        return forced if os.path.isfile(forced) else None
    if frozen is None:
        frozen = getattr(sys, 'frozen', False)
    here = here or os.path.dirname(os.path.abspath(__file__))
    places = []
    if frozen:
        # PyInstaller puts bundled programs at sys._MEIPASS (like ffmpeg.exe, _paths.bundled_exe)
        places.append(os.path.join(getattr(sys, '_MEIPASS', os.path.dirname(sys.executable)), HELPER_NAME))
        places.append(os.path.join(os.path.dirname(sys.executable), HELPER_NAME))
    places.append(os.path.join(here, '..', 'windows-native', HELPER_NAME))
    for p in places:
        if os.path.isfile(p):
            return os.path.normpath(p)
    return None


def display_target(display):
    """(DXGI adapter index, output index) of a sender display: an int (output of adapter 0) or a
    DdaOutput whose device args name the adapter (eyepiece_pc.DdaOutput, autotune.ddagrab_target)."""
    adapter = 0
    for arg in getattr(display, 'device_args', None) or ():
        m = _DDA_DEVICE.search(str(arg))
        if m:
            adapter = int(m.group(1))
    return adapter, int(display or 0)


def fresh_fps(fps, mode):
    """The picture rate the sender's freshness limit (FreshQueue: older than 2 periods is late) counts with for a
    helper of this stream rate on this screen. `mode` = eyepiece_pc.display_mode() of the captured screen or None.

    The helper makes at most one picture per refresh of the screen (sgl-capture-win.cpp, the screen's refresh
    rate), so on a 60 Hz screen its pictures are 16.7 ms apart in a 100 fps stream too: counted with 10 ms
    periods, a picture behind a large key picture was late (live on Goggles 3: 11 late pictures in 100 s at
    59 pictures a second, 0 with the screen's rate). A rate that is not known, or not below `fps`, changes nothing."""
    hz = int(mode[2]) if mode and len(mode) > 2 and mode[2] else 0
    return hz if 20 <= hz < fps else fps


def chroma_shift(goggles, env=None):
    """The helper's --chroma-shift value ('X,Y') for a session with these goggles ('goggles3'), or '' for none.

    The default is the model's entry in CHROMA_SHIFTS; a model without one gets none.
    $SHRAMKO_NATIVE_CHROMA_SHIFT: unset = that default; 'off', '0' or '0,0' = none; 'X,Y' = those numbers.
    Anything else is not passed on (the default is used), so a typing mistake cannot stop a session."""
    default = '%g,%g' % CHROMA_SHIFTS[goggles] if goggles in CHROMA_SHIFTS else ''
    value = ((os.environ if env is None else env).get(CHROMA_SHIFT_ENV) or '').strip().lower()
    if not value:
        return default
    if value in ('off', 'no', '0'):
        return ''
    try:
        x, y = (float(v) for v in value.split(','))
    except ValueError:
        return default
    if not (abs(x) <= CHROMA_SHIFT_MAX and abs(y) <= CHROMA_SHIFT_MAX):
        return default
    return '' if x == 0 and y == 0 else '%g,%g' % (x, y)


def key_picture_bytes(fps, cap):
    """The most bytes a key picture may take at this frame rate (--key-bytes), at most `cap` (the 1 MiB rule of the
    encoder buffers: below 21 fps the period alone would ask for more than the helper takes)."""
    return min(int(KEY_PICTURE_BYTES_AT_50 * 50.0 / max(int(fps), 1)), int(cap))


class KeyRequests:
    """Asks the native helper for a key picture, at most once in KEY_REQUEST_GAP_S.

    `control()` gives the running helper's NativeControl or None. Called from the reader thread (the goggles'
    messages) and the sender thread (silence), so the gap is kept under a lock. One request a second: at the start
    the receiver says "waiting for next keyframe" several times in a row, and four large key pictures one after
    another made the pictures behind them late (live run: 9 key pictures and 12 late pictures in the first 28 s;
    4 and 2 with the gap)."""

    def __init__(self, control, stats, clock=time.monotonic):
        self.control, self.stats, self.clock = control, stats, clock
        self.last = None
        self.lock = threading.Lock()

    def __call__(self):
        control = self.control()
        if control is None:
            return False
        with self.lock:
            now = self.clock()
            if self.last is not None and now - self.last < KEY_REQUEST_GAP_S:
                return False
            self.last = now
            self.stats['key_requests'] = self.stats.get('key_requests', 0) + 1
        control.idr()
        return True

    def after_send(self):
        """A picture went out: ask for a key picture when the goggles have shown none for KEY_SILENCE_S (the reader
        notes each EP_FRAME as stats['frame_t'], on this clock). Before their first one: nothing to judge."""
        shown = self.stats.get('frame_t')
        if shown is not None and self.clock() - shown > KEY_SILENCE_S:
            return self()
        return False


def red_knee(goggles, env=None):
    """The helper's --red-knee value ('K,C') for a session with these goggles ('goggles3'), or '' for none.

    Off by default for every model. $SHRAMKO_NATIVE_RED_KNEE: unset, 'off', 'no' or '0' = none; 'on' = the model's
    entry in RED_KNEES (none for a model without one); 'K,C' with 0 < K < C <= 0.5 = those numbers. Anything else
    is not passed on, so a typing mistake cannot stop a session."""
    return _knee(RED_KNEE_ENV, RED_KNEES, goggles, env)


def blue_knee(goggles, env=None):
    """The helper's --blue-knee value ('K,C'), or '' for none: red_knee() for Cb, with $SHRAMKO_NATIVE_BLUE_KNEE and
    BLUE_KNEES."""
    return _knee(BLUE_KNEE_ENV, BLUE_KNEES, goggles, env)


def _knee(name, table, goggles, env):
    value = ((os.environ if env is None else env).get(name) or '').strip().lower()
    if value in ('on', 'yes', '1'):
        return '%g,%g' % table[goggles] if goggles in table else ''
    try:
        k, c = (float(v) for v in value.split(','))
    except ValueError:
        return ''
    return '%g,%g' % (k, c) if 0 < k < c <= 0.5 else ''


def native_command(helper, display, fps, mbit, keyframe_s, frames=0, width=1920, height=1080,
                   vbv_frames=2, ref_every=1, control=False, pan_ppd=0.0, margin=None,
                   pan_invert_yaw=False, pan_invert_pitch=False, pan_shear_ms=0.0, encoder='auto',
                   probe=False, label='', stats_ms=0, chroma_shift='', key_bytes=0, key_ms=0, red_knee='',
                   blue_knee=''):
    """argv of the helper. mbit: Mbit/s; keyframe_s: seconds between IDRs (0 = only on request).

    margin: (w, h) of a picture larger than the panel for the goggles' window steering (bridge -X),
    only with pan_ppd. ref_every N: one reference picture in N (the helper allows 2 at most when the
    stream's pic_order_cnt_type is 2, as NVENC's is). stats_ms: a STAT line on the helper's stderr
    this often (HelperLines reads them); 0 = none. chroma_shift: 'X,Y' for the helper's --chroma-shift
    (see chroma_shift()); '' = the plain 4:2:0 position. key_ms: a key picture by time (--key-ms; with keyframe_s 0
    the others come on request); key_bytes: the key picture budget (--key-bytes, NVENC with vbv_frames 1).
    red_knee: 'K,C' for the helper's --red-knee (see red_knee()); '' = none. blue_knee: the same for --blue-knee
    (see blue_knee())."""
    adapter, output = display_target(display)
    cmd = [helper, '--adapter', str(adapter), '--output', str(output), '--fps', str(int(fps)),
           '--bitrate', str(int(round(float(mbit) * 1e6))), '--keyint', str(max(0, int(round(keyframe_s * fps)))),
           '--width', str(int(width)), '--height', str(int(height)), '--vbv-frames', str(int(vbv_frames)),
           '--ref-every', str(int(ref_every)), '--encoder', encoder]
    if chroma_shift:
        cmd += ['--chroma-shift', chroma_shift]
    if key_ms:
        cmd += ['--key-ms', str(int(key_ms))]
    if key_bytes:
        cmd += ['--key-bytes', str(int(key_bytes))]
    if red_knee:
        cmd += ['--red-knee', red_knee]
    if blue_knee:
        cmd += ['--blue-knee', blue_knee]
    if frames:
        cmd += ['--frames', str(int(frames))]
    if probe:
        cmd += ['--probe']
    if control:
        cmd += ['--control']
    if stats_ms:
        cmd += ['--stats-ms', str(int(stats_ms))]
    if pan_ppd:
        cmd += ['--pan', '%g' % pan_ppd]
        if margin:
            cmd += ['--margin', '%dx%d' % tuple(margin)]
        if pan_invert_yaw:
            cmd += ['--pan-invert-yaw']
        if pan_invert_pitch:
            cmd += ['--pan-invert-pitch']
        if pan_shear_ms:
            cmd += ['--pan-shear-ms', '%g' % pan_shear_ms]
    if label:
        cmd += ['--label', label]
    return cmd


def probe_native(helper, display, fps=100, mbit=20, run=subprocess.run, timeout=PROBE_TIMEOUT_S):
    """(ok, error text): the helper encodes 10 pictures of this display and exits 0."""
    if not helper:
        return False, 'no %s (build it with windows-native\\build.ps1)' % HELPER_NAME
    cmd = native_command(helper, display, fps, mbit, 1, probe=True)
    try:
        r = run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=timeout,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)
    err = (r.stderr or b'').decode('utf-8', 'replace')
    if r.returncode == 0 and 'RESULT' in err:
        return True, ''
    lines = [ln.strip() for ln in err.splitlines() if ln.strip() and not ln.startswith('RESULT')]
    return False, (lines[-1] if lines else 'exit code %s' % r.returncode)


class NativeControl:
    """Commands to a running helper on its stdin (`--control`). Thread-safe; a closed pipe ends it quietly.

    The helper exits when its stdin closes, so `close()` (or the sender going away) stops it too."""

    def __init__(self, stdin):
        self.stdin = stdin
        self.lock = threading.Lock()
        self.alive = stdin is not None
        self.last_budget = None
        self.sent = []                       # the last few lines, for tests and the log

    def _send(self, line):
        with self.lock:
            return self._write(line)

    def _write(self, line):
        """The caller holds self.lock."""
        if not self.alive:
            return False
        try:
            self.stdin.write(line.encode('ascii') + b'\n')
            self.stdin.flush()
        except (OSError, ValueError):
            self.alive = False
            return False
        self.sent.append(line)
        del self.sent[:-32]
        return True

    def idr(self):
        return self._send('idr')

    def budget(self, n):
        """Pictures the helper may have written in total (None = no limit). Sent only when it changes.

        The check and the write are one step under the lock: two threads setting the budget can no longer
        leave the helper with the older number while last_budget holds the newer one (then never sent)."""
        with self.lock:
            if n == self.last_budget:
                return True
            ok = self._write('budget off' if n is None else 'budget %d' % max(0, int(n)))
            if ok:
                self.last_budget = n
            return ok

    def fps(self, fps):
        return self._send('fps %d' % int(fps))

    def bitrate(self, mbit):
        return self._send('bitrate %d' % int(round(float(mbit) * 1e6)))

    def pose(self, yaw, pitch):
        return self._send('pose %.4f %.4f' % (float(yaw), float(pitch)))

    def recenter(self):
        return self._send('recenter')

    def quit(self):
        """The helper leaves its loop, writes its RESULT line and exits."""
        return self._send('quit')

    def close(self):
        with self.lock:
            self.alive = False
            try:
                if self.stdin is not None:
                    self.stdin.close()
            except OSError:
                pass


class CreditFlow:
    """The goggles' receive window (EP_CREDIT) turned into the helper's picture budget.

    The bridge (EP_OP_PACING on) lets the PC keep `window` access units in flight beyond `consumed`,
    the number of PC access units that left its queue on this connection. The sender counts every
    EP_VIDEO it sends on the connection (`sent`), and for the running helper the pictures read from
    it (`written`) and those of them that left the sender, sent or dropped (`done`). The goggles take
    free = window - (sent - consumed) more; the pictures still queued in the sender (written - done)
    come first, so the helper may have written max(written, done + free) pictures in total.
    Counts only: no time goes either way, so nothing here moves the capture timing.
    """

    def __init__(self, control=None):
        self.control = control
        self.lock = threading.Lock()
        self.window = None                   # None until an EP_CREDIT with a window: no budget
        self.consumed = 0
        self.skipped = 0
        self.sent = 0                        # EP_VIDEO messages on this connection
        self.written = 0                     # pictures read from the running helper
        self.done = 0                        # of those, sent or dropped by the sender

    def budget(self):
        with self.lock:
            if self.window is None:
                return None
            free = self.window - (self.sent - self.consumed)
            return max(self.written, self.done + free)

    def update(self):
        if self.control is not None:
            self.control.budget(self.budget())

    def on_credit(self, credit):
        with self.lock:
            self.window = int(credit['window']) or None
            self.consumed = int(credit['consumed'])
            self.skipped = int(credit.get('skipped', 0))
        self.update()

    def on_read(self):
        """A picture came out of the helper."""
        with self.lock:
            self.written += 1

    def on_sent(self, from_helper=True):
        """An EP_VIDEO went out (from_helper False: a pause or idle picture of the sender)."""
        with self.lock:
            self.sent += 1
            if from_helper:
                self.done += 1
        self.update()

    def on_dropped(self):
        """A picture of the helper was dropped by the sender (stale, over the IDR cap)."""
        with self.lock:
            self.done += 1
        self.update()

    def new_helper(self, control):
        """A new helper process (its picture count starts at 0) with its own stdin."""
        with self.lock:
            self.control = control
            self.written = self.done = 0
        self.update()


LOG_PREFIX = 'sgl-capture-win: '      # what the helper puts before its own log lines
STATS_MS = 1000                       # the sender asks the helper for a STAT line this often
QUIT_WAIT_S = 1.0                     # a helper told to quit gets this long for its RESULT line; then the kill
_STAT_LINE = re.compile(rb'^STAT((?: [a-z_]+=\d+)+)$')
_START_LINE = re.compile(r'capture output \d+ of ')


class HelperLines:
    """What the helper says on its stderr, kept for the session. StderrTail gives every line to `line`.

    - The start line ("... capture output 0 of <adapter>, 3840x2160 -> 1920x1080, nvenc, 100 fps cap, ..."):
      the session logs it once for each helper start (`take_start`).
    - The STAT lines (`--stats-ms`): counters since the helper started. `window()` turns them into what
      happened since the previous call. They do not go to the stderr tail, which is kept for error messages.
    - The RESULT line, which the helper writes when it is told to quit (`wait_result`, `stop_line`).
    """

    def __init__(self):
        self.lock = threading.Lock()
        self.started = None                  # the start line, until the session took it
        self.result = None
        self.got_result = threading.Event()
        self.stat = None                     # the newest STAT line: {name: int}
        self.base = None                     # the STAT line the previous window ended with

    def line(self, raw):
        """One stderr line (bytes). True: a STAT or RESULT line, taken here and not kept in the tail."""
        raw = raw.strip()
        m = _STAT_LINE.match(raw)
        if m:
            stat = {}
            for field in m.group(1).split():
                name, _, value = field.partition(b'=')
                stat[name.decode('ascii')] = int(value)
            with self.lock:
                self.stat = stat
            return True
        text = raw.decode('utf-8', 'replace')
        if text.startswith('RESULT'):
            with self.lock:
                self.result = text
            self.got_result.set()
            return True
        if _START_LINE.search(text):
            with self.lock:
                self.started = text
        return False

    def take_start(self):
        """The start line, once; None when there is none to log."""
        with self.lock:
            text, self.started = self.started, None
        return text

    def window(self):
        """What the helper did since the previous call (the first call: since it started), or None when no
        STAT line came in between (a helper that has just started, or one built before `--stats-ms`).

        {'busy': the share of that time it spent making pictures (0..1), 'out_fps', 'screen_fps',
         'repeat_fps', 'skipped' (desktop frames replaced for want of credit), 'seconds'}"""
        with self.lock:
            cur, base = self.stat, self.base or {}
            if cur is None:
                return None
            dt = cur.get('t', 0) - base.get('t', 0)
            if dt <= 0:
                return None
            self.base = cur

        def grew(name):
            return max(cur.get(name, 0) - base.get(name, 0), 0)
        s = dt / 1e6
        return {'busy': min(grew('busy') / dt, 1.0), 'out_fps': grew('out') / s, 'screen_fps': grew('screen') / s,
                'repeat_fps': grew('repeats') / s, 'skipped': grew('skipped'), 'seconds': s}

    def wait_result(self, proc, timeout=None, clock=time.monotonic):
        """Wait for the RESULT line of a helper that was told to quit, QUIT_WAIT_S at most: True when it
        came. A helper that exits without one ends the wait early."""
        end = clock() + (QUIT_WAIT_S if timeout is None else timeout)
        while not self.got_result.wait(0.02):
            if proc.poll() is not None:
                return self.got_result.wait(0.2)     # it has exited: its last lines may still be on the way
            if clock() >= end:
                return False
        return True

    def stop_line(self):
        """The line for the log when the helper has stopped: its RESULT line, or its last counters when it
        wrote none (killed, crashed, hung). None when there is neither."""
        with self.lock:
            result, cur = self.result, self.stat
        if result:
            return result
        if not cur or not cur.get('t'):
            return None
        s = cur['t'] / 1e6
        return ('no RESULT line; last counters, %.1f s after the start: out %.1f fps | screen %.1f fps | '
                'repeats %.1f fps | skipped for credit %d | busy %.0f %%'
                % (s, cur.get('out', 0) / s, cur.get('screen', 0) / s, cur.get('repeats', 0) / s,
                   cur.get('skipped', 0), 100.0 * min(cur.get('busy', 0) / cur['t'], 1.0)))


NO_SCREEN_NOTE_S = 10.0               # no new desktop frame this long: one line in the session log
NO_SCREEN_NOTE_GAP_S = 600.0          # at most one such line in this time


class ScreenWatch:
    """One line in the session log when the helper gets no new desktop frame for NO_SCREEN_NOTE_S.

    Desktop Duplication gives a frame only when Windows presents one: never while the display is off or asleep
    (the helper then repeats its last picture 10 times a second, `screen 0` in its STAT lines; keeping the
    display awake does not wake one that is off), and not while nothing on the screen changes. The sender
    cannot tell the two apart, so the line names both. One line for a quiet stretch, at most one in
    NO_SCREEN_NOTE_GAP_S, so a still desktop does not fill the log."""

    def __init__(self):
        self.quiet_s = 0.0                # seconds without a new desktop frame, from the STAT windows
        self.said = False                 # a line for this quiet stretch
        self.said_at = None               # the session clock of the last line

    def window(self, w, now):
        """w: HelperLines.window(), None when no STAT line came (nothing is judged). The line for the log, or None."""
        if not w:
            return None
        if w.get('screen_fps', 0) > 0:
            self.quiet_s, self.said = 0.0, False
            return None
        self.quiet_s += w.get('seconds', 0.0)
        if self.said or self.quiet_s < NO_SCREEN_NOTE_S:
            return None
        if self.said_at is not None and now - self.said_at < NO_SCREEN_NOTE_GAP_S:
            return None
        self.said, self.said_at = True, now
        return ('native capture: no new desktop frame for %.0f s. Either nothing on this screen changed, or its '
                'display is off or asleep: Windows then presents nothing, and the goggles keep the last picture.'
                % self.quiet_s)


def quit_helper(proc, control, lines, timeout=None):
    """Tell a running helper to quit and wait for its RESULT line, QUIT_WAIT_S at most. The caller kills
    the process after this in every case. The `quit` is written from a thread of its own: a helper that no
    longer reads its stdin must not hold the session (the kill ends that write)."""
    if control is None or lines is None or proc.poll() is not None:
        return False
    threading.Thread(target=control.quit, daemon=True).start()
    return lines.wait_result(proc, timeout)
