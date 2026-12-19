"""Device-free tests for the transport-independent RNDIS session.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

The key wire vectors are written out as hex literals from the Microsoft Remote
NDIS message tables, not produced by rndis.pack_*; a wrong shared layout cannot
hide behind a matching wrong packer. Builders below are used only for parameter
sweeps and are pinned to the literals before the rest of the suite runs.
"""

import ast
import random
import struct
from pathlib import Path

import pytest

from gui.recv import rndis
from gui.recv import rndis_session
from gui.recv.rndis_session import (
    FailureReason,
    InvalidTransition,
    NegotiatedCapabilities,
    ProtocolError,
    RndisSession,
    SessionEventKind,
    SessionState,
    TransactionFailed,
)

# -- literal wire vectors ---------------------------------------------------

INITIALIZE_1_4096 = bytes.fromhex(
    '02000000 18000000 01000000 01000000 00000000 00100000')
INITIALIZE_COMPLETE_1_64 = bytes.fromhex(
    '02000080 34000000 01000000 00000000 01000000 00000000 '
    '01000000 00000000 02000000 40000000 03000000 00000000 00000000')
INITIALIZE_COMPLETE_1_8192 = bytes.fromhex(
    '02000080 34000000 01000000 00000000 01000000 00000000 '
    '01000000 00000000 02000000 00200000 03000000 00000000 00000000')
SET_2_0B = bytes.fromhex(
    '05000000 20000000 02000000 0e010100 04000000 14000000 00000000 0b000000')
SET_COMPLETE_2 = bytes.fromhex('05000080 10000000 02000000 00000000')
RESET_MESSAGE = bytes.fromhex('06000000 0c000000 00000000')
RESET_COMPLETE_OK = bytes.fromhex('06000080 10000000 00000000 00000000')
RESET_COMPLETE_ADDRESSING = bytes.fromhex('06000080 10000000 00000000 01000000')
HALT_3 = bytes.fromhex('03000000 0c000000 03000000')
KEEPALIVE_3 = bytes.fromhex('08000000 0c000000 03000000')
KEEPALIVE_COMPLETE_3 = bytes.fromhex('08000080 10000000 03000000 00000000')
DEVICE_KEEPALIVE_9 = bytes.fromhex('08000000 0c000000 09000000')
DEVICE_KEEPALIVE_COMPLETE_9 = bytes.fromhex(
    '08000080 10000000 09000000 00000000')
INDICATE_MEDIA_CONNECT = bytes.fromhex(
    '07000000 14000000 0b000140 00000000 00000000')
INDICATE_INVALID_DATA = bytes.fromhex(
    '07000000 18000000 150001c0 04000000 0c000000 61626364')
PACKET_FRAME = bytes.fromhex('020304050607 08090a0b0c0d 0800 11223344')
PACKET = bytes.fromhex(
    '01000000 3e000000 24000000 12000000 00000000 00000000 '
    '00000000 00000000 00000000 00000000 00000000') + PACKET_FRAME
DEVICE_HALT_9 = bytes.fromhex('03000000 0c000000 09000000')
QUERY_COMPLETE = bytes.fromhex(
    '04000080 1e000000 01000000 00000000 06000000 10000000 020304050607')
UNKNOWN = bytes.fromhex('deadbeef 08000000')

MESSAGES = (
    INITIALIZE_1_4096,
    INITIALIZE_COMPLETE_1_64,
    INITIALIZE_COMPLETE_1_8192,
    SET_2_0B,
    SET_COMPLETE_2,
    RESET_MESSAGE,
    RESET_COMPLETE_OK,
    RESET_COMPLETE_ADDRESSING,
    HALT_3,
    KEEPALIVE_3,
    KEEPALIVE_COMPLETE_3,
    DEVICE_KEEPALIVE_9,
    DEVICE_KEEPALIVE_COMPLETE_9,
    INDICATE_MEDIA_CONNECT,
    INDICATE_INVALID_DATA,
    PACKET,
    DEVICE_HALT_9,
    QUERY_COMPLETE,
    UNKNOWN,
)


# -- builders for sweeps and malformed cases --------------------------------

def _init_complete(request_id=1, status=0, major=1, minor=0, flags=1, medium=0,
                   max_packets=2, transfer=64, alignment=3, af_offset=0, af_size=0):
    return struct.pack(
        '<13I', 0x80000002, 52, request_id, status, major, minor, flags, medium,
        max_packets, transfer, alignment, af_offset, af_size)


def _set_complete(request_id=2, status=0):
    return struct.pack('<4I', 0x80000005, 16, request_id, status)


def _reset_complete(status=0, addressing=0):
    return struct.pack('<4I', 0x80000006, 16, status, addressing)


def _keepalive(request_id):
    return struct.pack('<3I', 0x00000008, 12, request_id)


def _keepalive_complete(request_id, status=0):
    return struct.pack('<4I', 0x80000008, 16, request_id, status)


def _halt(request_id):
    return struct.pack('<3I', 0x00000003, 12, request_id)


def _indicate(status, payload=b'', offset=None):
    if payload and offset is None:
        offset = 12  # counted from the Status field at byte 8
    length = 20 + len(payload)
    return struct.pack(
        '<5I', 0x00000007, length, status, len(payload), offset or 0) + payload


def _rid(message):
    return struct.unpack_from('<I', message, 8)[0]


def _initialized(host=4096, device=64, **kwargs):
    session = RndisSession(host_max_transfer_size=host)
    session.initialize()
    session.handle_message(_init_complete(1, transfer=device, **kwargs))
    assert session.state is SessionState.INITIALIZED
    return session


def _ready(host=4096, device=64, packet_filter=0x0B):
    session = _initialized(host=host, device=device)
    session.configure_packet_filter(packet_filter)
    session.handle_message(_set_complete(2))
    assert session.state is SessionState.READY
    return session


def _assert_protocol_error(session, message, match=None):
    with pytest.raises(ProtocolError, match=match) as excinfo:
        session.handle_message(message)
    assert session.state is SessionState.FAILED
    assert session.failure_reason is FailureReason.PROTOCOL
    assert excinfo.value.state is SessionState.FAILED
    return excinfo.value


def test_literal_fixtures_are_self_consistent():
    for message in MESSAGES:
        assert len(message) >= rndis_session._HEADER.size
        assert struct.unpack_from('<I', message, 4)[0] == len(message)
    assert INITIALIZE_COMPLETE_1_64 == _init_complete(1, transfer=64)
    assert INITIALIZE_COMPLETE_1_8192 == _init_complete(1, transfer=8192)
    assert SET_COMPLETE_2 == _set_complete(2)
    assert RESET_COMPLETE_OK == _reset_complete()
    assert RESET_COMPLETE_ADDRESSING == _reset_complete(addressing=1)
    assert KEEPALIVE_3 == _keepalive(3)
    assert KEEPALIVE_COMPLETE_3 == _keepalive_complete(3)
    assert DEVICE_KEEPALIVE_COMPLETE_9 == _keepalive_complete(9)
    assert INDICATE_INVALID_DATA == _indicate(0xC0010015, b'abcd')


# -- outbound wire exactness ------------------------------------------------

def test_initialize_message_is_the_wire_literal_and_the_state_moves():
    session = RndisSession(host_max_transfer_size=4096)
    assert session.initialize() == INITIALIZE_1_4096
    assert session.state is SessionState.INITIALIZING
    assert session.outstanding_operation == 'initialize'
    assert session.outstanding_request_id == 1
    assert session.negotiated is None
    assert session.send_transfer_limit is None
    assert session.receive_transfer_limit == 4096


def test_configure_message_is_the_wire_literal():
    session = _initialized()
    message = session.configure_packet_filter(0x0B)
    assert message == SET_2_0B
    assert session.state is SessionState.CONFIGURING
    assert session.outstanding_operation == 'set_packet_filter'
    assert session.outstanding_request_id == 2


def test_reset_message_is_the_wire_literal_and_has_no_request_id():
    session = _ready()
    assert session.reset() == RESET_MESSAGE
    assert session.state is SessionState.RESETTING
    assert session.outstanding_operation == 'reset'
    assert session.outstanding_request_id is None


def test_halt_message_is_the_wire_literal_and_is_terminal():
    session = _ready()
    assert session.halt() == HALT_3
    assert session.state is SessionState.HALTED
    assert session.is_terminal
    assert session.outstanding_operation is None


def test_keepalive_message_is_the_wire_literal():
    session = _ready()
    assert session.keepalive() == KEEPALIVE_3
    assert session.state is SessionState.READY
    assert session.outstanding_operation == 'keepalive'
    assert session.outstanding_request_id == 3


def test_device_keepalive_reply_is_the_wire_literal():
    session = _ready()
    event = session.handle_message(DEVICE_KEEPALIVE_9)
    assert event.kind is SessionEventKind.DEVICE_KEEPALIVE
    assert event.reply == DEVICE_KEEPALIVE_COMPLETE_9
    assert session.state is SessionState.READY


def test_generated_messages_are_accepted_by_the_merged_codec():
    assert rndis.unpack_initialize(INITIALIZE_1_4096) == rndis.Initialize(1, 1, 0, 4096)
    assert rndis.unpack_initialize_complete(INITIALIZE_COMPLETE_1_64) == (
        rndis.InitializeComplete(1, 0, 1, 0, 2, 64, 3))
    assert rndis.unpack_set(SET_2_0B) == rndis.OidRequest(
        2, rndis_session.OID_GEN_CURRENT_PACKET_FILTER, b'\x0b\x00\x00\x00')
    assert rndis.unpack_set_complete(SET_COMPLETE_2) == rndis.SetComplete(2, 0)


# -- successful lifecycle ---------------------------------------------------

def test_full_successful_lifecycle_and_packet_passthrough():
    session = RndisSession(host_max_transfer_size=4096)
    assert session.initialize() == INITIALIZE_1_4096
    event = session.handle_message(INITIALIZE_COMPLETE_1_64)
    assert event.kind is SessionEventKind.INITIALIZED
    assert session.state is SessionState.INITIALIZED
    assert session.negotiated == NegotiatedCapabilities(1, 0, 1, 0, 2, 64, 3)
    assert session.configure_packet_filter(0x0B) == SET_2_0B
    event = session.handle_message(SET_COMPLETE_2)
    assert event.kind is SessionEventKind.CONFIGURED
    assert session.state is SessionState.READY
    assert session.packet_filter == 0x0B
    event = session.handle_message(PACKET)
    assert event.kind is SessionEventKind.PACKET
    assert event.packet is PACKET                     # no copy on the data path
    assert session.state is SessionState.READY


def test_zero_packet_filter_returns_to_initialized():
    session = _ready(packet_filter=0x0B)
    session.configure_packet_filter(0)
    assert session.state is SessionState.CONFIGURING
    session.handle_message(_set_complete(3))
    assert session.state is SessionState.INITIALIZED
    assert session.packet_filter == 0
    event = session.handle_message(PACKET)
    assert event.kind is SessionEventKind.PACKET_DROPPED
    assert session.state is SessionState.INITIALIZED


def test_reconfigure_from_ready_uses_a_new_request_id_and_filter():
    session = _ready(packet_filter=0x0B)
    message = session.configure_packet_filter(0x0F)
    assert _rid(message) == 3
    assert message[-4:] == b'\x0f\x00\x00\x00'
    session.handle_message(_set_complete(3))
    assert session.state is SessionState.READY
    assert session.packet_filter == 0x0F


def test_zero_filter_can_be_set_from_initialized_without_becoming_ready():
    session = _initialized()
    session.configure_packet_filter(0)
    session.handle_message(_set_complete(2))
    assert session.state is SessionState.INITIALIZED
    assert session.packet_filter == 0


@pytest.mark.parametrize('packet_filter', [-1, 0x100000000])
def test_packet_filter_out_of_range_is_rejected(packet_filter):
    session = _initialized()
    with pytest.raises(ValueError, match='packet_filter'):
        session.configure_packet_filter(packet_filter)
    assert session.state is SessionState.INITIALIZED


@pytest.mark.parametrize('packet_filter', [True, 1.0, '0x0b'])
def test_packet_filter_of_the_wrong_type_is_rejected(packet_filter):
    session = _initialized()
    with pytest.raises(TypeError, match='packet_filter'):
        session.configure_packet_filter(packet_filter)
    assert session.state is SessionState.INITIALIZED


# -- transfer-size directionality ------------------------------------------

def test_asymmetric_host_and_device_transfer_limits_stay_separate():
    session = _initialized(host=4096, device=64)
    assert session.host_max_transfer_size == 4096
    assert session.receive_transfer_limit == 4096
    assert session.send_transfer_limit == 64
    assert session.negotiated.device_max_transfer_size == 64
    assert session.receive_transfer_limit != session.send_transfer_limit


def test_device_larger_than_host_is_not_collapsed_or_swapped():
    session = _initialized(host=4096, device=8192)
    assert session.receive_transfer_limit == 4096
    assert session.send_transfer_limit == 8192


def test_control_set_is_not_bounded_by_the_device_data_transfer_limit():
    # MaxTransferSize describes bus data transfers, not RNDIS control messages.
    # A 16-byte device data limit must not stop a 32-byte SET on the control channel.
    session = _initialized(host=4096, device=16)
    message = session.configure_packet_filter(0x0B)
    assert len(message) == 32
    session.handle_message(_set_complete(2))
    assert session.state is SessionState.READY
    assert session.send_transfer_limit == 16


def test_tiny_device_limit_does_not_reduce_the_host_receive_limit():
    session = _initialized(host=4096, device=1)
    assert session.receive_transfer_limit == 4096
    assert session.send_transfer_limit == 1
    session.configure_packet_filter(0x0B)
    session.handle_message(_set_complete(2))
    assert session.state is SessionState.READY


def test_max_packets_and_alignment_are_stored_as_device_receive_properties():
    session = _initialized(device=16384, max_packets=7, alignment=7)
    assert session.negotiated.max_packets_per_message == 7
    assert session.negotiated.packet_alignment_factor == 7
    assert session.negotiated.device_max_transfer_size == 16384


@pytest.mark.parametrize('host,device,packet_filter', [
    (1, 1, 0),
    (64, 16, 0x0B),
    (4096, 64, 1),
    (0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF),
])
def test_generated_asymmetric_negotiations_are_deterministic(host, device, packet_filter):
    session = _initialized(host=host, device=device)
    assert session.receive_transfer_limit == host
    assert session.send_transfer_limit == device
    session.configure_packet_filter(packet_filter)
    session.handle_message(_set_complete(2))
    expected = SessionState.READY if packet_filter else SessionState.INITIALIZED
    assert session.state is expected


@pytest.mark.parametrize('host', [0, -1, 0x100000000])
def test_host_transfer_size_out_of_range_is_rejected(host):
    with pytest.raises(ValueError, match='host_max_transfer_size'):
        RndisSession(host_max_transfer_size=host)


@pytest.mark.parametrize('host', [True, 4096.0, '4096', None])
def test_host_transfer_size_of_the_wrong_type_is_rejected(host):
    with pytest.raises(TypeError, match='host_max_transfer_size'):
        RndisSession(host_max_transfer_size=host)


@pytest.mark.parametrize('first', [0, -1, 0x100000000])
def test_first_request_id_out_of_range_is_rejected(first):
    with pytest.raises(ValueError, match='first_request_id'):
        RndisSession(host_max_transfer_size=4096, first_request_id=first)


@pytest.mark.parametrize('first', [True, 1.0, '1'])
def test_first_request_id_of_the_wrong_type_is_rejected(first):
    with pytest.raises(TypeError, match='first_request_id'):
        RndisSession(host_max_transfer_size=4096, first_request_id=first)


@pytest.mark.parametrize('message', [
    _init_complete(1, transfer=0),
    _init_complete(1, max_packets=0),
    _init_complete(1, alignment=8),
    _init_complete(1, major=1, minor=1),
    _init_complete(1, major=0, minor=9),
])
def test_invalid_negotiated_limits_and_versions_fail_the_session(message):
    session = RndisSession(host_max_transfer_size=4096)
    session.initialize()
    _assert_protocol_error(session, message)
    assert session.negotiated is None


def test_alignment_seven_is_the_accepted_protocol_maximum():
    session = _initialized(alignment=7)
    assert session.negotiated.packet_alignment_factor == 7


def test_control_messages_have_small_fixed_sizes():
    session = _ready()
    assert len(INITIALIZE_1_4096) == 24
    assert len(SET_2_0B) == 32
    assert len(session.reset()) == 12
    session = _ready()
    assert len(session.halt()) == 12
    session = _ready()
    assert len(session.keepalive()) == 12
    assert len(DEVICE_KEEPALIVE_COMPLETE_9) == 16


# -- version, flags and medium ---------------------------------------------

def test_version_one_zero_is_the_only_supported_version():
    session = _initialized()
    assert (session.negotiated.major_version, session.negotiated.minor_version) == (1, 0)


@pytest.mark.parametrize('kwargs', [
    {'flags': 2},
    {'flags': 3},
    {'medium': 1},
    {'af_offset': 4},
    {'af_size': 4},
])
def test_connection_oriented_or_unsupported_initialize_complete_is_rejected(kwargs):
    session = RndisSession(host_max_transfer_size=4096)
    session.initialize()
    _assert_protocol_error(session, _init_complete(1, **kwargs))


# -- completion status and correlation -------------------------------------

def test_failed_initialization_status_is_transaction_failed_and_terminal():
    session = RndisSession(host_max_transfer_size=4096)
    session.initialize()
    with pytest.raises(TransactionFailed) as excinfo:
        session.handle_message(_init_complete(1, status=0xC00000BB))
    assert excinfo.value.operation == 'initialize'
    assert excinfo.value.status == 0xC00000BB
    assert excinfo.value.state is SessionState.FAILED
    assert session.state is SessionState.FAILED
    assert session.failure_reason is FailureReason.INITIALIZE
    assert session.negotiated is None


def test_failed_initialization_reports_status_before_garbage_limits():
    session = RndisSession(host_max_transfer_size=4096)
    session.initialize()
    with pytest.raises(TransactionFailed):
        session.handle_message(_init_complete(
            1, status=0xC00000BB, major=9, minor=9, max_packets=0,
            transfer=0, alignment=8))
    assert session.state is SessionState.FAILED
    assert session.failure_reason is FailureReason.INITIALIZE


def test_wrong_initialize_request_id_is_a_protocol_error():
    session = RndisSession(host_max_transfer_size=4096)
    session.initialize()
    _assert_protocol_error(session, _init_complete(2))


def test_failed_status_with_wrong_initialize_request_id_is_a_correlation_error():
    # Correlation is checked before status: a completion that is not ours cannot
    # be reported as a transaction failure, even if it carries an error status.
    session = RndisSession(host_max_transfer_size=4096)
    session.initialize()
    _assert_protocol_error(session, _init_complete(2, status=0xC00000BB))
    assert session.failure_reason is FailureReason.PROTOCOL


def test_duplicate_initialize_complete_is_a_protocol_error():
    session = _initialized()
    _assert_protocol_error(session, INITIALIZE_COMPLETE_1_64)


def test_set_complete_with_wrong_request_id_is_a_protocol_error():
    session = _initialized()
    session.configure_packet_filter(0x0B)
    _assert_protocol_error(session, _set_complete(99))
    assert session.packet_filter is None


def test_failed_status_with_wrong_set_request_id_is_a_correlation_error():
    session = _initialized()
    session.configure_packet_filter(0x0B)
    _assert_protocol_error(session, _set_complete(99, status=0xC00000BB))
    assert session.failure_reason is FailureReason.PROTOCOL


def test_set_complete_with_wrong_type_is_a_protocol_error():
    session = _initialized()
    session.configure_packet_filter(0x0B)
    _assert_protocol_error(session, INITIALIZE_COMPLETE_1_64)


def test_duplicate_set_complete_is_a_protocol_error():
    session = _ready()
    _assert_protocol_error(session, SET_COMPLETE_2)


def test_stale_set_complete_from_an_earlier_transaction_is_rejected():
    session = _ready()
    session.configure_packet_filter(0x0F)
    _assert_protocol_error(session, SET_COMPLETE_2)


def test_completion_with_no_outstanding_transaction_is_rejected():
    session = _ready()
    _assert_protocol_error(session, _keepalive_complete(3))


def test_query_complete_is_unexpected_in_this_component():
    session = _ready()
    _assert_protocol_error(session, QUERY_COMPLETE)


@pytest.mark.parametrize('message_type', [0x00000002, 0x00000004, 0x00000005, 0x00000006])
def test_host_only_message_types_from_the_device_are_rejected(message_type):
    session = _initialized()
    message = struct.pack('<2I', message_type, 8)
    _assert_protocol_error(session, message)


def test_unknown_message_type_is_rejected():
    session = _initialized()
    _assert_protocol_error(session, UNKNOWN, match='unexpected RNDIS message type')


# -- request identifiers and wraparound ------------------------------------

def test_request_ids_run_to_the_boundary_and_wrap_to_one_not_zero():
    session = RndisSession(
        host_max_transfer_size=4096, first_request_id=0xFFFFFFFE)
    assert _rid(session.initialize()) == 0xFFFFFFFE
    session.handle_message(_init_complete(0xFFFFFFFE))
    message = session.configure_packet_filter(0x0B)
    assert _rid(message) == 0xFFFFFFFF
    session.handle_message(_set_complete(0xFFFFFFFF))
    assert _rid(session.keepalive()) == 1
    session.handle_message(_keepalive_complete(1))
    assert _rid(session.configure_packet_filter(0x0F)) == 2


def test_request_id_wraps_from_maximum_to_one():
    session = RndisSession(host_max_transfer_size=4096, first_request_id=0xFFFFFFFF)
    assert _rid(session.initialize()) == 0xFFFFFFFF
    session.handle_message(_init_complete(0xFFFFFFFF))
    assert _rid(session.keepalive()) == 1
    assert session.outstanding_request_id == 1


def test_zero_is_never_used_as_a_request_id():
    session = RndisSession(host_max_transfer_size=4096, first_request_id=0xFFFFFFFF)
    assert _rid(session.initialize()) != 0
    session.handle_message(_init_complete(0xFFFFFFFF))
    assert _rid(session.keepalive()) != 0


# -- failed configuration ---------------------------------------------------

def test_failed_set_from_initialized_stays_initialized_for_retry():
    session = _initialized()
    session.configure_packet_filter(0x0B)
    with pytest.raises(TransactionFailed) as excinfo:
        session.handle_message(_set_complete(2, status=0xC00000BB))
    assert excinfo.value.operation == 'set_packet_filter'
    assert session.state is SessionState.INITIALIZED
    assert session.packet_filter is None
    assert session.outstanding_operation is None
    # A definite status failure leaves the device initialised, so a retry is safe.
    retry = session.configure_packet_filter(0x0B)
    assert _rid(retry) == 3
    session.handle_message(_set_complete(3))
    assert session.state is SessionState.READY


def test_failed_reconfiguration_restores_the_previous_filter_and_ready():
    session = _ready(packet_filter=0x0B)
    session.configure_packet_filter(0x0F)
    with pytest.raises(TransactionFailed):
        session.handle_message(_set_complete(3, status=0xC00000BB))
    assert session.state is SessionState.READY
    assert session.packet_filter == 0x0B
    event = session.handle_message(PACKET)
    assert event.kind is SessionEventKind.PACKET


# -- reset behaviour --------------------------------------------------------

def test_reset_from_initialized_returns_to_initialized():
    session = _initialized()
    assert session.reset() == RESET_MESSAGE
    event = session.handle_message(RESET_COMPLETE_OK)
    assert event.kind is SessionEventKind.RESET
    assert session.state is SessionState.INITIALIZED
    assert session.packet_filter is None


def test_reset_complete_returns_to_initialized_and_clears_the_filter():
    session = _ready(packet_filter=0x0B)
    session.reset()
    event = session.handle_message(RESET_COMPLETE_ADDRESSING)
    assert event.kind is SessionEventKind.RESET
    assert event.addressing_reset is True
    assert session.state is SessionState.INITIALIZED
    assert session.packet_filter is None
    assert session.negotiated is not None
    assert session.handle_message(PACKET).kind is SessionEventKind.PACKET_DROPPED


def test_reset_requires_a_fresh_packet_filter_before_data():
    session = _ready()
    session.reset()
    session.handle_message(RESET_COMPLETE_OK)
    message = session.configure_packet_filter(0x0B)
    assert _rid(message) == 3
    session.handle_message(_set_complete(3))
    assert session.state is SessionState.READY


def test_reset_complete_without_addressing_reset_still_requires_reconfigure():
    session = _ready()
    session.reset()
    event = session.handle_message(RESET_COMPLETE_OK)
    assert event.addressing_reset is False
    assert session.state is SessionState.INITIALIZED
    assert session.packet_filter is None


def test_reset_can_supersede_a_pending_set_and_its_late_completion():
    session = _initialized()
    session.configure_packet_filter(0x0B)
    assert session.reset() == RESET_MESSAGE
    assert session.state is SessionState.RESETTING
    event = session.handle_message(SET_COMPLETE_2)
    assert event.kind is SessionEventKind.SUPERSEDED
    assert session.state is SessionState.RESETTING
    assert session.outstanding_operation == 'reset'
    event = session.handle_message(RESET_COMPLETE_OK)
    assert event.kind is SessionEventKind.RESET
    assert session.state is SessionState.INITIALIZED


def test_reset_can_supersede_a_pending_keepalive_and_its_late_completion():
    session = _ready()
    session.keepalive()
    session.reset()
    event = session.handle_message(KEEPALIVE_COMPLETE_3)
    assert event.kind is SessionEventKind.SUPERSEDED
    assert session.state is SessionState.RESETTING
    session.handle_message(RESET_COMPLETE_OK)
    assert session.state is SessionState.INITIALIZED


def test_superseded_completion_with_the_wrong_request_id_still_fails():
    session = _initialized()
    session.configure_packet_filter(0x0B)
    session.reset()
    _assert_protocol_error(session, _set_complete(99))


def test_a_completion_of_the_wrong_type_is_not_treated_as_superseded():
    session = _initialized()
    session.configure_packet_filter(0x0B)
    session.reset()
    # A KEEPALIVE_CMPLT cannot discharge a discarded SET.
    _assert_protocol_error(session, KEEPALIVE_COMPLETE_3)


def test_a_superseded_completion_does_not_complete_the_reset():
    session = _initialized()
    session.configure_packet_filter(0x0B)
    session.reset()
    session.handle_message(SET_COMPLETE_2)
    assert session.state is SessionState.RESETTING
    assert session.negotiated is not None


def test_a_duplicate_superseded_completion_is_a_protocol_error():
    session = _initialized()
    session.configure_packet_filter(0x0B)
    session.reset()
    assert session.handle_message(SET_COMPLETE_2).kind is SessionEventKind.SUPERSEDED
    _assert_protocol_error(session, SET_COMPLETE_2)


def test_failed_reset_status_is_terminal():
    session = _ready()
    session.reset()
    with pytest.raises(TransactionFailed) as excinfo:
        session.handle_message(_reset_complete(status=0xC0000001))
    assert excinfo.value.operation == 'reset'
    assert session.state is SessionState.FAILED
    assert session.failure_reason is FailureReason.RESET


def test_invalid_addressing_reset_flag_is_a_protocol_error():
    session = _ready()
    session.reset()
    _assert_protocol_error(session, _reset_complete(addressing=2))


def test_duplicate_reset_complete_is_a_protocol_error():
    session = _ready()
    session.reset()
    session.handle_message(RESET_COMPLETE_OK)
    _assert_protocol_error(session, RESET_COMPLETE_OK)


def test_reset_before_initialize_is_invalid():
    session = RndisSession(host_max_transfer_size=4096)
    with pytest.raises(InvalidTransition, match='reset'):
        session.reset()
    assert session.state is SessionState.UNINITIALIZED


def test_reset_while_initializing_is_invalid():
    session = RndisSession(host_max_transfer_size=4096)
    session.initialize()
    with pytest.raises(InvalidTransition):
        session.reset()
    assert session.state is SessionState.INITIALIZING


# -- timeout, transport failure and cancellation ---------------------------

def test_initialize_timeout_is_terminal():
    session = RndisSession(host_max_transfer_size=4096)
    session.initialize()
    assert session.timeout() == b''
    assert session.state is SessionState.FAILED
    assert session.failure_reason is FailureReason.TIMEOUT
    with pytest.raises(InvalidTransition):
        session.handle_message(INITIALIZE_COMPLETE_1_64)


def test_set_timeout_recovers_with_the_protocol_reset():
    session = _initialized()
    session.configure_packet_filter(0x0B)
    assert session.timeout() == RESET_MESSAGE
    assert session.state is SessionState.RESETTING
    assert session.outstanding_operation == 'reset'
    # The late completion of the discarded SET is expected, not a failure.
    assert session.handle_message(SET_COMPLETE_2).kind is SessionEventKind.SUPERSEDED
    session.handle_message(RESET_COMPLETE_OK)
    assert session.state is SessionState.INITIALIZED


def test_keepalive_timeout_recovers_with_the_protocol_reset():
    session = _ready()
    session.keepalive()
    assert session.timeout() == RESET_MESSAGE
    assert session.state is SessionState.RESETTING
    assert session.handle_message(KEEPALIVE_COMPLETE_3).kind is SessionEventKind.SUPERSEDED
    session.handle_message(RESET_COMPLETE_OK)
    assert session.state is SessionState.INITIALIZED


def test_reset_timeout_is_terminal():
    session = _ready()
    session.reset()
    assert session.timeout() == b''
    assert session.state is SessionState.FAILED
    assert session.failure_reason is FailureReason.TIMEOUT


def test_timeout_without_an_outstanding_transaction_is_invalid():
    session = _ready()
    with pytest.raises(InvalidTransition, match='time out'):
        session.timeout()
    assert session.state is SessionState.READY


@pytest.mark.parametrize('build', [
    lambda: RndisSession(host_max_transfer_size=4096),
    lambda: _initialized(),
    lambda: _ready(),
    lambda: _configuring(),
])
def test_transport_failure_is_terminal_from_every_non_terminal_state(build):
    session = build()
    session.transport_failed('USB bulk read failed')
    assert session.state is SessionState.FAILED
    assert session.failure_reason is FailureReason.TRANSPORT
    assert session.failure_detail == 'USB bulk read failed'


def _configuring():
    session = _initialized()
    session.configure_packet_filter(0x0B)
    assert session.state is SessionState.CONFIGURING
    return session


def test_cancel_is_terminal_with_its_own_reason():
    session = _initialized()
    session.cancel('user closed the receiver')
    assert session.state is SessionState.CANCELLED
    assert session.failure_reason is FailureReason.CANCELLED
    assert session.failure_detail == 'user closed the receiver'
    with pytest.raises(InvalidTransition):
        session.cancel()


# -- halt -------------------------------------------------------------------

def test_device_halt_is_terminal_and_needs_no_reply():
    session = _ready()
    event = session.handle_message(DEVICE_HALT_9)
    assert event.kind is SessionEventKind.HALTED
    assert event.reply == b''
    assert session.state is SessionState.HALTED
    assert session.outstanding_operation is None


def test_device_halt_while_configuring_discards_the_pending_set():
    session = _configuring()
    event = session.handle_message(DEVICE_HALT_9)
    assert event.kind is SessionEventKind.HALTED
    assert session.state is SessionState.HALTED
    with pytest.raises(InvalidTransition):
        session.handle_message(SET_COMPLETE_2)


def test_device_halt_before_initialize_is_a_protocol_error():
    session = RndisSession(host_max_transfer_size=4096)
    _assert_protocol_error(session, DEVICE_HALT_9)


def test_any_message_after_halt_is_an_invalid_transition():
    session = _ready()
    session.halt()
    for message in (PACKET, DEVICE_KEEPALIVE_9, RESET_COMPLETE_OK):
        with pytest.raises(InvalidTransition):
            session.handle_message(message)
        assert session.state is SessionState.HALTED


def test_halt_while_configuring_discards_the_pending_set():
    session = _configuring()
    assert session.halt() == bytes.fromhex('03000000 0c000000 03000000')
    assert session.state is SessionState.HALTED
    assert session.packet_filter is None
    with pytest.raises(InvalidTransition):
        session.handle_message(SET_COMPLETE_2)


@pytest.mark.parametrize('finish', [
    lambda session: session.transport_failed(),
    lambda session: session.cancel(),
])
def test_terminal_failure_states_reject_further_messages(finish):
    session = _ready()
    finish(session)
    assert session.packet_filter is None
    with pytest.raises(InvalidTransition):
        session.handle_message(PACKET)
    with pytest.raises(InvalidTransition):
        session.transport_failed()
    with pytest.raises(InvalidTransition):
        session.cancel()


# -- keepalive and status indications --------------------------------------

def test_device_keepalive_is_answered_without_consuming_the_outstanding_slot():
    session = _configuring()
    event = session.handle_message(DEVICE_KEEPALIVE_9)
    assert event.reply == DEVICE_KEEPALIVE_COMPLETE_9
    assert session.state is SessionState.CONFIGURING
    assert session.outstanding_operation == 'set_packet_filter'
    assert session.outstanding_request_id == 2
    session.handle_message(SET_COMPLETE_2)
    assert session.state is SessionState.READY


def test_device_keepalive_before_initialize_is_a_protocol_error():
    session = RndisSession(host_max_transfer_size=4096)
    _assert_protocol_error(session, DEVICE_KEEPALIVE_9)


def test_keepalive_is_allowed_before_the_packet_filter_is_set():
    session = _initialized()
    assert session.keepalive() == bytes.fromhex('08000000 0c000000 02000000')
    event = session.handle_message(_keepalive_complete(2))
    assert event.kind is SessionEventKind.KEEPALIVE
    assert session.state is SessionState.INITIALIZED


def test_keepalive_complete_success_clears_the_transaction():
    session = _ready()
    session.keepalive()
    event = session.handle_message(KEEPALIVE_COMPLETE_3)
    assert event.kind is SessionEventKind.KEEPALIVE
    assert session.state is SessionState.READY
    assert session.outstanding_operation is None


def test_keepalive_failure_asks_for_a_reset_without_losing_state():
    session = _ready()
    session.keepalive()
    with pytest.raises(TransactionFailed) as excinfo:
        session.handle_message(_keepalive_complete(3, status=0xC00000BB))
    assert excinfo.value.reset_required is True
    assert session.state is SessionState.READY
    assert session.outstanding_operation is None
    assert session.reset() == RESET_MESSAGE


def test_keepalive_complete_with_wrong_request_id_is_a_protocol_error():
    session = _ready()
    session.keepalive()
    _assert_protocol_error(session, _keepalive_complete(99))


def test_indicate_status_media_connect_is_surfaced_without_a_state_change():
    session = _ready()
    event = session.handle_message(INDICATE_MEDIA_CONNECT)
    assert event.kind is SessionEventKind.INDICATE_STATUS
    assert event.status == rndis_session.RNDIS_STATUS_MEDIA_CONNECT
    assert event.payload == b''
    assert session.state is SessionState.READY


def test_indicate_status_payload_offset_is_from_the_status_field():
    # MS-RNDIS 2.2.7 counts StatusBufferOffset from the beginning of the Status
    # field (byte 8), the same base rndis.py uses; a buffer that directly
    # follows the 20-byte header therefore has offset 12.
    session = _ready()
    event = session.handle_message(INDICATE_INVALID_DATA)
    assert event.status == 0xC0010015
    assert event.payload == b'abcd'


def test_indicate_status_out_of_range_buffer_is_a_protocol_error():
    session = _ready()
    _assert_protocol_error(session, _indicate(0xC0010015, b'abcd', offset=16))


@pytest.mark.parametrize('offset, start, end', [
    (0, 8, 12),                                # points into the fixed header
    (11, 19, 23),                              # one byte inside the fixed header
    (20, 28, 32),                              # message-start reading: buffer ends past byte 24
    (0xFFFFFFFF, 8 + 0xFFFFFFFF, 12 + 0xFFFFFFFF),  # arithmetic must not wrap
])
def test_indicate_status_offset_outside_the_status_field_base_is_a_protocol_error(
        offset, start, end):
    session = _ready()
    error = _assert_protocol_error(session, _indicate(0xC0010015, b'abcd', offset=offset))
    assert error.reason == (
        f'INDICATE_STATUS buffer [{start}, {end}) falls outside the message')


def test_indicate_status_before_initialize_is_a_protocol_error():
    session = RndisSession(host_max_transfer_size=4096)
    _assert_protocol_error(session, INDICATE_MEDIA_CONNECT)


# -- data messages ----------------------------------------------------------

def test_packet_before_ready_is_dropped_without_changing_state():
    cases = [
        (RndisSession(host_max_transfer_size=4096), SessionState.UNINITIALIZED),
        (_initialized(), SessionState.INITIALIZED),
        (_configuring(), SessionState.CONFIGURING),
    ]
    resetting = _ready()
    resetting.reset()
    cases.append((resetting, SessionState.RESETTING))
    for session, expected in cases:
        event = session.handle_message(PACKET)
        assert event.kind is SessionEventKind.PACKET_DROPPED
        assert event.packet is PACKET
        assert session.state is expected


def test_packet_payload_is_never_decoded_by_the_session():
    # A structurally valid PACKET with an opaque body is passed through as-is.
    opaque = PACKET[:-len(PACKET_FRAME)] + b'\xaa' * len(PACKET_FRAME)
    session = _ready()
    assert session.handle_message(opaque).packet is opaque
    assert session.state is SessionState.READY


# -- malformed input --------------------------------------------------------

@pytest.mark.parametrize('message', [
    b'',
    b'\x02',
    b'\x02\x00\x00\x00',
    b'\x02\x00\x00\x00\x18\x00\x00',
])
def test_message_shorter_than_the_header_is_a_protocol_error(message):
    session = RndisSession(host_max_transfer_size=4096)
    _assert_protocol_error(session, message)


def test_message_length_must_match_the_bytes_supplied():
    session = _initialized()
    # Header claims 16 bytes, only 8 arrived.
    _assert_protocol_error(session, struct.pack('<2I', 0x80000005, 16))
    session = _initialized()
    # Header claims 8 bytes, 16 arrived.
    _assert_protocol_error(session, struct.pack('<2I', 0x80000005, 8) + b'\x00' * 8)


def _waiting_for(kind):
    if kind == 'initialize':
        session = RndisSession(host_max_transfer_size=4096)
        session.initialize()
        return session
    if kind == 'set':
        session = _initialized()
        session.configure_packet_filter(0x0B)
        return session
    if kind == 'reset':
        session = _ready()
        session.reset()
        return session
    if kind == 'keepalive':
        session = _ready()
        session.keepalive()
        return session
    raise AssertionError(kind)


@pytest.mark.parametrize('kind,message', [
    ('initialize', INITIALIZE_COMPLETE_1_64[:-1]),
    ('initialize', INITIALIZE_COMPLETE_1_64 + b'\x00'),
    ('set', SET_COMPLETE_2[:-1]),
    ('set', SET_COMPLETE_2 + b'\x00'),
    ('reset', RESET_COMPLETE_OK[:-1]),
    ('reset', RESET_COMPLETE_OK + b'\x00'),
    ('keepalive', KEEPALIVE_COMPLETE_3[:-1]),
    ('keepalive', KEEPALIVE_COMPLETE_3 + b'\x00'),
])
def test_truncated_or_extended_completions_are_protocol_errors(kind, message):
    _assert_protocol_error(_waiting_for(kind), message)


def test_malformed_indicate_status_is_a_protocol_error():
    session = _ready()
    _assert_protocol_error(session, struct.pack('<2I', 0x00000007, 19) + b'\x00' * 11)


@pytest.mark.parametrize('message', [bytearray(SET_COMPLETE_2), memoryview(SET_COMPLETE_2),
                                     '05000080', None])
def test_non_bytes_input_is_a_type_error_and_keeps_the_state(message):
    session = _initialized()
    with pytest.raises(TypeError, match='must be bytes'):
        session.handle_message(message)
    assert session.state is SessionState.INITIALIZED


def test_a_protocol_error_is_explicit_and_actionable():
    session = _initialized()
    session.configure_packet_filter(0x0B)
    error = _assert_protocol_error(session, _set_complete(99), match='RequestId')
    assert '0x00000063' in error.reason
    assert '0x00000002' in error.reason
    assert session.failure_detail == error.reason


# -- invalid transitions ----------------------------------------------------

def test_configure_before_initialize_is_invalid():
    session = RndisSession(host_max_transfer_size=4096)
    with pytest.raises(InvalidTransition):
        session.configure_packet_filter(0x0B)
    assert session.state is SessionState.UNINITIALIZED


def test_keepalive_before_initialize_is_invalid():
    session = RndisSession(host_max_transfer_size=4096)
    with pytest.raises(InvalidTransition):
        session.keepalive()
    assert session.state is SessionState.UNINITIALIZED


def test_initialize_twice_is_invalid():
    session = RndisSession(host_max_transfer_size=4096)
    session.initialize()
    with pytest.raises(InvalidTransition):
        session.initialize()
    assert session.state is SessionState.INITIALIZING


def test_configure_while_initializing_is_invalid():
    session = RndisSession(host_max_transfer_size=4096)
    session.initialize()
    with pytest.raises(InvalidTransition):
        session.configure_packet_filter(0x0B)


def test_configure_while_configuring_is_invalid():
    session = _configuring()
    with pytest.raises(InvalidTransition):
        session.configure_packet_filter(0x0F)
    assert session.state is SessionState.CONFIGURING


def test_keepalive_while_configuring_is_invalid():
    session = _configuring()
    with pytest.raises(InvalidTransition):
        session.keepalive()


def test_second_keepalive_while_one_is_outstanding_is_invalid():
    session = _ready()
    session.keepalive()
    with pytest.raises(InvalidTransition, match='outstanding'):
        session.keepalive()
    assert session.outstanding_operation == 'keepalive'


def test_configure_while_a_keepalive_is_outstanding_is_invalid():
    session = _ready()
    session.keepalive()
    with pytest.raises(InvalidTransition, match='outstanding'):
        session.configure_packet_filter(0x0F)


def test_starting_after_a_terminal_state_is_invalid():
    for build in (_ready, _initialized):
        session = build()
        if session.state is not SessionState.HALTED:
            session.halt()
        with pytest.raises(InvalidTransition):
            session.initialize()
        assert session.state is SessionState.HALTED


def test_halt_before_initialize_is_invalid():
    session = RndisSession(host_max_transfer_size=4096)
    with pytest.raises(InvalidTransition):
        session.halt()
    assert session.state is SessionState.UNINITIALIZED


# -- repetition, isolation and determinism ---------------------------------

def test_one_hundred_full_lifecycles_are_independent():
    for _ in range(100):
        session = _ready()
        assert session.state is SessionState.READY
        assert session.receive_transfer_limit == 4096
        assert session.send_transfer_limit == 64
        assert session.handle_message(PACKET).kind is SessionEventKind.PACKET
        session.reset()
        session.handle_message(RESET_COMPLETE_OK)
        assert session.state is SessionState.INITIALIZED
        session.halt()
        assert session.state is SessionState.HALTED


def test_two_sessions_do_not_share_ids_capabilities_or_state():
    first = RndisSession(host_max_transfer_size=4096)
    second = RndisSession(host_max_transfer_size=8192)
    assert _rid(first.initialize()) == 1
    assert _rid(second.initialize()) == 1
    first.handle_message(_init_complete(1, transfer=64))
    second.handle_message(_init_complete(1, transfer=128))
    assert first.receive_transfer_limit == 4096
    assert second.receive_transfer_limit == 8192
    assert first.send_transfer_limit == 64
    assert second.send_transfer_limit == 128
    assert first.state is SessionState.INITIALIZED
    assert second.state is SessionState.INITIALIZED


def test_a_completion_for_another_session_is_rejected():
    first = RndisSession(host_max_transfer_size=4096, first_request_id=7)
    second = RndisSession(host_max_transfer_size=4096, first_request_id=9)
    first.initialize()
    second.initialize()
    _assert_protocol_error(first, _init_complete(9))
    assert second.state is SessionState.INITIALIZING
    second.handle_message(_init_complete(9))
    assert second.state is SessionState.INITIALIZED


def test_repeated_identical_sequences_produce_identical_bytes_and_states():
    def run():
        session = RndisSession(host_max_transfer_size=4096)
        out = [session.initialize()]
        out.append(session.handle_message(INITIALIZE_COMPLETE_1_64))
        out.append(session.configure_packet_filter(0x0B))
        out.append(session.handle_message(SET_COMPLETE_2))
        out.append(session.reset())
        out.append(session.handle_message(RESET_COMPLETE_OK))
        out.append(session.halt())
        return out, session.state, session.failure_reason

    assert run() == run()


def test_module_imports_only_the_codec_and_standard_library():
    tree = ast.parse(Path(rndis_session.__file__).read_text(encoding='utf-8'))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module)
    assert imported == {'struct', 'enum', 'typing', 'gui.recv'}     # gui.recv: the codec rndis only
    assert [a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module == 'gui.recv' for a in n.names] == ['rndis']


def test_bounded_random_messages_cannot_raise_an_unexpected_exception():
    generator = random.Random(1234)
    for _ in range(500):
        session = _initialized()
        message = bytes(generator.randrange(256)
                        for _ in range(generator.randrange(0, 81)))
        try:
            event = session.handle_message(message)
        except rndis_session.SessionError:
            assert session.state is SessionState.FAILED
        else:
            assert isinstance(event, rndis_session.SessionEvent)
            assert session.state in (
                SessionState.INITIALIZED, SessionState.READY,
                SessionState.HALTED, SessionState.FAILED)
