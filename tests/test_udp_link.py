"""Device-free tests for udp_link: ARP, IPv4/UDP receive and send, bounds.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

The receive vectors are built by this file's own builders (written straight from
RFC 792/793/1191 practice, independent of udp_link) and one full inbound frame,
one full outbound frame and the two ARP frames are pinned as hex literals whose
IP and UDP checksums were verified with this module's own checker before being
written down. The checker itself is deliberately expressed differently from the
implementation (struct.unpack word sums vs. a byte loop), so a shared bug is
harder to hide.
"""
import struct
import sys
import unittest
from pathlib import Path

_HERE = Path(__file__).resolve().parent
for _sub in (_HERE, _HERE.parent / 'tools' / 'goggles-recv'):
    if str(_sub) not in sys.path:
        sys.path.insert(0, str(_sub))

import recv  # noqa: E402
import udp_link  # noqa: E402
from udp_link import MAX_UDP_PAYLOAD, UdpDatagram, UdpLink  # noqa: E402

OUR_MAC = bytes.fromhex('020000000001')
PEER_MAC = bytes.fromhex('aabbccddeeff')

# Full inbound UDP datagram from the goggles (payload = 48 bytes): Ethernet to
# us from the goggles, checksums verified before pinning.
UDP_FRAME = bytes.fromhex(
    '020000000001aabbccddeeff08004500004c0007000040118146c0a83c02c0a8'
    '3c01232b303a0038824430800000000000000000000000000000000000000000'
    '0000000000000000000000000000000000000000000000000000')
# The goggles' ARP request for this host, and their ARP reply to ours:
# Ethernet directions are part of what is pinned (from the goggles, to us).
ARP_REQUEST_TO_US = bytes.fromhex(
    'ffffffffffffaabbccddeeff08060001080006040001aabbccddeeffc0a83c02'
    '000000000000c0a83c01')
ARP_REPLY_FROM_PEER = bytes.fromhex(
    '020000000001aabbccddeeff08060001080006040002aabbccddeeffc0a83c02'
    '020000000001c0a83c01')
# udp_link's own outbound frame for the payload 01020304 after the peer is
# resolved, checksums verified before pinning.
TX_FRAME = bytes.fromhex(
    'aabbccddeeff0200000000010800450000200001000040118178c0a83c01c0a83c02'
    '303a232b000caf1601020304')


def ip4(text):
    return bytes(int(part) for part in text.split('.'))


def sum16(data):
    """The independent checker: struct word sums, folded, RFC 1071 style."""
    if len(data) % 2:
        data += b'\x00'
    words = struct.unpack('>%dH' % (len(data) // 2), data)
    total = sum(words)
    while total > 0xFFFF:
        total = (total & 0xFFFF) + (total >> 16)
    return total


def valid_header(data):
    return sum16(data) == 0xFFFF


def inbound_udp(payload, *, src_ip='192.168.60.2', dst_ip='192.168.60.1',
                sport=9003, dport=12346, protocol=17, udp_checksum=True,
                ip_checksum=True, ident=7, src_mac=PEER_MAC, dst_mac=OUR_MAC):
    """One inbound Ethernet/IPv4/UDP frame, built here, not by the code under test."""
    src, dst = ip4(src_ip), ip4(dst_ip)
    udp_length = 8 + len(payload)
    if udp_checksum:
        pseudo = src + dst + struct.pack('!BBH', 0, protocol, udp_length)
        check = (~sum16(pseudo
                        + struct.pack('!HHHH', sport, dport, udp_length, 0)
                        + payload)) & 0xFFFF
        if check == 0:
            check = 0xFFFF
    else:
        check = 0
    udp = struct.pack('!HHHH', sport, dport, udp_length, check) + payload
    total = 20 + udp_length
    header = struct.pack('!BBHHHBBH4s4s', 0x45, 0, total, ident, 0, 64,
                         protocol, 0, src, dst)
    if ip_checksum:
        header = struct.pack('!BBHHHBBH4s4s', 0x45, 0, total, ident, 0, 64,
                             protocol, (~sum16(header)) & 0xFFFF, src, dst)
    return (dst_mac + src_mac + struct.pack('!H', 0x0800) + header + udp)


def arp_frame(operation, sender_mac, sender_ip, target_mac, target_ip):
    """One ARP frame: a reply goes to the target, a request to the broadcast."""
    body = (struct.pack('!HHBBH', 1, 0x0800, 6, 4, operation)
            + sender_mac + ip4(sender_ip) + target_mac + ip4(target_ip))
    destination = target_mac if operation == 2 else bytes([0xFF]) * 6
    return destination + sender_mac + struct.pack('!H', 0x0806) + body


class LinkTestCase(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.got = []
        self.clock = [0.0]
        self.link = UdpLink(transmit=self.sent.append,
                            on_datagram=self.got.append,
                            local_mac=OUR_MAC, now=lambda: self.clock[0])

    def resolve(self):
        self.link.handle_frame(ARP_REPLY_FROM_PEER, arrival=0.0)

    def last_sent(self):
        return self.sent[-1]


class ConstantsTest(unittest.TestCase):

    def test_the_link_addresses_are_recv_py_s(self):
        self.assertEqual(udp_link.PEER_IP, recv.GOGGLES_HOST)
        self.assertEqual(udp_link.PEER_PORT, recv.GOGGLES_PORT)
        self.assertEqual(udp_link.LOCAL_IP, recv.PC_ADDRESS)
        self.assertEqual(udp_link.LOCAL_PORT, recv.LOCAL_PORT)

    def test_constructor_validation(self):
        with self.assertRaises(TypeError):
            UdpLink(transmit=None, on_datagram=lambda d: None)
        with self.assertRaises(TypeError):
            UdpLink(transmit=lambda f: None, on_datagram=None)
        with self.assertRaises(ValueError):
            UdpLink(transmit=lambda f: None, on_datagram=lambda d: None,
                    local_port=70000)
        with self.assertRaises(ValueError):
            UdpLink(transmit=lambda f: None, on_datagram=lambda d: None,
                    local_mac=bytes(5))
        with self.assertRaises(ValueError):
            UdpLink(transmit=lambda f: None, on_datagram=lambda d: None,
                    local_mac=bytes([0x01, 2, 3, 4, 5, 6]))
        with self.assertRaises(ValueError):
            UdpLink(transmit=lambda f: None, on_datagram=lambda d: None,
                    mac_cache_limit=0)
        with self.assertRaises(ValueError):
            UdpLink(transmit=lambda f: None, on_datagram=lambda d: None,
                    local_ip='not-an-ip')

    def test_the_generated_mac_is_local_and_unicast(self):
        link = UdpLink(transmit=lambda f: None, on_datagram=lambda d: None)
        self.assertEqual(link.local_mac[0] & 0x03, 0x02)
        self.assertEqual(link.local_mac[0] & 0x01, 0)


class ArpTest(LinkTestCase):

    def test_send_before_resolution_broadcasts_one_throttled_request(self):
        self.assertFalse(self.link.send_datagram(b'handshake'))
        self.assertEqual(len(self.sent), 1)
        request = self.sent[0]
        # cross-checked against this file's own ARP builder
        self.assertEqual(request, arp_frame(1, OUR_MAC, '192.168.60.1',
                                           bytes(6), '192.168.60.2'))
        self.assertEqual(request[:6], bytes([0xFF]) * 6)
        self.assertEqual(request[6:12], OUR_MAC)
        self.assertEqual(struct.unpack('!H', request[12:14])[0], 0x0806)
        self.assertEqual(struct.unpack('!H', request[20:22])[0], 1)   # request
        self.assertEqual(request[32:38], bytes(6))                    # no target yet
        self.assertEqual(request[38:42], ip4('192.168.60.2'))
        stats = self.link.stats
        self.assertEqual((stats.arp_pending_drops, stats.arp_requests_sent),
                         (1, 1))

    def test_requests_are_throttled_to_one_per_second(self):
        for _ in range(3):
            self.link.send_datagram(b'x')
        self.assertEqual(len(self.sent), 1)
        self.clock[0] += 1.1
        self.link.send_datagram(b'x')
        self.assertEqual(len(self.sent), 2)

    def test_an_arp_reply_resolves_the_peer(self):
        self.resolve()
        self.assertEqual(self.link.peer_mac, PEER_MAC)
        self.assertTrue(self.link.send_datagram(b'hello'))
        self.assertEqual(self.last_sent()[:6], PEER_MAC)
        self.assertEqual(self.link.stats.arp_replies_in, 1)

    def test_an_arp_request_for_us_is_answered(self):
        self.link.handle_frame(ARP_REQUEST_TO_US, arrival=1.0)
        # our reply goes to the requester (direction pinned by the builder)
        expected = arp_frame(2, OUR_MAC, '192.168.60.1', PEER_MAC,
                             '192.168.60.2')
        self.assertEqual(self.last_sent(), expected)
        self.assertEqual(self.link.stats.arp_requests_answered, 1)
        # and the sender is learned on the way
        self.assertEqual(self.link.peer_mac, PEER_MAC)

    def test_an_arp_request_for_another_host_is_ignored(self):
        other = arp_frame(1, PEER_MAC, '192.168.60.2', bytes(6),
                          '192.168.60.9')
        self.link.handle_frame(other, arrival=1.0)
        self.assertEqual(self.sent, [])
        self.assertEqual(self.link.stats.arp_requests_answered, 0)
        self.assertEqual(self.link.stats.arp_requests_in, 1)

    def test_a_short_arp_frame_is_malformed(self):
        frame = bytes([0xFF]) * 6 + OUR_MAC + struct.pack('!H', 0x0806) + bytes(10)
        self.link.handle_frame(frame, arrival=1.0)
        self.assertEqual(self.link.stats.malformed, 1)

    def test_an_arp_frame_of_another_hardware_type_is_malformed(self):
        body = struct.pack('!HHBBH', 6, 0x0800, 6, 4, 1) + bytes(20)
        self.link.handle_frame(bytes([0xFF]) * 6 + OUR_MAC
                               + struct.pack('!H', 0x0806) + body, arrival=1.0)
        self.assertEqual(self.link.stats.malformed, 1)


class ReceiveTest(LinkTestCase):

    def test_a_udp_datagram_is_delivered_with_its_arrival_stamp(self):
        self.link.handle_frame(UDP_FRAME, arrival=42.0)
        self.assertEqual(len(self.got), 1)
        datagram = self.got[0]
        self.assertIsInstance(datagram, UdpDatagram)
        self.assertEqual(datagram.payload, bytes.fromhex('30800000') + bytes(44))
        self.assertEqual(datagram.src_ip, '192.168.60.2')
        self.assertEqual(datagram.src_port, 9003)
        self.assertEqual(datagram.dst_port, 12346)
        self.assertEqual(datagram.arrival, 42.0)
        self.assertEqual(self.link.stats.datagrams_in, 1)
        # the peer's MAC is learned from its own frames
        self.assertEqual(self.link.peer_mac, PEER_MAC)

    def test_a_datagram_for_another_host_is_dropped(self):
        frame = inbound_udp(bytes(48), dst_ip='192.168.60.9')
        self.link.handle_frame(frame, arrival=1.0)
        self.assertEqual(self.got, [])
        self.assertEqual(self.link.stats.not_for_us, 1)

    def test_a_non_ip_frame_is_dropped(self):
        frame = PEER_MAC + OUR_MAC + struct.pack('!H', 0x86DD) + bytes(40)
        self.link.handle_frame(frame, arrival=1.0)
        self.assertEqual(self.got, [])
        self.assertEqual(self.link.stats.non_ipv4, 1)

    def test_a_frame_shorter_than_an_ethernet_header_is_malformed(self):
        self.link.handle_frame(b'\x01\x02', arrival=1.0)
        self.assertEqual(self.link.stats.malformed, 1)

    def test_a_truncated_ip_header_is_malformed(self):
        frame = PEER_MAC + OUR_MAC + struct.pack('!H', 0x0800) + b'\x45\x00\x00'
        self.link.handle_frame(frame, arrival=1.0)
        self.assertEqual(self.link.stats.malformed, 1)

    def test_an_impossible_total_length_is_malformed(self):
        frame = bytearray(inbound_udp(bytes(48)))
        struct.pack_into('!H', frame, 16, 4000)      # before the checksum check
        self.link.handle_frame(bytes(frame), arrival=1.0)
        self.assertEqual(self.got, [])
        self.assertEqual(self.link.stats.malformed, 1)

    def test_a_corrupt_ip_checksum_is_dropped(self):
        frame = bytearray(inbound_udp(bytes(48)))
        frame[14 + 10] ^= 0xFF                       # flip a header byte
        self.link.handle_frame(bytes(frame), arrival=1.0)
        self.assertEqual(self.got, [])
        self.assertEqual(self.link.stats.checksum_errors, 1)

    def test_a_corrupt_udp_checksum_is_dropped(self):
        frame = bytearray(inbound_udp(bytes(48)))
        frame[-1] ^= 0xFF                            # payload byte changed
        self.link.handle_frame(bytes(frame), arrival=1.0)
        self.assertEqual(self.got, [])
        self.assertEqual(self.link.stats.checksum_errors, 1)

    def test_a_zero_udp_checksum_is_accepted_as_not_computed(self):
        frame = inbound_udp(bytes(48), udp_checksum=False)
        self.link.handle_frame(frame, arrival=1.0)
        self.assertEqual(len(self.got), 1)

    def test_a_tcp_segment_to_us_is_counted_not_delivered(self):
        frame = inbound_udp(bytes(8), protocol=6)
        self.link.handle_frame(frame, arrival=1.0)
        self.assertEqual(self.got, [])
        self.assertEqual(self.link.stats.non_udp, 1)

    def test_an_impossible_udp_length_is_malformed(self):
        frame = bytearray(inbound_udp(bytes(48)))
        struct.pack_into('!H', frame, 38, 4)         # below the 8-byte header
        self.link.handle_frame(bytes(frame), arrival=1.0)
        self.assertEqual(self.got, [])
        self.assertEqual(self.link.stats.malformed, 1)

    def test_the_pinned_frame_still_passes_the_independent_checker(self):
        # guards the guard: if this fails, the pinned literal itself is wrong
        self.assertTrue(valid_header(UDP_FRAME[14:34]))
        udp_length = struct.unpack('!H', UDP_FRAME[38:40])[0]
        pseudo = (UDP_FRAME[26:30] + UDP_FRAME[30:34]
                  + struct.pack('!BBH', 0, 17, udp_length))
        self.assertTrue(valid_header(pseudo + UDP_FRAME[34:34 + udp_length]))


class SendTest(LinkTestCase):

    def test_a_datagram_becomes_the_pinned_frame(self):
        self.resolve()
        self.assertTrue(self.link.send_datagram(b'\x01\x02\x03\x04'))
        self.assertEqual(self.last_sent(), TX_FRAME)
        self.assertEqual(self.link.stats.datagrams_out, 1)
        # and the checker agrees about this very frame
        self.assertTrue(valid_header(TX_FRAME[14:34]))

    def test_consecutive_datagrams_increment_the_ip_id_and_stay_valid(self):
        self.resolve()
        self.link.send_datagram(b'one')
        self.link.send_datagram(b'two')
        first_id = struct.unpack('!H', self.sent[0][18:20])[0]
        second_id = struct.unpack('!H', self.sent[1][18:20])[0]
        self.assertEqual((first_id, second_id), (1, 2))
        for frame in self.sent:
            self.assertTrue(valid_header(frame[14:34]))
            udp_length = struct.unpack('!H', frame[38:40])[0]
            pseudo = (frame[26:30] + frame[30:34]
                      + struct.pack('!BBH', 0, 17, udp_length))
            self.assertTrue(valid_header(pseudo + frame[34:34 + udp_length]))

    def test_an_oversized_payload_is_refused_not_fragmented(self):
        self.resolve()
        with self.assertRaises(ValueError):
            self.link.send_datagram(bytes(MAX_UDP_PAYLOAD + 1))
        self.assertTrue(self.link.send_datagram(bytes(MAX_UDP_PAYLOAD)))
        self.assertEqual(len(self.sent), 1)

    def test_a_non_bytes_payload_is_refused(self):
        self.resolve()
        with self.assertRaises(TypeError):
            self.link.send_datagram(bytearray(b'x'))

    def test_a_refused_transmit_drops_and_counts(self):
        self.resolve()
        def refuse(_frame):
            raise RuntimeError('session not ready')
        link = UdpLink(transmit=refuse, on_datagram=self.got.append,
                       local_mac=OUR_MAC, now=lambda: self.clock[0])
        link._remember('192.168.60.2', PEER_MAC)
        self.assertFalse(link.send_datagram(b'x'))
        self.assertEqual(link.stats.tx_refused, 1)
        self.assertEqual(link.stats.datagrams_out, 0)


class CacheTest(LinkTestCase):

    def test_the_mac_cache_is_bounded_and_evicts_the_oldest(self):
        link = UdpLink(transmit=self.sent.append, on_datagram=self.got.append,
                       local_mac=OUR_MAC, mac_cache_limit=2,
                       now=lambda: self.clock[0])
        link.handle_frame(ARP_REPLY_FROM_PEER, arrival=0.0)   # peer learned (1)
        for host in ('192.168.60.3', '192.168.60.4'):
            body = (struct.pack('!HHBBH', 1, 0x0800, 6, 4, 2)
                    + PEER_MAC + ip4(host) + OUR_MAC + ip4('192.168.60.1'))
            frame = OUR_MAC + PEER_MAC + struct.pack('!H', 0x0806) + body
            link.handle_frame(frame, arrival=0.0)
        # limit 2: the peer was the oldest and is gone
        self.assertIsNone(link.peer_mac)
        self.assertFalse(link.send_datagram(b'x'))           # asks ARP again
        self.assertEqual(link.stats.arp_pending_drops, 1)
        self.assertEqual(link.stats.arp_requests_sent, 1)


if __name__ == '__main__':
    unittest.main()
