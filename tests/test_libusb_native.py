"""Device-free tests for the libusb binding: struct pins, version gate, lifecycle.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

The struct sizes and offsets are the values measured from libusb.h with a C
offsetof probe on this machine (see VERIFICATION.md of the #262 transport job):
a ctypes layout that drifts from the header would corrupt memory on a real bus,
so the numbers are pinned as literals. No test loads a real library.

The tests run the binding's own classes (``LibUsb``, ``UsbHandle``,
``AsyncTransfer``) for real and stand in only for the C library beneath them:
``tests/fake_libusb_dll.py`` is a faithful fake at the C boundary (raw pointer
writes, real transfer structs, real ctypes callbacks), so a wrong pointer type,
a wrong callback field type, a missing method or a wrong object handed to a
transfer fails here exactly as it would against a real libusb. The regression
tests at the bottom pin the defects an earlier revision of this binding was
found to carry (wrong out-pointer for the config descriptor, no event-loop
method, the wrong object handed to an async transfer, an incompatible callback
field type).
"""
import ctypes
import os
import sys
import unittest
from pathlib import Path

_HERE = Path(__file__).resolve().parent
for _sub in (_HERE, _HERE.parent / 'tools' / 'goggles-recv'):
    if str(_sub) not in sys.path:
        sys.path.insert(0, str(_sub))

import libusb_native as ln  # noqa: E402
from fake_libusb_dll import FakeLibUsbDll  # noqa: E402


def _make_cdll(version=(1, 0, 30), overrides=None, missing=(), calls=None):
    """A fake CDLL with every bound symbol; overrides give specific behaviour."""
    overrides = dict(overrides or {})
    overrides.setdefault('libusb_get_version',
                         lambda *args: _version_ptr(*version))
    calls = [] if calls is None else calls
    cdll = type('FakeCDLL', (), {})()
    for name in ln._SIGNATURES:
        if name in missing:
            continue

        def make(name):
            def function(*args):
                calls.append((name, args))
                if name in overrides:
                    return overrides[name](*args)
                return 0
            return function

        setattr(cdll, name, make(name))
    return cdll, calls


def _version_ptr(major, minor, micro):
    value = ln._LibUsbVersion()
    value.major, value.minor, value.micro = major, minor, micro
    return ctypes.pointer(value)


class StructLayoutTest(unittest.TestCase):
    """Pins to libusb.h (C probe output, libusb 1.0.x ABI)."""

    def test_transfer_layout_matches_the_header(self):
        self.assertEqual(ctypes.sizeof(ln._Transfer), 64)
        self.assertEqual(ln._Transfer.dev_handle.offset, 0)
        self.assertEqual(ln._Transfer.flags.offset, 8)
        self.assertEqual(ln._Transfer.endpoint.offset, 9)
        self.assertEqual(ln._Transfer.type.offset, 10)
        self.assertEqual(ln._Transfer.timeout.offset, 12)
        self.assertEqual(ln._Transfer.status.offset, 16)
        self.assertEqual(ln._Transfer.length.offset, 20)
        self.assertEqual(ln._Transfer.actual_length.offset, 24)
        self.assertEqual(ln._Transfer.callback.offset, 32)
        self.assertEqual(ln._Transfer.user_data.offset, 40)
        self.assertEqual(ln._Transfer.buffer.offset, 48)
        self.assertEqual(ln._Transfer.num_iso_packets.offset, 56)

    def test_descriptor_layouts_match_the_header(self):
        self.assertEqual(ctypes.sizeof(ln._LibUsbVersion), 24)
        self.assertEqual(ctypes.sizeof(ln._DeviceDescriptor), 18)
        self.assertEqual(ln._DeviceDescriptor.idVendor.offset, 8)
        self.assertEqual(ln._DeviceDescriptor.idProduct.offset, 10)
        self.assertEqual(ctypes.sizeof(ln._EndpointDescriptor), 32)
        self.assertEqual(ctypes.sizeof(ln._InterfaceDescriptor), 40)
        self.assertEqual(ln._InterfaceDescriptor.endpoint.offset, 16)
        self.assertEqual(ctypes.sizeof(ln._Interface), 16)
        self.assertEqual(ctypes.sizeof(ln._ConfigDescriptor), 40)
        self.assertEqual(ln._ConfigDescriptor.interface.offset, 16)
        if os.name != 'nt':     # struct timeval: 16 on macOS and LP64 Unix, 8 on Windows
            self.assertEqual(ctypes.sizeof(ln._TimeVal), 16)

    def test_every_bound_symbol_declares_its_signature(self):
        for name, (argtypes, restype) in ln._SIGNATURES.items():
            self.assertTrue(name.startswith('libusb_'), name)
            self.assertIsInstance(argtypes, list)


class ErrorNamingTest(unittest.TestCase):

    def test_status_names_cover_the_transfer_states(self):
        self.assertEqual(ln.transfer_status_name(ln.TRANSFER_COMPLETED), 'completed')
        self.assertEqual(ln.transfer_status_name(ln.TRANSFER_TIMED_OUT), 'timed_out')
        self.assertEqual(ln.transfer_status_name(ln.TRANSFER_NO_DEVICE), 'no_device')
        self.assertEqual(ln.transfer_status_name(42), 'status_42')

    def test_errors_carry_code_and_name(self):
        error = ln.LibUsbError('claim failed', ln.ERROR_BUSY, 'BUSY')
        self.assertEqual(error.code, ln.ERROR_BUSY)
        self.assertEqual(error.name, 'BUSY')
        self.assertIsInstance(error, ln.LibUsbError)
        self.assertIsInstance(ln.LibUsbNotSupported('x', -12, 'NOT_SUPPORTED'),
                              ln.LibUsbError)


class ResolvePathTest(unittest.TestCase):

    def test_explicit_path_wins_over_everything(self):
        found = ln.resolve_library_path(
            '/explicit/libusb-1.0.dylib',
            environ={'GL_LIBUSB': '/env/libusb-1.0.dylib'},
            exists=lambda p: True,
            find_library=lambda name: 'from-find')
        self.assertEqual(found, '/explicit/libusb-1.0.dylib')

    def test_gl_libusb_is_read_before_the_homebrew_spots(self):
        seen = []
        found = ln.resolve_library_path(
            None,
            environ={'GL_LIBUSB': '/env/libusb-1.0.dylib'},
            exists=lambda p: seen.append(p) or p.startswith('/env'),
            find_library=lambda name: 'from-find')
        self.assertEqual(found, '/env/libusb-1.0.dylib')
        self.assertEqual(seen[0], '/env/libusb-1.0.dylib')

    def test_homebrew_spots_are_tried_without_gl_libusb(self):
        seen = []
        found = ln.resolve_library_path(
            None, environ={},
            exists=lambda p: seen.append(p) or p.startswith('/usr/local'),
            find_library=lambda name: 'from-find')
        self.assertEqual(found, '/usr/local/lib/libusb-1.0.dylib')
        self.assertEqual(seen[0], '/opt/homebrew/lib/libusb-1.0.dylib')
        self.assertEqual(seen[1], '/usr/local/lib/libusb-1.0.dylib')

    def test_platform_lookup_is_the_last_resort(self):
        found = ln.resolve_library_path(None, environ={},
                                        exists=lambda p: False,
                                        find_library=lambda name: 'libusb-1.0.0.dylib')
        self.assertEqual(found, 'libusb-1.0.0.dylib')

    def test_nothing_found_is_none(self):
        self.assertIsNone(ln.resolve_library_path(None, environ={},
                                                  exists=lambda p: False,
                                                  find_library=lambda name: None))

    def test_an_explicit_path_that_is_missing_is_not_ignored(self):
        # an explicit request must never silently load some other library
        with self.assertRaises(ln.LibUsbLoadError) as caught:
            ln.resolve_library_path('/explicit/libusb-1.0.dylib', environ={},
                                    exists=lambda p: False,
                                    find_library=lambda name: 'from-find')
        self.assertIn('/explicit/libusb-1.0.dylib', str(caught.exception))


class LoadTest(unittest.TestCase):

    def test_missing_library_is_a_load_error(self):
        with self.assertRaises(ln.LibUsbLoadError) as caught:
            ln.LibUsb.load(environ={}, exists=lambda p: False,
                           find_library=lambda name: None)
        self.assertIn('not found', str(caught.exception))

    def test_loader_oserror_becomes_a_load_error(self):
        def loader(path):
            raise OSError('image not found')
        with self.assertRaises(ln.LibUsbLoadError) as caught:
            ln.LibUsb.load('/x/libusb-1.0.dylib', exists=lambda p: True, loader=loader)
        self.assertIn('/x/libusb-1.0.dylib', str(caught.exception))

    def test_missing_version_symbol_is_a_load_error(self):
        cdll, _calls = _make_cdll(missing=('libusb_get_version',))
        with self.assertRaises(ln.LibUsbLoadError) as caught:
            ln.LibUsb.load('/x/libusb-1.0.dylib', exists=lambda p: True,
                           loader=lambda path: cdll)
        self.assertIn('libusb_get_version', str(caught.exception))

    def test_a_missing_bound_symbol_is_named(self):
        cdll, _calls = _make_cdll(missing=('libusb_submit_transfer',))
        with self.assertRaises(ln.LibUsbLoadError) as caught:
            ln.LibUsb.load('/x/libusb-1.0.dylib', exists=lambda p: True,
                           loader=lambda path: cdll)
        self.assertIn('libusb_submit_transfer', str(caught.exception))

    def test_version_below_1_0_30_is_refused(self):
        cdll, _calls = _make_cdll(version=(1, 0, 29))
        with self.assertRaises(ln.LibUsbVersionError) as caught:
            ln.LibUsb.load('/x/libusb-1.0.dylib', exists=lambda p: True,
                           loader=lambda path: cdll)
        message = str(caught.exception)
        self.assertIn('1.0.29', message)
        self.assertIn('1.0.30', message)
        # refused before any context is created: no init call among the calls
        self.assertNotIn('libusb_init', [name for name, _ in _calls])

    def test_version_at_the_floor_is_accepted(self):
        cdll, calls = _make_cdll(version=(1, 0, 30))
        lib = ln.LibUsb.load('/x/libusb-1.0.dylib', exists=lambda p: True,
                             loader=lambda path: cdll)
        try:
            self.assertEqual(lib.version, (1, 0, 30))
            self.assertIn('libusb_init', [name for name, _ in calls])
        finally:
            lib.close()

    def test_symbols_get_their_signatures_attached(self):
        cdll, _calls = _make_cdll()
        lib = ln.LibUsb.load('/x/libusb-1.0.dylib', exists=lambda p: True,
                             loader=lambda path: cdll)
        try:
            self.assertEqual(cdll.libusb_submit_transfer.argtypes,
                             [ctypes.POINTER(ln._Transfer)])
            self.assertIs(cdll.libusb_close.restype, None)
        finally:
            lib.close()


class _FakeContext:
    """A fake CDLL that fakes the pointer-out calls of enumeration and open.

    ``specs`` are (bus, port_path, vid, pid); devices are represented by opaque
    addresses in a real ctypes pointer array, the way libusb hands out
    ``libusb_device *``.
    """

    def __init__(self, specs=(), fail_list=False):
        self.specs = list(specs)
        self.fail_list = fail_list
        self.calls = []
        self.array = None
        self.addresses = [0x1000 + 0x100 * i for i in range(len(self.specs))]
        for name in ln._SIGNATURES:
            setattr(self, name, self._make(name))

    def _spec(self, address):
        return self.specs[self.addresses.index(address)]

    def _make(self, name):
        def function(*args):
            self.calls.append((name, args))
            if name == 'libusb_init':
                args[0]._obj.value = 0xC0FFEE
            elif name == 'libusb_get_device_list':
                if self.fail_list:
                    return ln.ERROR_NO_DEVICE
                self.array = (ctypes.c_void_p * max(len(self.addresses), 1))(
                    *self.addresses)
                args[1]._obj.value = ctypes.addressof(self.array)
                return len(self.addresses)
            elif name == 'libusb_get_device_descriptor':
                _bus, _ports, vid, pid = self._spec(args[0])
                args[1]._obj.idVendor = vid
                args[1]._obj.idProduct = pid
            elif name == 'libusb_get_port_numbers':
                _bus, ports, _vid, _pid = self._spec(args[0])
                for index, port in enumerate(ports[:args[2]]):
                    args[1][index] = port
                return len(ports)
            elif name == 'libusb_get_bus_number':
                return self._spec(args[0])[0]
            elif name == 'libusb_open':
                args[1]._obj.value = 0xD00D
            elif name == 'libusb_error_name':
                return b'FAKE'
            return 0
        return function


class EnumerationTest(unittest.TestCase):

    def test_devices_reads_only_fixed_fields_and_caches(self):
        context = _FakeContext(specs=((7, (1, 2), 0x2CA3, 0x0020),
                                      (7, (3,), 0x1234, 0x5678)))
        lib = ln.LibUsb(context, version=(1, 0, 30))
        listed = lib.devices()
        self.assertEqual(len(listed), 2)
        self.assertEqual((listed[0].bus, listed[0].port_path), (7, (1, 2)))
        self.assertEqual((listed[0].vendor_id, listed[0].product_id), (0x2CA3, 0x0020))
        self.assertEqual(listed[1].port_path, (3,))
        self.assertEqual(listed[0].place, 'bus 7 port 1.2')
        count = len([name for name, _ in context.calls
                     if name == 'libusb_get_device_list'])
        again = lib.devices()
        self.assertEqual(len([name for name, _ in context.calls
                              if name == 'libusb_get_device_list']), count)
        self.assertIs(again[0], listed[0])
        # no string-descriptor entry point exists in the bound set at all
        self.assertNotIn('libusb_get_string_descriptor',
                         [name for name, _ in context.calls])
        lib.close()
        with self.assertRaises(ln.LibUsbError):
            lib.devices()

    def test_device_list_failure_raises(self):
        context = _FakeContext(fail_list=True)
        lib = ln.LibUsb(context, version=(1, 0, 30))
        with self.assertRaises(ln.LibUsbError) as caught:
            lib.devices()
        self.assertEqual(caught.exception.code, ln.ERROR_NO_DEVICE)

    def test_close_frees_the_list_once_and_exits_the_context(self):
        context = _FakeContext(specs=((1, (1,), 0x2CA3, 0x0020),))
        lib = ln.LibUsb(context, version=(1, 0, 30))
        lib.devices()
        lib.close()
        lib.close()
        frees = [name for name, _ in context.calls
                 if name == 'libusb_free_device_list']
        exits = [name for name, _ in context.calls if name == 'libusb_exit']
        self.assertEqual(len(frees), 1)
        self.assertEqual(len(exits), 1)

    def test_open_refuses_a_device_from_another_context(self):
        context = _FakeContext()
        lib = ln.LibUsb(context, version=(1, 0, 30))
        with self.assertRaises(ln.LibUsbError):
            lib.open(ln.DeviceInfo(1, (1,), 0x2CA3, 0x0020))   # _dev is None

    def test_open_passes_the_enumerated_device_pointer(self):
        context = _FakeContext(specs=((1, (4,), 0x2CA3, 0x0020),))
        lib = ln.LibUsb(context, version=(1, 0, 30))
        info = lib.devices()[0]
        handle = lib.open(info)
        opens = [args for name, args in context.calls if name == 'libusb_open']
        self.assertEqual(len(opens), 1)
        self.assertEqual(opens[0][0], context.addresses[0])
        handle.close()
        closes = [args for name, args in context.calls if name == 'libusb_close']
        self.assertEqual(len(closes), 1)
        self.assertTrue(handle.closed)
        lib.close()


# ---------------------------------------------------------------------------
# Everything below runs the binding's real classes against the C-boundary
# double (tests/fake_libusb_dll.py): the code under test is LibUsb, UsbHandle
# and AsyncTransfer themselves, including their ctypes struct and callback use.
# ---------------------------------------------------------------------------


class DefectRegressionTest(unittest.TestCase):
    """Regression tests for defects an earlier revision of this binding carried.

    Each test failed there: no ``events()`` method on the context, a struct
    passed where libusb writes the config-descriptor pointer, a ``UsbHandle``
    passed where an ``AsyncTransfer`` needs the context, and a ``callback``
    field declared with an incompatible function-pointer type. (The interface
    discovery rule has its own regressions in test_usb_transport.py.)
    """

    def setUp(self):
        self.dll = FakeLibUsbDll()
        self.lib = ln.LibUsb(self.dll, version=(1, 0, 30))
        self.handle = self.lib.open(self.lib.devices()[0])

    def tearDown(self):
        if not self.handle.closed:
            self.handle.close()
        self.lib.close()

    def test_the_context_runs_the_event_loop_and_delivers_completions(self):
        # without an events() method pump() raised AttributeError and no
        # transfer could ever complete
        self.assertTrue(callable(getattr(ln.LibUsb, 'events', None)))
        completions = []
        transfer = self.handle.submit_receive(0x82, 64, 0, None)
        transfer.on_complete = lambda status, data: completions.append((status, data))
        transfer.submit()
        self.assertTrue(self.dll.deliver(b'\x01\x02\x03'))
        self.assertEqual(completions, [])            # nothing fires early
        self.lib.events(0.0)
        self.assertEqual(completions,
                         [(ln.TRANSFER_COMPLETED, b'\x01\x02\x03')])
        transfer.free()

    def test_active_interfaces_reads_the_descriptor_through_the_out_pointer(self):
        # passing a struct where libusb writes a pointer corrupts the
        # descriptor; this reads the recorded Goggles 3 layout back intact
        alternates = self.handle.active_interfaces()
        self.assertEqual(len(alternates), 8)
        self.assertEqual((alternates[0].number, alternates[0].interface_class,
                          alternates[0].interface_subclass,
                          alternates[0].interface_protocol),
                         (0, 0xE0, 0x01, 0x03))
        self.assertEqual([(e.address, e.transfer_type)
                          for e in alternates[0].endpoints], [(0x81, 0x03)])
        self.assertEqual((alternates[1].number, alternates[1].interface_class),
                         (1, 0x0A))
        self.assertEqual([e.address for e in alternates[1].endpoints],
                         [0x82, 0x02])
        self.assertEqual(alternates[2].interface_class, 0x08)   # mass storage
        self.assertEqual(alternates[3].interface_class, 0xFF)   # vendor
        # and again: the descriptor must be freed through the same pointer
        self.assertEqual(len(self.handle.active_interfaces()), 8)

    def test_submit_receive_builds_a_working_transfer_on_the_handle(self):
        # a transfer built with the handle instead of the context raised
        # AttributeError on its first libusb call, so the pool never started
        completions = []
        transfer = self.handle.submit_receive(0x82, 16, 0, None)
        transfer.on_complete = lambda status, data: completions.append((status, data))
        transfer.submit()
        self.assertTrue(transfer.in_flight)
        self.assertTrue(self.dll.deliver(b'x' * 16))
        self.lib.events(0.05)
        self.assertEqual(completions, [(ln.TRANSFER_COMPLETED, b'x' * 16)])
        transfer.free()

    def test_a_cancel_reports_back_through_the_real_callback(self):
        completions = []
        transfer = self.handle.submit_receive(0x82, 16, 0, None)
        transfer.on_complete = lambda status, data: completions.append((status, data))
        transfer.submit()
        transfer.cancel()
        self.lib.events(0.05)
        self.assertEqual(completions, [(ln.TRANSFER_CANCELLED, b'')])
        transfer.free()

    def test_the_callback_field_accepts_the_assigned_callback_type(self):
        # a callback field declared with another CFUNCTYPE made this
        # assignment raise TypeError on every transfer
        transfer_struct = ln._Transfer()
        callback = ln._TRANSFER_CALLBACK(lambda _pointer: None)
        transfer_struct.callback = callback
        transfer_struct.callback(ctypes.pointer(transfer_struct))   # and runs


class EventLoopTest(unittest.TestCase):

    def setUp(self):
        self.dll = FakeLibUsbDll()
        self.lib = ln.LibUsb(self.dll, version=(1, 0, 30))
        self.handle = self.lib.open(self.lib.devices()[0])

    def tearDown(self):
        if not self.handle.closed:
            self.handle.close()
        self.lib.close()

    def test_a_signal_interruption_is_not_a_failure(self):
        self.dll.events_error = ln.ERROR_INTERRUPTED
        self.assertEqual(self.lib.events(0.01), ln.ERROR_INTERRUPTED)

    def test_a_broken_event_loop_raises_a_libusb_error(self):
        self.dll.events_error = ln.ERROR_OTHER
        with self.assertRaises(ln.LibUsbError) as caught:
            self.lib.events(0.01)
        self.assertEqual(caught.exception.code, ln.ERROR_OTHER)

    def test_the_timeout_reaches_libusb_as_seconds_and_microseconds(self):
        self.lib.events(0.25)
        self.assertEqual(self.dll.time[0], 0.25)
        self.lib.events(1.5)
        self.assertEqual(self.dll.time[0], 1.75)

    def test_a_negative_timeout_is_a_usage_error(self):
        with self.assertRaises(ValueError):
            self.lib.events(-0.1)

    def test_events_after_the_context_is_closed_refuse(self):
        self.handle.close()
        self.lib.close()
        with self.assertRaises(ln.LibUsbError):
            self.lib.events(0.0)


class TransferLifecycleTest(unittest.TestCase):

    def setUp(self):
        self.dll = FakeLibUsbDll()
        self.lib = ln.LibUsb(self.dll, version=(1, 0, 30))
        self.handle = self.lib.open(self.lib.devices()[0])

    def tearDown(self):
        if not self.handle.closed:
            self.handle.close()
        self.lib.close()

    def _transfer(self):
        transfer = self.handle.submit_receive(0x82, 8, 0, None)
        transfer.on_complete = lambda status, data: None
        return transfer

    def test_submitting_twice_is_refused(self):
        transfer = self._transfer()
        transfer.submit()
        with self.assertRaises(ln.LibUsbError) as caught:
            transfer.submit()
        self.assertEqual(caught.exception.code, ln.ERROR_BUSY)
        transfer.cancel()
        self.lib.events(0.05)
        transfer.free()

    def test_an_in_flight_transfer_is_never_freed(self):
        transfer = self._transfer()
        transfer.submit()
        with self.assertRaises(ln.LibUsbError) as caught:
            transfer.free()
        self.assertEqual(caught.exception.code, ln.ERROR_BUSY)
        self.assertEqual(transfer.state, 'submitted')
        transfer.cancel()
        self.lib.events(0.05)
        transfer.free()
        self.assertEqual(transfer.state, 'freed')
        self.assertEqual(len(self.dll.transfers_live), 0)

    def test_a_freed_transfer_cannot_be_used_again(self):
        transfer = self._transfer()
        transfer.free()
        with self.assertRaises(ln.LibUsbError):
            transfer.submit()

    def test_a_transfer_without_a_callback_is_refused_at_submit(self):
        transfer = self.handle.submit_receive(0x82, 8, 0, None)
        with self.assertRaises(ln.LibUsbError) as caught:
            transfer.submit()
        self.assertEqual(caught.exception.code, ln.ERROR_INVALID_PARAM)

    def test_more_bytes_than_the_buffer_holds_reports_overflow(self):
        completions = []
        transfer = self.handle.submit_receive(0x82, 4, 0, None)
        transfer.on_complete = lambda status, data: completions.append((status, data))
        transfer.submit()
        self.assertTrue(self.dll.deliver(b'12345678'))
        self.lib.events(0.0)
        self.assertEqual(completions, [(ln.TRANSFER_OVERFLOW, b'1234')])
        transfer.free()

    def test_the_completion_carries_the_exact_bytes(self):
        completions = []
        transfer = self.handle.submit_receive(0x82, 64, 0, None)
        transfer.on_complete = lambda status, data: completions.append((status, data))
        transfer.submit()
        payload = bytes(range(64))
        self.assertTrue(self.dll.deliver(payload))
        self.lib.events(0.0)
        self.assertEqual(completions, [(ln.TRANSFER_COMPLETED, payload)])
        transfer.free()

    def test_a_submit_error_is_reported_with_its_code(self):
        self.dll.submit_error = ln.ERROR_NO_MEM
        transfer = self.handle.submit_receive(0x82, 8, 0, None)
        transfer.on_complete = lambda status, data: None
        with self.assertRaises(ln.LibUsbError) as caught:
            transfer.submit()
        self.assertEqual(caught.exception.code, ln.ERROR_NO_MEM)
        transfer.free()


class HandleLifecycleTest(unittest.TestCase):

    def setUp(self):
        self.dll = FakeLibUsbDll()
        self.lib = ln.LibUsb(self.dll, version=(1, 0, 30))
        self.info = self.lib.devices()[0]
        self.handle = self.lib.open(self.info)

    def tearDown(self):
        if not self.handle.closed:
            self.handle.close()
        try:
            self.lib.close()
        except ln.LibUsbError:
            pass

    def test_every_call_after_close_refuses_instead_of_touching_libusb(self):
        self.handle.close()
        for call in (lambda: self.handle.claim_interface(0),
                     lambda: self.handle.release_interface(0),
                     lambda: self.handle.kernel_driver_active(0),
                     lambda: self.handle.get_configuration(),
                     lambda: self.handle.set_interface_alt_setting(0, 0),
                     lambda: self.handle.active_interfaces(),
                     lambda: self.handle.control_transfer(0x21, 0, 0, 0, b'x', 10),
                     lambda: self.handle.bulk_write(0x02, b'x', 10),
                     lambda: self.handle.submit_receive(0x82, 8, 0, None)):
            with self.assertRaises(ln.LibUsbError):
                call()
        self.assertEqual(len(self.dll.closed), 1)  # only the one close reached C

    def test_close_is_idempotent_and_calls_libusb_once(self):
        self.handle.close()
        self.handle.close()
        self.assertEqual(len(self.dll.closed), 1)

    def test_the_context_refuses_to_free_itself_while_a_handle_is_open(self):
        with self.assertRaises(ln.LibUsbError) as caught:
            self.lib.close()
        self.assertIn('handle', str(caught.exception))
        self.assertEqual(self.dll.exited, 0)     # libusb_exit never ran
        self.handle.close()
        self.lib.close()
        self.assertEqual(self.dll.exited, 1)

    def test_the_context_close_is_idempotent_after_a_full_teardown(self):
        self.handle.close()
        self.lib.close()
        self.lib.close()
        self.assertEqual(self.dll.exited, 1)


class ControlAndBulkTest(unittest.TestCase):

    def setUp(self):
        self.dll = FakeLibUsbDll()
        self.lib = ln.LibUsb(self.dll, version=(1, 0, 30))
        self.handle = self.lib.open(self.lib.devices()[0])

    def tearDown(self):
        if not self.handle.closed:
            self.handle.close()
        self.lib.close()

    def test_a_control_write_carries_its_exact_payload(self):
        payload = bytes(range(200))
        sent = self.handle.control_transfer(0x21, 0x00, 0, 0, payload, 1000)
        self.assertEqual(sent, len(payload))
        self.assertEqual(self.dll.control_out[-1], payload)

    def test_a_control_read_returns_exactly_what_the_device_sent(self):
        self.dll.queue_control(b'\x08\x00\x00\x00\x0c\x00\x00\x00')
        data = self.handle.control_transfer(0xA1, 0x01, 0, 0, 16384, 1000)
        self.assertEqual(data, b'\x08\x00\x00\x00\x0c\x00\x00\x00')

    def test_a_control_read_of_nothing_returns_empty(self):
        self.assertEqual(self.handle.control_transfer(0xA1, 0x01, 0, 0, 64, 10), b'')

    def test_control_read_sizes_are_validated(self):
        with self.assertRaises(ln.LibUsbError):
            self.handle.control_transfer(0xA1, 0x01, 0, 0, 0, 10)
        with self.assertRaises(ln.LibUsbError):
            self.handle.control_transfer(0xA1, 0x01, 0, 0, 0x10000, 10)

    def test_a_control_write_needs_a_payload(self):
        with self.assertRaises(ln.LibUsbError):
            self.handle.control_transfer(0x21, 0x00, 0, 0, b'', 10)

    def test_a_control_error_keeps_its_code(self):
        self.dll.control_in_error = ln.ERROR_PIPE
        with self.assertRaises(ln.LibUsbError) as caught:
            self.handle.control_transfer(0xA1, 0x01, 0, 0, 64, 10)
        self.assertEqual(caught.exception.code, ln.ERROR_PIPE)

    def test_a_bulk_write_carries_its_payload_and_count(self):
        payload = b'\x00' * 300
        self.assertEqual(self.handle.bulk_write(0x02, payload, 1000), 300)
        self.assertEqual(self.dll.bulk_out[-1], payload)

    def test_a_bulk_error_keeps_its_code(self):
        self.dll.bulk_write_error = ln.ERROR_NO_DEVICE
        with self.assertRaises(ln.LibUsbError) as caught:
            self.handle.bulk_write(0x02, b'x', 1000)
        self.assertEqual(caught.exception.code, ln.ERROR_NO_DEVICE)

    def test_a_bulk_write_needs_a_payload(self):
        with self.assertRaises(ln.LibUsbError):
            self.handle.bulk_write(0x02, b'', 1000)


if __name__ == '__main__':
    unittest.main()
