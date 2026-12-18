"""Fake libusb objects for the transport tests: same methods, no device, no bus.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

The fakes mirror the duck-typed surface ``usb_transport`` uses from
``libusb_native``: ``devices()`` / ``open()`` / ``events()`` on the context, the
claim-and-transfer methods on the handle, and the submit/cancel/free lifecycle of
one receive transfer. Completions are queued and fired on ``events()``, the way
libusb fires them inside ``libusb_handle_events_timeout``, so the tests exercise
the transport's real ordering: submit -> (later) event -> dispatch -> resubmit.
``events(timeout)`` also advances the shared fake clock by ``timeout``, so
close()'s bounded reap loop terminates against a frozen test clock exactly as it
would against a real one.

``tests/test_usb_transport_native.py`` pins this surface against the real
``libusb_native`` classes, and ``tests/fake_libusb_dll.py`` runs those real
classes against a faithful fake at the C boundary - this file is the fast
Python-level fake, never the only evidence.

The interface layouts here follow the recorded physical observation for issue
#262 (a DJI Goggles 3 on Apple Silicon, libusb 1.0.30): interface 0 is E0/01/03
with an interrupt IN endpoint (the RNDIS control interface), interface 1 is
0A/00/00 (CDC Data) with the bulk pair (the RNDIS data interface).

Nothing here opens a device, reads a bus or needs libusb installed.
"""
import libusb_native as ln

BULK_IN = 0x82
BULK_OUT = 0x02
INTERRUPT_IN = 0x81

RNDIS_CONTROL_IFACE = 0
RNDIS_DATA_IFACE = 1

#: The two RNDIS interfaces with the class triples the recorded Goggles 3 shows
#: (interface 0: E0/01/03 with interrupt IN; interface 1: 0A/00/00 with the bulk
#: pair - the standard MS-RNDIS data class).
DEFAULT_INTERFACES = (
    ln.InterfaceInfo(number=RNDIS_CONTROL_IFACE, alternate_setting=0,
                     interface_class=0xE0, interface_subclass=0x01,
                     interface_protocol=0x03,
                     endpoints=(ln.EndpointInfo(INTERRUPT_IN, 0x03),)),
    ln.InterfaceInfo(number=RNDIS_DATA_IFACE, alternate_setting=0,
                     interface_class=0x0A, interface_subclass=0x00,
                     interface_protocol=0x00,
                     endpoints=(ln.EndpointInfo(BULK_IN, 0x02),
                                ln.EndpointInfo(BULK_OUT, 0x02))),
)

#: The full recorded Goggles 3 configuration (issue #262 physical observation).
#: Class triples and the endpoints of interfaces 0 and 1 are as recorded; the
#: endpoint layout of interfaces 2..7 was not recorded and is modelled as bulk
#: pairs (the worst case for interface discovery: a naive "any bulk pair" rule
#: would match the wrong interface). Discovery must claim interfaces 0 and 1.
GOGGLES3_INTERFACES = (
    ln.InterfaceInfo(number=0, alternate_setting=0,
                     interface_class=0xE0, interface_subclass=0x01,
                     interface_protocol=0x03,
                     endpoints=(ln.EndpointInfo(0x81, 0x03),)),
    ln.InterfaceInfo(number=1, alternate_setting=0,
                     interface_class=0x0A, interface_subclass=0x00,
                     interface_protocol=0x00,
                     endpoints=(ln.EndpointInfo(0x82, 0x02),
                                ln.EndpointInfo(0x02, 0x02))),
    ln.InterfaceInfo(number=2, alternate_setting=0,
                     interface_class=0x08, interface_subclass=0x06,
                     interface_protocol=0x50,
                     endpoints=(ln.EndpointInfo(0x83, 0x02),
                                ln.EndpointInfo(0x03, 0x02))),
) + tuple(
    ln.InterfaceInfo(number=number, alternate_setting=0,
                     interface_class=0xFF, interface_subclass=0x43,
                     interface_protocol=0x01,
                     endpoints=(ln.EndpointInfo(0x80 | (number + 1), 0x02),
                                ln.EndpointInfo(number + 1, 0x02)))
    for number in range(3, 8))


class FakeDevice:
    """One selectable device: the fields usb_transport selection reads."""

    def __init__(self, bus=1, port_path=(1,), vendor_id=0x2CA3, product_id=0x0020):
        self.bus = bus
        self.port_path = tuple(port_path)
        self.vendor_id = vendor_id
        self.product_id = product_id


class FakeTransfer:
    """One bulk-IN transfer; completes through the owning FakeLib's event queue.

    States: allocated -> submitted -> completing (completion queued, callback not
    yet fired) -> done, and submitted/completing -> done for a cancel. A
    completing transfer is still in flight: it can neither be picked for another
    delivery nor freed, exactly like a real transfer whose callback has not run.
    """

    def __init__(self, handle, endpoint, buffer_size, timeout_ms, on_complete):
        self.handle = handle
        self.endpoint = endpoint
        self.buffer_size = buffer_size
        self.timeout_ms = timeout_ms
        self.on_complete = on_complete
        self.state = 'allocated'
        self.free_count = 0

    @property
    def in_flight(self):
        return self.state in ('submitted', 'completing')

    def submit(self):
        if self.state not in ('allocated', 'done'):
            raise ln.LibUsbError('already submitted', ln.ERROR_BUSY, 'BUSY')
        if self.on_complete is None:
            raise ln.LibUsbError('no completion callback', ln.ERROR_INVALID_PARAM,
                                'INVALID_PARAM')
        if self.handle.submit_error is not None:
            raise ln.LibUsbError('submit failed', self.handle.submit_error, 'FAKE')
        self.state = 'submitted'

    def cancel(self):
        if self.state != 'submitted':
            return                    # completing: its callback is already queued
        if self.handle.cancel_never_completes:
            return                    # the callback never arrives: reap bound test
        self.state = 'completing'
        self.handle.lib.pending.append(('cancel', self, None))

    def free(self):
        if self.in_flight:
            raise ln.LibUsbError('still in flight', ln.ERROR_BUSY, 'BUSY')
        self.state = 'freed'
        self.free_count += 1

    # test-side drivers ---------------------------------------------------
    def fire(self, status, data=b''):
        """Queue this transfer's completion for the next events() call."""
        if self.state != 'submitted':
            raise AssertionError('transfer is not submitted: %s' % self.state)
        self.state = 'completing'
        self.handle.lib.pending.append(('complete', self, (status, data)))


class FakeHandle:
    """An open device: claims, configuration, control and bulk, receive pool."""

    def __init__(self, lib, device, interfaces=DEFAULT_INTERFACES, configuration=1,
                 kernel_active=(), probe_error=None, claim_error=None,
                 configuration_after_claim=None, submit_error=None,
                 release_error=None, cancel_never_completes=False):
        self.lib = lib
        self.device = device
        self.interfaces = tuple(interfaces)
        self.configuration = configuration
        self.configuration_after_claim = configuration_after_claim
        self.kernel_active = set(kernel_active)
        self.probe_error = probe_error
        self.claim_error = claim_error
        self.submit_error = submit_error
        self.release_error = release_error
        self.claims = []
        self.releases = []
        self.probes = []
        self.alt_settings = []
        self.control_calls = []
        self.bulk_out = []
        self.bulk_write_error = None
        self.closed = False
        self.transfers = []
        self.control_out_handler = None
        self.control_in_queue = []
        self.control_in_error = None
        self.control_write_short = False
        self.cancel_never_completes = cancel_never_completes
        self.bulk_out_hook = None

    # -- what usb_transport calls -----------------------------------------

    def active_interfaces(self):
        return self.interfaces

    def kernel_driver_active(self, number):
        self.probes.append(number)
        if self.probe_error is not None:
            raise self.probe_error
        return number in self.kernel_active

    def get_configuration(self):
        return self.configuration

    def set_interface_alt_setting(self, interface_number, alternate_setting):
        self.alt_settings.append((interface_number, alternate_setting))

    def claim_interface(self, number):
        if self.claim_error is not None and number == self.claim_error[0]:
            raise ln.LibUsbError('claim refused', self.claim_error[1], 'FAKE')
        if self.configuration_after_claim is not None and \
                number == self.configuration_after_claim[0]:
            self.configuration = self.configuration_after_claim[1]
        self.claims.append(number)

    def release_interface(self, number):
        if self.release_error is not None:
            raise ln.LibUsbError('release refused', self.release_error[1], 'FAKE')
        self.releases.append(number)

    def control_transfer(self, bm_request_type, b_request, w_value, w_index,
                         data, timeout_ms):
        self.control_calls.append((bm_request_type, b_request, w_value, w_index,
                                   data, timeout_ms))
        if bm_request_type & 0x80:                     # device to host (a read)
            if self.control_in_error is not None:
                raise self.control_in_error
            if not self.control_in_queue:
                return b''
            return self.control_in_queue.pop(0)
        if self.control_out_handler is not None:
            response = self.control_out_handler(bytes(data))
            if response is not None:
                self.control_in_queue.append(response)
        if self.control_write_short:
            return max(len(data) - 1, 0)
        return len(data)

    def bulk_write(self, endpoint, payload, timeout_ms):
        if self.bulk_write_error is not None:
            raise self.bulk_write_error
        self.bulk_out.append(bytes(payload))
        if self.bulk_out_hook is not None:
            self.bulk_out_hook(bytes(payload))
        return len(payload)

    def submit_receive(self, endpoint, buffer_size, timeout_ms, on_complete):
        transfer = FakeTransfer(self, endpoint, buffer_size, timeout_ms, on_complete)
        self.transfers.append(transfer)
        return transfer

    def close(self):
        self.closed = True

    # -- test-side drivers ------------------------------------------------

    def _next_submitted(self):
        """Round-robin over the pool, so every transfer gets used."""
        if not self.transfers:
            return None
        start = getattr(self, '_rotate', 0)
        for step in range(len(self.transfers)):
            index = (start + step) % len(self.transfers)
            transfer = self.transfers[index]
            if transfer.state == 'submitted':
                self._rotate = (index + 1) % len(self.transfers)
                return transfer
        return None

    def deliver(self, data):
        """Queue completion of the next in-flight receive transfer with ``data``."""
        transfer = self._next_submitted()
        if transfer is None:
            return False
        transfer.fire(ln.TRANSFER_COMPLETED, data)
        return True

    def complete_next(self, status, data=b''):
        """Queue completion of the next in-flight receive transfer with a status."""
        transfer = self._next_submitted()
        if transfer is None:
            return False
        transfer.fire(status, data)
        return True


class FakeLib:
    """The context: devices, one handle, an event queue, a shared fake clock.

    The attribute surface (``devices``/``open``/``events``/``close``) must stay
    equal to ``libusb_native.LibUsb``; ``tests/test_usb_transport_native.py``
    asserts that, so the fake cannot drift away from the real binding.
    """

    def __init__(self, devices=None, handle=None, clock=None):
        self.devices_list = tuple(devices if devices is not None
                                  else (FakeDevice(),))
        self.handle = handle
        self.opened = 0
        self.open_error = None
        self.events_error = None
        self.events_calls = 0
        self.closed = False
        self.pending = []
        self.time = [0.0]
        self.clock = (lambda: self.time[0]) if clock is None else clock

    def devices(self):
        return tuple(self.devices_list)

    def open(self, device):
        if self.open_error is not None:
            raise self.open_error
        self.opened += 1
        self.opened_with = device
        if self.handle is None:
            self.handle = FakeHandle(self, device)
        return self.handle

    def events(self, timeout):
        self.events_calls += 1
        self.time[0] += timeout
        if self.events_error is not None:
            raise self.events_error
        while self.pending:
            kind, owner, payload = self.pending.pop(0)
            if kind == 'complete':
                status, data = payload
                if owner.state == 'completing':
                    owner.state = 'done'
                    owner.on_complete(status, data)
            elif kind == 'cancel':
                if owner.state == 'completing':
                    owner.state = 'done'
                    owner.on_complete(ln.TRANSFER_CANCELLED, b'')

    def close(self):
        self.closed = True
