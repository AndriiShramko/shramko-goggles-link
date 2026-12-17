"""1.7.1 field finding, the window part (docs/wip/171-first-screen.md "e3t Goggles 3" > "Left"; review e3t M2).

The one DJI device on USB named e3t-<serial> with the layout Goggles 3 and Integra share (device_profiles.asks_model)
may be either model. Home and the Goggles screen say so instead of "DJI Goggles Integra connected.", as the console
asks it for its model:
- DJI's driver on MI_04: Start runs the bridge session (it asks the model first and hands a ZV902 over);
- WinUSB: Start runs the Goggles 3 session (the console path asks the model first);
- no usable driver: no Start, the careful line (the console refuses it with nothing sent).
Two DJI devices keep today's rows and texts. Synthetic PnP nodes only: nothing is opened, no adb, no goggles.
"""
import json
from pathlib import Path

import pytest

import winpnp
from fake_pnp import PREFIX, node
from gui import goggles as gg
from gui import home
from test_gui_goggles import INTEGRA_BUS, integra_nodes, two_devices

I18N = Path(__file__).resolve().parents[1] / 'gui' / 'ui' / 'i18n'
BOTH = 'a Goggles 3 or a Goggles Integra'


def with_driver(service, problem=0):
    nodes = integra_nodes()
    for n in nodes:
        if n['mi'] in (3, 4, 5, 6, 7):
            n.update(service=service, problem=problem)
    return nodes


def payload(monkeypatch, nodes, bus_nodes=None):
    monkeypatch.setattr(winpnp, 'list_goggles', lambda bus_name=None: nodes)
    monkeypatch.setattr(winpnp, 'usb_nodes', lambda present=True: nodes if bus_nodes is None else bus_nodes)
    return home.listing_payload(home.goggles_on_usb())


def test_e3t_on_djis_driver_starts_the_bridge_session_that_asks_first(monkeypatch):
    p = payload(monkeypatch, integra_nodes())
    assert p['state'] == 'ready' and p['path'] == 'bridge' and p['risk'] is False and p['bus_name'] == INTEGRA_BUS
    assert p['device'] == home.E3T_DEVICE and BOTH in p['text'] and 'model first' in p['text']
    assert 'DJI Goggles Integra connected' not in p['text']


def test_e3t_on_winusb_starts_the_goggles3_session(monkeypatch):
    p = payload(monkeypatch, with_driver('WinUSB'))
    assert p['state'] == 'ready' and p['device'] == home.E3T_DEVICE and BOTH in p['text']
    assert 'path' not in p                      # the receiver's Start: the console path asks the model first


def test_e3t_without_a_driver_has_no_start_and_the_careful_line(monkeypatch):
    p = payload(monkeypatch, with_driver('', problem=28))
    assert p['state'] == 'nogoggles' and p.get('found') is True and 'path' not in p
    assert BOTH in p['text'] and 'nothing was sent' in p['text'] and 'power button' in p['text']


def test_two_dji_devices_keep_todays_integra_line(monkeypatch):
    other = [node(f'{PREFIX}\\9&OTHER&0&1', 'USB Composite Device', 'Goggles3-MASKED0002')]
    p = payload(monkeypatch, integra_nodes(), bus_nodes=integra_nodes() + other)
    assert p['device'] == home.INTEGRA_DEVICE and BOTH not in p['text']


def test_goggles_screen_row_names_both_models_for_the_one_e3t_only():
    (row,) = gg.device_rows(winpnp.dji_devices(integra_nodes()))
    assert row['model'] == gg.E3T_MODEL and 'Goggles 3' in row['model'] and 'Integra' in row['model']
    rows = gg.device_rows(winpnp.dji_devices(two_devices()))
    assert gg.E3T_MODEL not in [r['model'] for r in rows] and gg.INTEGRA_MODEL in [r['model'] for r in rows]


@pytest.mark.parametrize('lang', ['en', 'fr', 'hu', 'pl', 'ru', 'tr', 'uk', 'zh-Hans'])
def test_the_two_keys_are_in_every_language(lang):
    table = json.loads((I18N / f'{lang}.json').read_text(encoding='utf-8'))
    for key in ('py.home.e3t', 'py.home.e3t_nodriver'):
        text = table.get(key) or ''
        assert '{name}' in text and 'Goggles 3' in text and 'Integra' in text, (lang, key)
    assert table['py.home.e3t'] != table['py.home.e3t_nodriver']
