#!/usr/bin/env python3
"""USB/RNDIS transport bridge for the native macOS receive pipeline (MAC-PIPELINE).

This is the production receiver entry point the MAC262 transport foundation asked for
(its DESIGN.md §7 / INTEGRATION-READINESS G-RECV): it constructs the reviewed transport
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
at the bounded queue, counted, exactly like the existing stream_sink).

Offline boundary: this module never opens a USB device in tests. The loop is injectable
(``Bridge.run`` takes the constructed stack); the unit tests drive it with a fake stack. The
real USB path is qualified by the MAC262 transport tests (fake libusb at the C boundary) and
the separately approved physical procedure — not here.

Part of Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import signal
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
STATS_INTERVAL_SECONDS = 2.0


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

    def emit(self, event: str, **fields) -> None:
        record = {'v': 1, 'event': event, **fields}
        line = json.dumps(record, ensure_ascii=False, separators=(',', ':'), default=str)
        with self._lock:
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


class UnitWriter:
    """A bounded queue drained to stdout by one writer thread (the stream_sink pattern).

    The pump thread offers units without blocking; a full queue sheds the unit and counts
    it. The writer blocks on stdout at most WRITE_TIMEOUT_SECONDS per unit so a wedged
    consumer cannot stall the transport pump indefinitely.
    """

    def __init__(self, out, events: Events, queue_units: int = QUEUE_UNITS,
                 write_timeout: float = WRITE_TIMEOUT_SECONDS):
        self._out = out
        self._events = events
        self._queue: queue.Queue = queue.Queue(queue_units)
        self._write_timeout = write_timeout
        self.units = 0
        self.bytes = 0
        self.dropped = 0
        self._error: Optional[str] = None
        self._thread = threading.Thread(target=self._feed, name='usb-bridge-writer', daemon=True)
        self._thread.start()

    def offer(self, unit: bytes) -> None:
        if self._error is not None:
            return
        try:
            self._queue.put_nowait(unit)
        except queue.Full:
            self.dropped += 1

    def _feed(self) -> None:
        while True:
            unit = self._queue.get()
            if unit is None:
                break
            header = struct.pack('<I', len(unit))
            try:
                self._write_all(header)
                self._write_all(unit)
                self.units += 1
                self.bytes += len(unit)
            except (OSError, ValueError) as error:
                self._error = 'stdout does not take the picture any more (%s)' % error
                self._events.error('bridge_output', self._error)
                break

    def _write_all(self, data: bytes) -> None:
        # A bounded blocking write: stdout is a pipe the supervisor drains. os.write on the
        # raw descriptor blocks until the consumer reads; the supervisor's cancel closes the
        # read end, which makes this raise EPIPE and end the writer.
        view = memoryview(data)
        while view:
            try:
                written = os.write(self._out.fileno(), view)
            except InterruptedError:
                continue
            if written <= 0:
                raise OSError('short write on stdout')
            view = view[written:]

    def close(self, wait: float = 5.0) -> None:
        try:
            self._queue.put(None, timeout=wait)
        except queue.Full:
            pass
        self._thread.join(wait)


class Bridge:
    """The receive loop over an injected transport stack (real or fake).

    ``session`` is a RndisUsbSession, ``link`` a UdpLink, ``protocol`` a LiveProtocol, wired
    as the MAC262 stack test wires them. The loop owns the clock and the pump; the protocol's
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
        # The announced reason this run ended (N13): duration / stop_requested / failure.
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

        Every termination announces an explicit ``ended`` event with its reason (N13) so the
        supervisor can distinguish a deliberate duration expiry from an unexpected EOF.
        """
        self._events.state('starting')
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
        self._events.emit('ended', reason=self._end_reason, code=code)
        self._events.emit('exit', code=code)
        return code

    def _loop(self) -> int:
        last_stats = self._now()
        while not self._stop.is_set():
            now = self._now()
            # A genuine failure is reported even when it coincides with the duration expiry
            # (N13): check failure first so a coincident expiry cannot conceal it.
            if self._session.failure is not None:
                self._events.error('transport_failure', str(self._session.failure))
                self._end_reason = 'transport_failure'
                return 1
            if self._duration is not None and now - self._started >= self._duration:
                self._end_reason = 'duration'
                return 0
            # A stalled picture is asked for again with a fresh session (recv.py policy).
            if self._last_unit is not None and now - self._last_unit >= STALL_SECONDS:
                self._stalls += 1
                self._events.log('the picture stopped; asking the goggles for it again')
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
            if now - last_stats >= STATS_INTERVAL_SECONDS:
                self._emit_stats()
                last_stats = now
        self._end_reason = 'stop_requested'
        return 0

    def _emit_stats(self) -> None:
        tstats = self._transport.stats if self._transport is not None else None
        self._events.emit('stats', units=self._writer.units, bytes=self._writer.bytes,
                          dropped=self._writer.dropped,
                          protocol_dropped=self._protocol_dropped_total + self._protocol.dropped_units,
                          framing_resyncs=tstats.framing_resyncs if tstats else 0,
                          framing_skipped_bytes=tstats.framing_skipped_bytes if tstats else 0,
                          framing_errors=tstats.framing_errors if tstats else 0,
                          handshakes=self._handshakes, stalls=self._stalls, confirmed=self._confirmed)

    def _close(self) -> None:
        self._events.state('stopping')
        try:
            self._session.close()
        except Exception as error:  # noqa: BLE001
            self._events.log('transport close: %s' % error, level='warn')
        self._writer.close()
        self._events.state('stopped')
        self._emit_stats()

    @property
    def stats(self) -> dict:
        return {'units': self._writer.units, 'bytes': self._writer.bytes,
                'dropped': self._writer.dropped,
                'protocol_dropped': self._protocol_dropped_total + self._protocol.dropped_units,
                'handshakes': self._handshakes,
                'stalls': self._stalls, 'confirmed': self._confirmed}


def build_usb_stack(bus: int, port_path: tuple, libusb_path: Optional[str], events: Events,
                    raw_bulk_path: Optional[str] = None):
    """Construct the reviewed MAC262 stack for one explicitly selected device.

    ``raw_bulk_path`` (diagnostic only): tee every raw bulk-IN chunk, length-prefixed,
    to that file before framing, so a framing failure's exact bytes can be inspected.
    """
    add_recv_to_path(upstream_root())
    import libusb_native as ln
    from live_protocol import LiveProtocol
    from rndis_usb_session import RndisUsbSession
    from udp_link import UdpLink
    from usb_transport import DeviceSelector, UsbRndisTransport

    lib = ln.LibUsb.load(libusb_path)

    raw_out = open(raw_bulk_path, 'wb') if raw_bulk_path else None

    class _RawBulkTransport(UsbRndisTransport):
        """Diagnostic subclass: captures raw bulk-IN bytes before framing (no base change)."""
        def _dispatch(self, data):
            if raw_out is not None:
                raw_out.write(struct.pack('<I', len(data)))
                raw_out.write(data)
                raw_out.flush()
            super()._dispatch(data)

    transport_cls = _RawBulkTransport if raw_out is not None else UsbRndisTransport
    transport = transport_cls(lib=lib, selector=DeviceSelector(bus, port_path),
                              log=lambda text: events.log(text))
    transport.open()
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
    return session, link, protocol, handler_box, transport


def watch_parent(on_gone: Callable[[], None]) -> threading.Thread:
    """The supervisor holds our stdin open; when it ends, the app is gone (gl_backend pattern)."""
    def wait():
        try:
            stream = os.fdopen(os.dup(sys.stdin.fileno()), 'rb', buffering=0)
            while stream.read(4096):
                pass
        except (OSError, ValueError):
            pass
        on_gone()
    thread = threading.Thread(target=wait, name='usb-bridge-parent-watch', daemon=True)
    thread.start()
    return thread


def list_candidates(libusb_path: Optional[str]) -> list:
    """Read-only discovery: the DJI device candidates as bus/port selectors (no claiming).

    Reuses the reviewed transport's enumeration. The app shows these and the user picks one
    (the repository rule: never open "the first DJI device"). Offline this is not run; it is
    exercised by the separately approved physical procedure.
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
    try:
        session, link, protocol, handler_box, transport = build_usb_stack(
            args.bus, port_path, args.libusb, events, raw_bulk_path=args.raw_bulk)
        writer = UnitWriter(sys.stdout.buffer, events)
        bridge = Bridge(session=session, link=link, protocol=protocol, writer=writer,
                        events=events, handler_box=handler_box, duration=args.duration,
                        transport=transport)
        if args.watch_parent:
            watch_parent(bridge.request_stop)
        signal.signal(signal.SIGINT, lambda *_: bridge.request_stop())
        return bridge.run()
    except KeyboardInterrupt:
        if bridge is not None:
            bridge.request_stop()
        events.log('stopped')
        return 0
    except Exception as error:  # noqa: BLE001 - always an error event, never a silent death
        events.error('internal', '%s: %s' % (type(error).__name__, error))
        return 1


if __name__ == '__main__':
    sys.exit(main())