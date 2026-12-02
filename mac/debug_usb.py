#!/usr/bin/env python3
"""Read-only USB debug for the Mac port: shows each interface/endpoint and tries the DUML
handshake on every Goggles 3 link, printing errors instead of hiding them. Other models get no handshake.
Changes nothing on the goggles."""
import sys, time, traceback
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'orchestrator'))
import usb.core, usb.util
import goggles_usb, duml

dev = usb.core.find(idVendor=duml.VID, idProduct=duml.PID)
if not dev:
    sys.exit('goggles not on USB')
cfg = dev.get_active_configuration()
for intf in cfg:
    eps = ', '.join('%s 0x%02x %s' % ('IN ' if e.bEndpointAddress & 0x80 else 'OUT',
                                     e.bEndpointAddress,
                                     ['ctrl', 'iso', 'bulk', 'intr'][e.bmAttributes & 3]) for e in intf)
    try:
        active = dev.is_kernel_driver_active(intf.bInterfaceNumber)
    except Exception as ex:
        active = 'n/a (%s)' % ex.__class__.__name__
    print('iface %d alt %d class %02x/%02x/%02x  kernel_driver=%s  eps: %s' % (
        intf.bInterfaceNumber, intf.bAlternateSetting, intf.bInterfaceClass,
        intf.bInterfaceSubClass, intf.bInterfaceProtocol, active, eps))

g = goggles_usb.Goggles.open()
print('\nlinks the code will try:', [(l.iface, hex(l.ep_out), hex(l.ep_in)) for l in g.links] if hasattr(g, 'links') else '?')
plan = duml.enable_plan()
print('expect bytes:', plan['expect'])
for link in g._each_open_link():
    print('\n== link', link.label)
    try:
        g._drain(link)
        code = g._classify(link)        # not known as zv902: at most the identity request (device-safety rule 2)
        if code != 'zv902':
            print('  not DJI Goggles 3 (%s) - no handshake sent' % (code or 'no identity'))
            continue
        for i, pkt in enumerate(plan['handshake'][:3]):
            n = link.write(pkt)
            time.sleep(0.1)
            data = link.read(65536, 500)
            print('  wrote %d bytes -> read %r' % (len(pkt), (bytes(data[:48]) if data else data)))
    except Exception:
        traceback.print_exc()
