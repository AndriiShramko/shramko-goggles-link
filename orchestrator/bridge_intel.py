"""Intel Quick Sync on the Goggles 2 / Integra path (lane 187-small, item 6): the encoder's arguments, the delay test and the
rule that decides between it and the processor. bridge_goggles2.py asks here only when no NVIDIA and no AMD encoder of the
PC works, after the processor passed its own test; it stays with the processor unless Intel is at least as fast.

Why the delay is measured and not only the rate: goggles-bridge 0.4.0 (Ammaar-Alam/goggles-bridge, GPL-3.0, PR #64) added
Quick Sync as a fallback, and the one person who tried it on Goggles 2 (issue #63, MX350 + Iris Xe) saw about 300 ms. Its
author then put the capture and the download into one filter graph (022bc62, 83cafdb), because a slow download filled
FFmpeg's input queue; bridge_command() does the same here. No code of it is copied: the encoder's settings are those of
the Goggles 3 route (eyepiece_pc._encoder_args), which ran on an Intel laptop, with this path's buffer and keyframes.

Nothing here opens a device; everything runs on made pictures on this PC.
"""
import math
import subprocess
import sys
import threading
import time

QSV = 'h264_qsv'
WORD = 'qsv'                                      # --encoder=qsv, the plan line
NAME = 'Intel Quick Sync'
SIZE = '1920x1080'
PICTURE_BYTES = 1920 * 1080 * 3 // 2              # nv12
MADE = 10                                         # different pictures, used again and again
PICTURES, SKIP = 75, 15                           # of the delay test; the first ones start the encoder
AUD = b'\x00\x00\x00\x01\x09'                     # before every picture of both encoders (-aud 1, aud=1)
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def encoder_args(fps, mbps, buffer_bits, keyframes):
    """The encoder part of the ffmpeg command: no B-frames, one reference, one picture in the encoder at a time, an access
    unit delimiter before every picture, `buffer_bits` under the goggles' frame limit, `keyframes` as for the processor."""
    bitrate = str(mbps * 1_000_000)
    return ['-c:v', QSV, '-preset', 'veryfast', '-async_depth', '1', '-look_ahead', '0', '-low_delay_brc', '1',
            '-profile:v', 'high', '-b:v', bitrate, '-maxrate', bitrate, '-bufsize', str(buffer_bits), '-bf', '0', '-refs', '1',
            '-forced_idr', '1', '-aud', '1', '-idr_interval', '0', '-g', str(fps), '-force_key_frames', keyframes,
            '-flush_packets', '1']


def made_pictures(ffmpeg, source, *, run=subprocess.run, timeout_s=15):
    """MADE raw pictures of the lavfi `source`; [] when they could not be made."""
    cmd = [str(ffmpeg), '-hide_banner', '-nostdin', '-loglevel', 'error', '-f', 'lavfi', '-i', source, '-frames:v', str(MADE),
           '-f', 'rawvideo', 'pipe:1']
    try:
        data = run(cmd, capture_output=True, timeout=timeout_s, creationflags=NO_WINDOW).stdout or b''
    except (OSError, subprocess.SubprocessError):
        return []
    return [data[k:k + PICTURE_BYTES] for k in range(0, len(data) - PICTURE_BYTES + 1, PICTURE_BYTES)]


def arrivals(chunks):
    """[(time of its last byte, bytes)] of every picture in `chunks` ([(time, bytes)] as they were read)."""
    data = b''.join(c for _, c in chunks)
    starts, i = [], data.find(AUD)
    while i >= 0:
        starts.append(i)
        i = data.find(AUD, i + len(AUD))
    out, k, end = [], 0, 0
    for a, b in zip(starts, starts[1:] + [len(data)]):
        while end < b:                            # the chunk that brought the byte before `b`
            end, at, k = end + len(chunks[k][1]), chunks[k][0], k + 1
        out.append((at, b - a))
    return out


def delay(ffmpeg, args, fps, pictures, *, count=PICTURES, popen=subprocess.Popen, clock=time.perf_counter, sleep=time.sleep,
          stopped=lambda: False):
    """`count` pictures given to the encoder one by one at `fps`, as the screen gives them: dict(p50, p95 = milliseconds
    from handing a picture over until its last byte is out, largest = bytes, count), None when any picture is missing.
    A picture that the encoder or FFmpeg keeps back counts with all of its waiting, which a test of the rate never shows."""
    if not pictures:
        return None
    cmd = ([str(ffmpeg), '-hide_banner', '-loglevel', 'error', '-f', 'rawvideo', '-pixel_format', 'nv12', '-video_size', SIZE,
            '-framerate', str(fps), '-probesize', '32', '-analyzeduration', '0', '-i', 'pipe:0'] + list(args)
           + ['-f', 'h264', 'pipe:1'])
    try:
        proc = popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0,
                     creationflags=NO_WINDOW)
    except OSError:
        return None
    chunks, given = [], []

    def reader():
        while True:
            data = proc.stdout.read(65536)
            if not data:
                return
            chunks.append((clock(), data))
    thread = threading.Thread(target=reader, daemon=True)
    guard = threading.Timer(5 + 3 * count / fps, proc.kill)       # an encoder that hangs blocks the writes
    guard.daemon = True
    try:
        thread.start()
        guard.start()
        start = clock() + 0.2
        for n in range(count):
            while clock() < start + n / fps:
                sleep(0.0005)
            if stopped():
                return None
            given.append(clock())
            proc.stdin.write(pictures[n % len(pictures)])
        proc.stdin.close()
        thread.join(5)
        proc.wait(5)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    finally:
        guard.cancel()
        if proc.poll() is None:
            proc.kill()
    out = arrivals(chunks)
    if len(out) != count:
        return None
    ms = sorted((at - t) * 1000 for t, (at, _) in list(zip(given, out))[SKIP:])
    return dict(p50=round(ms[len(ms) // 2], 1), p95=round(ms[min(len(ms) - 1, math.ceil(len(ms) * .95) - 1)], 1),
                largest=max(n for _, n in out), count=count)


def better(intel, processor, limit):
    """'' when Intel may take the processor's place, else why not. Both are dict(fps, delay = delay()). The processor is
    what this PC had in 1.8.6, so Intel needs at least its rate, at most its delay (usual and worst) and no picture over
    `limit` bytes; a test without a result proves nothing and keeps the processor."""
    mine, theirs = intel['delay'], processor['delay']
    if intel['fps'] < processor['fps']:
        return 'fewer pictures a second (%d, the processor %d)' % (intel['fps'], processor['fps'])
    if mine is None or theirs is None:
        return 'its delay could not be measured'
    if mine['largest'] > limit:
        return 'a picture of %d bytes, the goggles take %d' % (mine['largest'], limit)
    if mine['p50'] > theirs['p50'] or mine['p95'] > theirs['p95']:
        return 'more delay than the processor'
    return ''


def words(delay_row):
    return 'not measured' if delay_row is None else '%.1f ms, worst %.1f ms, largest picture %d bytes' % (
        delay_row['p50'], delay_row['p95'], delay_row['largest'])


if __name__ == '__main__':                        # python bridge_intel.py C:/path/ffmpeg.exe: every encoder of this PC
    import bridge_goggles2 as bridge
    source = made_pictures(sys.argv[1], bridge.X264_TEST_SOURCE)
    for name, line in (('processor', bridge.x264_encoder_args()), (NAME, bridge.intel_args())):
        print('%-16s %s' % (name, words(delay(sys.argv[1], line, bridge.X264_FPS, source))))
