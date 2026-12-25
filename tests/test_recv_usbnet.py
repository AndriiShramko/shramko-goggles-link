"""gui/recv/usbnet.py: RNDIS over libusb, ARP and UDP, against a fake pyusb device (no USB is opened).

The fake answers control transfers with messages built by tools/goggles-recv/rndis.py, keeps the bulk and interrupt
endpoints as queues and runs a pretend goggles network stack (ARP, UDP on 192.168.60.2:9003). Frames are built and
checked here with this file's own helpers, not the module's, so a shared mistake cannot hide.
"""
import errno
import queue
import socket
import struct
import threading
import time
from array import array

import pytest
import usb.core
import usb.util

from gui.recv import rndis
from gui.recv import usbnet
from gui.recv.live_protocol import LiveProtocol

GOGGLES_MAC = bytes.fromhex('60601f000002')
REPORTED_MAC = bytes.fromhex('60601f000001')
PC_IP = socket.inet_aton('192.168.60.1')
GOGGLES_IP = socket.inet_aton('192.168.60.2')


# -- descriptors ------------------------------------------------------------------------------------------------

class Ep:
    def __init__(self, address, kind, size):
        self.bEndpointAddress, self.bmAttributes, self.wMaxPacketSize = address, kind, size


class Intf:
    def __init__(self, number, triple, endpoints, alt=0):
        self.bInterfaceNumber, self.bAlternateSetting = number, alt
        self.bInterfaceClass, self.bInterfaceSubClass, self.bInterfaceProtocol = triple
        self._endpoints = endpoints

    def endpoints(self):
        return list(self._endpoints)


NOTIFY, BULK_IN, BULK_OUT = 0x81, 0x82, 0x01


def goggles3_layout():
    """Interfaces as a Mac saw them in #263: RNDIS 0-1, mass storage 2, vendor bulk 3-7."""
    layout = [Intf(0, (0xE0, 0x01, 0x03), [Ep(NOTIFY, 3, 8)]),
              Intf(1, (0x0A, 0x00, 0x00), [Ep(BULK_IN, 2, 512), Ep(BULK_OUT, 2, 512)]),
              Intf(2, (0x08, 0x06, 0x50), [Ep(0x83, 2, 512), Ep(0x02, 2, 512)])]
    for n in range(3, 8):
        layout.append(Intf(n, (0xFF, 0x43, 0x01), [Ep(0x81 + n, 2, 512), Ep(n, 2, 512)]))
    return layout


# -- frames, built independently of the module ----------------------------------------------------------------

def csum(data):
    if len(data) % 2:
        data += b'\x00'
    s = sum((data[i] << 8) | data[i + 1] for i in range(0, len(data), 2))
    while s > 0xFFFF:
        s = (s & 0xFFFF) + (s >> 16)
    return ~s & 0xFFFF


def eth(dst, src, ethertype, payload):
    return dst + src + struct.pack('!H', ethertype) + payload


def arp(oper, sha, spa, tha, tpa):
    return struct.pack('!HHBBH6s4s6s4s', 1, 0x0800, 6, 4, oper, sha, spa, tha, tpa)


def ipv4(payload, *, proto=17, src=GOGGLES_IP, dst=PC_IP, flags_frag=0x4000, version=4, bad_checksum=False):
    header = bytearray(struct.pack('!BBHHHBBH4s4s', (version << 4) | 5, 0, 20 + len(payload), 7, flags_frag, 64,
                                   proto, 0, src, dst))
    struct.pack_into('!H', header, 10, csum(bytes(header)) ^ (0x5555 if bad_checksum else 0))
    return bytes(header) + payload


def udp(payload, sport=9003, dport=12346, length=None):
    return struct.pack('!HHHH', sport, dport, 8 + len(payload) if length is None else length, 0) + payload


def udp_frame(payload, dst_mac, **kw):
    ip_kw = {k: kw.pop(k) for k in list(kw) if k in ('proto', 'src', 'dst', 'flags_frag', 'version', 'bad_checksum')}
    return eth(dst_mac, GOGGLES_MAC, 0x0800, ipv4(udp(payload, **kw), **ip_kw))


def confirmation(session):
    conf = bytearray(8)
    struct.pack_into('<HH', conf, 0, 8 | 0x8000, session)
    conf[7] = LiveProtocol.header_xor(conf)
    return bytes(conf)


def video_part(session, part, count, sequence, payload):
    out = bytearray(bytes(20) + payload)
    struct.pack_into('<HHH', out, 0, len(out) | 0x8000, session, sequence)
    out[6] = 2
    out[7] = LiveProtocol.header_xor(out)
    out[17] = count | ((part & 1) << 7)
    out[18] = (part >> 1) & 0xFF
    out[19] = (part >> 9) & 0xFF
    return bytes(out)


# -- the fake device ------------------------------------------------------------------------------------------

class FakeGoggles:
    """A pretend Goggles 3 RNDIS function and network stack behind a pyusb-like device object."""

    idVendor, idProduct = 0x2CA3, 0x0020

    def __init__(self, layout=None, *, init_status=0, arp_ignore=0, answer_arp=True, pc_mac=None):
        self.layout = goggles3_layout() if layout is None else layout
        self.init_status = init_status
        self.arp_ignore = arp_ignore
        self.answer_arp = answer_arp
        self.pc_mac = pc_mac
        self.commands = []
        self.responses = []
        self.notify = queue.Queue()
        self.bulk_in = queue.Queue()
        self.frames = []
        self.udp_in = []
        self.arp_requests = 0
        self.claimed, self.released, self.disposed = [], [], False
        self.on_udp = None
        self.lock = threading.Lock()

    # descriptors and claims
    def get_active_configuration(self):
        return list(self.layout)

    def is_kernel_driver_active(self, number):
        return False

    def claim(self, number):
        self.claimed.append(number)

    def release(self, number):
        self.released.append(number)

    # control endpoint
    def ctrl_transfer(self, bm_request_type, b_request, w_value=0, w_index=0, data_or_length=None, timeout=None):
        assert w_index == 0, 'a control request went to an interface other than RNDIS 0'
        if (bm_request_type, b_request) == (0x21, 0x00):
            self._command(bytes(data_or_length))
            return len(data_or_length)
        if (bm_request_type, b_request) == (0xA1, 0x01):
            with self.lock:
                reply = self.responses.pop(0) if self.responses else b'\x00'
            return array('B', reply)
        raise AssertionError(f'unexpected control request {bm_request_type:#x}/{b_request:#x}')

    def respond(self, message):
        with self.lock:
            self.responses.append(message)
        self.notify.put(struct.pack('<II', 1, 0))

    def _command(self, message):
        kind = struct.unpack_from('<I', message)[0]
        if kind == 0x00000002:
            m = rndis.unpack_initialize(message)
            self.commands.append(('initialize', m))
            self.respond(rndis.pack_initialize_complete(m.request_id, self.init_status, 1, 0, 1, 1600, 0))
        elif kind == 0x00000004:
            m = rndis.unpack_query(message)
            self.commands.append(('query', m))
            self.respond(rndis.pack_query_complete(m.request_id, 0, REPORTED_MAC))
        elif kind == 0x00000005:
            m = rndis.unpack_set(message)
            self.commands.append(('set', m))
            self.respond(rndis.pack_set_complete(m.request_id, 0))
        elif kind == 0x00000003:
            self.commands.append(('halt',))
        elif kind == 0x80000008:
            self.commands.append(('keepalive_complete', struct.unpack_from('<4I', message)))
        else:
            raise AssertionError(f'unexpected RNDIS message {kind:#x} from the host')

    # bulk and interrupt endpoints
    def read(self, endpoint, size, timeout=None):
        assert endpoint in (NOTIFY, BULK_IN), f'read from a non-RNDIS endpoint {endpoint:#x}'
        source = self.notify if endpoint == NOTIFY else self.bulk_in
        try:
            item = source.get(timeout=(timeout or 1000) / 1000)
        except queue.Empty:
            raise usb.core.USBTimeoutError('timeout') from None
        if isinstance(item, Exception):
            raise item
        assert len(item) <= size
        return array('B', item)

    def write(self, endpoint, data, timeout=None):
        assert endpoint == BULK_OUT, f'write to a non-RNDIS endpoint {endpoint:#x}'
        message = bytes(data)
        length = struct.unpack_from('<I', message, 4)[0]
        frame = rndis.unpack_packet(message[:length])
        self.frames.append(frame)
        self._stack(frame)
        return len(data)

    def push(self, *frames):
        """One bulk IN transfer carrying these Ethernet frames."""
        self.bulk_in.put(b''.join(rndis.pack_packet(f) for f in frames))

    def _stack(self, frame):
        ethertype = struct.unpack_from('!H', frame, 12)[0]
        if ethertype == 0x0806:
            oper, sha, spa, _tha, tpa = struct.unpack_from('!H6s4s6s4s', frame, 20)
            if oper == 1 and tpa == GOGGLES_IP:
                self.arp_requests += 1
                if self.answer_arp and self.arp_requests > self.arp_ignore:
                    self.push(eth(sha, GOGGLES_MAC, 0x0806, arp(2, GOGGLES_MAC, GOGGLES_IP, sha, spa)))
            return
        assert ethertype == 0x0800, 'the host sent something that is neither ARP nor IPv4'
        assert frame[:6] == GOGGLES_MAC
        ip = frame[14:]
        assert csum(ip[:20]) == 0, 'bad IPv4 header checksum from the host'
        assert ip[9] == 17 and ip[16:20] == GOGGLES_IP and ip[12:16] == PC_IP
        total = struct.unpack_from('!H', ip, 2)[0]
        seg = ip[20:total]
        sport, dport, length, check = struct.unpack_from('!HHHH', seg)
        assert dport == 9003
        if check:
            pseudo = ip[12:20] + struct.pack('!BBH', 0, 17, length)
            assert csum(pseudo + seg[:length]) == 0, 'bad UDP checksum from the host'
        payload = seg[8:length]
        self.udp_in.append((sport, payload))
        if self.on_udp is not None:
            self.on_udp(sport, payload)


@pytest.fixture
def usb_calls(monkeypatch):
    monkeypatch.setattr(usb.util, 'claim_interface', lambda dev, n: dev.claim(n))
    monkeypatch.setattr(usb.util, 'release_interface', lambda dev, n: dev.release(n))
    monkeypatch.setattr(usb.util, 'dispose_resources', lambda dev: setattr(dev, 'disposed', True))


@pytest.fixture
def opened(usb_calls):
    made = []

    def make(fake=None, **host_kw):
        fake = fake or FakeGoggles()
        link = usbnet.UsbRndisLink(fake, control_timeout=2.0).open()
        host = usbnet.Ipv4Host(link, arp_interval=0.05, **host_kw)
        sock = usbnet.UsbUdpSocket(host, 12346)
        made.append(sock)
        return fake, sock

    yield make
    for sock in made:
        sock.close()


def wait_until(predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def drain(sock, seconds=0.3):
    """Let the host handle what is queued without expecting a datagram."""
    sock.settimeout(seconds)
    with pytest.raises(socket.timeout):
        sock.recvfrom(2048)


# -- control plane ----------------------------------------------------------------------------------------------

def test_open_runs_initialize_query_and_sets_the_packet_filter(opened):
    fake, sock = opened()
    kinds = [c[0] for c in fake.commands]
    assert kinds == ['initialize', 'query', 'set']
    init, query, setmsg = (c[1] for c in fake.commands)
    assert init.max_transfer_size == usbnet.HOST_MAX_TRANSFER_SIZE and (init.major_version, init.minor_version) == (1, 0)
    assert query.oid == usbnet.OID_802_3_PERMANENT_ADDRESS
    assert setmsg.oid == 0x0001010E and struct.unpack('<I', setmsg.information)[0] == usbnet.PACKET_FILTER
    link = sock.host.link
    assert link.session.state.value == 'ready' and link.session.packet_filter == usbnet.PACKET_FILTER
    assert link.device_mac == REPORTED_MAC
    assert sock.getsockname() == ('192.168.60.1', 12346)
    mac = sock.host.mac
    assert len(mac) == 6 and mac[0] & 0x02 and not mac[0] & 0x01


def test_find_uses_the_goggles_vid_and_pid_and_says_when_they_are_missing(monkeypatch, usb_calls):
    fake, seen = FakeGoggles(), []
    monkeypatch.setattr(usb.core, 'find', lambda **kw: seen.append(kw) or [fake])
    sock = usbnet.open_usb_udp_socket(12346, control_timeout=2.0)
    try:
        assert seen[0]['idVendor'] == 0x2CA3 and seen[0]['idProduct'] == 0x0020
        assert seen[0]['find_all'] is True        # without find_all real pyusb hands back one Device, not a list
    finally:
        sock.close()
    monkeypatch.setattr(usb.core, 'find', lambda **kw: [])
    with pytest.raises(usbnet.UsbNetError) as caught:
        usbnet.open_usb_udp_socket(12346)
    assert caught.value.errno == errno.ENODEV


def test_never_claims_the_mass_storage_or_vendor_interfaces(opened, usb_calls):
    fake, sock = opened()
    assert sorted(fake.claimed) == [0, 1]
    assert sock.host.link.claimed == (0, 1)
    no_rndis = FakeGoggles([i for i in goggles3_layout() if i.bInterfaceNumber >= 2])
    with pytest.raises(usbnet.UsbNetError):
        usbnet.UsbRndisLink(no_rndis).open()
    assert no_rndis.claimed == [] and no_rndis.commands == []


def test_close_halts_and_releases_both_interfaces(opened):
    fake, sock = opened()
    link = sock.host.link
    sock.close()
    assert sorted(fake.released) == [0, 1] and fake.disposed
    assert fake.commands[-1] == ('halt',)
    assert not any(t.is_alive() for t in link.threads)
    with pytest.raises(OSError) as caught:
        sock.recvfrom(10)
    assert caught.value.errno == errno.EBADF


def test_a_failed_initialize_releases_what_it_claimed(usb_calls):
    fake = FakeGoggles(init_status=0xC0000001)
    with pytest.raises(usbnet.UsbNetError):
        usbnet.UsbRndisLink(fake, control_timeout=2.0).open()
    assert sorted(fake.claimed) == [0, 1] and sorted(fake.released) == [0, 1]
    assert [c[0] for c in fake.commands] == ['initialize']


def test_a_device_keepalive_on_the_interrupt_endpoint_is_answered(opened):
    fake, sock = opened()
    fake.respond(struct.pack('<3I', 0x00000008, 12, 0x77))
    assert wait_until(lambda: fake.commands[-1][0] == 'keepalive_complete')
    assert fake.commands[-1][1] == (0x80000008, 16, 0x77, 0)


# -- ARP ------------------------------------------------------------------------------------------------------

def test_answers_arp_for_192_168_60_1_only(opened):
    fake, sock = opened()
    fake.push(eth(b'\xff' * 6, GOGGLES_MAC, 0x0806, arp(1, GOGGLES_MAC, GOGGLES_IP, bytes(6), PC_IP)))
    fake.push(eth(b'\xff' * 6, GOGGLES_MAC, 0x0806,
                  arp(1, GOGGLES_MAC, GOGGLES_IP, bytes(6), socket.inet_aton('192.168.60.7'))))
    drain(sock)
    replies = [f for f in fake.frames if f[12:14] == b'\x08\x06']
    assert len(replies) == 1
    reply = replies[0]
    mac = sock.host.mac
    assert reply[:6] == GOGGLES_MAC and reply[6:12] == mac
    assert struct.unpack_from('!H6s4s6s4s', reply, 20) == (2, mac, PC_IP, GOGGLES_MAC, GOGGLES_IP)
    assert sock.stats['arp_replies'] == 1


def test_resolves_the_goggles_by_arp_with_retries_and_a_timeout(opened):
    fake, sock = opened(FakeGoggles(arp_ignore=2))
    assert sock.host.resolve('192.168.60.2', timeout=2.0) == GOGGLES_MAC
    assert fake.arp_requests == 3
    request = next(f for f in fake.frames if f[12:14] == b'\x08\x06')
    assert request[:6] == b'\xff' * 6
    silent, sock2 = opened(FakeGoggles(answer_arp=False))
    started = time.monotonic()
    with pytest.raises(socket.timeout):
        sock2.host.resolve('192.168.60.2', timeout=0.3)
    assert time.monotonic() - started < 1.5
    assert silent.arp_requests >= 2 and sock2.stats['arp_failures'] == 1


def test_sends_nothing_to_anyone_but_the_goggles(opened):
    fake, sock = opened()
    with pytest.raises(PermissionError):
        sock.sendto(b'x', ('192.168.60.3', 9003))
    with pytest.raises(PermissionError):
        sock.host.resolve('8.8.8.8')
    assert fake.frames == []


# -- UDP ------------------------------------------------------------------------------------------------------

def test_udp_round_trip_with_the_live_protocol_handshake(opened):
    fake, sock = opened()
    unit = b'\x00\x00\x00\x01\x65' + bytes(range(256)) * 10
    parts = [unit[i:i + 1000] for i in range(0, len(unit), 1000)]

    def goggles(sport, payload):
        if len(payload) == 48 and payload[6] == 0:
            session = struct.unpack_from('<H', payload, 2)[0]
            dst = fake.frames[-1][6:12]
            frames = [udp_frame(confirmation(session), dst, dport=sport)]
            frames += [udp_frame(video_part(session, p, len(parts), 0x2000 + p * 8, parts[p]), dst, dport=sport)
                       for p in range(len(parts))]
            for f in frames:
                fake.push(f)

    fake.on_udp = goggles
    protocol = LiveProtocol()
    sock.connect(('192.168.60.2', 9003))
    sock.settimeout(2.0)
    assert sock.send(protocol.create_handshake()) == 48
    confirmed, video = False, None
    while video is None:
        data, addr = sock.recvfrom(65536)
        assert addr == ('192.168.60.2', 9003)
        result = protocol.accept(data)
        confirmed |= result.confirmed
        if result.acknowledgement:
            sock.send(result.acknowledgement)
        video = result.video
    assert confirmed and video == unit
    assert wait_until(lambda: any(p[6] == 4 for _s, p in fake.udp_in))
    assert fake.udp_in[0] == (12346, protocol.create_handshake())


def test_an_idr_burst_of_45_packets_is_drained_by_the_reader_and_none_is_lost(opened):
    fake, sock = opened()
    mac = sock.host.mac
    session = 0x1234
    parts = [bytes([p]) * 1400 for p in range(45)]
    frames = [udp_frame(video_part(session, p, 45, 0x4000 + p * 8, parts[p]), mac) for p in range(45)]
    for f in frames[:30]:
        fake.push(f)
    for i in range(30, 45, 5):
        fake.push(*frames[i:i + 5])
    fake.bulk_in.put(rndis.pack_packet(frames[0]) + b'\x00')     # a resend, ended by the short-packet pad
    assert wait_until(lambda: fake.bulk_in.empty(), timeout=2.0), 'the reader did not keep reading on its own'
    protocol, video, count = LiveProtocol(session), None, 0
    sock.settimeout(1.0)
    while video is None:
        result = protocol.accept(sock.recv(65536))
        count += 1
        video = result.video
    assert video == b''.join(parts) and count == 45
    assert sock.recv(65536) == video_part(session, 0, 45, 0x4000, parts[0])
    assert sock.stats.get('rx_queue_overflow', 0) == 0 and sock.stats['rx_padding'] == 1


def test_malformed_frames_are_counted_and_the_link_keeps_working(opened):
    fake, sock = opened()
    mac = sock.host.mac
    fake.bulk_in.put(b'\x01\x02\x03')                                         # truncated garbage
    fake.bulk_in.put(struct.pack('<2I', 1, 4) + bytes(8))                     # MessageLength below the header
    bad_offset = bytearray(rndis.pack_packet(bytes(60)))
    struct.pack_into('<I', bad_offset, 8, 37)
    fake.bulk_in.put(bytes(bad_offset))                                       # DataOffset not a multiple of 4
    fake.bulk_in.put(rndis.pack_set_complete(5, 0))                           # a control message on bulk
    fake.push(bytes(10))                                                      # Ethernet too short
    fake.push(udp_frame(b'x', mac, bad_checksum=True))                       # IPv4 header checksum
    fake.push(udp_frame(b'x', mac, version=6))                               # not IPv4
    fake.push(udp_frame(b'x', mac, length=200))                              # UDP longer than the packet
    fake.push(eth(mac, GOGGLES_MAC, 0x86DD, bytes(40)))                      # IPv6: ignored
    fake.push(udp_frame(b'x', mac, dst=socket.inet_aton('192.168.60.99')))   # not to us: ignored
    fake.push(udp_frame(b'x', mac, proto=6))                                 # TCP: ignored
    fake.push(udp_frame(b'x', mac, dport=5555))                              # no socket there
    fake.push(udp_frame(b'good', mac))
    sock.settimeout(2.0)
    assert sock.recvfrom(100) == (b'good', ('192.168.60.2', 9003))
    stats = sock.stats
    assert stats['rx_malformed'] == 3 and stats['rx_non_packet'] == 1
    assert stats['malformed'] == 3 and stats['bad_ip_checksum'] == 1
    assert stats['ignored'] == 3 and stats['udp_no_socket'] == 1 and stats['udp_received'] == 1


def test_fragments_are_dropped_and_counted(opened):
    fake, sock = opened()
    mac = sock.host.mac
    fake.push(udp_frame(b'first half', mac, flags_frag=0x2000))      # More Fragments
    fake.push(udp_frame(b'second half', mac, flags_frag=0x00B9))     # offset 185 * 8
    fake.push(udp_frame(b'whole', mac))
    sock.settimeout(2.0)
    assert sock.recv(100) == b'whole'
    assert sock.stats['fragments_dropped'] == 2 and sock.stats['udp_received'] == 1


def test_recv_times_out_and_a_lost_device_ends_the_link(opened):
    fake, sock = opened()
    sock.settimeout(0.1)
    with pytest.raises(socket.timeout):
        sock.recvfrom(100)
    sock.settimeout(0)
    with pytest.raises(BlockingIOError):
        sock.recv(100)
    # The end is reported by the bulk-in reader thread. The test waits for that thread to end (the event itself), not
    # for a recvfrom window racing it, so a late reader cannot turn the answer into socket.timeout.
    reader = next(t for t in sock.host.link._threads if t.name == 'usbnet-bulk-in')
    fake.bulk_in.put(usb.core.USBError('No such device', errno=errno.ENODEV))
    reader.join(30.0)
    assert not reader.is_alive(), 'the reader kept running after the device was lost'
    for timeout in (0, 2.0):            # a non-blocking and a blocking call both report the end, and keep reporting it
        sock.settimeout(timeout)
        with pytest.raises(OSError) as caught:
            sock.recvfrom(100)
        assert not isinstance(caught.value, (socket.timeout, BlockingIOError))
        assert isinstance(caught.value, usbnet.UsbNetError) and caught.value.errno == errno.ENETDOWN
