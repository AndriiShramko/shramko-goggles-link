"""orchestrator/adbhost.py against a fake adbd: handshake, auth, streams, flow control, USB framing.

The fake device keeps the rules a real adbd and USB stack would enforce: header and payload arrive as
separate transfers, a payload that fills whole 512-byte packets is followed by a zero-length packet,
checksums are checked while the device speaks the old protocol version, and a second write on a stream
before the device's OKAY is a protocol error. The signature is also checked with openssl when it is
installed (an implementation that is not this one). Nothing here opens USB or talks to a real device.
"""
import base64
import importlib.util
import os
import queue
import random
import shutil
import socket
import struct
import subprocess
import threading
import time

import pytest

import adbhost as ah
import ep_protocol as ep

# ----------------------------------------------------------------------------------- test keys (2048 bit)

_SMALL = [p for p in range(3, 2000, 2) if all(p % q for q in range(3, int(p ** 0.5) + 1, 2))]


def _probable_prime(n, rng, rounds=24):
    if any(n % p == 0 for p in _SMALL):
        return n in _SMALL
    d, r = n - 1, 0
    while d % 2 == 0:
        d //= 2
        r += 1
    for _ in range(rounds):
        x = pow(rng.randrange(2, n - 2), d, n)
        if x in (1, n - 1):
            continue
        for _ in range(r - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def _prime(bits, rng):
    while True:
        c = rng.getrandbits(bits) | (1 << (bits - 1)) | (1 << (bits - 2)) | 1
        if _probable_prime(c, rng):
            return c


def _der_len(n):
    if n < 0x80:
        return bytes([n])
    b = n.to_bytes((n.bit_length() + 7) // 8, 'big')
    return bytes([0x80 | len(b)]) + b


def _der(tag, body):
    return bytes([tag]) + _der_len(len(body)) + body


def _der_int(v):
    b = v.to_bytes(v.bit_length() // 8 + 1, 'big')      # a leading zero keeps it positive
    return _der(0x02, b)


def _pem(kind, der):
    b64 = base64.b64encode(der).decode()
    return '-----BEGIN %s-----\n%s\n-----END %s-----\n' % (kind, '\n'.join(b64[i:i + 64] for i in range(0, len(b64), 64)), kind)


@pytest.fixture(scope='module')
def key_parts():
    rng = random.Random(20261204)
    e = 65537
    while True:
        p, q = _prime(1024, rng), _prime(1024, rng)
        phi = (p - 1) * (q - 1)
        if p != q and phi % e and (p * q).bit_length() == 2048:
            break
    n, d = p * q, pow(e, -1, phi)
    pkcs1 = _der(0x30, b''.join(_der_int(v) for v in (0, n, e, d, p, q, d % (p - 1), d % (q - 1), pow(q, -1, p))))
    alg = _der(0x30, _der(0x06, bytes.fromhex('2a864886f70d010101')) + b'\x05\x00')
    pkcs8 = _der(0x30, _der_int(0) + alg + _der(0x04, pkcs1))
    return dict(n=n, e=e, d=d, pkcs1=_pem('RSA PRIVATE KEY', pkcs1), pkcs8=_pem('PRIVATE KEY', pkcs8))


@pytest.fixture(scope='module')
def key(key_parts):
    return ah.RsaKey.from_pem(key_parts['pkcs8'])


def verify_sig(n, e, token, sig):
    em = pow(int.from_bytes(sig, 'big'), e, n).to_bytes(256, 'big')
    t = bytes.fromhex('3021300906052b0e03021a05000414') + token
    return em == b'\x00\x01' + b'\xff' * (256 - len(t) - 3) + b'\x00' + t


# ------------------------------------------------------------------------------------------ fake adbd

class FakeUsb:
    """The host side of a fake USB link: each write() is one transfer to the device, read() gets one
    transfer from it; a transfer longer than the read is an overflow, as on a real bulk endpoint."""

    max_packet = 512
    kind = 'fake'

    def __init__(self):
        self.to_dev = queue.Queue()
        self.to_host = queue.Queue()
        self.closed = False
        self.pending = b''

    def write(self, data, timeout_ms=5000):
        if self.closed:
            raise ah.AdbError('closed')
        self.to_dev.put((time.perf_counter(), bytes(data)))
        if data and len(data) % self.max_packet == 0:
            self.to_dev.put((time.perf_counter(), b''))     # as the real transports do

    def read(self, length, timeout_ms):
        if not self.pending:
            try:
                self.pending = self.to_host.get(timeout=timeout_ms / 1000.0)
            except queue.Empty:
                return b''
            if self.pending is None:
                raise ah.AdbError('device gone')
        if len(self.pending) > length:                      # the host must read header and payload apart
            raise ah.AdbError('overflow: a %d-byte transfer into a %d-byte read' % (len(self.pending), length))
        out, self.pending = self.pending, b''
        return out

    def close(self):
        self.closed = True


class FakeAdbd(threading.Thread):
    """Device side. auth: 'none' | 'key' (accepts signatures of `known`) | 'pubkey' (accepts any public
    key) | 'never'. Services: exec:cat (echo), sink (swallows), exec:true (opens and closes at once)."""

    def __init__(self, usb, auth='none', known=None, version=ah.A_VERSION_SKIP_CHECKSUM, maxdata=256 * 1024,
                 okay_delay=0.0):
        super().__init__(daemon=True)
        self.usb, self.auth, self.known = usb, auth, known
        self.version, self.maxdata, self.okay_delay = version, maxdata, okay_delay
        self.errors = []
        self.log = []                                       # (command name, arg0, arg1, len)
        self.streams = {}                                   # device id -> dict
        self.next_id = 100
        self.pubkey = None
        self.sink = bytearray()
        self.connected = threading.Event()
        self.token = os.urandom(20)
        self.start()

    def send(self, cmd, a0, a1, data=b''):
        check = ah.checksum(data) if self.version < ah.A_VERSION_SKIP_CHECKSUM else 0
        self.usb.to_host.put(struct.pack('<6I', cmd, a0, a1, len(data), check, cmd ^ 0xFFFFFFFF))
        if data:
            self.usb.to_host.put(bytes(data))

    def take(self):
        item = self.usb.to_dev.get()
        if item is None:
            raise EOFError
        self.t_take, b = item                               # when the host wrote it
        return b

    def run(self):
        try:
            while True:
                hdr = self.take()
                if len(hdr) != 24:
                    self.errors.append('header transfer of %d bytes' % len(hdr))
                    return
                cmd, a0, a1, n, check, magic = struct.unpack('<6I', hdr)
                t_hdr = self.t_take
                if magic != cmd ^ 0xFFFFFFFF:
                    self.errors.append('bad magic')
                    return
                data = b''
                while len(data) < n:
                    data += self.take()
                if len(data) != n:
                    self.errors.append('payload of %d bytes for length %d' % (len(data), n))
                if n and n % 512 == 0:
                    if self.take() != b'':
                        self.errors.append('no zero-length packet after %d bytes' % n)
                if self.version < ah.A_VERSION_SKIP_CHECKSUM and check != ah.checksum(data):
                    self.errors.append('checksum %08x != %08x on %s' % (check, ah.checksum(data), ah.NAMES[cmd]))
                self.log.append((ah.NAMES.get(cmd), a0, a1, n))
                self.t_hdr = t_hdr
                self.handle(cmd, a0, a1, data)
        except EOFError:
            pass

    def cnxn(self):
        self.send(ah.A_CNXN, self.version, self.maxdata, b'device::ro.product.model=fake;features=shell_v2\0')
        self.connected.set()

    def handle(self, cmd, a0, a1, data):
        if cmd == ah.A_CNXN:
            if not data.startswith(b'host::') or a0 < ah.A_VERSION_MIN:
                self.errors.append('bad CNXN %r' % data)
            if self.auth == 'none':
                self.cnxn()
            else:
                self.send(ah.A_AUTH, ah.AUTH_TOKEN, 0, self.token)
        elif cmd == ah.A_AUTH and a0 == ah.AUTH_SIGNATURE:
            if self.auth == 'key' and verify_sig(self.known[0], self.known[1], self.token, data):
                self.cnxn()
            else:
                self.token = os.urandom(20)
                self.send(ah.A_AUTH, ah.AUTH_TOKEN, 0, self.token)
        elif cmd == ah.A_AUTH and a0 == ah.AUTH_RSAPUBLICKEY:
            self.pubkey = data
            if self.auth == 'pubkey':
                self.cnxn()
        elif cmd == ah.A_OPEN:
            dest = data.rstrip(b'\0').decode()
            if dest == 'exec:cat >/dev/null':
                dest = 'sink'
            if dest not in ('exec:cat', 'sink', 'exec:true', 'tcp:42420'):
                self.send(ah.A_CLSE, 0, a0)
                return
            my = self.next_id
            self.next_id += 1
            self.streams[my] = dict(host=a0, dest=dest, unacked=False, out=[], ep=ep.Reader())
            self.send(ah.A_OKAY, my, a0)
            if dest == 'exec:true':
                self.send(ah.A_CLSE, my, a0)
                del self.streams[my]
        elif cmd == ah.A_WRTE:
            s = self.streams.get(a1)
            if s is None or s['host'] != a0:
                self.errors.append('WRTE on an unknown stream %d/%d' % (a0, a1))
                return
            if self.t_hdr < s.get('t_okay', 0.0):           # written before the OKAY of the last one went out
                self.errors.append('a second WRTE before the OKAY of the first')
            if s['dest'] == 'sink':
                self.sink += data
            elif s['dest'] == 'tcp:42420':                  # the receiver: EP_PING -> EP_PONG
                for mtype, _flags, payload in s['ep'].feed(data):
                    if mtype == ep.EP_PING:
                        body = payload[:8] + struct.pack('<Q', 123)
                        s['out'].append(ep.header(ep.EP_PONG, len(body)) + body)
            else:
                s['out'].append(data)
            if self.okay_delay:
                time.sleep(self.okay_delay)
            s['t_okay'] = time.perf_counter()
            self.send(ah.A_OKAY, a1, a0)
            self.flush(a1)
        elif cmd == ah.A_OKAY:
            s = self.streams.get(a1)
            if s is not None:
                if not s['unacked']:
                    self.errors.append('OKAY for no write')
                s['unacked'] = False
                self.flush(a1)
        elif cmd == ah.A_CLSE:
            s = self.streams.pop(a1, None)
            if s is not None:
                self.send(ah.A_CLSE, a1, a0)

    def flush(self, my):
        s = self.streams[my]
        if s['out'] and not s['unacked']:
            chunk = s['out'].pop(0)
            s['unacked'] = True                             # the device waits for the host's OKAY too
            self.send(ah.A_WRTE, my, s['host'], chunk)

    def stop(self):
        self.usb.to_dev.put(None)
        self.usb.to_host.put(None)


def connected(auth='none', key=None, **kw):
    usb = FakeUsb()
    dev = FakeAdbd(usb, auth=auth, **kw)
    conn = ah.AdbConnection(usb, key=key, timeout=3.0, auth_timeout=1.0)
    conn.connect()
    return conn, dev


# ------------------------------------------------------------------------------------------------ tests

def test_header_roundtrip_and_checks():
    h = ah.pack(ah.A_WRTE, 1, 2, b'abc')
    assert len(h) == 24 and ah.unpack(h) == (ah.A_WRTE, 1, 2, 3, 294)
    assert ah.unpack(ah.pack(ah.A_OKAY, 1, 2, b'abc', check=False))[4] == 0
    with pytest.raises(ah.AdbError):
        ah.unpack(h[:20] + b'\0\0\0\0')                     # bad magic
    with pytest.raises(ah.AdbError):
        ah.unpack(h[:23])
    assert isinstance(ah.AdbError('x'), OSError)            # a sender treats it like a lost socket


def test_key_formats_and_signature(key_parts, key):
    k1 = ah.RsaKey.from_pem(key_parts['pkcs1'])
    assert (key.n, key.e, key.d) == (k1.n, k1.e, k1.d) == (key_parts['n'], key_parts['e'], key_parts['d'])
    token = bytes(range(20))
    sig = key.sign_token(token)
    assert len(sig) == 256 and verify_sig(key.n, key.e, token, sig)
    with pytest.raises(ah.AdbError):
        key.sign_token(b'short')
    with pytest.raises(ValueError):
        ah.RsaKey.from_pem('-----BEGIN PUBLIC KEY-----\nAAAA\n-----END PUBLIC KEY-----\n')


def test_android_public_key_format(key):
    blob = key.android_pubkey('me@pc')
    assert blob.endswith(b' me@pc\0')
    raw = base64.b64decode(blob.split(b' ')[0])
    assert len(raw) == 4 + 4 + 256 + 256 + 4
    words, n0inv = struct.unpack_from('<II', raw)
    n = int.from_bytes(raw[8:264], 'little')
    rr = int.from_bytes(raw[264:520], 'little')
    e = struct.unpack_from('<I', raw, 520)[0]
    assert words == 64 and n == key.n and e == key.e
    assert (n0inv * key.n) % (1 << 32) == (1 << 32) - 1     # n0inv = -1 / n mod 2^32
    assert rr == pow(2, 4096, key.n)                          # R^2 mod n with R = 2^2048


@pytest.mark.skipif(shutil.which('openssl') is None, reason='no openssl')
def test_signature_verifies_with_openssl(tmp_path):
    k = tmp_path / 'k.pem'
    r = subprocess.run(['openssl', 'genpkey', '-algorithm', 'RSA', '-pkeyopt', 'rsa_keygen_bits:2048', '-out', str(k)],
                       capture_output=True, timeout=60)
    assert r.returncode == 0, r.stderr
    subprocess.run(['openssl', 'pkey', '-in', str(k), '-pubout', '-out', str(tmp_path / 'pub.pem')],
                   check=True, capture_output=True, timeout=60)
    token = os.urandom(20)
    (tmp_path / 'token').write_bytes(token)
    (tmp_path / 'sig').write_bytes(ah.RsaKey.from_pem(k.read_text()).sign_token(token))
    r = subprocess.run(['openssl', 'pkeyutl', '-verify', '-pubin', '-inkey', str(tmp_path / 'pub.pem'),
                        '-pkeyopt', 'digest:sha1', '-in', str(tmp_path / 'token'), '-sigfile', str(tmp_path / 'sig')],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and 'Verified Successfully' in r.stdout, (r.stdout, r.stderr)


def test_connect_without_auth_and_echo():
    conn, dev = connected()
    assert conn.device_banner.startswith(b'device::') and conn.max_payload == 256 * 1024
    s = conn.open('exec:cat')
    s.settimeout(2)
    for size in (1, 511, 512, 1024, 40000):                  # 512 and 1024: whole packets -> ZLP
        data = os.urandom(size)
        s.sendall(data)
        got = b''
        while len(got) < size:
            got += s.recv(size - len(got))
        assert got == data
    assert len(s.ack_ms) == 5 and all(ms >= 0 for ms in s.ack_ms)
    conn.close()
    dev.stop()
    assert not dev.errors, dev.errors


def test_auth_with_a_known_key(key):
    conn, dev = connected(auth='key', key=key, known=(key.n, key.e))
    assert [m[0] for m in dev.log[:2]] == ['CNXN', 'AUTH'] and dev.pubkey is None
    conn.close()
    dev.stop()
    assert not dev.errors


def test_auth_sends_the_public_key_when_the_signature_is_refused(key):
    conn, dev = connected(auth='pubkey', key=key)
    assert dev.pubkey == key.android_pubkey()
    conn.close()
    dev.stop()


def test_auth_never_accepted_times_out(key):
    usb = FakeUsb()
    dev = FakeAdbd(usb, auth='never')
    conn = ah.AdbConnection(usb, key=key, timeout=3.0, auth_timeout=0.5)
    t0 = time.monotonic()
    with pytest.raises(socket.timeout):
        conn.connect()
    assert time.monotonic() - t0 < 2.5
    dev.stop()


def test_auth_without_a_key_is_refused():
    usb = FakeUsb()
    dev = FakeAdbd(usb, auth='key', known=(3, 3))
    with pytest.raises(ah.AdbError, match='no adb key'):
        ah.AdbConnection(usb, key=None, timeout=2.0).connect()
    dev.stop()


def test_old_protocol_version_gets_checksums():
    conn, dev = connected(version=ah.A_VERSION_MIN, maxdata=4096)
    assert conn.version == ah.A_VERSION_MIN and conn.max_payload == 4096
    s = conn.open('sink')
    data = os.urandom(10000)                                  # 3 writes of at most 4096 bytes
    s.sendall(data)
    deadline = time.monotonic() + 2
    while len(dev.sink) < len(data) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert bytes(dev.sink) == data
    assert [m[3] for m in dev.log if m[0] == 'WRTE'] == [4096, 4096, 1808]
    conn.close()
    dev.stop()
    assert not dev.errors, dev.errors


def test_one_write_in_flight_until_okay():
    conn, dev = connected(okay_delay=0.03)
    s = conn.open('sink')
    t0 = time.perf_counter()
    for _ in range(5):
        s.sendall(b'x' * 1000)
    s.sendall(b'y')                                           # waits for the OKAY of the fifth
    assert time.perf_counter() - t0 >= 5 * 0.03 * 0.9
    conn.close()
    dev.stop()
    assert not dev.errors, dev.errors
    assert len(s.ack_ms) >= 5 and min(s.ack_ms) >= 25


def test_open_refused_and_closed_by_the_device():
    conn, dev = connected()
    with pytest.raises(ah.AdbError, match='refused'):
        conn.open('tcp:1')
    s = conn.open('exec:true')
    s.settimeout(1)
    assert s.recv(10) == b''                                  # EOF, like a socket
    with pytest.raises(OSError):
        s.sendall(b'x')
    conn.close()
    dev.stop()


def test_link_loss_ends_every_stream():
    conn, dev = connected()
    s = conn.open('exec:cat')
    s.settimeout(2)
    dev.stop()                                                # the device disappears
    deadline = time.monotonic() + 2
    while not conn.dead and time.monotonic() < deadline:
        time.sleep(0.01)
    assert conn.dead
    assert s.recv(10) == b''
    with pytest.raises(OSError):
        s.sendall(b'x')
    conn.close()


def test_read_timeout_is_a_socket_timeout():
    conn, dev = connected()
    s = conn.open('exec:cat')
    s.settimeout(0.2)
    t0 = time.monotonic()
    with pytest.raises(socket.timeout):
        s.recv(10)
    assert 0.15 <= time.monotonic() - t0 < 1.0
    conn.close()
    dev.stop()


def test_libusb_transport_sends_a_zero_length_packet_after_whole_packets():
    writes = []

    class Ep:
        wMaxPacketSize = 512

        def write(self, data, timeout):
            writes.append(len(data))

    t = ah.LibusbTransport(None, None, Ep(), Ep())
    for n in (24, 512, 513, 1024, 0):
        t.write(b'\0' * n)
    assert writes == [24, 512, 0, 513, 1024, 0, 0]


# ------------------------------------------------------------------------------- tools/adbhost/bench.py

def _bench():
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools', 'adbhost', 'bench.py')
    spec = importlib.util.spec_from_file_location('adbhost_bench', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeAdbServer(threading.Thread):
    """The adb server's smart socket: host:transport-usb, then exec:cat (echo) or exec:cat >/dev/null."""

    def __init__(self, device=True):
        super().__init__(daemon=True)
        self.srv = socket.socket()
        self.srv.bind(('127.0.0.1', 0))
        self.srv.listen(8)
        self.port = self.srv.getsockname()[1]
        self.device = device
        self.requests = []
        self.start()

    def run(self):
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self.serve, args=(c,), daemon=True).start()

    @staticmethod
    def _exact(c, n):
        out = b''
        while len(out) < n:
            b = c.recv(n - len(out))
            if not b:
                raise EOFError
            out += b
        return out

    def serve(self, c):
        try:
            for _ in range(2):
                req = self._exact(c, int(self._exact(c, 4), 16)).decode()
                self.requests.append(req)
                if req.startswith('host:transport') and not self.device:
                    msg = b'no devices/emulators found'
                    c.sendall(b'FAIL%04x' % len(msg) + msg)
                    return
                c.sendall(b'OKAY')
            echo = req == 'exec:cat'
            while True:
                b = c.recv(65536)
                if not b:
                    return
                if echo:
                    c.sendall(b)
        except (EOFError, OSError):
            pass
        finally:
            c.close()


def test_bench_through_the_own_host_and_the_server():
    bench = _bench()
    conn, dev = connected()
    own = bench.run(conn.open, rounds=20, frame_kb=8, seconds=0.3, log=lambda s: None)
    conn.close()
    dev.stop()
    assert not dev.errors, dev.errors
    assert own['echo_64B_ms']['n'] == 20 and own['echo_frame_ms']['n'] == 20
    assert own['upload']['frames'] > 0 and own['upload']['write_to_okay_ms']['n'] > 0
    assert len(dev.sink) == own['upload']['frames'] * 8 * 1024

    srv = FakeAdbServer()
    via_server = bench.run(lambda svc: bench.ServerStream(svc, port=srv.port), rounds=20, frame_kb=8, seconds=0.3,
                           log=lambda s: None)
    assert via_server['echo_frame_ms']['n'] == 20 and via_server['upload']['MB_per_s'] > 0
    assert srv.requests[:2] == ['host:transport-usb', 'exec:cat']
    assert 'exec:cat >/dev/null' in srv.requests


def test_bench_ep_ping_through_the_receiver_port():
    bench = _bench()
    conn, dev = connected()
    r = bench.ep_ping(conn.open, 15)
    conn.close()
    dev.stop()
    assert r['n'] == 15 and r['max'] < 2000
    assert not dev.errors, dev.errors


def test_bench_server_refusal_is_reported():
    bench = _bench()
    srv = FakeAdbServer(device=False)
    with pytest.raises(ah.AdbError, match='no devices'):
        bench.ServerStream('exec:cat', port=srv.port)
