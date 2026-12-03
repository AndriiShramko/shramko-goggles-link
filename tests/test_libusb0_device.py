"""Lane t2-u-libusb0: Goggles 3 on DJI's libusb0_device driver (DJI Assistant 2) are reached with no USB setup.

The fake libusb0 backend reproduces what libusb0_device.dll showed on our Goggles 3 on 03.12.2026
(U:/Temp/goggles-video/train-2/usb-diag/diag1_enum.txt, diag2_ident.txt; serial replaced): five nodes, one
per bulk interface MI_03..MI_07, each with a device descriptor whose iProduct (11..15) names the interface
string 'BULK Interface', while string 2 of the device is its product string = PnP bus name. Nothing is opened.
"""
import types

import pytest

import goggles_usb
import winpnp

PREFIX = 'USB\\VID_2CA3&PID_0020'
G3_BUS = 'Goggles3-SERIALG3'
INTEGRA_BUS = 'e3t-SERIALG3'          # the Integra reports the same USB serial as the Goggles 3


def _pnp(inst_tail, bus_name, tag, port):
    """PnP nodes of one DJI device in normal mode, as on our PC: RNDIS MI_00, storage MI_02, bulk MI_03..07."""
    parent = f'{PREFIX}\\{inst_tail}'

    def n(inst, service, cls, bus='', par='USB\\ROOT_HUB30\\X'):
        return {'id': inst, 'mi': winpnp._ids(inst)[2], 'service': service, 'cls': cls, 'name': 'x',
                'bus_name': bus, 'problem': 0, 'parent': par, 'location': port if bus else ''}
    out = [n(parent, 'usbccgp', 'USB', bus_name),
           n(f'{PREFIX}&MI_00\\6&{tag}&0&0000', 'usbrndis6', 'Net', par=parent),
           n(f'{PREFIX}&MI_02\\6&{tag}&0&0002', 'USBSTOR', 'USB', par=parent)]
    out += [n(f'{PREFIX}&MI_{mi:02d}\\6&{tag}&0&{mi:04d}', 'libusb0_device', 'libusb-win32 devices', par=parent)
            for mi in (3, 4, 5, 6, 7)]
    return out


class _Intf(list):
    def __init__(self, num, ep_out, ep_in):
        list.__init__(self, [types.SimpleNamespace(bEndpointAddress=ep_out),
                             types.SimpleNamespace(bEndpointAddress=ep_in)])
        self.bInterfaceNumber = num
        self.bInterfaceClass, self.bInterfaceSubClass, self.bInterfaceProtocol = 0xFF, 0x43, 0x01


class _Node:
    """One libusb0_device node as observed: device descriptor rewritten per interface, strings from the device."""

    def __init__(self, mi, product, readable=True):
        self.mi = mi
        self.iProduct = 8 + mi
        self.strings = {1: 'DJI', 2: product, 3: 'SERIALG3', 4: 'rndis,mass_storage,bulk,acm',
                        self.iProduct: 'BULK Interface'} if readable else {}
        self.cfg = [_Intf(mi, mi, 0x80 | (mi + 1))]

    def get_active_configuration(self):
        return self.cfg


def _device(product, readable=True):
    return [_Node(mi, product, readable) for mi in (3, 4, 5, 6, 7)]


@pytest.fixture
def usb_world(monkeypatch):
    """Install PnP nodes and libusb0 nodes; returns a dict with the enumeration counter."""
    import usb.core
    import usb.util
    state = {'pnp': [], 'libusb0': [], 'enumerated': 0}

    def find(find_all=True, idVendor=None, idProduct=None, backend=None):
        state['enumerated'] += 1
        return list(state['libusb0'])

    def get_string(dev, index, langid=None):
        if index not in dev.strings:
            raise ValueError('STALL')
        return dev.strings[index]

    monkeypatch.setattr(goggles_usb.sys, 'platform', 'win32')
    monkeypatch.setattr(winpnp, 'usb_nodes', lambda present=True: state['pnp'])
    monkeypatch.setattr(goggles_usb, '_system32', lambda name: 'C:/fake/System32/' + name
                        if name == 'libusb0_device.dll' else None)
    monkeypatch.setattr(goggles_usb, 'libusb0_dlls', lambda: ['C:/fake/System32/libusb0_device.dll'])
    monkeypatch.setattr(goggles_usb, '_libusb0_backend',
                        lambda dll: types.SimpleNamespace(shramko_layout={'name': 'dji'}))
    monkeypatch.setattr(usb.core, 'find', find)
    monkeypatch.setattr(usb.util, 'get_string', get_string)
    return state


def test_goggles3_on_libusb0_device_open_without_setup(usb_world):
    """The node of 03.12.2026: product string 'BULK Interface' on every node; old code raised NoDriver."""
    usb_world['pnp'] = _pnp('5&1F10FE4B&0&1', G3_BUS, '76028E', 'Port_#0001.Hub_#0001')
    usb_world['libusb0'] = g3 = _device(G3_BUS)
    g = goggles_usb.Goggles.open()
    assert [(link.iface, link.ep_out, link.ep_in) for link in g.links] == [(4, 0x04, 0x85)]
    assert g.links[0].dev is g3[1]
    assert g.links[0].model_code == 'zv902'
    assert g.driver == 'libusb0_device.dll (dji layout)'


def test_two_dji_devices_stay_strict(usb_world):
    """Goggles 3 and Integra on USB, same serial: only nodes that report the Goggles 3 bus name get a link."""
    integra_pnp = _pnp('SERIALG3', INTEGRA_BUS, '1A2B3C', 'Port_#0002.Hub_#0001')
    usb_world['pnp'] = integra_pnp + _pnp('5&1F10FE4B&0&1', G3_BUS, '76028E', 'Port_#0001.Hub_#0001')
    integra, g3 = _device(INTEGRA_BUS), _device(G3_BUS)
    for order in (integra + g3, g3 + integra):
        usb_world['libusb0'] = order
        g = goggles_usb.Goggles.open()
        assert [link.dev for link in g.links] == [g3[1]]


def test_two_dji_devices_unreadable_strings_refused(usb_world):
    """strict: a node whose device reports no string is never taken, even if it is the only one."""
    usb_world['pnp'] = (_pnp('SERIALG3', INTEGRA_BUS, '1A2B3C', 'Port_#0002.Hub_#0001')
                        + _pnp('5&1F10FE4B&0&1', G3_BUS, '76028E', 'Port_#0001.Hub_#0001'))
    usb_world['libusb0'] = _device(G3_BUS, readable=False)
    with pytest.raises(goggles_usb.NoDriver):
        goggles_usb.Goggles.open()


def test_device_that_is_not_goggles3_is_refused_before_usb(usb_world):
    usb_world['pnp'] = _pnp('SERIALG3', INTEGRA_BUS, '1A2B3C', 'Port_#0002.Hub_#0001')
    usb_world['libusb0'] = _device(INTEGRA_BUS)
    with pytest.raises(goggles_usb.NotGoggles3):
        goggles_usb.Goggles.open()
    assert usb_world['enumerated'] == 0


def test_node_of_another_device_gives_no_link(usb_world):
    """PnP saw only the Goggles 3, but the libusb0 nodes belong to another device (it arrived in between)."""
    usb_world['pnp'] = _pnp('5&1F10FE4B&0&1', G3_BUS, '76028E', 'Port_#0001.Hub_#0001')
    usb_world['libusb0'] = _device(INTEGRA_BUS)
    with pytest.raises(goggles_usb.NoDriver) as e:
        goggles_usb.Goggles.open()
    assert 'no goggles interface found (5 device node(s))' in str(e.value)
    assert e.value.verdict == 'zv902'


def test_late_second_device_nodes_are_skipped(usb_world):
    """Same race, both devices on libusb0: only the chosen device's node gets the link."""
    usb_world['pnp'] = _pnp('5&1F10FE4B&0&1', G3_BUS, '76028E', 'Port_#0001.Hub_#0001')
    integra, g3 = _device(INTEGRA_BUS), _device(G3_BUS)
    usb_world['libusb0'] = integra + g3
    assert [link.dev for link in goggles_usb.Goggles.open().links] == [g3[1]]
