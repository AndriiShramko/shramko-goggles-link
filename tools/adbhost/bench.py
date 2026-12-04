"""Compare the two ways to the goggles' adbd: through the adb server (as every session does today) and
through orchestrator/adbhost.py (own ADB host on the USB interface, low-latency plan phase 3b).

Both paths use the same adbd service, so only the PC side differs:
  echo     round trip of a small message and of a frame-size message through `exec:cat` (cat on the
           goggles sends every byte back): p50 / p95 / max in ms
  upload   frame-size writes into `exec:cat >/dev/null` for --seconds: MB/s and ms per frame
  ep-ping  (--ep-ping, only while the receiver runs and no sender is connected) EP_PING -> EP_PONG
           round trips through the receiver's own port tcp:42420

    python tools/adbhost/bench.py --via server            # the adb server must run (it does after `adb devices`)
    adb kill-server
    python tools/adbhost/bench.py --via own               # own host: the adb server must NOT run
    adb start-server

It runs `cat` on the goggles and writes nothing there. The goggles must be in ADB mode. --via own needs
the adb key adb.exe uses (~/.android/adbkey) when the goggles ask for authorization. Nothing in the
sender uses the own host; this decides whether that is worth building (plan: 0.5-1.5 ms per frame
expected, to be measured). Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import argparse
import json
import os
import socket
import statistics
import struct
import sys
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
for _p in (REPO / 'orchestrator', REPO / 'eyepiece-pc'):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import adbhost  # noqa: E402

ADB_PORT = 5037


class ServerStream:
    """A service on the device through the adb server's smart socket (host:transport-usb, then the service)."""

    def __init__(self, service, serial=None, port=ADB_PORT, timeout=10.0):
        self.sock = socket.create_connection(('127.0.0.1', port), timeout=timeout)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self._request('host:transport:%s' % serial if serial else 'host:transport-usb')
        self._request(service)

    def _request(self, text):
        b = text.encode('utf-8')
        self.sock.sendall(b'%04x' % len(b) + b)
        status = self._exact(4)
        if status != b'OKAY':
            n = int(self._exact(4), 16) if status == b'FAIL' else 0
            msg = self._exact(n).decode('utf-8', 'replace') if n else status.decode('ascii', 'replace')
            raise adbhost.AdbError('adb server refused %r: %s' % (text, msg))

    def _exact(self, n):
        out = b''
        while len(out) < n:
            b = self.sock.recv(n - len(out))
            if not b:
                raise adbhost.AdbError('adb server closed the connection')
            out += b
        return out

    def settimeout(self, t):
        self.sock.settimeout(t)

    def sendall(self, data):
        self.sock.sendall(data)

    def recv(self, n):
        return self.sock.recv(n)

    def close(self):
        self.sock.close()


def _pct(values):
    if not values:
        return None
    v = sorted(values)
    return {'n': len(v), 'p50': round(statistics.median(v), 3), 'p95': round(v[min(len(v) - 1, int(len(v) * 0.95))], 3),
            'max': round(v[-1], 3)}


def _recv_exact(s, n):
    out = bytearray()
    while len(out) < n:
        b = s.recv(n - len(out))
        if not b:
            raise adbhost.AdbError('stream closed after %d of %d bytes' % (len(out), n))
        out += b
    return bytes(out)


def echo(open_stream, size, rounds):
    """Round trips of `size` bytes through exec:cat, in ms."""
    s = open_stream('exec:cat')
    s.settimeout(10)
    try:
        times = []
        for i in range(rounds + 2):
            msg = os.urandom(size)
            t0 = time.perf_counter()
            s.sendall(msg)
            if _recv_exact(s, size) != msg:
                raise adbhost.AdbError('echo returned other bytes')
            if i >= 2:                                       # the first two warm the path up
                times.append((time.perf_counter() - t0) * 1000.0)
        return _pct(times)
    finally:
        s.close()


def upload(open_stream, size, seconds):
    """Frame-size writes into a sink on the goggles: MB/s and ms per frame."""
    s = open_stream('exec:cat >/dev/null')
    s.settimeout(10)
    try:
        frame = os.urandom(size)
        n = 0
        t0 = time.perf_counter()
        per = []
        while time.perf_counter() - t0 < seconds:
            t = time.perf_counter()
            s.sendall(frame)
            per.append((time.perf_counter() - t) * 1000.0)
            n += 1
        dt = time.perf_counter() - t0
        out = {'frames': n, 'MB_per_s': round(n * size / dt / 1e6, 2), 'write_ms': _pct(per)}
        acks = getattr(s, 'ack_ms', None)
        if acks:
            out['write_to_okay_ms'] = _pct(list(acks))       # own host: adbd accepted the frame
        return out
    finally:
        s.close()


def ep_ping(open_stream, rounds):
    """EP_PING -> EP_PONG round trips through the receiver's port (receiver running, no sender)."""
    import ep_protocol as ep
    s = open_stream('tcp:%d' % ep.EP_PORT)
    s.settimeout(5)
    rd = ep.Reader()
    times = []
    stop = threading.Event()
    pongs = {}

    def reader():
        while not stop.is_set():
            try:
                b = s.recv(1 << 16)
            except (OSError, socket.timeout):
                continue
            if not b:
                return
            for mtype, _flags, payload in rd.feed(b):
                if mtype == ep.EP_PONG and len(payload) >= 8:
                    pongs[struct.unpack_from('<Q', payload)[0]] = time.perf_counter()
    th = threading.Thread(target=reader, daemon=True)
    th.start()
    try:
        for _ in range(rounds):
            t_us = int(time.perf_counter() * 1e6)
            t0 = time.perf_counter()
            s.sendall(ep.ping_msg(t_us))
            deadline = t0 + 2.0
            while t_us not in pongs and time.perf_counter() < deadline:
                time.sleep(0.0002)
            if t_us in pongs:
                times.append((pongs[t_us] - t0) * 1000.0)
            time.sleep(0.01)
    finally:
        stop.set()
        s.close()
    return _pct(times)


def run(open_stream, rounds=200, frame_kb=40, seconds=5.0, with_ep=False, log=print):
    res = {}
    if with_ep:                     # first: the watchdog stops a receiver without a client after about 20 s
        log('EP_PING through tcp:42420 x %d ...' % rounds)
        res['ep_ping_ms'] = ep_ping(open_stream, rounds)
    log('echo 64 B x %d ...' % rounds)
    res['echo_64B_ms'] = echo(open_stream, 64, rounds)
    log('echo %d KB x %d ...' % (frame_kb, rounds))
    res['echo_frame_ms'] = echo(open_stream, frame_kb * 1024, rounds)
    log('upload %d KB frames for %.0f s ...' % (frame_kb, seconds))
    res['upload'] = upload(open_stream, frame_kb * 1024, seconds)
    return res


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    p.add_argument('--via', choices=('server', 'own'), required=True)
    p.add_argument('--serial', help='adb serial (server mode; default: the only USB device)')
    p.add_argument('--key', help='adb private key (own mode; default ~/.android/adbkey)')
    p.add_argument('--rounds', type=int, default=200)
    p.add_argument('--frame-kb', type=int, default=40)
    p.add_argument('--seconds', type=float, default=5.0)
    p.add_argument('--ep-ping', action='store_true', help='also EP_PING through the running receiver')
    p.add_argument('--json', help='write the result here too')
    a = p.parse_args(argv)
    conn = None
    try:
        if a.via == 'server':
            def open_stream(service):
                return ServerStream(service, serial=a.serial)
        else:
            conn = adbhost.connect(a.key, log=print)
            print('own host: %s, max payload %d, protocol %08x' % (conn.device_banner[:80].decode('utf-8', 'replace'),
                                                                   conn.max_payload, conn.version))

            def open_stream(service):
                return conn.open(service)
        res = run(open_stream, a.rounds, a.frame_kb, a.seconds, a.ep_ping)
    except ConnectionRefusedError:
        raise SystemExit('no adb server on 127.0.0.1:%d (start it: adb start-server)' % ADB_PORT)
    except adbhost.AdbError as e:
        raise SystemExit('%s: %s' % (a.via, e))
    finally:
        if conn is not None:
            conn.close()
    res = {'via': a.via, 'frame_kb': a.frame_kb, **res}
    print(json.dumps(res, indent=2))
    if a.json:
        Path(a.json).write_text(json.dumps(res, indent=2), encoding='utf-8')
    return res


if __name__ == '__main__':
    main()
