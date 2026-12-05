"""Train 1.6.1, lane u161-quality stage B1 (owner 05.12: "I click Auto and it is unclear what changed"). No goggles, no
USB, no adb, no launcher run: the USB list is synthetic, the session is a fake, the settings file is a temp folder.

Item 3: the Quality chips drive the bridge (Goggles 2 / Integra) with values the bridge already runs.
Item 4: the chosen chip is saved in the window's settings block and comes back after a restart.
"""
import json
import types

import pytest

import bridge_goggles2 as bridge
from gui import home
from test_gui_goggles import make_api
from test_gui_goggles import integra_nodes
from test_gui_u161_integra import _home


# -- item 3: the chips on the bridge -------------------------------------------------------------------------------

def test_bridge_chip_values_are_values_the_bridge_already_runs():
    assert home.bridge_flags('') == [] and home.bridge_flags(None) == []      # Auto: the bridge's own default
    seen = set()
    for preset, (fps, mbps) in home.BRIDGE_CHIPS.items():
        assert fps in (100, 60) and mbps in (32, 24, 16), preset                # lead: 100/60 fps, 32/24/16 Mbit/s
        assert fps in bridge.FPS_CHOICES and mbps in bridge.BITRATE_CHOICES, preset
        assert mbps <= fps * 8 * home.BRIDGE_FRAME_BYTES / 1e6, preset          # upstream average-frame rule
        flags = home.bridge_flags(preset)
        o = bridge.parse_options(['--experimental-bridge'] + flags)            # the bridge's own check accepts it
        assert (o['fps'], o['bitrate_mbps']) == (fps, mbps)
        seen.add((fps, mbps))
    assert set(home.BRIDGE_CHIPS) == set(home.PRESETS) and len(seen) == 3       # every chip changes something
    assert (home.BRIDGE_FALLBACK_FPS, home.BRIDGE_FALLBACK_MBPS) == (bridge.PREWARM_FALLBACK_FPS,
                                                                     bridge.PREWARM_FALLBACK_MBPS)
    with pytest.raises(ValueError):
        home.bridge_flags('ultra')


def _fake_engine():
    """upstream BridgeSettings' rule: Mbit/s default min(32, cap), above the cap refused (engine.py:43,114-118)."""
    def settings(dll, ffmpeg, fps=100, bitrate_mbps=None, capture='ddagrab', encoder='nvenc'):
        cap = int(fps * 8 * 50_000 / 1e6)
        mbps = min(32, cap) if bitrate_mbps is None else bitrate_mbps
        if mbps > cap:
            raise ValueError('too high')
        return types.SimpleNamespace(fps=fps, bitrate_mbps=mbps, capture=capture, encoder=encoder)
    return types.SimpleNamespace(engine=types.SimpleNamespace(BridgeSettings=settings))


@pytest.mark.parametrize('preset', ['', 'latency', 'fps', 'quality'])
def test_shown_encoder_test_order_is_the_bridges_own(preset):
    flags = home.bridge_flags(preset)
    opts = bridge.parse_options(['--experimental-bridge'] + flags)
    real = [(s.fps, s.bitrate_mbps) for s in bridge.prewarm_candidates(_fake_engine(), opts, 'x.dll', 'ffmpeg.exe')]
    fps, mbps = home.BRIDGE_CHIPS.get(preset, home.BRIDGE_DEFAULT)
    assert home.bridge_tries(fps, mbps) == real


def test_home_start_on_an_integra_passes_the_chip(monkeypatch):
    api, s = _home(monkeypatch, integra_nodes())
    assert api.start({'preset': 'quality'})['ok'] is True
    assert api.start({'preset': ''})['ok'] is True
    assert s.calls == [('bridge', ['--experimental-bridge', '--fps=60', '--bridge-bitrate-mbps=24']),
                       ('bridge', ['--experimental-bridge'])]


def test_goggles_screen_start_takes_the_saved_chip():
    home.save_preset('fps')
    api, s = make_api(integra_nodes())
    assert api.start_bridge(False)['ok'] is True
    assert s.calls == [('bridge', ['--experimental-bridge', '--fps=100', '--bridge-bitrate-mbps=24'])]
    home.save_preset('')
    api, s = make_api(integra_nodes())
    assert api.start_bridge(False)['ok'] is True and s.calls == [('bridge', ['--experimental-bridge'])]


# -- item 4: the chip is saved ---------------------------------------------------------------------------------------

class _Idle:
    def __init__(self, busy=False):
        self._busy = busy

    def busy(self):
        return self._busy


def test_chip_is_saved_in_the_window_block_and_read_back(tmp_path, monkeypatch):
    monkeypatch.setenv('APPDATA', str(tmp_path))
    from gui import host
    api = home.HomeApi(_Idle(), host.Bus())
    assert api.get_settings()['settings']['preset'] == ''
    api.set_settings({'language': 'en'})
    r = api.set_settings({'preset': 'quality'})
    assert r['ok'] and r['settings'] == {'language': 'en', 'preset': 'quality'}, r
    saved = json.loads((tmp_path / 'ShramkoGogglesLink' / 'settings.json').read_text(encoding='utf-8'))
    assert saved['window'] == {'language': 'en', 'preset': 'quality'}
    assert (saved.get('options') or {}).get('preset') is None   # the autotune's own block is not touched
    assert home.HomeApi(_Idle(), host.Bus()).get_settings()['settings']['preset'] == 'quality'   # "a restart"
    assert api.set_settings({'preset': None})['settings']['preset'] == ''                     # Auto
    assert api.set_settings({'preset': 'ultra'})['error']['code'] == 'invalid'
    busy = home.HomeApi(_Idle(busy=True), host.Bus())
    assert busy.set_settings({'preset': 'fps'})['error']['code'] == 'busy'
    assert home.saved_preset() == ''
