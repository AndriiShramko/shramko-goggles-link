"""Train 1.7.1, lane first-screen: the first screen names every supported model, built from PROFILES.

No goggles, no adb, no USB: the PnP listing is faked, the locale files are read."""
import json
from pathlib import Path

import pytest

import shramko_goggles_link as sl
import shramko_goggles_link  # noqa: F401 - puts orchestrator/ on sys.path
from gui import home

import device_profiles  # noqa: E402,I001
import winpnp  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LOCALES = sorted((ROOT / 'gui' / 'ui' / 'i18n').glob('*.json'))
FIRST_SCREEN_KEYS = ('py.home.nogoggles', 'home.plug_the_dji_goggles_3_into')
EN_SENTENCE = ('Works with DJI Goggles 3 and DJI Goggles Integra; DJI Goggles 2 is experimental.')


def test_support_values():
    got = {c: p.support for c, p in device_profiles.PROFILES.items()}
    assert got == {'zv902': 'supported', 'zv901': 'supported', 'zv900': 'experimental', 'zv300': 'no'}


def test_sentence_is_built_from_profiles(monkeypatch):
    t = 'Works with {supported}; {experimental} is experimental.'
    assert device_profiles.supported_sentence(t) == EN_SENTENCE
    fake = device_profiles.Profile('zv999', 'DJI Goggles Fake', 'bridge', False, False, '', 'supported')
    monkeypatch.setitem(device_profiles.PROFILES, 'zv999', fake)
    assert 'DJI Goggles Fake' in device_profiles.supported_sentence(t)
    assert 'DJI Goggles Fake' in home.nogoggles_text()
    monkeypatch.setitem(device_profiles.PROFILES, 'zv901', device_profiles.PROFILES['zv901']._replace(support='no'))
    assert 'Integra' not in device_profiles.supported_sentence(t)


def test_console_text_is_the_1_4_0_text():
    assert device_profiles.SUPPORTED_TEXT == 'This version works with DJI Goggles 3 (zv902) only.'
    assert home.NOGOGGLES_TEXT.endswith(EN_SENTENCE)


@pytest.mark.parametrize('path', LOCALES, ids=lambda p: p.stem)
def test_first_screen_keys_never_name_goggles_3_alone(path):
    table = json.loads(path.read_text(encoding='utf-8'))
    for key in FIRST_SCREEN_KEYS:
        value = table.get(key)
        if value is None:
            continue
        assert 'Goggles 3' not in value or '{supported}' in value, (path.name, key)


def test_english_faq_names_the_same_models():
    en = json.loads((ROOT / 'gui' / 'ui' / 'i18n' / 'en.json').read_text(encoding='utf-8'))
    assert EN_SENTENCE in en['faq.dji_goggles_3_goggles_2_and']
    assert EN_SENTENCE in (ROOT / 'gui' / 'ui' / 'screens' / 'faq.html').read_text(encoding='utf-8')


# 1.8.7 train: the N3 is never called "not supported" in any locale. Every
# language's FAQ answer names the firmware it works on, so a stale "no
# compatible" wording (which omits the version) cannot slip past the suite in
# a single language the way es did before this check existed.
@pytest.mark.parametrize('path', LOCALES, ids=lambda p: p.stem)
def test_faq_names_the_n3_firmware_in_every_language(path):
    table = json.loads(path.read_text(encoding='utf-8'))
    value = table.get('faq.dji_goggles_3_goggles_2_and')
    if value is None:
        return
    assert '01.00.0900' in value, (path.name, value)


def test_home_lines(monkeypatch):
    monkeypatch.setattr(winpnp, 'list_goggles', lambda: [])
    state, text, dev = home.goggles_on_usb()
    assert (state, dev) == ('nogoggles', None) and 'Integra' in text and 'Goggles 2 is experimental' in text
    n3 = [{'mi': None, 'bus_name': 'GogglesN3-FAKE01'}]
    monkeypatch.setattr(winpnp, 'list_goggles', lambda: n3)
    res = home.goggles_on_usb()                     # 172-n3: its own 'n3' path, never the Goggles-3 Start
    assert res == ('ready', home.N3_HOME_TEXT, home.N3_DEVICE, 'n3', {'risk': True})
    integra = [{'mi': None, 'bus_name': 'e3t-5VPDKCA00399NQ'},
               {'mi': 0, 'service': 'usb_rndis', 'cls': 'Net', 'name': 'x'},
               {'mi': 2, 'service': 'USBSTOR', 'cls': 'USB', 'name': 'y'}]
    monkeypatch.setattr(winpnp, 'list_goggles', lambda: integra)
    res = home.goggles_on_usb()
    assert res[:3] == ('ready', 'DJI Goggles Integra connected.', 'DJI Goggles Integra')


def test_dispatch_is_unchanged():
    d = device_profiles.dispatch
    assert [d('zv902', 'zv902'), d('zv901', 'not_zv902'), d('zv900', 'not_zv902'), d('zv300', 'not_zv902')] == \
        ['receiver', 'refused', 'refused', 'refused']
    assert [d('zv901', 'not_zv902', True), d('zv900', 'not_zv902', True), d('zv300', 'not_zv902', True)] == \
        ['bridge', 'bridge', 'refused']
    assert [p.supported for p in device_profiles.PROFILES.values()] == [True, False, False, False]


@pytest.mark.parametrize('dev', ['e3t_zv901', 'zv901', 'zv900'])
def test_bridge_refusal_names_the_way_in_and_never_both_claims(dev):
    with pytest.raises(sl.Fatal) as e:
        sl.refuse_service_mode({'refused': True, 'device_id': dev})
    text = str(e.value)
    assert 'not supported' not in text and 'works with' not in text
    assert device_profiles.BRIDGE_FLAG in text and 'Start Goggles 2 / Integra' in text
    assert 'being worked on' not in text


def test_n3_refusal_keeps_the_1_4_0_text():
    with pytest.raises(sl.Fatal) as e:
        sl.refuse_service_mode({'refused': True, 'device_id': 'zv300'})
    assert device_profiles.SUPPORTED_TEXT in str(e.value)


def test_n3_home_payload_is_found_and_keeps_marks():
    p = home.listing_payload(('nogoggles', 'x', None, 'found'))
    assert p['found'] is True and 'path' not in p
    assert 'found' not in home.listing_payload(('nogoggles', 'x', None))


@pytest.mark.parametrize('dev', ['e3t_zv901', 'zv900'])
def test_bridge_refusal_has_risk_virtual_flight_and_flag_variants(dev):
    def refusal(flag):
        with pytest.raises(sl.Fatal) as e:
            sl.refuse_service_mode({'refused': True, 'device_id': dev}, bridge_run=flag)
        return str(e.value)
    plain, flagged = refusal(False), refusal(True)
    for t in (plain, flagged):
        assert sl.VIRTUAL_FLIGHT_LINE in t and t.endswith('Progress: ' + device_profiles.ROADMAP)
    assert 'at your own risk' in plain and 'Start Goggles 2 / Integra' in plain
    assert plain.count('experimental path') == 1 and 'experimental path' not in flagged     # review 3 m2: said once
    assert 'unplug them, plug them in again' in flagged and 'Windows did not list' not in flagged   # review 3 m1
    assert 'Start Goggles 2 / Integra' not in flagged and device_profiles.BRIDGE_FLAG not in flagged
    shared = sl.bridge_way_lines(False)
    assert shared in sl.not_goggles3_text('e3t-FAKE', 'zv901')       # one helper for both texts


def test_why_is_true_on_every_platform():
    for code in ('zv901', 'zv900'):
        why = device_profiles.PROFILES[code].why
        assert 'the Windows program has an experimental path' in why and why.endswith(device_profiles.ROADMAP)
        assert 'Goggles' not in why          # review 3 m2: the Mac prints it after the model name
