"""Loopback self-test of the sender - no goggles and no Mac needed, only ffmpeg with libx264.

A fake receiver speaks the goggles' side of the Eyepiece protocol on localhost; the real sender
encodes a test pattern and streams it; the received H.264 is then decoded with ffmpeg/ffprobe.

    python3 eyepiece-pc/selftest.py [--frames 250]

Checks: STREAM comes first and says 1920x1080 H.264; every frame arrives; keyframe flags match real
IDR pictures; each picture starts with an access unit delimiter and each keyframe carries SPS/PPS;
the stream decodes as 1920x1080 with one reference frame and no B-frames.

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import argparse
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ep_protocol as ep  # noqa: E402
from annexb import is_idr, nal_types  # noqa: E402
import eyepiece_pc  # noqa: E402


class FakeReceiver(threading.Thread):
    def __init__(self, out):
        super().__init__(daemon=True)
        self.srv = socket.socket()
        self.srv.bind(('127.0.0.1', 0))
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]
        self.out = out
        self.r = dict(first=None, stream=None, video=0, keys=0, key_mismatch=0, malformed=0)

    def run(self):
        conn, _ = self.srv.accept()
        reader = ep.Reader()
        with open(self.out, 'wb') as f:
            info = ep._INFO.pack(ep.EP_VERSION, 1920, 1080, 2, 0, 0)
            conn.sendall(ep.header(ep.EP_INFO, len(info)) + info)
            while True:
                try:
                    data = conn.recv(1 << 20)
                except OSError:
                    break
                if not data:
                    break
                for mtype, flags, payload in reader.feed(data):
                    if self.r['first'] is None:
                        self.r['first'] = mtype
                    if mtype == ep.EP_STREAM:
                        w, h, codec, fps, _ = ep._STREAM.unpack(payload)
                        self.r['stream'] = (w, h, codec)
                    elif mtype == ep.EP_VIDEO:
                        au = payload[ep._VIDEO.size:]
                        key = bool(flags & ep.EP_FLAG_KEY)
                        types = nal_types(au)
                        self.r['video'] += 1
                        self.r['keys'] += key
                        self.r['key_mismatch'] += (key != is_idr(au))
                        self.r['malformed'] += (not types or types[0] != 9 or (key and 7 not in types))
                        f.write(au)
                        frame = ep._FRAME.pack(0, 0, 0, 3000, 0, 0, 0)
                        try:
                            conn.sendall(ep.header(ep.EP_FRAME, len(frame)) + frame)
                        except OSError:
                            pass
        conn.close()


def main(argv=None):
    p = argparse.ArgumentParser(description='Sender loopback self-test (no goggles needed).')
    p.add_argument('--frames', type=int, default=250)
    p.add_argument('--fps', type=int, default=100)
    a = p.parse_args(argv)

    out = Path(tempfile.mkdtemp()) / 'selftest.h264'
    rx = FakeReceiver(out)
    rx.start()
    args = eyepiece_pc.parse_args(['--port', str(rx.port), '--source', 'test', '--encoder', 'libx264',
                                   '--frames', str(a.frames), '--fps', str(a.fps), '--quiet',
                                   '--opentrack-port', '0'])
    stats = eyepiece_pc.run(args, log=lambda *_: None)
    rx.join(timeout=10)
    r = rx.r

    ffmpeg = eyepiece_pc.find_ffmpeg()
    ffprobe = str(Path(ffmpeg).with_name('ffprobe'))
    if not Path(ffprobe).is_file():
        ffprobe = shutil.which('ffprobe') or ffprobe
    decoded = subprocess.run([ffmpeg, '-v', 'error', '-i', str(out), '-f', 'null', '-'],
                             capture_output=True, text=True)
    info = {}
    try:
        pr = subprocess.run([ffprobe, '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                             'stream=width,height,refs,has_b_frames', '-of', 'json', str(out)],
                            capture_output=True, text=True)
        info = json.loads(pr.stdout)['streams'][0]
    except (OSError, ValueError, KeyError, IndexError):
        pass

    checks = [
        ('STREAM is sent first', r['first'] == ep.EP_STREAM),
        ('STREAM says 1920x1080 H.264', r['stream'] == (1920, 1080, 0)),
        ('every frame arrived (%d sent, %d received)' % (stats['sent'], r['video']),
         r['video'] == stats['sent'] and r['video'] >= a.frames * 0.95),
        ('keyframes present (%d)' % r['keys'], r['keys'] >= 1),
        ('keyframe flag matches real IDR pictures', r['key_mismatch'] == 0),
        ('every picture starts with an AUD, keyframes carry SPS', r['malformed'] == 0),
        ('stream decodes without errors', decoded.returncode == 0 and not decoded.stderr.strip()),
        ('decodes as 1920x1080', info.get('width') == 1920 and info.get('height') == 1080),
        ('one reference frame', str(info.get('refs')) == '1'),
        ('no B-frames', str(info.get('has_b_frames')) == '0'),
    ]
    for name, ok in checks:
        print(('PASS  ' if ok else 'FAIL  ') + name)
    good = all(ok for _n, ok in checks)
    print('selftest: %s' % ('PASS' if good else 'FAIL'))
    return 0 if good else 1


if __name__ == '__main__':
    sys.exit(main())
