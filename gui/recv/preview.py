"""The live picture for the window: ffmpeg decodes the received H.264 to MJPEG, the UI server serves it.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

One ffmpeg reads the Annex-B units on stdin and writes `-f mpjpeg` (JPEG pictures, at most 1280 wide) on stdout.
A reader thread keeps only the newest picture in a FrameHub; every viewer of `/recv/live.mjpg?k=<token>` (gui/host.py)
gets its own multipart stream of the newest pictures, so several viewers, a slow viewer or a reconnect never touch
ffmpeg or the receiver. The receiver never waits for ffmpeg: units go through a bounded queue and are dropped
(and counted) when ffmpeg is behind, like tools/goggles-recv/stream_sink.py.
"""
import os
import queue
import subprocess
import threading

#: Units waiting for ffmpeg before new ones are left out of the preview (about two seconds at 60 a second).
QUEUE_UNITS = 120

#: The widest preview picture; a smaller picture keeps its size.
MAX_WIDTH = 1280

#: How many times a preview ffmpeg that stopped is started again in one session.
RESTARTS = 3

#: The multipart boundary of /recv/live.mjpg.
BOUNDARY = 'gglframe'


def find_ffmpeg():
    """The ffmpeg the installed program uses (bridge_goggles2.find_ffmpeg: the bundled one, SHRAMKO_FFMPEG, PATH)."""
    try:
        import shramko_goggles_link  # noqa: F401 - puts orchestrator/ on sys.path, as gui/stream.py does
        from bridge_goggles2 import find_ffmpeg as found
    except Exception:  # noqa: BLE001 - no launcher: the environment only
        path = os.environ.get('SHRAMKO_FFMPEG', '')
        return path if path and os.path.isfile(path) else None
    return found()


def preview_command(ffmpeg, width=MAX_WIDTH):
    """Annex-B on stdin -> MJPEG multipart on stdout, every decoded picture, as soon as it is decoded.

    '-flags2 +showall': measured 18.12.2026 (DJI Goggles 3, firmware 01.00.16.00), a session that joins DJI's encoder
    while it already runs gets no IDR, only SPS/PPS about every 10 frames and non-IDR slices. Without the flag this
    command gave 0 pictures from 654 units of such a stream, with it 487. A session that starts the encoder gets an IDR first and is not changed by the flag."""
    return [ffmpeg, '-hide_banner', '-loglevel', 'fatal', '-nostdin',
            '-probesize', '32', '-analyzeduration', '0', '-flags', 'low_delay', '-flags2', '+showall',
            '-thread_type', 'slice',
            '-use_wallclock_as_timestamps', '1',
            '-f', 'h264', '-i', 'pipe:0',
            '-map', '0:v:0', '-an', '-fps_mode', 'passthrough',
            '-vf', "scale='min(%d,iw)':-2" % width,
            '-c:v', 'mjpeg', '-q:v', '5', '-f', 'mpjpeg', 'pipe:1']


class FrameHub:
    """The newest JPEG picture and the viewers waiting for the next one."""

    def __init__(self):
        self._cond = threading.Condition()
        self._jpeg = None
        self._seq = 0
        self._closed = False
        self.frames = 0

    def put(self, jpeg):
        with self._cond:
            self._jpeg, self._seq = jpeg, self._seq + 1
            self.frames += 1
            self._cond.notify_all()

    def close(self):
        with self._cond:
            self._closed = True
            self._cond.notify_all()

    @property
    def closed(self):
        return self._closed

    def stream(self, wait_s=1.0):
        """The pictures for one viewer: the newest one each time, until the hub closes (a slow viewer skips)."""
        seen = 0
        while True:
            with self._cond:
                self._cond.wait_for(lambda: self._closed or self._seq != seen, wait_s)
                if self._closed:
                    return
                if self._seq == seen:
                    continue
                seen, jpeg = self._seq, self._jpeg
            yield jpeg


def read_mpjpeg(stream, put):
    """Give each JPEG of ffmpeg's mpjpeg output to `put` until the stream ends."""
    while True:
        line = stream.readline()
        if not line:
            return
        if not line.startswith(b'--'):
            continue
        length = None
        while True:
            header = stream.readline()
            if not header:
                return
            header = header.strip()
            if not header:
                break
            name, _, value = header.partition(b':')
            if name.strip().lower() == b'content-length':
                try:
                    length = int(value.strip())
                except ValueError:
                    length = None
        if not length or length < 0:
            continue
        data = stream.read(length)
        if len(data) < length:
            return
        put(data)


class Preview:
    """One ffmpeg at a time turning units into JPEG pictures for the FrameHub; started again if it stops."""

    def __init__(self, ffmpeg, hub=None, popen=subprocess.Popen, queue_units=QUEUE_UNITS, restarts=RESTARTS):
        self.ffmpeg = ffmpeg
        self.hub = hub if hub is not None else FrameHub()
        self._popen = popen
        self._queue_units = queue_units
        self._restarts_left = restarts
        self.dropped = 0            # units left out because ffmpeg was behind
        self.failed = ''            # why there is no preview any more ('' while it works)
        self._proc = None
        self._queue = None
        self._start()

    def _start(self):
        self._queue = queue.Queue(self._queue_units)
        self._proc = self._popen(preview_command(self.ffmpeg), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL)
        proc, q = self._proc, self._queue
        threading.Thread(target=self._feed, args=(proc, q), name='recv-preview-feed', daemon=True).start()
        threading.Thread(target=self._read, args=(proc,), name='recv-preview-read', daemon=True).start()

    def write(self, unit):
        """Hand one unit to ffmpeg without waiting; a stopped ffmpeg is started again (RESTARTS times)."""
        if self.failed:
            return False
        if self._proc.poll() is not None:
            if self._restarts_left <= 0:
                self.failed = 'ffmpeg stopped with exit code %s' % self._proc.returncode
                return False
            self._restarts_left -= 1
            try:
                self._start()
            except OSError as error:
                self.failed = 'ffmpeg could not start again (%s)' % error
                return False
        try:
            self._queue.put_nowait(unit)
        except queue.Full:
            self.dropped += 1
            return False
        return True

    @staticmethod
    def _feed(proc, q):
        pipe = proc.stdin
        while True:
            unit = q.get()
            if unit is None:
                break
            try:
                pipe.write(unit)
                pipe.flush()
            except (OSError, ValueError):
                break
        try:
            pipe.close()
        except OSError:
            pass

    def _read(self, proc):
        try:
            read_mpjpeg(proc.stdout, self.hub.put)
        except (OSError, ValueError):
            pass

    def close(self, wait=3.0):
        """End ffmpeg and wake every viewer (their streams end)."""
        proc, q = self._proc, self._queue
        if q is not None:
            try:
                q.put_nowait(None)
            except queue.Full:
                pass
        if proc is not None:
            try:
                proc.wait(wait)
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    proc.wait(wait)
                except subprocess.TimeoutExpired:
                    pass
        self.hub.close()


def serve_mjpeg(handler, frames):
    """Write `frames` (JPEG bytes) to an http.server handler as multipart/x-mixed-replace until they end or the
    viewer goes away. The connection closes afterwards."""
    handler.close_connection = True
    handler.send_response(200)
    handler.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=' + BOUNDARY)
    handler.send_header('Cache-Control', 'no-store')
    handler.send_header('X-Content-Type-Options', 'nosniff')
    handler.send_header('Connection', 'close')
    handler.end_headers()
    if handler.command == 'HEAD':
        frames.close()
        return
    head = b'--' + BOUNDARY.encode('ascii') + b'\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n'
    try:
        for jpeg in frames:
            handler.wfile.write(head % len(jpeg) + jpeg + b'\r\n')
            handler.wfile.flush()
    except (OSError, ValueError):
        pass
    finally:
        frames.close()
