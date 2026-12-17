"""Drive the transport-independent RNDIS session (PR #339) over the USB transport.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

The protocol layer between ``usb_transport`` (bytes on the wire) and ``udp_link``
(Ethernet frames): it owns one ``rndis_session.RndisSession`` and is exactly the
caller that module asks for - it supplies complete control messages, sends what the
session returns, owns the clock and the loop, and routes data messages around the
session, which never sees a ``REMOTE_NDIS_PACKET_MSG``:

- control channel: SEND_ENCAPSULATED_COMMAND / GET_ENCAPSULATED_RESPONSE through
  the transport, INITIALIZE -> packet filter -> keepalive every
  ``USB_KEEPALIVE_TIMEOUT_SECONDS`` (5 s, from #339), transaction deadlines of
  ``USB_CONTROL_TIMEOUT_SECONDS`` (10 s) that end in the session's own
  REMOTE_NDIS_RESET_MSG recovery, best-effort HALT at close;
- bulk channel: framed messages from the transport; only
  ``REMOTE_NDIS_PACKET_MSG`` matters here - it is unpacked with the merged codec
  (#276) into an Ethernet frame and handed to ``on_frame(frame, arrival)``. Any
  other message type on bulk is counted and dropped, never fed to the session;
- failures: a protocol violation or a dead transport stops this driver once,
  calls ``on_failure(reason)`` and stays stopped. Recovery is building a new
  session over a new transport for the same selector - designed for, never
  demonstrated on hardware.

The packet filter value defaults to ``DEFAULT_PACKET_FILTER`` (directed,
multicast, all-multicast, promiscuous). The filter DJI's gadget actually needs is
not established (PR #339 says the same), so the value is provisional, is passed
down unchanged, and a rejected SET is surfaced as a ``transaction-failed`` notice
without any retry loop.

``arrival`` times are the transport's host-processing monotonic stamps: this layer
never converts them into presentation times and assumes no frame rate.

Single-threaded, like the session: serialise calls, preferably one loop thread.
"""
import struct
import time
from typing import NamedTuple

import rndis
import rndis_session
from rndis_session import (InvalidTransition, ProtocolError, RndisSession,
                           SessionError, SessionEventKind, SessionState,
                           TransactionFailed, USB_CONTROL_TIMEOUT_SECONDS,
                           USB_KEEPALIVE_TIMEOUT_SECONDS)
from usb_transport import TransportError

#: Provisional OID_GEN_CURRENT_PACKET_FILTER value; see the module docstring.
DEFAULT_PACKET_FILTER = 0x0000000F

#: How often the control channel is polled for a pending device message (the
#: RNDIS interrupt endpoint is deliberately not used; see DESIGN.md).
CONTROL_POLL_SECONDS = 0.05

#: One complete RNDIS message: MessageType, MessageLength. The 8-byte header is
#: the minimum a message can be; anything shorter is wire garbage and is counted,
#: never parsed.
_HEADER = struct.Struct('<2I')


class FrameRefused(Exception):
    """An Ethernet frame could not be sent right now; the caller may retry."""


class SessionDriverError(Exception):
    """The driver was used in a way its state does not allow (a programming error)."""


class SessionStats(NamedTuple):
    """Driver-level counters. No payloads, no device identifiers."""

    keepalives_sent: int
    filter_sets_sent: int
    resets_sent: int
    replies_sent: int
    transaction_failures: int
    protocol_failures: int
    superseded: int
    indicate_status: int
    control_packets: int
    bulk_non_packets: int
    malformed_packets: int
    frames: int
    halt_sent: int
    halt_failed: int


class RndisUsbSession:
    """One RNDIS control session over one open ``UsbRndisTransport``.

    The session takes ownership of the transport: ``close()`` halts (best effort),
    cancels the session and closes the transport. ``on_frame`` receives every
    Ethernet frame the link carries, with the transport's arrival stamp; it must
    not raise. ``on_event(name, detail)`` reports non-fatal notices (documented
    names in the module docstring); ``on_failure(reason)`` is called once when the
    driver stops.
    """

    def __init__(self, *, transport, on_frame, on_event=None, on_failure=None,
                 packet_filter=DEFAULT_PACKET_FILTER,
                 control_poll_seconds=CONTROL_POLL_SECONDS,
                 now=time.monotonic, log=None):
        if type(packet_filter) is not int or not 0 <= packet_filter <= 0xFFFFFFFF:
            raise ValueError('packet_filter must be a 32-bit unsigned integer, '
                             'got %r' % (packet_filter,))
        if not callable(on_frame):
            raise TypeError('on_frame must be callable')
        if control_poll_seconds <= 0:
            raise ValueError('control_poll_seconds must be positive, got %r'
                             % (control_poll_seconds,))
        self._transport = transport
        self._on_frame = on_frame
        self._on_event = on_event
        self._on_failure = on_failure
        self._packet_filter = packet_filter
        self._poll_seconds = control_poll_seconds
        self._now = now
        self._log = log

        self._session = RndisSession(
            host_max_transfer_size=transport.receive_transfer_size)
        transport.on_message = self._accept_bulk

        self._started = False
        self._closed = False
        self._failed = False
        self._failure = None
        self._filter_needed = True
        self._deadline = None
        self._deadline_for = None
        self._last_poll = float('-inf')
        self._last_host_send = float('-inf')

        self._keepalives_sent = 0
        self._filter_sets_sent = 0
        self._resets_sent = 0
        self._replies_sent = 0
        self._transaction_failures = 0
        self._protocol_failures = 0
        self._superseded = 0
        self._indicate_status = 0
        self._control_packets = 0
        self._bulk_non_packets = 0
        self._malformed_packets = 0
        self._frames = 0
        self._halt_sent = 0
        self._halt_failed = 0

    # -- view --------------------------------------------------------------

    @property
    def state(self):
        return self._session.state

    @property
    def is_ready(self):
        return self._session.state is SessionState.READY

    @property
    def failure(self):
        return self._failure

    @property
    def negotiated(self):
        return self._session.negotiated

    @property
    def stats(self):
        return SessionStats(
            keepalives_sent=self._keepalives_sent,
            filter_sets_sent=self._filter_sets_sent,
            resets_sent=self._resets_sent,
            replies_sent=self._replies_sent,
            transaction_failures=self._transaction_failures,
            protocol_failures=self._protocol_failures,
            superseded=self._superseded,
            indicate_status=self._indicate_status,
            control_packets=self._control_packets,
            bulk_non_packets=self._bulk_non_packets,
            malformed_packets=self._malformed_packets,
            frames=self._frames,
            halt_sent=self._halt_sent,
            halt_failed=self._halt_failed)

    # -- lifecycle ---------------------------------------------------------

    def start(self):
        """Send REMOTE_NDIS_INITIALIZE_MSG. Once; raises on misuse or a dead link."""
        if self._closed:
            raise SessionDriverError('the session is closed')
        if self._started:
            raise SessionDriverError('the session is already started')
        message = self._session.initialize()
        self._send(message)
        self._started = True

    def pump(self, timeout=CONTROL_POLL_SECONDS):
        """One turn of the loop: transport events, control poll, deadline, keepalive.

        Raises SessionDriverError when the session was never started or is closed;
        a dead link is reported through ``on_failure`` and later calls do nothing.
        """
        if self._closed:
            raise SessionDriverError('the session is closed')
        if not self._started:
            raise SessionDriverError('the session is not started')
        if self._failed:
            return
        if self._transport.failure:
            self._fail('transport failed: %s' % self._transport.failure)
            return
        try:
            self._transport.pump(timeout)
        except TransportError as exc:
            self._fail('transport pump failed: %s' % exc)
            return
        if self._transport.failure:
            self._fail('transport failed: %s' % self._transport.failure)
            return
        if self._failed or self._session.is_terminal:
            return
        if self._now() - self._last_poll >= self._poll_seconds:
            self._last_poll = self._now()
            try:
                response = self._transport.receive_control()
            except TransportError as exc:
                self._fail('control read failed: %s' % exc)
                return
            if response is not None:
                try:
                    self._accept_control(response)
                except TransportError:
                    return                # _send already recorded the failure
        if self._failed:
            return
        if self._deadline is not None and self._now() >= self._deadline:
            self._on_deadline()
        if self._failed or self._session.is_terminal:
            return
        if (self._session.state in (SessionState.INITIALIZED, SessionState.READY)
                and self._session.outstanding_operation is None
                and self._now() - self._last_host_send >= USB_KEEPALIVE_TIMEOUT_SECONDS):
            try:
                self._send(self._session.keepalive())
            except InvalidTransition:
                pass                     # state changed under us; the next turn decides
            except TransportError:
                return                   # _send already recorded the failure
            else:
                self._keepalives_sent += 1

    def close(self):
        """Best-effort HALT, session cancel, transport close. Idempotent."""
        if self._closed:
            return
        self._closed = True
        if not self._session.is_terminal and self._transport.is_open:
            if self._session.state in (SessionState.INITIALIZED, SessionState.CONFIGURING,
                                       SessionState.READY, SessionState.RESETTING):
                try:
                    self._transport.send_control(self._session.halt())
                except (TransportError, SessionError):
                    self._halt_failed += 1
                else:
                    self._halt_sent += 1
        if not self._session.is_terminal:
            self._session.cancel('the transport session was closed')
        self._transport.close()

    # -- outgoing ----------------------------------------------------------

    def send_frame(self, frame):
        """Send one Ethernet frame as an RNDIS packet on bulk OUT.

        Refused with FrameRefused (never partially sent) before the device is
        RNDIS-initialised, above the device's negotiated transfer limit, or when
        the link is dead - the caller retries or drops, this layer does not queue.
        """
        if self._closed or self._failed:
            raise FrameRefused('the session is not running')
        if self._session.state not in (SessionState.INITIALIZED, SessionState.CONFIGURING,
                                       SessionState.READY):
            raise FrameRefused('the RNDIS session is %s' % self._session.state.value)
        message = rndis.pack_packet(frame)
        limit = self._session.send_transfer_limit
        if limit is not None and len(message) > limit:
            raise FrameRefused('a %d-byte frame needs %d bytes on the wire but the '
                               'device accepts %d' % (len(frame), len(message), limit))
        try:
            self._transport.send_bulk(message)
        except TransportError as exc:
            self._fail('bulk send failed: %s' % exc)
            raise FrameRefused('bulk send failed: %s' % exc) from exc

    def _send(self, message):
        try:
            self._transport.send_control(message)
        except TransportError as exc:
            self._fail('control send failed: %s' % exc)
            raise
        self._last_host_send = self._now()
        self._sync_deadline()

    def _send_configure(self):
        message = self._session.configure_packet_filter(self._packet_filter)
        self._filter_sets_sent += 1
        self._send(message)

    def _sync_deadline(self):
        operation = self._session.outstanding_operation
        if operation is None:
            self._deadline = None
            self._deadline_for = None
            return
        key = (operation, self._session.outstanding_request_id)
        if key != self._deadline_for:
            self._deadline_for = key
            self._deadline = self._now() + USB_CONTROL_TIMEOUT_SECONDS

    def _on_deadline(self):
        try:
            recovery = self._session.timeout()
        except InvalidTransition:
            self._deadline = None        # nothing outstanding: a stale deadline
            return
        if recovery:
            self._resets_sent += 1
            try:
                self._send(recovery)
            except TransportError:
                return                   # _send already recorded the failure
            return
        self._fail('session: %s' % (self._session.failure_detail or 'timed out'))

    # -- incoming: bulk data -----------------------------------------------

    def _accept_bulk(self, message, arrival):
        """One framed bulk message from the transport (called inside pump)."""
        if self._failed:
            return
        message_type = self._message_type(message, 'on the data endpoint')
        if message_type is None:
            return
        if message_type == rndis_session.PACKET_MESSAGE_TYPE:
            self._deliver_frame(message, arrival)
            return
        self._bulk_non_packets += 1
        self._notice('bulk-non-packet', 'message type %s on the data endpoint'
                     % hex(message_type))

    def _deliver_frame(self, message, arrival):
        try:
            frame = rndis.unpack_packet(message)
        except (TypeError, ValueError) as exc:
            self._malformed_packets += 1
            self._notice('malformed-packet', str(exc))
            return
        self._frames += 1
        self._on_frame(frame, arrival)

    def _message_type(self, message, where):
        """The MessageType of one wire message, or None when it is too short.

        Wire content never raises here: a message shorter than the 8-byte RNDIS
        header cannot be parsed and is counted as malformed and dropped, the same
        way ``udp_link`` treats a frame it cannot parse.
        """
        if len(message) < _HEADER.size:
            self._malformed_packets += 1
            self._notice('malformed-packet',
                         '%d-byte message %s is shorter than the %d-byte RNDIS '
                         'header' % (len(message), where, _HEADER.size))
            return None
        return _HEADER.unpack_from(message)[0]

    # -- incoming: control channel -----------------------------------------

    def _accept_control(self, message):
        message_type = self._message_type(message, 'on the control channel')
        if message_type is None:
            return
        if message_type == rndis_session.PACKET_MESSAGE_TYPE:
            # Defensive: a packet on the control channel is not where RNDIS puts
            # them, but it is still an Ethernet frame, not a session message.
            self._control_packets += 1
            self._deliver_frame(message, self._now())
            return
        try:
            event = self._session.handle_message(message)
        except ProtocolError as exc:
            self._protocol_failures += 1
            self._fail('protocol: %s' % exc)
            return
        except TransactionFailed as exc:
            self._on_transaction_failed(exc)
            self._sync_deadline()
            return
        except InvalidTransition as exc:
            self._fail('session misused: %s' % exc)
            return
        self._apply(event)

    def _apply(self, event):
        kind = event.kind
        if kind is SessionEventKind.INITIALIZED:
            self._notice('initialized', '')
            if self._filter_needed:
                self._send_configure()
        elif kind is SessionEventKind.CONFIGURED:
            if self._session.packet_filter:
                self._filter_needed = False
            self._notice('configured', 'packet filter %#010x in force'
                         % (self._session.packet_filter or 0))
        elif kind is SessionEventKind.RESET:
            self._filter_needed = True
            self._notice('reset', 'addressing_reset=%s' % event.addressing_reset)
            self._send_configure()
        elif kind is SessionEventKind.DEVICE_KEEPALIVE:
            self._replies_sent += 1
            self._send(event.reply)
        elif kind is SessionEventKind.INDICATE_STATUS:
            self._indicate_status += 1
            self._notice('indicate-status', 'status %s' % hex(event.status or 0))
        elif kind is SessionEventKind.SUPERSEDED:
            self._superseded += 1
            self._notice('superseded', '')
        elif kind is SessionEventKind.KEEPALIVE:
            self._notice('keepalive', '')
        elif kind is SessionEventKind.HALTED:
            self._notice('halted', 'the device halted the session')
        elif kind is SessionEventKind.PACKET:
            self._deliver_frame(event.packet, self._now())
        self._sync_deadline()

    def _on_transaction_failed(self, exc):
        self._transaction_failures += 1
        self._notice('transaction-failed', str(exc))
        if self._session.state is SessionState.FAILED:
            # INITIALIZE or RESET with a non-success status: the session is
            # terminal and the driver must stop with it
            self._fail('session: %s'
                       % (self._session.failure_detail or str(exc)))
            return
        if exc.reset_required:
            try:
                self._resets_sent += 1
                self._send(self._session.reset())
            except (InvalidTransition, TransportError):
                return

    # -- failure and notices ----------------------------------------------

    def _fail(self, reason):
        if self._failed:
            return
        self._failed = True
        self._failure = reason
        if not self._session.is_terminal:
            try:
                self._session.transport_failed(reason)
            except InvalidTransition:
                pass
        self._deadline = None
        self._deadline_for = None
        if self._log is not None:
            self._log('session stopped: %s' % reason)
        if self._on_failure is not None:
            self._on_failure(reason)

    def _notice(self, name, detail):
        if self._on_event is not None:
            self._on_event(name, detail)
