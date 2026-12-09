"""The goggles' LiveView UDP session (tools/goggles-recv/live_protocol.py).

These mirror goggle-3-liveview's ProtocolTests.cs (knpuma, MIT) packet for packet:
the same fixed session, the same hand-built datagrams, the same expectations. They
prove the port reassembles the stream exactly the way the reference does, with no
goggles and no network -- the handshake byte string is the one the reference's own
test pins against its macOS receiver.
"""
import struct

import pytest

from live_protocol import LiveProtocol

SESSION = 0xdd3a


def packet(part=0, count=1, sequence=0x1000, payload=None):
    """One video datagram, laid out the way the goggles lay theirs out."""
    if payload is None:
        payload = bytes([0, 0, 0, 1, 0x65])
    out = bytearray(bytes(20) + payload)
    n = len(out)
    struct.pack_into('<H', out, 0, n | 0x8000)
    struct.pack_into('<H', out, 2, SESSION)
    struct.pack_into('<H', out, 4, sequence)
    out[6] = 2
    out[7] = LiveProtocol.header_xor(out)
    out[17] = count | ((part & 1) << 7)
    out[18] = (part >> 1) & 0xFF
    out[19] = (part >> 9) & 0xFF
    return bytes(out)


def test_handshake_matches_the_reference_when_the_session_is_fixed():
    expected = bytes.fromhex(
        '30803ADD00000057D0E964006400C0051400000A0064006400C005'
        '140000640014006400C00514000064000101040A02')
    assert LiveProtocol(SESSION).create_handshake() == expected


def test_accept_emits_complete_video_and_ack_when_a_single_part_arrives():
    r = LiveProtocol(SESSION)
    result = r.accept(packet())
    assert result.video == bytes([0, 0, 0, 1, 0x65])
    assert result.acknowledgement is not None
    assert result.acknowledgement[6] == 4
    assert struct.unpack_from('<H', result.acknowledgement, 2)[0] == SESSION
    assert struct.unpack_from('<H', result.acknowledgement, 8)[0] == 0x1000
    assert result.acknowledgement[7] == LiveProtocol.header_xor(result.acknowledgement)
    assert r.video_bytes == 5


def test_accept_reorders_parts_and_suppresses_duplicates():
    r = LiveProtocol(SESSION)
    last = packet(1, 2, 0x1008, bytes([3, 4]))
    assert r.accept(last).video is None
    assert r.accept(last).video is None
    assert r.accept(packet(0, 2, 0x1000, bytes([1, 2]))).video == bytes([1, 2, 3, 4])
    assert r.accept(last).video is None
    assert r.video_bytes == 4


def test_accept_reassembles_across_a_sequence_wrap():
    r = LiveProtocol(SESSION)
    assert r.accept(packet(0, 2, 0xFFF8, bytes([1]))).video is None
    assert r.accept(packet(1, 2, 0, bytes([2]))).video == bytes([1, 2])


@pytest.mark.parametrize('offset', [2, 7, 0])
def test_accept_rejects_an_invalid_header_when_a_header_byte_is_corrupted(offset):
    data = bytearray(packet())
    data[offset] ^= 1
    r = LiveProtocol(SESSION)
    assert r.accept(bytes(data)).video is None
    assert r.video_bytes == 0


def test_accept_rejects_invalid_part_counts_without_emitting_video():
    r = LiveProtocol(SESSION)
    assert r.accept(packet(1, 1)).video is None
    assert r.accept(packet(0, 0)).video is None
    assert r.accept(bytes(3)).video is None


def test_accept_does_not_emit_incomplete_units_when_the_cache_has_to_evict_them():
    r = LiveProtocol(SESSION)
    for i in range(50):
        assert r.accept(packet(0, 2, i * 16, bytes([1]))).video is None
    assert r.accept(packet(1, 2, 8, bytes([2]))).video is None


def _confirmation(session):
    """The 8-byte type-0 packet the goggles send to confirm a subscription."""
    conf = bytearray(8)
    struct.pack_into('<H', conf, 0, 8 | 0x8000)
    struct.pack_into('<H', conf, 2, session)
    conf[6] = 0
    conf[7] = LiveProtocol.header_xor(conf)
    return bytes(conf)


def _video(session, sequence, payload):
    """One whole video unit (a single part) carrying `payload`."""
    out = bytearray(bytes(20) + payload)
    n = len(out)
    struct.pack_into('<H', out, 0, n | 0x8000)
    struct.pack_into('<H', out, 2, session)
    struct.pack_into('<H', out, 4, sequence)
    out[6] = 2
    out[7] = LiveProtocol.header_xor(out)
    out[17] = 1
    return bytes(out)


def test_records_the_liveview_end_to_end_over_a_fake_goggles(tmp_path):
    import socket
    import threading

    from recv import record_live

    # Bytes standing in for the H.264 Annex-B the real goggles would stream.
    stream = (bytes([0, 0, 0, 1, 0x67, 0xAA, 0x42]) +
              bytes([0, 0, 0, 1, 0x68, 0xCE, 0x38]) +
              bytes([0, 0, 0, 1, 0x65]) + bytes(range(40)))

    # The fake goggles is bound before the receiver starts, so it is always listening.
    goggles = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    goggles.bind(('127.0.0.1', 0))
    port = goggles.getsockname()[1]
    stop = threading.Event()

    def serve():
        while not stop.is_set():
            goggles.settimeout(0.2)
            try:
                data, addr = goggles.recvfrom(2048)
            except socket.timeout:
                continue
            if len(data) == 48 and data[0] == 0x30:      # a handshake
                session = struct.unpack_from('<H', data, 2)[0]
                goggles.sendto(_confirmation(session), addr)
                goggles.sendto(_video(session, 0x1000, stream), addr)

    thread = threading.Thread(target=serve, name='fake-goggles', daemon=True)
    thread.start()
    out = tmp_path / 'liveview.h264'
    try:
        code = record_live('127.0.0.1', port, 0, str(out), duration=2.0, timeout=5.0)
    finally:
        stop.set()
        thread.join(5)
        goggles.close()
    assert code == 0
    assert out.read_bytes() == stream