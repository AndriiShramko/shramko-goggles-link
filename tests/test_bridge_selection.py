"""Physical USB selection from descriptors / PnP, never a real USB open."""
from types import SimpleNamespace

import pytest
import usb.core
import usb.util

import device_profiles
import goggles_connection
import goggles_usb


class Interface(list):
    def __init__(self, number, descriptor, endpoints=()):
        super().__init__(SimpleNamespace(bEndpointAddress=x) for x in endpoints)
        self.bInterfaceNumber = number
        self.bInterfaceClass, self.bInterfaceSubClass, self.bInterfaceProtocol = descriptor


class Device:
    bus, iProduct = 1, 1

    def __init__(self, product, port):
        self.product, self.address, self.port_numbers = product, port, (port,)

    def get_active_configuration(self):
        return [Interface(0, (0xe0, 1, 3)), Interface(2, (8, 6, 80)),
                Interface(4, (255, 67, 1), [4, 133])]


def inventory(monkeypatch, devices):
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    monkeypatch.setattr(goggles_usb.sys, 'platform', 'darwin')
    monkeypatch.setattr(usb.core, 'find', lambda **kwargs: devices)
    monkeypatch.setattr(usb.util, 'get_string', lambda dev, index: dev.product)


@pytest.mark.parametrize('reverse', [False, True])
def test_goggles3_preferred_with_stock_goggles_on_same_vid_pid(monkeypatch, reverse):
    devices = [Device('Goggles2-ONE', 2), Device('Goggles3-TWO', 3)]
    inventory(monkeypatch, devices[::-1] if reverse else devices)
    g = goggles_usb.Goggles.open(allow_bridge=True)
    assert g.device_code == 'zv902' and g.port == '1-3'
    chosen = goggles_usb.Goggles.open(bus_name='Goggles2-ONE', allow_bridge=True)
    assert chosen.device_code == 'zv900' and chosen.links[0].dev is devices[0]


@pytest.mark.parametrize('names', [('Goggles2-A', 'GogglesIntegra-B'), ('e3t-A', 'e3t-B'),
                                  ('Goggles3-A', 'Goggles3-B')])
def test_multiple_candidates_are_never_selected_by_enumeration_order(monkeypatch, names):
    inventory(monkeypatch, [Device(name, i + 1) for i, name in enumerate(names)])
    with pytest.raises(device_profiles.TwoGoggles):
        goggles_usb.Goggles.open(allow_bridge=True)


def test_port_selection_and_reconnect_stay_on_same_physical_device(monkeypatch):
    inventory(monkeypatch, [Device('e3t-A', 2), Device('e3t-B', 3)])
    g = goggles_usb.Goggles.open(bus_name='e3t-B', port='1-3', allow_bridge=True)
    assert g.bus_name == 'e3t-B' and g.port == '1-3'
    with pytest.raises(goggles_usb.NotConnected):
        goggles_usb.Goggles.open(bus_name='e3t-B', port='1-2', allow_bridge=True)


def test_drone_and_n3_are_not_treated_as_stock_video(monkeypatch):
    inventory(monkeypatch, [Device('Avata-ONE', 2)])
    with pytest.raises(goggles_usb.NotConnected):
        goggles_usb.Goggles.open(allow_bridge=True)
    inventory(monkeypatch, [Device('GogglesN3-TWO', 3)])
    with pytest.raises(SystemExit, match='not supported'):
        goggles_connection.select_once()


def test_windows_stock_path_opens_only_the_chosen_mi04_without_binding(monkeypatch):
    import winpnp
    from test_device_profiles import _dev, INTEGRA_LAYOUT
    monkeypatch.setattr(goggles_usb.sys, 'platform', 'win32')
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    nodes = _dev('INT1', 'GogglesIntegra-A', INTEGRA_LAYOUT)
    monkeypatch.setattr(winpnp, 'usb_nodes', lambda: nodes)
    opened = []

    def open_windows(cls, selected, wanted, bus_name, strict):
        opened.append((selected, wanted, bus_name))
        return cls([])

    monkeypatch.setattr(goggles_usb.Goggles, '_open_windows', classmethod(open_windows))
    g = goggles_usb.Goggles.open(allow_bridge=True)
    assert g.device_code == 'zv901'
    assert opened == [(nodes, {(4, 133)}, 'GogglesIntegra-A')]
