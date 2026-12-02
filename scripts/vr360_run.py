"""Developer entry of the 360 player (no goggles, never the launcher).

  --make-test-clip OUT [--size 3840x1920] [--seconds 6] [--fps 30] [--codec h264|hevc]
      colour-cell equirect + time marker + 1 kHz beep each second (vr360/clipgen.py)
  --decode-bench FILE [--cap 3840] [--seconds 10] [--hwaccel pick|auto|cuda|none]
      decodes FILE to capped NV12 through the pipe as fast as it goes; prints decoded fps and MB/s
Stage 4 adds the player run (file + pose trace -> encoder -> .h264 file).
"""
import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'eyepiece-pc'))

from vr360 import clipgen  # noqa: E402
from vr360 import decode as d  # noqa: E402


def find_ffmpeg():
    import shutil
    ff = os.environ.get('SHRAMKO_FFMPEG') or shutil.which('ffmpeg')
    if not ff:
        raise SystemExit('ffmpeg not found; set SHRAMKO_FFMPEG')
    return ff


def decode_bench(ff, path, cap, seconds, hwaccel):
    info = d.probe(path, ff)
    dec = d.VideoDecoder(info, ff, cap_w=cap, hwaccel=hwaccel)
    n, t0, t_first = 0, time.perf_counter(), None
    for _n, _t, _mv in dec.frames():
        if t_first is None:
            t_first = time.perf_counter()
        n += 1
        if time.perf_counter() - t0 > seconds:
            break
    t1 = time.perf_counter()
    steady = (n - 1) / (t1 - t_first) if n > 1 else 0.0
    mbs = steady * dec.frame_bytes / 1e6
    print('decode-bench: %s' % info.describe())
    print('decode-bench: out %dx%d nv12 (%.1f MB/frame), %d frames in %.2f s, first frame after %.2f s'
          % (dec.out_w, dec.out_h, dec.frame_bytes / 1e6, n, t1 - t0, (t_first or t1) - t0))
    print('decode-bench: decoded %.1f fps, pipe %.0f MB/s, hwaccel: %s'
          % (steady, mbs, '%s: %s' % (dec.hwaccel or 'off', dec.hwaccel_used or '-')))
    return steady, mbs


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--make-test-clip', metavar='OUT')
    ap.add_argument('--size', default='3840x1920')
    ap.add_argument('--seconds', type=float, default=None)
    ap.add_argument('--fps', type=int, default=30)
    ap.add_argument('--codec', choices=('h264', 'hevc'), default='h264')
    ap.add_argument('--decode-bench', metavar='FILE')
    ap.add_argument('--cap', type=int, default=d.DEFAULT_CAP_W)
    ap.add_argument('--hwaccel', default='pick')
    a = ap.parse_args(argv)
    ff = find_ffmpeg()
    if a.make_test_clip:
        w, h = (int(v) for v in a.size.lower().split('x'))
        t = time.perf_counter()
        clipgen.make_clip(ff, a.make_test_clip, w, h, int(a.seconds or 6), a.fps, a.codec)
        print('test clip: %s (%dx%d %s, %.1f s to make)' % (a.make_test_clip, w, h, a.codec, time.perf_counter() - t))
    elif a.decode_bench:
        decode_bench(ff, a.decode_bench, a.cap, a.seconds or 10, a.hwaccel)
    else:
        ap.print_help()
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
