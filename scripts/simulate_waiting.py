"""Show what the launcher says while the goggles are not there - without touching any hardware.

The waiting messages matter exactly when nothing works, which is hard to reproduce on a desk:
goggles asleep, switched off, a charge-only cable, a drone plugged in instead. This script feeds
the launcher a made-up USB picture, second by second, and prints the window text.

    python scripts/simulate_waiting.py            # all scenes, time compressed
    python scripts/simulate_waiting.py absent     # one or more scenes by name

Scenes:
    absent    nothing on USB at all (asleep, off, charge-only cable)
    badcable  after a while Windows sees a device it cannot identify
    drone     a DJI drone is plugged in instead of the goggles
    charging  the goggles are on USB but answer nothing (switched off, charging)
    late      nothing for a while, then the goggles appear and answer
    nodriver  the goggles are there, their control interface has no driver (a PC without DJI software)
    half      Windows shows the goggles but never their control interface

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / 'orchestrator'))
sys.path.insert(0, str(REPO / 'eyepiece-pc'))

import goggles_usb  # noqa: E402
import shramko_goggles_link as app  # noqa: E402
import winpnp  # noqa: E402

REAL_NODES = winpnp.usb_nodes


def node(inst, name, bus_name='', problem=0, service='usbccgp', parent='USB\\ROOT_HUB30\\X'):
    vid, pid, mi = winpnp._ids(inst)
    return dict(id=inst, vid=vid, pid=pid, mi=mi, service=service, cls='USB', name=name, bus_name=bus_name,
                problem=problem, parent=parent)


GOGGLES = 'USB\\VID_2CA3&PID_0020\\987654321ABCDEF'


MI04 = 'USB\\VID_2CA3&PID_0020&MI_04\\7&SIM&0&0004'


def goggles_stock(driver='libusb0_device', interfaces=(3, 4, 5, 6, 7)):
    out = [node(GOGGLES, 'USB Composite Device', 'Goggles3-SIMULATED')]
    for mi in interfaces:
        out.append(node('USB\\VID_2CA3&PID_0020&MI_%02d\\7&SIM&0&%04d' % (mi, mi), 'MI%02d' % mi,
                        service=driver, problem=0 if driver else 28, parent=GOGGLES))
    return out


class Scene:
    """extra(t) -> made-up nodes present t seconds into the scene; answers(t) -> do the goggles answer."""

    def __init__(self, seconds, extra, answers=lambda t: False, no_driver=None):
        self.seconds, self.extra, self.answers = seconds, extra, answers
        self.no_driver = no_driver          # None, or the instance id the driver is missing on ('' = no interface)
        self.t0 = time.monotonic()

    def t(self):
        return time.monotonic() - self.t0


SCENES = {
    'absent': lambda: Scene(22, lambda t: []),
    'badcable': lambda: Scene(18, lambda t: [node('USB\\VID_0000&PID_0002\\5&SIM&0&7',
                                                  'Unknown USB Device (Device Descriptor Request Failed)',
                                                  problem=43, service='')] if t > 5 else []),
    'drone': lambda: Scene(18, lambda t: [node('USB\\VID_2CA3&PID_0020\\123456789ABCDEF', 'USB Composite Device',
                                               'Avata360-SIMULATED')] if t > 4 else []),
    'charging': lambda: Scene(24, lambda t: goggles_stock() if t > 3 else []),
    'late': lambda: Scene(40, lambda t: goggles_stock() if t > 10 else [], answers=lambda t: t > 14),
    'nodriver': lambda: Scene(40, lambda t: goggles_stock(driver=''), answers=lambda t: True, no_driver=MI04),
    'half': lambda: Scene(45, lambda t: goggles_stock(interfaces=()), no_driver=''),
}


class Done(Exception):
    pass


def run_scene(name):
    scene = SCENES[name]()

    def fake_nodes(present=True):
        if scene.t() > scene.seconds:
            raise Done()
        real = [n for n in REAL_NODES(present) if n['vid'] != 0x2CA3]      # hide whatever DJI is really plugged in
        return real + (scene.extra(scene.t()) if present else [])

    class FakeLink:
        driver = 'simulated'
        iface_summary = ['4 ff/43/01']
        adb_mode = False

        def detect(self):
            time.sleep(0.5)
            if scene.answers(scene.t()):
                return dict(handshake_ok=True, model='DJI Goggles 3', firmware='01.00.1400', device_id='zv902')
            return {}

        def enable(self, log=print):
            raise Done()

    class FakeAdb:
        def find_goggles(self):
            if scene.t() > scene.seconds:
                raise Done()
            return None

        def kill_server(self):
            pass

    def fake_open(cls):
        if scene.no_driver is not None:
            raise goggles_usb.NoDriver(scene.no_driver or None, 'simulated: no driver on the control interface')
        return FakeLink()

    def fake_setup(instance_id, model, why):
        print('[simulation] the driver setup would run now for %s (%.0f s into the scene)'
              % (instance_id, scene.t()), flush=True)
        scene.no_driver = None
        return True

    winpnp.usb_nodes = fake_nodes
    winpnp.known_goggles = lambda: []
    goggles_usb.Goggles.open = classmethod(fake_open)
    app.setup_winusb = fake_setup
    real_sleep = time.sleep
    print('\n' + '=' * 30 + ' scene: %s ' % name + '=' * 30, flush=True)
    try:
        app.reach_service_mode(FakeAdb())
    except Done:
        pass
    finally:
        time.sleep = real_sleep
        winpnp.usb_nodes = REAL_NODES


def main():
    # compressed time: the hints come after 4 s and 6 s instead of 12 s and 25 s
    app.HINT_AFTER_S, app.REMIND_EVERY_S, app.SILENT_HINT_S = 4, 6, 6
    for name in (sys.argv[1:] or list(SCENES)):
        run_scene(name)


if __name__ == '__main__':
    main()
