"""Device-free tests for rndis_framing: literal vectors, bounds, negative controls.

The messages are written out as hex literals, not produced by rndis.pack_*, so the
framing is checked against independent bytes that follow the Microsoft Remote NDIS
message tables (the links are in rndis.py). Every literal declares its own
MessageLength; test_fixtures_are_self_consistent checks that before anything else.
"""

import ast
import struct
from pathlib import Path

import pytest

from gui.recv import rndis
from gui.recv import rndis_framing

INITIALIZE = bytes.fromhex('02000000 18000000 78563412 01000000 00000000 00100000')
PACKET_FRAME = bytes.fromhex('020304050607 08090a0b0c0d 0800 11223344')
PACKET = bytes.fromhex(
    '01000000 3e000000 24000000 12000000 00000000 00000000 '
    '00000000 00000000 00000000 00000000 00000000') + PACKET_FRAME
PACKET_B = bytes.fromhex(
    '01000000 34000000 24000000 08000000 00000000 00000000 '
    '00000000 00000000 00000000 00000000 00000000 aabbccdd eeff0011')
QUERY_COMPLETE = bytes.fromhex(
    '04000080 1e000000 78563412 00000000 06000000 10000000 020304050607')
SET_COMPLETE = bytes.fromhex('05000080 10000000 78563412 00000000')
MESSAGES = (INITIALIZE, PACKET, PACKET_B, QUERY_COMPLETE, SET_COMPLETE)
STREAM = INITIALIZE + PACKET + QUERY_COMPLETE + SET_COMPLETE

# MessageType -> the merged codec's public unpack function. Test-side glue only:
# rndis_framing has no such table and never decodes a body.
_CODECS = {
    0x00000001: rndis.unpack_packet,
    0x00000002: rndis.unpack_initialize,
    0x00000004: rndis.unpack_query,
    0x00000005: rndis.unpack_set,
    0x80000002: rndis.unpack_initialize_complete,
    0x80000004: rndis.unpack_query_complete,
    0x80000005: rndis.unpack_set_complete,
}


def _decode(message):
    return _CODECS[struct.unpack_from('<I', message)[0]](message)


def _header(message_type, length):
    return struct.pack('<2I', message_type, length)


def test_fixtures_are_self_consistent():
    for message in MESSAGES:
        assert struct.unpack_from('<I', message, 4)[0] == len(message) >= rndis_framing.HEADER_SIZE
    assert STREAM == b''.join((INITIALIZE, PACKET, QUERY_COMPLETE, SET_COMPLETE))


def test_one_message_in_one_read():
    frames = rndis_framing.split_messages(SET_COMPLETE)
    assert frames.messages == (SET_COMPLETE,)
    assert frames.pending == b''


def test_many_messages_in_one_transfer_keep_their_order():
    frames = rndis_framing.split_messages(STREAM)
    assert frames.messages == (INITIALIZE, PACKET, QUERY_COMPLETE, SET_COMPLETE)
    assert frames.pending == b''


def test_empty_read_is_not_an_error():
    frames = rndis_framing.split_messages(b'')
    assert frames.messages == ()
    assert frames.pending == b''


@pytest.mark.parametrize('cut', range(len(STREAM) + 1))
def test_the_same_stream_splits_identically_at_every_boundary(cut):
    first = rndis_framing.split_messages(STREAM[:cut])
    consumed = sum(len(message) for message in first.messages)
    assert first.pending == STREAM[consumed:cut]        # the tail, never a message
    second = rndis_framing.split_messages(STREAM[cut:], first.pending)
    assert first.messages + second.messages == (
        INITIALIZE, PACKET, QUERY_COMPLETE, SET_COMPLETE)
    assert second.pending == b''


def test_a_message_delivered_one_byte_at_a_time_is_whole_or_absent():
    pending, seen = b'', []
    for index in range(len(QUERY_COMPLETE)):
        frames = rndis_framing.split_messages(QUERY_COMPLETE[index:index + 1], pending)
        pending = frames.pending
        seen.extend(frames.messages)
        assert QUERY_COMPLETE.startswith(b''.join(seen) + pending)
        assert all(len(message) == len(QUERY_COMPLETE) for message in seen)
    assert seen == [QUERY_COMPLETE]
    assert pending == b''


@pytest.mark.parametrize('cut', range(len(QUERY_COMPLETE)))
def test_complete_messages_before_an_incomplete_tail_are_delivered(cut):
    frames = rndis_framing.split_messages(INITIALIZE + QUERY_COMPLETE[:cut])
    assert frames.messages == (INITIALIZE,)
    assert frames.pending == QUERY_COMPLETE[:cut]


@pytest.mark.parametrize('size', range(rndis_framing.HEADER_SIZE))
def test_a_partial_header_waits_for_the_rest(size):
    frames = rndis_framing.split_messages(b'\x02' * size)
    assert frames.messages == ()
    assert frames.pending == b'\x02' * size


def test_a_declared_length_that_cannot_be_a_message_is_rejected():
    for length in (0, 1, 4, rndis_framing.HEADER_SIZE - 1):
        with pytest.raises(rndis_framing.FramingError, match='smaller than the 8-byte header'):
            rndis_framing.split_messages(_header(0x00000001, length))


def test_an_impossible_length_is_rejected_not_awaited():
    # 0xffffffff bytes must fail on the 8 bytes that arrived, not be buffered.
    with pytest.raises(rndis_framing.FramingError, match='exceeds the framing limit'):
        rndis_framing.split_messages(_header(0x00000001, 0xFFFFFFFF))
    with pytest.raises(rndis_framing.FramingError, match='exceeds the framing limit'):
        rndis_framing.split_messages(_header(0x00000001, 4097), max_message_bytes=4096)


def test_the_limit_is_inclusive_and_checked_before_the_body():
    frames = rndis_framing.split_messages(_header(0x00000001, 9), max_message_bytes=9)
    assert frames.messages == ()
    assert frames.pending == _header(0x00000001, 9)
    frames = rndis_framing.split_messages(_header(0x00000001, 9) + b'\x00', max_message_bytes=9)
    assert frames.messages == (_header(0x00000001, 9) + b'\x00',)


def test_a_broken_length_anywhere_fails_the_whole_call():
    # A prefix is not reported as partial success: message boundaries after a bad
    # length are unknown, so the caller must drop the stream, not use the prefix.
    with pytest.raises(rndis_framing.FramingError, match='stream offset 24'):
        rndis_framing.split_messages(INITIALIZE + _header(0x00000001, 0))
    assert rndis_framing.split_messages(INITIALIZE).messages == (INITIALIZE,)


def test_framing_is_independent_of_the_message_type():
    # Framing reads MessageLength only; an unknown type is the codec's to reject.
    unknown = _header(0xDEADBEEF, 8)
    frames = rndis_framing.split_messages(unknown + SET_COMPLETE)
    assert frames.messages == (unknown, SET_COMPLETE)
    with pytest.raises(ValueError, match='Expected RNDIS type'):
        rndis.unpack_packet(unknown)


def test_every_framed_message_is_accepted_by_the_merged_codec():
    frames = rndis_framing.split_messages(STREAM + PACKET_B)
    assert [_decode(message) for message in frames.messages] == [
        rndis.Initialize(0x12345678, 1, 0, 4096),
        PACKET_FRAME,
        rndis.QueryComplete(0x12345678, 0, bytes.fromhex('020304050607')),
        rndis.SetComplete(0x12345678, 0),
        bytes.fromhex('aabbccdd eeff0011'),
    ]


def test_the_codec_still_rejects_a_structurally_valid_message():
    # Framing hands over exactly MessageLength bytes; the codec's own size contract
    # then rejects a header-only message that framing cannot know is too short.
    frames = rndis_framing.split_messages(_header(0x00000004, 8))
    with pytest.raises(ValueError, match='message size'):
        rndis.unpack_query(frames.messages[0])


def test_results_are_deterministic():
    data = INITIALIZE + PACKET[:30]
    frames = rndis_framing.split_messages(data)
    assert [rndis_framing.split_messages(data) for _ in range(50)] == [frames] * 50
    # A repeated call with the same tail is the same answer: no state is kept.
    assert rndis_framing.split_messages(b'', frames.pending) == rndis_framing.split_messages(
        b'', frames.pending)


@pytest.mark.parametrize('data,pending', [
    (bytearray(SET_COMPLETE), b''),
    (memoryview(SET_COMPLETE), b''),
    ('05000080', b''),
    (None, b''),
    (SET_COMPLETE, bytearray(INITIALIZE)),
])
def test_only_bytes_are_accepted(data, pending):
    with pytest.raises(TypeError, match='must be bytes'):
        rndis_framing.split_messages(data, pending)


@pytest.mark.parametrize('limit', [0, 1, 7, -8, 8.0, '8'])
def test_the_limit_must_be_a_usable_integer(limit):
    with pytest.raises(ValueError, match='at least 8'):
        rndis_framing.split_messages(SET_COMPLETE, max_message_bytes=limit)


def test_the_new_module_imports_only_struct_and_typing():
    # No USB, socket, ctypes, subprocess or codec-private import: the module is pure.
    tree = ast.parse(Path(rndis_framing.__file__).read_text(encoding='utf-8'))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module)
    assert imported == {'struct', 'typing'}


# Counterfactual controls: plausible wrong framers, so the assertions above are
# shown to discriminate rather than to agree with whatever the module does.

def _naive_tail_as_message(data):
    """Returns the incomplete tail as a message (a caller would decode garbage).

    A length of 0 or 1 would also spin this loop for ever; that is exactly what the
    minimum-length check in split_messages prevents.
    """
    messages, offset = [], 0
    while offset < len(data):
        length = struct.unpack_from('<I', data, offset + 4)[0]
        messages.append(data[offset:offset + length])
        offset += length
    return messages


def _naive_unbounded(data, pending=b''):
    """Trusts any declared length: an 0xffffffff length is 'awaited', not rejected."""
    buffer, messages, offset = pending + data, [], 0
    while len(buffer) - offset >= rndis_framing.HEADER_SIZE:
        length = struct.unpack_from('<I', buffer, offset + 4)[0]
        if len(buffer) - offset < length:
            break
        messages.append(buffer[offset:offset + length])
        offset += length
    return messages, buffer[offset:]


def _naive_drop_tail(data, pending=b''):
    """Returns whole messages and silently discards an incomplete tail."""
    buffer, messages, offset = pending + data, [], 0
    while len(buffer) - offset >= rndis_framing.HEADER_SIZE:
        length = struct.unpack_from('<I', buffer, offset + 4)[0]
        if length < rndis_framing.HEADER_SIZE or len(buffer) - offset < length:
            break
        messages.append(buffer[offset:offset + length])
        offset += length
    return messages


def _naive_first_only(data):
    """Returns the first message of a transfer and ignores the rest."""
    length = struct.unpack_from('<I', data, 4)[0]
    return [data[:length]]


def test_control_a_tail_returned_as_a_message_is_not_a_whole_message():
    partial = PACKET[:20]
    assert _naive_tail_as_message(partial) == [partial]      # what a loose framer does
    frames = rndis_framing.split_messages(partial)
    assert frames.messages == () and frames.pending == partial
    with pytest.raises(ValueError):                          # the codec refuses it too
        rndis.unpack_packet(_naive_tail_as_message(partial)[0])


def test_control_an_unbounded_framer_swallows_an_impossible_length():
    absurd = _header(0x00000001, 0xFFFFFFFF)
    assert _naive_unbounded(absurd) == ([], absurd)          # retained for ever
    with pytest.raises(rndis_framing.FramingError):
        rndis_framing.split_messages(absurd)


def test_control_a_dropped_tail_loses_bytes():
    framed = INITIALIZE + PACKET[:20]
    assert _naive_drop_tail(framed) == [INITIALIZE]
    assert b''.join(_naive_drop_tail(framed)) != framed      # 20 bytes vanish
    frames = rndis_framing.split_messages(framed)
    assert b''.join(frames.messages) + frames.pending == framed


def test_control_a_first_message_only_framer_loses_the_rest():
    assert _naive_first_only(STREAM) == [INITIALIZE]
    assert rndis_framing.split_messages(STREAM).messages == (
        INITIALIZE, PACKET, QUERY_COMPLETE, SET_COMPLETE)
