"""USB transport for the DJI Goggles 3 DUML link (Windows/Linux via PyUSB).

On Windows the goggles' bulk interfaces (MI03-MI07) are bound to DJI's own
libusb-win32 driver (dji_bulk.inf), so PyUSB's libusb0 backend reaches them with
no driver swap. Ported from grom-labs/toolya cli/src/usb.rs (AGPL-3.0).

detect()  - read-only handshake, returns model + firmware (does NOT change state)
enable()  - run the adb-enable plan (temporary root; the goggles re-enumerate)
"""
import sys
import time

import usb.core
import usb.util

import duml

DRAIN_MS = 200
HS_MS = 300
SCAN_MS = 150
ENABLE_WAIT_MS = 5000


def _find_dji_dll():
    import os
    sysroot = os.environ.get('SystemRoot', r'C:\Windows')
    for dll in (os.path.join(sysroot, 'System32', 'libusb0_dji.dll'),
                r'C:\Windows\System32\libusb0_dji.dll'):
        if os.path.isfile(dll):
            return dll
    raise RuntimeError('libusb0_dji.dll (64-bit) not found. Install DJI Assistant 2 (Consumer Drones Series).')


def _windows_backend():
    """PyUSB libusb0 backend patched for DJI's libusb0 fork.

    DJI's 64-bit libusb0 build adds a 512-byte `location` field to the device
    structure, so the stock PyUSB device struct is mis-aligned and enumeration
    reads garbage / crashes. This mirrors the DjiDevice layout from
    Ammaar-Alam/goggles-bridge goggles_bridge/usb_transport.py (GPL-3.0).
    """
    import ctypes as C
    import usb.backend.libusb0 as libusb
    dll = _find_dji_dll()
    if libusb.get_backend(find_library=lambda _n: dll) is None:
        raise RuntimeError('cannot load %s' % dll)
    from pathlib import Path
    if Path(libusb._lib._name).resolve() != Path(dll).resolve():
        raise RuntimeError('a different libusb0 DLL is already loaded: %s' % libusb._lib._name)

    class DjiDevice(C.Structure):
        _pack_ = 1
    DjiDevice._fields_ = [
        ('next', C.POINTER(DjiDevice)), ('prev', C.POINTER(DjiDevice)),
        ('filename', C.c_char * 512), ('location', C.c_char * 512),
        ('bus', C.POINTER(libusb._usb_bus)), ('descriptor', libusb._usb_device_descriptor),
        ('config', C.POINTER(libusb._usb_config_descriptor)), ('dev', C.c_void_p),
        ('devnum', C.c_uint8), ('num_children', C.c_uint8),
        ('children', C.POINTER(C.POINTER(DjiDevice))),
    ]
    if DjiDevice.descriptor.offset != 1048 or C.sizeof(DjiDevice) != 1092:
        raise RuntimeError('unexpected DJI device struct layout (descriptor@%d size=%d); '
                           'this libusb0_dji.dll build differs from the tested one'
                           % (DjiDevice.descriptor.offset, C.sizeof(DjiDevice)))

    class Backend(libusb._LibUSB):
        def enumerate_devices(self):
            for device in super().enumerate_devices():
                yield C.cast(C.pointer(device), C.POINTER(DjiDevice)).contents

    libusb._lib.usb_open.argtypes = [C.POINTER(DjiDevice)]
    return Backend()


def _backend():
    if sys.platform == 'win32':
        return _windows_backend()
    return None  # libusb1 default on Linux/macOS


class Pipe:
    """One DUML data path: a specific libusb device + interface + bulk endpoints."""
    def __init__(self, dev, iface, ep_out, ep_in):
        self.dev = dev
        self.iface = iface
        self.ep_out = ep_out
        self.ep_in = ep_in          # full IN address (0x80 | n)


class Goggles:
    def __init__(self, devices):
        self.devices = devices
        self.adb_mode = False
        self.iface_summary = []
        self.pipes = []
        self._scan(devices)

    @classmethod
    def open(cls):
        devices = list(usb.core.find(find_all=True, idVendor=duml.VID,
                                     idProduct=duml.PID, backend=_backend()) or [])
        if not devices:
            raise RuntimeError('goggles not found (VID 0x2CA3 PID 0x0020) - plugged in?')
        return cls(devices)

    def _scan(self, devices):
        # On Windows the DJI libusb driver binds each bulk interface as its own
        # device node, so one goggles shows up as several libusb devices, each
        # exposing a single interface. Collect every interface across them.
        plan_ports = duml.enable_plan()['ports']
        wanted = {(p.ep_out, p.ep_in | 0x80) for p in plan_ports}
        for dev in devices:
            try:
                cfg = dev.get_active_configuration()
            except usb.core.USBError:
                continue
            for intf in cfg:
                addrs = {ep.bEndpointAddress for ep in intf}
                sig = '%d %02x/%02x/%02x eps=%s' % (
                    intf.bInterfaceNumber, intf.bInterfaceClass, intf.bInterfaceSubClass,
                    intf.bInterfaceProtocol, sorted('%#04x' % e for e in addrs))
                if sig not in self.iface_summary:
                    self.iface_summary.append(sig)
                if (intf.bInterfaceClass, intf.bInterfaceSubClass, intf.bInterfaceProtocol) == (0xFF, 0x42, 0x01):
                    self.adb_mode = True
                for ep_out, ep_in in wanted:
                    if ep_out in addrs and ep_in in addrs:
                        self.pipes.append(Pipe(dev, intf.bInterfaceNumber, ep_out, ep_in))

    # ---- low level -------------------------------------------------------
    def _write(self, pipe, data):
        pipe.dev.write(pipe.ep_out, data, timeout=500)

    def _read(self, pipe, length=65536, timeout_ms=HS_MS):
        """Return bytes, b'' on timeout, or raise usb.core.USBError on disconnect."""
        try:
            return bytes(pipe.dev.read(pipe.ep_in, length, timeout=timeout_ms))
        except usb.core.USBError as e:
            if e.errno == 110 or 'timeout' in str(e).lower() or getattr(e, 'backend_error_code', None) == -116:
                return b''
            raise

    def _drain(self, pipe):
        for _ in range(15):
            if not self._read(pipe, 65536, DRAIN_MS):
                break

    def _handshake(self, pipe, plan):
        blob = bytearray()
        for i, pkt in enumerate(plan['handshake']):
            try:
                self._write(pipe, pkt)
            except usb.core.USBError:
                break
            time.sleep(0.05 if i < plan['init_count'] else 0.06)
            data = self._read(pipe, 65536, HS_MS)
            if data:
                blob.extend(data)
                if plan['expect'] in blob:
                    return bytes(blob)
        for _ in range(20):
            data = self._read(pipe, 65536, HS_MS)
            if data:
                blob.extend(data)
                if plan['expect'] in blob:
                    return bytes(blob)
        return bytes(blob)

    # ---- public ----------------------------------------------------------
    def detect(self):
        """Read-only: handshake each pipe, return dict(model, device_id, firmware)."""
        plan = duml.enable_plan()
        if self.adb_mode:
            return dict(model=None, device_id=None, firmware=None, adb=True,
                        note='ADB already enabled (Android interface present)')
        last = dict(model=None, device_id=None, firmware=None, adb=False, note=None)
        for pipe in self.pipes:
            try:
                usb.util.claim_interface(pipe.dev, pipe.iface)
            except usb.core.USBError:
                continue
            try:
                self._drain(pipe)
                blob = self._handshake(pipe, plan)
            finally:
                try:
                    usb.util.release_interface(pipe.dev, pipe.iface)
                except usb.core.USBError:
                    pass
            dev_id, fw = duml.parse_version(blob)
            if dev_id or fw:
                last = dict(model=duml.model_name(dev_id), device_id=dev_id, firmware=fw,
                            adb=False, iface=pipe.iface, ep=hex(pipe.ep_out),
                            handshake_ok=plan['expect'] in blob, raw_len=len(blob))
                if plan['expect'] in blob:
                    return last
        return last

    def enable(self, log=print):
        """Run the adb-enable plan on the live DUML pipe. Returns True on success."""
        plan = duml.enable_plan()
        for pipe in self.pipes:
            try:
                usb.util.claim_interface(pipe.dev, pipe.iface)
            except usb.core.USBError:
                continue
            try:
                self._drain(pipe)
                blob = self._handshake(pipe, plan)
                if plan['expect'] not in blob:
                    log('iface %d: no </dji>' % pipe.iface)
                    continue
                dev_id, fw = duml.parse_version(blob)
                log('handshake ok (iface %d) device %s fw %s' % (pipe.iface, dev_id, fw))
                return self._run_enable(pipe, plan, log)
            finally:
                try:
                    usb.util.release_interface(pipe.dev, pipe.iface)
                except usb.core.USBError:
                    pass
        raise RuntimeError('no DUML pipe answered </dji>: ' + '; '.join(self.iface_summary))

    def _run_enable(self, pipe, plan, log):
        time.sleep(0.2)
        self._drain(pipe)
        log('enabling adb (cmd_id 0x64)...')
        if self._send_and_wait(pipe, plan['enable'], ENABLE_WAIT_MS, log):
            return True
        log('cmd_id 0x64 did not switch - scanning 0x60-0x6F...')
        for pkt in plan['candidates']:
            cid = pkt[10]
            try:
                self._write(pipe, pkt)
            except usb.core.USBError:
                log('adb enabled by cmd_id 0x%02x' % cid)
                return True
            for _ in range(8):
                try:
                    r = self._read(pipe, 1024, SCAN_MS)
                except usb.core.USBError:
                    log('adb enabled by cmd_id 0x%02x' % cid)
                    return True
                if r and len(r) >= 11 and r[8] == 0xC0 and r[10] == cid:
                    break
                if not r:
                    break
            time.sleep(0.2)
        return False

    def _send_and_wait(self, pipe, pkt, wait_ms, log):
        try:
            self._write(pipe, pkt)
        except usb.core.USBError:
            log('adb enabled by cmd_id 0x%02x' % pkt[10])
            return True
        deadline = time.monotonic() + wait_ms / 1000.0
        while time.monotonic() < deadline:
            try:
                self._read(pipe, 1024, SCAN_MS)
            except usb.core.USBError:
                log('adb enabled by cmd_id 0x%02x' % pkt[10])
                return True
        return False


if __name__ == '__main__':
    g = Goggles.open()
    print('libusb devices with 2ca3:0020:', len(g.devices))
    print('interfaces seen:')
    for s in g.iface_summary:
        print('  iface', s)
    print('duml pipes:', [(p.iface, hex(p.ep_out), hex(p.ep_in)) for p in g.pipes])
    print('detect:', g.detect())
