"""One-button law: on the Integra / Goggles 2 path the launcher binds Microsoft's WinUSB on MI_04 when it
has no driver (as the Goggles 3 path does), never replaces a driver the person set up, and never binds on
the ambiguous e3t device (no model in its USB name) unless the person chose this path (B-009:
tests/test_b009_integra_no_driver.py). bridge_setup_driver does only that; nothing is opened or sent here."""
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
    # Windows as it lists these goggles (B-009: the launcher looks again before and after the setup)
    parent = 'USB\\VID_2CA3&PID_0020\\SIM'
    monkeypatch.setattr(winpnp, 'usb_nodes', lambda present=True: [
        dict(id=parent, mi=None, service='usbccgp', cls='USB', name='', bus_name='GogglesIntegra-1', problem=0,
             parent='', location='Port_#0003'),
        dict(id='USB\\VID_2CA3&PID_0020&MI_04\\SIM', mi=4, service='', cls='', name='', bus_name='', problem=28,
             parent=parent, location='')])
    monkeypatch.setattr(winpnp, 'interface_guids', lambda inst: ['{SIM}'])
    monkeypatch.setattr(winpnp, 'interface_path', lambda guid, inst: '\\\\?\\sim')
    monkeypatch.setattr(sl.time, 'sleep', lambda s: None)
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
