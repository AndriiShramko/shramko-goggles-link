"""Offline tests for the USB/RNDIS transport bridge.

Part of Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.

The bridge's USB path is qualified by the transport tests (fake libusb at the
C boundary) and a separate physical-hardware procedure. These tests drive the bridge
LOOP and FRAMING with a fake session/link and the real LiveProtocol — no hardware, no
libusb, no network. They pin: length-prefixed unit framing on stdout, JSON events on
stderr, the bounded writer's backpressure shedding, the checked stop, and stall
re-subscription.
"""
import io
import json
import os
import struct
import sys
import threading
import time
import unittest
import fcntl
import gc
import warnings
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
for sub in (HERE.parent.parent.parent / 'tools' / 'goggles-recv',):
    if str(sub) not in sys.path:
        sys.path.insert(0, str(sub))

import gl_usb_bridge as bridge  # noqa: E402
from live_protocol import LiveProtocol  # noqa: E402


class FakeSession:
    """A RndisUsbSession stand-in: ready on start, pump drains queued datagrams."""

    def __init__(self, handler_box, datagrams=None, ready=True):
        self._handler_box = handler_box
        self._datagrams = list(datagrams or [])
        self._ready = ready
        self.failure = None
        self.negotiated = {'device_max_transfer_size': 1580}
        self.started = False
        self.closed = False
        self.pumps = 0

    def start(self):
        self.started = True

    @property
    def is_ready(self):
        return self._ready

    def pump(self, timeout=0.05):
        self.pumps += 1
        while self._datagrams:
            datagram = self._datagrams.pop(0)
            self._handler_box[0](datagram)

    def close(self):
        self.closed = True


class FakeLink:
    def __init__(self):
        self.sent = []

    def send_datagram(self, payload):
        self.sent.append(payload)
        return True


class Datagram:
    def __init__(self, payload, arrival=0.0):
        self.payload = payload
        self.arrival = arrival


def video_packets(session_id, unit_bytes, parts=2):
    """Split one unit into LiveProtocol video datagrams (the goggles' layout)."""
    chunk = (len(unit_bytes) + parts - 1) // parts
    out = []
    base = 0x1000
    for part in range(parts):
        payload = unit_bytes[part * chunk:(part + 1) * chunk]
        packet = bytearray(bytes(20) + payload)
        struct.pack_into('<H', packet, 0, (20 + len(payload)) | 0x8000)
        struct.pack_into('<H', packet, 2, session_id)
        struct.pack_into('<H', packet, 4, (base + part * 8) & 0xFFFF)
        packet[6] = 2
        packet[7] = LiveProtocol.header_xor(packet)
        packet[17] = parts | ((part & 1) << 7)
        packet[18] = (part >> 1) & 0xFF
        packet[19] = (part >> 9) & 0xFF
        out.append(bytes(packet))
    return out


def confirm_packet(session_id):
    packet = bytearray(8)
    struct.pack_into('<H', packet, 0, 8 | 0x8000)
    struct.pack_into('<H', packet, 2, session_id)
    packet[6] = 0
    packet[7] = LiveProtocol.header_xor(packet)
    return bytes(packet)


def read_frames(data):
    """Decode length-prefixed frames from raw stdout bytes."""
    frames = []
    pos = 0
    while pos + 4 <= len(data):
        length = struct.unpack_from('<I', data, pos)[0]
        pos += 4
        frames.append(data[pos:pos + length])
        pos += length
    return frames


class PipeOut:
    """A stdout stand-in backed by a real pipe (UnitWriter writes via os.write)."""

    def __init__(self):
        self.read_fd, self.write_fd = os.pipe()
        self._file = os.fdopen(self.write_fd, 'wb', buffering=0)

    def fileno(self):
        return self._file.fileno()

    def fill(self):
        """Fill the pipe buffer so the next write cannot be accepted (no reader yet)."""
        flags = fcntl.fcntl(self.fileno(), fcntl.F_GETFL)
        fcntl.fcntl(self.fileno(), fcntl.F_SETFL, flags | os.O_NONBLOCK)
        try:
            while True:
                os.write(self.fileno(), b'x' * 4096)
        except BlockingIOError:
            pass
        finally:
            fcntl.fcntl(self.fileno(), fcntl.F_SETFL, flags)

    def drain(self, count):
        """Read up to `count` bytes without blocking, making room for the writer again."""
        flags = fcntl.fcntl(self.read_fd, fcntl.F_GETFL)
        fcntl.fcntl(self.read_fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)
        chunks = []
        remaining = count
        try:
            while remaining > 0:
                try:
                    data = os.read(self.read_fd, min(remaining, 65536))
                except BlockingIOError:
                    break
                if not data:
                    break
                chunks.append(data)
                remaining -= len(data)
        finally:
            fcntl.fcntl(self.read_fd, fcntl.F_SETFL, flags)
        return b''.join(chunks)

    def close(self):
        """Close both ends once; safe to call after read_all()."""
        try:
            self._file.close()
        except (OSError, ValueError):
            pass
        if self.read_fd >= 0:
            try:
                os.close(self.read_fd)
            except OSError:
                pass
            self.read_fd = -1

    def read_all(self):
        # Close the write end via the file so reads see EOF.
        self._file.close()
        chunks = []
        while True:
            data = os.read(self.read_fd, 65536)
            if not data:
                break
            chunks.append(data)
        self.close()
        return b''.join(chunks)


class UnitWriterTests(unittest.TestCase):
    def test_units_are_length_prefixed_on_stdout(self):
        out = PipeOut()
        self.addCleanup(out.close)
        events = bridge.Events(stream=io.StringIO())
        writer = bridge.UnitWriter(out, events)
        writer.offer(b'\x00\x00\x00\x01\x65unit-one')
        writer.offer(b'\x00\x00\x00\x01\x65unit-two-longer')
        writer.close()
        frames = read_frames(out.read_all())
        self.assertEqual(frames, [b'\x00\x00\x00\x01\x65unit-one',
                                  b'\x00\x00\x00\x01\x65unit-two-longer'])
        self.assertEqual(writer.units, 2)
        self.assertEqual(writer.dropped, 0)

    def test_a_full_queue_sheds_and_counts(self):
        # Block the writer thread so the bounded queue fills; offers beyond the bound shed
        # the oldest and count it, never blocking the caller (the backpressure contract).
        out = PipeOut()
        self.addCleanup(out.close)
        events = bridge.Events(stream=io.StringIO())
        writer = bridge.UnitWriter(out, events, queue_units=2)
        release = threading.Event()
        original = writer._write_all

        def blocked(data):
            release.wait(2.0)
            return original(data)

        writer._write_all = blocked
        writer.offer(b'first')   # picked up by the writer thread, which then blocks
        time.sleep(0.05)
        writer.offer(b'a')
        writer.offer(b'b')
        writer.offer(b'c')       # queue bound 2 -> at least one shed
        self.assertGreaterEqual(writer.dropped, 1, "a full bounded queue sheds and counts")
        release.set()
        writer.close()
        out._file.close()
        os.close(out.read_fd)


class WriterBoundTests(unittest.TestCase):
    """The advertised write bound is enforced (the earlier claim was not: a blocking
    os.write can block for ever), and the writer's resources are owned."""

    def test_a_full_pipe_sheds_the_unit_within_the_bound_and_counts_it(self):
        out = PipeOut()
        self.addCleanup(out.close)
        events = bridge.Events(stream=io.StringIO())
        writer = bridge.UnitWriter(out, events, write_timeout=0.2)
        self.assertTrue(writer.write_bound_enforced, "stdout is made non-blocking")
        out.fill()                                  # nothing can be written now
        started = time.monotonic()
        writer.offer(b'\x00\x00\x00\x01\x65shed-me')
        deadline = time.monotonic() + 5.0
        while writer.write_timeouts == 0 and time.monotonic() < deadline:
            time.sleep(0.01)
        elapsed = time.monotonic() - started
        self.assertEqual(writer.write_timeouts, 1, "the write timed out inside the bound")
        self.assertGreaterEqual(writer.dropped, 1, "a shed unit is a dropped unit")
        self.assertLess(elapsed, 2.0, "the bound is real (0.2 s, not a blocking write)")
        self.assertEqual(writer.units, 0)
        # The writer is still alive: making room lets the next unit through.
        out.drain(1 << 20)
        writer.offer(b'\x00\x00\x00\x01\x65after')
        deadline = time.monotonic() + 5.0
        while writer.units == 0 and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(writer.units, 1, "the writer recovered after the shed")
        writer.close()
        frames = read_frames(out.read_all())
        self.assertEqual(frames, [b'\x00\x00\x00\x01\x65after'],
                         "only whole units reach stdout: the shed one left no partial frame")

    def test_a_partial_unit_timeout_ends_the_writer_with_an_error(self):
        out = PipeOut()
        self.addCleanup(out.close)
        err = io.StringIO()
        events = bridge.Events(stream=err)
        writer = bridge.UnitWriter(out, events, write_timeout=0.2)
        # A unit larger than the free pipe space can only be written in part: the frame
        # stream would be corrupt from here, so this is a terminal error, not a shed.
        writer.offer(b'\x00\x00\x00\x01\x65' + b'x' * (1 << 20))
        deadline = time.monotonic() + 5.0
        while writer._error is None and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertIsNotNone(writer._error, "a half-written unit ends the writer")
        self.assertEqual(writer.write_timeouts, 1)
        errors = [json.loads(line) for line in err.getvalue().splitlines() if line.strip()]
        self.assertTrue(any(e.get('code') == 'bridge_output' for e in errors))
        writer.close()
        out.read_fd = -1   # addCleanup closes it (and is safe once it is -1)

    def test_a_payload_timeout_after_the_header_ends_the_writer(self):
        # Only the header may be shed. Once a length is on the wire the frame must be
        # completed or every later frame is read at the wrong offset, so a payload that
        # cannot be finished is terminal however little of it was written.
        out = PipeOut()
        self.addCleanup(out.close)
        err = io.StringIO()
        events = bridge.Events(stream=err)
        writer = bridge.UnitWriter(out, events, write_timeout=0.2)
        out.fill()                       # pipe full
        out.drain(4)                     # room for exactly the 4-byte header
        unit = b'\x00\x00\x00\x01\x65' + b'payload' * 200
        writer.offer(unit)
        deadline = time.monotonic() + 5.0
        while writer._error is None and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertIsNotNone(writer._error,
                             "a payload timeout after the header is terminal, never a shed")
        self.assertIn('middle of a unit', writer._error)
        self.assertEqual(writer.write_timeouts, 1)
        self.assertEqual(writer.units, 0)
        header = struct.pack('<I', len(unit))
        written = out.drain(1 << 20)
        self.assertTrue(written.endswith(header),
                        "exactly the frame header reached stdout: no truncated content follows")
        writer.close()

    def test_close_accounts_for_units_the_writer_never_took(self):
        out = PipeOut()
        self.addCleanup(out.close)
        events = bridge.Events(stream=io.StringIO())
        writer = bridge.UnitWriter(out, events, queue_units=4, write_timeout=2.0)
        release = threading.Event()
        original = writer._write_all

        def blocked(data):
            release.wait(3.0)
            return original(data)

        writer._write_all = blocked
        writer.offer(b'first')            # taken by the writer thread, then blocked
        time.sleep(0.05)
        writer.offer(b'a')
        writer.offer(b'b')
        writer.close(wait=0.2)            # nothing will drain in time
        self.assertGreaterEqual(writer.dropped_at_close, 1,
                                "queued units that were never written are counted")
        release.set()

    def test_a_descriptor_that_cannot_be_bounded_fails_the_writer_closed(self):
        # stdout that cannot be made non-blocking has no enforceable write bound: the writer
        # must refuse all work (counted), never fall back to a blocking write.
        events = bridge.Events(stream=io.StringIO())
        writer = bridge.UnitWriter(io.BytesIO(), events, write_timeout=0.2)
        self.assertFalse(writer.write_bound_enforced)
        self.assertTrue(writer.failed, "an unenforceable bound fails the writer closed")
        writer.offer(b'\x00\x00\x00\x01\x65unit')
        writer.offer(b'\x00\x00\x00\x01\x65unit')
        self.assertEqual(writer.refused_after_error, 2, "every refused unit is counted")
        started = time.monotonic()
        writer.close()
        self.assertLess(time.monotonic() - started, 1.0, "nothing is left to wait for")
        self.assertEqual(writer.units, 0)
        self.assertEqual(writer.dropped_at_close, 0)
        self.assertFalse(writer._thread.is_alive())
        stats = writer.stats()
        self.assertFalse(stats['write_bound_enforced'])
        self.assertIsNotNone(stats['error'])


class ParentWatchResourceTests(unittest.TestCase):
    """The parent-watch duplicate is owned by the thread that reads it."""

    def test_watch_parent_closes_its_stdin_duplicate(self):
        read_fd, write_fd = os.pipe()
        saved = sys.stdin
        sys.stdin = os.fdopen(read_fd, 'rb', buffering=0)
        os.close(write_fd)                       # EOF at once: the app is "gone"
        done = threading.Event()
        try:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter('always', ResourceWarning)
                thread = bridge.watch_parent(done.set)
                self.assertTrue(done.wait(5.0), "the watch reports the parent gone")
                thread.join(5.0)
                gc.collect()
            leaked = [w for w in caught if issubclass(w.category, ResourceWarning)]
            self.assertEqual(leaked, [], "no descriptor outlives the watch: %r"
                             % [str(w.message) for w in leaked])
        finally:
            sys.stdin.close()
            sys.stdin = saved

    def test_raw_bulk_tee_is_length_prefixed_and_closes_once(self):
        directory = Path(self._testMethodName)
        with __import__('tempfile').TemporaryDirectory() as tmp:
            path = Path(tmp) / 'raw.bin'
            tee = bridge.RawBulkTee(str(path))
            tee.write(b'\x01\x02')
            tee.write(b'\x03')
            tee.close()
            tee.close()                          # idempotent
            data = path.read_bytes()
            self.assertEqual(data, struct.pack('<I', 2) + b'\x01\x02' + struct.pack('<I', 1) + b'\x03')
            self.assertEqual(directory.name, self._testMethodName)


class StatsContractTests(unittest.TestCase):
    """Every loss stage keeps its own counter in the stats event."""

    def test_writer_stats_are_reported_and_distinct(self):
        out = PipeOut(); err = io.StringIO(); events = bridge.Events(stream=err)
        self.addCleanup(out.close)
        writer = bridge.UnitWriter(out, events)
        session = FakeSession([None])
        link = FakeLink(); protocol = LiveProtocol(0xDD3A); handler_box = [lambda d: None]
        b = bridge.Bridge(session=session, link=link, protocol=protocol, writer=writer,
                          events=events, handler_box=handler_box, duration=0.1)
        session._handler_box = handler_box
        b.run()
        stats = [json.loads(line) for line in err.getvalue().splitlines() if line.strip()]
        final = [e for e in stats if e.get('event') == 'stats'][-1]
        for key in ('dropped', 'write_timeouts', 'dropped_at_close', 'write_bound_enforced',
                    'protocol_dropped', 'framing_resyncs', 'framing_errors'):
            self.assertIn(key, final, "the %s stage keeps its own counter" % key)
        self.assertTrue(final['write_bound_enforced'])
        out.read_all()


class BridgeLoopTests(unittest.TestCase):
    def _bridge(self, session, out, events, duration=0.2):
        link = FakeLink()
        protocol = LiveProtocol(0xDD3A)
        handler_box = [lambda d: None]
        writer = bridge.UnitWriter(out, events)
        b = bridge.Bridge(session=session, link=link, protocol=protocol, writer=writer,
                          events=events, handler_box=handler_box, duration=duration)
        return b, link, protocol, handler_box, writer

    def test_a_confirmed_session_streams_video_units(self):
        out = PipeOut()
        self.addCleanup(out.close)
        err = io.StringIO()
        events = bridge.Events(stream=err)
        unit = b'\x00\x00\x00\x01\x65' + b'picture-bytes' * 4
        datagrams = [Datagram(confirm_packet(0xDD3A))]
        datagrams += [Datagram(p) for p in video_packets(0xDD3A, unit, parts=3)]
        session = FakeSession([None], datagrams=datagrams)  # handler_box set by Bridge
        b, link, protocol, handler_box, writer = self._bridge(session, out, events, duration=0.3)
        session._handler_box = handler_box
        code = b.run()
        self.assertEqual(code, 0)
        self.assertTrue(session.closed, "the checked stop closes the transport")
        frames = read_frames(out.read_all())
        self.assertEqual(frames, [unit], "the reassembled unit is framed to stdout")
        states = [json.loads(line)['state'] for line in err.getvalue().splitlines()
                  if json.loads(line).get('event') == 'state']
        self.assertIn('streaming', states, "confirmation moves the bridge to streaming")
        self.assertIn('stopped', states)
        # An acknowledgement was sent for the unit's last part.
        self.assertTrue(any(len(p) == 30 and p[6] == 4 for p in link.sent),
                        "the unit's last part is acknowledged")

    def test_a_transport_failure_is_reported_and_exits_one(self):
        out = PipeOut()
        self.addCleanup(out.close)
        err = io.StringIO()
        events = bridge.Events(stream=err)
        session = FakeSession([None])
        b, link, protocol, handler_box, writer = self._bridge(session, out, events, duration=1.0)
        session._handler_box = handler_box
        session.failure = 'the device went away'
        code = b.run()
        self.assertEqual(code, 1)
        errors = [json.loads(line) for line in err.getvalue().splitlines()
                  if json.loads(line).get('event') == 'error']
        transport_failures = [e for e in errors if e['code'] == 'transport_failure']
        self.assertEqual(len(transport_failures), 1,
                         "transport_failure is emitted exactly once (no duplicate error events)")
        self.assertTrue(session.closed)

    def test_an_unbounded_output_refuses_the_run_before_the_transport_starts(self):
        # Fail closed: when the writer has no enforceable bound the bridge reports it as a
        # classified output failure and ends before the session is started, so nothing is
        # asked of the goggles and the supervisor latches the failure.
        err = io.StringIO()
        events = bridge.Events(stream=err)
        session = FakeSession([None])
        writer = bridge.UnitWriter(io.BytesIO(), events)
        b = bridge.Bridge(session=session, link=FakeLink(), protocol=LiveProtocol(0xDD3A),
                          writer=writer, events=events, handler_box=[lambda d: None],
                          duration=1.0)
        self.assertEqual(b.run(), 1)
        self.assertFalse(session.started, "the transport is never started")
        records = [json.loads(line) for line in err.getvalue().splitlines() if line.strip()]
        errors = [r for r in records if r.get('event') == 'error']
        self.assertEqual([e['code'] for e in errors], ['bridge_output'])
        ended = [r for r in records if r.get('event') == 'ended']
        self.assertEqual(ended, [{'v': 1, 'event': 'ended', 'reason': 'failure', 'code': 1}])
        stats = [r for r in records if r.get('event') == 'stats']
        self.assertTrue(stats and stats[-1]['output_failed'])
        self.assertFalse(stats[-1]['write_bound_enforced'])

    def test_request_stop_ends_the_loop_cleanly(self):
        out = PipeOut()
        self.addCleanup(out.close)
        events = bridge.Events(stream=io.StringIO())
        session = FakeSession([None])
        b, link, protocol, handler_box, writer = self._bridge(session, out, events, duration=5.0)
        session._handler_box = handler_box
        timer = threading.Timer(0.1, b.request_stop)
        timer.start()
        started = time.monotonic()
        code = b.run()
        elapsed = time.monotonic() - started
        timer.cancel()
        self.assertEqual(code, 0)
        self.assertLess(elapsed, 2.0, "a requested stop ends the loop promptly")
        self.assertTrue(session.closed)

    def test_a_never_ready_session_times_out(self):
        out = PipeOut()
        self.addCleanup(out.close)
        err = io.StringIO()
        events = bridge.Events(stream=err)
        session = FakeSession([None], ready=False)
        b, link, protocol, handler_box, writer = self._bridge(session, out, events, duration=5.0)
        session._handler_box = handler_box
        b._ready_timeout = 0.2
        code = b.run()
        self.assertEqual(code, 1)
        errors = [json.loads(line) for line in err.getvalue().splitlines()
                  if json.loads(line).get('event') == 'error']
        self.assertTrue(any(e['code'] == 'transport_ready' for e in errors))
        self.assertTrue(session.closed)


class BridgeLifecycleContractTests(unittest.TestCase):
    """Loss observability: the bridge announces its terminal reason explicitly and exposes
    per-stage loss counters, so the supervisor distinguishes a deliberate duration expiry from an
    unexpected EOF and a genuine failure is never concealed by a coincident expiry."""

    def _bridge(self, session, out, events, duration=None, transport=None):
        link = FakeLink()
        protocol = LiveProtocol(0xDD3A)
        handler_box = [lambda d: None]
        writer = bridge.UnitWriter(out, events)
        b = bridge.Bridge(session=session, link=link, protocol=protocol, writer=writer,
                          events=events, handler_box=handler_box, duration=duration,
                          transport=transport)
        return b, link, protocol, handler_box, writer

    def _events(self, err):
        return [json.loads(line) for line in err.getvalue().splitlines() if line.strip()]

    def test_duration_expiry_announces_ended_duration(self):
        out = PipeOut(); err = io.StringIO(); events = bridge.Events(stream=err)
        self.addCleanup(out.close)
        session = FakeSession([None])
        b, *_ = self._bridge(session, out, events, duration=0.1)
        session._handler_box = _[2]
        code = b.run()
        self.assertEqual(code, 0)
        ended = [e for e in self._events(err) if e.get('event') == 'ended']
        self.assertEqual(len(ended), 1)
        self.assertEqual(ended[0]['reason'], 'duration')
        self.assertEqual(ended[0]['code'], 0)

    def test_request_stop_announces_stop_requested(self):
        out = PipeOut(); err = io.StringIO(); events = bridge.Events(stream=err)
        self.addCleanup(out.close)
        session = FakeSession([None])
        b, *_ = self._bridge(session, out, events, duration=5.0)
        session._handler_box = _[2]
        threading.Timer(0.05, b.request_stop).start()
        code = b.run()
        self.assertEqual(code, 0)
        ended = [e for e in self._events(err) if e.get('event') == 'ended']
        self.assertEqual(ended[0]['reason'], 'stop_requested')

    def test_transport_failure_announces_ended_failure(self):
        out = PipeOut(); err = io.StringIO(); events = bridge.Events(stream=err)
        self.addCleanup(out.close)
        session = FakeSession([None]); session.failure = 'the device went away'
        b, *_ = self._bridge(session, out, events, duration=5.0)
        session._handler_box = _[2]
        code = b.run()
        self.assertEqual(code, 1)
        ended = [e for e in self._events(err) if e.get('event') == 'ended']
        self.assertEqual(ended[0]['reason'], 'transport_failure')
        self.assertEqual(ended[0]['code'], 1)

    def test_failure_is_not_concealed_by_coincident_duration(self):
        out = PipeOut(); err = io.StringIO(); events = bridge.Events(stream=err)
        self.addCleanup(out.close)
        session = FakeSession([None]); session.failure = 'the device went away'
        # Duration already elapsed AND a failure present: the failure must win (checked first).
        b, *_ = self._bridge(session, out, events, duration=0.0)
        session._handler_box = _[2]
        code = b.run()
        self.assertEqual(code, 1, "a genuine failure survives a coincident duration expiry")
        ended = [e for e in self._events(err) if e.get('event') == 'ended']
        self.assertEqual(ended[0]['reason'], 'transport_failure')

    def test_stats_expose_protocol_dropped_and_framing(self):
        out = PipeOut(); err = io.StringIO(); events = bridge.Events(stream=err)
        self.addCleanup(out.close)
        # 40 distinct incomplete units (only part 0 of 2): the 32-unit window evicts 8 incomplete
        # units -> LiveProtocol.dropped_units == 8, exposed as protocol_dropped.
        datagrams = [Datagram(self._partial_unit(0xDD3A, 0x1000 + i * 8)) for i in range(40)]
        session = FakeSession([None], datagrams=datagrams)

        class FakeTransport:
            class stats:
                framing_resyncs = 2
                framing_skipped_bytes = 2
                framing_errors = 0
        b, *_ = self._bridge(session, out, events, duration=0.2, transport=FakeTransport())
        session._handler_box = _[2]
        b.run()
        stats = [e for e in self._events(err) if e.get('event') == 'stats']
        self.assertTrue(stats, "a stats event is emitted")
        final = stats[-1]
        self.assertEqual(final['protocol_dropped'], 8, "reassembly loss is exposed")
        self.assertEqual(final['framing_resyncs'], 2)
        self.assertEqual(final['framing_skipped_bytes'], 2)
        self.assertEqual(final['framing_errors'], 0)
        self.assertIn('dropped', final, "writer-queue drops remain a distinct counter")

    def test_protocol_dropped_accumulates_across_stall_resubscription(self):
        out = PipeOut(); err = io.StringIO(); events = bridge.Events(stream=err)
        self.addCleanup(out.close)
        clock = [0.0]
        b_ref = []

        class ClockSession(FakeSession):
            def pump(self, timeout=0.05):
                self.pumps += 1
                if self.pumps == 1:
                    # Confirm + one video unit: establishes _last_unit at clock 0.
                    self._handler_box[0](Datagram(confirm_packet(0xDD3A)))
                    for p in video_packets(0xDD3A, b'\x00\x00\x00\x01\x65picture', parts=1):
                        self._handler_box[0](Datagram(p))
                    clock[0] = 0.1
                elif self.pumps == 2:
                    clock[0] = bridge.STALL_SECONDS + 1.0   # next iteration sees a stall
                else:
                    b_ref[0].request_stop()

        session = ClockSession([None])
        link = FakeLink(); protocol = LiveProtocol(0xDD3A); handler_box = [lambda d: None]
        writer = bridge.UnitWriter(out, events)
        b = bridge.Bridge(session=session, link=link, protocol=protocol, writer=writer,
                          events=events, handler_box=handler_box, duration=100.0,
                          now=lambda: clock[0])
        b_ref.append(b)
        session._handler_box = handler_box
        protocol.dropped_units = 5   # loss accumulated on the pre-stall protocol
        b.run()
        self.assertEqual(b._protocol_dropped_total, 5, "the pre-stall loss is folded in")
        self.assertEqual(b.stats['protocol_dropped'], 5)
        self.assertGreaterEqual(b._stalls, 1, "a stall re-subscription occurred")

    @staticmethod
    def _partial_unit(session_id, base):
        payload = b'x' * 10
        packet = bytearray(bytes(20) + payload)
        struct.pack_into('<H', packet, 0, (20 + len(payload)) | 0x8000)
        struct.pack_into('<H', packet, 2, session_id)
        struct.pack_into('<H', packet, 4, base & 0xFFFF)
        packet[6] = 2
        packet[7] = LiveProtocol.header_xor(packet)
        packet[17] = 2   # count=2, part=0
        packet[18] = 0
        packet[19] = 0
        return bytes(packet)


class StreamWatermarkTests(unittest.TestCase):
    """Each stats event carries the stream watermarks the supervisor positions loss with:
    `units` (frames written to stdout) and `accepted` (frames handed to the writer). A loss
    counter that changes is reported promptly, not only on the nominal cadence."""

    def _events(self, err):
        return [json.loads(line) for line in err.getvalue().splitlines() if line.strip()]

    def test_accepted_counts_every_unit_handed_to_the_writer(self):
        out = PipeOut(); events = bridge.Events(stream=io.StringIO())
        self.addCleanup(out.close)
        writer = bridge.UnitWriter(out, events, queue_units=2)
        release = threading.Event()
        original = writer._write_all
        writer._write_all = lambda data: (release.wait(2.0), original(data))[1]
        writer.offer(b'first')
        time.sleep(0.05)
        for unit in (b'a', b'b', b'c', b'd'):
            writer.offer(unit)
        self.assertGreaterEqual(writer.dropped, 1)
        self.assertEqual(writer.accepted + writer.dropped, 5, "every offer is accepted or shed")
        self.assertLessEqual(writer.units, writer.accepted, "written never exceeds accepted")
        release.set()
        writer.close()
        self.assertEqual(writer.units + writer.dropped_at_close, writer.accepted)
        out.read_all()

    def test_a_loss_is_reported_before_the_nominal_cadence(self):
        out = PipeOut(); err = io.StringIO(); events = bridge.Events(stream=err)
        self.addCleanup(out.close)
        datagrams = [Datagram(BridgeLifecycleContractTests._partial_unit(0xDD3A, 0x1000 + i * 8))
                     for i in range(40)]
        session = FakeSession([None], datagrams=datagrams)
        link = FakeLink(); protocol = LiveProtocol(0xDD3A); handler_box = [lambda d: None]
        writer = bridge.UnitWriter(out, events)
        duration = 0.6
        self.assertLess(duration, bridge.STATS_INTERVAL_SECONDS)
        b = bridge.Bridge(session=session, link=link, protocol=protocol, writer=writer,
                          events=events, handler_box=handler_box, duration=duration)
        session._handler_box = handler_box
        b.run()
        evs = self._events(err)
        stats = [e for e in evs if e.get('event') == 'stats']
        ended_at = next(i for i, e in enumerate(evs) if e.get('event') == 'ended')
        prompt = [i for i, e in enumerate(evs)
                  if e.get('event') == 'stats' and e.get('protocol_dropped', 0) > 0]
        self.assertGreaterEqual(len(stats), 2, "a prompt loss report as well as the final one")
        self.assertLess(prompt[0], ended_at - 1, "the loss was reported before the closing stats")
        for e in stats:
            self.assertIn('accepted', e)
            self.assertGreaterEqual(e['accepted'], e['units'])
        out.read_all()


def _unit_packets(session_id, base, unit_bytes, parts, keep=None):
    """One unit's LiveProtocol datagrams with its own sequence base; `keep` selects parts."""
    chunk = (len(unit_bytes) + parts - 1) // parts
    out = []
    for part in range(parts):
        if keep is not None and part not in keep:
            continue
        payload = unit_bytes[part * chunk:(part + 1) * chunk] or b'\0'
        packet = bytearray(bytes(20) + payload)
        struct.pack_into('<H', packet, 0, (20 + len(payload)) | 0x8000)
        struct.pack_into('<H', packet, 2, session_id)
        struct.pack_into('<H', packet, 4, (base + part * 8) & 0xFFFF)
        packet[6] = 2
        packet[7] = LiveProtocol.header_xor(packet)
        packet[17] = parts | ((part & 1) << 7)
        packet[18] = (part >> 1) & 0xFF
        packet[19] = (part >> 9) & 0xFF
        out.append(Datagram(bytes(packet)))
    return out


class UnfinishedUnitAccountingTests(unittest.TestCase):
    """A unit still missing parts behind a completed one can never complete. It used to be
    counted only on eviction, so a stream that ended (or was asked for again) inside the
    reassembly window forgot it, and the final statistics understated the loss."""

    SID = 0xDD3A

    def _stream(self):
        # A: part 0 of 2 only (lost behind B); B: whole; C: part 0 of 2 only (in flight).
        return (_unit_packets(self.SID, 0x1000, b'A' * 20, 2, keep={0})
                + _unit_packets(self.SID, 0x1010, b'B' * 20, 2)
                + _unit_packets(self.SID, 0x1020, b'C' * 20, 2, keep={0}))

    def test_without_a_completed_unit_nothing_is_abandoned(self):
        protocol = LiveProtocol(self.SID)
        for d in _unit_packets(self.SID, 0x1000, b'A' * 20, 2, keep={0}) + \
                _unit_packets(self.SID, 0x1010, b'C' * 20, 2, keep={0}):
            protocol.accept(d.payload)
        self.assertEqual(protocol.abandon_unfinished(), 0, "both may still be in flight")
        self.assertEqual(protocol.dropped_units, 0)

    def test_the_protocol_counts_only_the_units_behind_a_completed_one(self):
        protocol = LiveProtocol(self.SID)
        for d in self._stream():
            protocol.accept(d.payload)
        self.assertEqual(protocol.dropped_units, 0, "nothing was evicted")
        self.assertEqual(protocol.abandon_unfinished(), 1, "A only: C may still be in flight")
        self.assertEqual(protocol.dropped_units, 1)
        self.assertEqual(protocol.abandon_unfinished(), 0, "counted once")
        complete_c = _unit_packets(self.SID, 0x1020, b'C' * 20, 2, keep={1})[0]
        self.assertIsNotNone(protocol.accept(complete_c.payload).video, "the in-flight unit was kept")

    def test_the_final_statistics_count_a_unit_left_unfinished(self):
        out = PipeOut(); err = io.StringIO(); events = bridge.Events(stream=err)
        self.addCleanup(out.close)
        session = FakeSession([None], datagrams=self._stream())
        link = FakeLink(); protocol = LiveProtocol(self.SID); handler_box = [lambda d: None]
        writer = bridge.UnitWriter(out, events)
        b = bridge.Bridge(session=session, link=link, protocol=protocol, writer=writer,
                          events=events, handler_box=handler_box, duration=0.3)
        session._handler_box = handler_box
        b.run()
        evs = [json.loads(line) for line in err.getvalue().splitlines() if line.strip()]
        final = [e for e in evs if e.get('event') == 'stats'][-1]
        self.assertEqual(final['units'], 1, "B was written")
        self.assertEqual(final['protocol_dropped'], 1, "A is counted at close; C is not")
        out.read_all()


class StreamPacedStatsTests(unittest.TestCase):
    """Stats follow the stream as well as the clock: one at least every STATS_UNITS written
    units, so a recording's end is covered within a bounded number of units."""

    def test_a_report_follows_every_stats_units_written_units(self):
        out = PipeOut(); err = io.StringIO(); events = bridge.Events(stream=err)
        self.addCleanup(out.close)
        sid = 0xDD3A
        units = [_unit_packets(sid, 0x1000 + 16 * i, bytes([i % 251]) * 24, 2) for i in range(100)]
        writer = bridge.UnitWriter(out, events)
        handler_box = [lambda d: None]
        def drain():
            while os.read(out.read_fd, 65536):
                pass
        reader = threading.Thread(target=drain); reader.start()

        class Paced(FakeSession):
            """One unit per pump, then wait for the writer: the loop sees every unit count."""
            def pump(self, timeout=0.05):
                self.pumps += 1
                if units:
                    for d in units.pop(0):
                        self._handler_box[0](d)
                    deadline = time.monotonic() + 2.0
                    while writer.units < writer.accepted and time.monotonic() < deadline:
                        time.sleep(0.001)

        session = Paced([None])
        session._handler_box = handler_box
        duration = 1.5
        self.assertLess(duration, bridge.STATS_INTERVAL_SECONDS)
        b = bridge.Bridge(session=session, link=FakeLink(), protocol=LiveProtocol(sid), writer=writer,
                          events=events, handler_box=handler_box, duration=duration)
        b.run()
        out._file.close()
        reader.join(5)
        evs = [json.loads(line) for line in err.getvalue().splitlines() if line.strip()]
        stats = [e['units'] for e in evs if e.get('event') == 'stats']
        self.assertEqual(stats[-1], 100)
        for mark in (32, 64, 96):
            self.assertIn(mark, stats[:-1], "a report at every %d written units" % bridge.STATS_UNITS)


class EntryPointOutputContractTests(unittest.TestCase):
    """The production entry point (`main`) refuses an unsupported stdout BEFORE the USB
    stack is built. Driven through the real `main()` and the real `libusb_native` binding over
    the repository's C-boundary fake (tests/fake_libusb_dll.py): no device, no real library."""

    @classmethod
    def setUpClass(cls):
        repo_tests = HERE.parent.parent.parent / 'tests'
        if str(repo_tests) not in sys.path:
            sys.path.append(str(repo_tests))

    def _run_main(self, stdout, argv=('--bus', '1', '--port-path', '1'), run=None):
        from types import SimpleNamespace
        from unittest import mock
        import signal as signal_module
        import libusb_native as ln
        from fake_libusb_dll import FakeLibUsbDll
        dll = FakeLibUsbDll()
        err = io.StringIO()
        original = signal_module.getsignal(signal_module.SIGINT)
        patches = [mock.patch.object(ln.LibUsb, 'load',
                                     side_effect=lambda *_: ln.LibUsb(dll, version=(1, 0, 30))),
                   mock.patch.object(bridge, 'sys',
                                     SimpleNamespace(stdout=stdout, stderr=err, path=sys.path,
                                                     argv=['gl_usb_bridge'], stdin=sys.stdin))]
        if run is not None:
            patches.append(mock.patch.object(bridge.Bridge, 'run', run))
        try:
            for p in patches:
                p.start()
            code = bridge.main(list(argv))
        finally:
            for p in reversed(patches):
                p.stop()
            signal_module.signal(signal_module.SIGINT, original)
        records = [json.loads(line) for line in err.getvalue().splitlines() if line.strip()]
        return code, dll, records

    def _assert_refused_before_usb(self, code, dll, records):
        self.assertEqual(code, 1)
        self.assertEqual([r['code'] for r in records if r['event'] == 'error'], ['bridge_output'])
        ended = [r for r in records if r['event'] == 'ended']
        self.assertEqual(len(ended), 1)
        self.assertEqual((ended[0]['reason'], ended[0]['code']), ('failure', 1))
        self.assertEqual([r['code'] for r in records if r['event'] == 'exit'], [1])
        stats = [r for r in records if r['event'] == 'stats']
        self.assertEqual(len(stats), 1, 'one terminal stats event, before ended')
        self.assertTrue(stats[0]['output_failed'])
        self.assertFalse(stats[0]['write_bound_enforced'])
        order = [r['event'] for r in records]
        self.assertLess(order.index('error'), order.index('stats'))
        self.assertLess(order.index('stats'), order.index('ended'))
        self.assertLess(order.index('ended'), order.index('exit'))
        # The decisive part: no device resource was acquired at all.
        self.assertEqual(dll.opened, [], 'the device was never opened')
        self.assertEqual(dll.claims, [], 'no interface was claimed')
        self.assertEqual(dll.submit_calls, 0, 'no transfer was submitted')
        self.assertEqual(dll.control_calls, [])
        self.assertEqual(dll.handles_open, [])
        self.assertEqual(dll.transfers_live, [])

    def test_an_in_memory_stdout_is_refused_before_the_device_is_opened(self):
        from types import SimpleNamespace
        out = SimpleNamespace(buffer=io.BytesIO())
        code, dll, records = self._run_main(out)
        self._assert_refused_before_usb(code, dll, records)
        self.assertEqual(out.buffer.getvalue(), b'', 'nothing is written to the refused output')

    def test_a_regular_file_stdout_is_refused_even_though_fcntl_accepts_nonblocking(self):
        import tempfile
        from types import SimpleNamespace
        with tempfile.TemporaryFile() as regular:
            flags = fcntl.fcntl(regular.fileno(), fcntl.F_GETFL)
            code, dll, records = self._run_main(SimpleNamespace(buffer=regular))
            self._assert_refused_before_usb(code, dll, records)
            self.assertEqual(fcntl.fcntl(regular.fileno(), fcntl.F_GETFL), flags,
                             "a refused descriptor's flags are left untouched")
            regular.seek(0)
            self.assertEqual(regular.read(), b'')

    def test_a_pipe_stdout_passes_the_contract_and_reaches_the_stack(self):
        # Positive control: the same entry point with the supported output (a pipe) builds
        # the stack (the fake device is opened), reaches the bridge loop, and releases every
        # handle on the way out.
        from types import SimpleNamespace
        out = PipeOut()
        self.addCleanup(out.close)
        ran = []
        code, dll, records = self._run_main(
            SimpleNamespace(buffer=out), run=lambda self_: ran.append(True) or 0)
        self.assertEqual(code, 0)
        self.assertEqual(ran, [True], 'the bridge loop was reached')
        self.assertEqual(len(dll.opened), 1, 'the contract admitted the pipe, so the device opened')
        self.assertEqual([r for r in records if r['event'] == 'error'], [])
        self.assertEqual(dll.handles_open, [], 'close_stack released the device handle')
        self.assertEqual(dll.transfers_live, [], 'no transfer is left in flight')

    def test_a_stop_before_the_run_is_announced_as_a_requested_stop(self):
        # SIGINT during the stack build (before the run's own handler) still ends with an
        # explicit `ended stop_requested`, so the supervisor never sees an unexplained exit 0.
        from types import SimpleNamespace
        from unittest import mock
        out = PipeOut()
        self.addCleanup(out.close)

        def interrupted(*_args, **_kwargs):
            raise KeyboardInterrupt

        with mock.patch.object(bridge, 'build_usb_stack', interrupted):
            code, dll, records = self._run_main(SimpleNamespace(buffer=out))
        self.assertEqual(code, 0)
        ended = [r for r in records if r['event'] == 'ended']
        self.assertEqual([(r['reason'], r['code']) for r in ended], [('stop_requested', 0)])
        self.assertEqual([r['code'] for r in records if r['event'] == 'exit'], [0])

    def test_the_contract_refuses_memory_and_closed_descriptors_and_admits_a_pipe(self):
        self.assertIsNotNone(bridge.output_contract_refusal(io.BytesIO()))
        read_fd, write_fd = os.pipe()
        os.close(read_fd)
        handle = os.fdopen(write_fd, 'wb', buffering=0)
        handle.close()
        self.assertIsNotNone(bridge.output_contract_refusal(handle))
        out = PipeOut()
        self.addCleanup(out.close)
        self.assertIsNone(bridge.output_contract_refusal(out))


if __name__ == '__main__':
    unittest.main()
