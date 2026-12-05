"""u161-ux S2, fix round 1 (review 28: review M1, m1-m6; adversary A1-A3). The adversary's tests
(review-28/test_u161-ux_adversary_r1.py) adapted to tests/, plus one regression test per finding.
No goggles, no adb, no USB, no launcher: synthetic PnP lists, fake sessions, and the real shell.html in headless Edge
over a fake window.pywebview.api (A1)."""
import http.server
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

import pytest

import shramko_goggles_link  # noqa: F401 - puts orchestrator/ on sys.path
from fake_pnp import stock_mode
from gui import goggles as gg
from gui import home, host, texts
from test_gui_goggles import FakeSession, integra_nodes, make_api

import device_profiles  # noqa: E402,I001
import winpnp  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / 'gui' / 'ui'
INTEGRA_BUS = 'e3t-5VPDKCA00399NQ'
INTEGRA = [{'mi': None, 'bus_name': INTEGRA_BUS},          # = test_gui_integra_home.INTEGRA (e3t-<serial>)
           {'mi': 0, 'service': 'usb_rndis', 'cls': 'Net', 'name': 'Remote NDIS based Internet Sharing Device'},
           {'mi': 2, 'service': 'USBSTOR', 'cls': 'USB', 'name': 'USB Mass Storage Device'},
           {'mi': 3, 'service': '', 'cls': 'USBDevice', 'name': 'bulk'}]
PICTURE = {'state': 'picture', 'kind': 'picture', 'text': 'Showing your screen'}
REFUSAL = {'kind': 'bridge', 'reason': 'ended', 'clean': False, 'code': texts.CONSENT_CODE, 'text': 'refused'}


def _window(monkeypatch, nodes=None, listing=INTEGRA):
    """GogglesApi + HomeApi on one Bus, as host.build wires them (Home's Start reads a DeviceWatch)."""
    holder = {'nodes': nodes if nodes is not None else integra_nodes(), 'listing': listing}
    monkeypatch.setattr(winpnp, 'list_goggles', lambda bus_name=None: holder['listing'])
    monkeypatch.setattr(gg, '_log', lambda text: None)
    session, bus = FakeSession(), host.Bus()
    gapi = gg.GogglesApi(session, bus.emit, pnp=lambda: winpnp.dji_devices(holder['nodes']), opener=lambda u: True)
    hapi = home.HomeApi(session, bus)
    hapi._devices = home.DeviceWatch(session, bus, lister=home.goggles_on_usb)
    return session, bus, gapi, hapi, holder


def _refuse(bus):
    bus.emit('session_end', REFUSAL)
    bus.emit('status', dict(REFUSAL, state='error', kind=None))


# ---- M1 / A2: after the consent refusal, only the Goggles screen's ticked risk box starts that device -------------
def test_a2_bar_start_after_the_consent_refusal_starts_nothing(monkeypatch):
    """Adversary A2 (adapted): the bar's / Home's Start (HomeApi.start, = shell ggl.start) after the refusal."""
    session, bus, gapi, hapi, _ = _window(monkeypatch)
    _refuse(bus)
    row = gapi.devices()['devices'][0]
    assert row['risk'] is True and row['model'] == gg.ANSWERED_G2_MODEL
    for chosen in (gapi.devices()['selected'], row['bus_name']):           # nothing chosen / the row chosen
        if chosen:
            assert gapi.select(chosen)['ok']
        r = hapi.start({'preset': None, 'goggles': gapi.devices()['selected']})
        assert not [c for c in session.calls if c[0] == 'bridge'], (chosen, session.calls, r)


def test_m1_home_start_answers_the_bridge_code_and_names_the_button(monkeypatch):
    """Review M1: the refused device leads to the Goggles screen with one sentence naming its button; Home's ready card
    shows the way to the risk box (risk true) instead of Start; only start_bridge(True) starts it, with the consent."""
    session, bus, gapi, hapi, _ = _window(monkeypatch)
    assert hapi._devices.read()['risk'] is False                          # before: an Integra, Start on Home
    _refuse(bus)
    r = hapi.start({})
    assert r['ok'] is False and r['error']['code'] == 'bridge' and r['screen'] == 'goggles'
    assert r['error']['text'] == texts.BOX_START_TEXT and '"Start Goggles 2"' in r['error']['text']
    assert not session.calls
    card = hapi._devices.read()
    assert card['risk'] is True and card['device'] == gg.ANSWERED_G2_MODEL and 'before' not in card
    assert gapi.start_bridge(False)['error']['code'] == 'risk_not_accepted' and not session.calls
    assert gapi.start_bridge(True)['ok']
    assert session.calls == [('bridge', [device_profiles.BRIDGE_FLAG, gg.CONSENT_FLAG])]


def test_m1_a_goggles_2_named_on_usb_is_never_started_by_home_even_with_the_box_ticked(monkeypatch):
    """Review M1, the USB-named Goggles 2: Home's Start (the bar) cannot carry the tick, so it starts nothing."""
    session, bus, gapi, hapi, _ = _window(monkeypatch, listing=[{'mi': None, 'bus_name': 'DJI Goggles 2-6F5E4D'}])
    r = hapi.start({})
    assert r['error']['code'] == 'bridge' and r['error']['text'] == texts.BOX_START_TEXT and not session.calls


def test_m4_the_mark_belongs_to_the_refused_device_not_to_the_run(monkeypatch):
    """Review m4: an Integra plugged in after the refused Goggles 2 is not marked; the mark goes when its device
    leaves the USB list."""
    other = 'e3t-OTHERINTEGRA01'
    session, bus, gapi, hapi, holder = _window(monkeypatch)
    _refuse(bus)                                                            # nothing chosen: the only bridge device
    assert gapi._marks.names() == {INTEGRA_BUS.lower()}
    holder['nodes'] = integra_nodes() + integra_nodes(inst_tail='6&9F9F9F9&0&4', bus=other, tag='c3')
    rows = {r['bus_name']: r for r in gapi.devices()['devices']}
    assert rows[INTEGRA_BUS]['risk'] is True and rows[other]['risk'] is False
    assert rows[other]['model'] != gg.ANSWERED_G2_MODEL
    holder['listing'] = [dict(INTEGRA[0], bus_name=other)] + INTEGRA[1:]
    assert hapi._devices.read()['risk'] is False                           # Home: the other Integra starts there
    assert hapi.start({})['ok'] and session.calls == [('bridge', [device_profiles.BRIDGE_FLAG])]
    holder['nodes'] = integra_nodes(inst_tail='6&9F9F9F9&0&4', bus=other, tag='c3')    # the Goggles 2 left
    gapi.devices()
    assert gapi._marks.names() == frozenset()
    holder['nodes'] = integra_nodes()                                      # it comes back: a fresh start, no mark
    assert gapi.devices()['devices'][0]['risk'] is False


def test_m4_the_session_device_is_marked_even_when_the_choice_differs(monkeypatch):
    session, bus, gapi, hapi, _ = _window(monkeypatch)
    session.last_options = ['--experimental-bridge', '--goggles', INTEGRA_BUS]
    _refuse(bus)
    assert gapi._marks.covers(INTEGRA_BUS) and not gapi._marks.covers('e3t-OTHERINTEGRA01')
