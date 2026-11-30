#!/usr/bin/env python3
"""macOS launcher for Shramko Goggles Link (DJI Goggles 3). WORK IN PROGRESS - not yet tested on goggles.

Does on a Mac what shramko_goggles_link.py does on Windows, minus all the Windows driver work
(winpnp.py). macOS needs no USB driver: libusb-1.0 talks to the goggles directly, and
goggles_usb.Goggles.open() already has a libusb-1.0 path for macOS/Linux.

Steps:
  1. wait for the goggles on USB (VID 2CA3 PID 0020)
  2. if they are not in service (ADB) mode yet: DUML handshake + enable  (temporary root, gone on reboot)
  3. wait for adb to see them
  4. deploy the receiver onto the goggles (deploy_goggles3.deploy, same as Windows)
  5. stream the screen (eyepiece_pc: AVFoundation capture + VideoToolbox or x264)

    python3 mac/goggles_link_mac.py                # full run
    python3 mac/goggles_link_mac.py --detect       # read-only: is it the goggles, which firmware
    python3 mac/goggles_link_mac.py --source test  # stream a test pattern instead of the screen

Part of Shramko Goggles Link (AGPL-3.0-or-later). Mac port by Dean.
"""
import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT / 'orchestrator', ROOT / 'eyepiece-pc'):
    sys.path.insert(0, str(p))

import goggles_usb  # noqa: E402
import deploy_goggles3 as deploy  # noqa: E402


def say(msg):
    print(msg, flush=True)


def wait_for_goggles(timeout_s=120):
    """Open the goggles over libusb-1.0, waiting until they appear."""
    t0, told = time.monotonic(), False
    while time.monotonic() - t0 < timeout_s:
        try:
            return goggles_usb.Goggles.open()
        except goggles_usb.NotConnected:
            if not told:
                say('Waiting for the goggles on USB... (switch them on AFTER plugging the cable in)')
                told = True
            time.sleep(1)
        except goggles_usb.UsbBusy:
            say('Another app holds the goggles (DJI Assistant 2?). Quit it and try again.')
            time.sleep(2)
    raise SystemExit('Goggles not found on USB. Check the cable (data, not charge-only) and power them on.')


def reach_service_mode(adb):
    g = wait_for_goggles()
    say('Goggles found (%s).' % (g.driver or 'libusb-1.0'))
    if g.adb_mode or adb.online():
        say('Already in service mode.')
        return
    info = g.detect()
    say('Model: %s, firmware: %s' % (info.get('model'), info.get('firmware')))
    say('Enabling temporary service mode (undone by rebooting the goggles)...')
    if not g.enable(log=say):
        raise SystemExit('The goggles did not switch to service mode.')
    say('Waiting for adb...')
    for _ in range(60):
        time.sleep(1)
        if adb.online():
            say('adb sees the goggles.')
            return
    raise SystemExit('adb never saw the goggles. Try: adb devices')


def main():
    p = argparse.ArgumentParser(description='Mirror the Mac screen into DJI Goggles 3.')
    p.add_argument('--detect', action='store_true', help='only identify the goggles, change nothing')
    p.add_argument('--adb')
    p.add_argument('--no-stream', action='store_true')
    p.add_argument('--source', choices=('desktop', 'test'), default='desktop')
    args, rest = p.parse_known_args()

    if args.detect:
        g = wait_for_goggles()
        say('Interfaces: %s' % '; '.join(g.iface_summary))
        say('Detect: %s' % g.detect())
        return

    adb = deploy.Adb(deploy.find_adb(args.adb))
    reach_service_mode(adb)
    deploy.deploy(adb, log=say)
    if args.no_stream:
        say('Deployed. Stream with: python3 eyepiece-pc/eyepiece_pc.py --headtrack')
        return
    say('Streaming to the goggles (Ctrl+C to stop)...')
    import eyepiece_pc
    eyepiece_pc.main(['--source', args.source, '--headtrack', *rest])


if __name__ == '__main__':
    main()
