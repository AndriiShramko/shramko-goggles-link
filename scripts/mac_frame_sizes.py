"""macOS: which H.264 encoder settings keep every frame, keyframes included, under 56 000 bytes?

The bridge's 56 KB frame cap (PR #134 review: on by default, also on macOS) only works when keyframes fit:
with the cap on, an oversize keyframe is dropped and the picture resumes at the next keyframe that fits.
Live on an Intel Mac, VideoToolbox keyframes were 105-333 KB. This script measures candidates offline, with
no goggles and nothing sent anywhere:

  1. a screenshot of the main display (macOS `screencapture`), or --image FILE;
  2. a 6 s 1920x1080 60 fps clip that scrolls it (text-heavy desktop, the hard case for keyframes);
  3. each candidate encodes the clip (keyframe every 1 s, no B-frames, 1 reference);
  4. per candidate: encode speed (x real time, reading the clip not counted; must stay above 1.0), largest frame, largest keyframe,
     frames over 56 000 bytes.

    python3 scripts/mac_frame_sizes.py                # all candidates
    python3 scripts/mac_frame_sizes.py --image shot.png --seconds 4

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import argparse
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

LIMIT = 56_000
W, H, FPS = 1920, 1080, 60
VBV_BITS = LIMIT * 8                    # one frame can never be larger than the buffer

COMMON = ['-bf', '0', '-g', str(FPS), '-pix_fmt', 'yuv420p']
CANDIDATES = {
    # goggles-bridge's avfoundation settings: bitrate 20 Mbps, buffer 2 frames of it
    'vt_20M_default': ['-c:v', 'h264_videotoolbox', '-realtime', '1', '-prio_speed', '1', '-profile:v', 'high',
                       '-b:v', '20M', '-maxrate', '20M', '-bufsize', str(20_000_000 * 2 // FPS)],
    'vt_8M': ['-c:v', 'h264_videotoolbox', '-realtime', '1', '-prio_speed', '1', '-profile:v', 'high',
              '-b:v', '8M', '-maxrate', '8M', '-bufsize', str(8_000_000 * 2 // FPS)],
    'vt_4M_cbr': ['-c:v', 'h264_videotoolbox', '-realtime', '1', '-prio_speed', '1', '-profile:v', 'high',
                  '-constant_bit_rate', '1', '-b:v', '4M'],
    # libx264 with the buffer capped at 56 KB, as goggles-bridge caps NVENC on Windows (MAX_VBV_BITS)
    'x264_ultrafast_8M': ['-c:v', 'libx264', '-preset', 'ultrafast', '-tune', 'zerolatency', '-profile:v', 'high',
                          '-b:v', '8M', '-maxrate', '8M', '-bufsize', str(VBV_BITS), '-x264-params', 'ref=1'],
    'x264_superfast_8M': ['-c:v', 'libx264', '-preset', 'superfast', '-tune', 'zerolatency', '-profile:v', 'high',
                          '-b:v', '8M', '-maxrate', '8M', '-bufsize', str(VBV_BITS), '-x264-params', 'ref=1'],
    'x264_ultrafast_12M': ['-c:v', 'libx264', '-preset', 'ultrafast', '-tune', 'zerolatency', '-profile:v', 'high',
                           '-b:v', '12M', '-maxrate', '12M', '-bufsize', str(VBV_BITS), '-x264-params', 'ref=1'],
}


def ffmpeg_path():
    for p in (shutil.which('ffmpeg'), '/usr/local/bin/ffmpeg', '/opt/homebrew/bin/ffmpeg'):
        if p and Path(p).exists():
            return p
    sys.exit('ffmpeg not found (brew install ffmpeg)')


def make_clip(ffmpeg, image, seconds, out):
    # scale the screenshot to 1920 wide, then scroll it upward 4 px a frame inside the 1080-high window
    vf = ("scale=%d:-2,pad=iw:max(ih\\,%d)*2:0:0,crop=%d:%d:0:'mod(n*4,max(ih-%d,1))',format=yuv420p"
          % (W, H, W, H, H))
    subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-y', '-loop', '1', '-framerate', str(FPS),
                    '-i', str(image), '-t', str(seconds), '-vf', vf, '-c:v', 'ffv1', str(out)], check=True)


def packets(ffmpeg, path):
    """(size, keyframe) of every packet, read with ffprobe next to ffmpeg."""
    ffprobe = Path(ffmpeg).with_name('ffprobe')
    ffprobe = str(ffprobe) if ffprobe.exists() else (shutil.which('ffprobe') or sys.exit('ffprobe not found'))
    out = subprocess.run([ffprobe, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'packet=size,flags',
                          '-of', 'csv=p=0', str(path)], check=True, capture_output=True, text=True).stdout
    rows = []
    for line in out.splitlines():
        size, _, flags = line.partition(',')
        if size.strip().isdigit():
            rows.append((int(size), 'K' in flags))
    return rows


def decode_seconds(ffmpeg, clip):
    """Time to read the clip and hand out raw frames: subtracted, so speed is the encoder's own."""
    t0 = time.monotonic()
    subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-i', str(clip), '-pix_fmt', 'yuv420p',
                    '-f', 'null', '-'], check=True)
    return time.monotonic() - t0


def run(ffmpeg, clip, name, args, seconds, tmp, base=0.0):
    out = Path(tmp) / (name + '.h264')
    t0 = time.monotonic()
    p = subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-y', '-i', str(clip), *args, *COMMON,
                        '-an', '-f', 'h264', str(out)], capture_output=True, text=True)
    took = time.monotonic() - t0
    if p.returncode != 0:
        return dict(name=name, error=(p.stderr.strip().splitlines() or ['failed'])[-1][:90])
    rows = packets(ffmpeg, out)
    keys = [s for s, k in rows if k] or [0]
    return dict(name=name, speed=seconds / max(took - base, 1e-3), frames=len(rows), max=max(s for s, _ in rows),
                key=max(keys), over=sum(1 for s, _ in rows if s > LIMIT))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--image', help='picture to scroll (default: a screenshot of the main display)')
    ap.add_argument('--seconds', type=int, default=6)
    ap.add_argument('--only', nargs='*', choices=list(CANDIDATES), help='run only these candidates')
    args = ap.parse_args(argv)
    ffmpeg = ffmpeg_path()
    with tempfile.TemporaryDirectory() as tmp:
        image = args.image
        if not image:
            image = str(Path(tmp) / 'screen.png')
            subprocess.run(['screencapture', '-x', '-m', image], check=True)
        clip = Path(tmp) / 'clip.mkv'
        print('Making a %d s 1080p60 clip from %s ...' % (args.seconds, 'your screen' if not args.image else image))
        make_clip(ffmpeg, image, args.seconds, clip)
        base = decode_seconds(ffmpeg, clip)
        print('%-20s %8s %7s %10s %12s %10s' % ('candidate', 'speed', 'frames', 'max KB', 'max key KB', '>56 KB'))
        results = []
        for name in args.only or CANDIDATES:
            r = run(ffmpeg, clip, name, CANDIDATES[name], args.seconds, tmp, base)
            results.append(r)
            if 'error' in r:
                print('%-20s  error: %s' % (name, r['error']))
            else:
                print('%-20s %7.2fx %7d %10.1f %12.1f %10d' % (name, r['speed'], r['frames'], r['max'] / 1000,
                                                              r['key'] / 1000, r['over']))
    ok = [r['name'] for r in results if 'error' not in r and r['over'] == 0 and r['speed'] >= 1.2]
    print()
    print('Fits under 56 KB and faster than real time (speed >= 1.2x): %s' % (', '.join(ok) or 'none'))
    cpu = subprocess.run(['sysctl', '-n', 'machdep.cpu.brand_string'], capture_output=True, text=True).stdout \
        if sys.platform == 'darwin' else platform.processor()
    print('Machine: %s' % (re.sub(r'\s+', ' ', cpu.strip()) or '?'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
