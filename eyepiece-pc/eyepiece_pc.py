"""eyepiece-pc: stream the Windows desktop into DJI Goggles 3 (Eyepiece receiver).

Capture (ddagrab) -> NVENC H.264 1080p -> Annex-B access units -> Eyepiece
protocol over TCP (adb-forwarded to the goggles). Head pose coming back is
forwarded to opentrack (UDP 4242) for look-around in simulators.

Usage:
    python eyepiece_pc.py                      # desktop -> 127.0.0.1:42420
    python eyepiece_pc.py --source test        # synthetic moving pattern
    python eyepiece_pc.py --fps 60 --mbit 30

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import argparse
import os
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'orchestrator'))
import ep_protocol as ep  # noqa: E402
from annexb import AccessUnitSplitter, is_idr  # noqa: E402
from _paths import bundled_exe  # noqa: E402

WIDTH, HEIGHT = 1920, 1080
FFMPEG_CANDIDATES = [
    bundled_exe('ffmpeg.exe'),        # frozen build: ffmpeg.exe next to the app; None in dev
    os.environ.get('SHRAMKO_FFMPEG', ''),
    r'C:\Program Files\Shutter Encoder\Library\ffmpeg.exe',
    r'C:\ffmpeg\bin\ffmpeg.exe',
]


def find_ffmpeg(explicit=None):
    for c in [explicit] + FFMPEG_CANDIDATES:
        if c and Path(c).is_file() and Path(c).stat().st_size > 0:
            return str(Path(c))
    w = shutil.which('ffmpeg')
    if w and Path(w).stat().st_size > 0:
        return w
    raise SystemExit('ffmpeg with ddagrab + h264_nvenc not found; set SHRAMKO_FFMPEG')


def encoder_command(ffmpeg, source, fps, mbit, display, keyframe_s, frames=0):
    """Capture + NVENC command tuned for the goggles' hardware decoder.

    1 reference frame, no B-frames, periodic real IDRs (the receiver waits for
    an IDR before decoding), AUD before each picture, CBR low latency.
    """
    bitrate = mbit * 1_000_000
    vbv = bitrate * 2 // fps
    period = fps * keyframe_s
    cmd = [ffmpeg, '-hide_banner', '-nostdin', '-loglevel', 'error']
    if source == 'test':
        cmd += ['-re', '-f', 'lavfi', '-i', f'testsrc2=size={WIDTH}x{HEIGHT}:rate={fps}',
                '-vf', 'format=nv12']
    else:
        cmd += ['-f', 'lavfi', '-i',
                f'ddagrab=output_idx={display}:framerate={fps}:draw_mouse=1',
                '-vf', (f'hwdownload,format=bgra,'
                        f'scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease:flags=fast_bilinear,'
                        f'pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2,format=nv12')]
    cmd += ['-r', str(fps), '-fps_mode', 'cfr',
            '-an', '-c:v', 'h264_nvenc', '-preset', 'p1', '-tune', 'ull',
            '-rc', 'cbr', '-zerolatency', '1', '-delay', '0',
            '-profile:v', 'high', '-level:v', '5.1',
            '-b:v', str(bitrate), '-maxrate', str(bitrate), '-bufsize', str(vbv),
            '-bf', '0', '-refs', '1',
            '-g', str(period), '-forced-idr', '1',
            '-force_key_frames', f'expr:not(mod(n,{period}))',
            '-aud', '1', '-flush_packets', '1']
    if frames:
        cmd += ['-frames:v', str(frames)]
    return cmd + ['-f', 'h264', 'pipe:1']


class OpentrackForwarder:
    """Send yaw/pitch/roll to opentrack's 'UDP over network' input (6 doubles)."""

    def __init__(self, port):
        self.addr = ('127.0.0.1', port)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM) if port else None

    def send(self, pose):
        if self.sock:
            pkt = struct.pack('<6d', 0.0, 0.0, 0.0, pose['yaw'], pose['pitch'], pose['roll'])
            self.sock.sendto(pkt, self.addr)


def reader_loop(sock, stats, opentrack, stop):
    rd = ep.Reader()
    sock.settimeout(0.5)
    while not stop.is_set():
        try:
            data = sock.recv(65536)
        except socket.timeout:
            continue
        except OSError:
            break
        if not data:
            break
        for mtype, _flags, payload in rd.feed(data):
            if mtype == ep.EP_POSE:
                pose = ep.parse_pose(payload)
                stats['pose'] = pose
                opentrack.send(pose)
            elif mtype == ep.EP_FRAME:
                fr = ep.parse_frame(payload)
                stats['shown'] += 1
                stats['dropped'] = fr['dropped']
                stats['decode_us'] = fr['decode_us']
            elif mtype == ep.EP_INFO:
                stats['info'] = ep.parse_info(payload)
            elif mtype == ep.EP_LOG:
                print('[goggles]', payload.decode('utf-8', 'replace').rstrip())
    stop.set()


def run(args):
    ffmpeg = find_ffmpeg(args.ffmpeg)
    cmd = encoder_command(ffmpeg, args.source, args.fps, args.mbit, args.display,
                          args.keyframe_seconds, frames=args.frames)
    sock = socket.create_connection((args.host, args.port), timeout=10)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    sock.settimeout(None)
    sock.sendall(ep.stream_msg(WIDTH, HEIGHT, args.fps))
    if args.headtrack:
        sock.sendall(ep.ctrl_msg(ep.EP_OP_HEADTRACK, 1))

    stats = dict(sent=0, keys=0, bytes=0, shown=0, dropped=0, decode_us=0, pose=None, info=None)
    stop = threading.Event()
    opentrack = OpentrackForwarder(args.opentrack_port)
    t = threading.Thread(target=reader_loop, args=(sock, stats, opentrack, stop), daemon=True)
    t.start()

    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    splitter = AccessUnitSplitter()
    t0 = time.monotonic()
    last = t0
    try:
        while not stop.is_set():
            chunk = proc.stdout.read(1 << 16)
            if not chunk:
                break
            for au in splitter.feed(chunk):
                key = is_idr(au)
                pts = int(time.monotonic() * 1e6)
                sock.sendall(ep.video_msg(au, pts, key))
                stats['sent'] += 1
                stats['keys'] += key
                stats['bytes'] += len(au)
            now = time.monotonic()
            if now - last >= 3 and not args.quiet:
                dt = now - last
                print(f"send {stats['sent']/max(now-t0,1e-6):5.1f} fps avg | "
                      f"{stats['bytes']*8/dt/1e6:5.1f} Mbit/s | keys {stats['keys']} | "
                      f"shown {stats['shown']} dropped {stats['dropped']} decode {stats['decode_us']}us")
                stats['bytes'] = 0
                last = now
        for au in splitter.flush():
            sock.sendall(ep.video_msg(au, int(time.monotonic() * 1e6), is_idr(au)))
            stats['sent'] += 1
    finally:
        proc.kill()
        err = proc.stderr.read().decode('utf-8', 'replace').strip()
        stop.set()
        try:
            sock.close()
        except OSError:
            pass
        if err:
            print('[ffmpeg]', err[-1500:], file=sys.stderr)
    return stats


def utf8_line_output():
    """Print any text (the goggles' log has arrows and such) and flush each line.

    With output redirected to a file or pipe Windows uses the ANSI code page (cp1252), so a goggles log line
    with a non-Latin character killed the reader thread that also carries head tracking (seen 2026-11-29).
    """
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding='utf-8', errors='replace', line_buffering=True)
        except Exception:  # noqa: BLE001 - not a TextIOWrapper (embedded console, etc.)
            pass


def main(argv=None):
    utf8_line_output()
    p = argparse.ArgumentParser(description='Stream the PC screen into DJI Goggles 3 (Eyepiece).')
    p.add_argument('--host', default='127.0.0.1')
    p.add_argument('--port', type=int, default=ep.EP_PORT)
    p.add_argument('--source', choices=('desktop', 'test'), default='desktop')
    p.add_argument('--display', type=int, default=0, help='monitor index for ddagrab')
    p.add_argument('--fps', type=int, default=100, choices=(60, 75, 90, 100, 120))
    p.add_argument('--mbit', type=int, default=40)
    p.add_argument('--keyframe-seconds', type=int, default=3)
    p.add_argument('--frames', type=int, default=0, help='stop after N frames (testing)')
    p.add_argument('--headtrack', action='store_true', help='ask goggles for head pose')
    p.add_argument('--opentrack-port', type=int, default=4242, help='0 disables')
    p.add_argument('--ffmpeg')
    p.add_argument('--quiet', action='store_true')
    args = p.parse_args(argv)
    stats = run(args)
    print(f"done: sent {stats['sent']} frames, {stats['keys']} keyframes")


if __name__ == '__main__':
    main()
