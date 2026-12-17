"""A fake libusb-1.0 C library: the boundary test double for ``libusb_native``.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

``libusb_native`` is the only code in this project that would run against a real
C library, so the double for it stands at the C boundary, not above it: every
entry point here receives the raw ctypes objects a real ``libusb-1.0.dylib``
would receive (``byref`` cells, arrays, struct pointers) and writes its results
through them in memory, the way the C functions do. The binding's own classes
(``LibUsb``, ``UsbHandle``, ``AsyncTransfer``, the struct layouts and the
transfer callback) therefore run for real in tests:

- out parameters are filled with raw pointer-width writes, so passing a struct
  where libusb expects ``struct libusb_config_descriptor **`` corrupts that
  struct exactly as it would on a real bus;
- completions are delivered by calling the callback field of a real
  ``libusb_transfer`` struct, so an incompatible callback field type fails at
  assignment and the callback runs through ctypes for real;
- the event loop is one entry point (``libusb_handle_events_timeout_completed``)
  which is the only way transfers complete - a binding that never calls it never
  gets a completion;
- transfers cannot be freed while in flight and handles cannot be closed twice:
  the double raises instead of letting undefined behaviour look like success.

What it does not prove: anything about the real dylib's own behaviour, the
macOS USB stack or a physical device. It models libusb's documented contract
from its public API and the recorded Goggles 3 descriptors (see
``fake_usb.GOGGLES3_INTERFACES``); claims about real hardware need a hardware
run, which this suite never does.
"""
import ctypes
import struct

import libusb_native as ln
from fake_usb import GOGGLES3_INTERFACES

_POINTER_SIZE = ctypes.sizeof(ctypes.c_void_p)

_ERROR_NAMES = {
    ln.ERROR_IO: b'LIBUSB_ERROR_IO',
    ln.ERROR_INVALID_PARAM: b'LIBUSB_ERROR_INVALID_PARAM',
    ln.ERROR_ACCESS: b'LIBUSB_ERROR_ACCESS',
    ln.ERROR_NO_DEVICE: b'LIBUSB_ERROR_NO_DEVICE',
    ln.ERROR_NOT_FOUND: b'LIBUSB_ERROR_NOT_FOUND',
    ln.ERROR_BUSY: b'LIBUSB_ERROR_BUSY',
    ln.ERROR_TIMEOUT: b'LIBUSB_ERROR_TIMEOUT',
    ln.ERROR_OVERFLOW: b'LIBUSB_ERROR_OVERFLOW',
    ln.ERROR_PIPE: b'LIBUSB_ERROR_PIPE',
    ln.ERROR_INTERRUPTED: b'LIBUSB_ERROR_INTERRUPTED',
    ln.ERROR_NO_MEM: b'LIBUSB_ERROR_NO_MEM',
    ln.ERROR_NOT_SUPPORTED: b'LIBUSB_ERROR_NOT_SUPPORTED',
    ln.ERROR_OTHER: b'LIBUSB_ERROR_OTHER',
}

#: One ``libusb_device``: fixed descriptor fields plus the active configuration
#: model (interfaces as ``libusb_native.InterfaceInfo``, in descriptor order).
class FakeUsbDevice:
    def __init__(self, bus=1, port_path=(1,), vendor_id=0x2CA3, product_id=0x0020,
                 interfaces=GOGGLES3_INTERFACES, configuration=1,
                 kernel_active=(), probe_not_supported=False,
                 claim_errors=None, release_error=None,
                 configuration_after_claim=None, address=None):
        self.bus = bus
        self.port_path = tuple(port_path)
        self.vendor_id = vendor_id
        self.product_id = product_id
        self.interfaces = tuple(interfaces)
        self.configuration = configuration
        self.configuration_after_claim = configuration_after_claim
        self.kernel_active = set(kernel_active)
        self.probe_not_supported = probe_not_supported
        self.claim_errors = dict(claim_errors or {})
        self.release_error = release_error
        self.address = address      # the libusb_device * the double hands out


class _HandleState:
    def __init__(self, address, device):
        self.address = address
        self.device = device
        self.closed = False
        self.claimed = []


class _TransferState:
    def __init__(self, address, struct):
        self.address = address
        self.struct = struct          # a real ln._Transfer, the binding writes it
        self.state = 'allocated'     # allocated -> submitted -> done -> freed
        self.cancelled = False

    @property
    def in_flight(self):
        return self.state in ('submitted', 'completing')


class FakeLibUsbDll:
    """The fake ``libusb-1.0`` library object (the ``ctypes.CDLL`` stand-in)."""

    def __init__(self, devices=None, version=(1, 0, 30), advance_clock=True):
        self.devices_list = tuple(devices if devices is not None
                                  else (FakeUsbDevice(),))
        self._version = version
        self._version_struct = None
        self._context_address = 0xC0FFEE
        self._device_array = None
        self._next_address = 0x1000
        self._handles = {}
        self._transfers = {}
        self._configs = []            # keeps descriptor trees alive
        self._config_addresses = set()
        self._pending = []            # queued completions, fired by events()
        self._submitted_order = []
        self._rotate = 0
        self.time = [0.0]
        self.advance_clock = advance_clock

        # flow knobs (a negative value means "return this libusb error")
        self.init_error = None
        self.open_error = None
        self.submit_error = None
        self.submit_fail_on_call = None
        self.submit_calls = 0
        self.cancel_never_completes = False
        self.control_in_queue = []
        self.control_in_error = None
        self.control_out = []
        self.control_out_handler = None
        self.control_write_short = False
        self.bulk_write_error = None
        self.bulk_out_hook = None
        self.events_error = None

        # records
        self.calls = []
        self.opened = []
        self.closed = []
        self.claims = []
        self.releases = []
        self.probes = []
        self.alt_settings = []
        self.control_calls = []
        self.bulk_out = []
        self.events_calls = 0
        self.list_freed = 0
        self.exited = 0

        for name in ln._SIGNATURES:
            setattr(self, name, self._make(name))

    # -- C entry points ----------------------------------------------------

    def _make(self, name):
        def function(*args):
            self.calls.append((name, args))
            handler = getattr(self, '_' + name)
            return handler(*args)
        function.__name__ = name
        return function

    def _libusb_init(self, out):
        if self.init_error is not None:
            return self.init_error
        self._write_pointer(out, self._context_address)
        return 0

    def _libusb_exit(self, context):
        assert context is not None, 'libusb_exit called with a NULL context'
        open_handles = [h for h in self._handles.values() if not h.closed]
        assert not open_handles, \
            'libusb_exit with %d open handle(s) is undefined behaviour' % len(open_handles)
        self.exited += 1

    def _libusb_get_version(self):
        self._version_struct = ln._LibUsbVersion()
        self._version_struct.major, self._version_struct.minor, \
            self._version_struct.micro = self._version
        self._version_struct.rc = b''
        self._version_struct.describe = b''
        return ctypes.pointer(self._version_struct)

    def _libusb_error_name(self, code):
        return _ERROR_NAMES.get(code, b'LIBUSB_ERROR_%d' % code)

    def _libusb_get_device_list(self, context, out):
        addresses = []
        for device in self.devices_list:
            if device.address is None:
                device.address = self._new_address()
            addresses.append(device.address)
        self._device_array = (ctypes.c_void_p * max(len(addresses), 1))(*addresses)
        self._write_pointer(out, ctypes.addressof(self._device_array))
        return len(addresses)

    def _libusb_free_device_list(self, list_pointer, unref):
        assert list_pointer is not None, 'freeing a NULL device list'
        self.list_freed += 1

    def _device(self, address):
        for device in self.devices_list:
            if device.address == address:
                return device
        raise AssertionError('unknown libusb_device * %#x' % address)

    def _libusb_get_device_descriptor(self, address, out):
        device = self._device(self._pointer_value(address))
        target = out._obj
        target.bLength = 18
        target.bDescriptorType = 1
        target.bcdUSB = 0x0200
        target.idVendor = device.vendor_id
        target.idProduct = device.product_id
        target.bNumConfigurations = 1
        return 0

    def _libusb_get_bus_number(self, address):
        return self._device(self._pointer_value(address)).bus

    def _libusb_get_port_numbers(self, address, path, maxlen):
        ports = self._device(self._pointer_value(address)).port_path
        count = min(len(ports), maxlen)
        # raw bytes through the array pointer, like C
        ctypes.memmove(ctypes.addressof(path), bytes(ports[:count]), count)
        return len(ports) if len(ports) <= maxlen else ln.ERROR_OVERFLOW

    def _libusb_open(self, address, out):
        if self.open_error is not None:
            return self.open_error
        device = self._device(self._pointer_value(address))
        handle = _HandleState(self._new_address(), device)
        self._handles[handle.address] = handle
        self._write_pointer(out, handle.address)
        self.opened.append(device)
        return 0

    def _libusb_close(self, handle):
        state = self._handle(handle)
        assert not state.closed, 'libusb_close on an already closed handle'
        state.closed = True
        self.closed.append(state)

    def _libusb_get_device(self, handle):
        return self._handle(handle).device.address

    def _libusb_claim_interface(self, handle, number):
        state = self._handle(handle)
        device = state.device
        error = device.claim_errors.get(number)
        if error is not None:
            return error
        if (device.configuration_after_claim is not None
                and number == device.configuration_after_claim[0]):
            device.configuration = device.configuration_after_claim[1]
        state.claimed.append(number)
        self.claims.append(number)
        return 0

    def _libusb_release_interface(self, handle, number):
        state = self._handle(handle)
        if state.device.release_error is not None:
            return state.device.release_error
        state.claimed.remove(number)
        self.releases.append(number)
        return 0

    def _libusb_kernel_driver_active(self, handle, number):
        state = self._handle(handle)
        self.probes.append(number)
        if state.device.probe_not_supported:
            return ln.ERROR_NOT_SUPPORTED
        return 1 if number in state.device.kernel_active else 0

    def _libusb_get_configuration(self, handle, out):
        state = self._handle(handle)
        self._write_int(out, state.device.configuration, ctypes.sizeof(ctypes.c_int))
        return 0

    def _libusb_set_interface_alt_setting(self, handle, number, alternate):
        self._handle(handle)
        self.alt_settings.append((number, alternate))
        return 0

    def _libusb_get_active_config_descriptor(self, address, out):
        device = self._device(self._pointer_value(address))
        tree = self._build_config(device.interfaces)
        self._configs.append(tree)
        # libusb writes a struct libusb_config_descriptor * through the out
        # parameter: one pointer-width store at the address it was given.
        self._write_pointer(out, tree['address'])
        self._config_addresses.add(tree['address'])
        return 0

    def _libusb_free_config_descriptor(self, pointer):
        address = self._address_of(pointer)
        if address == 0:
            return                                      # free(NULL) is a no-op
        assert address in self._config_addresses, \
            'libusb_free_config_descriptor on %#x: not a descriptor this call allocated' % address
        self._config_addresses.discard(address)

    def _libusb_control_transfer(self, handle, bm_request_type, b_request, w_value,
                                 w_index, data, w_length, timeout):
        self._handle(handle)
        self.control_calls.append((bm_request_type, b_request, w_value, w_index,
                                   data, w_length, timeout))
        if bm_request_type & 0x80:                # device to host (a read)
            if self.control_in_error is not None:
                return self.control_in_error
            if not self.control_in_queue:
                return 0
            response = self.control_in_queue.pop(0)
            count = min(len(response), w_length)
            ctypes.memmove(ctypes.addressof(data), response[:count], count)
            return count
        payload = ctypes.string_at(ctypes.addressof(data), w_length)
        self.control_out.append(payload)
        if self.control_out_handler is not None:
            response = self.control_out_handler(payload)
            if response is not None:
                self.control_in_queue.append(response)
        if self.control_write_short:
            return max(w_length - 1, 0)
        return w_length

    def _libusb_bulk_transfer(self, handle, endpoint, data, length,
                              transferred, timeout):
        state = self._handle(handle)
        if self.bulk_write_error is not None:
            return self.bulk_write_error
        assert not endpoint & ln.DIRECTION_IN, \
            'bulk IN goes through asynchronous transfers in this binding'
        payload = ctypes.string_at(ctypes.addressof(data), length)
        self.bulk_out.append(payload)
        if self.bulk_out_hook is not None:
            self.bulk_out_hook(payload)
        self._write_int(transferred, length, ctypes.sizeof(ctypes.c_int))
        return 0

    def _libusb_alloc_transfer(self, iso_packets):
        assert iso_packets == 0, 'only iso-free transfers are modelled'
        transfer = ln._Transfer()
        state = _TransferState(ctypes.addressof(transfer), transfer)
        self._transfers[state.address] = state
        return ctypes.pointer(transfer)

    def _libusb_submit_transfer(self, pointer):
        state = self._transfer(pointer)
        self.submit_calls += 1
        if self.submit_fail_on_call == self.submit_calls:
            return ln.ERROR_NO_MEM
        if self.submit_error is not None:
            return self.submit_error
        assert not state.in_flight, 'submitting a transfer that is already in flight'
        state.state = 'submitted'
        self._submitted_order.append(state)
        return 0

    def _libusb_cancel_transfer(self, pointer):
        state = self._transfer(pointer)
        if not state.in_flight:
            return ln.ERROR_NOT_FOUND          # what libusb reports for this
        if self.cancel_never_completes:
            return 0                           # the callback never arrives
        if state.state == 'submitted':
            state.state = 'completing'
            self._pending.append(('cancelled', state,
                                  (ln.TRANSFER_CANCELLED, b'')))
        return 0

    def _libusb_free_transfer(self, pointer):
        state = self._transfer(pointer)
        assert not state.in_flight, 'freeing an in-flight transfer is undefined behaviour'
        state.state = 'freed'
        self._transfers.pop(state.address, None)

    def _libusb_handle_events_timeout_completed(self, context, tv, completed):
        self.events_calls += 1
        assert context is not None, 'event handling without a context'
        seconds = tv._obj.tv_sec + tv._obj.tv_usec / 1e6
        assert seconds >= 0, 'negative event timeout %r' % seconds
        if self.advance_clock:
            self.time[0] += seconds
        if self.events_error is not None:
            return self.events_error
        while self._pending:
            kind, state, payload = self._pending.pop(0)
            self._complete(state, payload)
        if completed is not None:
            self._write_int(completed, 1, ctypes.sizeof(ctypes.c_int))
        return 0

    # -- completion delivery ----------------------------------------------

    def _complete(self, state, payload):
        """Fill the real transfer struct and call its real ctypes callback."""
        if state.state not in ('completing', 'submitted'):
            return
        status, data = payload
        buffer_size = state.struct.length
        if len(data) > buffer_size:
            status, data = ln.TRANSFER_OVERFLOW, data[:buffer_size]
        if data:
            ctypes.memmove(
                ctypes.cast(state.struct.buffer, ctypes.c_void_p).value,
                data, len(data))
        state.struct.status = status
        state.struct.actual_length = len(data)
        state.state = 'done'
        self._submitted_order = [t for t in self._submitted_order if t is not state]
        state.struct.callback(ctypes.pointer(state.struct))

    # -- test-side drivers -------------------------------------------------

    def queue_control(self, response):
        """The device has one control message waiting for GET_ENCAPSULATED."""
        self.control_in_queue.append(bytes(response))

    def deliver(self, data):
        """Queue completion of the next in-flight bulk-IN transfer with ``data``."""
        transfer = self._next_submitted()
        if transfer is None:
            return False
        transfer.state = 'completing'
        self._pending.append(('completed', transfer, (ln.TRANSFER_COMPLETED,
                                                      bytes(data))))
        return True

    def complete_next(self, status, data=b''):
        """Queue the next in-flight bulk-IN transfer to complete with ``status``."""
        transfer = self._next_submitted()
        if transfer is None:
            return False
        transfer.state = 'completing'
        self._pending.append(('completed', transfer, (status, bytes(data))))
        return True

    @property
    def transfers_live(self):
        return [state for state in self._transfers.values() if state.state != 'freed']

    @property
    def handles_open(self):
        return [state for state in self._handles.values() if not state.closed]

    def clock(self):
        return self.time[0]

    # -- helpers -----------------------------------------------------------

    def _next_submitted(self):
        candidates = [state for state in self._submitted_order
                      if state.state == 'submitted']
        if not candidates:
            return None
        chosen = candidates[self._rotate % len(candidates)]
        self._rotate += 1
        return chosen

    def _new_address(self):
        self._next_address += 0x100
        return self._next_address

    def _handle(self, value):
        state = self._handles.get(self._pointer_value(value))
        assert state is not None, 'unknown device handle'
        assert not state.closed, 'a closed handle was passed to libusb'
        return state

    def _transfer(self, pointer):
        state = self._transfers.get(ctypes.addressof(pointer.contents))
        assert state is not None, 'unknown or already freed libusb_transfer'
        return state

    @staticmethod
    def _address_of(value):
        """The machine address C would see for an out parameter or pointer."""
        if hasattr(value, '_obj'):
            return ctypes.addressof(value._obj)          # byref(...) cell
        if hasattr(value, 'contents'):
            if not value:
                return 0                                  # NULL pointer argument
            return ctypes.addressof(value.contents)       # a POINTER(...) instance
        return ctypes.addressof(value)

    @staticmethod
    def _pointer_value(value):
        if isinstance(value, int):
            return value
        return value.value if value.value is not None else 0

    @classmethod
    def _write_pointer(cls, out, address):
        cell = ctypes.c_void_p(address)
        ctypes.memmove(cls._address_of(out), ctypes.addressof(cell),
                       ctypes.sizeof(cell))

    @classmethod
    def _write_int(cls, out, value, size):
        raw = struct.pack('<i' if size == 4 else '<q', value)
        ctypes.memmove(cls._address_of(out), raw, size)

    def _build_config(self, interfaces):
        """One libusb_config_descriptor tree in raw ctypes structs (C layout)."""
        by_interface = {}
        for alternate in interfaces:
            by_interface.setdefault(alternate.number, []).append(alternate)
        keep = []
        iface_array = (ln._Interface * len(by_interface))()
        keep.append(iface_array)
        for index, number in enumerate(sorted(by_interface)):
            alternates = sorted(by_interface[number], key=lambda a: a.alternate_setting)
            desc_array = (ln._InterfaceDescriptor * len(alternates))()
            keep.append(desc_array)
            for slot, alternate in enumerate(alternates):
                endpoint_array = (ln._EndpointDescriptor
                                  * len(alternate.endpoints))()
                keep.append(endpoint_array)
                for eslot, endpoint in enumerate(alternate.endpoints):
                    endpoint_array[eslot].bLength = 7
                    endpoint_array[eslot].bDescriptorType = 5
                    endpoint_array[eslot].bEndpointAddress = endpoint.address
                    endpoint_array[eslot].bmAttributes = endpoint.attributes
                    endpoint_array[eslot].wMaxPacketSize = 512
                desc_array[slot].bLength = 9
                desc_array[slot].bDescriptorType = 4
                desc_array[slot].bInterfaceNumber = alternate.number
                desc_array[slot].bAlternateSetting = alternate.alternate_setting
                desc_array[slot].bNumEndpoints = len(alternate.endpoints)
                desc_array[slot].bInterfaceClass = alternate.interface_class
                desc_array[slot].bInterfaceSubClass = alternate.interface_subclass
                desc_array[slot].bInterfaceProtocol = alternate.interface_protocol
                desc_array[slot].endpoint = endpoint_array
            iface_array[index].altsetting = desc_array
            iface_array[index].num_altsetting = len(alternates)
        config = ln._ConfigDescriptor()
        keep.append(config)
        config.bLength = 9
        config.bDescriptorType = 2
        config.bNumInterfaces = len(by_interface)
        config.bConfigurationValue = 1
        config.interface = iface_array
        return {'address': ctypes.addressof(config), 'keep': keep}
