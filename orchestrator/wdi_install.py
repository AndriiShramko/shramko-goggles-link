"""Automatic USB driver installation through libwdi (the Zadig engine), via ctypes.

What this module adds next to ``winpnp.bind_winusb``:
  - ``winpnp.py`` binds Microsoft's *in-box* WinUSB driver (``winusb.inf`` from Windows) and can
    do nothing else;
  - libwdi (LGPLv3, https://github.com/pbatard/libwdi) additionally installs **libusb0
    (libusb-win32)** and **libusbK** — the last manual "Zadig -> libusb0" step (see the N3/DUML
    hint in ``n3_adb.py``) — with a generated, self-signed INF+CAT, the same engine Zadig uses.

libwdi is used as a separate ``libwdi.dll`` loaded through ctypes (the project's ctypes pattern,
see ``winpnp.py``), so the LGPLv3 "relinkable DLL" condition is met and the DLL can be replaced.
This is a *complement* to ``winpnp.py``: the existing in-box WinUSB binding is left untouched.

``libwdi.dll`` is looked up next to this module, at the repo root, in a frozen bundle
(``sys._MEIPASS``) and finally on the PATH. Build it with ``packaging/build_libwdi.py``.

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import ctypes as C
import os
import sys
import tempfile
from ctypes import wintypes as W

# wdi_driver_type (enum wdi_driver_type in libwdi.h)
DRIVER_WINUSB = 0
DRIVER_LIBUSB0 = 1
DRIVER_LIBUSBK = 2
DRIVER_CDC = 3
DRIVER_USER = 4

DRIVER_NAMES = {
    DRIVER_WINUSB: 'WinUSB',
    DRIVER_LIBUSB0: 'libusb0 (libusb-win32)',
    DRIVER_LIBUSBK: 'libusbK',
    DRIVER_CDC: 'USB serial (CDC)',
    DRIVER_USER: 'custom',
}

WDI_SUCCESS = 0

_LIB = None
_LIB_PATH = None


class WdiError(OSError):
    """A libwdi call failed. ``args[0]`` is the human-readable ``wdi_strerror`` text."""


# The ctypes structs below mirror libwdi.h. libwdi.dll is a Windows DLL, so the BOOL/DWORD fields use
# fixed c_int/c_uint: wintypes.BOOL/DWORD are c_long/c_ulong, which are 8 bytes on Linux x64 and would
# misalign the layout against the Windows C structs there.
class WDI_DEVICE_INFO(C.Structure):
    pass


WDI_DEVICE_INFO._fields_ = [
    ('next', C.POINTER(WDI_DEVICE_INFO)),
    ('vid', C.c_ushort),
    ('pid', C.c_ushort),
    ('is_composite', C.c_int),
    ('mi', C.c_ubyte),
    ('desc', C.c_char_p),
    ('driver', C.c_char_p),
    ('device_id', C.c_char_p),
    ('hardware_id', C.c_char_p),
    ('compatible_id', C.c_char_p),
    ('upper_filter', C.c_char_p),
    ('driver_version', C.c_ulonglong),
]


class WDI_OPTIONS_CREATE_LIST(C.Structure):
    _fields_ = [('list_all', C.c_int), ('list_hubs', C.c_int), ('trim_whitespaces', C.c_int)]


class WDI_OPTIONS_PREPARE_DRIVER(C.Structure):
    _fields_ = [('driver_type', C.c_int), ('vendor_name', C.c_char_p), ('device_guid', C.c_char_p),
                ('disable_cat', C.c_int), ('disable_signing', C.c_int), ('cert_subject', C.c_char_p),
                ('use_wcid_driver', C.c_int), ('external_inf', C.c_int)]


class WDI_OPTIONS_INSTALL_DRIVER(C.Structure):
    _fields_ = [('hWnd', W.HWND), ('install_filter_driver', C.c_int), ('pending_install_timeout', C.c_uint)]


def _find_dll():
    """Absolute path to libwdi.dll, or the bare name so ctypes searches the PATH."""
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(here, 'libwdi.dll'),
        os.path.join(os.path.dirname(here), 'libwdi.dll'),          # repo root (dev tree)
    ]
    meipass = getattr(sys, '_MEIPASS', None)                          # PyInstaller frozen bundle
    if meipass:
        candidates.append(os.path.join(meipass, 'libwdi.dll'))
    candidates.append('libwdi.dll')
    for path in candidates:
        if os.path.isfile(path):
            return path
    return 'libwdi.dll'


def _lib():
    """Load libwdi.dll once and declare the API surface (WINAPI/__stdcall, as in libwdi.h)."""
    global _LIB, _LIB_PATH
    if _LIB is not None:
        return _LIB
    path = _find_dll()
    loader = C.WinDLL if hasattr(C, 'WinDLL') else C.CDLL  # WinDLL is Windows-only; CDLL keeps the not-found path working elsewhere
    try:
        lib = loader(path)
    except OSError as exc:
        raise WdiError('cannot load libwdi.dll (looked next to this module, at the repo root, in the '
                       'bundle and on PATH): %s — build it with packaging/build_libwdi.py' % exc) from exc
    _LIB_PATH = path
    lib.wdi_strerror.restype = C.c_char_p
    lib.wdi_strerror.argtypes = [C.c_int]
    lib.wdi_is_driver_supported.restype = C.c_int
    lib.wdi_is_driver_supported.argtypes = [C.c_int, C.c_void_p]
    lib.wdi_create_list.restype = C.c_int
    lib.wdi_create_list.argtypes = [C.POINTER(C.POINTER(WDI_DEVICE_INFO)),
                                    C.POINTER(WDI_OPTIONS_CREATE_LIST)]
    lib.wdi_destroy_list.restype = C.c_int
    lib.wdi_destroy_list.argtypes = [C.POINTER(WDI_DEVICE_INFO)]
    lib.wdi_prepare_driver.restype = C.c_int
    lib.wdi_prepare_driver.argtypes = [C.POINTER(WDI_DEVICE_INFO), C.c_char_p, C.c_char_p,
                                       C.POINTER(WDI_OPTIONS_PREPARE_DRIVER)]
    lib.wdi_install_driver.restype = C.c_int
    lib.wdi_install_driver.argtypes = [C.POINTER(WDI_DEVICE_INFO), C.c_char_p, C.c_char_p,
                                       C.POINTER(WDI_OPTIONS_INSTALL_DRIVER)]
    lib.wdi_set_log_level.restype = C.c_int
    lib.wdi_set_log_level.argtypes = [C.c_int]
    _LIB = lib
    return lib


def dll_path():
    """Where libwdi.dll was loaded from (or the bare name if it is still on the PATH)."""
    _lib()
    return _LIB_PATH


def strerror(errcode):
    """The short human-readable description libwdi gives for a return code."""
    s = _lib().wdi_strerror(errcode)
    return s.decode('utf-8', 'replace') if s else 'libwdi error %d' % errcode


def is_driver_supported(driver_type):
    """True if this libwdi.dll has the ``driver_type`` driver files embedded in it."""
    return bool(_lib().wdi_is_driver_supported(driver_type, None))


def set_log_level(level):
    """0=debug 1=info 2=warning 3=error 4=none (wdi_log_level)."""
    return _lib().wdi_set_log_level(level)


def _walk_list(head):
    """Yield each ``WDI_DEVICE_INFO`` of a wdi_create_list chain."""
    node = head
    while node:
        info = node.contents
        yield info
        node = info.next


def list_devices(list_all=True):
    """``[{vid, pid, mi, is_composite, desc, hardware_id, device_id, driver}]`` of USB devices.

    With ``list_all`` every device is listed, not only the driverless ones (what Zadig shows by
    default is the driverless filter; the installer wants the full list to match a plugged device).
    """
    lib = _lib()
    opts = WDI_OPTIONS_CREATE_LIST()
    opts.list_all = list_all
    opts.list_hubs = False
    opts.trim_whitespaces = True
    head = C.POINTER(WDI_DEVICE_INFO)()
    out = []
    if lib.wdi_create_list(C.byref(head), C.byref(opts)) == WDI_SUCCESS:
        try:
            for info in _walk_list(head):
                out.append(dict(vid=info.vid, pid=info.pid, mi=info.mi,
                                is_composite=bool(info.is_composite), desc=info.desc,
                                hardware_id=info.hardware_id, device_id=info.device_id,
                                driver=info.driver))
        finally:
            lib.wdi_destroy_list(head)
    return out


def install_driver(vid, pid, driver_type, mi=None, desc=None, vendor_name=None,
                   inf_name='shramko_device.inf', work_dir=None, log=print,
                   install_filter_driver=False, pending_install_timeout=0):
    """Install ``driver_type`` for the USB device ``VID:PID`` through libwdi.

    Generates a device-specific INF+CAT (``wdi_prepare_driver``) into ``work_dir`` (a temp dir by
    default), then installs it on the matching plugged device (``wdi_install_driver``); with no
    matching device the driver package is installed generically (the Device Manager route).
    ``driver_type`` is one of ``DRIVER_WINUSB`` / ``DRIVER_LIBUSB0`` / ``DRIVER_LIBUSBK``; for a
    composite device such as the goggles pass ``mi`` (the interface number). The install step may
    raise one UAC prompt — libwdi's installer runs elevated. Returns True; raises ``WdiError``.
    """
    lib = _lib()
    if not os.path.isdir(work_dir):
        work_dir = tempfile.mkdtemp(prefix='shramko-wdi-')
    if driver_type not in DRIVER_NAMES:
        raise WdiError('unknown driver_type %r' % (driver_type,))

    dev = WDI_DEVICE_INFO()
    dev.vid = vid
    dev.pid = pid
    dev.desc = (desc or 'Shramko Goggles Link').encode('ascii', 'replace')
    if mi is not None:
        dev.is_composite = True
        dev.mi = mi
    vendor_b = vendor_name.encode('ascii', 'replace') if vendor_name else None

    prep = WDI_OPTIONS_PREPARE_DRIVER()
    prep.driver_type = driver_type
    if vendor_b is not None:
        prep.vendor_name = vendor_b
    rc = lib.wdi_prepare_driver(C.byref(dev), os.path.abspath(work_dir).encode(), inf_name.encode(),
                                C.byref(prep))
    if rc != WDI_SUCCESS:
        raise WdiError('wdi_prepare_driver(%s): %s' % (DRIVER_NAMES[driver_type], strerror(rc)))
    log('libwdi: %s driver files prepared in %s' % (DRIVER_NAMES[driver_type], work_dir))

    opts = WDI_OPTIONS_CREATE_LIST()
    opts.list_all = True
    opts.list_hubs = True
    opts.trim_whitespaces = True
    head = C.POINTER(WDI_DEVICE_INFO)()
    installed = False
    if lib.wdi_create_list(C.byref(head), C.byref(opts)) == WDI_SUCCESS:
        try:
            for info in _walk_list(head):
                if info.vid != vid or info.pid != pid:
                    continue
                if mi is not None and info.mi != mi:
                    continue
                hardware_id, device_id = info.hardware_id, info.device_id   # keep the buffers alive
                dev.hardware_id = hardware_id
                dev.device_id = device_id
                dev.is_composite = info.is_composite
                dev.mi = info.mi
                inst = WDI_OPTIONS_INSTALL_DRIVER()
                inst.install_filter_driver = install_filter_driver
                inst.pending_install_timeout = pending_install_timeout
                rc = lib.wdi_install_driver(C.byref(dev), os.path.abspath(work_dir).encode(),
                                            inf_name.encode(), C.byref(inst))
                if rc != WDI_SUCCESS:
                    raise WdiError('wdi_install_driver: %s' % strerror(rc))
                installed = True
                log('libwdi: %s installed on VID_%04X&PID_%04X (MI_%02X)' % (
                    DRIVER_NAMES[driver_type], vid, pid, info.mi))
        finally:
            lib.wdi_destroy_list(head)

    if not installed:
        inst = WDI_OPTIONS_INSTALL_DRIVER()
        inst.install_filter_driver = install_filter_driver
        inst.pending_install_timeout = pending_install_timeout
        rc = lib.wdi_install_driver(C.byref(dev), os.path.abspath(work_dir).encode(),
                                    inf_name.encode(), C.byref(inst))
        if rc != WDI_SUCCESS:
            raise WdiError('wdi_install_driver: %s' % strerror(rc))
        log('libwdi: %s driver package installed (no matching plugged device)' % DRIVER_NAMES[driver_type])
    return True


def bind_libusb0(vid=0x2CA3, pid=0x0020, mi=None, log=print):
    """Install the libusb0 (libusb-win32) driver on a DJI device — the libwdi counterpart to
    ``winpnp.bind_winusb`` (which installs Microsoft's in-box WinUSB and nothing else).

    This is the driver the N3/DUML path used to ask for by hand (the "Zadig -> libusb0" hint);
    libwdi generates the INF + self-signed CAT and installs it behind one UAC prompt. ``mi``
    selects one interface of the composite goggles (the DUML bulk interface); without it the first
    matching device is taken. Returns True; raises ``WdiError``.
    """
    return install_driver(vid, pid, DRIVER_LIBUSB0, mi=mi, desc='DJI Goggles', log=log)


if __name__ == '__main__':
    print('libwdi.dll:', dll_path())
    for t, name in sorted(DRIVER_NAMES.items()):
        print('  driver %-24s embedded: %s' % (name, is_driver_supported(t)))
    for d in list_devices():
        print('  VID_%04X&PID_%04X MI_%02X %s' % (d['vid'], d['pid'], d['mi'], d['desc'] or ''))