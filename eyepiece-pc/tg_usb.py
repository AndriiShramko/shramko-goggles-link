# SPDX-License-Identifier: AGPL-3.0-or-later
"""Byte pipes to the goggles' tinkerglass USB interfaces (and a TCP pipe for host tests).

In the tinkerglass USB mode (docs/TINKERGLASS.md) the goggles keep VID:PID 2CA3:0020, report
bcdDevice 0x0540 and add three interfaces of their own, each a one-interface FunctionFS function:

    ff/54/01  control 0   the tinkerglass web app or `tg`, by convention
    ff/54/02  control 1   a PC app (this program), by convention
    ff/54/03  video       the PC Display bridge protocol v4

Windows binds WinUSB to them by itself (MS OS descriptor with the device interface GUID below):
no driver step, no administrator prompt, no DJI software. An interface is chosen by its class,
subclass and protocol, never by its number (tinkerglass' rule). Elsewhere PyUSB (libusb-1.0).

A pipe has send(bytes), recv(timeout_ms) -> bytes (b'' on timeout), close(); `UsbGone` when the
device or the interface went away, `UsbBusy` when another program holds the interface.
"""
import os
import socket
import sys

VID, PID = 0x2CA3, 0x0020
MODE_BCD = 0x0540
TG_GUID = '{FB3E79DB-1002-4C4B-8308-ED6AE1D27E4A}'
TG_CLASS, TG_SUBCLASS = 0xFF, 0x54
PROTO_CONTROL0, PROTO_CONTROL1, PROTO_VIDEO = 1, 2, 3
NAMES = {PROTO_CONTROL0: 'control 0', PROTO_CONTROL1: 'control 1', PROTO_VIDEO: 'video'}
READ_SIZE = 64 * 1024            # a multiple of every bulk packet size: no overflow on a long transfer


class UsbGone(OSError):
    """The goggles or the interface went away (cable, power, the USB mode ended)."""


class UsbBusy(OSError):
    """Another program holds the interface (the tinkerglass web app's PC Display panel, eyepiece-pc)."""


class NotInTinkerglassMode(OSError):
    """No tinkerglass interface is on USB: the goggles are off, stock, or tinkerglass is not running."""


# ---------------------------------------------------------------------------------------------
# Windows: WinUSB through SetupAPI device interfaces
# ---------------------------------------------------------------------------------------------

if sys.platform == 'win32':
    import ctypes as C
    from ctypes import wintypes as W

    class _GUID(C.Structure):
        _fields_ = [('Data1', W.DWORD), ('Data2', W.WORD), ('Data3', W.WORD), ('Data4', C.c_ubyte * 8)]

        @classmethod
        def parse(cls, s):
            h = s.strip('{}').replace('-', '')
            g = cls(int(h[0:8], 16), int(h[8:12], 16), int(h[12:16], 16))
            for i in range(8):
                g.Data4[i] = int(h[16 + 2 * i:18 + 2 * i], 16)
            return g

    class _IFDATA(C.Structure):
        _fields_ = [('cbSize', W.DWORD), ('InterfaceClassGuid', _GUID), ('Flags', W.DWORD),
                    ('Reserved', C.c_void_p)]

    class _IFACE_DESC(C.Structure):          # USB_INTERFACE_DESCRIPTOR, packed
        _pack_ = 1
        _fields_ = [('bLength', C.c_ubyte), ('bDescriptorType', C.c_ubyte), ('bInterfaceNumber', C.c_ubyte),
                    ('bAlternateSetting', C.c_ubyte), ('bNumEndpoints', C.c_ubyte),
                    ('bInterfaceClass', C.c_ubyte), ('bInterfaceSubClass', C.c_ubyte),
                    ('bInterfaceProtocol', C.c_ubyte), ('iInterface', C.c_ubyte)]

    class _PIPE_INFO(C.Structure):           # WINUSB_PIPE_INFORMATION
        _fields_ = [('PipeType', C.c_int), ('PipeId', C.c_ubyte), ('MaximumPacketSize', C.c_ushort),
                    ('Interval', C.c_ubyte)]

    _DIGCF_PRESENT, _DIGCF_DEVICEINTERFACE = 0x02, 0x10
    _INVALID = C.c_void_p(-1).value
    _PIPE_BULK = 2
    _SHORT_PACKET_TERMINATE, _PIPE_TRANSFER_TIMEOUT = 0x01, 0x03
    _ERR_SEM_TIMEOUT = 121
    _GONE = (22, 31, 433, 995, 1167, 6, 55, 2, 3)

    _api = {}

    def _win():
        if _api:
            return _api
        s = C.WinDLL('setupapi', use_last_error=True)
        s.SetupDiGetClassDevsW.restype = C.c_void_p
        s.SetupDiGetClassDevsW.argtypes = [C.POINTER(_GUID), C.c_wchar_p, W.HWND, W.DWORD]
        s.SetupDiEnumDeviceInterfaces.argtypes = [C.c_void_p, C.c_void_p, C.POINTER(_GUID), W.DWORD,
                                                  C.POINTER(_IFDATA)]
        s.SetupDiGetDeviceInterfaceDetailW.argtypes = [C.c_void_p, C.POINTER(_IFDATA), C.c_void_p, W.DWORD,
                                                       C.POINTER(W.DWORD), C.c_void_p]
        s.SetupDiDestroyDeviceInfoList.argtypes = [C.c_void_p]
        k = C.WinDLL('kernel32', use_last_error=True)
        k.CreateFileW.restype = C.c_void_p
        k.CreateFileW.argtypes = [C.c_wchar_p, W.DWORD, W.DWORD, C.c_void_p, W.DWORD, W.DWORD, C.c_void_p]
        k.CloseHandle.argtypes = [C.c_void_p]
        w = C.WinDLL('winusb', use_last_error=True)
        w.WinUsb_Initialize.argtypes = [C.c_void_p, C.POINTER(C.c_void_p)]
        w.WinUsb_Free.argtypes = [C.c_void_p]
        w.WinUsb_QueryInterfaceSettings.argtypes = [C.c_void_p, C.c_ubyte, C.POINTER(_IFACE_DESC)]
        w.WinUsb_QueryPipe.argtypes = [C.c_void_p, C.c_ubyte, C.c_ubyte, C.POINTER(_PIPE_INFO)]
        w.WinUsb_SetPipePolicy.argtypes = [C.c_void_p, C.c_ubyte, W.DWORD, W.DWORD, C.c_void_p]
        w.WinUsb_WritePipe.argtypes = [C.c_void_p, C.c_ubyte, C.c_char_p, W.DWORD, C.POINTER(W.DWORD), C.c_void_p]
        w.WinUsb_ReadPipe.argtypes = [C.c_void_p, C.c_ubyte, C.c_void_p, W.DWORD, C.POINTER(W.DWORD), C.c_void_p]
        w.WinUsb_AbortPipe.argtypes = [C.c_void_p, C.c_ubyte]
        _api.update(s=s, k=k, w=w)
        return _api

    def winusb_paths(guid=TG_GUID):
        """Device-interface paths of present interfaces published under `guid` (only the goggles')."""
        a = _win()
        s = a['s']
        g = _GUID.parse(guid)
        h = s.SetupDiGetClassDevsW(C.byref(g), None, None, _DIGCF_PRESENT | _DIGCF_DEVICEINTERFACE)
        if not h or h == _INVALID:
            return []
        paths = []
        try:
            i = 0
            while True:
                ifd = _IFDATA()
                ifd.cbSize = C.sizeof(_IFDATA)
                if not s.SetupDiEnumDeviceInterfaces(h, None, C.byref(g), i, C.byref(ifd)):
                    break
                i += 1
                need = W.DWORD(0)
                s.SetupDiGetDeviceInterfaceDetailW(h, C.byref(ifd), None, 0, C.byref(need), None)
                if not need.value:
                    continue
                buf = C.create_string_buffer(need.value)
                # SP_DEVICE_INTERFACE_DETAIL_DATA_W.cbSize: 8 on 64-bit Python, 6 on 32-bit
                C.cast(buf, C.POINTER(W.DWORD))[0] = 8 if C.sizeof(C.c_void_p) == 8 else 6
                if s.SetupDiGetDeviceInterfaceDetailW(h, C.byref(ifd), buf, need, None, None):
                    path = C.wstring_at(C.addressof(buf) + 4)
                    if ('vid_%04x&pid_%04x' % (VID, PID)) in path.lower():
                        paths.append(path)
        finally:
            s.SetupDiDestroyDeviceInfoList(h)
        return paths

    class WinUsbPipe:
        """One tinkerglass interface on WinUSB. Reads and writes may run in two threads at once."""

        def __init__(self, path, what='interface'):
            self.path, self.what = path, what
            self.h = None
            self.wh = C.c_void_p()
            self.ep_in = self.ep_out = None
            self.packet = 512
            self.number = None
            self._timeouts = {}

        def open(self):
            """Open and describe the interface; returns (class, subclass, protocol)."""
            a = _win()
            h = a['k'].CreateFileW(self.path, 0xC0000000, 0x3, None, 3, 0x40000080, None)
            if not h or h == _INVALID:
                err = C.get_last_error()
                if err in (5, 32):
                    raise UsbBusy('the goggles\' %s is open in another program (Windows error %d)' % (self.what, err))
                raise UsbGone('cannot open the goggles\' %s (Windows error %d)' % (self.what, err))
            self.h = h
            if not a['w'].WinUsb_Initialize(h, C.byref(self.wh)):
                err = C.get_last_error()
                self.close()
                if err in (5, 32):
                    raise UsbBusy('the goggles\' %s is open in another program (Windows error %d)' % (self.what, err))
                raise UsbGone('WinUsb_Initialize failed for the goggles\' %s (Windows error %d)' % (self.what, err))
            d = _IFACE_DESC()
            if not a['w'].WinUsb_QueryInterfaceSettings(self.wh, 0, C.byref(d)):
                err = C.get_last_error()
                self.close()
                raise UsbGone('cannot read the interface descriptor (Windows error %d)' % err)
            self.number = d.bInterfaceNumber
            for i in range(d.bNumEndpoints):
                p = _PIPE_INFO()
                if a['w'].WinUsb_QueryPipe(self.wh, 0, i, C.byref(p)) and p.PipeType == _PIPE_BULK:
                    if p.PipeId & 0x80:
                        self.ep_in = p.PipeId
                    else:
                        self.ep_out = p.PipeId
                        self.packet = p.MaximumPacketSize or 512
            if self.ep_out is not None:
                on = C.c_ubyte(1)     # a transfer of a multiple of the packet size ends with a ZLP
                a['w'].WinUsb_SetPipePolicy(self.wh, self.ep_out, _SHORT_PACKET_TERMINATE, 1, C.byref(on))
            return d.bInterfaceClass, d.bInterfaceSubClass, d.bInterfaceProtocol

        def _timeout(self, ep, ms):
            if self._timeouts.get(ep) != ms:
                v = W.DWORD(int(ms))
                _win()['w'].WinUsb_SetPipePolicy(self.wh, ep, _PIPE_TRANSFER_TIMEOUT, 4, C.byref(v))
                self._timeouts[ep] = ms

        def send(self, data, timeout_ms=3000):
            if not self.wh:
                raise UsbGone('the goggles\' %s is closed' % self.what)
            self._timeout(self.ep_out, timeout_ms)
            n = W.DWORD(0)
            data = bytes(data)
            if not _win()['w'].WinUsb_WritePipe(self.wh, self.ep_out, data, len(data), C.byref(n), None):
                err = C.get_last_error()
                if err == _ERR_SEM_TIMEOUT:
                    raise UsbGone('USB write to the goggles\' %s timed out after %d ms (nothing reads it on the '
                                  'goggles)' % (self.what, timeout_ms))
                raise UsbGone('USB write to the goggles\' %s failed (Windows error %d)' % (self.what, err))

        def recv(self, timeout_ms=500):
            if not self.wh:
                raise UsbGone('the goggles\' %s is closed' % self.what)
            self._timeout(self.ep_in, timeout_ms)
            buf = C.create_string_buffer(READ_SIZE)
            n = W.DWORD(0)
            if _win()['w'].WinUsb_ReadPipe(self.wh, self.ep_in, buf, READ_SIZE, C.byref(n), None):
                return buf.raw[:n.value]
            err = C.get_last_error()
            if err == _ERR_SEM_TIMEOUT:
                return buf.raw[:n.value]
            raise UsbGone('USB read from the goggles\' %s failed (Windows error %d)' % (self.what, err))

        def close(self):
            a = _win()
            if self.wh:
                for ep in (self.ep_in, self.ep_out):
                    if ep is not None:
                        a['w'].WinUsb_AbortPipe(self.wh, ep)
                a['w'].WinUsb_Free(self.wh)
                self.wh = C.c_void_p()
            if self.h:
                a['k'].CloseHandle(self.h)
                self.h = None
            self._timeouts = {}


# ---------------------------------------------------------------------------------------------
# Linux / macOS: PyUSB (libusb-1.0)
# ---------------------------------------------------------------------------------------------

class PyUsbPipe:
    """One tinkerglass interface through PyUSB. Linux needs the udev rule of the README (2ca3)."""

    def __init__(self, dev, intf, what='interface'):
        self.dev, self.intf, self.what = dev, intf, what
        self.number = intf.bInterfaceNumber
        self.ep_in = self.ep_out = None
        self.packet = 512
        self.claimed = False

    def open(self):
        import usb.util
        for ep in self.intf:
            if usb.util.endpoint_type(ep.bmAttributes) != usb.util.ENDPOINT_TYPE_BULK:
                continue
            if usb.util.endpoint_direction(ep.bEndpointAddress) == usb.util.ENDPOINT_IN:
                self.ep_in = ep.bEndpointAddress
            else:
                self.ep_out = ep.bEndpointAddress
                self.packet = ep.wMaxPacketSize or 512
        try:
            if sys.platform.startswith('linux') and self.dev.is_kernel_driver_active(self.number):
                self.dev.detach_kernel_driver(self.number)
        except Exception:  # noqa: BLE001 - not every backend knows kernel drivers
            pass
        try:
            usb.util.claim_interface(self.dev, self.number)
        except Exception as e:  # noqa: BLE001
            raise UsbBusy('the goggles\' %s is in use by another program (%s)' % (self.what, e)) from e
        self.claimed = True
        return self.intf.bInterfaceClass, self.intf.bInterfaceSubClass, self.intf.bInterfaceProtocol

    def send(self, data, timeout_ms=3000):
        import usb.core
        try:
            self.dev.write(self.ep_out, data, timeout=timeout_ms)
            if len(data) % self.packet == 0:
                self.dev.write(self.ep_out, b'', timeout=timeout_ms)
        except usb.core.USBError as e:
            raise UsbGone('USB write to the goggles\' %s failed (%s)' % (self.what, e)) from e

    def recv(self, timeout_ms=500):
        import usb.core
        try:
            return bytes(self.dev.read(self.ep_in, READ_SIZE, timeout=timeout_ms))
        except usb.core.USBTimeoutError:
            return b''
        except usb.core.USBError as e:
            if getattr(e, 'errno', None) in (110, 60) or 'timed out' in str(e).lower():
                return b''
            raise UsbGone('USB read from the goggles\' %s failed (%s)' % (self.what, e)) from e

    def close(self):
        if self.claimed:
            import usb.util
            try:
                usb.util.release_interface(self.dev, self.number)
            except Exception:  # noqa: BLE001
                pass
            self.claimed = False


# ---------------------------------------------------------------------------------------------
# TCP (host tests: pcdisplay_bridge -p PORT, or tests' fake bridge)
# ---------------------------------------------------------------------------------------------

class TcpPipe:
    def __init__(self, host, port, what='bridge'):
        self.addr, self.what = (host, port), what
        self.sock = None
        self.number = None

    def open(self):
        try:
            self.sock = socket.create_connection(self.addr, timeout=5)
        except OSError as e:
            raise UsbGone('cannot reach the %s at %s:%d (%s)' % (self.what, self.addr[0], self.addr[1], e)) from e
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        return TG_CLASS, TG_SUBCLASS, PROTO_VIDEO

    def send(self, data, timeout_ms=3000):
        try:
            self.sock.settimeout(timeout_ms / 1000.0)
            self.sock.sendall(data)
        except OSError as e:
            raise UsbGone('%s: %s' % (self.what, e)) from e

    def recv(self, timeout_ms=500):
        try:
            self.sock.settimeout(timeout_ms / 1000.0)
            data = self.sock.recv(READ_SIZE)
        except socket.timeout:
            return b''
        except OSError as e:
            raise UsbGone('%s: %s' % (self.what, e)) from e
        if not data:
            raise UsbGone('the %s closed the connection' % self.what)
        return data

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None


# ---------------------------------------------------------------------------------------------
# finding an interface
# ---------------------------------------------------------------------------------------------

def _pyusb_devices():
    import usb.core
    return list(usb.core.find(find_all=True, idVendor=VID, idProduct=PID) or [])


def present():
    """True when at least one tinkerglass interface is on USB (read-only: nothing is opened on Windows)."""
    if sys.platform == 'win32':
        try:
            return bool(winusb_paths())
        except OSError:
            return False
    try:
        for dev in _pyusb_devices():
            if dev.bcdDevice == MODE_BCD:
                return True
    except Exception:  # noqa: BLE001 - no backend: we cannot tell
        return False
    return False


def open_interface(protocol):
    """Open the tinkerglass interface with this protocol (PROTO_*). Raises NotInTinkerglassMode,
    UsbBusy or UsbGone. With TG_PIPE_TCP=host:port (tests) a TCP pipe instead."""
    what = NAMES.get(protocol, 'interface %d' % protocol)
    if sys.platform == 'win32':
        busy = None
        for path in winusb_paths():
            pipe = WinUsbPipe(path, what)
            try:
                cls, sub, proto = pipe.open()
            except UsbBusy as e:
                busy = e                       # can't tell its protocol; another interface may be ours
                continue
            except UsbGone:
                continue
            if (cls, sub, proto) == (TG_CLASS, TG_SUBCLASS, protocol):
                if pipe.ep_in is None or pipe.ep_out is None:
                    pipe.close()
                    raise UsbGone('the goggles\' %s has no bulk endpoint pair' % what)
                return pipe
            pipe.close()
        if busy is not None:
            raise UsbBusy('%s. Close the PC Display panel of the tinkerglass web app (or eyepiece-pc), then '
                          'try again.' % busy)
        raise NotInTinkerglassMode('the goggles\' tinkerglass %s is not on USB' % what)
    devices = [d for d in _pyusb_devices() if d.bcdDevice == MODE_BCD]
    for dev in devices:
        try:
            cfg = dev.get_active_configuration()
        except Exception:  # noqa: BLE001
            dev.set_configuration()
            cfg = dev.get_active_configuration()
        for intf in cfg:
            if (intf.bInterfaceClass, intf.bInterfaceSubClass, intf.bInterfaceProtocol) == \
                    (TG_CLASS, TG_SUBCLASS, protocol):
                pipe = PyUsbPipe(dev, intf, what)
                pipe.open()
                return pipe
    raise NotInTinkerglassMode('the goggles\' tinkerglass %s is not on USB' % what)


def tcp_override():
    """(host, port) from TG_PIPE_TCP, for tests against a fake or host-built bridge."""
    v = os.environ.get('TG_PIPE_TCP', '').strip()
    if not v:
        return None
    host, _, port = v.rpartition(':')
    return (host or '127.0.0.1', int(port))
