"""1.7.1 field finding (13.12.2026): a DJI Goggles 3 switched on by charging showed on USB as e3t-<serial> with exactly the
interfaces it has as Goggles3-<serial> (MI_00 usbrndis6, MI_02 USBSTOR, MI_03..07 libusb0_device), and 1.7.0 refused it as
"Goggles 2 / Integra by its USB layout". The Integra shows as e3t-<serial> too.

Rule: the one DJI device whose name says no model and whose layout is that shared one gets the identity request (00/ff)
and nothing else, and only through a driver already bound; ZV902 -> the Goggles 3 path; anything else -> refused; no
driver or no answer -> today's refusal plus one careful line. The launcher's reach_service_mode() runs over a fake
Windows device list and a fake DUML device (the rig of test_goggles3_hand_over). No USB, no adb, no goggles.
Serials below are masked placeholders, not the field devices' serials.
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / 'orchestrator', ROOT / 'tests'):
    sys.path.insert(0, str(p))

import device_profiles as dp  # noqa: E402
import goggles_usb  # noqa: E402
import hand_over  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402
import test_goggles3_hand_over as ho  # noqa: E402
import winpnp  # noqa: E402

E3T = 'e3t-MASKEDSERIAL0001'
OTHER = 'e3t-MASKEDSERIAL0002'
TODAY = 'identified as a DJI Goggles 2 / Goggles Integra by its USB layout (its USB name does not say which)'
CAREFUL = 'switched on by charging can show on USB like this'
UNREAD = 'its USB name and layout do not say whether it is a Goggles 3 or a Goggles Integra'   # review e3t m1


def field_nodes(bus=E3T, inst=ho.INST, port=ho.PORT, driver='libusb0_device', tags=('rndis', 'storage')):
    """The nodes of run-20261213-165626.log: MI_00 usbrndis6, MI_02 USBSTOR, MI_03..07 `driver`, parent usbccgp."""
    nodes = ho.pnp_nodes(bus=bus, port=port, inst=inst, driver=driver, tags=tags)
    for n in nodes:
        if n['mi'] == 0:
            n.update(service='usbrndis6', name='Remote NDIS based Internet Sharing Device #2')
    return nodes


@pytest.fixture
def rig(monkeypatch, tmp_path):
    r = ho.Rig(monkeypatch, tmp_path)
    r.nodes = field_nodes()
    yield r
    hand_over.forget()


def console(rig):
    """The console path without the bridge flag: 'handshake' when the Goggles 3 handshake would go out now, else the
    text the run stopped with."""
    try:
        rig.goggles3(bridge_run=False)
    except ho.Done:
        return 'handshake' if rig.handshakes else 'waits'
    except sl.Fatal as e:
        return str(e)
    return 'returned'


# ---- the rule, from PnP data only --------------------------------------------------------------------------

def test_only_the_one_e3t_with_the_shared_layout_is_asked():
    one = winpnp.dji_devices(field_nodes())
    assert dp.asks_model(one[0], one)
    two = winpnp.dji_devices(field_nodes() + field_nodes(bus=OTHER, inst=ho.OTHER_INST, port='Port_#0001.Hub_#0001'))
    assert not any(dp.asks_model(d, two) for d in two)                              # two DJI devices: never
    g3 = winpnp.dji_devices(field_nodes(bus='Goggles3-MASKEDSERIAL0001'))
    assert g3[0]['verdict'] == 'zv902' and not dp.asks_model(g3[0], g3)            # named Goggles 3: its own path
    for bus in ('DJI Goggles Integra-MASKED01', 'DJI Goggles 2-MASKED01', 'GogglesN3-MASKED01', ''):
        devs = winpnp.dji_devices(field_nodes(bus=bus))
        assert not dp.asks_model(devs[0], devs), bus                                # a name that says the model, or none
    short = winpnp.dji_devices(field_nodes(tags=('rndis',)))                         # not the shared layout
    assert short[0]['verdict'] == 'not_zv902' and not dp.asks_model(short[0], short)


def test_driver_bound_means_a_driver_already_there():
    assert dp.driver_bound(field_nodes())
    assert dp.driver_bound(field_nodes(driver='WinUSB'))
    assert not dp.driver_bound(field_nodes(driver=''))                               # problem 28, no driver
    broken = field_nodes()
    next(n for n in broken if n['mi'] == 4)['problem'] = 10
    assert not dp.driver_bound(broken)
    assert not dp.driver_bound([n for n in field_nodes() if n['mi'] != 4])


# ---- the console: what goes to the device ------------------------------------------------------------------

def test_goggles3_shown_as_e3t_gets_the_identity_request_then_the_goggles3_path(rig):
    rig.device = ho.Device(ho.G3)
    assert console(rig) == 'handshake'
    assert rig.device.got_kinds() == [ho.ASK] and rig.handshakes == ['zv902']       # 00/ff first, handshake only after
    assert rig.setups == [] and rig.usb0_calls == [(E3T, False)]


def test_after_zv902_the_device_is_kept_as_the_handed_over_one(rig):
    """A Goggles 3 answer and a good handshake: service mode is next; from then on exactly the hand-over rules hold
    (asked again at every open, never a driver set up in this session)."""
    rig.mp.setattr(goggles_usb.Goggles, 'detect', lambda g: dict(model='DJI Goggles 3', device_id='zv902',
                                                                  firmware='01.00.1600', adb=False, handshake_ok=True))

    def enable(g, log=print):
        assert g.asked and hand_over.active() and hand_over.is_this(g.pnp_device, winpnp.dji_devices())
        raise ho.Done()
    rig.mp.setattr(goggles_usb.Goggles, 'enable', enable)
    assert console(rig) == 'waits' and rig.setups == []


@pytest.mark.parametrize('answer', [ho.INTEGRA, ho.G2, ho.N3])
def test_another_answer_is_refused_after_the_identity_request_only(rig, answer):
    rig.device = ho.Device(answer)
    text = console(rig)
    assert 'found on USB' in text
    assert 'did not use service mode' in text or 'no service mode, nothing changed on the device' in text, text
    assert rig.device.got_kinds() == [ho.ASK] and rig.handshakes == [] and rig.setups == []
    assert not hand_over.active()


def test_no_answer_is_todays_refusal_plus_the_careful_line(rig):
    rig.device = ho.Device(None)
    text = console(rig)
    assert UNREAD in text and TODAY not in text and CAREFUL in text and 'power button' in text
    assert 'Nothing was sent' not in text and 'Only the identity request was sent' in text
    assert set(rig.device.got_kinds()) == {ho.ASK} and rig.handshakes == [] and rig.setups == []


@pytest.mark.parametrize('answer', [ho.G3, ho.INTEGRA])
def test_no_driver_bound_nothing_is_sent_and_no_driver_is_set_up(rig, answer):
    """The Integra e3t (and a Goggles 3 shown as e3t) without a driver on MI_04: refused at once, never opened."""
    rig.nodes = field_nodes(driver='')
    rig.device = ho.Device(answer)
    text = console(rig)
    assert UNREAD in text and TODAY not in text and CAREFUL in text and 'Nothing was sent to them' in text
    assert rig.device.got_kinds() == [] and rig.usb0_calls == [] and rig.setups == []


def test_two_dji_devices_keep_todays_refusal(rig):
    rig.nodes = field_nodes() + field_nodes(bus=OTHER, inst=ho.OTHER_INST, port='Port_#0001.Hub_#0001')
    rig.device = ho.Device(ho.G3)
    text = console(rig)
    assert TODAY in text and CAREFUL not in text
    assert rig.device.got_kinds() == [] and rig.setups == []


def test_the_careful_line_says_can_and_todays_text_is_kept():
    line = getattr(sl, 'E3T_CHARGING_LINE', '')
    assert ' can show ' in line and ' is a Goggles 3' not in line
    today = sl.not_goggles3_text(E3T, None)
    unread = sl.not_goggles3_text(E3T, None, False, 'no driver')
    assert unread.endswith('\n' + line) and UNREAD in unread and today.splitlines()[0] not in unread
    assert sl.not_goggles3_text(E3T, 'zv901', False, 'no driver') == sl.not_goggles3_text(E3T, 'zv901')


def test_with_the_bridge_flag_the_hand_over_is_unchanged(rig):
    """The window's Start for the e3t on DJI's driver runs the bridge path: it asks first and hands a ZV902 over."""
    rig.device = ho.Device(ho.G3)
    assert rig.both() == 'handshake'
    assert rig.device.got_kinds() == [ho.ASK, ho.ASK] and rig.handshakes == ['zv902'] and rig.setups == []
    assert sl.HAND_OVER_TEXT in rig.said


# The window (Home row, Goggles screen row, Start) is the next step: docs/wip/171-first-screen.md "e3t Goggles 3".
