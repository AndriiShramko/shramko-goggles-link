"""Heat/battery pause for the stream (contract 2 of the T1 plan).

The monitor polls ``probe()`` (``deploy_goggles3.read_health`` bound to an adb) every 10 s.
``stop`` pauses the picture: the sender shows one dark still frame and sends no video until the
probe has said ``ok`` for 60 s in a row. ``unknown`` never pauses: one visible log line, a banner,
``health == 'unknown'`` in stats. ``warn`` logs one line.

Wording rule: this only pauses the picture when the goggles report high temperature. It is not
proven to lower the temperature (the decoder and panel keep running) until live gate G8 item 6.
"""
import subprocess
import threading
import time

POLL_S = 10.0
RESUME_OK_S = 60.0
PAUSE_TEXT = 'Paused: goggles too hot / battery low'
UNKNOWN_BANNER = 'temperature not readable on this firmware, no heat pause'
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


def pause_frame_command(ffmpeg, text=PAUSE_TEXT, width=1920, height=1080, with_text=True):
    vf = 'format=yuv420p'
    if with_text:
        vf = ("drawtext=text='%s':fontcolor=0x808080:fontsize=56:x=(w-text_w)/2:y=(h-text_h)/2,"
              % text.replace(':', '\\:').replace("'", '')) + vf
    return [ffmpeg, '-hide_banner', '-loglevel', 'error', '-f', 'lavfi', '-i',
            'color=c=black:s=%dx%d:r=1' % (width, height), '-vf', vf, '-frames:v', '1',
            '-c:v', 'libx264', '-preset', 'ultrafast', '-g', '1', '-bsf:v', 'h264_mp4toannexb',
            '-f', 'h264', 'pipe:1']


def make_pause_frame(ffmpeg, width=1920, height=1080, run=subprocess.run):
    """Encode the dark still frame once (one IDR, Annex B). Falls back to no text when drawtext
    is missing. Returns bytes, or None when ffmpeg cannot make it."""
    for with_text in (True, False):
        try:
            r = run(pause_frame_command(ffmpeg, width=width, height=height, with_text=with_text),
                    capture_output=True, timeout=20, creationflags=NO_CREATE_WINDOW)
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode == 0 and r.stdout:
            return r.stdout
    return None
