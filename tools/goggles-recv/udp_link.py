"""The userspace Ethernet/IPv4/UDP edge of the goggles' RNDIS link.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

macOS has no RNDIS network interface, so nothing in the kernel can give this host
an IP address on the goggles' link. This module is the small piece of network edge
that would otherwise be there, and only that: it turns the Ethernet frames the
transport delivers back into UDP datagrams for the existing protocol layer
(``live_protocol.LiveProtocol``), and wraps outgoing datagrams into frames with
correct IPv4 and UDP checksums. It answers ARP for this host's address and
resolves the goggles' address once, with a bounded MAC cache; it knows nothing
about RNDIS, USB or video.

The link addresses default to the ones ``recv.py`` uses on the Windows adapter
(this host 192.168.60.1:12346, the goggles 192.168.60.2:9003);
``tests/test_udp_link.py`` pins them to recv.py's constants.

Timing: ``handle_frame`` takes the arrival stamp from the transport (host
processing time) and passes it to ``on_datagram`` unchanged. Nothing here assumes
a frame rate, invents presentation timing or reorders anything: that decision
belongs to the layer above.

Failures are predictable and one-directional: a bad or not-for-us frame is
counted and dropped, a datagram whose destination MAC is not known yet is dropped
after one throttled ARP request (the protocol layer's own retry, for example the
handshake's once-a-second resend, covers it), and a refusal from ``transmit`` is
counted and dropped. No method raises for wire content; misuse of the constructor
and of ``send_datagram`` argument types raises on purpose.
"""
import ipaddress
import os
import struct
import time
from typing import NamedTuple

#: The link addresses, identical to the constants recv.py uses (pinned by test).
PEER_IP = '192.168.60.2'
PEER_PORT = 9003
LOCAL_IP = '192.168.60.1'
LOCAL_PORT = 12346

ETHERTYPE_IPV4 = 0x0800
ETHERTYPE_ARP = 0x0806
ARP_HTYPE_ETHERNET = 1
ARP_OPER_REQUEST = 1
ARP_OPER_REPLY = 2
IP_PROTOCOL_UDP = 17

#: IPv4/UDP: an Ethernet MTU of 1500 minus both headers. Larger datagrams are
#: refused rather than fragmented: the goggles' protocol never needs them.
MAX_UDP_PAYLOAD = 1472

#: One ARP request at most this often per unresolved destination.
ARP_RETRY_SECONDS = 1.0

#: Bound on the learned address table (IP -> MAC).
MAC_CACHE_LIMIT = 8

_ETHER = struct.Struct('!6s6sH')
_ARP_FIXED = struct.Struct('!HHBBH')
_IP_HEADER = struct.Struct('!BBHHHBBH4s4s')
_UDP_HEADER = struct.Struct('!HHHH')


class UdpDatagram(NamedTuple):
    """One received UDP datagram with the transport's arrival stamp."""

    payload: bytes
    src_ip: str
    src_port: int
    dst_port: int
    arrival: float


class LinkStats(NamedTuple):
    """Counters of the edge's work. No payloads, no identifiers."""

    frames_in: int
    frames_out: int
    datagrams_in: int
    datagrams_out: int
    arp_requests_in: int
    arp_requests_answered: int
    arp_replies_in: int
    arp_requests_sent: int
    arp_pending_drops: int
    not_for_us: int
    non_ipv4: int
    non_udp: int
    malformed: int
    checksum_errors: int
    tx_refused: int


def checksum(data):
    """The RFC 1071 ones-complement sum over 16-bit big-endian words.

    A correct header with its checksum field filled in sums to 0.
    """
    if len(data) % 2:
        data = data + b'\x00'
    total = 0
    for offset in range(0, len(data), 2):
        total += (data[offset] << 8) | data[offset + 1]
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return (~total) & 0xFFFF


class UdpLink:
    """One host-side link edge: datagrams out, datagrams in, ARP between them.

    ``transmit(frame)`` sends one Ethernet frame to the transport (it may refuse
    by raising; that drops the datagram and is counted). ``on_datagram(datagram)``
    receives everything addressed to this host and must not raise.
    """

    def __init__(self, *, transmit, on_datagram, local_ip=LOCAL_IP,
                 local_port=LOCAL_PORT, peer_ip=PEER_IP, peer_port=PEER_PORT,
                 local_mac=None, now=time.monotonic, log=None,
                 arp_retry_seconds=ARP_RETRY_SECONDS,
                 mac_cache_limit=MAC_CACHE_LIMIT):
        if not callable(transmit) or not callable(on_datagram):
            raise TypeError('transmit and on_datagram must be callable')
        for name, port in (('local_port', local_port), ('peer_port', peer_port)):
            if type(port) is not int or not 0 <= port <= 0xFFFF:
                raise ValueError('%s must be a 16-bit unsigned integer, got %r'
                                 % (name, port))
        if type(mac_cache_limit) is not int or mac_cache_limit < 1:
            raise ValueError('mac_cache_limit must be a positive integer, got %r'
                             % (mac_cache_limit,))
        self._transmit = transmit
        self._on_datagram = on_datagram
        self._local_ip_text = str(ipaddress.IPv4Address(local_ip))
        self._peer_ip_text = str(ipaddress.IPv4Address(peer_ip))
        self._local_ip = ipaddress.IPv4Address(local_ip).packed
        self._peer_ip = ipaddress.IPv4Address(peer_ip).packed
        self._local_port = local_port
        self._peer_port = peer_port
        if local_mac is None:
            local_mac = bytes([0x02]) + os.urandom(5)   # locally administered, unicast
        if not isinstance(local_mac, bytes) or len(local_mac) != 6:
            raise ValueError('local_mac must be 6 bytes, got %r' % (local_mac,))
        if local_mac[0] & 0x01:
            raise ValueError('local_mac must be a unicast address, got %r'
                             % (local_mac,))
        self._local_mac = local_mac
        self._now = now
        self._log = log
        self._arp_retry_seconds = arp_retry_seconds
        self._mac_cache_limit = mac_cache_limit
        self._mac_cache = {}
        self._last_arp_request = None
        self._ip_id = 0

        self._frames_in = 0
        self._frames_out = 0
        self._datagrams_in = 0
        self._datagrams_out = 0
        self._arp_requests_in = 0
        self._arp_requests_answered = 0
        self._arp_replies_in = 0
        self._arp_requests_sent = 0
        self._arp_pending_drops = 0
        self._not_for_us = 0
        self._non_ipv4 = 0
        self._non_udp = 0
        self._malformed = 0
        self._checksum_errors = 0
        self._tx_refused = 0

    # -- view --------------------------------------------------------------

    @property
    def local_mac(self):
        return self._local_mac

    @property
    def peer_mac(self):
        """The goggles' MAC address once learned from ARP or their frames, else None."""
        return self._mac_cache.get(self._peer_ip_text)

    @property
    def stats(self):
        return LinkStats(
            frames_in=self._frames_in,
            frames_out=self._frames_out,
            datagrams_in=self._datagrams_in,
            datagrams_out=self._datagrams_out,
            arp_requests_in=self._arp_requests_in,
            arp_requests_answered=self._arp_requests_answered,
            arp_replies_in=self._arp_replies_in,
            arp_requests_sent=self._arp_requests_sent,
            arp_pending_drops=self._arp_pending_drops,
            not_for_us=self._not_for_us,
            non_ipv4=self._non_ipv4,
            non_udp=self._non_udp,
            malformed=self._malformed,
            checksum_errors=self._checksum_errors,
            tx_refused=self._tx_refused)

    # -- receiving ---------------------------------------------------------

    def handle_frame(self, frame, arrival):
        """One Ethernet frame from the transport; drops and counts anything bad."""
        self._frames_in += 1
        if not isinstance(frame, (bytes, bytearray)) or len(frame) < _ETHER.size:
            self._malformed += 1
            return
        frame = bytes(frame)
        _dst, src_mac, ethertype = _ETHER.unpack_from(frame, 0)
        if ethertype == ETHERTYPE_ARP:
            self._handle_arp(frame[_ETHER.size:], src_mac)
            return
        if ethertype != ETHERTYPE_IPV4:
            self._non_ipv4 += 1
            return
        self._handle_ipv4(frame[_ETHER.size:], src_mac, arrival)

    def _handle_arp(self, body, src_mac):
        if len(body) < 28:
            self._malformed += 1
            return
        htype, ptype, hlen, plen, operation = _ARP_FIXED.unpack_from(body, 0)
        if (htype, ptype, hlen, plen) != (ARP_HTYPE_ETHERNET, ETHERTYPE_IPV4, 6, 4):
            self._malformed += 1
            return
        sender_mac = body[8:14]
        sender_ip = str(ipaddress.IPv4Address(body[14:18]))
        target_ip = body[24:28]
        self._remember(sender_ip, sender_mac)
        if operation == ARP_OPER_REQUEST:
            self._arp_requests_in += 1
            if target_ip == self._local_ip:
                self._arp_requests_answered += 1
                self._transmit_now(
                    self._build_arp(sender_mac, sender_ip, ARP_OPER_REPLY))
        elif operation == ARP_OPER_REPLY:
            self._arp_replies_in += 1

    def _handle_ipv4(self, packet, src_mac, arrival):
        if len(packet) < _IP_HEADER.size:
            self._malformed += 1
            return
        version, ihl_word = packet[0] >> 4, packet[0] & 0x0F
        header_length = ihl_word * 4
        if version != 4 or header_length < _IP_HEADER.size or header_length > len(packet):
            self._malformed += 1
            return
        total_length = struct.unpack_from('!H', packet, 2)[0]
        if total_length < header_length or total_length > len(packet):
            self._malformed += 1
            return
        if checksum(packet[:header_length]) != 0:
            self._checksum_errors += 1
            return
        source = packet[12:16]
        destination = packet[16:20]
        if destination != self._local_ip:
            self._not_for_us += 1
            return
        if packet[9] != IP_PROTOCOL_UDP:
            self._non_udp += 1
            return
        datagram = packet[header_length:total_length]
        if len(datagram) < _UDP_HEADER.size:
            self._malformed += 1
            return
        source_port, _destination_port, udp_length, udp_checksum = \
            _UDP_HEADER.unpack_from(datagram, 0)
        if udp_length < _UDP_HEADER.size or udp_length > len(datagram):
            self._malformed += 1
            return
        if udp_checksum != 0:
            pseudo = (source + destination
                      + struct.pack('!BBH', 0, IP_PROTOCOL_UDP, udp_length))
            if checksum(pseudo + datagram[:udp_length]) != 0:
                self._checksum_errors += 1
                return
        if source == self._peer_ip:
            self._remember(self._peer_ip_text, src_mac)
        payload = datagram[_UDP_HEADER.size:udp_length]
        self._datagrams_in += 1
        self._on_datagram(UdpDatagram(
            payload=payload,
            src_ip=str(ipaddress.IPv4Address(source)),
            src_port=source_port,
            dst_port=_destination_port,
            arrival=arrival))

    # -- sending -----------------------------------------------------------

    def send_datagram(self, payload):
        """Send one UDP datagram to the goggles; False when it was dropped.

        Drops (and counts) when the goggles' MAC is not known yet (after sending
        one throttled ARP request), when the transport refuses the frame, or when
        the payload is too big for one Ethernet frame - which raises instead for
        a programming error (wrong type, over 1472 bytes).
        """
        if not isinstance(payload, bytes):
            raise TypeError('payload must be bytes, got %r' % (type(payload).__name__,))
        if len(payload) > MAX_UDP_PAYLOAD:
            raise ValueError('payload of %d bytes exceeds the %d-byte link MTU'
                             % (len(payload), MAX_UDP_PAYLOAD))
        destination_mac = self._mac_cache.get(self._peer_ip_text)
        if destination_mac is None:
            self._send_arp_request()
            self._arp_pending_drops += 1
            return False
        frame = self._build_udp_frame(payload, destination_mac)
        if not self._transmit_now(frame):
            return False
        self._datagrams_out += 1
        return True

    def _build_udp_frame(self, payload, destination_mac):
        udp_length = _UDP_HEADER.size + len(payload)
        # RFC 768 pseudo-header: source, destination, zero, protocol, length
        # (12 bytes, even - an odd pseudo-header would shift every word).
        pseudo = (self._local_ip + self._peer_ip
                  + struct.pack('!BBH', 0, IP_PROTOCOL_UDP, udp_length))
        udp_checksum = checksum(
            pseudo + _UDP_HEADER.pack(self._local_port, self._peer_port,
                                      udp_length, 0) + payload)
        if udp_checksum == 0:
            udp_checksum = 0xFFFF          # RFC 768: zero means "not computed"
        udp = (_UDP_HEADER.pack(self._local_port, self._peer_port, udp_length,
                                udp_checksum) + payload)
        self._ip_id = (self._ip_id + 1) & 0xFFFF
        total_length = _IP_HEADER.size + udp_length
        header = _IP_HEADER.pack(0x45, 0, total_length, self._ip_id, 0, 64,
                                 IP_PROTOCOL_UDP, 0, self._local_ip, self._peer_ip)
        header = _IP_HEADER.pack(0x45, 0, total_length, self._ip_id, 0, 64,
                                 IP_PROTOCOL_UDP, checksum(header),
                                 self._local_ip, self._peer_ip)
        return (destination_mac + self._local_mac
                + struct.pack('!H', ETHERTYPE_IPV4) + header + udp)

    def _send_arp_request(self):
        now = self._now()
        if (self._last_arp_request is not None
                and now - self._last_arp_request < self._arp_retry_seconds):
            return
        self._last_arp_request = now
        request = self._build_arp(bytes(6), self._peer_ip_text, ARP_OPER_REQUEST)
        if self._transmit_now(request):
            self._arp_requests_sent += 1

    def _build_arp(self, target_mac, target_ip_text, operation):
        target_ip = ipaddress.IPv4Address(target_ip_text).packed
        body = _ARP_FIXED.pack(ARP_HTYPE_ETHERNET, ETHERTYPE_IPV4, 6, 4, operation)
        body += self._local_mac + self._local_ip + target_mac + target_ip
        if operation == ARP_OPER_REPLY and target_mac != bytes(6):
            destination = target_mac
        else:
            destination = bytes([0xFF]) * 6
        return (destination + self._local_mac
                + struct.pack('!H', ETHERTYPE_ARP) + body)

    def _transmit_now(self, frame):
        try:
            self._transmit(frame)
        except Exception as exc:  # noqa: BLE001 - a refusal drops this frame only
            self._tx_refused += 1
            if self._log is not None:
                self._log('frame not sent: %s' % exc)
            return False
        self._frames_out += 1
        return True

    # -- address table -----------------------------------------------------

    def _remember(self, ip_text, mac):
        if len(mac) != 6:
            return
        if ip_text in self._mac_cache:
            self._mac_cache[ip_text] = mac
            return
        if len(self._mac_cache) >= self._mac_cache_limit:
            del self._mac_cache[next(iter(self._mac_cache))]
        self._mac_cache[ip_text] = mac
