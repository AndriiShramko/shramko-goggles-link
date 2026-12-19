"""Bounded framing of a connectionless Ethernet RNDIS message stream.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

One transport read is not one message: it may carry several RNDIS messages, half a
message, or no bytes at all. This module turns those reads back into whole messages
using the 8-byte header (MessageType, MessageLength) of the Microsoft Remote NDIS
message tables:
https://learn.microsoft.com/en-us/windows-hardware/drivers/network/remote-ndis-messaging

It frames only. Every message it returns is exactly MessageLength bytes long, which
is the length contract the merged codec (rndis.py) already checks; the codec still
decides whether the message type, its fields and its body are valid. The codec has
no public accessor for MessageLength, so the two-word header is read here; the test
module pins that header to the codec's own published wire vectors.

Failure semantics. A stream whose header cannot be trusted stops the call with
FramingError (a ValueError, like the codec's own errors) and nothing from that call
is returned: a broken length destroys the position of every later message, so a
prefix is not reported as a partial success. A declared length that is impossible is
rejected immediately rather than awaited, so a corrupt 4 GiB length cannot hold the
buffer or the caller. Incomplete data is not an error: it comes back in `pending` for
the next read.

The function is pure: no I/O, no clock, no global state, no thread, no allocation
proportional to a declared length, and the same inputs always give the same result.
"""

from struct import Struct
from typing import NamedTuple

HEADER_SIZE = 8
DEFAULT_MAX_MESSAGE_BYTES = 1 << 20

_HEADER = Struct('<2I')  # MessageType, MessageLength


class FramingError(ValueError):
    """A byte stream that cannot be split into RNDIS messages."""


class Frames(NamedTuple):
    """Whole messages in arrival order, and the incomplete tail kept for the next read."""

    messages: tuple[bytes, ...]
    pending: bytes


def split_messages(data, pending=b'', *, max_message_bytes=DEFAULT_MAX_MESSAGE_BYTES):
    """Split one transport read, after an earlier incomplete tail, into whole messages.

    data: bytes read from the transport now; may be empty.
    pending: the `pending` field of the previous call; may be empty.
    max_message_bytes: the largest declared MessageLength accepted. It is a bound on
        the bytes this function will wait for, not a protocol limit; pass the
        transfer size the session negotiated.

    Returns Frames(messages, pending): `messages` are whole messages in arrival order,
    each MessageLength bytes long; `pending` is the trailing data of one incomplete
    message (shorter than its declared length) to pass in with the next read.

    Raises TypeError if data or pending is not bytes, ValueError if max_message_bytes
    is not an integer of at least 8, and FramingError if a complete 8-byte header
    declares a length below the header size or above max_message_bytes. The offset in
    a FramingError is the byte position of the bad header in this call's stream
    (pending followed by data).
    """
    if not isinstance(data, bytes) or not isinstance(pending, bytes):
        raise TypeError('RNDIS transport data must be bytes')
    if not isinstance(max_message_bytes, int) or max_message_bytes < HEADER_SIZE:
        raise ValueError('max_message_bytes must be an integer of at least 8 bytes')

    buffer = pending + data if pending else data
    end = len(buffer)
    messages = []
    offset = 0
    while end - offset >= HEADER_SIZE:
        _message_type, length = _HEADER.unpack_from(buffer, offset)
        if length < HEADER_SIZE:
            raise FramingError(
                f'RNDIS MessageLength {length} is smaller than the {HEADER_SIZE}-byte header '
                f'at stream offset {offset}')
        if length > max_message_bytes:
            raise FramingError(
                f'RNDIS MessageLength {length} at stream offset {offset} exceeds the framing '
                f'limit of {max_message_bytes} bytes')
        if end - offset < length:
            break
        messages.append(buffer[offset:offset + length])
        offset += length
    return Frames(tuple(messages), buffer[offset:])
