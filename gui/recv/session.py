"""ReceiveSession: the Goggles -> PC receiver in one background thread, its phases, stats, preview and recording.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

Phases: idle -> preparing -> waiting_link (no address on the goggles' network yet) -> waiting_picture (asking the
goggles for the stream) -> live (units arrive) -> stopping -> idle; error ends a session with the reason. When the
picture stops for STALL_SECONDS the stream is asked for again with a new protocol session, as recv.py does.

The receiving thread never waits for the preview or a viewer: the preview takes units through a bounded queue
(gui/recv/preview.py). The recording is written in this thread (a raw .h264, crash-safe) and remuxed to .mp4 in a
thread of its own when it stops (gui/recv/record.py).

`receiving()` is True from a start until the session thread (and its remux) ended: gui/stream.py refuses a PC ->
goggles session meanwhile, and ReceiveApi refuses a start while that Session is busy.
"""
import secrets
import threading
import time
from collections import deque

from gui.recv import h264
from gui.recv import record as record_mod
from gui.recv.preview import FrameHub, Preview
from gui.recv.source import STALL_SECONDS

PHASES = ('idle', 'preparing', 'waiting_link', 'waiting_picture', 'live', 'stopping', 'error')
RUNNING_PHASES = ('preparing', 'waiting_link', 'waiting_picture', 'live')

#: How long a notice (saved, record failed) replaces the live message.
NOTICE_S = 10.0

#: The window over which fps and Mbit/s are measured.
WINDOW_S = 2.0

PREVIEW_PATH = '/recv/live.mjpg'

_RUNNING = set()
_RUNNING_LOCK = threading.Lock()


def receiving():
    """True while a ReceiveSession of this process runs (from its start until its thread and remux ended)."""
    with _RUNNING_LOCK:
        return bool(_RUNNING)


def _key(name):
    return 'shell.rx_msg_' + name


class ReceiveSession:
    def __init__(self, source, ffmpeg=None, folder=None, record=False, net=None, stall_s=None,
                 make_preview=None, clock=time.monotonic, link_poll_s=0.5, make_playback=None):
        self.source = source
        self.ffmpeg = ffmpeg or None
        self.folder = str(folder or record_mod.default_folder())
        self._want_record = bool(record)
        self._net = net or (lambda: 'unknown')
        self._stall_s = STALL_SECONDS if stall_s is None else stall_s
        self._make_preview = make_preview or (lambda ffmpeg, hub: Preview(ffmpeg, hub))
        self._clock = clock
        self._link_poll_s = link_poll_s
        self._make_playback = make_playback  # gui/recv/playback.for_source: the adb source's Album playback
        self._playback = None
        self.hub = FrameHub()
        self.token = secrets.token_urlsafe(18)
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread = None
        self.phase = 'idle'
        self._stalled = False
        self._error = ''
        self._error_key = ''         # a source's own message key for the error, else rx_msg_error
        self._notice = None          # (message key, detail, clock time)
        self._preview = None
        self.preview_problem = ''
        self._rec = None
        self.record_file = ''
        self._remuxes = []
        self._window = deque()       # (time, bytes, pictures) of the units of the last WINDOW_S
        self.width = self.height = None
        self.units = self.pictures = 0
        self.seconds = 0.0
        self._last_unit = None

    # -- control ------------------------------------------------------------------------------------------
    def claim(self):
        """Count this session as receiving (before the caller checks the PC -> goggles Session)."""
        with _RUNNING_LOCK:
            _RUNNING.add(self)

    def release(self):
        with _RUNNING_LOCK:
            _RUNNING.discard(self)

    def start(self):
        self.claim()
        with self._lock:
            self.phase = 'preparing'
        self._thread = threading.Thread(target=self._run, name='recv-session', daemon=True)
        self._thread.start()

    def stop(self, wait=None):
        """Ask the thread to end (the recording is saved on the way out); `wait` seconds to join it."""
        self._stop.set()
        with self._lock:
            if self.phase in RUNNING_PHASES:
                self.phase = 'stopping'
        if wait is not None and self._thread is not None:
            self._thread.join(wait)

    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def set_record(self, on):
        """Start or end recording while the session runs. -> (ok, message key, detail)."""
        with self._lock:
            if not on:
                self._want_record = False
                self._end_recording()
                return True, self._message(self.phase, self._clock())[0], ''
            if self.phase not in RUNNING_PHASES:
                return False, self._message(self.phase, self._clock())[0], ''
            self._want_record = True
            if self._rec is None:
                self._open_recording()
            if self._rec is None:
                return False, _key('record_failed'), self._notice[1] if self._notice else ''
            return True, self._message(self.phase, self._clock())[0], ''

    def preview_feed(self, token):
        """The JPEG stream for one viewer when `token` is this session's, else None."""
        if not isinstance(token, str) or self._preview is None or self.hub.closed:
            return None
        if not secrets.compare_digest(token.encode('utf-8'), self.token.encode('utf-8')):
            return None
        return self.hub.stream()

    # -- the thread ---------------------------------------------------------------------------------------
    def _run(self):
        try:
            self._prepare()
            while not self._stop.is_set():
                if not self.source.ready():
                    self._set('waiting_link')
                    self._stop.wait(self._link_poll_s)
                    continue
                try:
                    self.source.open()
                except Exception as error:
                    self._close_failed_open()
                    if not isinstance(error, OSError):
                        raise                              # the reason below (_run's own except)
                    if getattr(error, 'key', None):        # a source's own refusal: its message and reason
                        self._fail(str(error), error.key)
                    else:
                        self._fail('could not open the goggles link: %s' % error)
                    return
                self._set('waiting_picture')
                try:
                    self._pump()
                except OSError as error:
                    if getattr(error, 'key', None):        # the source ended the session (gui/recv/screencast.py)
                        self._fail(str(error), error.key)
                        return
                    self._stalled = True       # the link ended (cable out): wait for it again
                finally:
                    self.source.close()
        except Exception as error:  # noqa: BLE001 - the window shows the reason, never a trace
            if getattr(error, 'key', None):
                self._fail(str(error), error.key)
            else:
                self._fail('%s: %s' % (type(error).__name__, error))
        finally:
            self._finish()

    def _close_failed_open(self):
        """181 re-review (a): a Start that failed part way (adb timed out after the relay was copied to the goggles,
        the tile switch broke off) closes the source as Stop does, so what it placed is taken back. Its own failure
        stays the reason the window shows."""
        try:
            self.source.close()
        except Exception:  # noqa: BLE001 - the open() failure is what the window reports
            pass

    def _prepare(self):
        if self.ffmpeg:
            try:
                self._preview = self._make_preview(self.ffmpeg, self.hub)
            except (OSError, ValueError) as error:
                self.preview_problem = 'the preview could not start: %s' % error
        if self._preview is not None and self._make_playback is not None and getattr(self.source, 'name', '') == 'adb':
            try:
                self._playback = self._make_playback(self.source, self.ffmpeg, self.hub)
                self._playback.start()
            except (OSError, ValueError):
                self._playback = None
        with self._lock:
            if self._want_record and self._rec is None:
                self._open_recording()

    def _pump(self):
        while not self._stop.is_set():
            unit = self.source.read()
            now = self._clock()
            if unit is None:
                if self.phase == 'live' and self._last_unit is not None and now - self._last_unit >= self._stall_s:
                    self.source.restart()
                    with self._lock:
                        self._stalled = True
                        self._set('waiting_picture')
                continue
            self._on_unit(unit, now)

    def _on_unit(self, unit, now):
        pics = h264.pictures(unit)
        with self._lock:
            self.units += 1
            self.pictures += pics
            if self._last_unit is not None and now - self._last_unit < self._stall_s:
                self.seconds += now - self._last_unit
            self._last_unit = now
            self._window.append((now, len(unit), pics))
            while self._window and now - self._window[0][0] > WINDOW_S:
                self._window.popleft()
            if unit.find(b'\x00\x00\x01') >= 0 and h264.has_sps(unit):
                size = h264.unit_size(unit)
                if size:
                    self.width, self.height = size
            self._stalled = False
            if self.phase != 'stopping':
                self.phase = 'live'
            if self._rec is not None:
                try:
                    self._rec.write(unit, now)
                except OSError as error:
                    self._end_recording(problem='writing the file failed: %s' % error)
        preview = self._preview
        if preview is not None:
            preview.write(unit)
            if preview.failed and not self.preview_problem:
                self.preview_problem = preview.failed

    def _finish(self):
        with self._lock:
            self._want_record = False
            self._end_recording()
        if self._playback is not None:
            self._playback.stop()
        if self._preview is not None:
            self._preview.close()
        self.hub.close()
        for th in list(self._remuxes):
            th.join(record_mod.REMUX_TIMEOUT_S)
        with self._lock:
            if self.phase != 'error':
                self.phase = 'idle'
        self.release()

    # -- recording (under self._lock) ---------------------------------------------------------------------
    def _open_recording(self):
        try:
            self._rec = record_mod.Recording(self.folder)
        except OSError as error:
            self._rec = None
            self._want_record = False
            self._notice = (_key('record_failed'), 'could not create the file in %s: %s' % (self.folder, error),
                            self._clock())
            return
        self.record_file = str(self._rec.path)
        self._notice = None

    def _end_recording(self, problem=''):
        rec, self._rec = self._rec, None
        if problem:
            self._want_record = False
        if rec is None:
            return
        rec.close()
        fps = self._rate()
        th = threading.Thread(target=self._remux, args=(rec, fps, problem), name='recv-remux', daemon=True)
        self._remuxes.append(th)
        th.start()

    def _remux(self, rec, fps, problem):
        result, path, detail = rec.finish(self.ffmpeg, fps)
        with self._lock:
            if result == 'empty':
                if problem:
                    self._notice = (_key('record_failed'), problem, self._clock())
                self.record_file = '' if self.record_file == str(rec.path) else self.record_file
                return
            self.record_file = path
            if problem:
                self._notice = (_key('record_failed'), problem, self._clock())
            elif result == 'saved':
                self._notice = (_key('saved'), detail, self._clock())
            else:
                self._notice = (_key('record_failed'), detail, self._clock())

    # -- state --------------------------------------------------------------------------------------------
    def _set(self, phase):
        with self._lock:
            if self.phase not in ('stopping', 'error') or phase == 'error':
                self.phase = phase

    def _fail(self, why, key=None):
        with self._lock:
            self._error = why
            self._error_key = _key(key) if key else ''
            self.phase = 'error'

    def _rate(self):
        if self.pictures < 2 or self.seconds < 0.5:
            return None
        return (self.pictures - 1) / self.seconds

    def _message(self, phase, now):
        if phase == 'error':
            return self._error_key or _key('error'), self._error
        notice = self._notice
        if notice and (phase in ('idle', 'stopping') or now - notice[2] <= NOTICE_S):
            return notice[0], notice[1]
        if phase in ('idle', 'stopping'):
            return _key('idle'), ''
        if phase == 'waiting_link':
            wait = getattr(self.source, 'wait_key', '')
            if wait:                    # the source knows why it waits (gui/recv/screencast.py: no goggles found)
                return _key(wait), ''
            net = self._net()
            # #437: the source's own user-facing reason for waiting (macOS RNDIS over libusb: two matching devices
            # refused as ambiguous, a malformed or stale SHRAMKO_USB_PORT choice; usb_notice, gui/recv/source.py)
            # reaches the window as the message's detail. Ordinary open diagnostics stay on the wire only
            # (usb_problem), so an absent device -- and every source without a notice (Windows, Linux, adb,
            # screencast) -- keeps the empty detail it had on the base.
            detail = str(getattr(self.source, 'usb_notice', '') or '')
            if net in ('several', 'needs_setup'):
                return _key(net), detail
            return _key('no_adapter'), detail
        if phase in ('preparing', 'waiting_picture'):
            hint = getattr(self.source, 'waiting_key', None)
            key = hint() if callable(hint) else ''
            if key:                     # the source knows why no picture comes (AdbLiveSource: the share tile is off)
                detail = getattr(self.source, 'waiting_detail', None)   # UdpLiveSource: the goggles never answered
                return _key(key), (str(detail() or '') if callable(detail) else '')
            if self._stalled:           # a source that knows why the picture stops names it (AdbLiveSource)
                return _key(getattr(self.source, 'stopped_key', '') or 'picture_stopped'), ''
            return _key('waiting_picture'), ''
        if not self.ffmpeg:
            return _key('no_ffmpeg'), ''
        return _key('live'), self.preview_problem

    def _stats(self, now):
        fps = mbps = None
        recent = [w for w in self._window if now - w[0] <= WINDOW_S]
        if self.phase == 'live' and len(recent) >= 2:
            span = recent[-1][0] - recent[0][0]
            if span >= 0.5:
                fps = round(sum(w[2] for w in recent[1:]) / span, 2)
                mbps = round(sum(w[1] for w in recent[1:]) * 8 / span / 1e6, 2)
        return {'width': self.width, 'height': self.height, 'fps': fps, 'mbps': mbps,
                'pictures': self.pictures, 'dropped': int(getattr(self.source, 'dropped', 0) or 0),
                'seconds': round(self.seconds, 1)}

    def snapshot(self):
        """The state of this session in the shape of ReceiveApi.state() (without net and can_start)."""
        with self._lock:
            now = self._clock()
            phase = self.phase
            message, detail = self._message(phase, now)
            words = {}
            pb = self._playback.view() if self._playback is not None and phase in RUNNING_PHASES else None
            if pb is not None:          # Album playback on the goggles (gui/recv/playback.py): its file, its words
                if pb['message']:
                    message, detail, words = pb['message'], pb['detail'], dict(pb['vars'])
                elif pb['detail']:
                    detail = pb['detail']
                if pb['active'] and phase in ('waiting_picture', 'live'):
                    phase = 'live'
            show = (self._preview is not None and not self.preview_problem and phase in ('waiting_picture', 'live'))
            return {'phase': phase, 'message': message, 'detail': detail or '', 'vars': words,
                    'preview_url': '%s?k=%s' % (PREVIEW_PATH, self.token) if show else '',
                    'recording': self._rec is not None, 'record_file': self.record_file, 'folder': self.folder,
                    'stats': self._stats(now)}
