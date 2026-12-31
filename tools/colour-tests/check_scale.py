"""First on the PC: what a stream carries of the `scale` picture, patch by patch.

    sgl-capture-win.exe --adapter 0 --output 0 --fps 100 --bitrate 30000000 --keyint 100 --width 1920 --height 1080
        [--red-knee 0.15,0.29 --blue-knee 0.15,0.29] --seconds 2 > run.sglf      (the scale full screen meanwhile)
    python tools/colour-tests/check_scale.py run.sglf [--ffmpeg PATH] [--picture N] [--cut 0.305]
    python tools/colour-tests/check_scale.py stream.h264                          any 1920x1080 stream ffmpeg reads

For each row of `scale` (make_pictures.py): the RGB a BT.709 limited-range decoder makes of each patch, the
smallest step between two neighbours (0 = two patches the same in the stream), and the first patch whose Cb or Cr
is above --cut (Goggles 3 cut there, #199: from that patch on a row merges in the goggles). Read this before
looking into the goggles, so that each answer there has a meaning.

Standard library only (ffmpeg decodes). Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import argparse
import os
import struct
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_pictures import SCALE_PH, SCALE_PW, SCALE_RH, SCALE_ROWS, SCALE_X0, SCALE_Y0  # noqa: E402

W, H = 1920, 1080
SGLF = struct.Struct('<4sIBQ')       # the native helper's records (windows-native/README.md)


def unwrap_sglf(data):
    """The Annex-B stream inside the helper's SGLF/SGLV records."""
    out, at = bytearray(), 0
    while at + SGLF.size <= len(data):
        magic, n, _flags, _t = SGLF.unpack_from(data, at)
        if magic not in (b'SGLF', b'SGLV'):
            raise ValueError('not an SGLF record at byte %d' % at)
        if magic == b'SGLF':
            out += data[at + SGLF.size:at + SGLF.size + n]
        at += SGLF.size + n
    return bytes(out)


def decode(path, ffmpeg, picture):
    """Picture number `picture` of the stream as yuv420p bytes (Y, then Cb, then Cr)."""
    with open(path, 'rb') as f:
        head = f.read(4)
    args = [ffmpeg, '-v', 'error']
    data = None
    if head == b'SGLF' or head == b'SGLV':
        with open(path, 'rb') as f:
            data = unwrap_sglf(f.read())
        args += ['-f', 'h264', '-i', '-']
    else:
        args += ['-i', path]
    args += ['-vf', r'select=gte(n\,%d)' % picture, '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'yuv420p', '-']
    try:
        r = subprocess.run(args, input=data, capture_output=True)
    except OSError:       # not there, or not a program
        raise SystemExit('FFmpeg was not found (tried: %s). Install it, or use --ffmpeg PATH.' % ffmpeg) from None
    if r.returncode or len(r.stdout) != W * H * 3 // 2:
        raise SystemExit('ffmpeg gave no 1920x1080 picture %d: %s' % (picture, r.stderr.decode('utf-8', 'replace')[-300:]))
    return r.stdout


def median(values):
    v = sorted(values)
    return v[len(v) // 2]


def patch(yuv, row, step):
    """(Y, Cb, Cr) of a patch, normalised (Y 0..1, Cb and Cr -0.5..0.5), from the middle of the patch."""
    x0 = SCALE_X0 + (step - 1) * SCALE_PW + 40
    y0 = SCALE_Y0 + row * SCALE_RH + 16
    ys = [yuv[y * W + x] for y in range(y0, y0 + SCALE_PH - 32, 4) for x in range(x0, x0 + SCALE_PW - 80, 4)]
    cw, base_u, base_v = W // 2, W * H, W * H * 5 // 4
    cs = [(y // 2) * cw + x // 2 for y in range(y0, y0 + SCALE_PH - 32, 4) for x in range(x0, x0 + SCALE_PW - 80, 4)]
    return ((median(ys) - 16) / 219.0, (median([yuv[base_u + i] for i in cs]) - 128) / 224.0,
            (median([yuv[base_v + i] for i in cs]) - 128) / 224.0)


def rgb(y, cb, cr):
    r, b = y + 1.5748 * cr, y + 1.8556 * cb
    g = (y - 0.2126 * r - 0.0722 * b) / 0.7152
    return tuple(int(round(min(1.0, max(0.0, v)) * 255)) for v in (r, g, b))


def report(yuv, cut):
    lines = []
    for row, (name, _colour) in enumerate(SCALE_ROWS):
        cells = [patch(yuv, row, step) for step in range(1, 11)]
        colours = [rgb(*c) for c in cells]
        steps = [max(abs(a - b) for a, b in zip(colours[i], colours[i + 1])) for i in range(9)]
        over = next((i + 1 for i, c in enumerate(cells) if max(c[1], c[2]) > cut), None)
        lines.append('%2d %-9s %s | smallest step %3d | Cb or Cr above %.3f from patch %s'
                     % (row + 1, name, ' '.join('%3d,%3d,%3d' % c for c in colours), min(steps), cut, over or '-'))
    return lines


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('stream')
    ap.add_argument('--ffmpeg', default='ffmpeg')
    ap.add_argument('--picture', type=int, default=30, help='which picture of the stream (default 30)')
    ap.add_argument('--cut', type=float, default=0.305, help='where the display cuts Cb and Cr (default 0.305)')
    a = ap.parse_args(argv)
    print('\n'.join(report(decode(a.stream, a.ffmpeg, a.picture), a.cut)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
