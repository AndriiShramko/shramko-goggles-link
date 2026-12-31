"""B-009: a Goggles Integra (Windows calls it e3t) on a PC that never had DJI's driver.

Before 1.10.1 the launcher never set up a driver for goggles whose USB name says no model, so the run ended with "Unplug
the USB cable, plug it in again", which never helped. Now the person's choice of the Integra / Goggles 2 path is enough:
Windows' own WinUSB goes on MI_04 through the elevated helper (one question from Windows) when MI_04 has no driver at all.

The launcher's own bridge_path(), setup_winusb(), BridgeOpener and goggles_usb.Goggles run here over a fake Windows: PnP
nodes, the answer to the permission question, the WinUSB interface. No USB, no registry, no elevation, no goggles.
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / 'orchestrator', ROOT / 'tests'):
    sys.path.insert(0, str(p))

import bridge_goggles2 as bridge  # noqa: E402
import device_profiles as dp  # noqa: E402
import goggles_usb  # noqa: E402
import hand_over  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402
import test_goggles3_hand_over as ho  # noqa: E402
import winpnp  # noqa: E402

REAL_SETUP = sl.setup_winusb
OTHER_PORT = 'Port_#0001.Hub_#0001'
OLD_ADVICE = 'has not attached their control connection'
BANNED = ('install', 'zadig', 'administrator', 'assistant', 'by hand')


class Windows:
    """The PC: its DJI devices (each a list of PnP nodes), virtual seconds, and what it does at a given second."""

    def __init__(self, rig, mp):
        self.rig, self.clock, self.events, self.answer = rig, 0.0, [], 'yes'
        self.elevated, self.paths, self.opened, self.after_yes = [], {}, [], self.winusb_at_once
        self.devices = {'one': ho.pnp_nodes(driver='')}
        mp.setattr(sl, 'setup_winusb', REAL_SETUP)
        mp.setattr(sl.time, 'sleep', self.sleep)
        mp.setattr(winpnp, 'usb_nodes', lambda present=True: [dict(n) for d in self.devices.values() for n in d])
        mp.setattr(winpnp, 'is_admin', lambda: False)
        mp.setattr(winpnp, 'run_elevated', self.run_elevated)
        mp.setattr(winpnp, 'bind_winusb', lambda *a, **k: pytest.fail('only the elevated helper binds'))
        mp.setattr(winpnp, 'interface_guids', lambda inst: ['{SIM}'])
        mp.setattr(winpnp, 'interface_path', lambda guid, inst: self.paths.get(inst))
        win = self

        class Link(ho.Usb3Link):
            kind = 'winusb'

            def __init__(self, path):
                super().__init__(win.rig.device)
                win.opened.append(path)
        mp.setattr(goggles_usb, 'WinUsbLink', Link)

    def sleep(self, seconds):
        self.clock += seconds
        for ev in [e for e in self.events if e[0] <= self.clock]:
            self.events.remove(ev)
            ev[1]()

    def later(self, seconds, what):
        self.events.append((self.clock + seconds, what))

    def mi4(self, key='one'):
        return next(n for n in self.devices[key] if n['mi'] == 4)

    def attach(self, service, key='one', path=True, problem=0):
        node = self.mi4(key)
        node.update(service=service, problem=problem)
        if service == 'WinUSB' and path:
            self.paths[node['id']] = '\\\\?\\sim#' + node['id']

    def winusb_at_once(self, inst):
        key = next(k for k, d in self.devices.items() if any(n['id'] == inst for n in d))
        self.attach('WinUSB', key)

    def run_elevated(self, args, wait_s=120, cancel=None):
        self.elevated.append(list(args))
        if self.answer != 'yes':
            return self.answer
        Path(args[3]).write_text('OK', encoding='utf-8')
        self.after_yes(args[1])
        return 0


@pytest.fixture
def win(monkeypatch, tmp_path):
    rig = ho.Rig(monkeypatch, tmp_path)
    monkeypatch.setattr(bridge, 'encoder_dlls', lambda *a, **k: dict(nvenc=True, amf=False))
    rig.stages = []
    rig.engine = lambda factory: rig.stages.append(factory('x.dll').stage)
    rig.device = ho.Device(ho.INTEGRA)
    yield Windows(rig, monkeypatch)
    hand_over.forget()


def start(win, *argv):
    """One Start of the Integra / Goggles 2 path: 'bridge' (it streams), 'other path', or the text it stopped with."""
    try:
        return 'bridge' if win.rig.bridge(*argv) else 'other path'
    except sl.Fatal as e:
        return str(e)


def bound(win):
    return [a[1] for a in win.elevated]


# ---- the bug ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('argv', [('--goggles', 'e3t'), ('--goggles', ho.E3T), ()])
def test_an_integra_with_no_driver_gets_winusb_and_streams(win, argv):
    assert win.mi4()['problem'] == 28 and win.mi4()['service'] == ''
    assert start(win, *argv) == 'bridge'
    (args,) = win.elevated                                     # one question from Windows
    assert args[:3] == ['--bind-winusb', win.mi4()['id'], 'WinUsb Device']
    assert set(win.opened) == {win.paths[win.mi4()['id']]}     # every open went over WinUSB on MI_04 of these goggles
    assert win.rig.stages == [2] and win.rig.device.got_kinds() == [ho.ASK, ho.ASK]
    said = '\n'.join(win.rig.said)
    assert 'one-time USB setup' in said and 'click Yes' in said and OLD_ADVICE not in said


def test_the_second_start_asks_windows_nothing(win):
    assert start(win) == 'bridge' and start(win) == 'bridge'
    assert len(win.elevated) == 1


def test_a_goggles3_named_e3t_is_still_handed_over(win):
    """The same WinUSB on the same interface as the Goggles 3 path sets up; the first packet is the identity request."""
    win.rig.device = ho.Device(ho.G3)
    assert start(win) == 'other path' and hand_over.active()
    assert win.rig.device.got_kinds() == [ho.ASK] and len(win.elevated) == 1 and win.rig.stages == []


def test_a_goggles2_still_needs_its_consent(win):
    win.rig.device = ho.Device(ho.G2)
    assert start(win) == bridge.GOGGLES2_CONSENT_TEXT
    assert win.rig.stages == [] and set(win.rig.device.got_kinds()) == {ho.ASK} and len(win.elevated) == 1


# ---- a driver that is there is never replaced ---------------------------------------------------------------

@pytest.mark.parametrize('problem', [0, 31])
@pytest.mark.parametrize('service', ['libusb0_device', 'libusb0_dji', 'libusb0', 'WinUSB', 'libusbK'])
@pytest.mark.parametrize('bus', [ho.E3T, 'GogglesIntegra-1', 'Goggles2-1'])
def test_a_driver_that_is_there_is_left_alone_and_nothing_waits(win, bus, service, problem):
    win.devices['one'] = ho.pnp_nodes(bus=bus)
    win.attach(service, problem=problem)
    (dev,) = winpnp.dji_devices()
    assert sl.bridge_setup_driver(dev, chosen=True, choice='') is dev
    start(win)
    assert win.elevated == [] and win.clock == 0


@pytest.mark.parametrize('code, seconds', [(28, 4), (1, 20)])
def test_djis_own_driver_that_windows_attaches_late_wins(win, code, seconds):
    """First plug-in on a PC with DJI's driver: Windows needs some seconds; it says 1 until it has finished looking."""
    win.mi4()['problem'] = code
    win.later(seconds, lambda: win.attach('libusb0_device'))
    assert start(win) == 'bridge'
    assert win.elevated == [] and win.opened == []             # goggles-bridge's own link, as in 1.10.0


def test_goggles_without_a_model_name_get_no_driver_unless_the_path_was_chosen(win):
    (dev,) = winpnp.dji_devices()
    assert sl.bridge_setup_driver(dev) is dev and win.elevated == []


@pytest.mark.parametrize('bus', ['', 'SomethingNew-1'])
def test_an_unknown_name_gets_no_driver_and_no_promise(win, bus):
    win.devices['one'] = ho.pnp_nodes(bus=bus, driver='')
    out = start(win)
    assert win.elevated == [] and OLD_ADVICE in out and win.rig.device.got_kinds() == []


# ---- the answer of the person ---------------------------------------------------------------------------------

@pytest.mark.parametrize('answer', [winpnp.ELEVATION_DECLINED, winpnp.ELEVATION_NO_ANSWER, winpnp.ELEVATION_FAILED])
def test_no_permission_says_what_to_press_and_changes_nothing(win, answer):
    win.answer = answer
    out = start(win)
    assert out == '%s\n  %s' % (bridge.NO_USB_DRIVER_TEXT, bridge.NOTHING_CHANGED_TEXT)
    assert 'Press Start again and click Yes' in out and not any(w in out.lower() for w in BANNED)
    assert win.mi4()['service'] == '' and win.rig.device.got_kinds() == [] and len(win.elevated) == 1
    win.answer = 'yes'                                          # what the text says to do helps
    assert start(win) == 'bridge'


# ---- the interface after the setup ----------------------------------------------------------------------------

def test_the_interface_comes_back_late(win):
    """Gone for 5 s, then on WinUSB without its interface for 5 s, then whole: the run waits and goes on by itself."""
    def restart(inst):
        whole = win.devices['one']
        win.devices['one'] = [n for n in whole if n['mi'] != 4]

        def back():
            win.devices['one'] = whole
            win.attach('WinUSB', path=False)
        win.later(5, back)
        win.later(10, lambda: win.attach('WinUSB'))
    win.after_yes = restart
    assert start(win) == 'bridge'
    assert len(win.elevated) == 1 and win.rig.stages == [2]


@pytest.mark.parametrize('state', ['gone', 'no interface', 'no driver'])
def test_an_interface_that_never_comes_back_ends_with_the_replug_text(win, state):
    def restart(inst):
        if state == 'gone':
            win.devices['one'] = [n for n in win.devices['one'] if n['mi'] != 4]
        elif state == 'no interface':
            win.attach('WinUSB', path=False)
    win.after_yes = restart
    assert start(win) == bridge.USB_BACK_LATE_TEXT
    assert win.rig.device.got_kinds() == [] and len(win.elevated) == 1 and win.clock < 60


def test_goggles_that_leave_while_windows_settles_ask_nothing(win):
    win.later(3, lambda: win.devices.clear())
    win.rig.engine = lambda factory: None                       # the real one waits for them, as in 1.10.0
    start(win)
    assert win.elevated == [] and win.opened == []


def test_goggles_moved_to_another_port_during_the_run_get_a_true_text(win):
    def engine(factory):
        factory('x.dll')
        win.devices['one'] = ho.pnp_nodes(driver='')
        factory('x.dll')
    win.rig.engine = engine
    assert start(win) == bridge.NO_USB_DRIVER_TEXT and len(win.elevated) == 1


# ---- two DJI goggles on USB -------------------------------------------------------------------------------------

def second(bus):
    return ho.pnp_nodes(bus=bus, inst=ho.OTHER_INST, port=OTHER_PORT, driver='')


@pytest.mark.parametrize('first', [True, False])
@pytest.mark.parametrize('bus, choice', [('Goggles3-SIM1', 'e3t'), ('Goggles3-SIM1', ho.E3T), ('e3t-SIM2', ho.E3T)])
def test_two_goggles_only_the_chosen_one_gets_the_driver(win, bus, choice, first, monkeypatch):
    one = win.devices['one']
    win.devices = {'one': one, 'two': second(bus)} if first else {'two': second(bus), 'one': one}
    monkeypatch.setitem(winpnp.SELECT, 'bus_name', choice)      # main() puts --goggles there
    assert start(win, '--goggles', choice) == 'bridge'
    assert bound(win) == [win.mi4('one')['id']] and win.mi4('two')['service'] == ''
    assert set(win.opened) == {win.paths[win.mi4('one')['id']]}


@pytest.mark.parametrize('argv', [(), ('--goggles', 'e3t')])
def test_two_goggles_that_cannot_be_told_apart_get_nothing(win, argv, monkeypatch):
    win.devices['two'] = second('e3t-SIM2')
    monkeypatch.setitem(winpnp.SELECT, 'bus_name', argv[1] if argv else None)
    out = start(win, *argv)
    assert 'More than one DJI device' in out and 'Nothing was sent' in out
    assert win.elevated == [] and win.rig.device.got_kinds() == []


# ---- what the person reads --------------------------------------------------------------------------------------

def test_selfcheck_does_not_call_a_missing_driver_a_pass(win):
    (dev,) = winpnp.dji_devices()
    lines = bridge.selfcheck_lines(dev)
    assert lines[-1] == 'INFO  ' + bridge.NO_USB_DRIVER_TEXT.splitlines()[0]
    assert not any(line.startswith('PASS') for line in lines)


def test_the_name_rule():
    for bus, yes in ((ho.E3T, True), ('E3T', True), ('', False), ('GogglesIntegra-1', False), ('Goggles3-1', False)):
        assert dp.named_e3t(ho.entry(bus=bus, driver='')) is yes, bus
