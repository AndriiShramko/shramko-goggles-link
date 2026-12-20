"""Device-free tests for usb_transport: selection, claiming, transfers, cleanup.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

Every test runs against the fake libusb in tests/fake_usb.py: no bus is read, no
device is opened and libusb does not have to be installed. The accounting test at
the end mirrors the shape of the physical feasibility run for #262 (every
submitted transfer must be accounted for), against fakes only.
"""
import struct
import sys
import unittest
from pathlib import Path

_HERE = Path(__file__).resolve().parent
for _sub in (_HERE, _HERE.parent / 'tools' / 'goggles-recv',
             _HERE.parent / 'orchestrator'):
    if str(_sub) not in sys.path:
        sys.path.insert(0, str(_sub))

import duml  # noqa: E402
import libusb_native as ln  # noqa: E402
import usb_transport  # noqa: E402
from usb_transport import (DeviceSelector, SelectionError,  # noqa: E402
                           TransportError, UsbRndisTransport)
from fake_usb import (BULK_IN, BULK_OUT, DEFAULT_INTERFACES,  # noqa: E402
                      FakeDevice, FakeHandle, FakeLib, GOGGLES3_INTERFACES)

SELECTOR = DeviceSelector(1, (1,))


def rndis_message(message_type, payload=b''):
    """One structurally whole RNDIS message for the framing tests."""
    return struct.pack('<2I', message_type, 8 + len(payload)) + payload


def make_transport(lib, selector=SELECTOR, receive_pool=4, **kwargs):
    received = []
    transport = UsbRndisTransport(
        lib=lib, selector=selector, receive_pool=receive_pool,
        on_message=lambda message, arrival: received.append((message, arrival)),
        now=lib.clock, **kwargs)
    return transport, received


class SelectionTest(unittest.TestCase):

    def test_selection_is_required_even_with_one_device(self):
        lib = FakeLib(devices=(FakeDevice(),))
        transport, _received = make_transport(lib, selector=None)
        with self.assertRaises(SelectionError) as caught:
            transport.open()
        message = str(caught.exception)
        self.assertIn('explicit device selection', message)
        self.assertIn('bus 1 port 1', message)

    def test_selector_must_exist_on_the_bus(self):
        lib = FakeLib(devices=(FakeDevice(),))
        transport, _received = make_transport(lib, selector=DeviceSelector(9, (7,)))
        with self.assertRaises(SelectionError) as caught:
            transport.open()
        self.assertIn('bus 9 port 7', str(caught.exception))
        self.assertIn('bus 1 port 1', str(caught.exception))     # what was found
        self.assertEqual(lib.opened, 0)                          # nothing opened

    def test_the_matching_device_is_the_one_opened(self):
        first, second = FakeDevice(bus=1, port_path=(1,)), FakeDevice(bus=1, port_path=(2,))
        lib = FakeLib(devices=(first, second))
        transport, _received = make_transport(lib, selector=DeviceSelector(1, (2,)))
        transport.open()
        try:
            self.assertIs(lib.opened_with, second)
        finally:
            transport.close()

    def test_only_the_dji_identity_is_a_candidate(self):
        foreign = FakeDevice(vendor_id=0x1234, product_id=0x5678)
        lib = FakeLib(devices=(foreign,))
        self.assertEqual(UsbRndisTransport.find_candidates(lib), ())
        transport, _received = make_transport(lib)
        with self.assertRaises(SelectionError) as caught:
            transport.open()
        self.assertIn('none', str(caught.exception))

    def test_the_identity_is_the_repositories(self):
        self.assertEqual(usb_transport.DJI_VENDOR_ID, duml.VID)
        self.assertEqual(usb_transport.DJI_PRODUCT_ID, duml.PID)

    def test_a_selector_matching_two_devices_is_refused(self):
        # the same bus and port twice is not real USB topology, but the guard
        # must refuse it rather than pick one
        twin_a, twin_b = FakeDevice(), FakeDevice()
        lib = FakeLib(devices=(twin_a, twin_b))
        transport, _received = make_transport(lib)
        with self.assertRaises(SelectionError) as caught:
            transport.open()
        self.assertIn('unambiguous', str(caught.exception))

    def test_wrong_selector_type_is_a_programming_error(self):
        lib = FakeLib()
        transport, _received = make_transport(lib, selector=(1, (1,)))
        with self.assertRaises(TypeError):
            transport.open()

    def test_selector_validation(self):
        with self.assertRaises(ValueError):
            DeviceSelector(-1, (1,))
        with self.assertRaises(ValueError):
            DeviceSelector(1, ())
        with self.assertRaises(ValueError):
            DeviceSelector(1, (300,))
        self.assertEqual(DeviceSelector(0, (0,)).place, 'bus 0 port 0')


class OpenTest(unittest.TestCase):

    def test_open_claims_control_then_data_and_starts_the_pool(self):
        lib = FakeLib()
        transport, _received = make_transport(lib, receive_pool=4)
        transport.open()
        try:
            self.assertEqual(lib.handle.claims, [0, 1])
            self.assertEqual(transport.control_interface, 0)
            self.assertEqual(transport.data_interface, 1)
            self.assertEqual(transport.bulk_in_endpoint, BULK_IN)
            self.assertEqual(transport.bulk_out_endpoint, BULK_OUT)
            self.assertEqual(len([t for t in lib.handle.transfers
                                  if t.in_flight]), 4)
            self.assertEqual(transport.stats.bulk_in_submitted, 4)
            self.assertTrue(transport.is_open)
        finally:
            transport.close()

    def test_a_configuration_change_during_claiming_fails_and_cleans_up(self):
        lib = FakeLib()
        lib.handle = FakeHandle(lib, None, configuration_after_claim=(1, 3))
        transport, _received = make_transport(lib)
        with self.assertRaises(TransportError) as caught:
            transport.open()
        self.assertIn('changed from 1 to 3', str(caught.exception))
        self.assertEqual(lib.handle.releases, [1, 0])   # both claimed, both back
        self.assertTrue(lib.handle.closed)
        self.assertEqual(lib.handle.transfers, [])      # pool never started

    def test_no_active_configuration_is_refused(self):
        lib = FakeLib()
        lib.handle = FakeHandle(lib, None, configuration=0)
        transport, _received = make_transport(lib)
        with self.assertRaises(TransportError) as caught:
            transport.open()
        self.assertIn('no active configuration', str(caught.exception))
        self.assertTrue(lib.handle.closed)

    def test_an_attached_kernel_driver_refuses_and_nothing_is_claimed(self):
        lib = FakeLib()
        lib.handle = FakeHandle(lib, None, kernel_active=(0,))
        transport, _received = make_transport(lib)
        with self.assertRaises(usb_transport.ClaimError) as caught:
            transport.open()
        message = str(caught.exception)
        self.assertIn('kernel driver holds interface 0', message)
        self.assertIn('never', message)               # never detaches
        self.assertEqual(lib.handle.claims, [])
        self.assertTrue(lib.handle.closed)

    def test_a_platform_that_cannot_probe_is_treated_as_no_driver(self):
        lib = FakeLib()
        lib.handle = FakeHandle(
            lib, None, probe_error=ln.LibUsbNotSupported('no probe', -12,
                                                         'NOT_SUPPORTED'))
        transport, _received = make_transport(lib)
        transport.open()
        try:
            self.assertEqual(lib.handle.claims, [0, 1])
        finally:
            transport.close()

    def test_a_busy_claim_reports_one_program_and_releases(self):
        lib = FakeLib()
        lib.handle = FakeHandle(lib, None, claim_error=(1, ln.ERROR_BUSY))
        transport, _received = make_transport(lib)
        with self.assertRaises(usb_transport.ClaimError) as caught:
            transport.open()
        message = str(caught.exception)
        self.assertIn('cannot claim interface 1', message)
        self.assertIn('one program', message)
        self.assertEqual(lib.handle.releases, [0])     # interface 0 goes back
        self.assertTrue(lib.handle.closed)

    def test_the_recorded_goggles_layout_is_claimed(self):
        # The recorded Goggles 3 configuration (issue #262 physical
        # observation): interface 0 is E0/01/03 with an interrupt IN endpoint,
        # interface 1 is 0A/00/00 (CDC Data) with the bulk pair, and the mass
        # storage (08/06/50) and vendor (FF/43/01) interfaces have bulk pairs
        # of their own. A rule that matched only the E0/01/03 triple refused
        # this device: the data interface is CDC Data.
        lib = FakeLib()
        lib.handle = FakeHandle(lib, None, interfaces=GOGGLES3_INTERFACES)
        transport, _received = make_transport(lib)
        transport.open()
        try:
            self.assertEqual(transport.control_interface, 0)
            self.assertEqual(transport.data_interface, 1)
            self.assertEqual(transport.bulk_in_endpoint, 0x82)
            self.assertEqual(transport.bulk_out_endpoint, 0x02)
            self.assertEqual(lib.handle.claims, [0, 1])   # nothing else claimed
        finally:
            transport.close()

    def test_a_missing_rndis_pair_lists_what_is_present(self):
        storage = ln.InterfaceInfo(number=4, alternate_setting=0,
                                   interface_class=0x08, interface_subclass=0x06,
                                   interface_protocol=0x50,
                                   endpoints=(ln.EndpointInfo(0x04, 0x02),
                                              ln.EndpointInfo(0x84, 0x02)))
        lib = FakeLib()
        lib.handle = FakeHandle(lib, None, interfaces=(storage,))
        transport, _received = make_transport(lib)
        with self.assertRaises(usb_transport.ClaimError) as caught:
            transport.open()
        message = str(caught.exception)
        self.assertIn('no RNDIS interface pair', message)
        self.assertIn('class 08/06/50', message)       # diagnostics, no strings

    def test_two_rndis_control_interfaces_refuse_to_guess(self):
        control_a = ln.InterfaceInfo(number=0, alternate_setting=0,
                                     interface_class=0xE0, interface_subclass=0x01,
                                     interface_protocol=0x03,
                                     endpoints=(ln.EndpointInfo(0x81, 0x03),))
        control_b = ln.InterfaceInfo(number=3, alternate_setting=0,
                                     interface_class=0xE0, interface_subclass=0x01,
                                     interface_protocol=0x03,
                                     endpoints=(ln.EndpointInfo(0x83, 0x03),))
        data = DEFAULT_INTERFACES[1]
        lib = FakeLib()
        lib.handle = FakeHandle(lib, None,
                                interfaces=(control_a, control_b, data))
        transport, _received = make_transport(lib)
        with self.assertRaises(usb_transport.ClaimError) as caught:
            transport.open()
        self.assertIn('two RNDIS control interfaces', str(caught.exception))

    def test_one_interface_claiming_both_roles_is_refused(self):
        both = ln.InterfaceInfo(number=0, alternate_setting=0,
                                interface_class=0xE0, interface_subclass=0x01,
                                interface_protocol=0x03,
                                endpoints=(ln.EndpointInfo(0x81, 0x03),
                                           ln.EndpointInfo(0x82, 0x02),
                                           ln.EndpointInfo(0x02, 0x02)))
        lib = FakeLib()
        lib.handle = FakeHandle(lib, None, interfaces=(both,))
        transport, _received = make_transport(lib)
        with self.assertRaises(usb_transport.ClaimError) as caught:
            transport.open()
        self.assertIn('both RNDIS control and data', str(caught.exception))

    def test_a_nonzero_data_altsetting_is_selected(self):
        empty_data = ln.InterfaceInfo(number=1, alternate_setting=0,
                                      interface_class=0xE0, interface_subclass=0x01,
                                      interface_protocol=0x03, endpoints=())
        full_data = ln.InterfaceInfo(number=1, alternate_setting=1,
                                     interface_class=0xE0, interface_subclass=0x01,
                                     interface_protocol=0x03,
                                     endpoints=(ln.EndpointInfo(BULK_IN, 0x02),
                                                ln.EndpointInfo(BULK_OUT, 0x02)))
        lib = FakeLib()
        lib.handle = FakeHandle(lib, None,
                                interfaces=(DEFAULT_INTERFACES[0],
                                            empty_data, full_data))
        transport, _received = make_transport(lib)
        transport.open()
        try:
            self.assertEqual(lib.handle.alt_settings, [(1, 1)])
        finally:
            transport.close()

    def test_open_twice_is_refused(self):
        lib = FakeLib()
        transport, _received = make_transport(lib)
        transport.open()
        try:
            with self.assertRaises(TransportError):
                transport.open()
        finally:
            transport.close()

    def test_pool_configuration_is_validated(self):
        lib = FakeLib()
        with self.assertRaises(ValueError):
            make_transport(lib, receive_pool=0)
        with self.assertRaises(ValueError):
            make_transport(lib, receive_transfer_size=8)


class ControlTest(unittest.TestCase):

    def setUp(self):
        self.lib = FakeLib()
        self.transport, self.received = make_transport(self.lib)
        self.transport.open()

    def tearDown(self):
        self.transport.close()

    def test_send_control_uses_send_encapsulated_command(self):
        message = rndis_message(0x00000002, b'\x01\x02\x03\x04')
        self.transport.send_control(message)
        bm, request, value, index, data, timeout = self.lib.handle.control_calls[-1]
        self.assertEqual((bm, request, value, index), (0x21, 0x00, 0, 0))
        self.assertEqual(data, message)
        self.assertEqual(timeout, usb_transport.CONTROL_TIMEOUT_MS)
        self.assertEqual(self.transport.stats.control_sent, 1)

    def test_send_control_rejects_non_bytes_and_empty(self):
        with self.assertRaises(TypeError):
            self.transport.send_control(bytearray(b'\x01'))
        with self.assertRaises(TransportError):
            self.transport.send_control(b'')

    def test_a_short_control_write_is_an_error(self):
        self.lib.handle.control_write_short = True
        with self.assertRaises(TransportError) as caught:
            self.transport.send_control(rndis_message(0x00000002, b'\x00' * 16))
        self.assertIn('sent', str(caught.exception))

    def test_receive_control_reads_get_encapsulated_response(self):
        self.lib.handle.control_in_queue.append(rndis_message(0x80000005, b'\x00' * 8))
        message = self.transport.receive_control()
        bm, request, value, index, length, timeout = self.lib.handle.control_calls[-1]
        self.assertEqual((bm, request, value, index), (0xA1, 0x01, 0, 0))
        # the control read has its own bound: the bulk receive size advertised
        # in INITIALIZE does not govern control transfers
        self.assertEqual(length, usb_transport.CONTROL_READ_SIZE)
        self.assertEqual(message, rndis_message(0x80000005, b'\x00' * 8))
        self.assertEqual(self.transport.stats.control_received, 1)

    def test_receive_control_trims_padding_to_the_declared_length(self):
        whole = rndis_message(0x80000005, b'\x00' * 8)
        self.lib.handle.control_in_queue.append(whole + b'\xaa\xbb')
        self.assertEqual(self.transport.receive_control(), whole)

    def test_no_pending_message_is_none(self):
        self.assertIsNone(self.transport.receive_control())
        self.assertEqual(self.transport.stats.control_empty, 1)

    def test_a_stall_counts_as_no_message(self):
        self.lib.handle.control_in_error = ln.LibUsbError(
            'stall', ln.ERROR_PIPE, 'PIPE')
        self.assertIsNone(self.transport.receive_control())
        self.assertEqual(self.transport.stats.control_stalls, 1)
        self.assertIsNone(self.transport.failure)

    def test_a_disconnect_on_control_fails_the_transport(self):
        self.lib.handle.control_in_error = ln.LibUsbError(
            'gone', ln.ERROR_NO_DEVICE, 'NO_DEVICE')
        with self.assertRaises(TransportError):
            self.transport.receive_control()
        self.assertIn('disconnected', self.transport.failure)

    def test_a_short_control_response_is_returned_raw_and_counted(self):
        self.lib.handle.control_in_queue.append(b'\x05\x00')
        self.assertEqual(self.transport.receive_control(), b'\x05\x00')
        self.assertEqual(self.transport.stats.control_anomalies, 1)


class BulkTest(unittest.TestCase):

    def setUp(self):
        self.lib = FakeLib()
        self.transport, self.received = make_transport(self.lib, receive_pool=3)
        self.transport.open()

    def tearDown(self):
        self.transport.close()

    def pump(self):
        self.transport.pump(0.0)

    def test_a_message_split_across_transfers_arrives_whole(self):
        message = rndis_message(0x00000004, bytes(range(40)))
        self.lib.handle.deliver(message[:20])
        self.pump()
        self.assertEqual(self.received, [])
        self.lib.handle.deliver(message[20:])
        self.pump()
        self.assertEqual(len(self.received), 1)
        self.assertEqual(self.received[0][0], message)
        self.assertIsInstance(self.received[0][1], float)
        self.assertEqual(self.transport.stats.messages, 1)

    def test_several_messages_in_one_transfer_arrive_in_order(self):
        first = rndis_message(0x00000004, b'one')
        second = rndis_message(0x80000005, b'two')
        self.lib.handle.deliver(first + second)
        self.pump()
        self.assertEqual([m for m, _a in self.received], [first, second])
        self.assertEqual(self.transport.stats.messages, 2)

    def test_every_transfer_is_resubmitted_after_use(self):
        before = self.transport.stats.bulk_in_submitted
        self.lib.handle.deliver(rndis_message(0x00000004, b'x'))
        self.pump()
        after = self.transport.stats.bulk_in_submitted
        self.assertEqual(after, before + 1)
        self.assertEqual(len([t for t in self.lib.handle.transfers if t.in_flight]),
                         3)

    def test_a_framing_error_stops_the_transport_and_loses_no_silence(self):
        broken = struct.pack('<2I', 0x00000004, 0xFFFF)   # over the message bound
        self.lib.handle.deliver(broken)
        self.pump()
        self.assertIsNotNone(self.transport.failure)
        self.assertIn('framing error', self.transport.failure)
        self.assertEqual(self.transport.stats.framing_errors, 1)
        events_before = self.lib.events_calls
        self.transport.pump(0.0)                          # dead link does nothing
        self.assertEqual(self.lib.events_calls, events_before)

    def test_a_timeout_completes_and_resubmits(self):
        self.assertTrue(self.lib.handle.complete_next(ln.TRANSFER_TIMED_OUT))
        self.pump()
        stats = self.transport.stats
        self.assertEqual(stats.bulk_in_timeouts, 1)
        self.assertIsNone(self.transport.failure)
        self.assertEqual(len([t for t in self.lib.handle.transfers if t.in_flight]),
                         3)

    def test_a_stall_status_fails_the_transport(self):
        self.assertTrue(self.lib.handle.complete_next(ln.TRANSFER_STALL))
        self.pump()
        self.assertIn('stall', self.transport.failure)
        self.assertEqual(len([t for t in self.lib.handle.transfers if t.in_flight]),
                         2)                               # no resubmit

    def test_an_event_handling_error_fails_the_transport(self):
        self.lib.events_error = ln.LibUsbError('poll failed', ln.ERROR_OTHER, 'OTHER')
        self.transport.pump(0.0)
        self.assertIn('event handling failed', self.transport.failure)

    def test_bulk_send_counts_and_guards(self):
        self.transport.send_bulk(rndis_message(0x00000001, b'frame'))
        self.assertEqual(self.lib.handle.bulk_out[-1],
                         rndis_message(0x00000001, b'frame'))
        self.assertEqual(self.transport.stats.bulk_out_sent, 1)
        with self.assertRaises(TransportError):
            self.transport.send_bulk(b'')
        with self.assertRaises(TransportError):
            self.transport.send_bulk(b'x' * (usb_transport.MAX_BULK_OUT_BYTES + 1))
        with self.assertRaises(TypeError):
            self.transport.send_bulk([1, 2])

    def test_bulk_send_disconnect_fails_the_transport(self):
        self.lib.handle.bulk_write_error = ln.LibUsbError(
            'gone', ln.ERROR_NO_DEVICE, 'NO_DEVICE')
        with self.assertRaises(TransportError):
            self.transport.send_bulk(rndis_message(0x00000001, b'x'))
        self.assertIn('disconnected', self.transport.failure)


class BoundaryStrayRecoveryTest(unittest.TestCase):
    """Finding from physical testing on real hardware: one trailing stray byte at a validated
    USB transfer boundary. The narrowest recovery (exactly one pending byte, a valid
    new-transfer PACKET_MSG header that frames a whole message) is counted and
    observable; every ambiguous/truncated/malformed case keeps the strict fatal
    contract, and legitimate fragmented messages are never mistaken for padding.
    """

    def setUp(self):
        self.lib = FakeLib()
        self.transport, self.received = make_transport(self.lib, receive_pool=3)
        self.transport.open()

    def tearDown(self):
        self.transport.close()

    def pump(self):
        self.transport.pump(0.0)

    def deliver(self, data):
        self.lib.handle.deliver(data)
        self.pump()

    def test_captured_anomaly_one_stray_byte_after_a_complete_message(self):
        # The observed device quirk: a complete 512-byte PACKET_MSG + one non-zero
        # trailing byte (0x1d), then a transfer beginning at a valid 1558-byte message.
        msg_a = rndis_message(0x00000001, b'A' * 504)      # 512 bytes
        msg_b = rndis_message(0x00000001, b'B' * 1550)     # 1558 bytes
        self.assertEqual(len(msg_a), 512)
        self.deliver(msg_a + b'\x1d')                      # 513-byte transfer
        self.assertEqual([m for m, _ in self.received], [msg_a])
        self.assertIsNone(self.transport.failure)
        self.deliver(msg_b)                                # next transfer, valid boundary
        self.assertEqual([m for m, _ in self.received], [msg_a, msg_b])
        self.assertIsNone(self.transport.failure)
        stats = self.transport.stats
        self.assertEqual(stats.framing_resyncs, 1)
        self.assertEqual(stats.framing_skipped_bytes, 1)
        self.assertEqual(stats.framing_errors, 0)
        self.assertEqual(stats.messages, 2)

    def test_a_zero_trailing_byte_is_recovered_by_the_same_boundary_rule(self):
        # Documented zero-padding kind: the rule is boundary-based, not value-based.
        msg_a = rndis_message(0x00000001, b'A' * 100)
        msg_b = rndis_message(0x00000001, b'B' * 100)
        self.deliver(msg_a + b'\x00')
        self.deliver(msg_b)
        self.assertEqual([m for m, _ in self.received], [msg_a, msg_b])
        self.assertEqual(self.transport.stats.framing_resyncs, 1)
        self.assertIsNone(self.transport.failure)

    def test_a_fragmented_header_is_not_mistaken_for_padding(self):
        # A legitimate message whose 8-byte header is split across transfers: the
        # 4-byte pending combines with the next transfer into a VALID header, so no
        # FramingError arises and no recovery is invoked.
        msg = rndis_message(0x00000001, b'X' * 100)
        self.deliver(msg[:4])
        self.assertEqual(self.received, [])
        self.deliver(msg[4:])
        self.assertEqual([m for m, _ in self.received], [msg])
        self.assertEqual(self.transport.stats.framing_resyncs, 0)
        self.assertIsNone(self.transport.failure)

    def test_a_fragmented_body_is_not_mistaken_for_padding(self):
        msg = rndis_message(0x00000001, b'X' * 200)
        self.deliver(msg[:50])
        self.assertEqual(self.received, [])
        self.deliver(msg[50:])
        self.assertEqual([m for m, _ in self.received], [msg])
        self.assertEqual(self.transport.stats.framing_resyncs, 0)
        self.assertIsNone(self.transport.failure)

    def test_aggregated_messages_in_one_transfer_are_normal(self):
        first = rndis_message(0x00000001, b'one')
        second = rndis_message(0x00000001, b'two')
        self.deliver(first + second)
        self.assertEqual([m for m, _ in self.received], [first, second])
        self.assertEqual(self.transport.stats.framing_resyncs, 0)

    def test_a_malformed_length_midstream_still_fatal(self):
        msg_a = rndis_message(0x00000001, b'A' * 100)
        self.deliver(msg_a)
        broken = struct.pack('<2I', 0x00000001, 0xFFFF)    # over the bound, pending empty
        self.deliver(broken)
        self.assertIsNotNone(self.transport.failure)
        self.assertIn('framing error', self.transport.failure)
        self.assertEqual(self.transport.stats.framing_errors, 1)
        self.assertEqual(self.transport.stats.framing_resyncs, 0)

    def test_a_truncated_message_is_held_pending_not_fatal(self):
        trunc = struct.pack('<2I', 0x00000001, 500) + b'x' * 92   # declares 500, has 100
        self.deliver(trunc)
        self.assertEqual(self.received, [])
        self.assertIsNone(self.transport.failure)
        self.assertEqual(self.transport.stats.framing_resyncs, 0)

    def test_misleading_header_like_payload_does_not_trigger_recovery(self):
        # Bytes inside a message body that look like a header are consumed by the
        # declared MessageLength; they never reach the framing as a header.
        evil = rndis_message(0x00000001, b'\x01\x00\x00\x00\x00\x02\x00\x00' + b'Z' * 100)
        msg_b = rndis_message(0x00000001, b'B' * 100)
        self.deliver(evil)
        self.deliver(msg_b)
        self.assertEqual([m for m, _ in self.received], [evil, msg_b])
        self.assertEqual(self.transport.stats.framing_resyncs, 0)
        self.assertIsNone(self.transport.failure)

    def test_a_stray_with_an_ambiguous_next_transfer_is_fatal(self):
        msg_a = rndis_message(0x00000001, b'A' * 100)
        msg_b = rndis_message(0x00000001, b'B' * 100)
        self.deliver(msg_a + b'\x1d')                      # pending = 1 stray byte
        self.deliver(b'\x1d' + msg_b[1:])                  # next transfer NOT a valid header
        self.assertIsNotNone(self.transport.failure)
        self.assertEqual(self.transport.stats.framing_errors, 1)
        self.assertEqual(self.transport.stats.framing_resyncs, 0)

    def test_two_stray_bytes_are_not_recovered_narrowest_rule(self):
        # The recovery is exactly one byte (the observed anomaly); it does not
        # generalise to discarding several bytes.
        msg_a = rndis_message(0x00000001, b'A' * 100)
        msg_b = rndis_message(0x00000001, b'B' * 100)
        self.deliver(msg_a + b'\x1d\x1d')                  # pending = 2 bytes
        self.deliver(msg_b)
        self.assertIsNotNone(self.transport.failure)
        self.assertEqual(self.transport.stats.framing_errors, 1)
        self.assertEqual(self.transport.stats.framing_resyncs, 0)

    def test_a_stray_with_a_partial_next_message_is_fatal(self):
        # The new transfer must frame a whole message; a partial message is ambiguous.
        msg_a = rndis_message(0x00000001, b'A' * 100)
        partial = struct.pack('<2I', 0x00000001, 500) + b'x' * 92
        self.deliver(msg_a + b'\x1d')
        self.deliver(partial)                              # valid header but no whole message
        self.assertIsNotNone(self.transport.failure)
        self.assertEqual(self.transport.stats.framing_errors, 1)
        self.assertEqual(self.transport.stats.framing_resyncs, 0)


class LifecycleTest(unittest.TestCase):

    def test_close_cancels_reaps_frees_and_releases_in_order(self):
        lib = FakeLib()
        transport, _received = make_transport(lib, receive_pool=4)
        transport.open()
        transport.close()
        handle = lib.handle
        self.assertEqual([t.state for t in handle.transfers], ['freed'] * 4)
        self.assertEqual(transport.stats.transfers_freed, 4)
        self.assertEqual(transport.stats.bulk_in_cancelled, 4)
        self.assertEqual(handle.releases, [1, 0])         # data back first
        self.assertTrue(handle.closed)
        self.assertFalse(transport.reap_incomplete)
        self.assertIsNone(transport.failure)

    def test_close_is_idempotent(self):
        lib = FakeLib()
        transport, _received = make_transport(lib)
        transport.open()
        transport.close()
        releases_after_first = list(lib.handle.releases)
        transport.close()
        self.assertEqual(lib.handle.releases, releases_after_first)

    def test_an_unreapable_cancel_is_reported_never_forced(self):
        lib = FakeLib()
        lib.handle = FakeHandle(lib, None, cancel_never_completes=True)
        transport, _received = make_transport(lib, receive_pool=2)
        transport.open()
        transport.close()
        self.assertTrue(transport.reap_incomplete)
        self.assertEqual(transport.stats.transfers_freed, 0)
        self.assertEqual([t.state for t in lib.handle.transfers],
                         ['submitted', 'submitted'])      # never freed in flight
        # the handle is not closed underneath transfers that are still in
        # flight; the process exit reaps both
        self.assertFalse(lib.handle.closed)
        self.assertEqual(lib.handle.releases, [])

    def test_a_partial_open_failure_releases_everything(self):
        # the pool submit fails on the second transfer: open() must unwind
        lib = FakeLib()
        lib.handle = FakeHandle(lib, None)
        transport, _received = make_transport(lib, receive_pool=3)
        original_submit = lib.handle.submit_receive
        calls = {'n': 0}

        def fail_second(endpoint, size, timeout, callback):
            calls['n'] += 1
            if calls['n'] == 2:
                lib.handle.submit_error = ln.ERROR_NO_MEM
            return original_submit(endpoint, size, timeout, callback)

        lib.handle.submit_receive = fail_second
        with self.assertRaises(TransportError):
            transport.open()
        # the first transfer was submitted and the second allocated: both must be
        # freed, both interfaces released, the handle closed, the third never made
        self.assertEqual([t.state for t in lib.handle.transfers],
                         ['freed', 'freed'])
        self.assertEqual(lib.handle.releases, [1, 0])
        self.assertTrue(lib.handle.closed)
        self.assertFalse(transport.is_open)

    def test_operations_after_close_raise(self):
        lib = FakeLib()
        transport, _received = make_transport(lib)
        transport.open()
        transport.close()
        with self.assertRaises(TransportError):
            transport.pump(0.0)
        with self.assertRaises(TransportError):
            transport.send_control(rndis_message(0x00000002, b'\x00' * 16))
        with self.assertRaises(TransportError):
            transport.send_bulk(rndis_message(0x00000001, b'x'))
        with self.assertRaises(TransportError):
            transport.receive_control()

    def test_close_before_open_is_safe(self):
        lib = FakeLib()
        transport, _received = make_transport(lib)
        transport.close()
        self.assertTrue(transport._closed)
        with self.assertRaises(TransportError):
            transport.open()


class AccountingTest(unittest.TestCase):

    def test_every_submitted_transfer_is_accounted_for(self):
        """The invariant of the physical #262 feasibility run, against fakes:
        submitted == completed + timed out + cancelled, with nothing lost."""
        lib = FakeLib()
        transport, _received = make_transport(lib, receive_pool=5)
        transport.open()
        for index in range(12):
            lib.handle.deliver(rndis_message(0x00000004, bytes([index])))
            transport.pump(0.0)
        for _index in range(3):
            lib.handle.complete_next(ln.TRANSFER_TIMED_OUT)
            transport.pump(0.0)
        transport.close()
        stats = transport.stats
        self.assertEqual(stats.bulk_in_submitted,
                         stats.bulk_in_completed + stats.bulk_in_timeouts
                         + stats.bulk_in_cancelled)
        self.assertEqual(stats.bulk_in_completed, 12)
        self.assertEqual(stats.bulk_in_timeouts, 3)
        self.assertEqual(stats.bulk_in_cancelled, 5)
        self.assertEqual(stats.messages, 12)
        self.assertEqual(stats.bulk_bytes_in,
                         sum(8 + 1 for _ in range(12)))


if __name__ == '__main__':
    unittest.main()
