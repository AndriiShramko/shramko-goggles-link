"""Malformed and edge-case Eyepiece messages against the simulator bridge (test tool, run by sanitize.sh).

Usage: python3 fuzz_client.py <eyepiece-pc folder> <port>

The port has no default: 42420 is the goggles' port, which `adb forward` maps to the PC, and this must never
reach real goggles. Each case opens its own connection, sends something broken or unusual, and closes. After every case the bridge must
still accept a connection and answer within FUZZ_ALIVE_S seconds (default 5): EP_INFO arrives, and a PING gets
a PONG. Exit 1 if it stops answering.
The last case is EP_OP_QUIT: the bridge ends on it. The bytes are the same in every run (seeded).

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import os
import random
import socket
import struct
import sys
import time

if len(sys.argv) != 3 or not sys.argv[2].isdigit() or sys.argv[2] == '42420':
    sys.exit('usage: fuzz_client.py <eyepiece-pc folder> <port, not 42420>')
sys.path.insert(0, sys.argv[1])          # eyepiece-pc folder
import ep_protocol as ep  # noqa: E402

PORT = int(sys.argv[2])
ALIVE_S = float(os.environ.get('FUZZ_ALIVE_S') or 5)   # sanitize.sh gives ThreadSanitizer's slow build 30
rnd = random.Random(1234)


def conn():
    s = socket.create_connection(('127.0.0.1', PORT), timeout=5)
    s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    return s


def alive():
    """Connect, wait for EP_INFO, ping, wait for EP_PONG."""
    for _ in range(50):
        try:
            s = conn()
            break
        except OSError:
            time.sleep(0.1)
    else:
        return False
    r, got_info, got_pong, t0 = ep.Reader(), False, False, time.time()
    s.sendall(ep.ping_msg(1234))
    s.settimeout(0.5)
    while time.time() - t0 < ALIVE_S and not (got_info and got_pong):
        try:
            data = s.recv(65536)
        except socket.timeout:
            continue
        if not data:
            break
        for mtype, _, payload in r.feed(data):
            got_info |= mtype == ep.EP_INFO
            got_pong |= mtype == ep.EP_PONG
    s.close()
    return got_info and got_pong


def au(n, nal=0x65):
    return b'\x00\x00\x00\x01\x09\xf0' + b'\x00\x00\x00\x01' + bytes([nal]) + rnd.randbytes(max(0, n - 11))


def send_and_close(parts, linger_reset=False, pause=0.05):
    s = conn()
    for p in parts:
        try:
            s.sendall(p)
        except OSError:
            break
        time.sleep(pause)
    if linger_reset:                     # abortive close (RST), like a killed sender
        s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack('ii', 1, 0))
    s.close()


H = ep.header


def random_headers(n):
    """n messages of random type, flags and length (0-63) with exactly that many random payload bytes, so the
    bridge parses every one. No EP_CTRL: a random EP_OP_QUIT would end the bridge in the middle of the cases."""
    out = []
    while len(out) < n:
        mtype = rnd.randrange(256)
        if mtype == ep.EP_CTRL:
            continue
        length = rnd.randrange(64)
        out.append(H(mtype, length, rnd.randrange(256)) + rnd.randbytes(length))
    return out

STREAM = ep.stream_msg(1920, 1080, 100)
cases = {
    'random bytes': [rnd.randbytes(4096)],
    'bad magic then valid': [b'XX' + rnd.randbytes(30), STREAM, ep.video_msg(au(3000), 1, True)],
    'video len 0': [STREAM, H(ep.EP_VIDEO, 0, ep.EP_FLAG_KEY)],
    'video len 5 (< ep_video_t)': [STREAM, H(ep.EP_VIDEO, 5, ep.EP_FLAG_KEY) + b'\x00' * 5],
    'video meta only (12 bytes)': [STREAM, H(ep.EP_VIDEO, 12, ep.EP_FLAG_KEY) + b'\x00' * 12],
    'video before stream': [ep.video_msg(au(3000), 1, True)],
    'video len > max': [STREAM, H(ep.EP_VIDEO, ep.EP_MAX_PAYLOAD + 1, 1) + b'\x00' * 64],
    'video len = max, truncated': [STREAM, H(ep.EP_VIDEO, ep.EP_MAX_PAYLOAD, 1) + b'\x00' * 100000],
    'video len = max, complete': [STREAM, ep.video_msg(au(ep.EP_MAX_PAYLOAD - 12), 1, True)],
    'header split in bytes': [bytes([b]) for b in (STREAM + ep.video_msg(au(500), 1, True))[:40]],
    'stream 0x0': [ep.stream_msg(0, 0, 100), ep.video_msg(au(3000), 1, True)],
    'stream 65535x65535 fps 0': [ep.stream_msg(65535, 65535, 0), ep.video_msg(au(3000), 1, True)],
    'stream 2304x1296 then video': [ep.stream_msg(2304, 1296, 100), ep.video_msg(au(3000), 1, True)],
    'stream short payload': [H(ep.EP_STREAM, 2) + b'\x00\x00'],
    'ctrl empty': [H(ep.EP_CTRL, 0)],
    'ctrl unknown op': [ep.ctrl_msg(200, 7)],
    'ctrl pacing no arg': [ep.ctrl_msg(ep.EP_OP_PACING)],
    'ctrl pacing 255': [ep.ctrl_msg(ep.EP_OP_PACING, 255), STREAM]
    + [ep.video_msg(au(2000, 0x65 if i % 10 == 0 else 0x01), i + 1, i % 10 == 0) for i in range(200)],
    'ctrl pacing 1, nonref flood': [ep.ctrl_msg(ep.EP_OP_PACING, 1), STREAM]
    + [ep.video_msg(au(2000, 0x65 if i == 0 else 0x01), i + 1, i == 0) for i in range(300)],
    'ctrl latch on/off/on': [ep.ctrl_msg(ep.EP_OP_LATCH, 1), ep.ctrl_msg(ep.EP_OP_LATCH, 0),
                             ep.ctrl_msg(ep.EP_OP_LATCH, 1), STREAM, ep.video_msg(au(3000), 1, True)],
    'ctrl quit': [ep.ctrl_msg(ep.EP_OP_QUIT)],
    'view short': [H(ep.EP_VIEW, 3) + b'\x00\x00\x00'],
    'view NaN/inf': [ep.stream_msg(2304, 1296, 100),
                     H(ep.EP_VIEW, 24) + struct.pack('<Qffff', 1, float('nan'), float('inf'), float('-inf'), 0.0),
                     ep.video_msg(au(3000), 1, True)],
    'view huge ppd': [ep.stream_msg(2304, 1296, 100), ep.view_msg(1, 1e30, -1e30, 1e30, 1e30),
                      ep.video_msg(au(3000), 1, True)],
    'unknown types': [H(t, 4) + b'abcd' for t in (0x00, 0x06, 0x7f, 0x80, 0x89, 0xff)],
    'ping short': [H(ep.EP_PING, 3) + b'abc'],
    'random headers': random_headers(200),
    'abortive close mid AU': [STREAM, H(ep.EP_VIDEO, 300000, 1) + b'\x00' * 50000],
}

cases['ctrl quit'] = cases.pop('ctrl quit')     # last: the bridge exits on it

if __name__ == '__main__':
    bad = []
    if not alive():
        print('bridge not answering before the cases')
        sys.exit(1)
    for name, parts in cases.items():
        try:
            send_and_close(parts, linger_reset=name.startswith('abortive'),
                           pause=0.0 if len(parts) > 50 else 0.05)
        except OSError as e:
            print('  %-32s send: %s' % (name, e))
        time.sleep(0.3)
        ok = alive()
        print('  %-32s %s' % (name, 'alive' if ok else 'NOT ANSWERING'))
        if not ok and name != 'ctrl quit':
            bad.append(name)
    print('fuzz: %d cases, %d broke the bridge' % (len(cases), len(bad)))
    sys.exit(1 if bad else 0)
