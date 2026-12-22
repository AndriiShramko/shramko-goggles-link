"""Transport-independent session management for connectionless Ethernet RNDIS.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

This module is the control-plane session above the merged RNDIS codec in
``rndis.py``. It owns the parts a codec cannot: which message may be sent now,
which completion belongs to it, what the device negotiated, and what the host can
still trust after a failure. It performs no I/O, reads no clock, starts no thread
and keeps no global state; the caller supplies complete RNDIS messages and sends
the bytes this module returns.

Message boundary
----------------
One call handles one complete RNDIS message, exactly as it appears on the wire,
including its ``MessageLength``. This matches the USB mapping of RNDIS: host
control messages are SEND_ENCAPSULATED_COMMAND control transfers and device
control messages are read with GET_ENCAPSULATED_RESPONSE, one message per
transfer. A transport that presents a byte stream (for example bulk data) must
frame it first; this module deliberately does not own a pending buffer.

Data messages (``REMOTE_NDIS_PACKET_MSG``) are not decoded or copied. A caller
that routes bulk data itself should do so and never pass the high-throughput
video path through this object. If a packet is handed here it is surfaced only
in ``READY``; before that it is surfaced as ``PACKET_DROPPED``. Packets never
advance or fail control state.

Transfer-size direction
-----------------------
``MaxTransferSize`` is a per-direction *bus data transfer* capability, not an
RNDIS message size and not a control-message size. The value in INITIALIZE is
what the host can receive from the device; the value in INITIALIZE_CMPLT is what
the device can receive from the host. They are different numbers with different
owners and are never collapsed into one "negotiated" size. See
``receive_transfer_limit`` and ``send_transfer_limit``.

Failure policy
--------------
The control channel is required to be reliable and sequenced. A malformed
message, an unknown or host-only type, a completion with the wrong type or
RequestId, a duplicate completion, or an impossible negotiated limit means this
session's view of the device is no longer trustworthy: the session enters
``FAILED`` and stays there. It does not guess, resynchronise or silently keep
going. A definite non-success status is different: it is reported as
``TransactionFailed`` and the state says whether the session can be retried
(a failed packet-filter SET returns to the state it was in before the attempt)
or is finished (initialisation and reset failures enter ``FAILED``). A
transport error or timeout is reported
through ``transport_failed()`` and ``timeout()``; the latter can turn a timed-out
SET or KEEPALIVE into the protocol's own recovery, REMOTE_NDIS_RESET_MSG.

State model
-----------
::

    UNINITIALIZED --initialize()--> INITIALIZING --INITIALIZE_CMPLT(ok)--> INITIALIZED
    INITIALIZED --configure_packet_filter(f)--> CONFIGURING --SET_CMPLT(ok)--> READY or INITIALIZED
    INITIALIZED/READY/CONFIGURING --reset()--> RESETTING --RESET_CMPLT(ok)--> INITIALIZED
    any initialized state --halt() or device HALT--> HALTED
    any non-terminal --transport_failed()--> FAILED
    any non-terminal --cancel()--> CANCELLED
    SET/KEEPALIVE timeout --timeout()--> RESETTING (RESET bytes returned)
    INITIALIZE/RESET timeout --timeout()--> FAILED

Only one host-initiated transaction that needs a response is outstanding at a
time. A device-initiated KEEPALIVE or INDICATE_STATUS does not consume that slot
and is answered or surfaced immediately. The class is not thread-safe; serialise
calls, preferably on one event-loop thread.
"""

import struct
from enum import Enum
from typing import NamedTuple, Optional

from gui.recv import rndis

#: REMOTE_NDIS_PACKET_MSG. Exposed so a data-plane caller can bypass this object.
PACKET_MESSAGE_TYPE = 0x00000001

_HALT = 0x00000003
_RESET = 0x00000006
_RESET_COMPLETE = 0x80000006
_INDICATE_STATUS = 0x00000007
_KEEPALIVE = 0x00000008
_KEEPALIVE_COMPLETE = 0x80000008
_INITIALIZE_COMPLETE = 0x80000002
_SET_COMPLETE = 0x80000005

#: OID_GEN_CURRENT_PACKET_FILTER. The value is opaque to this module; the caller
#: supplies the filter bits, because the required DJI filter is not established.
OID_GEN_CURRENT_PACKET_FILTER = 0x0001010E

RNDIS_MAJOR_VERSION = 1
RNDIS_MINOR_VERSION = 0
RNDIS_STATUS_SUCCESS = 0x00000000
RNDIS_STATUS_MEDIA_CONNECT = 0x4001000B
RNDIS_STATUS_MEDIA_DISCONNECT = 0x4001000C

#: USB mapping facts, not enforced here because this object has no clock.
USB_CONTROL_TIMEOUT_SECONDS = 10.0
USB_KEEPALIVE_TIMEOUT_SECONDS = 5.0

# The merged codec exposes no public MessageLength accessor and covers only
# PACKET/INITIALIZE/QUERY/SET plus their completions. These small layouts are
# pinned by the test module to the Microsoft message tables; extending rndis.py
# would be a separate change with its own review.
_HEADER = struct.Struct('<2I')                 # MessageType, MessageLength
_HALT_LAYOUT = struct.Struct('<3I')            # MessageType, MessageLength, RequestId
_RESET_LAYOUT = struct.Struct('<3I')           # MessageType, MessageLength, Reserved
_RESET_COMPLETE_LAYOUT = struct.Struct('<4I')  # MessageType, MessageLength, Status, AddressingReset
_KEEPALIVE_LAYOUT = struct.Struct('<3I')       # MessageType, MessageLength, RequestId
_KEEPALIVE_COMPLETE_LAYOUT = struct.Struct('<4I')
_INDICATE_LAYOUT = struct.Struct('<5I')        # ..., Status, StatusBufferLength, StatusBufferOffset
_INDICATE_OFFSET_BASE = 8                       # byte offset of the Status field
_UINT32 = struct.Struct('<I')


class SessionState(Enum):
    """Where the session is in the RNDIS lifecycle."""

    UNINITIALIZED = 'uninitialized'
    INITIALIZING = 'initializing'
    INITIALIZED = 'initialized'
    CONFIGURING = 'configuring'
    READY = 'ready'
    RESETTING = 'resetting'
    HALTED = 'halted'
    FAILED = 'failed'
    CANCELLED = 'cancelled'


class SessionEventKind(Enum):
    """What one accepted device message produced."""

    INITIALIZED = 'initialized'
    CONFIGURED = 'configured'
    RESET = 'reset'
    KEEPALIVE = 'keepalive'
    DEVICE_KEEPALIVE = 'device_keepalive'
    INDICATE_STATUS = 'indicate_status'
    PACKET = 'packet'
    PACKET_DROPPED = 'packet_dropped'
    SUPERSEDED = 'superseded'
    HALTED = 'halted'


class FailureReason(Enum):
    """Why a terminal or recovered failure happened, for diagnostics."""

    PROTOCOL = 'protocol'
    INITIALIZE = 'initialize'
    RESET = 'reset'
    TIMEOUT = 'timeout'
    TRANSPORT = 'transport'
    CANCELLED = 'cancelled'


class NegotiatedCapabilities(NamedTuple):
    """The device's answers from INITIALIZE_CMPLT, with directional names."""

    major_version: int
    minor_version: int
    device_flags: int
    medium: int
    max_packets_per_message: int       # MaxPacketsPerMessage: device receive
    device_max_transfer_size: int      # device receive, host -> device data transfer
    packet_alignment_factor: int       # power of two, device receive


class SessionEvent(NamedTuple):
    """One device message that did not fail the session.

    kind: what happened.
    reply: bytes the caller must send now (only a device KEEPALIVE needs one).
    packet: the original PACKET message, or None. Never a copy.
    status: an INDICATE_STATUS status value, or None.
    payload: the INDICATE_STATUS diagnostic buffer, if any.
    addressing_reset: the RESET_CMPLT AddressingReset flag.
    """

    kind: SessionEventKind
    reply: bytes = b''
    packet: Optional[bytes] = None
    status: Optional[int] = None
    payload: bytes = b''
    addressing_reset: bool = False


class SessionError(Exception):
    """Base class for every error this module raises on purpose."""


class InvalidTransition(SessionError):
    """The caller asked for an operation that this state does not allow."""

    def __init__(self, operation, state):
        self.operation = operation
        self.state = state
        super().__init__(f'cannot {operation} while the session is {state.value}')


class ProtocolError(SessionError):
    """An incoming message made the session's view of the device untrustworthy."""

    def __init__(self, reason, state):
        self.reason = reason
        self.state = state
        super().__init__(
            f'{reason}; the session is {state.value} and needs a new transport session')


class TransactionFailed(SessionError):
    """A well-correlated completion carried a non-success RNDIS status."""

    def __init__(self, operation, status, state, *, reset_required=False):
        self.operation = operation
        self.status = status
        self.state = state
        self.reset_required = reset_required
        suffix = '; REMOTE_NDIS_RESET_MSG is required' if reset_required else ''
        super().__init__(f'{operation} failed with RNDIS status {status:#010x}{suffix}')


class _Outstanding(NamedTuple):
    operation: str
    request_id: Optional[int]


_TERMINAL = frozenset((SessionState.HALTED, SessionState.FAILED, SessionState.CANCELLED))
_INITIALIZED = frozenset((
    SessionState.INITIALIZED,
    SessionState.CONFIGURING,
    SessionState.READY,
    SessionState.RESETTING,
))


class RndisSession:
    """One connectionless Ethernet RNDIS control session.

    host_max_transfer_size is the host's receive capability, the value sent in
    INITIALIZE. It is required: a default would hide which side of the link the
    number belongs to. It must be a 32-bit unsigned integer of at least one.

    first_request_id exists for boundary tests; leave it at 1 in production.
    Request IDs run 1..0xffffffff and wrap to 1, never to 0. Only one request is
    outstanding at a time, so uniqueness across the whole session is not needed.
    """

    __slots__ = (
        '_host_max_transfer_size',
        '_next_request_id',
        '_state',
        '_negotiated',
        '_outstanding',
        '_packet_filter',
        '_configure_previous',
        '_requested_filter',
        '_discarded',
        '_failure_reason',
        '_failure_detail',
    )

    def __init__(self, *, host_max_transfer_size, first_request_id=1):
        _require_uint32('host_max_transfer_size', host_max_transfer_size, minimum=1)
        _require_uint32('first_request_id', first_request_id, minimum=1)
        self._host_max_transfer_size = host_max_transfer_size
        self._next_request_id = first_request_id
        self._state = SessionState.UNINITIALIZED
        self._negotiated = None
        self._outstanding = None
        self._packet_filter = None
        self._configure_previous = None
        self._requested_filter = None
        self._discarded = None
        self._failure_reason = None
        self._failure_detail = None

    def __repr__(self):
        return (
            f'RndisSession(state={self._state.value!r}, '
            f'host_max_transfer_size={self._host_max_transfer_size}, '
            f'outstanding={self._outstanding!r})')

    # -- read-only view -----------------------------------------------------

    @property
    def state(self):
        return self._state

    @property
    def is_terminal(self):
        return self._state in _TERMINAL

    @property
    def negotiated(self):
        """NegotiatedCapabilities after a successful INITIALIZE_CMPLT, else None."""
        return self._negotiated

    @property
    def host_max_transfer_size(self):
        """The host receive capability advertised in INITIALIZE (device -> host)."""
        return self._host_max_transfer_size

    @property
    def receive_transfer_limit(self):
        """Largest bus data transfer the host said it can receive (device -> host).

        This is the host's own number, known before initialisation. It is not
        the device's MaxTransferSize and must not be replaced by it.
        """
        return self._host_max_transfer_size

    @property
    def send_transfer_limit(self):
        """Largest bus data transfer the device said it can receive (host -> device).

        None until INITIALIZE_CMPLT succeeds. This is the device's number and
        must not be used to bound what the host receives.
        """
        return None if self._negotiated is None else self._negotiated.device_max_transfer_size

    @property
    def packet_filter(self):
        """Last packet filter known to be in force, 0 for a successful zero set.

        None before any successful SET, after a RESET (which may have discarded
        it), and in every terminal state. A failed SET restores the value that
        was in force before the attempt.
        """
        return self._packet_filter

    @property
    def outstanding_operation(self):
        return None if self._outstanding is None else self._outstanding.operation

    @property
    def outstanding_request_id(self):
        return None if self._outstanding is None else self._outstanding.request_id

    @property
    def failure_reason(self):
        return self._failure_reason

    @property
    def failure_detail(self):
        return self._failure_detail

    # -- host-initiated operations -----------------------------------------

    def initialize(self):
        """Start the session: return REMOTE_NDIS_INITIALIZE_MSG bytes.

        Valid only in UNINITIALIZED. The host receive limit goes on the wire;
        the device's limit is still unknown until its completion arrives.
        """
        self._require_state('initialize', SessionState.UNINITIALIZED)
        request_id = self._allocate_request_id()
        message = rndis.pack_initialize(request_id, self._host_max_transfer_size)
        self._outstanding = _Outstanding('initialize', request_id)
        self._state = SessionState.INITIALIZING
        return message

    def configure_packet_filter(self, packet_filter):
        """Return REMOTE_NDIS_SET_MSG bytes that set OID_GEN_CURRENT_PACKET_FILTER.

        Valid in INITIALIZED and READY. A nonzero filter moves the state to
        READY after SET_CMPLT succeeds; a zero filter moves it back to
        INITIALIZED, which is the protocol's data-initialised transition in
        reverse. The caller chooses the filter bits; no DJI-specific value is
        assumed here.
        """
        self._require_state(
            'configure the packet filter', SessionState.INITIALIZED, SessionState.READY)
        self._require_no_outstanding('configure the packet filter')
        _require_uint32('packet_filter', packet_filter, minimum=0)
        request_id = self._allocate_request_id()
        information = _UINT32.pack(packet_filter)
        message = rndis.pack_set(request_id, OID_GEN_CURRENT_PACKET_FILTER, information)
        self._configure_previous = (self._state, self._packet_filter)
        self._requested_filter = packet_filter
        self._outstanding = _Outstanding('set_packet_filter', request_id)
        self._state = SessionState.CONFIGURING
        return message

    def reset(self):
        """Return REMOTE_NDIS_RESET_MSG bytes; supersede any outstanding SET or KEEPALIVE.

        Valid in INITIALIZED, CONFIGURING and READY. A soft reset discards
        outstanding requests and packets, so a completion for the superseded
        request that arrives before RESET_CMPLT is reported as SUPERSEDED, not
        as a protocol failure. On success the session is INITIALIZED again and
        the caller must set the packet filter again.
        """
        self._require_state(
            'reset', SessionState.INITIALIZED, SessionState.CONFIGURING, SessionState.READY)
        message = _RESET_LAYOUT.pack(_RESET, _RESET_LAYOUT.size, 0)
        self._discarded = self._outstanding
        self._outstanding = _Outstanding('reset', None)
        self._configure_previous = None
        self._requested_filter = None
        self._state = SessionState.RESETTING
        return message

    def halt(self):
        """Return REMOTE_NDIS_HALT_MSG bytes and enter the terminal HALTED state.

        Valid once the device is RNDIS-initialised. HALT has no response, so no
        completion is ever expected. A HALT the device sends is handled the same
        way and surfaced as a HALTED event.
        """
        self._require_state(
            'halt', SessionState.INITIALIZED, SessionState.CONFIGURING,
            SessionState.READY, SessionState.RESETTING)
        request_id = self._allocate_request_id()
        message = _HALT_LAYOUT.pack(_HALT, _HALT_LAYOUT.size, request_id)
        self._terminate(SessionState.HALTED, None, None)
        return message

    def keepalive(self):
        """Return REMOTE_NDIS_KEEPALIVE_MSG bytes; the state does not change.

        Valid in INITIALIZED and READY, with no other transaction outstanding.
        The caller decides when to send it (the USB mapping's
        KeepAliveTimeoutPeriod is 5 seconds). A KEEPALIVE the device sends is
        answered immediately by handle_message(), even if this host transaction
        is still outstanding, because that is a response, not a new request.
        """
        self._require_state(
            'send a keepalive', SessionState.INITIALIZED, SessionState.READY)
        self._require_no_outstanding('send a keepalive')
        request_id = self._allocate_request_id()
        message = _KEEPALIVE_LAYOUT.pack(_KEEPALIVE, _KEEPALIVE_LAYOUT.size, request_id)
        self._outstanding = _Outstanding('keepalive', request_id)
        return message

    # -- recovery and termination ------------------------------------------

    def timeout(self):
        """Report that the outstanding transaction timed out; return bytes to send.

        A timed-out SET or KEEPALIVE is recoverable: the device is still
        RNDIS-initialised, so this method sends the protocol's soft reset and
        enters RESETTING. It returns REMOTE_NDIS_RESET_MSG bytes for the caller
        to send. A timed-out INITIALIZE cannot assume the device reached the
        initialised state, and a timed-out RESET has already used the recovery
        mechanism, so both enter FAILED and return b''.

        Raises InvalidTransition when no transaction is outstanding. The caller
        owns the clock; this object only applies the state consequence.
        """
        if self._outstanding is None:
            raise InvalidTransition('time out', self._state)
        operation = self._outstanding.operation
        if operation in ('set_packet_filter', 'keepalive'):
            self._discarded = self._outstanding
            self._outstanding = _Outstanding('reset', None)
            self._configure_previous = None
            self._requested_filter = None
            self._state = SessionState.RESETTING
            return _RESET_LAYOUT.pack(_RESET, _RESET_LAYOUT.size, 0)
        self._fail(FailureReason.TIMEOUT, f'the {operation} transaction did not complete')
        return b''

    def transport_failed(self, detail='transport failure'):
        """Report a broken transport and enter the terminal FAILED state.

        No HALT is generated: the link that would carry it is the thing that
        failed. A new transport session and a new RndisSession are required.
        """
        self._require_not_terminal('report a transport failure')
        self._fail(FailureReason.TRANSPORT, detail)

    def cancel(self, detail='cancelled'):
        """Abandon the session locally and enter the terminal CANCELLED state.

        This is not a protocol message: no HALT is sent. Use halt() when the
        device is reachable and should be told to stop.
        """
        self._require_not_terminal('cancel')
        self._terminate(SessionState.CANCELLED, FailureReason.CANCELLED, detail)

    # -- incoming messages --------------------------------------------------

    def handle_message(self, message):
        """Handle one complete RNDIS message and return a SessionEvent.

        message must be bytes containing exactly one message, with
        MessageLength equal to len(message), as delivered by a USB control
        transfer or by a framer. PACKET messages are returned unchanged, never
        decoded; a caller with a separate bulk-data path should keep them away
        from this method entirely.

        Raises TypeError for non-bytes input (state unchanged), InvalidTransition
        in a terminal state (state unchanged), ProtocolError after entering
        FAILED, and TransactionFailed for a correlated non-success status.
        """
        if not isinstance(message, bytes):
            raise TypeError('RNDIS message must be bytes')
        if self.is_terminal:
            raise InvalidTransition('accept a message', self._state)
        if len(message) < _HEADER.size:
            self._protocol_error('message is shorter than the 8-byte RNDIS header')
        message_type, message_length = _HEADER.unpack_from(message)
        if message_length != len(message):
            self._protocol_error(
                f'MessageLength {message_length} does not match the {len(message)} bytes supplied')

        if self._state is SessionState.RESETTING and self._discarded is not None:
            superseded = self._superseded_event(message_type, message)
            if superseded is not None:
                return superseded

        if message_type == _INITIALIZE_COMPLETE:
            return self._on_initialize_complete(message)
        if message_type == _SET_COMPLETE:
            return self._on_set_complete(message)
        if message_type == _RESET_COMPLETE:
            return self._on_reset_complete(message)
        if message_type == _KEEPALIVE_COMPLETE:
            return self._on_keepalive_complete(message)
        if message_type == _KEEPALIVE:
            return self._on_device_keepalive(message)
        if message_type == _INDICATE_STATUS:
            return self._on_indicate_status(message)
        if message_type == PACKET_MESSAGE_TYPE:
            return self._on_packet(message)
        if message_type == _HALT:
            return self._on_device_halt(message)
        self._protocol_error(f'unexpected RNDIS message type {message_type:#010x}')

    # -- completions --------------------------------------------------------

    def _on_initialize_complete(self, message):
        if self._state is not SessionState.INITIALIZING:
            self._protocol_error(
                f'INITIALIZE_CMPLT while the session is {self._state.value}')
        try:
            complete = rndis.unpack_initialize_complete(message)
        except (TypeError, ValueError) as exc:
            self._protocol_error(f'invalid INITIALIZE_CMPLT: {exc}')
        if complete.request_id != self._outstanding.request_id:
            self._protocol_error(
                f'INITIALIZE_CMPLT RequestId {complete.request_id:#010x} does not match '
                f'the outstanding {self._outstanding.request_id:#010x}')
        if complete.status != RNDIS_STATUS_SUCCESS:
            self._fail(
                FailureReason.INITIALIZE,
                f'INITIALIZE_CMPLT status {complete.status:#010x}')
            raise TransactionFailed('initialize', complete.status, self._state)
        if (complete.major_version, complete.minor_version) != (
                RNDIS_MAJOR_VERSION, RNDIS_MINOR_VERSION):
            self._protocol_error(
                f'device negotiated RNDIS {complete.major_version}.{complete.minor_version}; '
                f'this session supports {RNDIS_MAJOR_VERSION}.{RNDIS_MINOR_VERSION}')
        if complete.max_packets_per_transfer < 1:
            self._protocol_error(
                f'MaxPacketsPerMessage {complete.max_packets_per_transfer} is below one')
        if complete.max_transfer_size < 1:
            self._protocol_error(
                f'device MaxTransferSize {complete.max_transfer_size} is not a usable size')
        if complete.packet_alignment_factor > 7:
            self._protocol_error(
                f'PacketAlignmentFactor {complete.packet_alignment_factor} exceeds the '
                'protocol maximum of seven')
        self._negotiated = NegotiatedCapabilities(
            major_version=complete.major_version,
            minor_version=complete.minor_version,
            # Constants, not echoed values: rndis.unpack_initialize_complete rejects
            # any INITIALIZE_CMPLT whose flags are not 1 (connectionless) or whose
            # medium is not 0 (802.3), so only those values can reach this point.
            device_flags=1,
            medium=0,
            max_packets_per_message=complete.max_packets_per_transfer,
            device_max_transfer_size=complete.max_transfer_size,
            packet_alignment_factor=complete.packet_alignment_factor,
        )
        self._outstanding = None
        self._state = SessionState.INITIALIZED
        return SessionEvent(SessionEventKind.INITIALIZED)

    def _on_set_complete(self, message):
        if self._state is not SessionState.CONFIGURING:
            self._protocol_error(f'SET_CMPLT while the session is {self._state.value}')
        try:
            complete = rndis.unpack_set_complete(message)
        except (TypeError, ValueError) as exc:
            self._protocol_error(f'invalid SET_CMPLT: {exc}')
        if complete.request_id != self._outstanding.request_id:
            self._protocol_error(
                f'SET_CMPLT RequestId {complete.request_id:#010x} does not match '
                f'the outstanding {self._outstanding.request_id:#010x}')
        previous_state, previous_filter = self._configure_previous
        if complete.status != RNDIS_STATUS_SUCCESS:
            self._outstanding = None
            self._configure_previous = None
            self._requested_filter = None
            self._packet_filter = previous_filter
            self._state = previous_state
            raise TransactionFailed('set_packet_filter', complete.status, self._state)
        self._packet_filter = self._requested_filter
        self._outstanding = None
        self._configure_previous = None
        self._requested_filter = None
        self._state = (
            SessionState.READY if self._packet_filter
            else SessionState.INITIALIZED)
        return SessionEvent(SessionEventKind.CONFIGURED)

    def _on_reset_complete(self, message):
        if self._state is not SessionState.RESETTING:
            self._protocol_error(f'RESET_CMPLT while the session is {self._state.value}')
        if len(message) != _RESET_COMPLETE_LAYOUT.size:
            self._protocol_error(
                f'RESET_CMPLT is {len(message)} bytes, expected {_RESET_COMPLETE_LAYOUT.size}')
        _type, _length, status, addressing_reset = _RESET_COMPLETE_LAYOUT.unpack(message)
        if status != RNDIS_STATUS_SUCCESS:
            self._fail(FailureReason.RESET, f'RESET_CMPLT status {status:#010x}')
            raise TransactionFailed('reset', status, self._state)
        if addressing_reset not in (0, 1):
            self._protocol_error(
                f'RESET_CMPLT AddressingReset {addressing_reset} is not zero or one')
        self._outstanding = None
        self._discarded = None
        self._configure_previous = None
        self._requested_filter = None
        self._packet_filter = None
        self._state = SessionState.INITIALIZED
        return SessionEvent(
            SessionEventKind.RESET, addressing_reset=bool(addressing_reset))

    def _on_keepalive_complete(self, message):
        if (self._outstanding is None
                or self._outstanding.operation != 'keepalive'):
            self._protocol_error(
                f'KEEPALIVE_CMPLT while the session is {self._state.value} '
                'with no keepalive outstanding')
        if len(message) != _KEEPALIVE_COMPLETE_LAYOUT.size:
            self._protocol_error(
                f'KEEPALIVE_CMPLT is {len(message)} bytes, expected '
                f'{_KEEPALIVE_COMPLETE_LAYOUT.size}')
        _type, _length, request_id, status = _KEEPALIVE_COMPLETE_LAYOUT.unpack(message)
        if request_id != self._outstanding.request_id:
            self._protocol_error(
                f'KEEPALIVE_CMPLT RequestId {request_id:#010x} does not match '
                f'the outstanding {self._outstanding.request_id:#010x}')
        self._outstanding = None
        if status != RNDIS_STATUS_SUCCESS:
            raise TransactionFailed(
                'keepalive', status, self._state, reset_required=True)
        return SessionEvent(SessionEventKind.KEEPALIVE)

    def _superseded_event(self, message_type, message):
        """Return SUPERSEDED for the completion of a request that reset() discarded.

        The control channel is sequenced, so such a completion can only arrive
        before RESET_CMPLT. It is expected after a timeout-driven reset and is
        not allowed to change state or to be mistaken for the reset's own
        completion.
        """
        if message_type == _SET_COMPLETE and self._discarded.operation == 'set_packet_filter':
            try:
                complete = rndis.unpack_set_complete(message)
            except (TypeError, ValueError) as exc:
                self._protocol_error(f'invalid superseded SET_CMPLT: {exc}')
            if complete.request_id == self._discarded.request_id:
                self._discarded = None
                return SessionEvent(SessionEventKind.SUPERSEDED)
            return None
        if message_type == _KEEPALIVE_COMPLETE and self._discarded.operation == 'keepalive':
            if len(message) != _KEEPALIVE_COMPLETE_LAYOUT.size:
                self._protocol_error(
                    f'superseded KEEPALIVE_CMPLT is {len(message)} bytes, expected '
                    f'{_KEEPALIVE_COMPLETE_LAYOUT.size}')
            _type, _length, request_id, _status = _KEEPALIVE_COMPLETE_LAYOUT.unpack(message)
            if request_id == self._discarded.request_id:
                self._discarded = None
                return SessionEvent(SessionEventKind.SUPERSEDED)
        return None

    # -- device-initiated messages -----------------------------------------

    def _on_device_keepalive(self, message):
        if self._state not in _INITIALIZED:
            self._protocol_error(
                f'device KEEPALIVE while the session is {self._state.value}')
        if len(message) != _KEEPALIVE_LAYOUT.size:
            self._protocol_error(
                f'device KEEPALIVE is {len(message)} bytes, expected '
                f'{_KEEPALIVE_LAYOUT.size}')
        _type, _length, request_id = _KEEPALIVE_LAYOUT.unpack(message)
        reply = _KEEPALIVE_COMPLETE_LAYOUT.pack(
            _KEEPALIVE_COMPLETE, _KEEPALIVE_COMPLETE_LAYOUT.size,
            request_id, RNDIS_STATUS_SUCCESS)
        return SessionEvent(SessionEventKind.DEVICE_KEEPALIVE, reply=reply)

    def _on_indicate_status(self, message):
        if self._state not in _INITIALIZED:
            self._protocol_error(
                f'INDICATE_STATUS while the session is {self._state.value}')
        if len(message) < _INDICATE_LAYOUT.size:
            self._protocol_error(
                f'INDICATE_STATUS is {len(message)} bytes, expected at least '
                f'{_INDICATE_LAYOUT.size}')
        _type, _length, status, buffer_length, buffer_offset = (
            _INDICATE_LAYOUT.unpack_from(message))
        if buffer_length == 0:
            payload = b''
        else:
            # MS-RNDIS 2.2.7: StatusBufferOffset counts from the Status field.
            start = _INDICATE_OFFSET_BASE + buffer_offset
            end = start + buffer_length
            if start < _INDICATE_LAYOUT.size or end > len(message):
                self._protocol_error(
                    f'INDICATE_STATUS buffer [{start}, {end}) falls outside the message')
            payload = message[start:end]
        return SessionEvent(
            SessionEventKind.INDICATE_STATUS, status=status, payload=payload)

    def _on_packet(self, message):
        if self._state is SessionState.READY:
            return SessionEvent(SessionEventKind.PACKET, packet=message)
        return SessionEvent(SessionEventKind.PACKET_DROPPED, packet=message)

    def _on_device_halt(self, message):
        if self._state is SessionState.UNINITIALIZED:
            self._protocol_error('device HALT before this session sent INITIALIZE')
        if len(message) != _HALT_LAYOUT.size:
            self._protocol_error(
                f'device HALT is {len(message)} bytes, expected {_HALT_LAYOUT.size}')
        self._terminate(SessionState.HALTED, None, None)
        return SessionEvent(SessionEventKind.HALTED)

    # -- state and failure helpers -----------------------------------------

    def _allocate_request_id(self):
        request_id = self._next_request_id
        self._next_request_id = 1 if request_id == 0xFFFFFFFF else request_id + 1
        return request_id

    def _require_state(self, operation, *allowed):
        if self._state not in allowed:
            raise InvalidTransition(operation, self._state)

    def _require_not_terminal(self, operation):
        if self.is_terminal:
            raise InvalidTransition(operation, self._state)

    def _require_no_outstanding(self, operation):
        if self._outstanding is not None:
            raise InvalidTransition(
                f'{operation} (a {self._outstanding.operation} transaction is outstanding)',
                self._state)

    def _protocol_error(self, reason):
        self._fail(FailureReason.PROTOCOL, reason)
        raise ProtocolError(reason, self._state)

    def _fail(self, reason, detail):
        self._terminate(SessionState.FAILED, reason, detail)

    def _terminate(self, state, reason, detail):
        self._state = state
        self._failure_reason = reason
        self._failure_detail = detail
        self._outstanding = None
        self._discarded = None
        self._configure_previous = None
        self._requested_filter = None
        self._packet_filter = None


def _require_uint32(name, value, *, minimum):
    if type(value) is not int:
        raise TypeError(f'{name} must be an integer')
    if not minimum <= value <= 0xFFFFFFFF:
        raise ValueError(
            f'{name} must be between {minimum} and 0xffffffff, got {value!r}')
