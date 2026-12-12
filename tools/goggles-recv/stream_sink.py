"""Share the goggles' liveview on the local network as it arrives, with no re-encode.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

``recv.py`` hands every video unit it receives to this sink as well as to the file.
The sink pipes the H.264 Annex-B units, byte for byte, into ffmpeg, which copies them
into MPEG-TS (``-c copy``) and sends them to a URL: a player on this PC, OBS, or another
device on the same network can then watch the picture.

Timing: each picture keeps the time it arrived from the goggles
(``-use_wallclock_as_timestamps``). The picture rate is not known when the first unit
arrives, and a fixed rate would let the player drift every time a unit is left out or
the stream stalls; the arrival time keeps those gaps where they really were.

The receive loop never waits on the network: units go through a bounded queue to a
thread that feeds ffmpeg. If ffmpeg falls behind, new units are left out of the stream
(and counted); the file is not affected.
"""
import os
import queue
import shutil
import subprocess
import threading

#: The formats this sink can send. RTSP or SRT can come later.
FORMATS = ('mpegts',)

#: How each format is named for people.
FORMAT_NAMES = {'mpegts': 'MPEG-TS'}

#: Units waiting for ffmpeg before new ones are left out of the stream (about two
#: seconds at 60 pictures a second).
QUEUE_UNITS = 120

#: Seven 188-byte MPEG-TS packets per datagram, so a lost datagram never splits one.
UDP_PACKET_SIZE = 1316


def find_ffmpeg():
    """ffmpeg from SHRAMKO_FFMPEG or the PATH, or None."""
    return os.environ.get('SHRAMKO_FFMPEG') or shutil.which('ffmpeg')


def stream_url(url):
    """The URL given to ffmpeg: a udp:// one gets whole MPEG-TS packets per datagram."""
    if url.startswith('-'):
        raise ValueError('a stream URL cannot start with "-": %s' % url)
    if url.startswith('udp://') and 'pkt_size=' not in url:
        url += ('&' if '?' in url else '?') + 'pkt_size=%d' % UDP_PACKET_SIZE
    return url


def ffmpeg_command(ffmpeg, url, fmt='mpegts'):
    """The ffmpeg command line that copies Annex-B from its stdin to `url`."""
    if fmt not in FORMATS:
        raise ValueError('unknown stream format %r (known: %s)' % (fmt, ', '.join(FORMATS)))
    return [ffmpeg, '-hide_banner', '-loglevel', 'error',
            # Start with the first picture instead of probing a second of video first.
            # Not -fflags nobuffer: with it ffmpeg leaves out the first pictures.
            '-probesize', '32', '-analyzeduration', '0',
            '-use_wallclock_as_timestamps', '1',
            '-f', 'h264', '-i', 'pipe:0',
            '-map', '0:v:0', '-c', 'copy',
            '-f', fmt, stream_url(url)]


class StreamSink:
    """One ffmpeg process that sends the units it is given to `url`, copied as they are."""

    def __init__(self, url, fmt='mpegts', ffmpeg=None, popen=subprocess.Popen,
                 queue_units=QUEUE_UNITS):
        ffmpeg = ffmpeg or find_ffmpeg()
        if not ffmpeg:
            raise OSError('ffmpeg was not found; install it or set SHRAMKO_FFMPEG to its path')
        command = ffmpeg_command(ffmpeg, url, fmt)
        self.url = url
        self.format = fmt
        self.units = self.bytes = 0
        self.dropped = 0        # units left out because ffmpeg was behind
        self._error = None
        self._queue = queue.Queue(queue_units)
        self._process = popen(command, stdin=subprocess.PIPE)
        self._thread = threading.Thread(target=self._feed, name='stream-sink', daemon=True)
        self._thread.start()

    def write(self, unit, now):
        """Hand one unit to ffmpeg without waiting.

        Raises OSError once ffmpeg has stopped; the caller then stops using this sink.
        """
        if self._error is None and self._process.poll() is not None:
            self._error = 'ffmpeg stopped with exit code %s' % self._process.returncode
        if self._error is not None:
            raise OSError(self._error)
        try:
            self._queue.put_nowait(unit)
        except queue.Full:
            self.dropped += 1
            return
        self.units += 1
        self.bytes += len(unit)

    def _feed(self):
        pipe = self._process.stdin
        while True:
            unit = self._queue.get()
            if unit is None:
                break
            try:
                pipe.write(unit)
                pipe.flush()
            except (OSError, ValueError) as error:
                self._error = 'ffmpeg does not take the picture any more (%s)' % error
                break
        try:
            pipe.close()
        except OSError:
            pass

    def close(self, wait=5.0):
        """Let ffmpeg send what it has, then end it."""
        if self._thread.is_alive():
            try:
                self._queue.put(None, timeout=wait)
            except queue.Full:
                pass
            self._thread.join(wait)
        try:
            self._process.wait(wait)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait()
