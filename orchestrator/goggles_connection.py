"""Choose a model before starting either receiver deployment or stock USB video.

Unknown devices receive only a CRC-validated identity query. No service-mode
commands, simulator commands or driver changes happen here. An already-enabled
ADB device with no model in its USB name is identified by a read-only property,
only when there is exactly one physical DJI USB candidate.
AGPL-3.0-or-later.
"""
import time
from dataclasses import dataclass

import device_profiles
import goggles_usb
from stock_bridge.control import V1Stream, device_info


@dataclass
class Connection:
    profile: object
    goggles: object = None
    bus_name: str = ''
    port: str = ''


def identify(goggles):
    code = getattr(goggles, 'device_code', None)
    if code:
        return device_profiles.lookup(code)
    if getattr(goggles, 'adb_mode', False):
        if getattr(goggles, 'candidate_count', 0) != 1:
            raise SystemExit('Cannot identify this service-mode device while several DJI devices are connected. '
                             'Disconnect the other devices and try again.')
        import deploy_goggles3 as deploy
        adb = deploy.Adb(deploy.find_adb())
        if adb.find_goggles():  # only ro.product.device=e3t_zv902 can pass this gate
            return device_profiles.lookup('zv902')
        raise SystemExit('This service-mode device is not identified as DJI Goggles 3. Nothing was changed.')
    request = device_info(0x2700)
    for link in goggles.links:
        if link.iface != 4:
            continue
        link.open()
        try:
            stream = V1Stream()
            link.write(request.serialize())
            for _ in range(4):
                for reply in stream.feed(link.read(65536, 250)):
                    if (reply.is_response and reply.sequence == request.sequence
                            and reply.command == request.command
                            and (reply.sender_type, reply.sender_id) == (28, 1)
                            and (reply.receiver_type, reply.receiver_id) == (10, 1)
                            and reply.payload[:1] == b'\0'):
                        identity = reply.payload[1:].decode('ascii', errors='replace').upper()
                        for known in device_profiles.PROFILES:
                            if identity.startswith('E3T ' + known.upper() + ' ') or identity.rstrip('\0') == 'E3T ' + known.upper():
                                goggles.device_code = known
                                return device_profiles.lookup(known)
                        raise SystemExit('Unknown DJI model (%s). No video or service-mode commands were sent.'
                                         % identity.rstrip('\0'))
        finally:
            link.close()
    return None


def select_once(bus_name=None, port=None):
    try:
        g = goggles_usb.Goggles.open(bus_name, port, allow_bridge=True)
    except goggles_usb.NoDriver as exc:
        if exc.verdict == 'zv902':
            # Let the established Goggles 3 launcher set up its driver.
            return Connection(device_profiles.lookup('zv902'), bus_name=bus_name or '', port=port or '')
        raise SystemExit('The stock USB video interface needs the DJI USB driver. Install DJI Assistant 2 '
                         '(Consumer Drones Series), then quit it and try again. No driver was changed.') from exc
    profile = identify(g)
    if profile is None:
        return None
    if profile.path not in ('receiver', 'bridge'):
        raise SystemExit(profile.name + ': ' + profile.why)
    return Connection(profile, g, getattr(g, 'bus_name', ''), getattr(g, 'port', ''))


def wait_for_connection(log=print, *, bus_name=None, port=None, timeout_s=None,
                        select=None, on_absent=None, sleep=time.sleep, clock=time.monotonic):
    select = select or select_once
    started, previous = clock(), None
    while timeout_s is None or clock() - started < timeout_s:
        try:
            connection = select(bus_name, port)
            if connection is not None:
                log('MODEL: %s | path=%s' % (connection.profile.name, connection.profile.path))
                return connection
            message = 'Waiting for the goggles to answer. Switch them on with the data cable connected.'
        except goggles_usb.NotConnected:
            if on_absent is not None:
                on_absent()
            message = ('Waiting for the goggles on USB. Connect a data cable, then switch them on. '
                       'For Goggles 2 / Integra on Mac, use USB-A to USB-C (with an adapter if needed).')
        except goggles_usb.UsbBusy:
            message = 'Another app holds the goggles. Quit DJI Assistant 2 and try again.'
        except goggles_usb.UsbGone:
            message = 'The goggles disconnected. Reconnect the data cable and switch them on.'
        except device_profiles.TwoGoggles as exc:
            raise SystemExit('Several goggles match: %s. Choose one with --goggles <USB name>, '
                             'or disconnect the other pair.' % ', '.join(exc.names)) from exc
        if message != previous:
            log(message)
            previous = message
        sleep(1)
    raise SystemExit('Goggles not found or not answering. Check the data cable and switch them on.')
