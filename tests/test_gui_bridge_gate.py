"""Train GUI lane B: the Goggles 2 / Integra gate.

B0 (lead 24 decision 2): a Goggles 2 / Integra known by its USB name, run WITHOUT --experimental-bridge, is told
it was identified as that model and that an experimental path exists (window: the "Start Goggles 2 / Integra"
button; console: --experimental-bridge). Nothing is sent to it and nothing is deployed: the refusal comes from the
same place as before (Goggles.open -> NotGoggles3 -> Fatal). The N3 and a device without a model in its name keep
the plain text (an N3 is never pointed at the bridge path).
"""
import pytest

import device_profiles
import shramko_goggles_link as sl
from test_launcher_passes_tuning import REAL_REACH, rig  # noqa: F401 - rig is a fixture

INTEGRA_BUS = 'DJI Goggles Integra-1A2B3C4D5E6F'
GOGGLES2_BUS = 'DJI Goggles 2-6F5E4D3C2B1A'


@pytest.mark.parametrize('bus, model', [(INTEGRA_BUS, 'DJI Goggles Integra'), (GOGGLES2_BUS, 'DJI Goggles 2')])
def test_no_flag_text_names_the_model_and_the_experimental_path(bus, model):
    code, verdict = device_profiles.classify_usb(bus, {0: 'rndis', 2: 'storage', 4: 'bulk'})
    assert verdict == 'not_zv902' and code in device_profiles.bridge_codes()
    assert device_profiles.dispatch(code, verdict, experimental=False) == 'refused'      # without the flag
    text = sl.not_goggles3_text(bus, code)
    assert text.startswith('%s found on USB: identified as a %s by its USB name.' % (model, model))
    assert 'nothing was sent to them' in text and 'USB driver was not changed' in text
    assert '"Start Goggles 2 / Integra" button' in text                                   # window
    assert 'run again with %s' % device_profiles.BRIDGE_FLAG in text                       # console
    assert '--goggles <its name>' in text
    assert device_profiles.SUPPORTED_TEXT not in text      # "works with Goggles 3 only" would contradict the path


@pytest.mark.parametrize('bus, code', [('GogglesN3-FAKE01', 'zv300'), ('DJI-0A1B2C', None)])
def test_n3_and_unnamed_devices_are_not_pointed_at_the_bridge(bus, code):
    text = sl.not_goggles3_text(bus, code)
    assert 'It is not a DJI Goggles 3, so this program leaves it as it is.' in text
    assert device_profiles.BRIDGE_FLAG not in text and 'Integra' not in text


def test_run_without_the_flag_on_an_integra_refuses_with_the_new_text_and_sends_nothing(rig):  # noqa: F811
    """The real reach_service_mode: Goggles.open sees an Integra by its bus name and raises NotGoggles3 (no packet
    is sent before that: PnP data only); the launcher stops with the B0 text, nothing deployed, no sender."""
    mp = rig.monkeypatch
    mp.setattr(sl, 'reach_service_mode', REAL_REACH)

    def integra(*a, **k):
        rig.calls.append('gate')
        raise rig.goggles_usb.NotGoggles3(INTEGRA_BUS, 'zv901')
    mp.setattr(rig.goggles_usb.Goggles, 'open', staticmethod(integra))
    rig.winpnp.list_goggles = lambda: [{'mi': 0}]
    rig.winpnp.mode = lambda nodes: 'stock'
    rig.winpnp.goggles_name = lambda nodes: INTEGRA_BUS
    with pytest.raises(sl.Fatal) as e:
        rig.main('--latprobe', '10', '--latprobe-dir', str(rig.tmp))
    text = str(e.value)
    assert 'identified as a DJI Goggles Integra' in text and device_profiles.BRIDGE_FLAG in text
    assert 'gate' in rig.calls
    for step in ('deploy', 'eyepiece_pc.run', 'stop_receiver', 'bind_winusb_elevated'):
        assert step not in rig.calls
