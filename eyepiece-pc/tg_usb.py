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

One device, chosen by its name on the bus (the launcher's rule; Goggles 3 and Integra share 2CA3:0020 and one
USB serial): choose() takes the one goggles in tinkerglass' USB mode, or the one `--goggles <name>` names
(SHRAMKO_GOGGLES), and refuses two. open_interface() opens interfaces of that device only. Nothing here sends
set_configuration() or any other request that changes the goggles' USB state.

A pipe has send(bytes), recv(timeout_ms) -> bytes (b'' on timeout), close(); `UsbGone` when the
device or the interface went away, `UsbBusy` when another program holds the interface.
"""
import os
import socket
import sys

VID, PID = 0x2CA3, 0x0020
MODE_BCD = 0x0540                # tinkerglass up to 0.4.0: control protocol 1, the three interfaces above
NEWER_BCDS = range(0x0541, 0x0550)   # 0x0541 = 0.5.0-dev, 0x0542 = its main (225afd69): another layout, protocol 2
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


TWO_TEXT = ("Two or more goggles in tinkerglass' USB mode are on USB (%s). This program opens one device only and "
            "opened none:\n  unplug the others, or run again with --goggles <name> to choose one.")


NEWER_PART = 'is newer than the one this version knows'
NEWER_TEXT = ('The tinkerglass on these goggles%s ' + NEWER_PART + ' (up to 0.4.0): an update of this program is\n'
              "  coming, and until then the PC screen works through tinkerglass' own PC Display.")


class NewerTinkerglass(OSError):
    """The goggles run a tinkerglass whose USB layout or control protocol this version does not speak. Nothing was
    started on them, and a retry cannot change it. `version` = what its Welcome says, '' when only USB was read."""

    def __init__(self, version=''):
        super().__init__(NEWER_TEXT % (' (%s)' % version if version else ''))


class TwoTinkerglass(OSError):
    """More than one goggles in tinkerglass' USB mode on USB, and none chosen with --goggles <name>."""

    def __init__(self, names):
        self.names = list(names)
        super().__init__(TWO_TEXT % ', '.join(self.names))


class TgDevice:
    """The one goggles this program uses. `key` is the device on the bus (Windows: the PnP instance id of its
    composite node; elsewhere bus and address), `name` its bus / product name for messages."""

    def __init__(self, key, name, nodes=(), dev=None):
        self.key, self.name, self.nodes, self.dev = key, name, list(nodes), dev

    def __eq__(self, other):
        return isinstance(other, TgDevice) and self.key == other.key

    def __hash__(self):
        return hash(self.key)

    def __repr__(self):
        return 'TgDevice(%r, %r)' % (self.key, self.name)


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

def _wanted():
    """The name `--goggles <name>` gave (the launcher puts it in SHRAMKO_GOGGLES), or ''."""
    return (os.environ.get('SHRAMKO_GOGGLES') or '').strip()


def _rev_tag(bcd=MODE_BCD):
    return 'vid_%04x&pid_%04x&rev_%04x' % (VID, PID, bcd)


def _windows_candidates(nodes, bcds=(MODE_BCD,)):
    """winpnp's DJI devices (grouped by physical device, from PnP data only) whose present nodes carry tinkerglass'
    hardware id REV_0540, whatever driver they have."""
    import winpnp
    revs = [_rev_tag(b) for b in bcds]
    return [d for d in winpnp.dji_devices(nodes) if d['kind'] != 'other'
            and any(rev in hw.lower() for rev in revs for n in d['nodes'] for hw in (n.get('hwids') or ()))]


def _choose_windows(nodes):
    import winpnp
    cands = _windows_candidates(nodes)
    newer = _windows_candidates(nodes, NEWER_BCDS)
    want = _wanted() or winpnp.SELECT['bus_name']
    if want or winpnp.SELECT['port']:
        # winpnp's own rule for --goggles (bus name or port), among the goggles in tinkerglass' USB mode only
        def named(found):
            return winpnp.pick_device([n for c in found for n in c['nodes']], want or None, winpnp.SELECT['port'])
        d = named(cands)
        if d is None and newer and named(newer) is not None:
            raise NewerTinkerglass()
        if d is None:
            raise NotInTinkerglassMode('the chosen goggles (%s) are not on USB in tinkerglass mode'
                                       % (want or winpnp.SELECT['port']))
    elif len(cands) > 1:
        raise TwoTinkerglass(c['bus_name'] or c['instance_id'] for c in cands)
    elif cands:
        d = cands[0]
    elif newer:
        raise NewerTinkerglass()
    else:
        raise NotInTinkerglassMode('no goggles in tinkerglass\' USB mode on USB')
    return TgDevice(d['instance_id'].upper(), d['bus_name'] or d['instance_id'], d['nodes'])


def _product(dev):
    """The USB product string (a GET_DESCRIPTOR read, as the launcher's own device choice does), or ''."""
    if not getattr(dev, 'iProduct', 0):
        return ''
    try:
        import usb.util
        return usb.util.get_string(dev, dev.iProduct) or ''
    except Exception:  # noqa: BLE001 - a name only for messages and --goggles
        return ''


def _bcd(dev):
    return getattr(dev, 'bcdDevice', None)


def _pyusb_candidates():
    """PyUSB devices 2CA3:0020 with a bcdDevice of tinkerglass (the cached device descriptor, no transfer),
    through the launcher's libusb-1.0 backend when it is there."""
    import usb.core
    backend = None
    try:
        import goggles_usb
        backend = goggles_usb.libusb1_backend()
    except Exception:  # noqa: BLE001 - the sender alone: PyUSB's default backend
        backend = None
    devs = usb.core.find(find_all=True, idVendor=VID, idProduct=PID, backend=backend) or []
    return [d for d in devs if _bcd(d) == MODE_BCD or _bcd(d) in NEWER_BCDS]


def _named(dev, want):
    """--goggles <name> names this device: its whole product string (any case), or its place on the bus
    `<bus>-<address>` as TwoTinkerglass lists it. Never a part of a name (review 39 m3)."""
    return want.lower() == _product(dev).strip().lower() or want == '%s-%s' % (dev.bus, dev.address)


def _choose_pyusb(devices):
    want = _wanted()
    if want:
        devices = [d for d in devices if _named(d, want)]
        if not devices:
            raise NotInTinkerglassMode('the chosen goggles (%s) are not on USB in tinkerglass mode' % want)
    known = [d for d in devices if _bcd(d) not in NEWER_BCDS]
    if devices and not known:
        raise NewerTinkerglass()
    devices = known
    if len(devices) > 1:            # two and no name, or two with the same name: never a guess (rule 3)
        raise TwoTinkerglass('%s at %s-%s' % (_product(d) or '2CA3:0020', d.bus, d.address) for d in devices)
    if not devices:
        raise NotInTinkerglassMode('no goggles in tinkerglass\' USB mode on USB')
    d = devices[0]
    return TgDevice(('usb', d.bus, d.address), _product(d) or 'bus %s address %s' % (d.bus, d.address), dev=d)


def choose(platform=None, nodes=None, devices=None):
    """The one goggles in tinkerglass' USB mode this program uses (read-only: nothing is opened or claimed).
    Raises NotInTinkerglassMode (none, or not the named one), TwoTinkerglass (two, none named) or NewerTinkerglass (only
    goggles whose tinkerglass this version does not know).
    `nodes` (Windows: winpnp.usb_nodes) and `devices` (elsewhere: PyUSB devices) are for tests."""
    if (platform or sys.platform) == 'win32':
        if nodes is None:
            import winpnp
            nodes = winpnp.usb_nodes()
        return _choose_windows(nodes)
    return _choose_pyusb(_pyusb_candidates() if devices is None else devices)


def path_instance(path):
    """PnP instance id of a device-interface path:
    \\\\?\\usb#vid_2ca3&pid_0020&mi_01#7&2104c440&0&0001#{guid} -> USB\\VID_2CA3&PID_0020&MI_01\\7&2104C440&0&0001"""
    p = path[4:] if path.startswith('\\\\?\\') else path
    if p.endswith('}'):
        p = p.rsplit('#', 1)[0]
    return p.replace('#', '\\').upper()


def device_paths(device, paths):
    """The interface paths (under tinkerglass' GUID) of `device` only: an interface's node has that device's
    composite node as its parent."""
    children = {n['id'].upper() for n in device.nodes if (n.get('parent') or '').upper() == device.key}
    return [p for p in paths if path_instance(p) in children]


def open_interface(protocol, device=None, platform=None, nodes=None, devices=None, paths=None, pipe=None):
    """Open the tinkerglass interface with this protocol (PROTO_*) on the chosen goggles only. With `device` (what
    the launcher chose for this round) the goggles are chosen again and must be the same device. Raises
    NotInTinkerglassMode, TwoTinkerglass, UsbBusy or UsbGone. The last four arguments are for tests."""
    what = NAMES.get(protocol, 'interface %d' % protocol)
    win = (platform or sys.platform) == 'win32'
    chosen = choose(platform, nodes, devices)
    if device is not None and chosen != device:
        raise NotInTinkerglassMode('the chosen goggles (%s) are no longer on USB in tinkerglass mode' % device.name)
    if win:
        make = pipe or WinUsbPipe
        busy = None
        for path in device_paths(chosen, winusb_paths() if paths is None else paths):
            p = make(path, what)
            try:
                cls, sub, proto = p.open()
            except UsbBusy as e:
                busy = e                       # can't tell its protocol; another interface may be ours
                continue
            except UsbGone:
                continue
            if (cls, sub, proto) == (TG_CLASS, TG_SUBCLASS, protocol):
                if p.ep_in is None or p.ep_out is None:
                    p.close()
                    raise UsbGone('the goggles\' %s has no bulk endpoint pair' % what)
                return p
            p.close()
        if busy is not None:
            raise UsbBusy('%s. Close the PC Display panel of the tinkerglass web app (or eyepiece-pc), then '
                          'try again.' % busy)
        raise NotInTinkerglassMode('the goggles\' tinkerglass %s is not on USB' % what)
    dev = chosen.dev
    try:
        cfg = dev.get_active_configuration()
    except Exception as e:  # noqa: BLE001 - never set_configuration(): this program does not change the USB state
        raise UsbGone('cannot read the active USB configuration of the goggles (%s); nothing was changed on '
                      'them' % e) from e
    for intf in cfg:
        if (intf.bInterfaceClass, intf.bInterfaceSubClass, intf.bInterfaceProtocol) == \
                (TG_CLASS, TG_SUBCLASS, protocol):
            p = (pipe or PyUsbPipe)(dev, intf, what)
            p.open()
            return p
    raise NotInTinkerglassMode('the goggles\' tinkerglass %s is not on USB' % what)


TCP_HOST = '127.0.0.1'
TCP_TEXT = ('TG_PIPE_TCP=%s is not used: it may only name a PC Display bridge on this PC, 127.0.0.1:<port> (host '
            'tests, docs/TINKERGLASS.md).\n  Nothing was sent. Unset TG_PIPE_TCP to stream to the goggles.')


class TcpRefused(ValueError):
    """TG_PIPE_TCP names something else than 127.0.0.1:<port>."""


def tcp_override():
    """(host, port) from TG_PIPE_TCP, for tests against a fake or host-built bridge on this PC. Only 127.0.0.1:<port>
    (or :<port>); anything else raises TcpRefused, so the variable can never send the picture off this PC."""
    v = os.environ.get('TG_PIPE_TCP', '').strip()
    if not v:
        return None
    host, _, port = v.rpartition(':')
    try:
        n = int(port)
    except ValueError:
        n = 0
    if (host or TCP_HOST) != TCP_HOST or not 0 < n < 65536:
        raise TcpRefused(TCP_TEXT % v)
    return TCP_HOST, n
