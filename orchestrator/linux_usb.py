"""The DJI goggles on USB as Linux lists them in /sys/bus/usb/devices (#112): name, interfaces and place, readable by
every user. Nothing is opened and nothing is sent, so it also works without the udev rule, when PyUSB cannot even read
the interfaces ("Access denied"). Used by the Linux launcher.

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
from pathlib import Path
from types import SimpleNamespace

import device_profiles
import duml
import goggles_usb

SYSFS = Path('/sys/bus/usb/devices')
# The one text about the missing udev rule, for every Linux path that talks to goggles.
UDEV_TEXT = ('Linux does not let this user open the goggles: the udev rule of this program is not installed.\n'
             '  Run once: bash linux/setup.sh\n'
             '  Then unplug the goggles, plug them in again and start again.')


def _read(path):
    try:
        return path.read_text(encoding='utf-8', errors='replace').strip()
    except OSError:
        return ''


def _number(path, base=16):
    try:
        return int(_read(path), base)
    except ValueError:
        return None


def devices(root=None):
    """[dict(bus_name, port, layout, code, verdict)] of every 2CA3:0020 on USB, classified as Goggles.open() does
    (device_profiles.classify_usb). `port` is Linux' own name of the place, e.g. '1-2'."""
    out = []
    for dev in sorted(Path(root or SYSFS).glob('*')):
        if (_number(dev / 'idVendor'), _number(dev / 'idProduct')) != (duml.VID, duml.PID):
            continue
        layout = {}
        for intf in dev.glob(dev.name + ':*'):
            number, *triple = (_number(intf / name) for name in ('bInterfaceNumber', 'bInterfaceClass',
                                                                 'bInterfaceSubClass', 'bInterfaceProtocol'))
            if number is not None and None not in triple:
                layout[number] = goggles_usb._desc_tag(SimpleNamespace(
                    bInterfaceClass=triple[0], bInterfaceSubClass=triple[1], bInterfaceProtocol=triple[2]))
        name = _read(dev / 'product')
        code, verdict = device_profiles.classify_usb(name, layout)
        out.append(dict(bus_name=name, port=dev.name, layout=layout, code=code, verdict=verdict))
    return out
