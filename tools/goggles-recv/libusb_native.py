"""ctypes binding for the libusb-1.0 library, as the host-side transport needs it.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

This is the mechanical layer only: it declares the libusb entry points, structs and
constants this project uses, turns their integer error codes into named exceptions,
and enforces the library version floor (``REQUIRED_VERSION``, 1.0.30 - the version
the physical feasibility run for issue #262 used). It performs no policy: device
selection, interface claiming rules and session flow live in ``usb_transport.py``
and ``rndis_usb_session.py``.

Contracts:

- Single-threaded. Every method must be called from one thread; libusb's event
  handling and this module's state assume it (the same contract ``rndis_session``
  documents).
- The library is loaded lazily and only by ``LibUsb.load``. Importing this module
  never touches libusb, never enumerates a bus and opens no device, so the test
  suite runs on machines without libusb; tests drive a fake CDLL at the C boundary
  (``tests/fake_libusb_dll.py``), so the code here still runs for real.
- ``devices()`` reads only fixed-size descriptors (bus number, port path, VID/PID).
  It never reads a USB string descriptor, so a serial number can never enter a log
  or an error message through this layer.
- Device pointers handed out by ``devices()`` are borrowed: they stay valid until
  ``LibUsb.close()``. Open a device while the same ``LibUsb`` instance is alive.
- Transfers are never freed while in flight (``AsyncTransfer.free`` refuses), and
  the event loop (``LibUsb.events``) is the only place completions are delivered:
  transfer callbacks run synchronously inside that call and must not raise.

The struct layouts below are pinned to ``libusb.h`` (libusb 1.0.x, ABI stable) and
``tests/test_libusb_native.py`` pins their sizes and offsets against values measured
from that header.
"""
import ctypes
import ctypes.util
import os
import sys
from typing import NamedTuple

#: Oldest libusb this transport accepts. The physical feasibility results for #262
#: were taken with 1.0.30; nothing older is qualified.
REQUIRED_VERSION = (1, 0, 30)

#: Same candidate locations ``mac-app/backend/gl_backend.py`` uses; ``GL_LIBUSB``
#: is the variable that backend already honours, so one path can serve both.
DEFAULT_LIBRARY_PATHS = ('/opt/homebrew/lib/libusb-1.0.dylib',
                         '/usr/local/lib/libusb-1.0.dylib')

# libusb_error values (libusb.h, enum libusb_error).
ERROR_IO = -1
ERROR_INVALID_PARAM = -2
ERROR_ACCESS = -3
ERROR_NO_DEVICE = -4
ERROR_NOT_FOUND = -5
ERROR_BUSY = -6
ERROR_TIMEOUT = -7
ERROR_OVERFLOW = -8
ERROR_PIPE = -9
ERROR_INTERRUPTED = -10
ERROR_NO_MEM = -11
ERROR_NOT_SUPPORTED = -12
ERROR_OTHER = -99

# libusb_transfer_status values (libusb.h, enum libusb_transfer_status).
TRANSFER_COMPLETED = 0
TRANSFER_ERROR = 1
TRANSFER_TIMED_OUT = 2
TRANSFER_CANCELLED = 3
TRANSFER_STALL = 4
TRANSFER_NO_DEVICE = 5
TRANSFER_OVERFLOW = 6

TRANSFER_STATUS_NAMES = {
    TRANSFER_COMPLETED: 'completed',
    TRANSFER_ERROR: 'error',
    TRANSFER_TIMED_OUT: 'timed_out',
    TRANSFER_CANCELLED: 'cancelled',
    TRANSFER_NO_DEVICE: 'no_device',
    TRANSFER_STALL: 'stall',
    TRANSFER_OVERFLOW: 'overflow',
}

#: Endpoint transfer types (libusb.h, enum libusb_endpoint_transfer_type).
TRANSFER_TYPE_CONTROL = 0
TRANSFER_TYPE_ISOCHRONOUS = 1
TRANSFER_TYPE_BULK = 2
TRANSFER_TYPE_INTERRUPT = 3

DIRECTION_IN = 0x80

#: How long ``close()`` waits for cancelled transfers to report back.
CANCEL_REAP_SECONDS = 2.0


class LibUsbError(Exception):
    """A libusb call returned a negative status."""

    def __init__(self, message, code=None, name=None):
        self.code = code
        self.name = name
        super().__init__(message)


class LibUsbNotSupported(LibUsbError):
    """The platform does not support the call (for example a kernel-driver probe)."""


class LibUsbLoadError(LibUsbError):
    """The library could not be found, loaded or bound."""


class LibUsbVersionError(LibUsbLoadError):
    """The loaded library is older than REQUIRED_VERSION."""


class EndpointInfo(NamedTuple):
    """One endpoint descriptor of an alternate setting."""

    address: int          # bEndpointAddress, bit 7 = direction
    attributes: int       # bmAttributes, bits 0:1 = transfer type

    @property
    def transfer_type(self):
        return self.attributes & 0x03

    @property
    def is_in(self):
        return bool(self.address & DIRECTION_IN)


class InterfaceInfo(NamedTuple):
    """One alternate setting of one interface of the active configuration."""

    number: int
    alternate_setting: int
    interface_class: int
    interface_subclass: int
    interface_protocol: int
    endpoints: tuple      # of EndpointInfo, descriptor order


class DeviceInfo:
    """One enumerated device: fixed-size descriptor fields only, no strings."""

    __slots__ = ('bus', 'port_path', 'vendor_id', 'product_id', '_dev')

    def __init__(self, bus, port_path, vendor_id, product_id, _dev=None):
        self.bus = bus
        self.port_path = tuple(port_path)
        self.vendor_id = vendor_id
        self.product_id = product_id
        self._dev = _dev

    @property
    def place(self):
        """The bus-and-port identity this transport selects on, as text."""
        return 'bus %d port %s' % (self.bus, '.'.join(str(p) for p in self.port_path))

    def __repr__(self):
        return 'DeviceInfo(%s, %04x:%04x)' % (self.place, self.vendor_id, self.product_id)


# --------------------------------------------------------------------------
# Structs. Field order, names and widths follow libusb.h; the tests pin the
# sizes and offsets (measured from that header with a C probe).
# --------------------------------------------------------------------------
class _LibUsbVersion(ctypes.Structure):
    _fields_ = [('major', ctypes.c_uint16),
                ('minor', ctypes.c_uint16),
                ('micro', ctypes.c_uint16),
                ('nano', ctypes.c_uint16),
                ('rc', ctypes.c_char_p),
                ('describe', ctypes.c_char_p)]


class _DeviceDescriptor(ctypes.Structure):
    _fields_ = [('bLength', ctypes.c_uint8),
                ('bDescriptorType', ctypes.c_uint8),
                ('bcdUSB', ctypes.c_uint16),
                ('bDeviceClass', ctypes.c_uint8),
                ('bDeviceSubClass', ctypes.c_uint8),
                ('bDeviceProtocol', ctypes.c_uint8),
                ('bMaxPacketSize0', ctypes.c_uint8),
                ('idVendor', ctypes.c_uint16),
                ('idProduct', ctypes.c_uint16),
                ('bcdDevice', ctypes.c_uint16),
                ('iManufacturer', ctypes.c_uint8),
                ('iProduct', ctypes.c_uint8),
                ('iSerialNumber', ctypes.c_uint8),
                ('bNumConfigurations', ctypes.c_uint8)]


class _EndpointDescriptor(ctypes.Structure):
    _fields_ = [('bLength', ctypes.c_uint8),
                ('bDescriptorType', ctypes.c_uint8),
                ('bEndpointAddress', ctypes.c_uint8),
                ('bmAttributes', ctypes.c_uint8),
                ('wMaxPacketSize', ctypes.c_uint16),
                ('bInterval', ctypes.c_uint8),
                ('bRefresh', ctypes.c_uint8),
                ('bSynchAddress', ctypes.c_uint8),
                ('extra', ctypes.POINTER(ctypes.c_uint8)),
                ('extra_length', ctypes.c_int)]


class _InterfaceDescriptor(ctypes.Structure):
    _fields_ = [('bLength', ctypes.c_uint8),
                ('bDescriptorType', ctypes.c_uint8),
                ('bInterfaceNumber', ctypes.c_uint8),
                ('bAlternateSetting', ctypes.c_uint8),
                ('bNumEndpoints', ctypes.c_uint8),
                ('bInterfaceClass', ctypes.c_uint8),
                ('bInterfaceSubClass', ctypes.c_uint8),
                ('bInterfaceProtocol', ctypes.c_uint8),
                ('iInterface', ctypes.c_uint8),
                ('endpoint', ctypes.POINTER(_EndpointDescriptor)),
                ('extra', ctypes.POINTER(ctypes.c_uint8)),
                ('extra_length', ctypes.c_int)]


class _Interface(ctypes.Structure):
    _fields_ = [('altsetting', ctypes.POINTER(_InterfaceDescriptor)),
                ('num_altsetting', ctypes.c_int)]


class _ConfigDescriptor(ctypes.Structure):
    _fields_ = [('bLength', ctypes.c_uint8),
                ('bDescriptorType', ctypes.c_uint8),
                ('wTotalLength', ctypes.c_uint16),
                ('bNumInterfaces', ctypes.c_uint8),
                ('bConfigurationValue', ctypes.c_uint8),
                ('iConfiguration', ctypes.c_uint8),
                ('bmAttributes', ctypes.c_uint8),
                ('MaxPower', ctypes.c_uint8),
                ('interface', ctypes.POINTER(_Interface)),
                ('extra', ctypes.POINTER(ctypes.c_uint8)),
                ('extra_length', ctypes.c_int)]


class _Transfer(ctypes.Structure):
    """struct libusb_transfer; fields are attached below, after the callback type.

    ``libusb_transfer_cb_fn`` takes a ``struct libusb_transfer *``, so the
    ``callback`` field must be declared with exactly the same CFUNCTYPE as the
    callbacks assigned to it: ctypes refuses to store a function pointer of one
    CFUNCTYPE in a field of another, and the offset of the field is identical
    either way, so only the type can tell them apart.
    """
    pass


_TRANSFER_CALLBACK = ctypes.CFUNCTYPE(None, ctypes.POINTER(_Transfer))

_Transfer._fields_ = [('dev_handle', ctypes.c_void_p),
                     ('flags', ctypes.c_uint8),
                     ('endpoint', ctypes.c_uint8),
                     ('type', ctypes.c_uint8),
                     ('timeout', ctypes.c_uint),
                     ('status', ctypes.c_int),
                     ('length', ctypes.c_int),
                     ('actual_length', ctypes.c_int),
                     ('callback', _TRANSFER_CALLBACK),
                     ('user_data', ctypes.c_void_p),
                     ('buffer', ctypes.POINTER(ctypes.c_uint8)),
                     ('num_iso_packets', ctypes.c_int)]


class _TimeVal(ctypes.Structure):
    """struct timeval as libusb's event timeout argument (per-platform widths)."""
    if sys.platform == 'darwin':
        _fields_ = [('tv_sec', ctypes.c_int64), ('tv_usec', ctypes.c_int32)]
    elif os.name == 'nt':
        _fields_ = [('tv_sec', ctypes.c_long), ('tv_usec', ctypes.c_long)]
    else:  # Linux and other LP64 Unix
        _fields_ = [('tv_sec', ctypes.c_long), ('tv_usec', ctypes.c_long)]


#: libusb.h signatures for the entry points this binding uses; each is applied to
#: the loaded function object so a wrong call fails in ctypes, not in the kernel.
_SIGNATURES = {
    'libusb_init': ([ctypes.POINTER(ctypes.c_void_p)], ctypes.c_int),
    'libusb_exit': ([ctypes.c_void_p], None),
    'libusb_get_version': ([], ctypes.POINTER(_LibUsbVersion)),
    'libusb_error_name': ([ctypes.c_int], ctypes.c_char_p),
    'libusb_get_device_list': ([ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)],
                               ctypes.c_ssize_t),
    'libusb_free_device_list': ([ctypes.c_void_p, ctypes.c_int], None),
    'libusb_get_device_descriptor': ([ctypes.c_void_p, ctypes.POINTER(_DeviceDescriptor)],
                                     ctypes.c_int),
    'libusb_get_bus_number': ([ctypes.c_void_p], ctypes.c_uint8),
    'libusb_get_port_numbers': ([ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint8),
                                 ctypes.c_int], ctypes.c_int),
    'libusb_open': ([ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)], ctypes.c_int),
    'libusb_close': ([ctypes.c_void_p], None),
    'libusb_claim_interface': ([ctypes.c_void_p, ctypes.c_int], ctypes.c_int),
    'libusb_release_interface': ([ctypes.c_void_p, ctypes.c_int], ctypes.c_int),
    'libusb_kernel_driver_active': ([ctypes.c_void_p, ctypes.c_int], ctypes.c_int),
    'libusb_get_configuration': ([ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)],
                                 ctypes.c_int),
    'libusb_set_interface_alt_setting': ([ctypes.c_void_p, ctypes.c_int, ctypes.c_int],
                                         ctypes.c_int),
    'libusb_get_device': ([ctypes.c_void_p], ctypes.c_void_p),
    'libusb_get_active_config_descriptor':
        ([ctypes.c_void_p, ctypes.POINTER(ctypes.POINTER(_ConfigDescriptor))],
         ctypes.c_int),
    'libusb_free_config_descriptor': ([ctypes.POINTER(_ConfigDescriptor)], None),
    'libusb_control_transfer': ([ctypes.c_void_p, ctypes.c_uint8, ctypes.c_uint8,
                                 ctypes.c_uint16, ctypes.c_uint16, ctypes.c_char_p,
                                 ctypes.c_uint16, ctypes.c_uint], ctypes.c_int),
    'libusb_bulk_transfer': ([ctypes.c_void_p, ctypes.c_uint8, ctypes.c_char_p,
                              ctypes.c_int, ctypes.POINTER(ctypes.c_int),
                              ctypes.c_uint], ctypes.c_int),
    'libusb_alloc_transfer': ([ctypes.c_int], ctypes.POINTER(_Transfer)),
    'libusb_submit_transfer': ([ctypes.POINTER(_Transfer)], ctypes.c_int),
    'libusb_cancel_transfer': ([ctypes.POINTER(_Transfer)], ctypes.c_int),
    'libusb_free_transfer': ([ctypes.POINTER(_Transfer)], None),
    'libusb_handle_events_timeout_completed':
        ([ctypes.c_void_p, ctypes.POINTER(_TimeVal), ctypes.POINTER(ctypes.c_int)],
         ctypes.c_int),
}


def transfer_status_name(status):
    """A short stable name for a libusb_transfer_status value."""
    return TRANSFER_STATUS_NAMES.get(status, 'status_%d' % status)


def _bind_symbols(cdll):
    """Attach argtypes/restypes; raise LibUsbLoadError naming any missing symbol."""
    for name, (argtypes, restype) in _SIGNATURES.items():
        try:
            function = getattr(cdll, name)
        except AttributeError as exc:
            raise LibUsbLoadError('libusb symbol missing: %s' % name) from exc
        function.argtypes = argtypes
        function.restype = restype
    return cdll


def resolve_library_path(path=None, *, environ=None, exists=os.path.isfile,
                         find_library=ctypes.util.find_library):
    """The library file to load: an explicit path, GL_LIBUSB, the Homebrew spots,
    then the platform's own lookup. None means 'nothing found'.

    An explicit ``path`` is a request for exactly that file: when it is missing
    this raises instead of silently loading some other libusb.
    """
    environ = os.environ if environ is None else environ
    if path is not None and not exists(path):
        raise LibUsbLoadError('the requested libusb-1.0 file does not exist: %s'
                              % path)
    for candidate in (path, environ.get('GL_LIBUSB'), *DEFAULT_LIBRARY_PATHS):
        if candidate and exists(candidate):
            return candidate
    return find_library('usb-1.0')


class AsyncTransfer:
    """One submitted (or submittable) bulk-IN transfer with its own buffer.

    States: ``allocated`` -> ``submitted`` -> ``done`` (a completed or cancelled
    transfer may be re-submitted from ``done``). ``free()`` is refused unless the
    transfer is quiescent, so an in-flight transfer can never be freed by mistake.
    """

    __slots__ = ('_lib', '_ptr', '_buffer', '_callback', 'endpoint', 'buffer_size',
                 'timeout_ms', '_state', 'on_complete')

    def __init__(self, lib, handle_ptr, endpoint, buffer_size, timeout_ms, on_complete):
        self._lib = lib
        self.endpoint = endpoint
        self.buffer_size = buffer_size
        self.timeout_ms = timeout_ms
        self.on_complete = on_complete
        self._state = 'allocated'
        ptr = lib._fn('libusb_alloc_transfer', 0)
        if not ptr:
            raise LibUsbError('libusb_alloc_transfer returned NULL', ERROR_NO_MEM, 'NO_MEM')
        self._ptr = ptr
        self._buffer = (ctypes.c_ubyte * buffer_size)()
        # One closure per transfer: it keeps this object alive and is the only
        # thing libusb's callback pointer refers to.
        self._callback = _TRANSFER_CALLBACK(self._completed)
        contents = ptr.contents
        contents.dev_handle = handle_ptr
        contents.flags = 0
        contents.endpoint = endpoint
        contents.type = TRANSFER_TYPE_BULK
        contents.timeout = timeout_ms
        contents.length = buffer_size
        contents.actual_length = 0
        contents.callback = self._callback
        contents.user_data = None
        contents.buffer = ctypes.cast(self._buffer, ctypes.POINTER(ctypes.c_uint8))
        contents.num_iso_packets = 0

    @property
    def state(self):
        return self._state

    @property
    def in_flight(self):
        return self._state == 'submitted'

    def _completed(self, _transfer_ptr):
        contents = self._ptr.contents
        status = contents.status
        actual = contents.actual_length
        data = bytes(ctypes.cast(contents.buffer, ctypes.POINTER(ctypes.c_uint8))[:actual]) \
            if actual > 0 else b''
        self._state = 'done'
        self.on_complete(status, data)

    def submit(self):
        if self._state not in ('allocated', 'done'):
            raise LibUsbError('transfer is already submitted', ERROR_BUSY, 'BUSY')
        if self.on_complete is None:
            # Without a callback a completion raises inside the ctypes trampoline
            # (where the exception is swallowed), so refuse loudly at submit time.
            raise LibUsbError('transfer has no completion callback',
                              ERROR_INVALID_PARAM, 'INVALID_PARAM')
        rc = self._lib._fn('libusb_submit_transfer', self._ptr)
        if rc < 0:
            raise LibUsbError('submit failed', rc, self._lib.error_name(rc))
        self._state = 'submitted'

    def cancel(self):
        """Ask libusb to cancel; the completion callback still has to arrive."""
        if self._state != 'submitted':
            return
        rc = self._lib._fn('libusb_cancel_transfer', self._ptr)
        if rc < 0 and rc != ERROR_NOT_FOUND:
            raise LibUsbError('cancel failed', rc, self._lib.error_name(rc))

    def free(self):
        """Release the transfer. Refused while submitted: free after the callback."""
        if self._state == 'submitted':
            raise LibUsbError('transfer is still in flight', ERROR_BUSY, 'BUSY')
        if self._ptr is not None:
            self._lib._fn('libusb_free_transfer', self._ptr)
            self._ptr = None
        self._state = 'freed'


class UsbHandle:
    """An open device handle: claiming, control and bulk transfers.

    Event handling lives on the ``LibUsb`` context (``LibUsb.events``); this
    object refuses every call after ``close()`` instead of passing a stale
    pointer to libusb.
    """

    __slots__ = ('_lib', '_ptr', '_closed')

    def __init__(self, lib, ptr):
        self._lib = lib
        self._ptr = ptr
        self._closed = False

    @property
    def ptr(self):
        return self._ptr

    @property
    def closed(self):
        return self._closed

    def claim_interface(self, number):
        self._require_open()
        self._check(self._lib._fn('libusb_claim_interface', self._ptr, int(number)),
                    'claim interface %d' % number)

    def release_interface(self, number):
        self._require_open()
        self._check(self._lib._fn('libusb_release_interface', self._ptr, int(number)),
                    'release interface %d' % number)

    def kernel_driver_active(self, number):
        """True when a kernel driver holds the interface; LibUsbNotSupported when
        the platform cannot tell (macOS and Windows: no such claim to report)."""
        self._require_open()
        rc = self._lib._fn('libusb_kernel_driver_active', self._ptr, int(number))
        if rc == ERROR_NOT_SUPPORTED:
            raise LibUsbNotSupported('kernel driver probe unsupported', rc, 'NOT_SUPPORTED')
        self._check(rc, 'probe interface %d' % number)
        return bool(rc)

    def get_configuration(self):
        self._require_open()
        value = ctypes.c_int(0)
        self._check(self._lib._fn('libusb_get_configuration', self._ptr,
                                    ctypes.byref(value)),
                    'read active configuration')
        return value.value

    def set_interface_alt_setting(self, interface_number, alternate_setting):
        self._require_open()
        self._check(self._lib._fn('libusb_set_interface_alt_setting', self._ptr,
                                    int(interface_number), int(alternate_setting)),
                    'set interface %d altsetting %d' % (interface_number, alternate_setting))

    def active_interfaces(self):
        """Every alternate setting of the active configuration, in descriptor order.

        libusb writes a ``struct libusb_config_descriptor *`` through the out
        parameter (``struct libusb_config_descriptor **``), so the call receives
        the address of a pointer variable, not the address of a struct: writing
        an 8-byte pointer over a struct's first fields is how a wrong declaration
        corrupts the descriptor.
        """
        self._require_open()
        device = self._lib._fn('libusb_get_device', self._ptr)
        if not device:
            raise LibUsbError('libusb_get_device returned NULL', ERROR_OTHER, 'OTHER')
        config_ptr = ctypes.POINTER(_ConfigDescriptor)()
        self._check(self._lib._fn('libusb_get_active_config_descriptor',
                                    device, ctypes.byref(config_ptr)),
                    'read active configuration descriptor')
        if not config_ptr:
            raise LibUsbError('libusb_get_active_config_descriptor returned NULL',
                              ERROR_OTHER, 'OTHER')
        try:
            config = config_ptr.contents
            if config.bNumInterfaces and not config.interface:
                raise LibUsbError('active configuration descriptor has no '
                                  'interface array', ERROR_OTHER, 'OTHER')
            result = []
            for i in range(config.bNumInterfaces):
                iface = config.interface[i]
                for a in range(iface.num_altsetting):
                    desc = iface.altsetting[a]
                    endpoints = tuple(
                        EndpointInfo(desc.endpoint[e].bEndpointAddress,
                                     desc.endpoint[e].bmAttributes)
                        for e in range(desc.bNumEndpoints))
                    result.append(InterfaceInfo(
                        number=desc.bInterfaceNumber,
                        alternate_setting=desc.bAlternateSetting,
                        interface_class=desc.bInterfaceClass,
                        interface_subclass=desc.bInterfaceSubClass,
                        interface_protocol=desc.bInterfaceProtocol,
                        endpoints=endpoints))
            return tuple(result)
        finally:
            self._lib._fn('libusb_free_config_descriptor', config_ptr)

    def control_transfer(self, bm_request_type, b_request, w_value, w_index,
                         data, timeout_ms):
        """One control transfer. ``data`` as bytes sends that payload (returns the
        number of bytes sent); ``data`` as an int reads up to that many bytes
        (returns the bytes read)."""
        self._require_open()
        if isinstance(data, int):
            if not 0 < data <= 0xFFFF:
                raise LibUsbError('control read length must be 1..65535',
                                  ERROR_INVALID_PARAM, 'INVALID_PARAM')
            buffer = ctypes.create_string_buffer(data)
            rc = self._lib._fn('libusb_control_transfer', self._ptr,
                                 int(bm_request_type), int(b_request), int(w_value),
                                 int(w_index), buffer, int(data), int(timeout_ms))
            self._check(rc, 'control transfer in')
            return buffer.raw[:rc]
        payload = bytes(data)
        if not payload:
            raise LibUsbError('control transfer out needs a non-empty payload',
                              ERROR_INVALID_PARAM, 'INVALID_PARAM')
        if len(payload) > 0xFFFF:
            raise LibUsbError('control write payload must be at most 65535 bytes',
                              ERROR_INVALID_PARAM, 'INVALID_PARAM')
        buffer = ctypes.create_string_buffer(payload, len(payload))
        rc = self._lib._fn('libusb_control_transfer', self._ptr,
                             int(bm_request_type), int(b_request), int(w_value),
                             int(w_index), buffer, len(payload), int(timeout_ms))
        self._check(rc, 'control transfer out')
        return rc

    def bulk_write(self, endpoint, payload, timeout_ms):
        """One synchronous bulk OUT transfer; returns the bytes sent."""
        self._require_open()
        payload = bytes(payload)
        if not payload:
            raise LibUsbError('bulk write needs a non-empty payload',
                              ERROR_INVALID_PARAM, 'INVALID_PARAM')
        sent = ctypes.c_int(0)
        rc = self._lib._fn('libusb_bulk_transfer', self._ptr, int(endpoint),
                             ctypes.create_string_buffer(payload, len(payload)),
                             len(payload), ctypes.byref(sent), int(timeout_ms))
        self._check(rc, 'bulk write to endpoint 0x%02x' % endpoint)
        return sent.value

    def submit_receive(self, endpoint, buffer_size, timeout_ms, on_complete):
        """Allocate (but do not submit) one bulk-IN transfer.

        The transfer needs the ``LibUsb`` context to call libusb's entry points
        (``_fn``/``error_name``), not the handle it runs on.
        """
        self._require_open()
        return AsyncTransfer(self._lib, self._ptr, endpoint, buffer_size, timeout_ms,
                             on_complete)

    def close(self):
        if not self._closed:
            self._closed = True
            self._ptr, pointer = None, self._ptr
            self._lib._fn('libusb_close', pointer)
            handles = getattr(self._lib, '_handles', None)
            if handles is not None:
                handles.discard(self)

    def _require_open(self):
        if self._closed:
            raise LibUsbError('device handle is closed', ERROR_OTHER, 'OTHER')

    def _check(self, rc, what):
        if rc < 0:
            raise LibUsbError('%s: %s' % (what, self._lib.error_name(rc)),
                              rc, self._lib.error_name(rc))


class LibUsb:
    """One libusb context: device enumeration and device handles.

    Created with :meth:`load`, which locates the library, checks the version and
    initialises the context. ``close()`` frees everything this instance owns;
    callers close it after the transports built from it are closed. Closing it
    while device handles are still open is refused: libusb cannot free a context
    that handles still use.
    """

    __slots__ = ('_lib', '_ctx', '_devices', '_list', '_handles', '_closed', 'version')

    def __init__(self, cdll, version=None):
        self._closed = False
        self._devices = None
        self._list = None
        self._handles = set()
        self.version = version
        self._lib = _bind_symbols(cdll)
        ctx = ctypes.c_void_p()
        rc = self._fn('libusb_init', ctypes.byref(ctx))
        if rc < 0:
            raise LibUsbError('libusb_init: %s' % self.error_name(rc), rc,
                              self.error_name(rc))
        self._ctx = ctx

    @classmethod
    def load(cls, path=None, *, environ=None, exists=os.path.isfile,
             find_library=ctypes.util.find_library, loader=None):
        """Locate libusb-1.0, refuse anything below REQUIRED_VERSION, init a context.

        loader: how a path becomes a CDLL (defaults to ctypes.CDLL); tests pass a
        fake so no real library is ever opened.
        """
        candidate = resolve_library_path(path, environ=environ, exists=exists,
                                         find_library=find_library)
        if not candidate:
            raise LibUsbLoadError(
                'libusb-1.0 not found (tried GL_LIBUSB, %s)'
                % ', '.join(DEFAULT_LIBRARY_PATHS))
        loader = ctypes.CDLL if loader is None else loader
        try:
            cdll = loader(candidate)
        except OSError as exc:
            raise LibUsbLoadError('cannot load %s: %s' % (candidate, exc)) from exc
        version_fn = getattr(cdll, 'libusb_get_version', None)
        if version_fn is None:
            raise LibUsbLoadError('libusb symbol missing: libusb_get_version')
        version_fn.argtypes = []
        version_fn.restype = ctypes.POINTER(_LibUsbVersion)
        raw = version_fn()
        version = (raw.contents.major, raw.contents.minor, raw.contents.micro)
        if version < REQUIRED_VERSION:
            raise LibUsbVersionError(
                'libusb %d.%d.%d in %s is older than the required %d.%d.%d'
                % (*version, candidate, *REQUIRED_VERSION))
        return cls(cdll, version)

    def _fn(self, name, *args):
        """Call one bound libusb entry point (the seam test doubles replace)."""
        return getattr(self._lib, name)(*args)

    def error_name(self, code):
        name = self._fn('libusb_error_name', int(code))
        if isinstance(name, bytes):
            name = name.decode('ascii', 'replace')
        return name or 'ERROR_%d' % code

    def events(self, timeout):
        """Run one round of libusb event handling for up to ``timeout`` seconds.

        Completes submitted transfers through their callbacks (fired from inside
        the libusb call, the way libusb does it). A signal interruption
        (``LIBUSB_ERROR_INTERRUPTED``) is not a failure and returns normally;
        every other negative status raises. ``timeout`` is a non-negative float
        in seconds; 0 polls without waiting.
        """
        if self._closed:
            raise LibUsbError('libusb context is closed', ERROR_OTHER, 'OTHER')
        if not isinstance(timeout, (int, float)) or timeout < 0:
            raise ValueError('timeout must be a non-negative number, got %r'
                             % (timeout,))
        tv = _TimeVal()
        tv.tv_sec = int(timeout)
        tv.tv_usec = int(round((timeout - tv.tv_sec) * 1_000_000))
        rc = self._fn('libusb_handle_events_timeout_completed',
                      self._ctx, ctypes.byref(tv), None)
        if rc < 0 and rc != ERROR_INTERRUPTED:
            raise LibUsbError('event handling: %s' % self.error_name(rc), rc,
                              self.error_name(rc))
        return rc

    def devices(self):
        """Enumerate once; later calls return the same borrowed DeviceInfo list."""
        if self._closed:
            raise LibUsbError('libusb context is closed', ERROR_OTHER, 'OTHER')
        if self._devices is None:
            self._devices = self._enumerate()
        return tuple(self._devices)

    def _enumerate(self):
        # The list is kept (self._list) because DeviceInfo._dev points into it;
        # it is freed in close() with unref, after any handle opened from it.
        lst = ctypes.c_void_p()
        rc = self._fn('libusb_get_device_list', self._ctx, ctypes.byref(lst))
        if rc < 0:
            raise LibUsbError('libusb_get_device_list: %s' % self.error_name(rc), rc,
                              self.error_name(rc))
        self._list = lst
        found = []
        array = ctypes.cast(lst, ctypes.POINTER(ctypes.c_void_p))
        for index in range(rc):
            device = array[index]
            descriptor = _DeviceDescriptor()
            self._check(self._fn('libusb_get_device_descriptor',
                                 device, ctypes.byref(descriptor)),
                        'read device descriptor')
            path = (ctypes.c_uint8 * 7)()
            depth = self._fn('libusb_get_port_numbers', device, path, 7)
            self._check(depth, 'read port path')
            found.append(DeviceInfo(
                bus=self._fn('libusb_get_bus_number', device),
                port_path=tuple(path[:depth]),
                vendor_id=descriptor.idVendor,
                product_id=descriptor.idProduct,
                _dev=device))
        return found

    def open(self, info):
        """Open one enumerated device; the handle holds its own device reference.

        Open handles are tracked so ``close()`` can refuse to free a context that
        is still in use; the caller closes every handle before closing the
        context.
        """
        if self._closed:
            raise LibUsbError('libusb context is closed', ERROR_OTHER, 'OTHER')
        if info._dev is None:
            raise LibUsbError('device was not enumerated by this libusb context',
                              ERROR_INVALID_PARAM, 'INVALID_PARAM')
        handle = ctypes.c_void_p()
        self._check(self._fn('libusb_open', info._dev, ctypes.byref(handle)),
                    'open %s' % info.place)
        opened = UsbHandle(self, handle)
        self._handles.add(opened)
        return opened

    def close(self):
        if self._closed:
            return
        if self._handles:
            raise LibUsbError(
                'cannot free the libusb context: %d device handle(s) are still '
                'open; close them first (a transfer that was never reaped keeps '
                'its handle open to the process exit on purpose)'
                % len(self._handles), ERROR_BUSY, 'BUSY')
        self._closed = True
        if self._list is not None:
            self._fn('libusb_free_device_list', self._list, 1)
            self._list = None
        if self._ctx is not None:
            self._fn('libusb_exit', self._ctx)
            self._ctx = None

    def _check(self, rc, what):
        if rc < 0:
            raise LibUsbError('%s: %s' % (what, self.error_name(rc)), rc,
                              self.error_name(rc))
