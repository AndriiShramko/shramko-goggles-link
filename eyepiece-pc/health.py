"""Heat/battery pause for the stream (contract 2 of the T1 plan).

The monitor polls ``probe()`` (``deploy_goggles3.read_health`` bound to an adb) every 10 s.
``stop`` pauses the picture: the sender shows one dark still frame and sends no video until the
probe has said ``ok`` for 60 s in a row. ``unknown`` never pauses: one visible log line, a banner,
``health == 'unknown'`` in stats. ``warn`` logs one line.

Wording rule: this only pauses the picture when the goggles report high temperature. It is not
proven to lower the temperature (the decoder and panel keep running) until live gate G8 item 6.
"""
import subprocess
import sys
import threading
import time

POLL_S = 10.0
RESUME_OK_S = 60.0
PAUSE_TEXT = 'Paused: goggles too hot / battery low'
UNKNOWN_BANNER = ('No heat or battery pause: the goggles do not report their temperature or battery '
                  'level on this firmware. Take breaks and stop if they feel hot.')
NO_CREATE_WINDOW = 0x08000000 if hasattr(subprocess, 'STARTUPINFO') else 0


class HealthMonitor:
    """State machine over probe results; ``poll(now)`` is one step, ``run`` is the thread loop."""

    def __init__(self, probe, log=print, poll_s=POLL_S, resume_ok_s=RESUME_OK_S, clock=time.monotonic):
        self.probe = probe
        self.log = log
        self.poll_s = poll_s
        self.resume_ok_s = resume_ok_s
        self.clock = clock
        self.state = 'ok'          # last probe state
        self.paused = False
        self.ok_since = None       # start of the current run of 'ok' answers while paused
        self.why = ''
        self._warned = False
        self._unknown_shown = False
        self._stop = threading.Event()

    @property
    def health(self):
        return self.state

    def poll(self, now=None):
        """Read the probe once and update the state. Returns True when the paused flag changed."""
        now = self.clock() if now is None else now
        try:
            r = self.probe() or {}
            state, why = r.get('state', 'unknown'), r.get('why', '')
        except Exception as e:  # fails closed: a broken probe is 'unknown', never 'ok'
            state, why = 'unknown', 'health probe failed: %s' % e
        if state not in ('ok', 'warn', 'stop', 'unknown'):
            state, why = 'unknown', 'health probe returned %r' % (state,)
        self.state, self.why = state, why
        was = self.paused
        if state == 'unknown' and not self._unknown_shown:
            self._unknown_shown = True
            self.log('%s (%s)' % (UNKNOWN_BANNER, why or 'no reason given'))
        if state == 'warn' and not self._warned:
            self._warned = True
            self.log('Goggles health warning: %s' % why)
        if state != 'warn':
            self._warned = False
        if state == 'stop':
            self.ok_since = None
            if not self.paused:
                self.paused = True
                self.log('Pausing the picture: goggles report %s' % (why or 'stop'))
        elif self.paused:
            if state == 'ok':
                if self.ok_since is None:
                    self.ok_since = now
                if now - self.ok_since >= self.resume_ok_s:
                    self.paused = False
                    self.ok_since = None
                    self.log('Goggles health is back to normal, resuming the picture.')
            else:  # warn / unknown while paused: stay paused, restart the 60 s count
                self.ok_since = None
        return self.paused != was

    def run(self):
        while not self._stop.is_set():
            self.poll()
            self._stop.wait(self.poll_s)

    def start(self):
        t = threading.Thread(target=self.run, daemon=True)
        t.start()
        return t

    def close(self):
        self._stop.set()


IDLE_TEXT = 'Paused: no input - move the mouse or your head to resume'
IDLE_MOVE_DEG = 2.0       # yaw or pitch away from the anchor pose that counts as head motion
POSE_FRESH_S = 5.0        # a pose older than this means "no head tracking": never dim


def windows_input_idle_s():
    """Seconds since the last keyboard/mouse input (Windows GetLastInputInfo), None elsewhere."""
    if sys.platform != 'win32':
        return None
    import ctypes
    from ctypes import wintypes

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [('cbSize', wintypes.UINT), ('dwTime', wintypes.DWORD)]
    info = LASTINPUTINFO()
    info.cbSize = ctypes.sizeof(info)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return None
    tick = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
    return ((tick - info.dwTime) & 0xFFFFFFFF) / 1000.0


def _angle_diff(a, b):
    return abs((a - b + 180.0) % 360.0 - 180.0)


class IdleWatch:
    """Idle dim (stage 8): no keyboard/mouse input AND head still for ``minutes`` -> paused.

    Head still = yaw and pitch stay within IDLE_MOVE_DEG of an anchor pose; any move beyond it
    re-anchors and counts as motion. Anchor-based (not sample-to-sample), so slow drift or noise
    below 2 deg peak-to-peak never looks like motion, and noise above it only keeps the picture on.
    Fails open (never dims) when input idle time is unknown (macOS) or no fresh pose arrives
    (head tracking off).
    """

    def __init__(self, minutes, input_idle_s=windows_input_idle_s, clock=time.monotonic,
                 move_deg=IDLE_MOVE_DEG, pose_fresh_s=POSE_FRESH_S, log=print):
        self.limit_s = minutes * 60.0
        self.input_idle_s = input_idle_s
        self.clock = clock
        self.move_deg = move_deg
        self.pose_fresh_s = pose_fresh_s
        self.log = log
        self.anchor = None
        self.last_motion = None
        self.last_pose_t = None
        self.paused = False

    def pose(self, pose, now=None):
        """Feed one head pose (dict with yaw/pitch in degrees)."""
        now = self.clock() if now is None else now
        self.last_pose_t = now
        if pose is None:
            return
        yp = (pose['yaw'], pose['pitch'])
        if (self.anchor is None or _angle_diff(yp[0], self.anchor[0]) >= self.move_deg
                or _angle_diff(yp[1], self.anchor[1]) >= self.move_deg):
            self.anchor = yp
            self.last_motion = now

    def poll(self, now=None):
        """Update ``paused``. Returns True when it changed."""
        now = self.clock() if now is None else now
        was = self.paused
        idle_in = self.input_idle_s() if self.limit_s > 0 else None
        pose_fresh = self.last_pose_t is not None and now - self.last_pose_t <= self.pose_fresh_s
        self.paused = bool(idle_in is not None and idle_in >= self.limit_s and pose_fresh
                           and self.last_motion is not None and now - self.last_motion >= self.limit_s)
        if self.paused != was:
            self.log(f'No input for {round(self.limit_s / 60)} min, dimming the picture.' if self.paused
                     else 'Input or head motion, resuming the picture.')
        return self.paused != was


def pause_frame_command(ffmpeg, text=PAUSE_TEXT, width=1920, height=1080, with_text=True):
    vf = 'format=yuv420p'
    if with_text:
        vf = ("drawtext=text='%s':fontcolor=0x808080:fontsize=56:x=(w-text_w)/2:y=(h-text_h)/2,"
              % text.replace(':', '\\:').replace("'", '')) + vf
    return [ffmpeg, '-hide_banner', '-loglevel', 'error', '-f', 'lavfi', '-i',
            'color=c=black:s=%dx%d:r=1' % (width, height), '-vf', vf, '-frames:v', '1',
            '-c:v', 'libx264', '-preset', 'ultrafast', '-g', '1', '-bsf:v', 'h264_mp4toannexb',
            '-f', 'h264', 'pipe:1']


def make_pause_frame(ffmpeg, width=1920, height=1080, run=subprocess.run, text=PAUSE_TEXT):
    """Encode the dark still frame once (one IDR, Annex B). Falls back to no text when drawtext
    is missing. Returns bytes, or None when ffmpeg cannot make it."""
    for with_text in (True, False):
        try:
            r = run(pause_frame_command(ffmpeg, text=text, width=width, height=height, with_text=with_text),
                    capture_output=True, timeout=20, creationflags=NO_CREATE_WINDOW)
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode == 0 and r.stdout:
            return r.stdout
    return None
