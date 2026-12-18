"""Offline tests for the USB/RNDIS transport bridge (MAC-PIPELINE).

Part of Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.

The bridge's USB path is qualified by the MAC262 transport tests (fake libusb at the
C boundary) and the separately approved physical procedure. These tests drive the bridge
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

    def read_all(self):
        # Close the write end via the file so reads see EOF.
        self._file.close()
        chunks = []
        while True:
            data = os.read(self.read_fd, 65536)
            if not data:
                break
            chunks.append(data)
        os.close(self.read_fd)
        return b''.join(chunks)


class UnitWriterTests(unittest.TestCase):
    def test_units_are_length_prefixed_on_stdout(self):
        out = PipeOut()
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

    def test_request_stop_ends_the_loop_cleanly(self):
        out = PipeOut()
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
    """N13 + loss observability: the bridge announces its terminal reason explicitly and exposes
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


if __name__ == '__main__':
    unittest.main()