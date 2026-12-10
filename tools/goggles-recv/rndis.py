"""Pure codecs for a subset of connectionless Ethernet Remote NDIS messages.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

Wire layouts follow the Microsoft Remote NDIS message tables:
https://learn.microsoft.com/en-us/windows-hardware/drivers/network/remote-ndis-messaging

Each unpack function takes one complete message as bytes. It raises ValueError
for an invalid layout or unsupported message, and TypeError for non-bytes input.
OID values, status codes and packet contents are opaque to the codec.
"""

from struct import Struct, error
from typing import NamedTuple

_PACKET = 0x00000001
_INITIALIZE = 0x00000002
_QUERY = 0x00000004
_SET = 0x00000005
_INITIALIZE_COMPLETE = 0x80000002
_QUERY_COMPLETE = 0x80000004
_SET_COMPLETE = 0x80000005

_HEADER = Struct('<2I')  # MessageType, MessageLength
_OFFSET_BASE = 8  # RequestId for control buffers, DataOffset for packet data
_INIT_LAYOUT = Struct('<6I')
_INIT_COMPLETE_LAYOUT = Struct('<13I')
_OID_REQUEST_LAYOUT = Struct('<7I')
_QUERY_COMPLETE_LAYOUT = Struct('<6I')
_SET_COMPLETE_LAYOUT = Struct('<4I')
_PACKET_LAYOUT = Struct('<11I')


class Initialize(NamedTuple):
    request_id: int
    major_version: int
    minor_version: int
    max_transfer_size: int


class InitializeComplete(NamedTuple):
    request_id: int
    status: int
    major_version: int
    minor_version: int
    max_packets_per_transfer: int
    max_transfer_size: int
    packet_alignment_factor: int


class OidRequest(NamedTuple):
    request_id: int
    oid: int
    information: bytes


class QueryComplete(NamedTuple):
    request_id: int
    status: int
    information: bytes


class SetComplete(NamedTuple):
    request_id: int
    status: int


def _pack(layout, message_type, *fields, payload=b''):
    if not isinstance(payload, bytes):
        raise TypeError('RNDIS payload must be bytes')
    try:
        return layout.pack(message_type, layout.size + len(payload), *fields) + payload
    except error as exc:
        raise ValueError(f'Invalid unsigned 32-bit RNDIS field: {exc}') from exc


def _unpack(message, message_type, layout, *, variable=False):
    if not isinstance(message, bytes):
        raise TypeError('RNDIS message must be bytes')
    if len(message) < _HEADER.size:
        raise ValueError('Incomplete RNDIS message header')
    actual_type, length = _HEADER.unpack_from(message)
    if actual_type != message_type:
        raise ValueError(f'Expected RNDIS type {message_type:#010x}, got {actual_type:#010x}')
    if length != len(message):
        raise ValueError('RNDIS MessageLength does not match input size')
    if length < layout.size or (not variable and length != layout.size):
        raise ValueError('Invalid RNDIS message size for its type')
    return layout.unpack_from(message)[2:]


def _read_buffer(message, header_size, offset, length):
    start = _OFFSET_BASE + offset
    end = start + length
    if start < header_size or end > len(message):
        raise ValueError('RNDIS buffer falls outside the message body')
    return message[start:end]


def _read_information(message, layout, length, offset):
    if length == 0:
        if offset != 0:
            raise ValueError('An empty RNDIS information buffer requires a zero offset')
        return b''
    return _read_buffer(message, layout.size, offset, length)


def pack_initialize(request_id, max_transfer_size, *, major_version=1, minor_version=0):
    """Pack INITIALIZE with the host's receive limit and protocol version."""
    return _pack(_INIT_LAYOUT, _INITIALIZE, request_id, major_version, minor_version,
                 max_transfer_size)


def unpack_initialize(message):
    """Unpack INITIALIZE, preserving the advertised version and receive limit."""
    return Initialize(*_unpack(message, _INITIALIZE, _INIT_LAYOUT))


def pack_initialize_complete(request_id, status, major_version, minor_version,
                             max_packets_per_transfer, max_transfer_size,
                             packet_alignment_factor):
    """Pack INITIALIZE_CMPLT for connectionless Ethernet."""
    return _pack(_INIT_COMPLETE_LAYOUT, _INITIALIZE_COMPLETE, request_id, status,
                 major_version, minor_version, 1, 0, max_packets_per_transfer,
                 max_transfer_size, packet_alignment_factor, 0, 0)


def unpack_initialize_complete(message):
    """Unpack INITIALIZE_CMPLT, including the device's receive limits."""
    (request_id, status, major, minor, flags, medium, max_packets, max_transfer,
     alignment, af_offset, af_size) = _unpack(
        message, _INITIALIZE_COMPLETE, _INIT_COMPLETE_LAYOUT)
    if (flags, medium, af_offset, af_size) != (1, 0, 0, 0):
        raise ValueError('Unsupported INITIALIZE_CMPLT flags, medium or address-family list')
    return InitializeComplete(request_id, status, major, minor, max_packets, max_transfer,
                              alignment)


def _pack_oid_request(message_type, request_id, oid, information):
    offset = _OID_REQUEST_LAYOUT.size - _OFFSET_BASE if information else 0
    return _pack(_OID_REQUEST_LAYOUT, message_type, request_id, oid, len(information),
                 offset, 0, payload=information)


def _unpack_oid_request(message, message_type):
    request_id, oid, length, offset, vc_handle = _unpack(
        message, message_type, _OID_REQUEST_LAYOUT, variable=True)
    if vc_handle:
        raise ValueError('Unsupported connection-oriented RNDIS OID request')
    information = _read_information(message, _OID_REQUEST_LAYOUT, length, offset)
    return OidRequest(request_id, oid, information)


def pack_query(request_id, oid, information=b''):
    """Pack QUERY with optional opaque OID input bytes."""
    return _pack_oid_request(_QUERY, request_id, oid, information)


def unpack_query(message):
    """Unpack QUERY."""
    return _unpack_oid_request(message, _QUERY)


def pack_query_complete(request_id, status, information=b''):
    """Pack QUERY_CMPLT with optional opaque OID result bytes."""
    offset = _QUERY_COMPLETE_LAYOUT.size - _OFFSET_BASE if information else 0
    return _pack(_QUERY_COMPLETE_LAYOUT, _QUERY_COMPLETE, request_id, status,
                 len(information), offset, payload=information)


def unpack_query_complete(message):
    """Unpack QUERY_CMPLT."""
    request_id, status, length, offset = _unpack(
        message, _QUERY_COMPLETE, _QUERY_COMPLETE_LAYOUT, variable=True)
    information = _read_information(message, _QUERY_COMPLETE_LAYOUT, length, offset)
    return QueryComplete(request_id, status, information)


def pack_set(request_id, oid, information):
    """Pack SET with opaque OID input bytes."""
    return _pack_oid_request(_SET, request_id, oid, information)


def unpack_set(message):
    """Unpack SET."""
    return _unpack_oid_request(message, _SET)


def pack_set_complete(request_id, status):
    """Pack SET_CMPLT."""
    return _pack(_SET_COMPLETE_LAYOUT, _SET_COMPLETE, request_id, status)


def unpack_set_complete(message):
    """Unpack SET_CMPLT."""
    return SetComplete(*_unpack(message, _SET_COMPLETE, _SET_COMPLETE_LAYOUT))


def pack_packet(frame):
    """Pack one PACKET containing an opaque frame and no packet metadata."""
    offset = _PACKET_LAYOUT.size - _OFFSET_BASE
    return _pack(_PACKET_LAYOUT, _PACKET, offset, len(frame), 0, 0, 0, 0, 0, 0, 0,
                 payload=frame)


def unpack_packet(message):
    """Return the frame from one PACKET, discarding any padding."""
    offset, length, *metadata = _unpack(message, _PACKET, _PACKET_LAYOUT, variable=True)
    if any(metadata):
        raise ValueError('Unsupported RNDIS packet metadata or reserved fields')
    if offset % 4:
        raise ValueError('RNDIS DataOffset must be a multiple of four')
    return _read_buffer(message, _PACKET_LAYOUT.size, offset, length)
