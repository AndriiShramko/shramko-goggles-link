"""usb_transport against the real native binding, over the C-boundary double.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

Earlier verification of this transport ran against a Python-level fake which
did not represent the real ``libusb_native`` surface - the fake had an
``events()`` method the real class lacked, and its ``submit_receive`` returned a
fake where the real one was broken - so defects in the binding itself passed the
whole suite. This module closes that gap: every test here runs
``UsbRndisTransport`` on top of the real ``LibUsb`` / ``UsbHandle`` /
``AsyncTransfer`` classes, with ``tests/fake_libusb_dll.py`` standing in only
for the C library beneath them. The interface layout is the recorded Goggles 3
configuration, so the discovery rule is tested against what the hardware
actually reports.

``FakeSurfaceContractTest`` additionally pins the fake in ``fake_usb.py`` to the
same duck-typed surface the real classes expose, so the two cannot drift apart
again unnoticed.

Nothing here opens a device, enumerates a bus or loads libusb.
"""
import struct
import sys
import unittest
from pathlib import Path

_HERE = Path(__file__).resolve().parent
for _sub in (_HERE, _HERE.parent / 'tools' / 'goggles-recv'):
    if str(_sub) not in sys.path:
        sys.path.insert(0, str(_sub))

import libusb_native as ln  # noqa: E402
import usb_transport  # noqa: E402
from fake_libusb_dll import FakeLibUsbDll, FakeUsbDevice  # noqa: E402
from fake_usb import (FakeHandle, FakeLib, FakeTransfer,  # noqa: E402
                      GOGGLES3_INTERFACES)
from usb_transport import DeviceSelector, UsbRndisTransport  # noqa: E402


def rndis_message(message_type, payload=b''):
    """One structurally whole RNDIS message for the framing tests."""
    return struct.pack('<2I', message_type, 8 + len(payload)) + payload


DEFAULT_SELECTOR = object()


def build(dll, selector=DEFAULT_SELECTOR, receive_pool=4, **kwargs):
    """A real LibUsb context over the double, and one transport wired to it.

    ``selector=None`` means 'no selector at all' (the selection-refusal path).
    """
    if selector is DEFAULT_SELECTOR:
        selector = DeviceSelector(1, (1,))
    lib = ln.LibUsb(dll, version=(1, 0, 30))
    received = []
    transport = UsbRndisTransport(
        lib=lib,
        selector=selector,
        receive_pool=receive_pool,
        on_message=lambda message, arrival: received.append((message, arrival)),
        now=dll.clock, **kwargs)
    return lib, transport, received


class NativeOpenTest(unittest.TestCase):
    """Selection, discovery and claiming through the real binding."""

    def setUp(self):
        self.dll = FakeLibUsbDll()
        self.lib, self.transport, _received = build(self.dll)

    def tearDown(self):
        self.transport.close()
        if self.lib._handles:
            for handle in list(self.lib._handles):
                handle.close()
        self.lib.close()

    def test_the_recorded_goggles_configuration_is_claimed(self):
        # interface 0 is E0/01/03 with interrupt IN (control), interface 1 is
        # 0A/00/00 CDC Data with the bulk pair (data); a rule that matched only
        # E0/01/03 refused this device
        self.transport.open()
        self.assertEqual(self.transport.control_interface, 0)
        self.assertEqual(self.transport.data_interface, 1)
        self.assertEqual(self.transport.bulk_in_endpoint, 0x82)
        self.assertEqual(self.transport.bulk_out_endpoint, 0x02)
        self.assertEqual(self.dll.claims, [0, 1])
        self.assertEqual(self.dll.alt_settings, [])

    def test_bulk_pairs_of_mass_storage_and_vendor_are_never_claimed(self):
        # the recorded configuration has bulk pairs on 08/06/50 and FF/43/01
        # interfaces too; claiming must stop at interfaces 0 and 1
        self.transport.open()
        self.assertNotIn(2, self.dll.claims)
        self.assertNotIn(3, self.dll.claims)
        self.assertEqual(set(self.dll.claims), {0, 1})

    def test_a_second_data_class_interface_is_refused_not_guessed(self):
        extra = ln.InterfaceInfo(number=4, alternate_setting=0,
                                 interface_class=0x0A, interface_subclass=0x00,
                                 interface_protocol=0x00,
                                 endpoints=(ln.EndpointInfo(0x86, 0x02),
                                            ln.EndpointInfo(0x06, 0x02)))
        self.dll = FakeLibUsbDll(devices=(FakeUsbDevice(
            interfaces=GOGGLES3_INTERFACES + (extra,)),))
        self.lib, self.transport, _received = build(self.dll)
        with self.assertRaises(usb_transport.ClaimError) as caught:
            self.transport.open()
        self.assertIn('two RNDIS data interfaces', str(caught.exception))
        self.assertEqual(self.dll.claims, [])

    def test_selection_never_guesses_with_two_dji_devices(self):
        self.dll = FakeLibUsbDll(devices=(FakeUsbDevice(bus=1, port_path=(1,)),
                                          FakeUsbDevice(bus=1, port_path=(2,))))
        self.lib, self.transport, _received = build(self.dll, selector=None)
        with self.assertRaises(usb_transport.SelectionError) as caught:
            self.transport.open()
        self.assertIn('explicit device selection', str(caught.exception))
        self.assertEqual(self.dll.opened, [])

    def test_the_selected_device_is_exactly_the_one_opened(self):
        self.dll = FakeLibUsbDll(devices=(FakeUsbDevice(bus=1, port_path=(1,)),
                                          FakeUsbDevice(bus=1, port_path=(2,))))
        self.lib, self.transport, _received = build(
            self.dll, selector=DeviceSelector(1, (2,)))
        self.transport.open()
        self.assertEqual([device.port_path for device in self.dll.opened], [(2,)])

    def test_a_configuration_change_while_claiming_unwinds(self):
        self.dll = FakeLibUsbDll(devices=(FakeUsbDevice(
            configuration_after_claim=(1, 3)),))
        self.lib, self.transport, _received = build(self.dll)
        with self.assertRaises(usb_transport.TransportError) as caught:
            self.transport.open()
        self.assertIn('changed from 1 to 3', str(caught.exception))
        self.assertEqual(self.dll.releases, [1, 0])
        self.assertEqual(len(self.dll.handles_open), 0)


class NativePumpTest(unittest.TestCase):
    """The data path through real AsyncTransfer objects and real callbacks."""

    def setUp(self):
        self.dll = FakeLibUsbDll()
        self.lib, self.transport, self.received = build(self.dll)
        self.transport.open()

    def tearDown(self):
        self.transport.close()
        try:
            self.lib.close()
        except ln.LibUsbError:
            pass     # an event loop that cannot run cannot reap; see the
                     # event-failure test, which asserts that outcome

    def pump(self):
        self.transport.pump(0.0)

    def test_a_bulk_message_arrives_through_the_real_transfer_path(self):
        message = rndis_message(0x00000001, b'frame-bytes')
        self.assertTrue(self.dll.deliver(message))
        self.pump()
        self.assertEqual([m for m, _a in self.received], [message])
        self.assertIsInstance(self.received[0][1], float)
        self.assertEqual(self.transport.stats.bulk_bytes_in, len(message))

    def test_a_message_split_across_transfers_arrives_whole(self):
        message = rndis_message(0x00000001, bytes(range(30)))
        self.assertTrue(self.dll.deliver(message[:12]))
        self.pump()
        self.assertEqual(self.received, [])
        self.assertTrue(self.dll.deliver(message[12:]))
        self.pump()
        self.assertEqual([m for m, _a in self.received], [message])

    def test_every_transfer_is_resubmitted_after_a_completion(self):
        self.assertTrue(self.dll.deliver(rndis_message(0x00000001, b'x')))
        self.pump()
        self.assertEqual(self.transport.stats.bulk_in_completed, 1)
        self.assertEqual(len(self.dll.transfers_live), 4)   # pool stays full

    def test_a_framing_error_stops_the_transport(self):
        self.assertTrue(self.dll.deliver(struct.pack('<2I', 0x00000001, 0xFFFF)))
        self.pump()
        self.assertIn('framing error', self.transport.failure)
        self.assertEqual(self.transport.stats.framing_errors, 1)

    def test_an_event_loop_failure_fails_the_transport(self):
        self.dll.events_error = ln.ERROR_OTHER
        self.pump()
        self.assertIn('event handling failed', self.transport.failure)
        # a broken event loop cannot complete cancelled transfers, so close()
        # must report the incomplete reap and leave the handle alone (R1)
        self.transport.close()
        self.assertTrue(self.transport.reap_incomplete)
        self.assertEqual(self.dll.closed, [])

    def test_a_disconnect_on_the_control_channel_is_reported(self):
        self.dll.control_in_error = ln.ERROR_NO_DEVICE
        with self.assertRaises(usb_transport.TransportError):
            self.transport.receive_control()
        self.assertIn('disconnected', self.transport.failure)


class NativeCloseTest(unittest.TestCase):
    """Ownership, cancellation and outstanding-transfer lifetime."""

    def setUp(self):
        self.dll = FakeLibUsbDll()
        self.lib, self.transport, _received = build(self.dll)

    def tearDown(self):
        self.transport.close()
        try:
            self.lib.close()
        except ln.LibUsbError:
            pass        # the R1 test deliberately leaves a handle unreaped

    def test_close_cancels_reaps_frees_releases_and_closes_in_order(self):
        self.transport.open()
        self.transport.close()
        self.assertFalse(self.transport.reap_incomplete)
        self.assertEqual(self.transport.stats.bulk_in_cancelled, 4)
        self.assertEqual(self.transport.stats.transfers_freed, 4)
        self.assertEqual(self.dll.transfers_live, [])       # nothing in flight
        self.assertEqual(self.dll.releases, [1, 0])         # data first, then control
        self.assertEqual(len(self.dll.closed), 1)            # the handle is closed
        self.lib.close()                                     # the context can now go

    def test_a_handle_with_outstanding_transfers_is_never_closed(self):
        # closing the handle in a finally even when the reap bound expired was
        # a defect: libusb_close with transfers in flight is the exact dangerous
        # condition the module promises to avoid
        self.dll.cancel_never_completes = True
        self.transport.open()
        self.transport.close()
        self.assertTrue(self.transport.reap_incomplete)
        self.assertEqual(self.transport.stats.transfers_freed, 0)
        self.assertEqual(len(self.dll.transfers_live), 4)    # still outstanding
        self.assertEqual(self.dll.releases, [])              # and still claimed
        self.assertEqual(self.dll.closed, [])                # the handle stays open
        with self.assertRaises(ln.LibUsbError):
            self.lib.close()                                 # so the context cannot go

    def test_close_is_idempotent_through_the_real_binding(self):
        self.transport.open()
        self.transport.close()
        self.transport.close()
        self.assertEqual(len(self.dll.closed), 1)
        self.assertEqual(self.dll.releases, [1, 0])

    def test_a_pool_that_cannot_start_unwinds_everything(self):
        self.dll.submit_fail_on_call = 2
        with self.assertRaises(usb_transport.TransportError):
            self.transport.open()
        self.assertEqual(len(self.dll.transfers_live), 0)     # both freed
        self.assertEqual(self.dll.releases, [1, 0])
        self.assertEqual(len(self.dll.handles_open), 0)
        self.assertFalse(self.transport.is_open)


class NativeAccountingTest(unittest.TestCase):

    def test_every_submitted_transfer_is_accounted_for(self):
        dll = FakeLibUsbDll()
        lib, transport, _received = build(dll, receive_pool=5)
        transport.open()
        for index in range(12):
            dll.deliver(rndis_message(0x00000004, bytes([index])))
            transport.pump(0.0)
        for _index in range(3):
            dll.complete_next(ln.TRANSFER_TIMED_OUT)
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
        self.assertEqual(len(dll.transfers_live), 0)
        lib.close()


class FakeSurfaceContractTest(unittest.TestCase):
    """The Python-level fake and the real binding expose the same contract.

    ``usb_transport`` is tested against both. If either side drifts - an
    ``events()`` method on the fake that the real class lacks was exactly how
    binding defects hid from the fake-level suite once - this test names the
    mismatch instead of letting the fake hide it. The lists below are the
    surface ``usb_transport`` uses; anything else on the fakes must be a listed
    test-side driver.
    """

    LIB_SURFACE = ('devices', 'open', 'events', 'close')
    HANDLE_SURFACE = ('claim_interface', 'release_interface', 'kernel_driver_active',
                       'get_configuration', 'set_interface_alt_setting',
                       'active_interfaces', 'control_transfer', 'bulk_write',
                       'submit_receive', 'close')
    TRANSFER_SURFACE = ('on_complete', 'endpoint', 'state', 'in_flight',
                        'submit', 'cancel', 'free')
    FAKE_DRIVERS = {
        FakeLib: ('clock',),
        FakeHandle: ('deliver', 'complete_next'),
        FakeTransfer: ('fire',),
    }

    def setUp(self):
        self.dll = FakeLibUsbDll()
        self.lib = ln.LibUsb(self.dll, version=(1, 0, 30))
        self.handle = self.lib.open(self.lib.devices()[0])
        self.transfer = self.handle.submit_receive(0x82, 8, 0, None)
        self.fake_lib = FakeLib()
        self.fake_handle = FakeHandle(self.fake_lib, None)
        self.fake_transfer = FakeTransfer(self.fake_handle, 0x82, 8, 0, None)

    def tearDown(self):
        self.transfer.free()
        self.handle.close()
        self.lib.close()

    def test_the_context_surface_matches(self):
        for name in self.LIB_SURFACE:
            self.assertTrue(callable(getattr(self.lib, name, None)),
                            'LibUsb is missing %s' % name)
            self.assertTrue(callable(getattr(self.fake_lib, name, None)),
                            'FakeLib is missing %s' % name)

    def test_the_handle_surface_matches(self):
        for name in self.HANDLE_SURFACE:
            self.assertTrue(hasattr(self.handle, name),
                            'UsbHandle is missing %s' % name)
            self.assertTrue(hasattr(self.fake_handle, name),
                            'FakeHandle is missing %s' % name)

    def test_the_transfer_surface_matches(self):
        for name in self.TRANSFER_SURFACE:
            self.assertTrue(hasattr(self.transfer, name),
                            'AsyncTransfer is missing %s' % name)
            self.assertTrue(hasattr(self.fake_transfer, name),
                            'FakeTransfer is missing %s' % name)

    def test_the_fake_has_no_undocumented_surface(self):
        documented = {
            FakeLib: self.LIB_SURFACE + self.FAKE_DRIVERS[FakeLib],
            FakeHandle: self.HANDLE_SURFACE + self.FAKE_DRIVERS[FakeHandle],
            FakeTransfer: self.TRANSFER_SURFACE + self.FAKE_DRIVERS[FakeTransfer],
        }
        for fake, surface in documented.items():
            public = {name for name in vars(fake)
                      if not name.startswith('_')}
            self.assertEqual(public - set(surface), set(),
                             '%s grew undocumented surface' % fake.__name__)


if __name__ == '__main__':
    unittest.main()
