"""Lane analog (gui/analog.py): the Analog FPV panel's "Try it now" button. No goggles, no network: the download
and verify step is exercised against a tiny local zip served over a file:// URL, with ZIP_SHA256 monkeypatched to
match it; a real run (launcher.ps1, adb, the goggles) is out of scope here and belongs to the HW-QUEUE check.
"""
import hashlib
import sys
import types
import zipfile

import pytest

import gui.analog as analog_mod
from gui import jsapi as js


class FakeSession:
    def __init__(self, busy=False):
        self._busy = busy

    def busy(self):
        return self._busy


def make_api(busy=False):
    return analog_mod.AnalogApi(FakeSession(busy), lambda name, payload: None)


def fake_profile(name):
    return types.SimpleNamespace(name=name)


def install_fake_winpnp(monkeypatch, devices, profiles=None, dispatch=None):
    winpnp = types.ModuleType('winpnp')
    winpnp.dji_devices = lambda: devices
    dp = types.ModuleType('device_profiles')
    dp.PROFILES = profiles or {}
    dp.dispatch = dispatch or (lambda code, verdict, experimental=False: 'refused')
    monkeypatch.setitem(sys.modules, 'winpnp', winpnp)
    monkeypatch.setitem(sys.modules, 'device_profiles', dp)


# -- disclaimer / status / stop, no run ----------------------------------------------------------------------------

def test_disclaimer_names_the_pinned_release_and_the_full_text():
    r = make_api().disclaimer()
    assert r['ok'] and r['version'] == analog_mod.RELEASE_TAG
    assert r['url'] == analog_mod.DISCLAIMER_URL
    assert 'DJI' in r['text']


def test_status_is_idle_before_any_start():
    r = make_api().status()
    assert r == js.ok(state='idle', text='', report_zip=None)


def test_stop_and_clean_stop_do_nothing_with_no_run():
    api = make_api()
    r = api.stop()
    assert r['ok']
    assert api.status()['state'] == 'idle'   # _stop_now finds no self._paths and sets 'idle', not 'stopping'
    api._clean_stop('window')                # never raises; idempotent


# -- devices() --------------------------------------------------------------------------------------------------

def test_devices_reports_supported_for_goggles_3(monkeypatch):
    install_fake_winpnp(monkeypatch, devices=[{'kind': 'dji', 'code': 'zv902', 'verdict': 'ok'}],
                        profiles={'zv902': fake_profile('DJI Goggles 3')},
                        dispatch=lambda code, verdict, experimental=False: 'receiver')
    r = make_api().devices()
    assert r == js.ok(supported=True, model='DJI Goggles 3', message='')


def test_devices_reports_not_yet_for_a_bridge_model(monkeypatch):
    install_fake_winpnp(monkeypatch, devices=[{'kind': 'dji', 'code': None, 'verdict': 'not_zv902'}],
                        dispatch=lambda code, verdict, experimental=False: 'bridge')
    r = make_api().devices()
    assert r['ok'] and r['supported'] is False
    assert r['model'] == 'DJI Goggles 2 / Integra'
    assert analog_mod.ISSUES_URL in r['message']


def test_devices_with_nothing_seen_is_unsupported_and_silent(monkeypatch):
    install_fake_winpnp(monkeypatch, devices=[])
    r = make_api().devices()
    assert r == js.ok(supported=False, model=None, message='')


def test_devices_skips_other_usb_kinds(monkeypatch):
    # a drone or controller on USB (kind 'other'): never considered, same as goggles.py's own table
    install_fake_winpnp(monkeypatch, devices=[{'kind': 'other', 'code': None, 'verdict': None}])
    r = make_api().devices()
    assert r == js.ok(supported=False, model=None, message='')


# -- start() guards ---------------------------------------------------------------------------------------------

def test_start_refuses_without_risk_ack():
    r = make_api().start(False)
    assert r == js.fail('risk_not_accepted', r['error']['text'])


def test_start_refuses_while_a_picture_session_is_busy():
    r = make_api(busy=True).start(True)
    assert not r['ok'] and r['error']['code'] == 'busy'


def test_start_twice_refuses_the_second_as_busy():
    api = make_api()
    api._state['state'] = 'running'   # as if a run is already under way
    r = api.start(True)
    assert not r['ok'] and r['error']['code'] == 'busy'


# -- _ensure_package: download, verify, extract (a tiny local zip, no network) ----------------------------------

def _build_fixture_zip(path, top='Shramko-Analog-FPV-Link-oneclick-vTEST'):
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('%s/_oneclick/launcher.ps1' % top, '# test launcher\n')
        z.writestr('%s/DISCLAIMER.md' % top, '# test\n')
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_ensure_package_downloads_verifies_and_extracts(tmp_path, monkeypatch):
    fixture = tmp_path / 'fixture.zip'
    digest = _build_fixture_zip(fixture)
    monkeypatch.setattr(analog_mod, 'ZIP_SHA256', digest)
    monkeypatch.setattr(analog_mod, 'DOWNLOAD_URL', fixture.as_uri())
    base = tmp_path / 'base'
    base.mkdir()
    api = make_api()
    pkg_root = api._ensure_package(base)
    assert (pkg_root / '_oneclick' / 'launcher.ps1').is_file()
    assert (base / 'pkg.zip').is_file()
    assert (base / 'pkg.sha256').read_text(encoding='utf-8').strip() == digest

    # a second call must not need the network at all: break the URL and confirm it still works from the cache
    monkeypatch.setattr(analog_mod, 'DOWNLOAD_URL', 'file:///does/not/exist.zip')
    pkg_root2 = api._ensure_package(base)
    assert pkg_root2 == pkg_root


def test_ensure_package_rejects_a_sha256_mismatch(tmp_path, monkeypatch):
    fixture = tmp_path / 'fixture.zip'
    _build_fixture_zip(fixture)
    monkeypatch.setattr(analog_mod, 'ZIP_SHA256', 'f' * 64)   # does not match the fixture
    monkeypatch.setattr(analog_mod, 'DOWNLOAD_URL', fixture.as_uri())
    base = tmp_path / 'base'
    base.mkdir()
    with pytest.raises(RuntimeError, match='SHA-256'):
        make_api()._ensure_package(base)
    assert not (base / 'pkg.zip').exists()
    assert not (base / 'pkg.zip.tmp').exists()


# -- the contract (tests/test_gui_contract.py pins the public surface; this checks the stub matches it) ----------

def test_contract_stub_methods_all_raise_not_implemented():
    stub = js.AnalogApi()
    with pytest.raises(NotImplementedError):
        stub.disclaimer()
    with pytest.raises(NotImplementedError):
        stub.devices()
    with pytest.raises(NotImplementedError):
        stub.status()
    with pytest.raises(NotImplementedError):
        stub.start(True)
    with pytest.raises(NotImplementedError):
        stub.stop()
    with pytest.raises(NotImplementedError):
        stub._clean_stop('window')
