#!/usr/bin/env python3
"""USB/RNDIS transport bridge for the native macOS receive pipeline.

This is the production receiver entry point for the USB transport:
it constructs the transport
stack, runs the single-threaded pump loop, feeds the existing LiveProtocol, and writes the
reassembled H.264 Annex-B video units to stdout as length-prefixed binary frames. The Swift
receive pipeline (GogglesLinkReceive) supervises this process and reads those frames.

    gl_usb_bridge.py --bus N --port-path P[,P...] [--libusb PATH] [--duration S] [--watch-parent]

Channel contract (kept separate so binary video never mixes with text events):
  * stdout: binary frames, each ``[4-byte little-endian uint32 length][length bytes of one
    H.264 Annex-B video unit]``. Nothing else is ever written to stdout.
  * stderr: JSON-line events (``state``, ``log``, ``stats``, ``error``, ``exit``), the same
    shape the macOS backend uses (gl_events.py), so the supervisor parses one protocol.
  * stdin: the parent-watch pipe. The supervisor holds it open and never writes; when it
    closes (the app/pipeline is gone) the bridge does its checked stop, like gl_backend.

Stop: SIGINT = checked stop (best-effort RNDIS HALT, then close the transport). The transport
objects are single-threaded and live only on the pump thread; a bounded writer thread drains
the unit queue to stdout so a slow consumer never blocks the pump (backpressure sheds units
at the bounded queue, counted, exactly like the existing stream_sink). The writer's stdout
descriptor is non-blocking, so its advertised write bound is actually enforced: a unit that
cannot be written within WRITE_TIMEOUT_SECONDS is shed and counted (`write_timeouts`), and a
write that times out in the middle of a unit ends the writer (a half-written unit would
corrupt every later frame). If the descriptor cannot be made non-blocking the bound is
reported as unenforced instead of being claimed.

Supported output contract: stdout must be a pipe or a socket (the supervisor's pipe is the
design basis) that accepts O_NONBLOCK. A regular file or a terminal is refused: on Darwin
fcntl(O_NONBLOCK) succeeds on a regular file without bounding its writes, so accepting the
flag is not evidence that the write bound holds. `main()` checks this contract BEFORE the USB
stack is built, so a refused output never opens the device, claims an interface or submits
a transfer.

Resource ownership: this module owns the parent-watch stdin duplicate, the diagnostic raw
bulk file and the libusb context it opens; all three are closed on every exit path
(`watch_parent` in the thread's `finally`, the raw-bulk transport in `close()`, the context
in `main()`'s `finally`).

Offline boundary: this module never opens a USB device in tests. The loop is injectable
(``Bridge.run`` takes the constructed stack); the unit tests drive it with a fake stack. The
real USB path is qualified by the transport tests (fake libusb at the C boundary) and
a separate physical-hardware procedure — not here.

Part of Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import queue
import select
import signal
import stat
import struct
import sys
import threading
import time
from pathlib import Path
from typing import Callable, Optional

HERE = Path(__file__).resolve().parent

#: With no video unit for this long the stream counts as stopped and is asked for again
#: (the existing receiver's STALL_SECONDS, recv.py).
STALL_SECONDS = 3.0
#: Handshake retry cadence while the goggles have not confirmed (recv.py).
HANDSHAKE_RETRY_SECONDS = 1.0
#: Units waiting for stdout before new ones are shed (about two seconds at 60 pictures/s).
QUEUE_UNITS = 120
#: How long the writer thread may block on a full stdout pipe before the unit is shed.
WRITE_TIMEOUT_SECONDS = 2.0
#: Give up if the RNDIS session never reaches READY.
READY_TIMEOUT_SECONDS = 15.0
#: Cadence of periodic stats events while streaming (loss observability between start and close).
#: A nominal cadence only: it is not a delivery or attribution bound.
STATS_INTERVAL_SECONDS = 2.0
#: A loss counter that changed is reported at the next loop turn, but not more often than this,
#: so a burst of loss cannot flood the event channel. Precision only: attribution is by the
#: stream watermarks each report carries, never by when it arrives.
LOSS_REPORT_MIN_INTERVAL_SECONDS = 0.1
#: A stats event at least every this many written units as well, so the watermarks advance
#: with the stream itself rather than with the clock: the supervisor's evidence for a
#: recording's end then arrives within a bounded number of units of it (the LiveView
#: reassembly window, `LiveProtocol._MAX_UNITS`), whatever the timer cadence.
STATS_UNITS = 32


def upstream_root() -> Path:
    return Path(os.environ.get('GL_UPSTREAM') or HERE.parent.parent).resolve()


def add_recv_to_path(root: Path) -> None:
    folder = root / 'tools' / 'goggles-recv'
    if not folder.is_dir():
        raise FileNotFoundError('transport sources not found: %s' % folder)
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))


class Events:
    """JSON-line events on stderr. Never raises because the listener is gone."""

    def __init__(self, stream=None):
        self._stream = stream if stream is not None else sys.stderr
        self._lock = threading.Lock()
        self._gone = False
        #: True once a terminal ``ended`` event was emitted (whether or not it was delivered).
        self.announced_end = False

    def emit(self, event: str, **fields) -> None:
        record = {'v': 1, 'event': event, **fields}
        line = json.dumps(record, ensure_ascii=False, separators=(',', ':'), default=str)
        with self._lock:
            if event == 'ended':
                self.announced_end = True
            if self._gone:
                return
            try:
                self._stream.write(line + '\n')
                self._stream.flush()
            except (OSError, ValueError):
                self._gone = True

    def state(self, state: str, detail: Optional[str] = None) -> None:
        self.emit('state', state=state, detail=detail)

    def log(self, text: str, level: str = 'info') -> None:
        self.emit('log', level=level, text=str(text))

    def error(self, code: str, text: str) -> None:
        self.emit('error', code=code, text=str(text))


class RawBulkTee:
    """A diagnostic, length-prefixed tee of raw bulk-IN chunks (create-only file).

    Owned by whoever constructs it: `close()` is idempotent and every path that builds one
    closes it (the transport that writes it closes it on its own `close()`, and a failed
    stack build closes it before re-raising). Testable without libusb.
    """

    def __init__(self, path):
        self._file = open(path, 'wb')

    def write(self, data: bytes) -> None:
        if self._file.closed:
            return
        self._file.write(struct.pack('<I', len(data)))
        self._file.write(data)
        self._file.flush()

    def close(self) -> None:
        if not self._file.closed:
            self._file.close()


def output_contract_refusal(out) -> Optional[str]:
    """Why ``out`` cannot carry the bounded frame stream, or None when it can.

    The supported contract is a pipe or a socket that accepts O_NONBLOCK (select(2) then
    bounds every write). Anything else is refused with a reason: a missing descriptor, a
    regular file or a terminal (O_NONBLOCK does not bound their writes), or a descriptor
    that refuses the flag. A refusal never touches the descriptor's flags.
    """
    try:
        fd = out.fileno()
        mode = os.fstat(fd).st_mode
    except (AttributeError, OSError, ValueError) as error:
        return 'stdout has no usable descriptor (%s)' % error
    if not (stat.S_ISFIFO(mode) or stat.S_ISSOCK(mode)):
        return ('stdout is not a pipe or socket: the write bound cannot be enforced on this '
                'descriptor; refusing to stream with an unenforceable write deadline')
    try:
        flags = fcntl.fcntl(fd, fcntl.F_GETFL)
        fcntl.fcntl(fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)
    except (OSError, ValueError) as error:
        return ('stdout cannot be made non-blocking (%s): the write bound is not enforced on '
                'this descriptor; refusing to stream with an unenforceable write deadline' % error)
    return None


class UnitWriteTimeout(OSError):
    """The writer's stdout stayed full for the whole write bound.

    ``partial`` separates the two cases that need different handling: a unit with nothing
    written can be shed and counted (the stream's framing is intact), while a unit that was
    only partly written cannot be completed without corrupting every later frame, so the
    writer ends with an error.
    """

    def __init__(self, partial: bool):
        super().__init__('stdout did not take the picture within the write bound')
        self.partial = partial


class UnitWriter:
    """A bounded queue drained to stdout by one writer thread (the stream_sink pattern).

    The pump thread offers units without blocking; a full queue sheds the unit and counts
    it. The writer bounds each unit's write to WRITE_TIMEOUT_SECONDS by making stdout
    non-blocking and waiting in select(2), so a wedged consumer cannot hold the writer
    thread (or the process) indefinitely. A shed unit is counted twice on purpose: in
    `dropped` (the writer-refused class, like a full queue) and in `write_timeouts` (why).
    """

    def __init__(self, out, events: Events, queue_units: int = QUEUE_UNITS,
                 write_timeout: float = WRITE_TIMEOUT_SECONDS):
        self._out = out
        self._events = events
        self._queue: queue.Queue = queue.Queue(queue_units)
        self._write_timeout = write_timeout
        self.units = 0
        #: Units accepted into the queue. Every accepted unit is later written, shed on a
        #: write timeout, or dropped at close, so `accepted` bounds the stream position of
        #: anything already handed to the writer. Changed only by the offering (loop) thread.
        self.accepted = 0
        self.bytes = 0
        self.dropped = 0
        self.write_timeouts = 0
        self.dropped_at_close = 0
        #: Units offered after a terminal output error: refused, and counted (they were
        #: produced by the transport and will never reach the supervisor).
        self.refused_after_error = 0
        self._closed = False
        # The write bound must hold on every path. When the descriptor is outside the
        # supported contract (not a pipe/socket, or it refuses O_NONBLOCK), a write could
        # hold the writer thread (and the process) for ever, so the writer fails closed: it
        # refuses all work, and the run reports it and ends before the transport is touched.
        refusal = output_contract_refusal(out)
        self.write_bound_enforced = refusal is None
        self._error: Optional[str] = refusal
        self._thread = threading.Thread(target=self._feed, name='usb-bridge-writer', daemon=True)
        self._thread.start()

    def offer(self, unit: bytes) -> None:
        if self._error is not None:
            # A terminal output error already ended the writer: this unit will never be
            # written, so it is a counted loss, never a silent one.
            self.refused_after_error += 1
            return
        try:
            self._queue.put_nowait(unit)
            self.accepted += 1
        except queue.Full:
            self.dropped += 1

    @property
    def failed(self) -> bool:
        """True once stdout failed terminally: the frame stream can no longer be trusted."""
        return self._error is not None

    @property
    def error(self) -> Optional[str]:
        return self._error

    def _feed(self) -> None:
        # A writer that failed closed at construction writes nothing: every offer is counted
        # as refused_after_error and the run ends as a failure.
        if self._error is not None:
            return
        while True:
            unit = self._queue.get()
            if unit is None:
                break
            header = struct.pack('<I', len(unit))
            # The header and the payload are two writes, but only the header can be shed: once a
            # length is on the wire the frame must be completed, or every later frame is read at
            # the wrong offset.
            try:
                self._write_all(header)
            except UnitWriteTimeout as timeout:
                self.write_timeouts += 1
                if timeout.partial:
                    self._error = 'stdout stopped taking the picture in the middle of a frame header'
                    self._events.error('bridge_output', self._error)
                    break
                self.dropped += 1
                continue
            except (OSError, ValueError) as error:
                self._error = 'stdout does not take the picture any more (%s)' % error
                self._events.error('bridge_output', self._error)
                break
            try:
                self._write_all(unit)
            except UnitWriteTimeout:
                self.write_timeouts += 1
                self._error = 'stdout stopped taking the picture in the middle of a unit'
                self._events.error('bridge_output', self._error)
                break
            except (OSError, ValueError) as error:
                self._error = 'stdout does not take the picture any more (%s)' % error
                self._events.error('bridge_output', self._error)
                break
            self.units += 1
            self.bytes += len(unit)

    def _write_all(self, data: bytes) -> None:
        """Write one unit within the write bound, or raise.

        stdout is a pipe the supervisor drains. Making it non-blocking lets the bound be
        real: a blocking os.write is not bounded by anything the writer can control. A write
        that times out with nothing written sheds the unit (framing intact, counted); one
        that times out after a partial write raises with ``partial`` set, because the frame
        stream can no longer be valid.
        """
        fd = self._out.fileno()
        view = memoryview(data)
        written_total = 0
        deadline: Optional[float] = None
        while view:
            try:
                written = os.write(fd, view)
            except InterruptedError:
                continue
            except BlockingIOError:
                written = 0
            if written > 0:
                view = view[written:]
                written_total += written
                continue
            if written < 0:
                raise OSError('short write on stdout')
            if deadline is None:
                deadline = time.monotonic() + self._write_timeout
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise UnitWriteTimeout(partial=written_total > 0)
            try:
                select.select([], [fd], [], remaining)
            except InterruptedError:
                continue

    def close(self, wait: float = 5.0) -> None:
        """Ask the writer to finish, bounded, and account whatever it never took.

        A queue the writer never drained is not silently forgotten: the units left in it are
        counted in ``dropped_at_close`` (they were never written to stdout). Idempotent.
        """
        if self._closed:
            return
        self._closed = True
        deadline = time.monotonic() + wait
        sentinel = False
        try:
            self._queue.put(None, timeout=max(0.0, deadline - time.monotonic()))
            sentinel = True
        except queue.Full:
            pass
        self._thread.join(max(0.0, deadline - time.monotonic()))
        if self._thread.is_alive():
            self._error = self._error or 'the writer thread did not finish within the close bound'
        remaining = self._queue.qsize() - (1 if sentinel else 0)
        if remaining > 0:
            self.dropped_at_close += remaining
            self.dropped += remaining

    def stats(self) -> dict:
        return {'units': self.units, 'bytes': self.bytes, 'dropped': self.dropped,
                'write_timeouts': self.write_timeouts,
                'dropped_at_close': self.dropped_at_close,
                'refused_after_error': self.refused_after_error,
                'write_bound_enforced': self.write_bound_enforced,
                'error': self._error}


class Bridge:
    """The receive loop over an injected transport stack (real or fake).

    ``session`` is a RndisUsbSession, ``link`` a UdpLink, ``protocol`` a LiveProtocol, wired
    as the stack test wires them. The loop owns the clock and the pump; the protocol's
    datagram callback queues video units and sends acknowledgements.
    """

    def __init__(self, *, session, link, protocol, writer: UnitWriter, events: Events,
                 handler_box: list, duration: Optional[float] = None,
                 now: Callable[[], float] = time.monotonic,
                 ready_timeout: float = READY_TIMEOUT_SECONDS, transport=None):
        self._session = session
        self._link = link
        self._protocol = protocol
        self._writer = writer
        self._events = events
        self._duration = duration
        self._now = now
        self._ready_timeout = ready_timeout
        # Optional transport for framing-counter observability (None with a fake stack).
        self._transport = transport
        self._stop = threading.Event()
        self._confirmed = False
        self._last_handshake: Optional[float] = None
        self._last_unit: Optional[float] = None
        self._started = now()
        self._failures: list = []
        self._handshakes = 0
        self._stalls = 0
        # Cumulative LiveProtocol reassembly loss across stall re-subscriptions (a fresh
        # protocol resets dropped_units, so the prior count is folded in here).
        self._protocol_dropped_total = 0
        # The announced reason this run ended: duration / stop_requested / failure.
        self._end_reason = 'stop_requested'
        # Wire the protocol callback through the link's construction-time handler box:
        # queue video, ack, note confirmation. No private attribute is touched.
        handler_box[0] = self._on_datagram

    def _on_datagram(self, datagram) -> None:
        result = self._protocol.accept(datagram.payload)
        if result.confirmed and not self._confirmed:
            self._confirmed = True
            self._events.state('streaming', 'LiveView session confirmed by the goggles')
        if result.acknowledgement is not None:
            self._link.send_datagram(result.acknowledgement)
        if result.video is not None:
            self._last_unit = self._now()
            self._writer.offer(result.video)

    def request_stop(self) -> None:
        self._stop.set()

    def _send_handshake(self) -> None:
        self._link.send_datagram(self._protocol.create_handshake())
        self._handshakes += 1
        self._last_handshake = self._now()

    def run(self) -> int:
        """Run to duration, stop, failure or EOF. Returns the process exit code.

        Every termination announces an explicit ``ended`` event with its reason so the
        supervisor can distinguish a deliberate duration expiry from an unexpected EOF.
        """
        self._events.state('starting')
        if self._writer.failed:
            # Fail closed before the session is started (defence in depth: `main()` has
            # already refused an unsupported output before the stack was built).
            self._end_reason = 'failure'
            return refuse_output(self._writer, self._events, announce_start=False)
        try:
            self._session.start()
        except Exception as error:  # noqa: BLE001 - the supervisor must get an error event
            self._events.error('transport_start', str(error))
            self._events.emit('ended', reason='transport_start', code=1)
            self._events.emit('exit', code=1)
            return 1
        # Reach READY (INITIALIZE complete, packet filter set).
        ready_deadline = self._now() + self._ready_timeout
        while not self._session.is_ready:
            if self._stop.is_set() or self._now() >= ready_deadline:
                reason = 'stop_requested' if self._stop.is_set() else 'ready_timeout'
                self._events.error('transport_ready', 'the RNDIS session never became ready')
                self._close()
                self._events.emit('ended', reason=reason, code=1)
                self._events.emit('exit', code=1)
                return 1
            if self._session.failure is not None:
                self._events.error('transport_failure', str(self._session.failure))
                self._close()
                self._events.emit('ended', reason='transport_failure', code=1)
                self._events.emit('exit', code=1)
                return 1
            self._session.pump()
        self._events.state('waiting_video', 'RNDIS ready; asking the goggles for the liveview')
        self._events.log('negotiated: %s' % (self._session.negotiated,))
        self._send_handshake()
        code = self._loop()
        self._close()
        # A terminal stdout failure can also surface while the checked stop drains the last
        # units (`_close`). It still ends the run as a failure: the supervisor must never read
        # a truncated frame stream as a deliberate completion.
        if self._writer.failed and self._end_reason != 'transport_failure':
            code = 1
            self._end_reason = 'failure'
        self._events.emit('ended', reason=self._end_reason, code=code)
        self._events.emit('exit', code=code)
        return code

    def _loss_signature(self) -> tuple:
        tstats = self._transport.stats if self._transport is not None else None
        w = self._writer
        return (w.dropped, w.refused_after_error,
                self._protocol_dropped_total + self._protocol.dropped_units,
                tstats.framing_skipped_bytes if tstats else 0,
                tstats.framing_errors if tstats else 0, self._stalls)

    def _loop(self) -> int:
        last_stats = self._now()
        reported_loss = self._loss_signature()
        reported_units = 0
        while not self._stop.is_set():
            now = self._now()
            # A genuine failure is reported even when it coincides with the duration expiry:
            # check failure first so a coincident expiry cannot conceal it.
            if self._session.failure is not None:
                self._events.error('transport_failure', str(self._session.failure))
                self._end_reason = 'transport_failure'
                return 1
            # A terminal stdout failure means the supervisor can no longer receive whole
            # frames: the run must end as a failure (never as a duration/stop completion), or
            # the supervisor would treat a truncated stream as a complete one. Checked before
            # the duration and the stop, for the same reason as a transport failure.
            if self._writer.failed:
                self._end_reason = 'failure'
                return 1
            if self._duration is not None and now - self._started >= self._duration:
                self._end_reason = 'duration'
                return 0
            # A stalled picture is asked for again with a fresh session (recv.py policy).
            if self._last_unit is not None and now - self._last_unit >= STALL_SECONDS:
                self._stalls += 1
                self._events.log('the picture stopped; asking the goggles for it again')
                # Units the old session can no longer complete are counted, not forgotten.
                self._protocol.abandon_unfinished()
                self._protocol_dropped_total += self._protocol.dropped_units
                self._protocol = type(self._protocol)()
                self._confirmed = False
                self._last_unit = None
                self._last_handshake = None
                self._events.state('waiting_video', 're-subscribing after a stall')
            if not self._confirmed and (self._last_handshake is None
                                        or now - self._last_handshake >= HANDSHAKE_RETRY_SECONDS):
                self._send_handshake()
            self._session.pump()
            loss = self._loss_signature()
            if (now - last_stats >= STATS_INTERVAL_SECONDS
                    or self._writer.units - reported_units >= STATS_UNITS
                    or (loss != reported_loss and now - last_stats >= LOSS_REPORT_MIN_INTERVAL_SECONDS)):
                reported_units = self._emit_stats()
                reported_loss = loss
                last_stats = now
        self._end_reason = 'stop_requested'
        return 0

    def _emit_stats(self) -> int:
        tstats = self._transport.stats if self._transport is not None else None
        w = self._writer
        # Watermarks first: `accepted` is constant while this (the offering) thread emits, and
        # `units` read before the counters can only understate the written position, so a loss
        # counted in this report always lies inside the interval the supervisor derives.
        accepted = w.accepted
        units = w.units
        self._events.emit('stats', units=units, accepted=accepted, bytes=w.bytes,
                          dropped=w.dropped,
                          write_timeouts=w.write_timeouts,
                          dropped_at_close=w.dropped_at_close,
                          refused_after_error=w.refused_after_error,
                          write_bound_enforced=w.write_bound_enforced,
                          output_failed=w.failed,
                          protocol_dropped=self._protocol_dropped_total + self._protocol.dropped_units,
                          framing_resyncs=tstats.framing_resyncs if tstats else 0,
                          framing_skipped_bytes=tstats.framing_skipped_bytes if tstats else 0,
                          framing_errors=tstats.framing_errors if tstats else 0,
                          handshakes=self._handshakes, stalls=self._stalls, confirmed=self._confirmed)
        return units

    def _close(self) -> None:
        self._events.state('stopping')
        try:
            self._session.close()
        except Exception as error:  # noqa: BLE001
            self._events.log('transport close: %s' % error, level='warn')
        # No datagram arrives after the close: a unit still missing parts behind a completed one
        # is lost, and the final statistics must count it (they are the supervisor's last word).
        self._protocol.abandon_unfinished()
        # Join the writer before the terminal events so the last stats event and `ended`
        # describe a stream that has actually finished, not one still being drained.
        self._writer.close()
        self._events.state('stopped')
        self._emit_stats()

    @property
    def stats(self) -> dict:
        w = self._writer
        return {'units': w.units, 'bytes': w.bytes, 'dropped': w.dropped,
                'write_timeouts': w.write_timeouts, 'dropped_at_close': w.dropped_at_close,
                'refused_after_error': w.refused_after_error,
                'protocol_dropped': self._protocol_dropped_total + self._protocol.dropped_units,
                'handshakes': self._handshakes,
                'stalls': self._stalls, 'confirmed': self._confirmed}


def refuse_output(writer: UnitWriter, events: Events, announce_start: bool = True) -> int:
    """End a run whose output is outside the contract: error, stats, ended, exit — in the
    same shape as every other terminal path, so the supervisor classifies it as a failure."""
    if announce_start:
        events.state('starting')
    events.error('bridge_output', writer.error)
    writer.close()
    events.emit('stats', units=writer.units, bytes=writer.bytes, dropped=writer.dropped,
                write_timeouts=writer.write_timeouts, dropped_at_close=writer.dropped_at_close,
                refused_after_error=writer.refused_after_error,
                write_bound_enforced=writer.write_bound_enforced, output_failed=writer.failed,
                protocol_dropped=0, framing_resyncs=0, framing_skipped_bytes=0,
                framing_errors=0, handshakes=0, stalls=0, confirmed=False)
    events.emit('ended', reason='failure', code=1)
    events.emit('exit', code=1)
    return 1


def build_usb_stack(bus: int, port_path: tuple, libusb_path: Optional[str], events: Events,
                    raw_bulk_path: Optional[str] = None):
    """Construct the transport stack for one explicitly selected device.

    ``raw_bulk_path`` (diagnostic only): tee every raw bulk-IN chunk, length-prefixed,
    to that file before framing, so a framing failure's exact bytes can be inspected.

    Returns ``(session, link, protocol, handler_box, transport, lib)``. The libusb context
    is opened here and closed by the caller: it is process-wide state and must not be
    leaked, and closing it while a device handle is still open is refused by libusb.
    """
    add_recv_to_path(upstream_root())
    import libusb_native as ln
    from live_protocol import LiveProtocol
    from rndis_usb_session import RndisUsbSession
    from udp_link import UdpLink
    from usb_transport import DeviceSelector, UsbRndisTransport

    lib = ln.LibUsb.load(libusb_path)

    tee = RawBulkTee(raw_bulk_path) if raw_bulk_path else None

    class _RawBulkTransport(UsbRndisTransport):
        """Diagnostic subclass: captures raw bulk-IN bytes before framing (no base change)."""

        def _dispatch(self, data):
            if tee is not None:
                tee.write(data)
            super()._dispatch(data)

        def close(self):
            # The tee file belongs to the transport that writes it, so it is closed exactly
            # once, on every way out of the run (checked stop, failure, or a failed open).
            try:
                super().close()
            finally:
                if tee is not None:
                    tee.close()

    transport_cls = _RawBulkTransport if tee is not None else UsbRndisTransport
    try:
        transport = transport_cls(lib=lib, selector=DeviceSelector(bus, port_path),
                                  log=lambda text: events.log(text))
        transport.open()
    except BaseException:
        # Partial startup owns what it opened: close the diagnostic tee and the context.
        if tee is not None:
            tee.close()
        try:
            lib.close()
        except Exception:  # noqa: BLE001 - a busy context is reported, never masked
            pass
        raise
    protocol = LiveProtocol()
    holder: dict = {}
    handler_box: list = [lambda datagram: None]

    def to_link(frame, arrival):
        holder['link'].handle_frame(frame, arrival)

    session = RndisUsbSession(transport=transport, on_frame=to_link,
                              on_event=lambda name, detail: events.log('%s: %s' % (name, detail)),
                              # The run/loop failure check emits transport_failure exactly once;
                              # this callback only records (no duplicate error event).
                              on_failure=lambda reason: events.log('driver failure: %s' % reason),
                              log=lambda text: events.log(text))
    link = UdpLink(transmit=lambda frame: session.send_frame(frame),
                   on_datagram=lambda datagram: handler_box[0](datagram),
                   log=lambda text: events.log(text))
    holder['link'] = link
    return session, link, protocol, handler_box, transport, lib


def close_stack(session, lib, events: Optional[Events] = None) -> None:
    """Release a stack built by `build_usb_stack`: the session closes the transport (and with
    it the device handle); the libusb context is released last. Best effort and idempotent —
    a context that still has a handle open on purpose (an unreaped transfer) is reported,
    never forced."""
    try:
        session.close()
    except Exception as error:  # noqa: BLE001
        if events is not None:
            events.log('transport close: %s' % error, level='warn')
    try:
        lib.close()
    except Exception as error:  # noqa: BLE001
        if events is not None:
            events.log('libusb context not released: %s' % error, level='warn')


def watch_parent(on_gone: Callable[[], None]) -> threading.Thread:
    """The supervisor holds our stdin open; when it ends, the app is gone (gl_backend pattern).

    The duplicate is a file object this module owns: the thread that reads it also closes it,
    on every exit path, so no descriptor outlives the watch.
    """
    def wait():
        stream = None
        try:
            stream = os.fdopen(os.dup(sys.stdin.fileno()), 'rb', buffering=0)
            while stream.read(4096):
                pass
        except (OSError, ValueError):
            pass
        finally:
            if stream is not None:
                try:
                    stream.close()
                except (OSError, ValueError):
                    pass
        on_gone()
    thread = threading.Thread(target=wait, name='usb-bridge-parent-watch', daemon=True)
    thread.start()
    return thread


def list_candidates(libusb_path: Optional[str]) -> list:
    """Read-only discovery: the DJI device candidates as bus/port selectors (no claiming).

    Reuses the transport's enumeration. The app shows these and the user picks one
    (the repository rule: never open "the first DJI device"). Offline this is not run; it is
    exercised by a separate physical-hardware procedure.
    """
    add_recv_to_path(upstream_root())
    import libusb_native as ln
    from usb_transport import UsbRndisTransport
    lib = ln.LibUsb.load(libusb_path)
    try:
        return [{'bus': sel.bus, 'port_path': list(sel.port_path)}
                for sel in UsbRndisTransport.find_candidates(lib)]
    finally:
        lib.close()


def parse_cli(argv):
    p = argparse.ArgumentParser(prog='gl_usb_bridge', description=__doc__.split('\n')[0])
    p.add_argument('--bus', type=int, help='USB bus number of the selected device')
    p.add_argument('--port-path', help='comma-separated USB port path, e.g. 1,2')
    p.add_argument('--libusb', default=None, help='full path of libusb-1.0.dylib')
    p.add_argument('--duration', type=float, default=None, help='stop after this many seconds')
    p.add_argument('--watch-parent', action='store_true', help='stop cleanly when stdin ends')
    p.add_argument('--list', action='store_true', help='read-only: print device candidates as JSON and exit')
    p.add_argument('--raw-bulk', default=None, metavar='PATH',
                   help='diagnostic: tee raw bulk-IN chunks (length-prefixed) to PATH before framing')
    return p.parse_args(argv)


def main(argv=None) -> int:
    args = parse_cli(sys.argv[1:] if argv is None else argv)
    events = Events()
    if args.list:
        try:
            json.dump(list_candidates(args.libusb), sys.stdout)
            sys.stdout.write('\n')
            return 0
        except Exception as error:  # noqa: BLE001
            events.error('discovery', '%s: %s' % (type(error).__name__, error))
            return 1
    if args.bus is None or args.port_path is None:
        events.error('bad_options', '--bus and --port-path are required (or --list)')
        return 1
    signal.signal(signal.SIGINT, signal.default_int_handler)
    port_path = tuple(int(part) for part in args.port_path.split(',') if part != '')
    bridge: Optional[Bridge] = None
    stack = None
    writer: Optional[UnitWriter] = None
    try:
        # The output contract is checked FIRST: a stdout that cannot carry the bounded frame
        # stream is refused before the USB stack is built, so the device is never opened,
        # no interface is claimed and no transfer is submitted.
        writer = UnitWriter(getattr(sys.stdout, 'buffer', sys.stdout), events)
        if writer.failed:
            return refuse_output(writer, events)
        session, link, protocol, handler_box, transport, lib = build_usb_stack(
            args.bus, port_path, args.libusb, events, raw_bulk_path=args.raw_bulk)
        stack = (session, lib)
        bridge = Bridge(session=session, link=link, protocol=protocol, writer=writer,
                        events=events, handler_box=handler_box, duration=args.duration,
                        transport=transport)
        if args.watch_parent:
            watch_parent(bridge.request_stop)
        signal.signal(signal.SIGINT, lambda *_: bridge.request_stop())
        return bridge.run()
    except KeyboardInterrupt:
        # A SIGINT before the run installed its own stop handler (e.g. during the stack build):
        # the requested stop is honoured, and announced like every other terminal path, so the
        # supervisor can tell a requested stop from an unexplained exit.
        if bridge is not None:
            bridge.request_stop()
        events.log('stopped')
        if not events.announced_end:
            events.emit('ended', reason='stop_requested', code=0)
            events.emit('exit', code=0)
        return 0
    except Exception as error:  # noqa: BLE001 - always an error event, never a silent death
        events.error('internal', '%s: %s' % (type(error).__name__, error))
        return 1
    finally:
        # The stack's descriptors and the libusb context are released on every path,
        # including a failed build and an unexpected exception.
        if stack is not None:
            close_stack(stack[0], stack[1], events)
        # The writer thread is joined on every path (idempotent after a normal run).
        if writer is not None:
            writer.close()


if __name__ == '__main__':
    sys.exit(main())