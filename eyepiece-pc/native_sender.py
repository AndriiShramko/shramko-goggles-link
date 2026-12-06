"""The native Windows capture helper (windows-native/sgl-capture-win.exe) as a sender pipeline.

The helper does Desktop Duplication -> GPU scale/colour -> NVENC (or a Media Foundation hardware
encoder) in one process with no copy to the CPU, and writes one SGLF record per access unit with its
capture time on the QueryPerformanceCounter clock (= time.perf_counter on Windows). See
windows-native/README.md. This module builds its command line, probes it, and talks to it on stdin
(`--control`): an IDR on request instead of a pipeline restart, a picture budget from the goggles'
EP_CREDIT, and the head pose for pan mode.

Nothing here runs unless the helper exists and `--capture native` asks for it; the ffmpeg pipelines
stay as they are and stay the default.

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import os
import re
import subprocess
import sys
import threading

NATIVE = 'native'                     # Pipeline.capture / --capture value
NATIVE_ENCODER = 'native'             # the helper picks NVENC, else a Media Foundation hardware encoder
HELPER_NAME = 'sgl-capture-win.exe'
HELPER_ENV = 'SHRAMKO_NATIVE_HELPER'  # full path of the helper; '0' or 'off' turns the native path off
PROBE_TIMEOUT_S = 15
PACING_MAX = 30                       # --pacing: access units in flight asked of the bridge (0 = off)
REF_EVERY_MAX = 16                    # --ref-every: the helper accepts 1..16 (sgl-capture-win.cpp); 0 = auto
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


def native_command(helper, display, fps, mbit, keyframe_s, frames=0, width=1920, height=1080,
                   vbv_frames=2, ref_every=1, control=False, pan_ppd=0.0, margin=None,
                   pan_invert_yaw=False, pan_invert_pitch=False, pan_shear_ms=0.0, encoder='auto',
                   probe=False, label=''):
    """argv of the helper. mbit: Mbit/s; keyframe_s: seconds between IDRs (0 = only on request).

    margin: (w, h) of a picture larger than the panel for the goggles' window steering (bridge -X),
    only with pan_ppd. ref_every N: one reference picture in N (the helper allows 2 at most when the
    stream's pic_order_cnt_type is 2, as NVENC's is)."""
    adapter, output = display_target(display)
    cmd = [helper, '--adapter', str(adapter), '--output', str(output), '--fps', str(int(fps)),
           '--bitrate', str(int(round(float(mbit) * 1e6))), '--keyint', str(max(0, int(round(keyframe_s * fps)))),
           '--width', str(int(width)), '--height', str(int(height)), '--vbv-frames', str(int(vbv_frames)),
           '--ref-every', str(int(ref_every)), '--encoder', encoder]
    if frames:
        cmd += ['--frames', str(int(frames))]
    if probe:
        cmd += ['--probe']
    if control:
        cmd += ['--control']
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
