"""Host-side USB transport for the goggles' RNDIS link, over libusb as an ordinary user.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

This is the transport layer of the goggles-to-device receiver for issue #262: it
takes one explicitly selected DJI device, claims the two RNDIS interfaces of the
configuration that is already active, and moves RNDIS messages in both directions:

- control messages (``REMOTE_NDIS_*`` on the RNDIS control interface) as raw
  ``bytes`` in and out, one message per control transfer, exactly the message
  boundary ``rndis_session`` (#339) documents;
- the bulk-IN byte stream framed into whole messages with ``rndis_framing`` (#326)
  and handed to ``on_message(message, arrival)``; bulk-OUT for messages the caller
  sends.

It does not interpret message types (except to count them), does not run the RNDIS
state machine, and knows nothing about Ethernet, UDP or video: ``rndis_usb_session``
is the protocol layer above it. No media, recording or playback code lives here.

Rules this module keeps:

- Ordinary user only. No elevation, no kernel-driver detachment: an attached kernel
  driver refuses the open (``ClaimError``) instead of being detached.
- Explicit selection only. ``DeviceSelector(bus, port_path)`` must be given and must
  match exactly one DJI device (VID/PID pinned to ``orchestrator/duml.py`` by a
  test); "the first DJI device" is never chosen, matching the repository rule that
  two DJI devices can share one VID:PID.
- The active configuration is never changed; it is read before claiming and checked
  to be the same after claiming.
- Bounded resources: a fixed receive pool, one framing bound for every declared
  ``MessageLength``, one bounded pending buffer, counters instead of logs of data.
- No USB string descriptors are read anywhere, so serial numbers cannot leak into
  diagnostics; messages carry bus/port/endpoint numbers only.
- Single-threaded: the caller owns the loop and the clock (``pump``/``close``),
  ``arrival`` stamps are ``time.monotonic()`` at host processing time, never a
  presentation time.

Lifecycle: construct -> :meth:`open` -> ``pump`` repeatedly -> :meth:`close`
(idempotent). Failures are recorded in :attr:`failure`; ``close`` still cleans up.
A disconnect is reported, not recovered: recovery means building a new transport
for the same selector, which this module supports but has never run on hardware.
"""
import struct
import time
from typing import NamedTuple

import libusb_native
import rndis_framing
from libusb_native import (ERROR_NO_DEVICE, TRANSFER_CANCELLED, TRANSFER_COMPLETED,
                           TRANSFER_TIMED_OUT, LibUsbError, LibUsbNotSupported,
                           transfer_status_name)

#: The one DJI identity this repository talks to over USB (duml.VID / duml.PID,
#: Goggles 3 and Integra share it); ``tests/test_usb_transport.py`` pins the values.
DJI_VENDOR_ID = 0x2CA3
DJI_PRODUCT_ID = 0x0020

#: The RNDIS control interface class: Wireless Controller / RF / RNDIS (MS-RNDIS).
#: The recorded Goggles 3 layout has it on interface 0 with an interrupt IN
#: endpoint (the recorded physical observation for issue #262; also the standard
#: MS-RNDIS control interface).
RNDIS_CONTROL_CLASS = (0xE0, 0x01, 0x03)

#: Classes accepted for the RNDIS *data* interface (the bulk IN+OUT pair). The
#: recorded Goggles 3 data interface is 0A/00/00 (CDC Data), the standard
#: MS-RNDIS data-interface class; the control class is accepted too, for gadgets
#: that put the bulk pair on an RNDIS-class interface. Anything else with bulk
#: endpoints (the recorded mass-storage 08/06/50 and vendor FF/43/01 interfaces)
#: is never mistaken for the data interface.
RNDIS_DATA_CLASSES = ((0x0A, 0x00, 0x00), RNDIS_CONTROL_CLASS)

#: The host receive capability advertised in INITIALIZE and the framing bound for
#: every declared MessageLength on the bulk-IN stream: one bound for the
#: device-to-host data channel, so no buffer can grow past it.
HOST_MAX_TRANSFER_SIZE = 16384

#: The size of one GET_ENCAPSULATED_RESPONSE read on the control channel. A
#: separate bound from HOST_MAX_TRANSFER_SIZE: the negotiated receive capability
#: in INITIALIZE bounds bulk-IN messages only, not control reads.
CONTROL_READ_SIZE = 16384

#: Fixed receive pool size: submitted bulk-IN transfers that stay submitted until
#: close. Bounded memory (pool * transfer size) and bounded accounting.
RECEIVE_POOL_DEFAULT = 8

#: Control-transfer timeout, the same 10 s the session module documents
#: (rndis_session.USB_CONTROL_TIMEOUT_SECONDS; pinned by a test).
CONTROL_TIMEOUT_MS = 10_000

#: Bulk-OUT timeout for one outgoing message.
BULK_OUT_TIMEOUT_MS = 1_000

#: Absolute refusal for one outgoing bulk message (the negotiated device limit is
#: enforced above this transport by the session layer).
MAX_BULK_OUT_BYTES = 65536

# USB control setup for the RNDIS control channel (MS-RNDIS over USB).
_BM_REQUEST_OUT = 0x21   # host-to-device, class, interface
_BM_REQUEST_IN = 0xA1    # device-to-host, class, interface
_B_REQUEST_SEND_ENCAPSULATED = 0x00
_B_REQUEST_GET_ENCAPSULATED = 0x01

_HEADER = struct.Struct('<2I')   # MessageType, MessageLength


class TransportError(Exception):
    """A transport operation failed; the message says which and why."""


class SelectionError(TransportError):
    """The device to open could not be chosen unambiguously."""


class ClaimError(TransportError):
    """The chosen device's interfaces could not be claimed safely."""


class DeviceSelector:
    """The exact USB position of the one device to open: bus number plus port path.

    This is the repository's device-safety rule for two DJI devices on one
    VID:PID: select by bus or port, never by "the first device".
    """

    __slots__ = ('bus', 'port_path')

    def __init__(self, bus, port_path):
        if type(bus) is not int or bus < 0:
            raise ValueError('bus must be a non-negative integer, got %r' % (bus,))
        path = tuple(port_path)
        if not path or any(type(p) is not int or not 0 <= p <= 255 for p in path):
            raise ValueError('port_path must be a non-empty sequence of bytes, '
                             'got %r' % (port_path,))
        self.bus = bus
        self.port_path = path

    @property
    def place(self):
        return 'bus %d port %s' % (self.bus, '.'.join(str(p) for p in self.port_path))

    def __eq__(self, other):
        if not isinstance(other, DeviceSelector):
            return NotImplemented
        return (self.bus, self.port_path) == (other.bus, other.port_path)

    def __hash__(self):
        return hash((self.bus, self.port_path))

    def __repr__(self):
        return 'DeviceSelector(bus=%d, port_path=%r)' % (self.bus, self.port_path)


class TransportStats(NamedTuple):
    """Counters of what went through the transport. No payloads, no identifiers."""

    control_sent: int
    control_received: int
    control_empty: int
    control_anomalies: int
    control_stalls: int
    bulk_in_submitted: int
    bulk_in_completed: int
    bulk_in_timeouts: int
    bulk_in_cancelled: int
    bulk_out_sent: int
    bulk_bytes_in: int
    bulk_bytes_out: int
    messages: int
    framing_errors: int
    framing_resyncs: int
    framing_skipped_bytes: int
    releases_failed: int
    transfers_freed: int


def _place(bus, port_path):
    return 'bus %d port %s' % (bus, '.'.join(str(p) for p in port_path))


def _describe(candidates):
    places = sorted(_place(c.bus, tuple(c.port_path)) for c in candidates)
    return ', '.join(places) if places else 'none (no DJI %04x:%04x on USB)' % (
        DJI_VENDOR_ID, DJI_PRODUCT_ID)


class UsbRndisTransport:
    """One open RNDIS device: selection, claiming, control and bulk movement.

    ``lib`` is a ``libusb_native.LibUsb`` (or a test double with ``devices()``,
    ``open()`` and ``events()``). The caller owns ``lib`` and closes it after this
    transport is closed. ``on_message`` receives every whole bulk message as
    ``(message_bytes, arrival_monotonic)``; it may be set later (the session layer
    wires itself in) and must not raise.
    """

    def __init__(self, *, lib, selector, on_message=None,
                 receive_pool=RECEIVE_POOL_DEFAULT,
                 receive_transfer_size=HOST_MAX_TRANSFER_SIZE,
                 control_timeout_ms=CONTROL_TIMEOUT_MS,
                 bulk_out_timeout_ms=BULK_OUT_TIMEOUT_MS,
                 now=time.monotonic, log=None):
        if type(receive_pool) is not int or not 1 <= receive_pool <= 64:
            raise ValueError('receive_pool must be 1..64 transfers, got %r'
                             % (receive_pool,))
        if type(receive_transfer_size) is not int or receive_transfer_size < 64:
            raise ValueError('receive_transfer_size must be an integer of at least '
                             '64 bytes, got %r' % (receive_transfer_size,))
        self._lib = lib
        self._selector = selector
        self._on_message = on_message
        self._receive_pool = receive_pool
        self._receive_transfer_size = receive_transfer_size
        self._control_timeout_ms = control_timeout_ms
        self._bulk_out_timeout_ms = bulk_out_timeout_ms
        self._now = now
        self._log = log

        self._handle = None
        self._control_interface = None
        self._data_interface = None
        self._bulk_in_endpoint = None
        self._bulk_out_endpoint = None
        self._transfers = []
        self._completed = []
        self._pending = b''
        self._failure = None
        self._opened = False
        self._closed = False
        self._closing = False
        self._reaped_incomplete = False
        self._keep_alive = None

        self._control_sent = 0
        self._control_received = 0
        self._control_empty = 0
        self._control_anomalies = 0
        self._control_stalls = 0
        self._bulk_in_submitted = 0
        self._bulk_in_completed = 0
        self._bulk_in_timeouts = 0
        self._bulk_in_cancelled = 0
        self._bulk_out_sent = 0
        self._bulk_bytes_in = 0
        self._bulk_bytes_out = 0
        self._messages = 0
        self._framing_errors = 0
        self._framing_resyncs = 0
        self._framing_skipped_bytes = 0
        self._releases_failed = 0
        self._transfers_freed = 0

    # -- identity and view -------------------------------------------------

    @property
    def selector(self):
        return self._selector

    @property
    def failure(self):
        """Why the transport stopped working, or None while it is alive."""
        return self._failure

    @property
    def is_open(self):
        return self._opened and not self._closed

    @property
    def receive_transfer_size(self):
        """What we advertise in INITIALIZE: one device-to-host transfer bound."""
        return self._receive_transfer_size

    @property
    def message_limit(self):
        """The declared-MessageLength bound for framing, never below the receive
        size so a configured larger pool cannot break framing."""
        return max(HOST_MAX_TRANSFER_SIZE, self._receive_transfer_size)

    @property
    def control_interface(self):
        return self._control_interface

    @property
    def data_interface(self):
        return self._data_interface

    @property
    def bulk_in_endpoint(self):
        return self._bulk_in_endpoint

    @property
    def bulk_out_endpoint(self):
        return self._bulk_out_endpoint

    @property
    def reap_incomplete(self):
        """True when close() could not reap every cancelled transfer in its bound;
        those transfers are never freed in flight, their handle deliberately
        stays open, and the process exit reaps both."""
        return self._reaped_incomplete

    @property
    def stats(self):
        return TransportStats(
            control_sent=self._control_sent,
            control_received=self._control_received,
            control_empty=self._control_empty,
            control_anomalies=self._control_anomalies,
            control_stalls=self._control_stalls,
            bulk_in_submitted=self._bulk_in_submitted,
            bulk_in_completed=self._bulk_in_completed,
            bulk_in_timeouts=self._bulk_in_timeouts,
            bulk_in_cancelled=self._bulk_in_cancelled,
            bulk_out_sent=self._bulk_out_sent,
            bulk_bytes_in=self._bulk_bytes_in,
            bulk_bytes_out=self._bulk_bytes_out,
            messages=self._messages,
            framing_errors=self._framing_errors,
            framing_resyncs=self._framing_resyncs,
            framing_skipped_bytes=self._framing_skipped_bytes,
            releases_failed=self._releases_failed,
            transfers_freed=self._transfers_freed)

    @property
    def on_message(self):
        return self._on_message

    @on_message.setter
    def on_message(self, callback):
        self._on_message = callback

    # -- selection ---------------------------------------------------------

    @staticmethod
    def find_candidates(lib):
        """Every DJI device on the bus, as selection candidates (no strings read)."""
        return tuple(info for info in lib.devices()
                     if info.vendor_id == DJI_VENDOR_ID
                     and info.product_id == DJI_PRODUCT_ID)

    def _select(self):
        if self._selector is None:
            candidates = self.find_candidates(self._lib)
            raise SelectionError(
                'explicit device selection is required: pass '
                'DeviceSelector(bus=..., port_path=...) for one of: %s'
                % _describe(candidates))
        matches = [info for info in self.find_candidates(self._lib)
                   if info.bus == self._selector.bus
                   and tuple(info.port_path) == tuple(self._selector.port_path)]
        if not matches:
            raise SelectionError(
                'no DJI %04x:%04x at %s; the devices found are: %s'
                % (DJI_VENDOR_ID, DJI_PRODUCT_ID, self._selector.place,
                   _describe(self.find_candidates(self._lib))))
        if len(matches) > 1:
            raise SelectionError(
                '%s matches %d devices; the selector must be unambiguous'
                % (self._selector.place, len(matches)))
        return matches[0]

    # -- opening -----------------------------------------------------------

    def open(self):
        """Select, claim and start the receive pool. Raises on any refusal."""
        if self._opened:
            raise TransportError('transport is already open')
        if self._closed:
            raise TransportError('transport is closed; make a new one')
        if self._selector is not None and not isinstance(self._selector, DeviceSelector):
            raise TypeError('selector must be a DeviceSelector, got %r'
                            % (type(self._selector).__name__,))
        info = self._select()
        handle = self._lib.open(info)
        claimed = []
        try:
            control, data = self._discover_rndis(handle)
            self._probe_kernel_drivers(handle, control, data)
            configuration_before = handle.get_configuration()
            if configuration_before == 0:
                raise TransportError('the device has no active configuration')
            self._claim(handle, control.number, claimed)
            self._claim(handle, data.number, claimed)
            configuration_after = handle.get_configuration()
            if configuration_after != configuration_before:
                raise TransportError(
                    'active configuration changed from %d to %d while claiming'
                    % (configuration_before, configuration_after))
            if data.alternate_setting != 0:
                handle.set_interface_alt_setting(data.number, data.alternate_setting)
                self._note('data interface %d set to altsetting %d'
                           % (data.number, data.alternate_setting))
            self._handle = handle
            self._control_interface = control.number
            self._data_interface = data.number
            self._bulk_in_endpoint = data_bulk_in_endpoint(data)
            self._bulk_out_endpoint = data_bulk_out_endpoint(data)
            self._start_pool()
            self._opened = True
            self._note('opened %s: control interface %d, data interface %d, '
                       'bulk IN 0x%02x, bulk OUT 0x%02x'
                       % (_place(info.bus, tuple(info.port_path)), control.number,
                          data.number, self._bulk_in_endpoint,
                          self._bulk_out_endpoint))
            return self
        except BaseException:
            self._teardown(handle, claimed)
            self._handle = None
            self._control_interface = None
            self._data_interface = None
            self._bulk_in_endpoint = None
            self._bulk_out_endpoint = None
            raise

    def _discover_rndis(self, handle):
        """The one RNDIS control interface and the one RNDIS data interface.

        The recorded Goggles 3 layout is the reference: interface 0 is
        E0/01/03 (MS-RNDIS) with an interrupt IN endpoint and interface 1 is
        0A/00/00 (CDC Data, the standard MS-RNDIS data class) with the bulk
        IN+OUT pair. The bulk pairs of the recorded mass-storage (08/06/50) and
        vendor (FF/43/01) interfaces are not RNDIS and are never matched. Each
        role must match exactly one interface number, on different numbers, or
        the open refuses with a listing of what is present (numbers and classes,
        no strings).
        """
        alternates = handle.active_interfaces()
        controls = []
        data = []
        for alternate in alternates:
            triple = (alternate.interface_class, alternate.interface_subclass,
                      alternate.interface_protocol)
            has_interrupt_in = any(
                e.transfer_type == libusb_native.TRANSFER_TYPE_INTERRUPT and e.is_in
                for e in alternate.endpoints)
            has_bulk_pair = (
                any(e.transfer_type == libusb_native.TRANSFER_TYPE_BULK and e.is_in
                    for e in alternate.endpoints)
                and any(e.transfer_type == libusb_native.TRANSFER_TYPE_BULK
                        and not e.is_in for e in alternate.endpoints))
            if triple == RNDIS_CONTROL_CLASS and has_interrupt_in:
                controls.append(alternate)
            if triple in RNDIS_DATA_CLASSES and has_bulk_pair:
                data.append(alternate)
        control_numbers = sorted({a.number for a in controls})
        data_numbers = sorted({a.number for a in data})
        if len(control_numbers) > 1:
            raise ClaimError(
                'two RNDIS control interfaces (%s); refusing to guess'
                % ', '.join(str(n) for n in control_numbers))
        if len(data_numbers) > 1:
            raise ClaimError(
                'two RNDIS data interfaces (%s); refusing to guess'
                % ', '.join(str(n) for n in data_numbers))
        if not control_numbers or not data_numbers:
            raise ClaimError(
                'the active configuration has no RNDIS interface pair '
                '(control: class %02x/%02x/%02x with an interrupt IN; data: class '
                '%02x/%02x/%02x or %02x/%02x/%02x with a bulk IN+OUT pair); '
                'interfaces present: %s'
                % (RNDIS_CONTROL_CLASS[0], RNDIS_CONTROL_CLASS[1],
                   RNDIS_CONTROL_CLASS[2],
                   RNDIS_DATA_CLASSES[0][0], RNDIS_DATA_CLASSES[0][1],
                   RNDIS_DATA_CLASSES[0][2],
                   RNDIS_DATA_CLASSES[1][0], RNDIS_DATA_CLASSES[1][1],
                   RNDIS_DATA_CLASSES[1][2],
                   ', '.join('%d alt %d class %02x/%02x/%02x eps %s' % (
                       a.number, a.alternate_setting, a.interface_class,
                       a.interface_subclass, a.interface_protocol,
                       ' '.join('0x%02x' % e.address for e in a.endpoints))
                       for a in alternates) or 'none'))
        if control_numbers == data_numbers:
            raise ClaimError(
                'interface %d claims to be both RNDIS control and data; '
                'refusing to guess' % control_numbers[0])
        control = next(a for a in controls if a.number == control_numbers[0])
        data_alternate = next(a for a in data if a.number == data_numbers[0])
        return control, data_alternate

    def _probe_kernel_drivers(self, handle, control, data):
        for number in (control.number, data.number):
            try:
                active = handle.kernel_driver_active(number)
            except LibUsbNotSupported:
                active = False     # macOS/Windows: no kernel claim exists to report
            except LibUsbError as exc:
                raise ClaimError('cannot probe interface %d: %s'
                                 % (number, exc)) from exc
            if active:
                raise ClaimError(
                    'a kernel driver holds interface %d; this transport never '
                    'detaches drivers' % number)

    def _claim(self, handle, number, claimed):
        try:
            handle.claim_interface(number)
        except LibUsbError as exc:
            raise ClaimError(
                'cannot claim interface %d (%s); one program on the goggles\' USB '
                'at a time' % (number, exc)) from exc
        claimed.append(number)

    def _start_pool(self):
        for _ in range(self._receive_pool):
            transfer = self._handle.submit_receive(
                self._bulk_in_endpoint, self._receive_transfer_size, 0, None)
            transfer.on_complete = (
                lambda status, data, t=transfer: self._completed.append((t, status, data)))
            self._transfers.append(transfer)
            try:
                transfer.submit()
            except LibUsbError as exc:
                raise TransportError('cannot start the receive pool: %s' % exc) from exc
            self._bulk_in_submitted += 1

    def _resubmit(self, transfer):
        """Keep the pool full after a normal completion (pump path: never raises)."""
        try:
            transfer.submit()
        except LibUsbError as exc:
            self._fail('bulk-IN resubmit failed: %s' % exc)
            return
        self._bulk_in_submitted += 1

    # -- control channel ---------------------------------------------------

    def send_control(self, message):
        """Send one complete RNDIS message on SEND_ENCAPSULATED_COMMAND."""
        self._require_alive('send a control message')
        if not isinstance(message, bytes):
            raise TypeError('RNDIS message must be bytes')
        if not message:
            raise TransportError('refusing to send an empty control message')
        try:
            sent = self._handle.control_transfer(
                _BM_REQUEST_OUT, _B_REQUEST_SEND_ENCAPSULATED, 0,
                self._control_interface, message, self._control_timeout_ms)
        except LibUsbError as exc:
            self._io_failure(exc, 'control write')
            raise TransportError('control write failed: %s' % exc) from exc
        if sent != len(message):
            raise TransportError('control write sent %d of %d bytes'
                                 % (sent, len(message)))
        self._control_sent += 1

    def receive_control(self):
        """Read one pending RNDIS message, or None when the device has none.

        A stall (LIBUSB_ERROR_PIPE) counts as "no message" and is surfaced in
        ``stats.control_stalls``; every other error fails the transport.
        """
        self._require_alive('read a control message')
        try:
            data = self._handle.control_transfer(
                _BM_REQUEST_IN, _B_REQUEST_GET_ENCAPSULATED, 0,
                self._control_interface, CONTROL_READ_SIZE,
                self._control_timeout_ms)
        except LibUsbError as exc:
            if exc.code == libusb_native.ERROR_PIPE:
                self._control_stalls += 1
                return None
            self._io_failure(exc, 'control read')
            raise TransportError('control read failed: %s' % exc) from exc
        if len(data) == 0:
            self._control_empty += 1
            return None
        if len(data) >= _HEADER.size:
            length = _HEADER.unpack_from(data)[1]
            if _HEADER.size <= length <= len(data):
                self._control_received += 1
                return data[:length]
        self._control_anomalies += 1
        return data

    # -- bulk data ---------------------------------------------------------

    def send_bulk(self, message):
        """Send one complete RNDIS message on the bulk OUT endpoint."""
        self._require_alive('send a bulk message')
        if not isinstance(message, bytes):
            raise TypeError('RNDIS message must be bytes')
        if not message or len(message) > MAX_BULK_OUT_BYTES:
            raise TransportError('refusing a bulk message of %d bytes'
                                 % len(message))
        try:
            sent = self._handle.bulk_write(self._bulk_out_endpoint, message,
                                           self._bulk_out_timeout_ms)
        except LibUsbError as exc:
            self._io_failure(exc, 'bulk write')
            raise TransportError('bulk write failed: %s' % exc) from exc
        if sent != len(message):
            raise TransportError('bulk write sent %d of %d bytes'
                                 % (sent, len(message)))
        self._bulk_out_sent += 1
        self._bulk_bytes_out += sent

    def pump(self, timeout=0.0):
        """Run event handling for up to ``timeout`` seconds, then dispatch.

        Dispatch means: reap completed transfers, resubmit the live ones, frame the
        bytes into whole messages and call ``on_message`` for each. Never raises
        for device conditions: a failure is recorded in :attr:`failure` and the
        next call does nothing. Calling it on a closed or unopened transport is a
        programming error and raises TransportError.
        """
        if not self._opened or self._closed:
            raise TransportError('cannot pump: the transport is %s'
                                 % ('closed' if self._closed else 'not open'))
        if self._failure:
            return
        self._drain()
        try:
            self._lib.events(timeout)
        except LibUsbError as exc:
            self._fail('event handling failed: %s' % exc)
            return
        self._drain()

    def _drain(self):
        while self._completed:
            transfer, status, data = self._completed.pop(0)
            if status == TRANSFER_COMPLETED:
                self._bulk_in_completed += 1
                self._bulk_bytes_in += len(data)
                if self._failure or self._closing:
                    continue
                self._resubmit(transfer)
                self._dispatch(data)
            elif status == TRANSFER_TIMED_OUT:
                self._bulk_in_timeouts += 1
                if not self._failure and not self._closing:
                    self._resubmit(transfer)
            elif status == TRANSFER_CANCELLED:
                self._bulk_in_cancelled += 1
                if not self._failure and not self._closing:
                    self._fail('bulk-IN transfer cancelled outside close')
            else:
                self._fail('bulk IN %s (endpoint 0x%02x)'
                           % (transfer_status_name(status), transfer.endpoint))

    def _dispatch(self, data):
        try:
            frames = rndis_framing.split_messages(
                data, self._pending, max_message_bytes=self.message_limit)
        except rndis_framing.FramingError as exc:
            # A declared length that cannot be trusted destroys the position of
            # every later message. The one narrow exception is a single trailing
            # stray byte at a validated USB transfer boundary (the observed device
            # quirk); everything else keeps the strict fatal contract.
            frames = self._recover_boundary_stray(data)
            if frames is None:
                self._framing_errors += 1
                self._fail('framing error: %s' % exc)
                return
        self._pending = frames.pending
        arrival = self._now()
        for message in frames.messages:
            self._messages += 1
            if self._on_message is not None:
                self._on_message(message, arrival)

    def _recover_boundary_stray(self, data):
        """Narrowest boundary-aware recovery (a finding from physical testing on real hardware).

        The observed device quirk: one complete RNDIS message followed by a single
        extraneous trailing byte at a USB transfer boundary, the next transfer
        beginning at a valid message boundary. (The byte observed was non-zero
        ``0x1d``; this is a device end-of-packet quirk consistent in kind with the
        trailing/padding bytes MS-RNDIS allows and Linux ``rndis_host`` tolerates
        per-transfer, but the exact non-zero byte is not itself specified.)

        Recover ONLY that case, requiring an unambiguous prior complete message and
        a validated new transfer boundary:
          * exactly one pending byte — the previous transfer ended with one trailing
            byte after whole messages. A legitimate fragmented header carried as
            pending would combine with the new transfer into a *valid* header and
            never raise FramingError, so it cannot be mistaken for padding;
          * the new transfer begins with a valid REMOTE_NDIS_PACKET_MSG header; and
          * the new transfer alone frames at least one whole message.
        Then drop the single stray byte (counted, observable) and resync at the new
        transfer boundary. Any other case — ambiguous, truncated, malformed, or a
        mid-stream bad header — returns None so the strict fatal contract holds.
        No generic header scanning; the pure framing function and all receiver
        validation are unchanged.
        """
        if len(self._pending) != 1:
            return None
        if len(data) < rndis_framing.HEADER_SIZE:
            return None
        message_type, length = struct.unpack_from('<2I', data, 0)
        if message_type != 0x00000001:  # REMOTE_NDIS_PACKET_MSG
            return None
        if not (rndis_framing.HEADER_SIZE <= length <= self.message_limit):
            return None
        try:
            frames = rndis_framing.split_messages(
                data, b'', max_message_bytes=self.message_limit)
        except rndis_framing.FramingError:
            return None
        if not frames.messages:
            return None
        self._framing_resyncs += 1
        self._framing_skipped_bytes += 1
        self._pending = b''
        if self._log is not None:
            self._log('framing: dropped 1 trailing stray byte at a transfer boundary')
        return frames

    # -- failure and cleanup ----------------------------------------------

    def _require_alive(self, operation):
        if not self._opened or self._closed:
            raise TransportError('cannot %s: the transport is %s'
                                 % (operation,
                                    'closed' if self._closed else 'not open'))
        if self._failure:
            raise TransportError('cannot %s: %s' % (operation, self._failure))

    def _io_failure(self, exc, what):
        if exc.code == ERROR_NO_DEVICE:
            self._fail('%s: the device disconnected (%s)' % (what, exc))

    def _fail(self, reason):
        if self._failure is None:
            self._failure = reason
            self._note('transport failed: %s' % reason)

    def _note(self, text):
        if self._log is not None:
            self._log(text)

    def close(self):
        """Idempotent: cancel the pool, reap it in a bound, release, close.

        Never frees an in-flight transfer and never closes a handle that still
        has transfers in flight. If the reap bound passes first,
        :attr:`reap_incomplete` is set; the transfers, their interfaces and the
        handle are deliberately left alive to the process exit instead of being
        torn down underneath an outstanding transfer.
        """
        if self._closed:
            return
        if self._handle is not None:
            handle, self._handle = self._handle, None
            self._teardown(handle, [self._control_interface, self._data_interface])
        else:
            self._transfers = []
            self._completed = []
            self._pending = b''
        self._closed = True
        self._note('closed')

    def _teardown(self, handle, claimed):
        """Cancel and reap the pool, release ``claimed`` interfaces, close handle.

        Shared by close() and open()'s failure path. libusb is never asked to
        close a handle that still has transfers in flight (the exact dangerous
        condition the module's "never free an in-flight transfer" rule avoids):
        when the bounded reap cannot quiesce the pool, the in-flight transfers,
        their interfaces and the handle are kept alive on purpose and left to the
        process exit (see :attr:`reap_incomplete`).
        """
        self._closing = True
        try:
            self._cancel_pool()
            self._reap_pool()
            in_flight = any(transfer.in_flight for transfer in self._transfers)
            for transfer in self._transfers:
                if not transfer.in_flight and transfer.state != 'freed':
                    try:
                        transfer.free()
                    except LibUsbError:
                        pass
                    else:
                        self._transfers_freed += 1
            if in_flight:
                self._reaped_incomplete = True
                # Deliberate reference: the transfers, their buffers and the open
                # handle stay alive until the process exits.
                self._keep_alive = (handle, tuple(self._transfers))
                self._note(
                    'cancelled transfers did not report back within %.1f s; their '
                    'handle stays open and the process exit reaps them'
                    % libusb_native.CANCEL_REAP_SECONDS)
                return
            for number in reversed(list(dict.fromkeys(
                    n for n in claimed if n is not None))):
                try:
                    handle.release_interface(number)
                except LibUsbError:
                    self._releases_failed += 1
            handle.close()
        finally:
            self._closing = False
        self._transfers = []
        self._completed = []
        self._pending = b''

    def _cancel_pool(self):
        for transfer in self._transfers:
            if transfer.in_flight:
                try:
                    transfer.cancel()
                except LibUsbError:
                    pass

    def _reap_pool(self):
        """Wait (bounded) for cancelled transfers to report back and reap them."""
        deadline = self._now() + libusb_native.CANCEL_REAP_SECONDS
        while any(transfer.in_flight for transfer in self._transfers):
            if self._now() >= deadline:
                break
            try:
                self._lib.events(0.05)
            except LibUsbError:
                break
            try:
                self._drain()
            except Exception:      # noqa: BLE001 - cleanup must still finish
                break


def data_bulk_in_endpoint(data_alternate):
    """The bulk IN endpoint address of a data-interface alternate setting."""
    return next(e.address for e in data_alternate.endpoints
                if e.transfer_type == libusb_native.TRANSFER_TYPE_BULK and e.is_in)


def data_bulk_out_endpoint(data_alternate):
    """The bulk OUT endpoint address of a data-interface alternate setting."""
    return next(e.address for e in data_alternate.endpoints
                if e.transfer_type == libusb_native.TRANSFER_TYPE_BULK
                and not e.is_in)
