"""Known colours through the program's own encoder command and back, on the PC, without goggles and without the screen.

    python tools/colour-tests/round_trip.py --ffmpeg C:/path/ffmpeg.exe                    all chains
    python tools/colour-tests/round_trip.py --ffmpeg C:/path/ffmpeg.exe --chain native --max-error 3

A 1920x1080 picture with 24 colour patches and four ramps (grey, red, green, blue, 0 to 255) takes the place of the
screen: the command is eyepiece_pc.encoder_command's, only its grabber is exchanged for this picture (for `native` as a
D3D11 texture, the way ddagrab hands it over). The H.264 is decoded to its planes and read as BT.709 limited range, which
is what Goggles 3 do with every stream (#199). Printed per chain: the largest and the mean error of the patches and of
each ramp in RGB steps of 255, and the matrix the stream names. --max-error N: exit 1 when a patch is further off.

Chains: `native` (a 1920x1080 screen on NVIDIA, no copy), `copy` (through the processor), `cuda` (tried for B-142 and not
used by the program: copied to memory, back to the card and converted there).

Standard library only. Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'eyepiece-pc'))
import eyepiece_pc  # noqa: E402
import ffmpeg_copy  # noqa: E402

W, H = 1920, 1080
PW, PH, ROWS = 240, 180, 3           # patches: 8 in a row
RH = (H - ROWS * PH) // 4            # the ramps below them
PATCHES = {
    'black': (0, 0, 0), 'white': (255, 255, 255), 'grey 64': (64, 64, 64), 'grey 128': (128, 128, 128),
    'grey 192': (192, 192, 192), 'red': (255, 0, 0), 'green': (0, 255, 0), 'blue': (0, 0, 255),
    'cyan': (0, 255, 255), 'magenta': (255, 0, 255), 'yellow': (255, 255, 0), 'red 128': (128, 0, 0),
    'green 128': (0, 128, 0), 'blue 128': (0, 0, 128), 'green 236': (0, 236, 0), 'orange': (255, 128, 0),
    'skin': (224, 172, 140), 'grass': (60, 120, 40), 'sky': (90, 150, 220), 'brown': (110, 70, 40),
    'violet': (128, 0, 255), 'pink': (255, 100, 150), 'olive': (110, 110, 30), 'teal': (20, 120, 120)}
RAMPS = {'grey': (1, 1, 1), 'red': (1, 0, 0), 'green': (0, 1, 0), 'blue': (0, 0, 1)}
BT709 = (.2126, .0722)
BT601 = (.299, .114)
CUDA = 'hwdownload,format=bgra,hwupload_cuda,scale_cuda=format=nv12' + eyepiece_pc.SWS_BT709


def level(x):
    return round(x * 255 / (W - 1))


def chart():
    """The picture, BGRA."""
    rows = []
    colours = list(PATCHES.values())
    for r in range(ROWS):
        rows += [b''.join(bytes((b, g, red, 255)) * PW for red, g, b in colours[r * 8:r * 8 + 8])] * PH
    for red, g, b in RAMPS.values():
        rows += [b''.join(bytes((level(x) * b, level(x) * g, level(x) * red, 255)) for x in range(W))] * RH
    return b''.join(rows)


def to_yuv(rgb, matrix=BT709):
    kr, kb = matrix
    r, g, b = (v / 255 for v in rgb)
    y = kr * r + (1 - kr - kb) * g + kb * b
    return 16 + 219 * y, 128 + 112 * (b - y) / (1 - kb), 128 + 112 * (r - y) / (1 - kr)


def to_rgb(yuv, matrix=BT709):
    kr, kb = matrix
    y, cb, cr = (yuv[0] - 16) / 219, (yuv[1] - 128) / 112, (yuv[2] - 128) / 112
    r, b = y + (1 - kr) * cr, y + (1 - kb) * cb
    g = (y - kr * r - kb * b) / (1 - kr - kb)
    return tuple(min(255.0, max(0.0, v * 255)) for v in (r, g, b))


def judge(planes):
    """{'patches': {name: error}, 'ramps': {name: (largest, mean)}} of one yuv420p picture, read as BT.709 limited."""
    y, cb, cr = planes[:W * H], planes[W * H:W * H * 5 // 4], planes[W * H * 5 // 4:W * H * 3 // 2]

    def mean(x0, y0, w, h):
        total = [sum(sum(p[at * step + x:at * step + x + n]) for at in range(top, top + m)) / (n * m)
                 for p, step, x, top, n, m in ((y, W, x0, y0, w, h), (cb, W // 2, x0 // 2, y0 // 2, w // 2, h // 2),
                                               (cr, W // 2, x0 // 2, y0 // 2, w // 2, h // 2))]
        return to_rgb(total)

    def error(got, want):
        return max(abs(a - b) for a, b in zip(got, want))
    patches = {name: round(error(mean(i % 8 * PW + 40, i // 8 * PH + 40, 160, 100), rgb), 1)
               for i, (name, rgb) in enumerate(PATCHES.items())}
    ramps = {}
    for i, (name, on) in enumerate(RAMPS.items()):
        off = [error(mean(x, ROWS * PH + i * RH + 40, 4, 16), [on[c] * (level(x) + level(x + 3)) / 2 for c in range(3)])
               for x in range(8, W - 8, 4)]
        ramps[name] = (round(max(off), 1), round(sum(off) / len(off), 1))
    return {'patches': patches, 'ramps': ramps}


def command(ffmpeg, chain, picture, out, encoder='h264_nvenc'):
    """The program's command for that chain, with `picture` in place of the screen."""
    cmd = eyepiece_pc.encoder_command(ffmpeg, 'desktop', 60, 40, 0, 1, frames=20, encoder=encoder, capture='ddagrab',
                                      out=out, gpu_path=chain != 'copy', native=chain != 'copy')
    at = cmd.index('-filter_complex') + 1
    graph = re.sub(r'^ddagrab=[^,]*,', '[0:v]format=bgra,hwupload,', cmd[at])
    if graph == cmd[at]:
        raise ValueError('no ddagrab in %s' % graph)
    if chain == 'cuda':
        graph = graph.replace('null[v]', CUDA + '[v]')
    cmd[at] = graph
    cmd[at - 1:at - 1] = ['-init_hw_device', 'd3d11va=dx', '-filter_hw_device', 'dx', '-stream_loop', '-1', '-f', 'rawvideo',
                          '-pix_fmt', 'bgra', '-video_size', '%dx%d' % (W, H), '-framerate', '60', '-i', picture]
    return cmd


def run(ffmpeg, chain, folder):
    picture, out = os.path.join(folder, 'chart.bgra'), os.path.join(folder, chain + '.h264')
    if not os.path.exists(picture):
        with open(picture, 'wb') as f:
            f.write(chart())
    if chain == 'native':
        ffmpeg_copy.prepare(ffmpeg)              # as the program does before it uses this chain
    r = subprocess.run(command(ffmpeg, chain, picture, out), capture_output=True, timeout=60)
    if r.returncode or not os.path.exists(out) or not os.path.getsize(out):
        lines = r.stderr.decode('utf-8', 'replace').strip().splitlines()
        return {'chain': chain, 'error': (lines or ['no stream'])[0][:200]}
    raw = subprocess.run([ffmpeg, '-v', 'error', '-i', out, '-vf', 'select=eq(n\\,15)', '-frames:v', '1', '-pix_fmt',
                          'yuv420p', '-f', 'rawvideo', '-'], capture_output=True, timeout=60).stdout
    if len(raw) != W * H * 3 // 2:
        return {'chain': chain, 'error': 'the stream did not decode'}
    trace = subprocess.run([ffmpeg, '-v', 'trace', '-i', out, '-c', 'copy', '-bsf:v', 'trace_headers', '-frames:v', '1',
                            '-f', 'null', '-'], capture_output=True, timeout=60).stderr.decode('utf-8', 'replace')
    named = re.search(r'\bmatrix_coefficients\s+[01]+\s+=\s+(\d+)', trace)
    seen = judge(raw)
    errors = list(seen['patches'].values())
    return {'chain': chain, 'patch max': max(errors), 'patch mean': round(sum(errors) / len(errors), 1),
            'worst': max(seen['patches'], key=seen['patches'].get), 'ramps (max, mean)': seen['ramps'],
            'matrix named': int(named.group(1)) if named else None, 'patches': seen['patches']}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--ffmpeg', required=True)
    ap.add_argument('--chain', choices=('native', 'copy', 'cuda'), action='append')
    ap.add_argument('--max-error', type=float)
    a = ap.parse_args(argv)
    bad = False
    with tempfile.TemporaryDirectory() as folder:
        for chain in a.chain or ('native', 'copy', 'cuda'):
            row = run(a.ffmpeg, chain, folder)
            print(json.dumps(row), flush=True)
            bad = bad or 'error' in row or (a.max_error is not None and row['patch max'] > a.max_error)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
