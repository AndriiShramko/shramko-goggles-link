"""One-button law: on the Integra / Goggles 2 path the launcher binds Microsoft's WinUSB on MI_04 when it
has no driver (as the Goggles 3 path does), never replaces a driver the person set up, and never binds on
the ambiguous e3t device (no model in its USB name). bridge_setup_driver does only that; nothing is opened
or sent here."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'orchestrator'))

import shramko_goggles_link as sl  # noqa: E402


def dev(service, code='zv901', bus='GogglesIntegra-1'):
    return dict(bus_name=bus, port='Port_#0003', code=code, verdict='not_zv902',
                nodes=[dict(id='USB\\VID_2CA3&PID_0020&MI_04\\SIM', mi=4, service=service, problem=0)])


@pytest.fixture
def rig(monkeypatch):
    setups = []
    monkeypatch.setattr(sl, 'log_only', lambda *a, **k: None)
    monkeypatch.setattr(sl, 'setup_winusb', lambda inst, model, why: setups.append((inst, model)) or True)
    import winpnp
    monkeypatch.setattr(winpnp, 'usb_nodes', lambda present=True: [])
    return setups, monkeypatch, winpnp


def test_no_driver_on_a_known_model_binds_winusb(rig):
    setups, monkeypatch, winpnp = rig
    bound = dev('WinUSB')
    monkeypatch.setattr(winpnp, 'pick_device', lambda *a, **k: bound)
    out = sl.bridge_setup_driver(dev(''))
    assert setups == [('USB\\VID_2CA3&PID_0020&MI_04\\SIM', 'WinUsb Device')]
    assert out is bound                        # the run opens through the driver that is there now


def test_a_driver_the_person_set_up_is_never_replaced(rig):
    setups, _m, _w = rig
    for service in ('libusb0_device', 'WinUSB', 'libusb0_dji', 'libusbK'):
        d = dev(service)
        assert sl.bridge_setup_driver(d) is d
    assert setups == []


def test_the_ambiguous_e3t_device_is_never_bound(rig):
    setups, _m, _w = rig
    d = dev('', code=None, bus='e3t')
    assert sl.bridge_setup_driver(d) is d and setups == []
