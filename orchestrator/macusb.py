"""macOS USB inspection for the launcher - the counterpart of winpnp.py on Windows.

Windows learns everything about the goggles from Plug-and-Play (SetupAPI/CfgMgr): which device is
present, which driver sits on each interface, which mode the goggles are in. macOS has no equivalent
registry of per-interface drivers, and it does not need one: libusb reaches the goggles' vendor
interfaces directly, with no driver to install or swap. So this module answers the few questions the
launcher actually asks - is the goggles device present, in which mode, under what name, and is
something else holding it - using libusb (through PyUSB) plus `system_profiler` for friendly names.

What it deliberately does NOT do (and why it is safe to leave out on macOS):
  - bind or swap a USB driver: libusb needs none for a vendor interface on macOS;
  - detect/close DJI Assistant: killing another app is the user's call, so the launcher just asks
    the user to close it (see dji_assistant_processes / close_dji_assistant below);
  - list goggles seen in the past: macOS keeps no such list that is cheap to read.

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import json
import subprocess
import sys

import duml

VID = duml.VID          # 0x2CA3
PID = duml.PID          # 0x0020

# DJI products that share the goggles' USB id and are certainly not goggles (start of the name).
_NOT_GOGGLES = ('avata', 'mavic', 'mini', 'air', 'neo', 'flip', 'inspire', 'matrice', 'phantom', 'rc',
                'osmo', 'action', 'pocket', 'mic', 'ronin', 'o3', 'o4')

ADB_IFACE = (0xFF, 0x42, 0x01)      # the Android ADB interface class/subclass/protocol


_LIBUSB_PATHS = ('/opt/homebrew/lib/libusb-1.0.dylib',      # Apple-silicon Homebrew
                 '/usr/local/lib/libusb-1.0.dylib',         # Intel Homebrew
                 '/opt/local/lib/libusb-1.0.dylib')         # MacPorts
_BACKEND = {}


def libusb_backend():
    """A PyUSB libusb-1.0 backend, found without needing Homebrew.

    Order: (1) the `libusb-package` pip wheel, which ships a prebuilt libusb for macOS - this is what
    the no-Homebrew install uses, so nothing has to be installed system-wide; (2) Homebrew's libusb
    (not on the default dyld path on Apple silicon); (3) PyUSB's own default search. None lets PyUSB
    fall back on its own.
    """
    if 'be' in _BACKEND:
        return _BACKEND['be']
    be = None
    try:                                   # (1) pip-provided libusb (no Homebrew needed)
        import libusb_package
        be = libusb_package.get_libusb1_backend()
    except Exception:  # noqa: BLE001
        be = None
    if be is None:
        try:                               # (2) Homebrew's dylib, then (3) the default search
            import os
            import usb.backend.libusb1 as L1
            for p in _LIBUSB_PATHS:
                if os.path.exists(p):
                    be = L1.get_backend(find_library=lambda _n, p=p: p)
                    if be:
                        break
            if be is None:
                be = L1.get_backend()
        except Exception:  # noqa: BLE001
            be = None
    _BACKEND['be'] = be
    return be


def have_pyusb():
    try:
        import usb.core  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def _string(dev, index):
    if not index:
        return None
    try:
        import usb.util
        return usb.util.get_string(dev, index)
    except Exception:  # noqa: BLE001 - reading a string descriptor can fail if the device is held
        return None


def usb_kind(name):
    """'goggles' | 'other' | 'unknown' from a DJI product name (same rule as winpnp.usb_kind)."""
    low = (name or '').strip().lower()
    if 'goggle' in low:
        return 'goggles'
    if low.startswith(_NOT_GOGGLES):
        return 'other'
    return 'unknown'


def _interfaces(dev):
    """[(number, class, subclass, protocol)] of the active configuration, or [] if unreadable."""
    try:
        cfg = dev.get_active_configuration()
    except Exception:  # noqa: BLE001
        return []
    out = []
    for intf in cfg:
        out.append((intf.bInterfaceNumber, intf.bInterfaceClass, intf.bInterfaceSubClass,
                    intf.bInterfaceProtocol))
    return out


def _mode_from_interfaces(ifaces):
    """'stock' | 'adb' | 'unknown' from the interface list (mirrors winpnp.mode).

    Stock goggles expose bulk interfaces MI_03..MI_07; in service (ADB) mode the device
    re-enumerates as a serial port plus the ADB interface (class ff/42/01) only.
    """
    nums = {n for (n, _c, _s, _p) in ifaces}
    if nums & {3, 4, 5, 6, 7}:
        return 'stock'
    if any((c, s, p) == ADB_IFACE for (_n, c, s, p) in ifaces):
        return 'adb'
    if nums and nums <= {0, 1, 2}:
        return 'adb'
    return 'unknown'


def inventory():
    """Every USB device right now: list of {vid, pid, name, serial, is_dji}.

    Whole devices only (libusb enumerates devices, not per-interface nodes like Windows), which is
    exactly what the 'what appeared on USB' messages want. Product names are read best-effort.
    """
    if not have_pyusb():
        return []
    import usb.core
    out = []
    try:
        devs = list(usb.core.find(find_all=True, backend=libusb_backend()) or [])
    except Exception:  # noqa: BLE001
        return []
    for dev in devs:
        vid, pid = int(dev.idVendor), int(dev.idProduct)
        is_dji = vid == VID
        # Only pay the cost of opening DJI devices for their product string; others get vid:pid.
        name = _string(dev, dev.iProduct) if is_dji else None
        try:
            serial = _string(dev, dev.iSerialNumber) if is_dji else None
        except Exception:  # noqa: BLE001
            serial = None
        out.append(dict(vid=vid, pid=pid, name=name, serial=serial, is_dji=is_dji))
    return out


def usb_label(node):
    """Short human name of a USB device for messages."""
    dji = node['vid'] == VID
    name = (node.get('name') or '').split('-')[0] if dji else (node.get('name') or '')
    name = name or 'USB device'
    return '%s (%sUSB id %04X:%04X)' % (name, 'DJI, ' if dji else '', node['vid'], node['pid'])


def inventory_key(node):
    """Stable key for one physical device, so a replug counts as a new appearance."""
    return (node['vid'], node['pid'], node.get('serial') or '')


def find_goggles():
    """Return {present, mode, name, busy, interfaces} for the goggles, or present=False.

    mode is 'absent' | 'stock' | 'adb' | 'unknown'. 'busy' is True when the goggles are on USB but
    their configuration could not be read (another program holds them). The goggles are picked the
    way Windows picks them: among DJI 2CA3:0020 devices, the one that calls itself "Goggles..." wins,
    an unknown-named one is accepted (it reports its real model later over DUML), and a device that
    is clearly a drone or controller is never taken.
    """
    absent = dict(present=False, mode='absent', name='', busy=False, interfaces=[])
    if not have_pyusb():
        return absent
    import usb.core
    try:
        devs = list(usb.core.find(find_all=True, idVendor=VID, idProduct=PID, backend=libusb_backend()) or [])
    except Exception:  # noqa: BLE001
        return absent
    if not devs:
        return absent

    candidates = []
    for dev in devs:
        name = _string(dev, dev.iProduct)
        candidates.append((usb_kind(name), name, dev))
    for want in ('goggles', 'unknown'):
        for kind, name, dev in candidates:
            if kind != want:
                continue
            ifaces = _interfaces(dev)
            busy = not ifaces
            mode = _mode_from_interfaces(ifaces) if ifaces else 'unknown'
            short = (name or '').split('-')[0] or 'DJI device 2CA3:0020'
            return dict(present=True, mode=mode, name=short, busy=busy, interfaces=ifaces)
    return absent          # only other DJI products with this id are connected (a drone, a controller)


def other_dji(inv=None):
    """Connected DJI devices that are not the goggles (a drone, a remote controller on another port)."""
    inv = inventory() if inv is None else inv
    return [n for n in inv if n['is_dji'] and usb_kind(n.get('name')) == 'other']


def display_adapters():
    """Human names of the displays/GPUs, from system_profiler. Best-effort, for the log."""
    if sys.platform != 'darwin':
        return []
    try:
        r = subprocess.run(['system_profiler', '-json', 'SPDisplaysDataType'],
                           capture_output=True, text=True, timeout=20)
        data = json.loads(r.stdout)
        out = []
        for gpu in data.get('SPDisplaysDataType', []):
            model = gpu.get('sppci_model') or gpu.get('_name') or 'GPU'
            out.append(model)
        return out or ['(unknown)']
    except Exception:  # noqa: BLE001
        return ['(unknown)']


# ---- kept so the launcher can call them uniformly; on macOS they are intentionally no-ops --------

def dji_assistant_processes():
    """Windows auto-closes DJI Assistant 2 (it keeps the goggles to itself). On macOS we never kill
    another app for the user, so this reports none and the launcher asks the user to close it."""
    return []


def close_dji_assistant(log=print):
    return 0, 0


def known_goggles():
    """macOS keeps no cheap list of USB devices seen in the past."""
    return []


if __name__ == '__main__':
    if not have_pyusb():
        print('pyusb not installed: pip3 install pyusb (and `brew install libusb`)')
        raise SystemExit(1)
    print('goggles:', find_goggles())
    print('other DJI:', [usb_label(n) for n in other_dji()])
    print('displays:', display_adapters())
