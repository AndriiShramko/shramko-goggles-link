"""#112: the Linux launcher with a Goggles Integra / Goggles 2 / N3 on USB says so and stops, with no service mode.
Fake USB devices behind the real Goggles.open() and detect(), and a copy of /sys as a real Integra shows it (Kubuntu);
no goggles, no adb."""
import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
import usb.core
import usb.util

import duml
import goggles_usb

LAUNCHER = Path(__file__).resolve().parents[1] / 'linux' / 'goggles_link_linux.py'
SERIAL = '1ABCDEF0123456'
RNDIS, STORAGE, BULK, SERIAL_IF = (0xE0, 1, 3), (8, 6, 0x50), (0xFF, 0x43, 1), (2, 2, 1)
SHARED = [RNDIS, (10, 0, 0), STORAGE, BULK, BULK, BULK, BULK, BULK]      # Goggles 2 / Integra interfaces
PLAIN = [SERIAL_IF, (10, 0, 0), (0xFF, 0, 0), BULK, BULK]                # says nothing about the model
NOTHING, IDENTITY = 'Nothing was sent to them', 'Only the identity request was sent'


class Interface(list):
    def __init__(self, number, triple):
        plan = duml.enable_plan()['ports'][0]
        ends = (plan.ep_out, plan.ep_in | 0x80) if number == goggles_usb.DUML_MI else ()
        super().__init__(SimpleNamespace(bEndpointAddress=a) for a in ends)
        self.bInterfaceNumber = number
        self.bInterfaceClass, self.bInterfaceSubClass, self.bInterfaceProtocol = triple


def plug(root, place, product, layout, pid='0020'):
    """One device as Linux shows it in /sys/bus/usb/devices."""
    if os.name == 'nt':
        pytest.skip('Linux names an interface 1-1:1.0; Windows allows no colon in a directory name')
    dev = root / place
    dev.mkdir()
    for name, value in (('idVendor', '2ca3'), ('idProduct', pid), ('product', product)):
        (dev / name).write_text(value + '\n')
    for i, triple in enumerate(layout):
        intf = dev / ('%s:1.%d' % (place, i))
        intf.mkdir()
        for name, value in zip(('Number', 'Class', 'SubClass', 'Protocol'), (i, *triple)):
            (intf / ('bInterface' + name)).write_text('%02x\n' % value)


class Rig:
    """The launcher with one device on USB. `answer`: its reply to the identity request; `sysfs`: the udev rule is missing; as seen
    with a real Integra, PyUSB then refuses the interfaces too and only this folder tells what is on USB."""

    def __init__(self, monkeypatch, product, layout, answer=b'', sysfs=None):
        spec = importlib.util.spec_from_file_location('goggles_link_linux_112', LAUNCHER)
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)
        self.said, self.sent, self.pending = [], [], []
        dev = SimpleNamespace(iProduct=1, bus=1, address=8, port_numbers=(2,),
                              get_active_configuration=lambda: allowed([Interface(i, t) for i, t in
                                                                        enumerate(layout)]))

        def allowed(value):
            if sysfs:
                raise usb.core.USBError('Access denied (insufficient permissions)', -3, 13)
            return value
        if sysfs:
            plug(sysfs, '1-1', product, layout)
            monkeypatch.setattr(self.mod.linux_usb, 'SYSFS', sysfs)

        def write(link, data, timeout_ms=500):
            self.sent.append(bytes(data))
            self.pending = [answer] if data == duml.identity_pkt(goggles_usb.IDENTITY_SEQ) else []

        def read(link, length=65536, timeout_ms=0):
            return self.pending.pop() if self.pending else b''
        monkeypatch.setattr(usb.core, 'find', lambda **k: [dev])
        monkeypatch.setattr(usb.util, 'get_string', lambda _dev, _index: allowed(product))
        monkeypatch.setattr(goggles_usb, 'libusb1_backend', lambda: None)
        monkeypatch.setattr(goggles_usb.sys, 'platform', 'linux')
        for name, fn in (('open', lambda link: None), ('close', lambda link: None), ('write', write), ('read', read)):
            monkeypatch.setattr(goggles_usb.Libusb1Link, name, fn)
        monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
        monkeypatch.setattr(self.mod, 'say', self.said.append)
        monkeypatch.setattr(self.mod.tinkerglass_guard, 'present', lambda *a, **k: False)

    def start(self):
        with pytest.raises(SystemExit) as e:
            self.mod.reach_service_mode(SimpleNamespace(online=lambda: False))
        text = str(e.value)
        assert SERIAL not in text + ' '.join(self.said) and 'service mode' not in ' '.join(self.said)
        return text

    def detect(self):
        self.mod.run(SimpleNamespace(detect=True), [])
        return self.said[-1]


@pytest.mark.parametrize('rule', [True, False])
def test_integra_whose_name_is_only_a_serial_number(monkeypatch, tmp_path, rule):
    """The real Integra: e3t-<serial>, with and without the udev rule."""
    rig = Rig(monkeypatch, 'e3t-' + SERIAL, SHARED, sysfs=None if rule else tmp_path)
    text = rig.start()
    assert 'Goggles Integra or Goggles 2' in text and 'Windows program' in text and NOTHING in text
    assert 'switched on by charging' in text and rig.sent == []


@pytest.mark.parametrize('product, name, windows', [('DJI Goggles Integra-', 'DJI Goggles Integra', True),
                                                    ('Goggles2-', 'DJI Goggles 2', True),
                                                    ('DJI Goggles N3-', 'DJI Goggles N3', False)])
def test_named_models(monkeypatch, product, name, windows):
    rig = Rig(monkeypatch, product + SERIAL, SHARED)
    text = rig.start()
    assert text.startswith(name + ' found on USB') and NOTHING in text and rig.sent == []
    assert ('Start Goggles 2 / Integra' in text) == windows and 'charging' not in text


@pytest.mark.parametrize('answer, name', [(b'E3T ZV901 AC', 'DJI Goggles Integra'), (b'E3T ZV900 AC', 'DJI Goggles 2'),
                                          (b'E3T ZV300 AC', 'DJI Goggles N3')])
def test_named_only_by_the_identity_answer(monkeypatch, answer, name):
    rig = Rig(monkeypatch, 'e3t-' + SERIAL, PLAIN, answer)
    text = rig.start()
    assert text.startswith(name + ' found on USB') and IDENTITY in text and NOTHING not in text
    assert rig.sent == [duml.identity_pkt(goggles_usb.IDENTITY_SEQ)]


def test_detect_says_it_too(monkeypatch):
    rig = Rig(monkeypatch, 'e3t-' + SERIAL, SHARED)
    assert NOTHING in rig.detect() and SERIAL not in rig.said[-1] and rig.sent == []
    rig = Rig(monkeypatch, 'e3t-' + SERIAL, PLAIN, b'E3T ZV901 AC')
    assert rig.detect().startswith('DJI Goggles Integra found on USB') and IDENTITY in rig.said[-1]


def test_goggles_3_and_a_silent_device_are_not_refused_here(monkeypatch):
    for product, layout in (('Goggles3-', SHARED), ('Goggles3-', PLAIN), ('e3t-', PLAIN)):
        rig = Rig(monkeypatch, product + SERIAL, layout)
        g = goggles_usb.Goggles.open()
        assert rig.mod.other_model_text(g) is None
        assert rig.mod.other_model_text(g, {'refused': False, 'handshake_ok': True, 'device_id': 'e3t_zv902'}) is None


@pytest.mark.parametrize('product, layout', [('Goggles3-', SHARED), ('e3t-', PLAIN)])
def test_goggles_3_without_the_udev_rule_hear_of_the_rule(monkeypatch, tmp_path, product, layout):
    rig = Rig(monkeypatch, product + SERIAL, layout, sysfs=tmp_path)
    assert rig.start() == rig.mod.linux_usb.UDEV_TEXT and rig.sent == []
    plug(tmp_path, '1-2', 'e3t-' + SERIAL, SHARED)           # an Integra beside them does not hide the rule
    assert rig.start() == rig.mod.linux_usb.UDEV_TEXT


def test_detect_without_the_udev_rule(monkeypatch, tmp_path):
    rig = Rig(monkeypatch, 'e3t-' + SERIAL, SHARED, sysfs=tmp_path)
    with pytest.raises(SystemExit, match='Goggles Integra or Goggles 2') as e:
        rig.detect()
    assert SERIAL not in str(e.value)


def test_another_usb_error_is_not_hidden(monkeypatch):
    rig = Rig(monkeypatch, 'Goggles3-' + SERIAL, SHARED)

    def fail():
        raise usb.core.USBError('Input/Output Error', -1, 5)
    monkeypatch.setattr(goggles_usb.Goggles, 'open', fail)
    with pytest.raises(usb.core.USBError):
        rig.mod.wait_for_goggles()


def test_sysfs_list(tmp_path):
    import linux_usb
    plug(tmp_path, '1-1', 'e3t-' + SERIAL, SHARED)
    plug(tmp_path, '1-3', 'DJI phone', PLAIN, pid='1020')
    (tmp_path / 'usb1').mkdir()
    (tmp_path / '1-1' / '1-1:1.1' / 'bInterfaceClass').unlink()      # unplugged while it was read
    (d,) = linux_usb.devices(tmp_path)
    assert (d['bus_name'], d['port'], d['code'], d['verdict']) == ('e3t-' + SERIAL, '1-1', None, 'not_zv902')
    assert d['layout'][0] == 'rndis' and d['layout'][2] == 'storage' and d['layout'][4] == 'bulk' and 1 not in d['layout']
    assert linux_usb.devices(tmp_path / 'none') == []
