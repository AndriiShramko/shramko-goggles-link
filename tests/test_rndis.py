"""Device-free wire vectors from Microsoft's Remote NDIS message tables."""

import pytest

from gui.recv import rndis

# The hex words are in wire order. INIT_CMPLT uses the 52-byte Microsoft Learn
# table, whose last two words are AFListOffset and AFListSize.
INITIALIZE = '02000000 18000000 78563412 01000000 00000000 00100000'
INITIALIZE_COMPLETE = (
    '02000080 34000000 78563412 00000000 01000000 00000000 '
    '01000000 00000000 02000000 00200000 03000000 00000000 00000000'
)
QUERY = '04000000 1c000000 78563412 03010100 00000000 00000000 00000000'
QUERY_WITH_INPUT = (
    '04000000 1f000000 78563412 03010100 03000000 14000000 00000000 a1b2c3'
)
QUERY_COMPLETE = '04000080 1e000000 78563412 00000000 06000000 10000000 020304050607'
QUERY_FAILED = '04000080 18000000 78563412 010000c0 00000000 00000000'
SET = '05000000 20000000 78563412 0e010100 04000000 14000000 00000000 0b000000'
SET_COMPLETE = '05000080 10000000 78563412 00000000'
FRAME = bytes.fromhex('020304050607 08090a0b0c0d 0800 11223344')
PACKET = (
    '01000000 3e000000 24000000 12000000 00000000 00000000 '
    '00000000 00000000 00000000 00000000 00000000 '
    '020304050607 08090a0b0c0d 0800 11223344'
)
REQUEST = 0x12345678

CONTROL_VECTORS = [
    pytest.param(rndis.pack_initialize, (REQUEST, 4096), rndis.unpack_initialize,
                 rndis.Initialize(REQUEST, 1, 0, 4096), INITIALIZE, id='initialize'),
    pytest.param(rndis.pack_initialize_complete, (REQUEST, 0, 1, 0, 2, 8192, 3),
                 rndis.unpack_initialize_complete,
                 rndis.InitializeComplete(REQUEST, 0, 1, 0, 2, 8192, 3),
                 INITIALIZE_COMPLETE, id='initialize-complete'),
    pytest.param(rndis.pack_query, (REQUEST, 0x00010103), rndis.unpack_query,
                 rndis.OidRequest(REQUEST, 0x00010103, b''), QUERY, id='query'),
    pytest.param(rndis.pack_query, (REQUEST, 0x00010103, b'\xa1\xb2\xc3'), rndis.unpack_query,
                 rndis.OidRequest(REQUEST, 0x00010103, b'\xa1\xb2\xc3'),
                 QUERY_WITH_INPUT, id='query-with-input'),
    pytest.param(rndis.pack_query_complete, (REQUEST, 0, bytes.fromhex('020304050607')),
                 rndis.unpack_query_complete,
                 rndis.QueryComplete(REQUEST, 0, bytes.fromhex('020304050607')),
                 QUERY_COMPLETE, id='query-complete'),
    pytest.param(rndis.pack_query_complete, (REQUEST, 0xc0000001), rndis.unpack_query_complete,
                 rndis.QueryComplete(REQUEST, 0xc0000001, b''), QUERY_FAILED, id='query-failed'),
    pytest.param(rndis.pack_set, (REQUEST, 0x0001010e, b'\x0b\0\0\0'), rndis.unpack_set,
                 rndis.OidRequest(REQUEST, 0x0001010e, b'\x0b\0\0\0'), SET, id='set'),
    pytest.param(rndis.pack_set_complete, (REQUEST, 0), rndis.unpack_set_complete,
                 rndis.SetComplete(REQUEST, 0), SET_COMPLETE, id='set-complete'),
]


@pytest.mark.parametrize('pack,args,unpack,fields,wire', CONTROL_VECTORS)
def test_control_messages_match_wire_tables(pack, args, unpack, fields, wire):
    expected = bytes.fromhex(wire)
    encoded = pack(*args)
    assert encoded == expected
    assert unpack(expected) == fields
    assert unpack(encoded) == fields


def test_packet_matches_wire_table():
    assert rndis.pack_packet(FRAME) == bytes.fromhex(PACKET)
    assert rndis.unpack_packet(bytes.fromhex(PACKET)) == FRAME


def test_packet_honors_data_offset_and_length_with_padding():
    wire = bytes.fromhex(
        '01000000 44000000 28000000 12000000 00000000 00000000 '
        '00000000 00000000 00000000 00000000 00000000 '
        '00000000 020304050607 08090a0b0c0d 0800 11223344 0000'
    )
    assert rndis.unpack_packet(wire) == FRAME


def test_query_complete_honors_request_id_relative_offset():
    wire = bytes.fromhex(
        '04000080 22000000 78563412 00000000 06000000 14000000 '
        '00000000 020304050607'
    )
    assert rndis.unpack_query_complete(wire).information == bytes.fromhex('020304050607')


@pytest.mark.parametrize('frame', [b'one frame', bytes(range(256))])
def test_packet_round_trip(frame):
    assert rndis.unpack_packet(rndis.pack_packet(frame)) == frame


@pytest.mark.parametrize(('wire', 'reason'), [
    ('', 'Incomplete'),
    ('01000000 08000000', 'message size'),
    (PACKET[:-2], 'MessageLength'),
    (PACKET + PACKET, 'MessageLength'),
    (PACKET.replace('24000000', '20000000', 1), 'outside the message body'),
    (PACKET.replace('24000000', '25000000', 1), 'multiple of four'),
    (PACKET.replace('12000000', '13000000', 1), 'outside the message body'),
    (PACKET.replace('01000000', '07000000', 1), 'Expected RNDIS type'),
])
def test_packet_rejects_invalid_framing(wire, reason):
    with pytest.raises(ValueError, match=reason):
        rndis.unpack_packet(bytes.fromhex(wire))


def test_packet_rejects_per_packet_metadata():
    wire = bytes.fromhex(
        '01000000 4c000000 24000000 12000000 00000000 00000000 '
        '00000000 38000000 0c000000 00000000 00000000 '
        '020304050607 08090a0b0c0d 0800 11223344 0000 0c000000 00000000 0c000000'
    )
    with pytest.raises(ValueError, match='packet metadata'):
        rndis.unpack_packet(wire)


@pytest.mark.parametrize(('unpack', 'wire', 'reason'), [
    (rndis.unpack_initialize, INITIALIZE.replace('18000000', '1c000000') + ' 00000000',
     'message size'),
    (rndis.unpack_initialize_complete,
     INITIALIZE_COMPLETE.replace('01000000 00000000 02000000', '02000000 00000000 02000000'),
     'flags'),
    (rndis.unpack_query, '04000000 1c000000 78563412 03010100 00000000 14000000 00000000',
     'requires a zero offset'),
    (rndis.unpack_query_complete, QUERY_COMPLETE.replace('10000000', '0c000000'),
     'outside the message body'),
    (rndis.unpack_set, SET.replace('04000000 14000000', '05000000 14000000'),
     'outside the message body'),
    (rndis.unpack_set, SET.replace('14000000 00000000', '14000000 01000000'),
     'connection-oriented'),
])
def test_control_messages_reject_invalid_or_unsupported_fields(unpack, wire, reason):
    with pytest.raises(ValueError, match=reason):
        unpack(bytes.fromhex(wire))


@pytest.mark.parametrize('request_id', [-1, 1 << 32])
def test_pack_rejects_out_of_range_fields(request_id):
    with pytest.raises(ValueError, match='unsigned 32-bit'):
        rndis.pack_initialize(request_id, 4096)


def test_codec_requires_bytes():
    with pytest.raises(TypeError, match='payload must be bytes'):
        rndis.pack_packet('frame')
    with pytest.raises(TypeError, match='message must be bytes'):
        rndis.unpack_packet(bytearray.fromhex(PACKET))
