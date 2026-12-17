"""Device-free tests for rndis_usb_session: the driver over PR #339's session.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

A fake transport stands in for usb_transport, so these tests are about the driver
only: which message goes out when, which event changes which state, what is
surfaced and what stops. The host-owned wire bytes (INITIALIZE, the packet-filter
SET, KEEPALIVE, HALT, RESET) are pinned as hex literals from the Microsoft Remote
NDIS message tables, not produced by the code under test.
"""
import struct
import sys
import unittest
from pathlib import Path

_HERE = Path(__file__).resolve().parent
for _sub in (_HERE, _HERE.parent / 'tools' / 'goggles-recv'):
    if str(_sub) not in sys.path:
        sys.path.insert(0, str(_sub))

import rndis  # noqa: E402
from rndis_session import SessionState  # noqa: E402
from rndis_usb_session import (DEFAULT_PACKET_FILTER,  # noqa: E402
                               FrameRefused, RndisUsbSession, SessionDriverError)
from usb_transport import TransportError  # noqa: E402

INITIALIZE_WIRE = bytes.fromhex('020000001800000001000000010000000000000000400000')
SET_FILTER_WIRE = bytes.fromhex(
    '0500000020000000020000000e0101000400000014000000000000000f000000')
KEEPALIVE_WIRE = bytes.fromhex('080000000c00000003000000')
HALT_WIRE = bytes.fromhex('030000000c00000003000000')   # request id 3 after init + set
RESET_WIRE = bytes.fromhex('060000000c00000000000000')

DEVICE_MAX_TRANSFER = 1580


def initialize_complete(request_id=1):
    return rndis.pack_initialize_complete(request_id, 0, 1, 0, 1,
                                          DEVICE_MAX_TRANSFER, 0)


def set_complete(request_id, status=0):
    return rndis.pack_set_complete(request_id, status)


def reset_complete(status=0, addressing_reset=0):
    return struct.pack('<4I', 0x80000006, 16, status, addressing_reset)


def keepalive_complete(request_id, status=0):
    return struct.pack('<4I', 0x80000008, 16, request_id, status)


def device_keepalive(request_id=0x42):
    return struct.pack('<3I', 0x00000008, 12, request_id)


def indicate_status(status=0x4001000B):
    return struct.pack('<5I', 0x00000007, 20, status, 0, 0)


def message(message_type, payload=b''):
    return struct.pack('<2I', message_type, 8 + len(payload)) + payload


class FakeTransport:
    """The surface rndis_usb_session uses, recording everything."""

    def __init__(self, receive_transfer_size=16384):
        self.receive_transfer_size = receive_transfer_size
        self.on_message = None
        self.failure = None
        self.is_open = True
        self.control_out = []
        self.bulk_out = []
        self.pumps = 0
        self.receive_error = None
        self.send_error = None
        self.bulk_error = None
        self._queue = []

    def pump(self, timeout=0.0):
        self.pumps += 1

    def receive_control(self):
        if self.receive_error is not None:
            raise self.receive_error
        return self._queue.pop(0) if self._queue else None

    def send_control(self, message):
        if self.send_error is not None:
            raise self.send_error
        self.control_out.append(message)

    def send_bulk(self, message):
        if self.bulk_error is not None:
            raise self.bulk_error
        self.bulk_out.append(message)

    def close(self):
        self.is_open = False

    # test-side drivers ---------------------------------------------------
    def inject(self, control_message):
        self._queue.append(control_message)

    def deliver_bulk(self, bulk_message, arrival=1.0):
        self.on_message(bulk_message, arrival)


class DriverTestCase(unittest.TestCase):
    """Wires a driver to a fake transport with recorded notices and failures."""

    def setUp(self):
        self.transport = FakeTransport()
        self.clock = [0.0]
        self.notices = []
        self.failures = []
        self.frames = []
        self.session = RndisUsbSession(
            transport=self.transport,
            on_frame=lambda frame, arrival: self.frames.append((frame, arrival)),
            on_event=lambda name, detail: self.notices.append((name, detail)),
            on_failure=lambda reason: self.failures.append(reason),
            now=lambda: self.clock[0])

    def pump(self, advance=0.1):
        self.clock[0] += advance
        self.session.pump()

    def ready(self):
        """start -> INITIALIZE_CMPLT -> SET -> SET_CMPLT -> READY."""
        self.session.start()
        self.transport.inject(initialize_complete())
        self.pump()
        self.transport.inject(set_complete(2))
        self.pump()
        assert self.session.state is SessionState.READY, self.session.state

    def notice_names(self):
        return [name for name, _detail in self.notices]

    def tearDown(self):
        self.session.close()


class StartAndReadyTest(DriverTestCase):

    def test_start_sends_the_pinned_initialize_bytes(self):
        self.session.start()
        self.assertEqual(self.transport.control_out, [INITIALIZE_WIRE])
        self.assertEqual(self.session.state, SessionState.INITIALIZING)

    def test_initialize_complete_leads_to_the_pinned_filter_set(self):
        self.session.start()
        self.transport.inject(initialize_complete())
        self.pump()
        self.assertEqual(len(self.transport.control_out), 2)
        self.assertEqual(self.transport.control_out[1], SET_FILTER_WIRE)
        self.assertEqual(self.session.state, SessionState.CONFIGURING)
        self.assertIn('initialized', self.notice_names())
        self.assertEqual(self.session.stats.filter_sets_sent, 1)

    def test_set_complete_reaches_ready(self):
        self.ready()
        self.assertEqual(self.session.state, SessionState.READY)
        self.assertTrue(self.session.is_ready)
        self.assertIn('configured', self.notice_names())
        self.assertEqual(self.session.stats.filter_sets_sent, 1)

    def test_a_rejected_filter_is_surfaced_and_never_retried(self):
        self.session.start()
        self.transport.inject(initialize_complete())
        self.pump()
        self.transport.inject(set_complete(2, status=0xC0000001))
        self.pump()
        self.assertEqual(self.session.state, SessionState.INITIALIZED)
        self.assertIn('transaction-failed', self.notice_names())
        self.assertEqual(self.session.stats.transaction_failures, 1)
        for _round in range(3):                    # no automatic retry loop
            self.pump()
        self.assertEqual(self.transport.control_out[1], SET_FILTER_WIRE)
        self.assertEqual(len(self.transport.control_out), 2)

    def test_a_non_success_initialize_status_fails_the_driver(self):
        self.session.start()
        self.transport.inject(rndis.pack_initialize_complete(
            1, 0xC0000001, 1, 0, 1, DEVICE_MAX_TRANSFER, 0))
        self.pump()
        self.assertEqual(len(self.failures), 1)
        self.assertIn('session', self.failures[0])
        self.assertEqual(self.session.state, SessionState.FAILED)


class DeviceMessagesTest(DriverTestCase):

    def setUp(self):
        super().setUp()
        self.ready()

    def test_a_device_keepalive_is_answered_with_its_own_id(self):
        self.transport.inject(device_keepalive(0x42))
        self.pump()
        reply = self.transport.control_out[-1]
        self.assertEqual(reply,
                         struct.pack('<4I', 0x80000008, 16, 0x42, 0))
        self.assertEqual(self.session.stats.replies_sent, 1)
        self.assertEqual(self.session.state, SessionState.READY)

    def test_indicate_status_is_surfaced_without_changing_state(self):
        self.transport.inject(indicate_status())
        self.pump()
        self.assertIn(('indicate-status', 'status 0x4001000b'), self.notices)
        self.assertEqual(self.session.stats.indicate_status, 1)
        self.assertEqual(self.session.state, SessionState.READY)

    def test_a_packet_on_the_control_channel_goes_to_the_data_path(self):
        frame = bytes(range(60))
        self.transport.inject(rndis.pack_packet(frame))
        self.pump()
        self.assertEqual(self.frames, [(frame, self.clock[0])])
        self.assertEqual(self.session.stats.control_packets, 1)
        self.assertEqual(self.session.state, SessionState.READY)


class BulkDataTest(DriverTestCase):

    def setUp(self):
        super().setUp()
        self.ready()

    def test_a_bulk_packet_delivers_the_frame_with_its_arrival_stamp(self):
        frame = bytes(range(64))
        self.transport.deliver_bulk(rndis.pack_packet(frame), arrival=7.5)
        self.assertEqual(self.frames, [(frame, 7.5)])
        self.assertEqual(self.session.stats.frames, 1)

    def test_a_non_packet_on_bulk_is_counted_and_dropped(self):
        self.transport.deliver_bulk(set_complete(99), arrival=1.0)
        self.assertEqual(self.frames, [])
        self.assertEqual(self.session.stats.bulk_non_packets, 1)
        self.assertIn('bulk-non-packet', self.notice_names())
        self.assertEqual(self.session.state, SessionState.READY)  # session untouched

    def test_a_malformed_packet_is_counted_without_raising(self):
        broken = bytearray(rndis.pack_packet(bytes(60)))
        struct.pack_into('<I', broken, 8, 0x1000)      # impossible DataOffset
        self.transport.deliver_bulk(bytes(broken), arrival=1.0)
        self.assertEqual(self.frames, [])
        self.assertEqual(self.session.stats.malformed_packets, 1)
        self.assertIn('malformed-packet', self.notice_names())
        self.assertEqual(self.session.state, SessionState.READY)

    def test_frames_refused_before_initialisation(self):
        self.session = RndisUsbSession(
            transport=self.transport,
            on_frame=lambda frame, arrival: None,
            now=lambda: self.clock[0])
        self.session.start()
        with self.assertRaises(FrameRefused) as caught:
            self.session.send_frame(bytes(60))
        self.assertIn('initializing', str(caught.exception))
        self.assertEqual(self.transport.bulk_out, [])

    def test_frames_above_the_negotiated_device_limit_are_refused(self):
        with self.assertRaises(FrameRefused) as caught:
            self.session.send_frame(bytes(DEVICE_MAX_TRANSFER))   # 44 bytes of header
        self.assertIn('1580', str(caught.exception))
        self.assertEqual(self.transport.bulk_out, [])

    def test_a_frame_within_the_limit_goes_out_as_one_packet(self):
        frame = bytes(range(60))
        self.session.send_frame(frame)
        self.assertEqual(self.transport.bulk_out, [rndis.pack_packet(frame)])

    def test_send_frame_after_failure_is_refused(self):
        self.transport.bulk_error = TransportError('dead link')
        with self.assertRaises(FrameRefused):
            self.session.send_frame(bytes(60))
        self.assertEqual(len(self.failures), 1)
        with self.assertRaises(FrameRefused):
            self.session.send_frame(bytes(60))       # still refused, still one failure


class KeepaliveAndDeadlineTest(DriverTestCase):

    def test_a_host_keepalive_goes_out_after_five_idle_seconds(self):
        self.ready()
        self.pump(advance=4.0)
        self.assertEqual(self.session.stats.keepalives_sent, 0)
        self.pump(advance=1.1)                       # past USB_KEEPALIVE_TIMEOUT
        self.assertEqual(self.transport.control_out[-1], KEEPALIVE_WIRE)
        self.assertEqual(self.session.stats.keepalives_sent, 1)
        self.transport.inject(keepalive_complete(3))
        self.pump(advance=0.1)
        self.pump(advance=1.0)                       # idle again, but < 5 s
        self.assertEqual(self.session.stats.keepalives_sent, 1)

    def test_a_timed_out_set_turns_into_the_protocols_reset(self):
        self.session.start()
        self.transport.inject(initialize_complete())
        self.pump()
        self.assertEqual(self.transport.control_out[-1], SET_FILTER_WIRE)
        self.pump(advance=10.1)                      # SET transaction deadline
        self.assertEqual(self.transport.control_out[-1], RESET_WIRE)
        self.assertEqual(self.session.stats.resets_sent, 1)
        self.assertEqual(self.session.state, SessionState.RESETTING)
        self.transport.inject(reset_complete())
        self.pump()
        # after RESET_CMPLT the filter must be set again (request id 3: the
        # reset itself carries no request id)
        self.assertEqual(self.transport.control_out[-1],
                         rndis.pack_set(3, 0x0001010E, struct.pack('<I', 0xF)))
        self.assertEqual(self.session.stats.filter_sets_sent, 2)
        self.transport.inject(set_complete(3))
        self.pump()
        self.assertEqual(self.session.state, SessionState.READY)

    def test_a_timed_out_initialise_fails_the_session(self):
        self.session.start()
        self.pump(advance=10.1)
        self.assertEqual(len(self.failures), 1)
        self.assertIn('initialize', self.failures[0])
        self.assertEqual(self.session.state, SessionState.FAILED)
        self.pump()                                  # dead driver does nothing
        self.assertEqual(len(self.failures), 1)

    def test_a_timed_out_reset_fails_the_session(self):
        self.session.start()
        self.transport.inject(initialize_complete())
        self.pump()
        self.pump(advance=10.1)                      # -> RESETTING
        self.assertEqual(self.session.state, SessionState.RESETTING)
        self.pump(advance=10.1)                      # RESET never completes
        self.assertEqual(len(self.failures), 1)
        self.assertIn('reset', self.failures[0])
        self.assertEqual(self.session.state, SessionState.FAILED)

    def test_a_superseded_set_completion_after_timeout_is_not_a_failure(self):
        self.session.start()
        self.transport.inject(initialize_complete())
        self.pump()
        self.pump(advance=10.1)                      # reset sent, SET discarded
        self.transport.inject(set_complete(2))       # the old SET answers late
        self.pump()
        self.assertEqual(self.session.stats.superseded, 1)
        self.assertIn('superseded', self.notice_names())
        self.assertEqual(self.failures, [])
        self.assertEqual(self.session.state, SessionState.RESETTING)


class FailureTest(DriverTestCase):

    def test_a_protocol_error_stops_the_driver_once(self):
        self.session.start()
        self.transport.inject(struct.pack('<2I', 0x80000005, 99))  # length lies
        self.pump()
        self.assertEqual(len(self.failures), 1)
        self.assertIn('protocol', self.failures[0])
        self.assertEqual(self.session.stats.protocol_failures, 1)
        pumps = self.transport.pumps
        self.pump()
        self.assertEqual(len(self.failures), 1)
        self.assertEqual(self.transport.pumps, pumps)   # no more I/O attempted

    def test_a_dead_transport_is_reported_through_on_failure(self):
        self.session.start()
        self.transport.failure = 'the device disconnected'
        self.pump()
        self.assertEqual(self.failures,
                         ['transport failed: the device disconnected'])

    def test_a_failing_control_write_stops_the_driver(self):
        self.transport.send_error = TransportError('pipe')
        with self.assertRaises(TransportError):
            self.session.start()
        self.assertEqual(len(self.failures), 1)
        self.assertIn('control send failed', self.failures[0])


class WireRobustnessTest(DriverTestCase):
    """Device input never raises here: malformed wire content is counted and
    dropped. A control message shorter than the RNDIS header once raised
    struct.error out of pump(); wire garbage must not be able to do that."""

    def test_a_control_message_shorter_than_the_header_is_dropped(self):
        self.ready()
        self.transport.inject(b'\x05\x00')           # two bytes of wire garbage
        self.pump()
        self.assertEqual(self.session.stats.malformed_packets, 1)
        self.assertIn('malformed-packet', self.notice_names())
        self.assertEqual(self.failures, [])
        self.assertTrue(self.session.is_ready)       # the session survives noise

    def test_an_empty_control_message_is_dropped(self):
        self.ready()
        self.transport.inject(b'')
        self.pump()
        self.assertEqual(self.session.stats.malformed_packets, 1)
        self.assertEqual(self.failures, [])

    def test_a_bulk_message_shorter_than_the_header_is_dropped(self):
        self.ready()
        self.transport.deliver_bulk(b'\x01\x02\x03', arrival=5.0)
        self.transport.deliver_bulk(b'', arrival=5.0)
        self.pump()
        self.assertEqual(self.session.stats.malformed_packets, 2)
        self.assertEqual(self.frames, [])
        self.assertEqual(self.failures, [])

    def test_a_message_whose_length_disagrees_fails_the_session(self):
        # unlike unparsable noise, a structurally wrong message is a protocol
        # violation and the one-shot failure model applies (documented)
        self.ready()
        self.transport.inject(struct.pack('<2I', 0x80000005, 200))
        self.pump()
        self.assertEqual(len(self.failures), 1)
        self.assertIn('protocol', self.failures[0])

    def test_a_failed_recovery_send_never_escapes_pump(self):
        # the deadline path's RESET send must behave like every other send:
        # recorded through on_failure, never raised out of pump()
        self.session.start()
        self.transport.inject(initialize_complete())
        self.pump()
        self.assertEqual(self.transport.control_out[-1], SET_FILTER_WIRE)
        self.transport.send_error = TransportError('link down')
        self.pump(advance=10.1)                      # SET deadline -> RESET send
        self.assertEqual(len(self.failures), 1)
        self.assertIn('control send failed', self.failures[0])
        self.assertTrue(self.session.state is SessionState.FAILED)


class LifecycleTest(DriverTestCase):

    def test_close_halts_the_session_and_closes_the_transport(self):
        self.ready()
        self.session.close()
        self.assertEqual(self.transport.control_out[-1], HALT_WIRE)
        self.assertEqual(self.session.stats.halt_sent, 1)
        self.assertEqual(self.session.state, SessionState.HALTED)
        self.assertFalse(self.transport.is_open)

    def test_close_before_start_sends_nothing(self):
        self.session.close()
        self.assertEqual(self.transport.control_out, [])
        self.assertEqual(self.session.state, SessionState.CANCELLED)
        self.assertFalse(self.transport.is_open)

    def test_close_is_idempotent(self):
        self.ready()
        self.session.close()
        self.session.close()
        self.assertEqual(self.session.stats.halt_sent, 1)

    def test_close_after_failure_closes_the_transport_without_halt(self):
        self.session.start()
        self.transport.failure = 'gone'
        self.pump()
        self.session.close()
        self.assertEqual(self.session.stats.halt_sent, 0)
        self.assertEqual(self.session.stats.halt_failed, 0)
        self.assertFalse(self.transport.is_open)

    def test_pump_before_start_raises(self):
        with self.assertRaises(SessionDriverError):
            self.session.pump()

    def test_pump_after_close_raises(self):
        self.session.close()
        with self.assertRaises(SessionDriverError):
            self.session.pump()

    def test_start_twice_raises(self):
        self.session.start()
        with self.assertRaises(SessionDriverError):
            self.session.start()

    def test_constructor_validation(self):
        with self.assertRaises(ValueError):
            RndisUsbSession(transport=FakeTransport(), on_frame=lambda f, a: None,
                            packet_filter=-1)
        with self.assertRaises(TypeError):
            RndisUsbSession(transport=FakeTransport(), on_frame=None)
        with self.assertRaises(ValueError):
            RndisUsbSession(transport=FakeTransport(), on_frame=lambda f, a: None,
                            control_poll_seconds=0)

    def test_default_filter_is_the_provisional_one(self):
        self.assertEqual(DEFAULT_PACKET_FILTER, 0x0000000F)


if __name__ == '__main__':
    unittest.main()
