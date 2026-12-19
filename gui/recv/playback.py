"""Album playback on the PC: the goggles' own log names the file that plays and where; the PC plays a copy of it.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

Measured 18.12.2026 (DJI Goggles 3, firmware 01.00.16.00): full-screen playback in the goggles' Album switches DJI's
media service to workMode 8, and that stops the display capture itself ("Workmode stop liveview lcdc", "Workmode stop
wifi share pipe"); DJI refuses to start the share again in that mode, and tinkerglass' Screen Cast reads the same
capture. So while a file plays there is no source of the goggles' screen. Instead, while the tab receives in service
mode (AdbLiveSource), PlaybackWatcher reads the goggles' log (`adb exec-out logcat -v time -T 1`, never `logcat -c`),
copies the file that plays once into the program's cache (`adb pull`, the path as one argv element) and plays the copy
with ffmpeg at the goggles' position into the session's FrameHub. Nothing runs on the goggles, nothing is written there.

Log lines used (tests/fixtures/recv_playback_*.txt are excerpts of real captures):
  start     trace: "[player]to play file", "/mnt/media_rw/sdcard0/DCIM/100MEDIA/DJI_0294.MOV"
  position  gs_player: msg:MEDIA_NOTIFY_TIME, cur time:18529 ms, Fps: 60 fps    (about every 11 ms)
  end       gs_player: msg:MEDIA_PLAYBACK_COMPLETE / "[player] play to the end of file, wait to replay or exit"
  exit      "[player] WorkMode changed to ", 1 (any mode but 8) / "[player]Player page is destroyed"
OmxPlayerCore's "onEos ... Player EOS notify" is not used: it comes at the exit from the player too. No pause or seek
line was seen: a position that does not advance for PAUSE_S is a pause, a jump of more than SEEK_S from the expected
position is a seek. The path in the log is untrusted data: safe_path() accepts only a plain .MOV/.MP4 name under
/mnt/media_rw/sdcard0/, anything else is "file not shown".
"""
import hashlib
import io
import os
import queue
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from gui.recv.preview import MAX_WIDTH, read_mpjpeg

#: The goggles' log from now on (-T 1: the newest line, then what comes). The log is never cleared.
LOGCAT = 'logcat -v time -T 1'
#: DJI's media workMode of the Album player (any other mode in "[player] WorkMode changed to" is the exit).
PLAYER_MODE = 8
#: The position stands still this long: the goggles paused.
PAUSE_S = 0.4
#: The position differs this much from where it should be: the person moved it (a seek).
SEEK_S = 1.0
#: The PC's picture is this far from the goggles' position: ffmpeg starts again at the right place.
DRIFT_S = 0.5
#: The cache of copied files (least recently used out first).
CACHE_LIMIT = 8 * 1024 ** 3
MAX_PATH = 200
ROOT = '/mnt/media_rw/sdcard0/'
#: How often the state is looked at when no log line comes.
TICK_S = 0.1
#: A player that ended by itself is not started again sooner than this (the end of the file is not a loop).
RESTART_GAP_S = 1.0
#: A file whose ffmpeg ends this many times without a picture is not shown.
MAX_FAILED_STARTS = 5
NO_WINDOW = 0x08000000 if sys.platform == 'win32' else 0

#: The window's message keys (gui/ui/i18n): the file is shown ({name}); the copy runs ({pct}).
SHOWING = 'shell.rx_msg_playback'
COPYING = 'shell.rx_msg_playback_copy'
NOT_SHOWN = 'file not shown'

_SAFE = re.compile(r'/mnt/media_rw/sdcard0/[A-Za-z0-9_ ./()+\-]+')
_PLAY = re.compile(r'"\[player\]to play file", "(.*)"\s*$')
_TIME = re.compile(r'gs_player: msg:MEDIA_NOTIFY_TIME, cur time:(\d{1,10}) ms')
_END = re.compile(r'gs_player: msg:MEDIA_PLAYBACK_COMPLETE|"\[player\] play to the end of file')
_MODE = re.compile(r'"\[player\] WorkMode changed to ", (\d+)')
_GONE = '"[player]Player page is destroyed"'
_CACHE_NAME = re.compile(r'[0-9a-f]{40}\.(mov|mp4|part)')


# -- the log ----------------------------------------------------------------------------------------------------------
def safe_path(path):
    """`path` when it is a plain .MOV/.MP4 file under /mnt/media_rw/sdcard0/ (letters, digits, `_ ./()+-`, at most
    MAX_PATH long, no `..`, no `//`), else None. Only such a path reaches adb, and never through a shell unquoted."""
    if not isinstance(path, str) or len(path) > MAX_PATH or not _SAFE.fullmatch(path):
        return None
    if '..' in path or '//' in path or not path.lower().endswith(('.mov', '.mp4')):
        return None
    return path


def parse_line(line):
    """One logcat line -> ('play', raw path) | ('time', ms) | ('end', None) | ('exit', None) | None."""
    if isinstance(line, bytes):
        line = line.decode('utf-8', 'replace')
    line = line.rstrip('\r\n')
    m = _TIME.search(line)
    if m:
        return 'time', int(m.group(1))
    m = _PLAY.search(line)
    if m:
        return 'play', m.group(1)
    if _END.search(line):
        return 'end', None
    m = _MODE.search(line)
    if m:
        return ('exit', None) if int(m.group(1)) != PLAYER_MODE else None
    if _GONE in line:
        return 'exit', None
    return None


class Tracker:
    """What the goggles' player does: idle -> loading -> playing / paused / ended -> idle (exit).

    `pos` is the last position the log gave (seconds), `at` the clock time it last moved; `seeks` counts the jumps,
    so the player can tell that it must start again. `refused` is True after a start whose path was not accepted."""

    def __init__(self, pause_s=PAUSE_S, seek_s=SEEK_S):
        self.pause_s, self.seek_s = pause_s, seek_s
        self.state = 'idle'
        self.path = ''
        self.refused = False
        self.pos = 0.0
        self.at = None
        self.seeks = 0

    def position(self, now):
        """Where the goggles are now (seconds into the file)."""
        if self.state == 'playing' and self.at is not None:
            return self.pos + max(0.0, now - self.at)
        return self.pos

    def tick(self, now):
        if self.state == 'playing' and self.at is not None and now - self.at > self.pause_s:
            self.state = 'paused'

    def feed(self, event, now):
        kind, value = event
        if kind == 'play':
            path = safe_path(value)
            if path is None:
                self.state, self.path, self.refused = 'idle', '', True
            else:
                self.state, self.path, self.refused = 'loading', path, False
                self.pos, self.at = 0.0, now
            return
        if kind == 'exit':
            self.state, self.path, self.refused = 'idle', '', False
            return
        if not self.path:
            return                      # a file this watcher did not see start (or one not accepted)
        if kind == 'end':
            self.state = 'ended'
            return
        if kind != 'time':
            return
        self.tick(now)
        pos = value / 1000.0
        if self.state == 'playing':
            if abs(pos - self.position(now)) > self.seek_s:
                self.seeks += 1
            if pos != self.pos:
                self.pos, self.at = pos, now
            return
        if self.state in ('paused', 'ended') and pos == self.pos:
            return                      # the same position again: still standing
        if self.state == 'ended' and abs(pos - self.pos) <= self.seek_s:
            return
        if self.state != 'loading' and abs(pos - self.pos) > self.seek_s:
            self.seeks += 1
        self.state, self.pos, self.at = 'playing', pos, now


# -- the copy ---------------------------------------------------------------------------------------------------------
def cache_dir(env=None):
    """The program's data folder (= gui/community.data_dir, orchestrator/feedback.base_dir) / playback-cache."""
    env = os.environ if env is None else env
    return Path(env.get('LOCALAPPDATA') or Path.home()) / 'ShramkoGogglesLink' / 'playback-cache'


def cache_name(path, size, mtime):
    """The local name of a copy: a hash of path, size and time (never the goggles' name), and the file's type."""
    key = hashlib.sha256(('%s\n%d\n%d' % (path, size, mtime)).encode('utf-8')).hexdigest()[:40]
    return key + ('.mp4' if path.lower().endswith('.mp4') else '.mov')


def shell_quote(path):
    """A safe path in single quotes for the one shell command (safe_path allows no quote at all)."""
    if safe_path(path) is None:
        raise ValueError('the path is not accepted')
    return "'" + path + "'"


def remote_stat(goggles, path):
    """(size in bytes, modification time) of the file on the goggles."""
    out = goggles.shell("stat -c '%%s %%Y' %s" % shell_quote(path)) or ''
    for line in str(out).splitlines():
        words = line.split()
        if len(words) == 2 and words[0].isdigit() and words[1].isdigit():
            return int(words[0]), int(words[1])
    raise OSError('the goggles did not give the size of the file')


def pull_argv(goggles, remote, local):
    """`adb pull <remote> <local>` to the goggles of `goggles` (gui/recv/source.py ServiceGoggles keeps the launcher's
    deploy_goggles3.Adb, pinned to these goggles, as `_adb`). The path is one argv element: no shell on either side."""
    if safe_path(remote) is None:
        raise ValueError('the path is not accepted')
    adb = getattr(goggles, '_adb', None)
    if adb is None:
        raise OSError('no adb link to the goggles')
    return [adb.adb] + list(adb._target()) + ['pull', remote, str(local)]


def _report(progress, local, size):
    if progress is None:
        return
    try:
        have = os.path.getsize(local)
    except OSError:
        have = 0
    progress(min(99, have * 100 // size) if size else 99)


def adb_pull(goggles, remote, local, size, progress=None, cancel=None, popen=subprocess.Popen, poll_s=0.1):
    """Copy the file with adb pull; `progress(pct)` from the size of the local file while it grows."""
    argv = pull_argv(goggles, remote, local)
    proc = popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                 env=getattr(goggles, '_env', None), creationflags=getattr(goggles, '_flags', 0) or 0)
    try:
        while proc.poll() is None:
            if cancel is not None and cancel.wait(poll_s):
                raise OSError('the copy was stopped')
            if cancel is None:
                time.sleep(poll_s)
            _report(progress, local, size)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(5)
    if proc.returncode:
        raise OSError('adb pull ended with exit code %s' % proc.returncode)


def prune(folder, limit, keep=()):
    """Delete the least recently used copies in `folder` (only names this module makes) until they fit `limit`."""
    folder = Path(folder)
    keep = {Path(k) for k in keep}
    entries = []
    try:
        children = list(folder.iterdir())
    except OSError:
        return
    for p in children:
        if not _CACHE_NAME.fullmatch(p.name) or p.is_symlink() or not p.is_file():
            continue
        st = p.stat()
        entries.append((st.st_mtime, st.st_size, p))
    total = sum(e[1] for e in entries)
    for _mtime, size, p in sorted(entries, key=lambda e: e[0]):
        if total <= limit:
            break
        if p in keep:
            continue
        try:
            p.unlink()
            total -= size
        except OSError:
            pass


def fetch(goggles, path, folder, limit=CACHE_LIMIT, progress=None, cancel=None, pull=None):
    """The local copy of the goggles' file `path` in `folder` (copied once; a copy already there is reused)."""
    if safe_path(path) is None:
        raise ValueError('the path is not accepted')
    size, mtime = remote_stat(goggles, path)
    if size > limit:
        raise OSError('the file (%d MB) is larger than the cache (%d MB)' % (size >> 20, limit >> 20))
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    local = folder / cache_name(path, size, mtime)
    if local.is_file() and local.stat().st_size == size:
        os.utime(local)                 # used now: the newest for the LRU
        if progress is not None:
            progress(100)
        return local
    part = local.with_suffix('.part')
    prune(folder, limit - size)
    try:
        (pull or adb_pull)(goggles, path, part, size, progress, cancel)
        got = part.stat().st_size
        if got != size:
            raise OSError('the copy has %d of %d bytes' % (got, size))
        os.replace(part, local)
    except BaseException:
        try:
            part.unlink()
        except OSError:
            pass
        raise
    prune(folder, limit, keep=(local,))
    if progress is not None:
        progress(100)
    return local


# -- the picture ------------------------------------------------------------------------------------------------------
def playback_command(ffmpeg, file, start_s, width=MAX_WIDTH):
    """The copy from `start_s` at its own speed, no sound, as MJPEG multipart (the live preview's size and quality).

    Measured 18.12.2026 (ffmpeg 7, a 60 fps test file, -ss 8 of 12 s): first picture after 0.07 s, 240 pictures in
    3.5 s; ffmpeg reads the first half second at once (its -readrate_initial_burst), so right after a start the PC can
    be up to 0.5 s ahead of the goggles."""
    return [ffmpeg, '-hide_banner', '-loglevel', 'fatal', '-nostdin',
            '-ss', '%.3f' % max(0.0, start_s), '-re', '-i', str(file),
            '-map', '0:v:0', '-an', '-fps_mode', 'passthrough',
            '-vf', "scale='min(%d,iw)':-2" % width,
            '-c:v', 'mjpeg', '-q:v', '5', '-f', 'mpjpeg', 'pipe:1']


class Player:
    """One ffmpeg of this watcher playing the copy into the FrameHub; stop() kills only this child."""

    def __init__(self, ffmpeg, file, start_s, hub, popen=subprocess.Popen, clock=time.monotonic, seeks=0):
        self.start_s, self.seeks = start_s, seeks
        self._hub, self._clock = hub, clock
        self.started_at = clock()
        self.first_at = None
        self.frames = 0
        self._stopped = False
        self.proc = popen(playback_command(ffmpeg, file, start_s), stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
        self._thread = threading.Thread(target=self._read, name='recv-playback-read', daemon=True)
        self._thread.start()

    def _read(self):
        try:
            read_mpjpeg(self.proc.stdout, self._put)
        except (OSError, ValueError):
            pass

    def _put(self, jpeg):
        if self._stopped:
            return
        if self.first_at is None:
            self.first_at = self._clock()
        self.frames += 1
        self._hub.put(jpeg)

    def alive(self):
        return self.proc.poll() is None

    def position(self, now):
        return self.start_s + (now - self.first_at) if self.first_at is not None else self.start_s

    def stop(self):
        """Kill this ffmpeg; the last picture stays in the hub."""
        self._stopped = True
        try:
            if self.proc.poll() is None:
                self.proc.kill()
            self.proc.wait(3)
        except Exception:  # noqa: BLE001 - already gone
            pass
        self._thread.join(1.0)
        try:
            self.proc.stdout.close()
        except Exception:  # noqa: BLE001
            pass


# -- the watcher ------------------------------------------------------------------------------------------------------
def _read_lines(pipe, lines):
    if isinstance(pipe, io.RawIOBase):
        pipe = io.BufferedReader(pipe)  # ServiceGoggles.exec_out gives an unbuffered pipe
    try:
        while True:
            line = pipe.readline()
            if not line:
                break
            lines.put(line)
    except (OSError, ValueError):
        pass
    finally:
        lines.put(None)


def _end_process(proc):
    try:
        if proc.poll() is None:
            proc.terminate()
        proc.wait(3)
    except Exception:  # noqa: BLE001 - it does not end: kill
        try:
            proc.kill()
        except Exception:  # noqa: BLE001
            pass


class PlaybackWatcher:
    """Follows the goggles' Album player through their log and shows the same file in the session's FrameHub.

    `goggles()` gives the current ServiceGoggles (or None: asked again every `retry_s`). view() is what the tab shows:
    None while nothing plays, else {'active': picture of the file shown, 'message': key or '', 'vars', 'detail'}."""

    def __init__(self, goggles, ffmpeg, hub, folder=None, limit=CACHE_LIMIT, clock=time.monotonic,
                 popen=subprocess.Popen, pull=None, retry_s=2.0, tick_s=TICK_S):
        self._goggles = goggles
        self.ffmpeg, self.hub = ffmpeg, hub
        self.folder = Path(folder) if folder else cache_dir()
        self.limit = limit
        self._clock, self._popen, self._pull = clock, popen, pull
        self._retry_s, self._tick_s = retry_s, tick_s
        self.tracker = Tracker()
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread = None
        self._log = None                # the logcat process
        self._player = None
        self._file = None               # (goggles path, local copy) ready to play
        self._copy = None               # (goggles path, thread, cancel event) while a copy runs
        self._pct = 0
        self._failed = None             # (goggles path, why it is not shown)
        self._failed_starts = 0

    # -- control --------------------------------------------------------------------------------------------------
    def start(self):
        self._thread = threading.Thread(target=self._run, name='recv-playback', daemon=True)
        self._thread.start()

    def stop(self, wait=5.0):
        self._stop.set()
        log = self._log
        if log is not None:
            _end_process(log)
        if self._thread is not None:
            self._thread.join(wait)
        with self._lock:
            self._stop_player()
            copy = self._cancel_copy()
        if copy is not None:
            copy.join(wait)

    def handle(self, line, now=None):
        """One log line ('' when none came): the tracker learns it, then the picture follows."""
        now = self._clock() if now is None else now
        event = parse_line(line) if line else None
        with self._lock:
            if event is not None:
                if event[0] == 'play' or (event[0] == 'exit' and self.tracker.path):
                    self._file, self._failed, self._failed_starts = None, None, 0
                self.tracker.feed(event, now)
            self.tracker.tick(now)
            self._reconcile(now)

    def view(self):
        with self._lock:
            t = self.tracker
            if t.refused:
                return {'active': False, 'message': '', 'vars': {},
                        'detail': NOT_SHOWN + ': the goggles named a path outside their card'}
            if not t.path:
                return None
            name = t.path.rsplit('/', 1)[-1]
            if self._failed is not None and self._failed[0] == t.path:
                return {'active': False, 'message': '', 'vars': {},
                        'detail': '%s (%s): %s' % (NOT_SHOWN, name, self._failed[1])}
            if self._file is None or self._file[0] != t.path:
                return {'active': False, 'message': COPYING, 'vars': {'pct': int(self._pct)}, 'detail': ''}
            return {'active': True, 'message': SHOWING, 'vars': {'name': name}, 'detail': ''}

    # -- the thread -----------------------------------------------------------------------------------------------
    def _run(self):
        try:
            while not self._stop.is_set():
                proc = None
                goggles = self._goggles()
                if goggles is not None:
                    try:
                        proc = goggles.exec_out(LOGCAT)
                    except Exception:  # noqa: BLE001 - adb did not start: asked again
                        proc = None
                if proc is None:
                    self._stop.wait(self._retry_s)
                    continue
                self._log = proc
                lines = queue.Queue()
                reader = threading.Thread(target=_read_lines, args=(proc.stdout, lines), name='recv-playback-log',
                                          daemon=True)
                reader.start()
                try:
                    while not self._stop.is_set():
                        try:
                            line = lines.get(timeout=self._tick_s)
                        except queue.Empty:
                            line = b''
                        if line is None:
                            break
                        self.handle(line)
                finally:
                    self._log = None
                    _end_process(proc)
                    reader.join(1.0)
                    self.handle(b'"[player]Player page is destroyed"')     # no log: no file shown
                self._stop.wait(self._retry_s)
        finally:
            with self._lock:
                self._stop_player()
                self._cancel_copy()

    # -- the picture follows the tracker (under self._lock) -------------------------------------------------------
    def _reconcile(self, now):
        t = self.tracker
        if not t.path:
            self._stop_player()
            self._cancel_copy()
            return
        if self._file is None or self._file[0] != t.path:
            self._stop_player()
            if self._failed is None and (self._copy is None or self._copy[0] != t.path):
                self._begin_copy(t.path)
            return
        if self._failed is not None:
            self._stop_player()
        elif t.state == 'playing':
            self._play(now)
        elif t.state in ('paused', 'ended'):
            self._stop_player()         # the last picture stays

    def _play(self, now):
        t = self.tracker
        want = t.position(now)
        p = self._player
        if p is not None and p.seeks == t.seeks:
            if p.alive():
                if p.first_at is None or now - p.first_at < RESTART_GAP_S or abs(p.position(now) - want) <= DRIFT_S:
                    return
            else:
                if now - p.started_at < RESTART_GAP_S:
                    return              # it ended by itself a moment ago (the end of the file): not in a loop
                if p.frames == 0:
                    self._failed_starts += 1
                    if self._failed_starts >= MAX_FAILED_STARTS:
                        self._stop_player()
                        self._failed = (t.path, 'ffmpeg gave no picture of the copy')
                        return
        self._stop_player()
        try:
            self._player = Player(self.ffmpeg, self._file[1], want, self.hub, self._popen, self._clock, t.seeks)
        except OSError as error:
            self._failed = (t.path, 'ffmpeg could not start (%s)' % error)

    def _stop_player(self):
        p, self._player = self._player, None
        if p is not None:
            p.stop()

    def _begin_copy(self, path):
        self._cancel_copy()
        goggles = self._goggles()
        if goggles is None:
            self._failed = (path, 'no adb link to the goggles')
            return
        cancel = threading.Event()
        th = threading.Thread(target=self._fetch, args=(goggles, path, cancel), name='recv-playback-copy', daemon=True)
        self._copy, self._pct = (path, th, cancel), 0
        th.start()

    def _cancel_copy(self):
        copy, self._copy = self._copy, None
        if copy is None:
            return None
        copy[2].set()
        return copy[1]

    def _fetch(self, goggles, path, cancel):
        def progress(pct):
            with self._lock:
                if self._copy is not None and self._copy[2] is cancel:
                    self._pct = pct
        try:
            local = fetch(goggles, path, self.folder, self.limit, progress, cancel, self._pull)
        except Exception as error:  # noqa: BLE001 - the tab says why the file is not shown
            with self._lock:
                if self._copy is not None and self._copy[2] is cancel:
                    self._copy, self._failed = None, (path, str(error) or type(error).__name__)
            return
        with self._lock:
            if self._copy is not None and self._copy[2] is cancel:
                self._copy, self._file = None, (path, local)
                self._reconcile(self._clock())


def for_source(source, ffmpeg, hub):
    """ReceiveSession's playback watcher for an AdbLiveSource: its goggles are the ServiceGoggles its last ready()
    found (AdbLiveSource._adb, gui/recv/source.py), so a cable put back in is followed too."""
    return PlaybackWatcher(lambda: getattr(source, '_adb', None), ffmpeg, hub)
