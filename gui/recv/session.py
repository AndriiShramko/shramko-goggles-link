"""ReceiveSession: the Goggles -> PC receiver in one background thread, its phases, stats, preview and recording.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

Phases: idle -> preparing -> waiting_link (no address on the goggles' network yet) -> waiting_picture (asking the
goggles for the stream) -> live (units arrive) -> stopping -> idle; error ends a session with the reason. When the
picture stops for STALL_SECONDS the stream is asked for again with a new protocol session, as recv.py does.

The receiving thread never waits for the preview or a viewer: the preview takes units through a bounded queue
(gui/recv/preview.py), handed over on a thread of its own here (a preview that restarts its ffmpeg can hang on a
slow or stuck disk; the receiving thread never waits for that). The recording is written on one writer thread
per file (gui/recv/rawwriter.py: offer() is memory-only, the unwritten backlog is bounded by time, the accepted
bytes always stay an exact prefix of the stream) and remuxed to .mp4 in a thread of its own when it stops
(gui/recv/record.py); a stopped recording gets one deadline to store and close its raw, then it is failed and the
raw kept -- the deadline bounds only that store: once the raw is stored, its conversion is waited for the
way upstream's remux join was (record_mod.REMUX_TIMEOUT_S), so a conversion slower than the store limit is never
abandoned and `receiving()` stays true until it really ends. The outcome of every recording of the run — and of
every Record the run refused — is in snapshot()['recordings'] and a failure stays the shown message until
the next run dismisses it. A source that ends fatally on its own while a Record interval is open (a framing
error, a failed reopen, the Screen Cast DONE that ends the stream mid-recording) fails that interval with the
first cause at whichever boundary seals it (Record off, Stop, the session's own end): the raw is kept, never
converted, and a failure that lands after the interval was sealed changes nothing. That first cause is also
the one reported when the way out faults too (the source's close() raising after the fatal read): the later
error is kept beside it as a secondary cause, never instead of it (_fail). A fatal read is latched BEFORE
the pump's teardown runs: a close() that blocks holds neither the cause nor the open interval back, so a
Stop or a Record off that lands while the teardown is still blocking seals the interval failed with that
first cause, never as a plain Saved (_fail_error). A failed recording's entry carries
the reason, the time the recording ended and where the stored part is: unless the store is itself the failure
(that one is reported at once, with its cause), the entry is published once the raw is stored and closed
inside that same one deadline, so the file it names is the stored part.

`receiving()` is True from a start until the session thread (and its remux) ended: gui/stream.py refuses a PC ->
goggles session meanwhile, and ReceiveApi refuses a start while that Session is busy.
"""
import queue as queue_mod
import secrets
import threading
import time
from collections import deque
from datetime import datetime

from gui.recv import h264
from gui.recv import rawwriter
from gui.recv import record as record_mod
from gui.recv import preview as preview_mod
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


class _PreviewFeed:
    """Hands units to the preview on a thread of its own, through a bounded queue of the preview's own capacity.
    A preview that restarts its ffmpeg (a process start over a slow or stuck disk) can hang: with the hand-off
    that hang stalls only this thread, never the receiving thread, and the live view just skips units meanwhile.
    The preview keeps its own drop count."""

    def __init__(self, preview):
        self._preview = preview
        self._queue = queue_mod.Queue(preview_mod.QUEUE_UNITS)
        self._closed = False
        self.problem = ''               # the preview's failed text, once seen by the hand-off thread
        self._thread = threading.Thread(target=self._pump, name='recv-preview-hand', daemon=True)
        self._thread.start()

    def write(self, unit):
        if self._closed:
            return
        try:
            self._queue.put_nowait(unit)
        except queue_mod.Full:
            try:
                self._preview.dropped += 1      # counts as "ffmpeg is behind", as the preview says it
            except (AttributeError, TypeError):
                pass                            # a preview without a drop count (the Mac app's NoPreview)

    def _pump(self):
        while True:
            unit = self._queue.get()
            if unit is None or self._closed:
                return
            try:
                self._preview.write(unit)       # may restart the preview's ffmpeg: a hang stalls only here
            except Exception:  # noqa: BLE001 - a preview problem never ends the receiving (recorded by it)
                pass
            failed = getattr(self._preview, 'failed', '')
            if failed and not self.problem:
                self.problem = failed

    def close(self):
        self._closed = True
        try:
            self._queue.put_nowait(None)
        except queue_mod.Full:
            pass                        # the pump leaves at its next unit's end at the latest


class ReceiveSession:
    def __init__(self, source, ffmpeg=None, folder=None, record=False, net=None, stall_s=None,
                 make_preview=None, clock=time.monotonic, link_poll_s=0.5, make_playback=None,
                 backlog_s=None, store_s=None):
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
        self._pinned = None          # (message key, detail) of a failure/refusal/incomplete: until the next run
        self._recordings = []        # {'result', 'file', 'detail'} of every ended recording of this run, and
                                     # one 'refused' entry per Record the run refused (the run reports
                                     # success only if every recording ended well and no Record was refused)
        self._backlog_s = rawwriter.WAIT_LIMIT_S if backlog_s is None else backlog_s
        self._store_s = rawwriter.WAIT_LIMIT_S if store_s is None else store_s
        self._preview = None
        self._feed = None            # the hand-off thread of the preview, while a preview exists
        self.preview_problem = ''
        self._rec = None
        self._rec_opening = False    # a set_record(True) is creating its file (off the lock) right now
        self.record_file = ''
        self._remuxes = []           # (thread, its deadline) of the recordings being finished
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
        """Ask the thread to end (the recording is saved on the way out); `wait` seconds to join it. The
        recording's store limit counts from here: ending it never waits for a teardown that blocks. Stop is
        one of the interval's boundaries: a session that already failed fatally seals a still-open recording
        with that first cause instead of a plain Saved (_boundary_problem)."""
        self._stop.set()
        with self._lock:
            if self.phase in RUNNING_PHASES:
                self.phase = 'stopping'
            self._end_recording(problem=self._boundary_problem())
        if wait is not None and self._thread is not None:
            self._thread.join(wait)

    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def set_record(self, on):
        """Start or end recording while the session runs. -> (ok, message key, detail). The file of a new
        recording is created on the caller's thread without the session lock: a slow or stuck disk never stalls
        status or Stop through this call's bookkeeping."""
        with self._lock:
            if not on:
                self._want_record = False
                self._end_recording(problem=self._boundary_problem())
                return True, self._message(self.phase, self._clock())[0], ''
            if self.phase not in RUNNING_PHASES:
                return False, self._message(self.phase, self._clock())[0], ''
            self._want_record = True
            if self._rec is not None or self._rec_opening:
                return True, self._message(self.phase, self._clock())[0], ''
            self._rec_opening = True
        rec, key, detail = self._make_recording()
        with self._lock:
            self._rec_opening = False
            if rec is None:
                self._no_recording(key, detail)
                return False, key, detail
            if self._stop.is_set() or self.phase not in RUNNING_PHASES or not self._want_record:
                self._discard_recording(rec)        # ended meanwhile: the never-used file is quietly removed
                return False, self._message(self.phase, self._clock())[0], ''
            self._rec = rec
            self.record_file = str(rec.path)
            self._notice = None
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
                except Exception as error:     # a fatal read that is not an OSError: latched HERE, before
                    self._fail_error(error)    # the teardown below -- a close() that blocks must not leave a
                    raise                      # racing Stop or Record off to seal the open interval Saved
                finally:
                    self.source.close()
        except Exception as error:  # noqa: BLE001 - the window shows the reason, never a trace
            self._fail_error(error)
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
        if self._preview is not None:
            self._feed = _PreviewFeed(self._preview)
            if self._make_playback is not None and getattr(self.source, 'name', '') == 'adb':
                try:
                    self._playback = self._make_playback(self.source, self.ffmpeg, self.hub)
                    self._playback.start()
                except (OSError, ValueError):
                    self._playback = None
        with self._lock:
            open_it = self._want_record and self._rec is None and not self._stop.is_set()
            if open_it:
                self._rec_opening = True
        if open_it:
            rec, key, detail = self._make_recording()
            with self._lock:
                self._rec_opening = False
                if rec is None:
                    self._no_recording(key, detail)
                elif self._stop.is_set():
                    self._discard_recording(rec)    # Stop came while the file was being made: quietly removed
                else:
                    self._rec = rec
                    self.record_file = str(rec.path)
                    self._notice = None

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
            rec = self._rec
            if rec is not None:
                try:
                    rec.write(unit, now)            # memory only: hands the unit to the writer thread
                except OSError as error:            # the backlog limit or a store error
                    self._end_recording(problem=rec.problem or 'writing the file failed: %s' % error)
        feed = self._feed
        if feed is not None:
            feed.write(unit)
            if feed.problem and not self.preview_problem:
                self.preview_problem = feed.problem

    def _finish(self):
        with self._lock:
            self._want_record = False
            self._end_recording(problem=self._boundary_problem())
        if self._feed is not None:
            self._feed.close()
            self._feed = None
        if self._playback is not None:
            self._playback.stop()
        if self._preview is not None:
            self._preview.close()
        self.hub.close()
        # Each finisher is joined: its raw store stays inside the recording's one stop deadline (a disk
        # that never answers fails the recording there, with no conversion, and this join then ends there, so
        # Stop is not held); a stored raw's conversion is waited for as upstream's remux join was
        # (REMUX_TIMEOUT_S): a conversion slower than the store limit is never left unfinished behind us.
        for th, deadline in list(self._remuxes):
            th.join(max(0.0, deadline - self._clock()) + record_mod.REMUX_TIMEOUT_S)
        with self._lock:
            if self.phase != 'error':
                self.phase = 'idle'
        self.release()

    # -- recording (the bookkeeping under self._lock; the file's create and every write run off it) -----------
    def _make_recording(self):
        """(rec, failure key, detail): a new Recording. Refused while too many writers of ended recordings are
        still writing out their stuck disk; None on a create error. Never under self._lock: the create is a
        file wait that must not stall status or Stop through this lock."""
        with self._lock:
            stuck = rawwriter.ended_writers()
        if stuck >= rawwriter.STUCK_WRITERS_MAX:
            return None, _key('record_refused'), ('the disk has not finished %d earlier recordings; wait for '
                                                  'them and try again' % stuck)
        try:
            return (record_mod.Recording(self.folder, backlog_s=self._backlog_s, clock=self._clock), '', '')
        except OSError as error:
            return None, _key('record_failed'), 'could not create the file in %s: %s' % (self.folder, error)

    def _no_recording(self, key, detail):
        """The pinned status of a Record that did not get a file (a missed or refused Record stays visible
        until dismissed by the next run; it is never hidden by a later message or success). A refused Record
        also joins the run's outcome (the terminal and exit status report the run a success only if no
        Record was refused): it never got a file, so its 'file' is empty."""
        self._want_record = False
        if key == _key('record_refused'):
            self._recordings.append({'result': 'refused', 'file': '', 'detail': detail})
        self._pinned = (key, detail)
        self._notice = None

    def _discard_recording(self, rec):
        """A file created while the Stop raced the Record: ended without a report; its finisher removes the
        empty file, as a recording that never got video is removed."""
        rec.end_input()
        self._start_finisher(rec)

    def _start_finisher(self, rec, problem=''):
        """Spawn the thread that stores and reports one ended recording; remembered with its one deadline
        (counted once from the recording's end, never renewed by progress) for the session's bounded join.
        The wall-clock time of that end travels with it: a Failed entry says when the recording was cut."""
        fps = self._rate()
        deadline = self._clock() + self._store_s
        th = threading.Thread(target=self._finish_recording, args=(rec, fps, problem, deadline, datetime.now()),
                              name='recv-finish', daemon=True)
        th.start()
        self._remuxes.append((th, deadline))

    def _end_recording(self, problem=''):
        rec, self._rec = self._rec, None
        if problem:
            self._want_record = False
        if rec is None:
            return
        rec.end_input()
        self._start_finisher(rec, problem)

    def _finish_recording(self, rec, fps, problem, deadline, at):
        """The outcome of one ended recording: with a problem the raw is kept and never converted or deleted;
        else the store gets the recording's one deadline (set once at its end), and only a sound raw
        is remuxed to .mp4. Reported with its own result word, cause, path and the time it ended. A failed
        entry names the stored part, so a recording whose raw is still sound waits for that store on the SAME
        one deadline (never a second wait); one whose raw the store itself made unsound is reported at once,
        with that store cause as the reason."""
        if problem:
            # The entry names the stored part, so the raw is confirmed stored and closed first -- on this
            # recording's ONE deadline (set once at its end, never renewed by progress), never a second wait.
            # A store that is itself the failure is not waited on again: rec.problem says the raw is not
            # sound (record.py), the disk that refused the data has already said what is stored, and such a
            # recording is failed at once (the backlog limit, a write/close error).
            unsound = bool(rec.problem)
            rec.problem = rec.problem or problem
            if not unsound:
                stored = rec.wait_stored(deadline)
                if stored == 'timeout':
                    problem += ('; the disk had not stored and closed the file within the %g s limit'
                                % self._store_s)
                elif stored != 'ok' and stored not in problem:
                    problem += '; %s' % stored      # the store's own first error, beside the first cause
            self._report(rec, 'failed', str(rec.path), problem, at)
            return
        stored = rec.wait_stored(deadline)
        if stored != 'ok':
            if stored == 'timeout':
                rec.problem = ('the disk did not store and close the file within the %g s limit after the stop'
                               % self._store_s)
            else:
                rec.problem = rec.problem or stored
            self._report(rec, 'failed', str(rec.path), rec.problem, at)
            return
        try:
            result, path, detail = rec.finish(self.ffmpeg, fps)
        except Exception as error:  # noqa: BLE001 - e.g. checking the fresh MP4 faulted half way: never 'saved',
            result = 'failed'       # nothing verified; whatever exists (the raw, the unchecked MP4) is kept
            path, detail = str(rec.path), 'checking the result failed: %s; the raw H.264 file is kept' % error
        if result == 'saved' and getattr(rec, 'loss', ''):
            result = 'incomplete'   # the MP4 package's finish names the file ".incomplete"; reported either way
        self._report(rec, result, path, detail, at)

    def _report(self, rec, result, path, detail, at):
        """One recording's result, remembered for the run and shown: a failure or an incomplete recording stays
        the status until the next run dismisses it, never hidden by a later message or success. A failed one
        also carries the time its recording ended (`at`, the wall-clock time of the boundary that ended it),
        in the detail text every surface already shows: a field of its own would be a new status schema
        (gl_receive.py's `recordings` line and ReceiveStream.swift's RecordingOutcome both read
        result/file/detail only)."""
        with self._lock:
            if result == 'empty':
                self.record_file = '' if self.record_file == str(rec.path) else self.record_file
                return
            if result == 'failed':
                ended = 'the recording ended at %s' % at.strftime('%Y-%m-%d %H:%M:%S')
                detail = '%s (%s)' % (detail, ended) if detail else ended
            self._recordings.append({'result': result, 'file': path, 'detail': detail})
            self.record_file = path
            if result == 'saved':
                self._notice = (_key('saved'), detail, self._clock())
                return
            said = '%s File: %s' % (detail, path) if detail else 'File: %s' % path
            if result == 'incomplete':
                self._pinned = (_key('record_incomplete'), said)
            else:
                self._pinned = (_key('record_failed'), said)

    # -- state --------------------------------------------------------------------------------------------
    def _set(self, phase):
        with self._lock:
            if self.phase not in ('stopping', 'error') or phase == 'error':
                self.phase = phase

    def _fail(self, why, key=None):
        """The FIRST cause is the one this session reports: an error met on the way out -- the source's
        close() raising in the pump's `finally` after the fatal read that already ended the session --
        reaches this too, and stays visible as a secondary cause instead of replacing the first one."""
        with self._lock:
            if not self._error:
                self._error = why
                self._error_key = _key(key) if key else ''
            elif why and why not in self._error:
                self._error += '; then: %s' % why
            self.phase = 'error'

    def _fail_error(self, error):
        """Latch one caught exception as the reason (_fail above keeps the first). Both of _run's handlers go
        through this so an error latched early -- the fatal read, before the pump's teardown -- and the same
        error reaching the outer handler again dedupe to the one cause."""
        if getattr(error, 'key', None):
            self._fail(str(error), error.key)
        else:
            self._fail('%s: %s' % (type(error).__name__, error))

    def _boundary_problem(self):
        """Under self._lock: the session's own fatal failure as the problem of a Record interval still open at
        ANY of its boundaries (Record off, Stop, the source ending) -- a source that ends fatally on its own
        while the recording runs must not seal its open interval as a plain Saved; its first cause becomes the
        interval's, the raw is kept and never converted. The Screen Cast DONE that ends the stream while the
        recording is active is such a fatal end ("the source ends by itself mid-recording"), not a clean
        finish; a failure that lands after the interval was sealed finds no open recording and changes
        nothing. '' while the session did not fail."""
        if self.phase != 'error':
            return ''
        return self._error or 'the source failed'

    def _rate(self):
        if self.pictures < 2 or self.seconds < 0.5:
            return None
        return (self.pictures - 1) / self.seconds

    def _message(self, phase, now):
        if phase == 'error':
            return self._error_key or _key('error'), self._error
        if self._pinned is not None:    # a recording's failure/refusal/incomplete stays visible
            return self._pinned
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
                    'recordings': [dict(r) for r in self._recordings],      # every outcome of this run
                    'stats': self._stats(now)}
