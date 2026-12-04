"""Train GUI lane B: the Goggles 2 / Integra gate.

B0 (lead 24 decision 2): a device the flag would send to the bridge path, run WITHOUT --experimental-bridge, is
told it was identified as a Goggles 2 / Integra (by its USB name, or by its USB layout when the name says no model:
the real Integra shows as e3t-<serial>, docs/wip/goggles2-live.md) and that an experimental path exists (window: the
"Start Goggles 2 / Integra" button; console: --experimental-bridge). Nothing is sent to it and nothing is deployed:
the refusal comes from the same place as before (Goggles.open -> NotGoggles3 -> Fatal). An N3 (a named model the
flag refuses too) keeps the 1.4.0 text and is never pointed at the bridge path.
"""
import pytest

import device_profiles
import shramko_goggles_link as sl
from test_launcher_passes_tuning import REAL_REACH, rig  # noqa: F401 - rig is a fixture

INTEGRA_BUS = 'DJI Goggles Integra-1A2B3C4D5E6F'
GOGGLES2_BUS = 'DJI Goggles 2-6F5E4D3C2B1A'
REAL_INTEGRA_BUS = 'e3t-5VPDKCA00399NQ'            # the bus name our Integra reports (live, 2026-12-04)
BRIDGE_LAYOUT = {0: 'rndis', 2: 'storage', 3: 'bulk', 4: 'bulk', 5: 'bulk', 6: 'bulk', 7: 'bulk'}


@pytest.mark.parametrize('bus, start', [
    (INTEGRA_BUS, 'DJI Goggles Integra found on USB: identified as a DJI Goggles Integra by its USB name.'),
    (GOGGLES2_BUS, 'DJI Goggles 2 found on USB: identified as a DJI Goggles 2 by its USB name.'),
    (REAL_INTEGRA_BUS, 'The DJI device e3t-5VPDKCA00399NQ found on USB: identified as a DJI Goggles 2 / Goggles '
                       'Integra by its USB layout (its USB name does not say which).')])
def test_no_flag_text_names_the_model_and_the_experimental_path(bus, start):
    code, verdict = device_profiles.classify_usb(bus, BRIDGE_LAYOUT)
    assert verdict == 'not_zv902'
    assert device_profiles.dispatch(code, verdict, experimental=False) == 'refused'      # without the flag
    assert device_profiles.dispatch(code, verdict, experimental=True) == 'bridge'        # what the text points at
    text = sl.not_goggles3_text(bus, code)
    assert text.startswith(start + '\n')
    assert 'Nothing was sent to them and their USB driver was not changed.' in text
    assert '"Start Goggles 2 / Integra" button' in text                                   # window
    assert 'run again with %s' % device_profiles.BRIDGE_FLAG in text                       # console
    assert '--goggles <its name>' in text
    assert device_profiles.SUPPORTED_TEXT not in text      # "works with Goggles 3 only" would contradict the path


def test_n3_is_not_pointed_at_the_bridge():
    code, verdict = device_profiles.classify_usb('GogglesN3-FAKE01', BRIDGE_LAYOUT)
    assert (code, device_profiles.dispatch(code, verdict, experimental=True)) == ('zv300', 'refused')
    text = sl.not_goggles3_text('GogglesN3-FAKE01', code)
    assert text.startswith('DJI Goggles N3 found on USB. It is not a DJI Goggles 3, so this program leaves it as it is.')
    assert device_profiles.BRIDGE_FLAG not in text and 'Integra' not in text


def test_run_without_the_flag_on_an_integra_refuses_with_the_new_text_and_sends_nothing(rig):  # noqa: F811
    """The real reach_service_mode: Goggles.open sees an Integra by its bus name and raises NotGoggles3 (no packet
    is sent before that: PnP data only); the launcher stops with the B0 text, nothing deployed, no sender."""
    mp = rig.monkeypatch
    mp.setattr(sl, 'reach_service_mode', REAL_REACH)

    def integra(*a, **k):
        rig.calls.append('gate')
        raise rig.goggles_usb.NotGoggles3(REAL_INTEGRA_BUS, None)      # what Goggles.open raises for e3t-<serial>
    mp.setattr(rig.goggles_usb.Goggles, 'open', staticmethod(integra))
    rig.winpnp.list_goggles = lambda: [{'mi': 0}]
    rig.winpnp.mode = lambda nodes: 'stock'
    rig.winpnp.goggles_name = lambda nodes: REAL_INTEGRA_BUS
    with pytest.raises(sl.Fatal) as e:
        rig.main('--latprobe', '10', '--latprobe-dir', str(rig.tmp))
    text = str(e.value)
    assert 'identified as a DJI Goggles 2 / Goggles Integra' in text and device_profiles.BRIDGE_FLAG in text
    assert 'gate' in rig.calls
    for step in ('deploy', 'eyepiece_pc.run', 'stop_receiver', 'bind_winusb_elevated'):
        assert step not in rig.calls
