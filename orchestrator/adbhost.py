"""Experimental ADB host: talk to the goggles' adbd over USB without adb.exe (low-latency plan, phase 3b).

Today every picture goes PC loopback -> adb.exe (forward) -> USB -> adbd -> goggles loopback -> bridge.
With this module a program can open the bridge's port (or any adbd service) on the USB link itself:
one process hop and one socket fewer on the PC. It is a measuring and test tool for now. Nothing in
the sender or the launcher uses it, and it changes nothing on the goggles: it speaks the same protocol
as adb.exe, to the same adbd, with the same key. tools/adbhost/bench.py compares it with adb.exe.

Protocol (AOSP adb/protocol.txt): 24-byte little-endian headers (command, arg0, arg1, data_length,
data_check, magic = command ^ 0xffffffff), each followed by its payload as a separate USB transfer.
CNXN(version, maxdata, "host::...") <-> CNXN; AUTH(TOKEN) -> AUTH(SIGNATURE) with the PC's adbkey
(PKCS#1 v1.5 over the 20-byte token as a SHA-1 digest), if refused AUTH(RSAPUBLICKEY); OPEN(local, 0,
"tcp:42420") -> OKAY(remote, local); WRTE(local, remote, data) -> OKAY: one write in flight per stream
(no delayed-ack feature is offered, so this works with Android 9's adbd). A write whose length is a
multiple of the endpoint's packet size is followed by a zero-length packet, as adb.exe does. Checksums
are sent while the device speaks the old protocol version and, as in current adb, not checked on receipt.

Only one program can hold the ADB interface: stop the adb server first (`adb kill-server`) and start
it again afterwards. Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import base64
import collections
import os
import socket
import struct
import threading
import time

A_SYNC = 0x434e5953
A_CNXN = 0x4e584e43
A_OPEN = 0x4e45504f
A_OKAY = 0x59414b4f
A_CLSE = 0x45534c43
A_WRTE = 0x45545257
A_AUTH = 0x48545541
A_STLS = 0x534c5453
NAMES = {A_SYNC: 'SYNC', A_CNXN: 'CNXN', A_OPEN: 'OPEN', A_OKAY: 'OKAY', A_CLSE: 'CLSE', A_WRTE: 'WRTE',
         A_AUTH: 'AUTH', A_STLS: 'STLS'}
A_VERSION_MIN = 0x01000000
A_VERSION_SKIP_CHECKSUM = 0x01000001
A_VERSION = A_VERSION_SKIP_CHECKSUM
AUTH_TOKEN, AUTH_SIGNATURE, AUTH_RSAPUBLICKEY = 1, 2, 3
TOKEN_SIZE = 20
MAX_PAYLOAD = 256 * 1024                  # what this host accepts; the device's CNXN may lower it
HEADER = struct.Struct('<6I')
DJI_VID = 0x2CA3
ADB_CLASS = (0xFF, 0x42, 0x01)            # interface class, subclass, protocol of an ADB interface
BANNER = b'host::features=shell_v2,cmd\0'


class AdbError(OSError):
    """The link or the device refused something; an OSError so a sender treats it like a lost socket."""


class AdbBusy(AdbError):
    """Another program (normally the adb server) holds the ADB interface."""


def checksum(data):
    return sum(data) & 0xFFFFFFFF


def pack(command, arg0, arg1, data=b'', check=True):
    """The 24-byte header of a message (the payload goes in its own transfer)."""
    return HEADER.pack(command, arg0 & 0xFFFFFFFF, arg1 & 0xFFFFFFFF, len(data),
                       checksum(data) if check else 0, command ^ 0xFFFFFFFF)


def unpack(header):
    """(command, arg0, arg1, length, check) of a header; AdbError when it is not one."""
    if len(header) != HEADER.size:
        raise AdbError('short ADB header (%d bytes)' % len(header))
    command, arg0, arg1, length, check, magic = HEADER.unpack(header)
    if magic != command ^ 0xFFFFFFFF or command not in NAMES:
        raise AdbError('not an ADB header: %s' % header.hex())
    return command, arg0, arg1, length, check


# ----------------------------------------------------------------------------------------------- keys

def _der(data, pos=0):
    """(tag, value, next position) of one DER element."""
    tag = data[pos]
    n = data[pos + 1]
    pos += 2
    if n & 0x80:
        k = n & 0x7F
        if not 1 <= k <= 4:
            raise ValueError('bad DER length')
        n = int.from_bytes(data[pos:pos + k], 'big')
        pos += k
    if pos + n > len(data):
        raise ValueError('DER element runs past the end')
    return tag, data[pos:pos + n], pos + n


def _der_seq(value):
    out, pos = [], 0
    while pos < len(value):
        tag, v, pos = _der(value, pos)
        out.append((tag, v))
    return out


_RSA_OID = bytes.fromhex('2a864886f70d010101')          # 1.2.840.113549.1.1.1
_SHA1_INFO = bytes.fromhex('3021300906052b0e03021a05000414')


class RsaKey:
    """The PC's adb key (private RSA key in PEM: PKCS#8 'PRIVATE KEY' as adb writes it, or PKCS#1)."""

    def __init__(self, n, e, d):
        self.n, self.e, self.d = n, e, d
        self.size = (n.bit_length() + 7) // 8

    @classmethod
    def from_pem(cls, text):
        if isinstance(text, bytes):
            text = text.decode('ascii', 'replace')
        lines = [ln.strip() for ln in text.strip().splitlines()]
        if not lines or not lines[0].startswith('-----BEGIN ') or not lines[-1].startswith('-----END '):
            raise ValueError('not a PEM key')
        kind = lines[0][len('-----BEGIN '):].rstrip('-').strip()
        der = base64.b64decode(''.join(lines[1:-1]))
        tag, body, _ = _der(der)
        if tag != 0x30:
            raise ValueError('not a DER sequence')
        items = _der_seq(body)
        if kind == 'PRIVATE KEY':                       # PKCS#8 around PKCS#1
            alg = _der_seq(items[1][1])
            if items[1][0] != 0x30 or alg[0] != (0x06, _RSA_OID) or items[2][0] != 0x04:
                raise ValueError('not an RSA key')
            tag, body, _ = _der(items[2][1])
            items = _der_seq(body)
        elif kind != 'RSA PRIVATE KEY':
            raise ValueError('unsupported key type %r' % kind)
        ints = [int.from_bytes(v, 'big') for t, v in items if t == 0x02]
        if len(ints) < 4 or ints[0] != 0:
            raise ValueError('not an RSA private key')
        return cls(ints[1], ints[2], ints[3])

    @classmethod
    def load(cls, path=None):
        """The key adb.exe uses: $ADB_VENDOR_KEYS is not read; path or ~/.android/adbkey."""
        path = path or os.path.join(os.path.expanduser('~'), '.android', 'adbkey')
        with open(path, 'rb') as f:
            return cls.from_pem(f.read())

    def sign_token(self, token):
        """PKCS#1 v1.5 signature of the token as a SHA-1 digest (adb's RSA_sign(NID_sha1, token))."""
        if len(token) != TOKEN_SIZE:
            raise AdbError('auth token of %d bytes, not %d' % (len(token), TOKEN_SIZE))
        t = _SHA1_INFO + bytes(token)
        if self.size < len(t) + 11:
            raise ValueError('key too small')
        em = b'\x00\x01' + b'\xff' * (self.size - len(t) - 3) + b'\x00' + t
        s = pow(int.from_bytes(em, 'big'), self.d, self.n)
        if pow(s, self.e, self.n) != int.from_bytes(em, 'big'):     # a damaged key: never send garbage
            raise ValueError('the adb key does not verify its own signature')
        return s.to_bytes(self.size, 'big')

    def android_pubkey(self, name='shramko@pc'):
        """AUTH(RSAPUBLICKEY) payload: base64 of Android's RSAPublicKey struct, a space, the name, NUL."""
        words = self.size // 4
        if self.size != 256 or self.e >= 1 << 32:
            raise ValueError('adbd takes 2048-bit keys only (this one has %d bits)' % self.n.bit_length())
        n0inv = (-pow(self.n, -1, 1 << 32)) & 0xFFFFFFFF
        rr = pow(2, 2 * 32 * words, self.n)
        raw = struct.pack('<II', words, n0inv) + self.n.to_bytes(self.size, 'little') + \
            rr.to_bytes(self.size, 'little') + struct.pack('<I', self.e)
        return base64.b64encode(raw) + b' ' + name.encode('ascii', 'replace') + b'\0'


# ----------------------------------------------------------------------------------------- transports

class LibusbTransport:
    """PyUSB with libusb-1.0 (Linux, macOS; Windows only with a libusb-capable driver on the interface)."""

    kind = 'libusb'

    def __init__(self, dev, intf, ep_out, ep_in):
        self.dev, self.intf, self.ep_out, self.ep_in = dev, intf, ep_out, ep_in
        self.max_packet = ep_out.wMaxPacketSize or 512

    @classmethod
    def find(cls, vid=DJI_VID):
        import usb.core
        import usb.util
        for dev in usb.core.find(find_all=True, idVendor=vid) or ():
            for cfg in dev:
                for intf in cfg:
                    if (intf.bInterfaceClass, intf.bInterfaceSubClass, intf.bInterfaceProtocol) != ADB_CLASS:
                        continue
                    eps = list(intf)
                    out = next((e for e in eps if usb.util.endpoint_direction(e.bEndpointAddress)
                                == usb.util.ENDPOINT_OUT and usb.util.endpoint_type(e.bmAttributes)
                                == usb.util.ENDPOINT_TYPE_BULK), None)
                    inp = next((e for e in eps if usb.util.endpoint_direction(e.bEndpointAddress)
                                == usb.util.ENDPOINT_IN and usb.util.endpoint_type(e.bmAttributes)
                                == usb.util.ENDPOINT_TYPE_BULK), None)
                    if out is None or inp is None:
                        continue
                    try:
                        usb.util.claim_interface(dev, intf.bInterfaceNumber)
                    except usb.core.USBError as e:
                        raise AdbBusy('cannot claim the ADB interface (%s): stop the adb server with '
                                      '"adb kill-server"' % e) from e
                    return cls(dev, intf, out, inp)
        raise AdbError('no ADB interface of a device with USB vendor %04x' % vid)

    def write(self, data, timeout_ms=5000):
        import usb.core
        try:
            self.ep_out.write(data, timeout_ms)
            if data and len(data) % self.max_packet == 0:
                self.ep_out.write(b'', timeout_ms)               # zero-length packet, as adb.exe sends it
        except usb.core.USBError as e:
            raise AdbError('USB write failed: %s' % e) from e

    def read(self, length, timeout_ms):
        import usb.core
        try:
            return bytes(self.ep_in.read(length, timeout_ms))
        except usb.core.USBTimeoutError:
            return b''
        except usb.core.USBError as e:
            raise AdbError('USB read failed: %s' % e) from e

    def close(self):
        import usb.util
        try:
            usb.util.release_interface(self.dev, self.intf.bInterfaceNumber)
            usb.util.dispose_resources(self.dev)
        except Exception:  # noqa: BLE001 - closing a link that is already gone
            pass


class WinUsbTransport:
    """Windows: the ADB interface through Microsoft's WinUSB (the driver adb.exe uses there too)."""

    kind = 'winusb'
    PIPE_TRANSFER_TIMEOUT = 0x03

    def __init__(self, path):
        import ctypes as C

        class PipeInfo(C.Structure):
            _fields_ = [('PipeType', C.c_int), ('PipeId', C.c_ubyte), ('MaximumPacketSize', C.c_ushort),
                        ('Interval', C.c_ubyte)]

        class IfaceDesc(C.Structure):
            _pack_ = 1
            _fields_ = [(name, C.c_ubyte) for name in ('bLength', 'bDescriptorType', 'bInterfaceNumber',
                                                       'bAlternateSetting', 'bNumEndpoints', 'bInterfaceClass',
                                                       'bInterfaceSubClass', 'bInterfaceProtocol', 'iInterface')]
        self.C, self.path = C, path
        k32 = C.WinDLL('kernel32', use_last_error=True)
        k32.CreateFileW.restype = C.c_void_p
        k32.CreateFileW.argtypes = [C.c_wchar_p, C.c_uint32, C.c_uint32, C.c_void_p, C.c_uint32, C.c_uint32,
                                    C.c_void_p]
        k32.CloseHandle.argtypes = [C.c_void_p]
        w = C.WinDLL('winusb', use_last_error=True)
        w.WinUsb_Initialize.argtypes = [C.c_void_p, C.POINTER(C.c_void_p)]
        w.WinUsb_Free.argtypes = [C.c_void_p]
        w.WinUsb_QueryInterfaceSettings.argtypes = [C.c_void_p, C.c_ubyte, C.POINTER(IfaceDesc)]
        w.WinUsb_QueryPipe.argtypes = [C.c_void_p, C.c_ubyte, C.c_ubyte, C.POINTER(PipeInfo)]
        w.WinUsb_SetPipePolicy.argtypes = [C.c_void_p, C.c_ubyte, C.c_uint32, C.c_uint32, C.c_void_p]
        w.WinUsb_WritePipe.argtypes = [C.c_void_p, C.c_ubyte, C.c_char_p, C.c_uint32, C.POINTER(C.c_uint32),
                                       C.c_void_p]
        w.WinUsb_ReadPipe.argtypes = [C.c_void_p, C.c_ubyte, C.c_void_p, C.c_uint32, C.POINTER(C.c_uint32),
                                      C.c_void_p]
        self.k32, self.w = k32, w
        self.h = k32.CreateFileW(path, 0xC0000000, 0x3, None, 3, 0x40000080, None)   # rw, share, open, overlapped
        if not self.h or self.h == C.c_void_p(-1).value:
            err = C.get_last_error()
            self.h = None
            if err in (5, 32):
                raise AdbBusy('the ADB interface is open in another program (Windows error %d): stop the adb '
                              'server with "adb kill-server"' % err)
            raise AdbError('cannot open the ADB interface: Windows error %d' % err)
        self.wh = C.c_void_p()
        if not w.WinUsb_Initialize(self.h, C.byref(self.wh)):
            err = C.get_last_error()
            self.close()
            raise AdbError('WinUsb_Initialize failed: Windows error %d' % err)
        desc = IfaceDesc()
        if not w.WinUsb_QueryInterfaceSettings(self.wh, 0, C.byref(desc)):
            err = C.get_last_error()
            self.close()
            raise AdbError('WinUsb_QueryInterfaceSettings failed: Windows error %d' % err)
        self.ep_out = self.ep_in = None
        self.max_packet = 512
        for i in range(desc.bNumEndpoints):
            pi = PipeInfo()
            if not w.WinUsb_QueryPipe(self.wh, 0, i, C.byref(pi)) or pi.PipeType != 2:     # 2 = bulk
                continue
            if pi.PipeId & 0x80:
                self.ep_in = self.ep_in or pi.PipeId
            elif self.ep_out is None:
                self.ep_out, self.max_packet = pi.PipeId, pi.MaximumPacketSize or 512
        if self.ep_out is None or self.ep_in is None:
            self.close()
            raise AdbError('the ADB interface has no bulk IN and OUT pipes')
        self._timeouts = {}

    @classmethod
    def find(cls):
        """The ADB interface (MI_02 in the goggles' service mode) of the goggles winpnp picks."""
        import winpnp
        for node in winpnp.list_goggles():
            if node['mi'] != 2 or (node['service'] or '').upper() != 'WINUSB':
                continue
            for guid in winpnp.interface_guids(node['id']) or [winpnp.ADB_GUID]:
                path = winpnp.interface_path(guid, node['id'])
                if path:
                    return cls(path)
        raise AdbError('no goggles ADB interface on WinUSB (are the goggles in ADB mode?)')

    def _timeout(self, ep, ms):
        if self._timeouts.get(ep) != ms:
            v = self.C.c_uint32(int(ms))
            self.w.WinUsb_SetPipePolicy(self.wh, ep, self.PIPE_TRANSFER_TIMEOUT, 4, self.C.byref(v))
            self._timeouts[ep] = ms

    def _write(self, data, timeout_ms):
        self._timeout(self.ep_out, timeout_ms)
        n = self.C.c_uint32(0)
        if not self.w.WinUsb_WritePipe(self.wh, self.ep_out, bytes(data), len(data), self.C.byref(n), None):
            raise AdbError('USB write failed: Windows error %d' % self.C.get_last_error())
        if n.value != len(data):
            raise AdbError('USB write short: %d of %d bytes' % (n.value, len(data)))

    def write(self, data, timeout_ms=5000):
        self._write(data, timeout_ms)
        if data and len(data) % self.max_packet == 0:
            self._write(b'', timeout_ms)                           # zero-length packet, as adb.exe sends it

    def read(self, length, timeout_ms):
        self._timeout(self.ep_in, timeout_ms)
        buf = self.C.create_string_buffer(length)
        n = self.C.c_uint32(0)
        if self.w.WinUsb_ReadPipe(self.wh, self.ep_in, buf, length, self.C.byref(n), None):
            return buf.raw[:n.value]
        err = self.C.get_last_error()
        if err == 121:                                             # ERROR_SEM_TIMEOUT
            return buf.raw[:n.value]
        raise AdbError('USB read failed: Windows error %d' % err)

    def close(self):
        if getattr(self, 'wh', None):
            self.w.WinUsb_Free(self.wh)
            self.wh = None
        if getattr(self, 'h', None):
            self.k32.CloseHandle(self.h)
            self.h = None


def find_transport():
    """The goggles' ADB interface: WinUSB on Windows, libusb elsewhere."""
    if os.name == 'nt':
        return WinUsbTransport.find()
    return LibusbTransport.find()


# ------------------------------------------------------------------------------------------ connection

class AdbStream:
    """One adbd service (e.g. 'tcp:42420') as a blocking, socket-like object: sendall, recv, close.

    sendall waits for the device's OKAY of the previous write before the next one (one write in flight,
    no delayed ack): the time from a write to its OKAY is kept in `ack_ms` (the last 1000)."""

    def __init__(self, conn, local_id, destination):
        self.conn, self.local_id, self.destination = conn, local_id, destination
        self.remote_id = 0
        self.cond = threading.Condition()
        self.opened = False
        self.closed = False
        self.ready = False                  # an OKAY came for the last write (or for the OPEN)
        self.buf = collections.deque()
        self.buffered = 0
        self.timeout = None
        self.t_write = None
        self.ack_ms = collections.deque(maxlen=1000)
        self.writes = 0

    # socket-like surface used by a sender
    def settimeout(self, t):
        self.timeout = t

    def setsockopt(self, *a):
        pass

    def _wait(self, pred, timeout, what):
        deadline = None if timeout is None else time.monotonic() + timeout
        while not pred():
            if self.closed or self.conn.dead:
                raise AdbError('%s: stream %s closed (%s)' % (what, self.destination, self.conn.dead or 'by the device'))
            left = None if deadline is None else deadline - time.monotonic()
            if left is not None and left <= 0:
                raise socket.timeout('%s on %s timed out' % (what, self.destination))
            self.cond.wait(0.2 if left is None else min(left, 0.2))

    def sendall(self, data):
        mv = memoryview(bytes(data))
        while mv:
            chunk = bytes(mv[:self.conn.max_payload])
            mv = mv[len(chunk):]
            with self.cond:
                if self.closed or self.conn.dead:
                    raise AdbError('write: stream %s closed (%s)' % (self.destination, self.conn.dead or 'by the device'))
                self._wait(lambda: self.ready, self.timeout if self.timeout is not None else self.conn.timeout,
                           'write')
                self.ready = False
                self.t_write = time.perf_counter()
                self.writes += 1
            self.conn._send(A_WRTE, self.local_id, self.remote_id, chunk)

    def send(self, data):
        self.sendall(data)
        return len(data)

    def recv(self, n):
        with self.cond:
            if not self.buf:
                try:
                    self._wait(lambda: self.buf, self.timeout, 'read')
                except AdbError:
                    if self.closed and not self.buf:
                        return b''
                    raise
            out = bytearray()
            while self.buf and len(out) < n:
                b = self.buf.popleft()
                take = b[:n - len(out)]
                out += take
                if len(take) < len(b):
                    self.buf.appendleft(b[len(take):])
            self.buffered -= len(out)
            return bytes(out)

    def shutdown(self, how=None):
        self.close()

    def close(self):
        with self.cond:
            if self.closed:
                return
            self.closed = True
            self.cond.notify_all()
        if self.opened and not self.conn.dead:
            try:
                self.conn._send(A_CLSE, self.local_id, self.remote_id)
            except AdbError:
                pass
        self.conn._forget(self)

    # from the connection's reader thread
    def _on_okay(self, remote_id):
        with self.cond:
            if not self.opened:
                self.opened, self.remote_id = True, remote_id
            elif self.t_write is not None:
                self.ack_ms.append((time.perf_counter() - self.t_write) * 1000.0)
                self.t_write = None
            self.ready = True
            self.cond.notify_all()

    def _on_data(self, data):
        with self.cond:
            self.buf.append(data)
            self.buffered += len(data)
            self.cond.notify_all()

    def _on_close(self):
        with self.cond:
            self.closed = True
            self.cond.notify_all()


class AdbConnection:
    """One ADB connection to adbd over a transport (find_transport() or a test double)."""

    def __init__(self, transport, key=None, timeout=10.0, auth_timeout=10.0, banner=BANNER, log=None):
        self.t = transport
        self.key = key
        self.timeout, self.auth_timeout = timeout, auth_timeout
        self.banner = banner
        self.log = log or (lambda s: None)
        self.wlock = threading.Lock()
        self.lock = threading.Lock()
        self.streams = {}
        self.next_id = 1
        self.version = A_VERSION_MIN
        self.max_payload = 4096
        self.device_banner = b''
        self.dead = None                    # reason, once the link is gone
        self.reader = None
        self.stop = threading.Event()

    # ---- I/O
    def _send(self, command, arg0, arg1, data=b''):
        if self.dead:
            raise AdbError('ADB link closed (%s)' % self.dead)
        hdr = pack(command, arg0, arg1, data, check=self.version < A_VERSION_SKIP_CHECKSUM)
        with self.wlock:
            self.t.write(hdr)
            if data:
                self.t.write(data)

    def _read_exact(self, n, deadline):
        out = bytearray()
        while len(out) < n:
            if self.stop.is_set():
                raise AdbError('closed')
            left_ms = 200 if deadline is None else max(1, min(200, int((deadline - time.monotonic()) * 1000)))
            if deadline is not None and time.monotonic() >= deadline:
                raise socket.timeout('no answer from adbd')
            out += self.t.read(n - len(out), left_ms)
        return bytes(out)

    def _read_message(self, deadline=None):
        command, arg0, arg1, length, check = unpack(self._read_exact(HEADER.size, deadline))
        if length > max(self.max_payload, MAX_PAYLOAD):
            raise AdbError('ADB message of %d bytes is over the limit' % length)
        # Received checksums are not checked, as current adb does not: adbd sends 0 once it speaks
        # A_VERSION_SKIP_CHECKSUM (already in its CNXN reply), and USB bulk transfers carry their own CRC.
        data = self._read_exact(length, deadline) if length else b''
        return command, arg0, arg1, data

    # ---- handshake
    def connect(self):
        """CNXN and AUTH; then a reader thread serves the streams. Returns the device's banner."""
        self._send(A_CNXN, A_VERSION, MAX_PAYLOAD, self.banner)
        deadline = time.monotonic() + self.timeout
        signed = sent_pubkey = False
        while True:
            command, arg0, arg1, data = self._read_message(deadline)
            if command == A_CNXN:
                self.version = min(arg0, A_VERSION)
                self.max_payload = max(1, min(arg1, MAX_PAYLOAD))
                self.device_banner = data.rstrip(b'\0')
                break
            if command == A_AUTH and arg0 == AUTH_TOKEN:
                if self.key is None:
                    raise AdbError('the goggles ask for adb authorization and no adb key was given')
                if not signed:
                    signed = True
                    self._send(A_AUTH, AUTH_SIGNATURE, 0, self.key.sign_token(data))
                    self.log('adbhost: signed the auth token with the adb key')
                elif not sent_pubkey:
                    sent_pubkey = True
                    self._send(A_AUTH, AUTH_RSAPUBLICKEY, 0, self.key.android_pubkey())
                    self.log('adbhost: key not known to the goggles, sent the public key')
                    deadline = time.monotonic() + self.auth_timeout
                continue
            if command == A_STLS:
                raise AdbError('the device asks for TLS (wireless adb); not supported here')
            # anything else before CNXN is ignored, as adb does
        self.reader = threading.Thread(target=self._reader, name='adbhost-reader', daemon=True)
        self.reader.start()
        return self.device_banner

    # ---- streams
    def open(self, destination, timeout=None):
        """An AdbStream to `destination` ('tcp:42420', 'exec:cat', ...) once adbd confirmed it."""
        with self.lock:
            local_id = self.next_id
            self.next_id += 1
            s = AdbStream(self, local_id, destination)
            self.streams[local_id] = s
        self._send(A_OPEN, local_id, 0, destination.encode('utf-8') + b'\0')
        with s.cond:
            try:
                s._wait(lambda: s.opened, self.timeout if timeout is None else timeout, 'open')
            except (AdbError, socket.timeout) as e:
                self._forget(s)
                raise AdbError('adbd refused or did not open %r (%s)' % (destination, e)) from e
        return s

    def _forget(self, s):
        with self.lock:
            self.streams.pop(s.local_id, None)

    def _reader(self):
        try:
            while not self.stop.is_set():
                try:
                    command, arg0, arg1, data = self._read_message()
                except socket.timeout:
                    continue
                with self.lock:
                    s = self.streams.get(arg1)
                if command == A_OKAY and s is not None:
                    s._on_okay(arg0)
                elif command == A_WRTE:
                    if s is None:
                        self._send(A_CLSE, 0, arg0)
                        continue
                    s._on_data(data)
                    self._send(A_OKAY, arg1, arg0)
                elif command == A_CLSE and s is not None:
                    s._on_close()
                    self._forget(s)
                elif command == A_CNXN:
                    raise AdbError('adbd restarted the connection')
        except Exception as e:  # noqa: BLE001 - any failure ends the link for every stream
            if not self.stop.is_set():
                self.dead = str(e) or e.__class__.__name__
        finally:
            if not self.dead:
                self.dead = 'closed'
            with self.lock:
                streams = list(self.streams.values())
            for s in streams:
                s._on_close()

    def close(self):
        with self.lock:
            streams = list(self.streams.values())
        for s in streams:
            s.close()
        self.stop.set()
        if self.reader is not None:
            self.reader.join(2.0)
        self.dead = self.dead or 'closed'
        self.t.close()


def connect(key_path=None, transport=None, log=None, **kw):
    """Open the goggles' ADB interface and connect; the key is the one adb.exe uses when there is one."""
    key = None
    try:
        key = RsaKey.load(key_path)
    except FileNotFoundError:
        if key_path:
            raise
    t = transport or find_transport()
    conn = AdbConnection(t, key=key, log=log, **kw)
    try:
        conn.connect()
    except BaseException:
        t.close()
        raise
    return conn
