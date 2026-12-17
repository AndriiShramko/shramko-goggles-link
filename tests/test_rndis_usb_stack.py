"""End-to-end test of the transport stack over a fake goggles device.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

usb_transport + rndis_usb_session + udp_link + the existing LiveProtocol, wired
exactly as a receiver would wire them, against a fake device that answers the
RNDIS control channel like a real gadget (INITIALIZE, packet filter, reset,
keepalive), speaks ARP, and streams video as UDP inside RNDIS packets split at
awkward boundaries. This is the compatibility proof for the existing receiver
layer: the handshake is confirmed, a two-part video unit reassembles and its
acknowledgement comes back out over the link.

No hardware, no libusb, no network: everything is faked at the object boundary.
"""
import struct
import sys
import unittest
from pathlib import Path

_HERE = Path(__file__).resolve().parent
for _sub in (_HERE, _HERE.parent / 'tools' / 'goggles-recv'):
    if str(_sub) not in sys.path:
        sys.path.insert(0, str(_sub))

import libusb_native as ln  # noqa: E402
import rndis  # noqa: E402
from live_protocol import LiveProtocol  # noqa: E402
from rndis_session import SessionState  # noqa: E402
from rndis_usb_session import RndisUsbSession  # noqa: E402
from udp_link import UdpLink  # noqa: E402
from usb_transport import DeviceSelector, UsbRndisTransport  # noqa: E402
from fake_usb import FakeHandle, FakeLib  # noqa: E402

OUR_MAC = bytes.fromhex('020000000001')
PEER_MAC = bytes.fromhex('aabbccddeeff')
SESSION_ID = 0xDD3A
DEVICE_MAX_TRANSFER = 1580


def ip4(text):
    return bytes(int(part) for part in text.split('.'))


def sum16(data):
    if len(data) % 2:
        data += b'\x00'
    words = struct.unpack('>%dH' % (len(data) // 2), data)
    total = sum(words)
    while total > 0xFFFF:
        total = (total & 0xFFFF) + (total >> 16)
    return total


def goggles_udp_frame(payload, sport=9003, dport=12346):
    """One inbound Ethernet/IPv4/UDP frame from the fake goggles."""
    src, dst = ip4('192.168.60.2'), ip4('192.168.60.1')
    udp_length = 8 + len(payload)
    pseudo = src + dst + struct.pack('!BBH', 0, 17, udp_length)
    check = (~sum16(pseudo
                    + struct.pack('!HHHH', sport, dport, udp_length, 0)
                    + payload)) & 0xFFFF or 0xFFFF
    udp = struct.pack('!HHHH', sport, dport, udp_length, check) + payload
    total = 20 + udp_length
    header = struct.pack('!BBHHHBBH4s4s', 0x45, 0, total, 7, 0, 64, 17, 0,
                         src, dst)
    header = struct.pack('!BBHHHBBH4s4s', 0x45, 0, total, 7, 0, 64, 17,
                         (~sum16(header)) & 0xFFFF, src, dst)
    return (OUR_MAC + PEER_MAC + struct.pack('!H', 0x0800) + header + udp)


def confirm_packet(session_id=SESSION_ID):
    """The goggles' type-0 confirmation (LiveProtocol's own layout)."""
    packet = bytearray(8)
    struct.pack_into('<H', packet, 0, 8 | 0x8000)
    struct.pack_into('<H', packet, 2, session_id)
    packet[6] = 0
    packet[7] = LiveProtocol.header_xor(packet)
    return bytes(packet)


def video_packet(session_id, part, count, sequence, payload):
    """One type-2 video datagram, laid out the way the goggles lay theirs out."""
    packet = bytearray(bytes(20) + payload)
    struct.pack_into('<H', packet, 0, (20 + len(payload)) | 0x8000)
    struct.pack_into('<H', packet, 2, session_id)
    struct.pack_into('<H', packet, 4, sequence)
    packet[6] = 2
    packet[7] = LiveProtocol.header_xor(packet)
    packet[17] = count | ((part & 1) << 7)
    packet[18] = (part >> 1) & 0xFF
    packet[19] = (part >> 9) & 0xFF
    return bytes(packet)


class FakeGoggles:
    """The device side: RNDIS control answers, ARP, UDP receive and send."""

    def __init__(self, handle):
        self.handle = handle
        self.sets = []
        self.halted = False
        self.received_udp = []
        self.host_frames = 0
        handle.control_out_handler = self.handle_control
        handle.bulk_out_hook = self.handle_host_frame

    # -- control channel ---------------------------------------------------
    def handle_control(self, message):
        message_type = struct.unpack_from('<I', message)[0]
        if message_type == 0x00000002:                    # INITIALIZE
            request_id, _major, _minor, _limit = rndis.unpack_initialize(message)
            return rndis.pack_initialize_complete(request_id, 0, 1, 0, 1,
                                                  DEVICE_MAX_TRANSFER, 0)
        if message_type == 0x00000005:                    # SET
            request = rndis.unpack_set(message)
            self.sets.append((request.oid, request.information))
            return rndis.pack_set_complete(request.request_id, 0)
        if message_type == 0x00000006:                    # RESET
            return struct.pack('<4I', 0x80000006, 16, 0, 0)
        if message_type == 0x00000008:                    # KEEPALIVE
            request_id = struct.unpack_from('<I', message, 8)[0]
            return struct.pack('<4I', 0x80000008, 16, request_id, 0)
        if message_type == 0x00000003:                    # HALT
            self.halted = True
        return None

    # -- data channel ------------------------------------------------------
    def handle_host_frame(self, message):
        self.host_frames += 1
        frame = rndis.unpack_packet(message)
        ethertype = struct.unpack_from('!H', frame, 12)[0]
        if ethertype == 0x0806:                           # ARP
            operation = struct.unpack_from('!H', frame, 20)[0]
            if operation == 1:
                # The host asked who has an address on this link; the goggles
                # answer with their own MAC either way (they are the only
                # other station here).
                body = (struct.pack('!HHBBH', 1, 0x0800, 6, 4, 2)
                        + PEER_MAC + ip4('192.168.60.2')
                        + OUR_MAC + ip4('192.168.60.1'))
                reply = OUR_MAC + PEER_MAC + struct.pack('!H', 0x0806) + body
                self.queue_frame(reply)
            return
        if ethertype != 0x0800:
            return
        udp = frame[34:]
        _sport, dport, length, _check = struct.unpack_from('!HHHH', udp, 0)
        payload = udp[8:length]
        self.received_udp.append(payload)
        if payload and payload[0] == 0x30:                # a handshake: confirm
            self.queue_frame(goggles_udp_frame(confirm_packet()))

    def queue_frame(self, frame):
        """Put one goggles frame on the wire as an RNDIS packet, split at an
        awkward boundary so the framing path is exercised."""
        message = rndis.pack_packet(frame)
        cut = max(len(message) - 3, 1)
        self.handle.deliver(message[:cut])
        self.handle.deliver(message[cut:])

    def send_video(self, parts, sequence=0x2000):
        for index, payload in enumerate(parts):
            # a unit's part p carries sequence base + p*8 (LiveProtocol's layout)
            self.queue_frame(goggles_udp_frame(
                video_packet(SESSION_ID, index, len(parts),
                             sequence + index * 8, payload)))


class StackTestCase(unittest.TestCase):
    def setUp(self):
        self.lib = FakeLib()
        self.handle = FakeHandle(self.lib, None)
        self.lib.handle = self.handle
        self.goggles = FakeGoggles(self.handle)
        self.clock = list(self.lib.time)
        self.logs = []
        self.failures = []
        self.confirmed = []
        self.video = []

        self.transport = UsbRndisTransport(
            lib=self.lib, selector=DeviceSelector(1, (1,)), receive_pool=4,
            now=lambda: self.clock[0], log=self.logs.append)
        self.transport.open()

        self.protocol = LiveProtocol(SESSION_ID)
        self.link = None            # built below; transmit closes over session
        self.session = RndisUsbSession(
            transport=self.transport,
            on_frame=self._to_link,
            on_event=lambda name, detail: None,
            on_failure=self.failures.append,
            now=lambda: self.clock[0], log=self.logs.append)
        self.link = UdpLink(
            transmit=lambda frame: self.session.send_frame(frame),
            on_datagram=self._to_protocol,
            local_mac=OUR_MAC, now=lambda: self.clock[0], log=self.logs.append)

    def _to_link(self, frame, arrival):
        self.link.handle_frame(frame, arrival)

    def _to_protocol(self, datagram):
        result = self.protocol.accept(datagram.payload)
        if result.confirmed:
            self.confirmed.append(datagram.arrival)
        if result.acknowledgement is not None:
            self.link.send_datagram(result.acknowledgement)
        if result.video is not None:
            self.video.append(result.video)

    def pump(self, rounds=5, advance=0.1):
        for _round in range(rounds):
            self.clock[0] += advance
            self.session.pump()

    def reach_ready(self, rounds=20):
        self.session.start()
        for _ in range(rounds):
            if self.session.state is SessionState.READY:
                return
            self.pump(rounds=1)
        self.fail('the session never reached READY (state %s)'
                  % self.session.state.value)

    def tearDown(self):
        self.session.close()


class HandshakeAndVideoTest(StackTestCase):

    def test_the_whole_stack_carries_a_session_and_a_video_unit(self):
        self.reach_ready()
        self.assertEqual(self.session.state, SessionState.READY)
        # the goggles saw INITIALIZE and the packet filter
        self.assertEqual(self.goggles.sets[0][0], 0x0001010E)
        self.assertEqual(self.goggles.sets[0][1], struct.pack('<I', 0x0000000F))

        # first handshake: the peer MAC is unknown, one ARP request goes out
        self.assertFalse(self.link.send_datagram(
            self.protocol.create_handshake()))
        self.pump()                                  # ARP reply travels back
        self.assertEqual(self.link.peer_mac, PEER_MAC)
        # second attempt (the protocol layer's own retry): now it is delivered
        self.assertTrue(self.link.send_datagram(
            self.protocol.create_handshake()))
        self.pump()
        self.assertEqual(self.goggles.received_udp[0],
                         self.protocol.create_handshake())
        self.assertEqual(len(self.confirmed), 1)     # the goggles confirmed it

        # the goggles stream one two-part video unit, split across bulk reads
        part_a, part_b = bytes(range(100)), bytes(range(100, 180))
        self.goggles.send_video([part_a, part_b])
        self.pump(rounds=6)
        self.assertEqual(self.video, [part_a + part_b])

        # the acknowledgement went back out over the link
        acks = [payload for payload in self.goggles.received_udp
                if len(payload) == 30 and payload[6] == 4]
        self.assertEqual(len(acks), 1)

        # counters line up on every layer
        stats = self.transport.stats
        self.assertGreater(stats.messages, 0)
        self.assertEqual(stats.framing_errors, 0)
        self.assertGreater(self.session.stats.frames, 0)
        self.assertEqual(self.session.stats.bulk_non_packets, 0)
        self.assertGreater(self.link.stats.datagrams_in, 0)
        self.assertGreater(self.link.stats.datagrams_out, 0)
        self.assertEqual(self.failures, [])
        self.assertIsNone(self.transport.failure)

    def test_open_diagnostics_carry_the_place_and_no_strings(self):
        self.assertTrue(any('bus 1 port 1' in line for line in self.logs))
        self.assertTrue(any('bulk IN 0x82' in line for line in self.logs))
        for line in self.logs:
            self.assertNotIn('serial', line.lower())


class FailureAndCleanupTest(StackTestCase):

    def test_a_broken_bulk_stream_stops_the_session_and_closes_cleanly(self):
        self.reach_ready()
        self.handle.deliver(struct.pack('<2I', 0x00000004, 0xFFFF))
        self.pump()
        self.assertEqual(len(self.failures), 1)
        self.assertIn('framing error', self.failures[0])
        # closing afterwards still cancels, frees and releases everything
        self.session.close()
        self.assertEqual([t.state for t in self.handle.transfers],
                         ['freed'] * 4)
        self.assertEqual(self.handle.releases, [1, 0])
        self.assertTrue(self.handle.closed)

    def test_a_control_disconnect_is_reported_once_and_closes(self):
        self.reach_ready()
        self.handle.control_in_error = ln.LibUsbError(
            'gone', ln.ERROR_NO_DEVICE, 'NO_DEVICE')
        self.pump()
        self.assertEqual(len(self.failures), 1)
        self.assertIn('control read failed', self.failures[0])
        self.session.close()
        self.assertEqual([t.state for t in self.handle.transfers],
                         ['freed'] * 4)
        self.assertTrue(self.handle.closed)

    def test_close_halts_the_device_and_is_idempotent(self):
        self.reach_ready()
        self.session.close()
        self.assertTrue(self.goggles.halted)
        self.assertEqual(self.session.stats.halt_sent, 1)
        self.session.close()
        self.assertEqual(self.session.stats.halt_sent, 1)
        self.assertTrue(self.handle.closed)

    def test_a_failed_session_still_delivers_nothing_silently(self):
        self.reach_ready()
        self.handle.control_in_error = ln.LibUsbError(
            'gone', ln.ERROR_NO_DEVICE, 'NO_DEVICE')
        self.pump()
        pumps = self.lib.events_calls
        self.pump()
        self.pump()
        self.assertEqual(self.lib.events_calls, pumps)   # a dead driver is quiet


if __name__ == '__main__':
    unittest.main()
