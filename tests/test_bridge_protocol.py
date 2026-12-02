"""Virtual Flight wire compatibility: native oracle, fragmentation and model gate.

Oracle from goggles-bridge b307f4d (GPL-3.0-only); no USB hardware.
"""
import json
import struct
from dataclasses import replace
from pathlib import Path

import pytest

from stock_bridge.control import V1Packet, V1Stream, device_info, heartbeat, sim_mode
from stock_bridge.pc_video import PcVideoPacketizer
from stock_bridge.session import ControlSession, SessionError


def reply(request, payload=b'\0'):
    return replace(request, sender_type=request.receiver_type, sender_id=request.receiver_id,
                   receiver_type=request.sender_type, receiver_id=request.sender_id,
                   is_response=1, ack=0, payload=payload)


def test_native_serializer_oracle():
    fixture = json.loads((Path(__file__).parent / 'fixtures/bridge/v1-oracle.json').read_text())
    for case in fixture['cases']:
        packet = V1Packet(**case['fields'], payload=bytes.fromhex(case['payload_hex']))
        assert packet.serialize().hex() == case['packet_hex']
        assert V1Packet.parse(bytes.fromhex(case['packet_hex'])) == packet
        if case['name'] in ('heartbeat', 'device_info', 'sim_mode'):
            request = {'heartbeat': heartbeat, 'device_info': device_info, 'sim_mode': sim_mode}[case['name']](4660)
            assert replace(request, sender_type=2, sender_id=0) == packet


@pytest.mark.parametrize('size', [1, 978, 979, 56_000])
def test_video_reassembles_across_usb_reads_and_sequence_rollover(size):
    frame = bytes(i % 251 for i in range(size))
    session = ControlSession(sequence=65535)
    wire = b''.join(PcVideoPacketizer(chunk_id=0xffffffff).packetize(
        frame, session.reserve_sequence, timestamp_ms=0x80000000))
    decoder, packets = V1Stream(), []
    for offset in range(0, len(wire), 731):
        packets += decoder.feed(wire[offset:offset + 731])
    assert b''.join(p.payload[32:] for p in packets) == frame
    for i, p in enumerate(packets):
        assert len(p.serialize()) <= 1023 and p.command == (11, 83)
        assert p.sequence == (65535 + i) & 65535
        assert struct.unpack_from('<q', p.payload, 8)[0] == -0x80000000
        assert (p.sender_type, p.sender_id, p.receiver_type, p.receiver_id) == (10, 1, 28, 1)


def test_simulator_mode_only_after_matching_allowed_identity():
    session = ControlSession()
    hb, = session.poll(0)
    assert session.receive(reply(hb, b'\0'), .01)[0].command == (0, 255)
    identity = next(x.packet for x in session.pending.values() if x.packet.command == (0, 255))
    assert session.receive(replace(reply(identity, b'\0E3T ZV900 AC'), sequence=999), .02) == []
    sim, = session.receive(reply(identity, b'\0E3T ZV900 AC'), .03)
    assert sim.command == (11, 26) and session.state == 'simulator'
    session.receive(reply(sim), .04)
    assert session.state == 'ready'


@pytest.mark.parametrize('identity', [b'E3T ZV902 AC', b'E3T ZV300 AC', b'UNKNOWN'])
def test_other_models_never_get_a_simulator_request(identity):
    session = ControlSession()
    hb, = session.poll(0)
    query, = session.receive(reply(hb), .01)
    with pytest.raises(SessionError, match='Unsupported'):
        session.receive(reply(query, b'\0' + identity), .02)
    assert session.state == 'failed' and not session.pending


def test_bad_crc_and_fragmented_replies_cannot_complete_handshake():
    packet = reply(heartbeat(2)).serialize()
    corrupt = packet[:-1] + bytes([packet[-1] ^ 1])
    decoder = V1Stream()
    assert decoder.feed(b'noise' + corrupt + packet[:7]) == []
    assert decoder.feed(packet[7:]) == [reply(heartbeat(2))]
