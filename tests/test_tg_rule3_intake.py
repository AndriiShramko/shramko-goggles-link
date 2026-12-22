"""Intake of #155 (lead 36): rule 3 from the side the author's tests do not cover.

- Windows: --goggles names a stock Integra while tinkerglass goggles are on USB too: the mode follows the name, so
  it opens nothing at all (not the tinkerglass goggles, not the Integra), and says the named goggles are not in
  tinkerglass mode.
- Linux / macOS: tg_usb's own PyUSB listing (_pyusb_candidates, which the author's tests bypass with devices=)
  never reads anything from a 2CA3:0020 device that is not in tinkerglass' USB mode (bcdDevice 0x0540): no string
  descriptor, no configuration, with and without --goggles.
Made-up PnP nodes, paths, PyUSB devices; no real USB read.
"""
import sys
from types import SimpleNamespace

import pytest

import tg_usb

PREFIX = 'USB\\VID_2CA3&PID_0020'
TG_GUID = tg_usb.TG_GUID.lower()


def _node(inst, bus_name='', parent='USB\\ROOT_HUB30\\X', rev=0x0540, service='usbccgp'):
    import winpnp
    vid, pid, mi = winpnp._ids(inst)
    hw = 'USB\\VID_2CA3&PID_0020&REV_%04X' % rev + ('&MI_%02X' % mi if mi is not None else '')
    return dict(id=inst, vid=vid, pid=pid, mi=mi, service=service, cls='USBDevice', name='x', bus_name=bus_name,
                problem=0, parent=parent, location='', hwids=[hw, PREFIX])


def _goggles(tail, bus_name, tag, rev):
    parent = '%s\\%s' % (PREFIX, tail)
    nodes = [_node(parent, bus_name, rev=rev)]
    for mi in (0, 1, 9):
        nodes.append(_node('%s&MI_%02d\\7&%s&0&%04d' % (PREFIX, mi, tag, mi), parent=parent, rev=rev,
                           service='WinUSB'))
    return nodes


def _path(node):
    return '\\\\?\\' + node['id'].lower().replace('\\', '#') + '#' + TG_GUID


TG = _goggles('AAA', 'DJI Goggles 3-AAA', '1111aaaa', rev=0x0540)
INTEGRA = _goggles('CCC', 'DJI Goggles Integra-CCC', '3333cccc', rev=0x0504)


class _Pipe:
    opened = []

    def __init__(self, path, what):
        self.path = path
        _Pipe.opened.append(path)

    def open(self):
        return tg_usb.TG_CLASS, tg_usb.TG_SUBCLASS, tg_usb.PROTO_VIDEO


def test_windows_goggles_naming_a_stock_integra_opens_nothing(monkeypatch):
    monkeypatch.setenv('SHRAMKO_GOGGLES', 'DJI Goggles Integra-CCC')     # --goggles <the Integra's bus name>
    _Pipe.opened = []
    # even if the Integra's interfaces were listed under tinkerglass' GUID, they must not be opened
    paths = [_path(n) for n in TG[1:] + INTEGRA[1:]]
    with pytest.raises(tg_usb.NotInTinkerglassMode) as e:
        tg_usb.open_interface(tg_usb.PROTO_VIDEO, platform='win32', nodes=TG + INTEGRA, paths=paths, pipe=_Pipe)
    assert _Pipe.opened == []
    assert 'DJI Goggles Integra-CCC' in str(e.value)


class _Dev:
    """A PyUSB device that records every read the code makes of it."""

    def __init__(self, bus, address, bcd, product):
        self.bus, self.address, self.bcdDevice, self.product = bus, address, bcd, product
        self.idVendor, self.idProduct = tg_usb.VID, tg_usb.PID
        self.reads = []

    @property
    def iProduct(self):
        self.reads.append('iProduct')
        return 2

    def get_active_configuration(self):
        self.reads.append('get_active_configuration')
        raise AssertionError('configuration read')


def _fake_pyusb(monkeypatch, devices):
    def get_string(dev, index):
        dev.reads.append('get_string')
        return dev.product

    core = SimpleNamespace(find=lambda **kw: list(devices))
    util = SimpleNamespace(get_string=get_string)
    monkeypatch.setitem(sys.modules, 'usb', SimpleNamespace(core=core, util=util))
    monkeypatch.setitem(sys.modules, 'usb.core', core)
    monkeypatch.setitem(sys.modules, 'usb.util', util)
    monkeypatch.setitem(sys.modules, 'goggles_usb', SimpleNamespace(libusb1_backend=lambda: None))


@pytest.mark.parametrize('name', ['', 'DJI Goggles 3', 'DJI Goggles Integra'])   # whole names (review 39 m3)
def test_pyusb_never_reads_a_device_outside_tinkerglass_mode(monkeypatch, name):
    if name:
        monkeypatch.setenv('SHRAMKO_GOGGLES', name)
    else:
        monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    stock = _Dev(1, 3, 0x0504, 'DJI Goggles Integra')
    tg = _Dev(1, 4, tg_usb.MODE_BCD, 'DJI Goggles 3')
    _fake_pyusb(monkeypatch, [stock, tg])
    if name == 'DJI Goggles Integra':
        with pytest.raises(tg_usb.NotInTinkerglassMode):
            tg_usb.choose('linux')
    else:
        assert tg_usb.choose('linux').key == ('usb', 1, 4)
    assert stock.reads == []
