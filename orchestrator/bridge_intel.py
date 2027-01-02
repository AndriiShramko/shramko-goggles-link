"""Intel Quick Sync on the Goggles 2 / Integra path (lane 187-small, item 6): the encoder's arguments, the delay test and the
rule that decides between it and the processor. bridge_goggles2.py asks here only when no NVIDIA and no AMD encoder of the
PC works, after the processor passed its own test; it stays with the processor unless Intel is at least as fast.

Why the delay is measured and not only the rate: goggles-bridge 0.4.0 (Ammaar-Alam/goggles-bridge, GPL-3.0, PR #64) added
Quick Sync as a fallback, and the one person who tried it on Goggles 2 (issue #63, MX350 + Iris Xe) saw about 300 ms. Its
author then put the capture and the download into one filter graph (022bc62, 83cafdb), because a slow download filled
FFmpeg's input queue; bridge_command() does the same here. No code of it is copied: the encoder's settings are those of
the Goggles 3 route (eyepiece_pc._encoder_args), which ran on an Intel laptop, with this path's buffer and keyframes.

The second try (lane 1103-intel-size, B-139): an HD Graphics 620 gave one picture of 64,119 bytes at 30 fps and 8 Mbps with
a buffer of 48,000 bytes. Intel's public encoder source raises a buffer under two average pictures to two of them and 1 KB:
67 KB here, so that picture fitted; at the second try's lower average it is 51 KB. encoder_args(held=True) asks for smaller
pictures, once; the same delay test and the same better() decide. No Intel graphics here: its effect is not measured.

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


def average_mbps(mbps):
    """The average rate of the second try, three quarters of the peak `mbps`: 6 of 8, 12 of 16. Always under the peak at
    this path's rates (4 to 16 Mbps); equal ones would be CBR again."""
    return max(1, mbps * 3 // 4)


def encoder_args(fps, mbps, buffer_bits, keyframes, held=False):
    """The encoder part of the ffmpeg command: no B-frames, one reference, one picture in the encoder at a time, an access
    unit delimiter before every picture, `buffer_bits` under the goggles' frame limit, `keyframes` as for the processor.

    `held`, the second try: `-max_frame_size` is the only setting that is about one picture, the first one included, and
    Intel obeys it only in the VBR kinds of rate control; FFmpeg takes CBR when -b:v equals -maxrate, as in the first try.
    So the average goes down to average_mbps() and the peak stays. That lower average should also make the first picture
    smaller on a driver that ignores the size, and `-low_delay_brc` counts only in VBR too. The size asked for is the buffer
    (48,000 bytes), not the goggles' 56,000: Intel's documentation allows small overshoots."""
    average, size = (average_mbps(mbps), ['-max_frame_size', str(buffer_bits // 8)]) if held else (mbps, [])
    return (['-c:v', QSV, '-preset', 'veryfast', '-async_depth', '1', '-look_ahead', '0', '-low_delay_brc', '1',
             '-profile:v', 'high', '-b:v', str(average * 1_000_000), '-maxrate', str(mbps * 1_000_000),
             '-bufsize', str(buffer_bits)] + size
            + ['-bf', '0', '-refs', '1', '-forced_idr', '1', '-aud', '1', '-idr_interval', '0', '-g', str(fps),
               '-force_key_frames', keyframes, '-flush_packets', '1'])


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


def is_key(picture):
    """True when the first slice of `picture` is an IDR one (NAL type 5); only the headers before it are read."""
    i = picture.find(b'\x00\x00\x01')
    while 0 <= i < len(picture) - 3:
        if picture[i + 3] & 0x1f in (1, 5):
            return picture[i + 3] & 0x1f == 5
        i = picture.find(b'\x00\x00\x01', i + 3)
    return False


def rows_of(given, chunks):
    """[(number, ms from handing it over until its last byte, bytes, key picture)] of every picture, numbered from 0."""
    data = b''.join(c for _, c in chunks)
    out, start = [], data.find(AUD)
    for n, (t, (at, size)) in enumerate(zip(given, arrivals(chunks))):
        out.append((n, round((at - t) * 1000, 1), size, is_key(data[start:start + size])))
        start += size
    return out


def delay(ffmpeg, args, fps, pictures, *, count=PICTURES, popen=subprocess.Popen, clock=time.perf_counter, sleep=time.sleep,
          stopped=lambda: False):
    """`count` pictures given to the encoder one by one at `fps`, as the screen gives them: dict(p50, p95 = milliseconds
    from handing a picture over until its last byte is out, largest = bytes, count, big = the largest picture's row, late =
    the three latest ones' rows, latest first, of those the delay counts: rows_of()), None when any picture is missing.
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
    if len(arrivals(chunks)) != count:
        return None
    rows = rows_of(given, chunks)
    late = sorted(rows[SKIP:], key=lambda r: r[1])
    big = max(rows, key=lambda r: r[2])
    return dict(p50=late[len(late) // 2][1], p95=late[min(len(late) - 1, math.ceil(len(late) * .95) - 1)][1],
                largest=big[2], count=count, big=big, late=late[:-4:-1])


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


def second_try(intel, processor, limit):
    """True when better() refused Intel for the size of a picture: then the same test with held pictures can change the
    answer. Not for a low rate, a test without a result, or a usual delay over the processor's: smaller pictures do not mend
    those. Not for the worst delay alone either: with pictures that fit, a second test would mostly be a second throw of the
    dice. Where the size refused it, the second test's worst delay is judged as any other."""
    mine, theirs = intel['delay'], processor['delay']
    return bool(intel['fps'] >= processor['fps'] and mine is not None and theirs is not None
                and mine['largest'] > limit and mine['p50'] <= theirs['p50'])


def words(delay_row):
    return 'not measured' if delay_row is None else '%.1f ms, worst %.1f ms, largest picture %d bytes' % (
        delay_row['p50'], delay_row['p95'], delay_row['largest'])


def picture_words(delay_row):
    """Which pictures of the test those numbers are: 'largest no. 0 (key) 40.1 ms 64119 bytes; latest no. 31 ...'."""
    if delay_row is None or 'late' not in delay_row:
        return 'not measured'

    def one(n, ms, size, key):
        return 'no. %d%s %.1f ms %d bytes' % (n, ' (key)' if key else '', ms, size)
    return 'largest %s; latest %s' % (one(*delay_row['big']), ', '.join(one(*r) for r in delay_row['late']))


if __name__ == '__main__':                        # python bridge_intel.py C:/path/ffmpeg.exe: every encoder of this PC
    import bridge_goggles2 as bridge
    source = made_pictures(sys.argv[1], bridge.X264_TEST_SOURCE)
    for name, line in (('processor', bridge.x264_encoder_args()), (NAME, bridge.intel_args()),
                       (NAME + ', held', bridge.intel_args(held=True))):
        row = delay(sys.argv[1], line, bridge.X264_FPS, source)
        print('%-22s %s; %s' % (name, words(row), picture_words(row)))
