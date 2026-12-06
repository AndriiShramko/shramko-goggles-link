# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tinkerglass guard: our own service-mode path never acts on goggles that run tinkerglass.

tinkerglass (https://github.com/tinkerglass-org/tinkerglass, AGPL-3.0-or-later) is a mod platform for DJI
Goggles 3 that the user installs from its own web app. While its session runs, the goggles are in tinkerglass'
USB mode: the same VID:PID 2CA3:0020, bcdDevice 0x0540, and three interfaces of its own (class ff, subclass 0x54)
that Windows binds to WinUSB under one device-interface GUID. On such goggles an adb enable (DUML) would switch
that USB mode off, and our receiver would be installed next to tinkerglass' mods. The two must never act on the
same goggles, so the install path stops before its first adb query or DUML packet (reach_service_mode).

present() says, read-only, whether such goggles are on USB:
- Windows: SetupAPI lists the present device interfaces under tinkerglass' GUID. Nothing is opened.
- elsewhere: PyUSB's device list, a 2CA3:0020 device whose device descriptor has bcdDevice 0x0540. Nothing is
  claimed.
It never raises: a USB stack that cannot be read gives False, and the path goes on as it did before this guard.

The values are tinkerglass' contract (contract/device.json `usb` in its repository). Measured live 2026-12-05 on a
Goggles 3 with firmware 01.00.1600 and tinkerglass 0.1.1: the three interfaces were listed under this GUID.
"""
import sys

VID, PID = 0x2CA3, 0x0020
MODE_BCD = 0x0540
TG_GUID = '{FB3E79DB-1002-4C4B-8308-ED6AE1D27E4A}'

GUARD_TEXT = ('These goggles run tinkerglass (its USB mode is on). Nothing was sent to them and nothing was installed:\n'
              '  this program\'s own receiver and tinkerglass must not act on the same goggles.\n'
              '  To use this program: switch the goggles off, then on with Back held (tinkerglass\' boot bypass:\n'
              '  they start stock), then run this program again. To show the PC screen through tinkerglass instead,\n'
              '  use its own PC Display.')


def _windows_paths(guid=TG_GUID):
    """Device-interface paths of the present interfaces published under `guid` (SetupAPI; nothing is opened)."""
    import ctypes as C
    from ctypes import wintypes as W

    class GUID(C.Structure):
        _fields_ = [('Data1', W.DWORD), ('Data2', W.WORD), ('Data3', W.WORD), ('Data4', C.c_ubyte * 8)]

    class IFDATA(C.Structure):
        _fields_ = [('cbSize', W.DWORD), ('InterfaceClassGuid', GUID), ('Flags', W.DWORD), ('Reserved', C.c_void_p)]

    h = guid.strip('{}').replace('-', '')
    g = GUID(int(h[0:8], 16), int(h[8:12], 16), int(h[12:16], 16))
    for i in range(8):
        g.Data4[i] = int(h[16 + 2 * i:18 + 2 * i], 16)
    s = C.WinDLL('setupapi', use_last_error=True)
    s.SetupDiGetClassDevsW.restype = C.c_void_p
    s.SetupDiGetClassDevsW.argtypes = [C.POINTER(GUID), C.c_wchar_p, W.HWND, W.DWORD]
    s.SetupDiEnumDeviceInterfaces.argtypes = [C.c_void_p, C.c_void_p, C.POINTER(GUID), W.DWORD, C.POINTER(IFDATA)]
    s.SetupDiGetDeviceInterfaceDetailW.argtypes = [C.c_void_p, C.POINTER(IFDATA), C.c_void_p, W.DWORD,
                                                   C.POINTER(W.DWORD), C.c_void_p]
    s.SetupDiDestroyDeviceInfoList.argtypes = [C.c_void_p]
    DIGCF_PRESENT, DIGCF_DEVICEINTERFACE = 0x02, 0x10
    devs = s.SetupDiGetClassDevsW(C.byref(g), None, None, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE)
    if not devs or devs == C.c_void_p(-1).value:
        return []
    paths = []
    try:
        i = 0
        while True:
            ifd = IFDATA()
            ifd.cbSize = C.sizeof(IFDATA)
            if not s.SetupDiEnumDeviceInterfaces(devs, None, C.byref(g), i, C.byref(ifd)):
                break
            i += 1
            need = W.DWORD(0)
            s.SetupDiGetDeviceInterfaceDetailW(devs, C.byref(ifd), None, 0, C.byref(need), None)
            if not need.value:
                continue
            buf = C.create_string_buffer(need.value)
            # SP_DEVICE_INTERFACE_DETAIL_DATA_W.cbSize: 8 on 64-bit Python, 6 on 32-bit
            C.cast(buf, C.POINTER(W.DWORD))[0] = 8 if C.sizeof(C.c_void_p) == 8 else 6
            if s.SetupDiGetDeviceInterfaceDetailW(devs, C.byref(ifd), buf, need, None, None):
                paths.append(C.wstring_at(C.addressof(buf) + 4))
    finally:
        s.SetupDiDestroyDeviceInfoList(devs)
    return paths


def _pyusb_devices():
    import usb.core
    return list(usb.core.find(find_all=True, idVendor=VID, idProduct=PID) or [])


def detect(platform=None, windows_paths=None, devices=None):
    """True when goggles in tinkerglass' USB mode are on USB. May raise; present() is the caller's function."""
    if (platform or sys.platform) == 'win32':
        want = 'vid_%04x&pid_%04x' % (VID, PID)
        return any(want in p.lower() for p in (windows_paths or _windows_paths)())
    return any(getattr(d, 'bcdDevice', None) == MODE_BCD for d in (devices or _pyusb_devices)())


def present():
    """Read-only, never raises: False when the USB state cannot be read (the path then goes on as before)."""
    try:
        return bool(detect())
    except Exception:  # noqa: BLE001 - a broken USB stack is not a reason to stop: the old path decides
        return False
