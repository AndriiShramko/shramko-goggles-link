"""Lane analog (gui/analog.py): the Analog FPV panel's "Try it now" button. No goggles, no network: the download
and verify step is exercised against a tiny local zip served over a file:// URL; the manifest fetch/verify step
against a fixed Ed25519 test keypair (never the real signing key), with a fake urlopen() standing in for GitHub.
A real run (launcher.ps1, adb, the goggles) is out of scope here and belongs to the HW-QUEUE check.
"""
import hashlib
import json
import sys
import types
import zipfile

import pytest

import gui.analog as analog_mod
from gui import jsapi as js

# A throwaway Ed25519 keypair, used only to sign test manifests below - never the real signing key
# (gui/analog.ANALOG_MANIFEST_PUBKEY), which tests must never be able to forge a signature for.
TEST_PUBKEY = bytes.fromhex('3a1320a3a1bdc1994dee66c20194f76c2d1071448d44ca40960cd34bb0a8d16a')
TEST_MANIFEST = {'version': 'v9.9.9-test', 'tag': 'v9.9.9-test', 'zip_name': 'test.zip',
                  'url': 'https://example.invalid/test.zip', 'sha256': 'b' * 64, 'size': 7,
                  'min_ggl_version': '1.0.0', 'created': '2026-01-01T00:00:00Z'}
TEST_MANIFEST_BYTES = (json.dumps(TEST_MANIFEST, indent=2, sort_keys=True) + '\n').encode('utf-8')
TEST_SIG = bytes.fromhex('92f03dcfd45a59d70cc18de09cccaad0852967e84cca2341d68c3457f58809855f76782af'
                          'f4c90b98414ea8718651ea5a80af82cffa1099075f625eb873fda08')


class _FakeResponse:
    def __init__(self, data):
        self._data = data

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def install_fake_urlopen(monkeypatch, answers):
    """answers: {url: bytes} or {url: Exception} to raise instead of answering."""
    def _open(url, timeout=None):  # noqa: ARG001 - matches urllib.request.urlopen's signature
        answer = answers.get(url, FileNotFoundError('no fake answer for %s' % url))
        if isinstance(answer, BaseException):
            raise answer
        return _FakeResponse(answer)
    monkeypatch.setattr(analog_mod.urllib.request, 'urlopen', _open)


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
    assert r['ok'] and r['version'] == analog_mod.FALLBACK_TAG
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
    base = tmp_path / 'base'
    base.mkdir()
    api = make_api()
    pkg_root = api._ensure_package(base, fixture.as_uri(), digest)
    assert (pkg_root / '_oneclick' / 'launcher.ps1').is_file()
    assert (base / 'pkg.zip').is_file()
    assert (base / 'pkg.sha256').read_text(encoding='utf-8').strip() == digest

    # a second call must not need the network at all: break the URL and confirm it still works from the cache
    pkg_root2 = api._ensure_package(base, 'file:///does/not/exist.zip', digest)
    assert pkg_root2 == pkg_root


def test_ensure_package_rejects_a_sha256_mismatch(tmp_path):
    fixture = tmp_path / 'fixture.zip'
    _build_fixture_zip(fixture)
    base = tmp_path / 'base'
    base.mkdir()
    with pytest.raises(RuntimeError, match='SHA-256'):
        make_api()._ensure_package(base, fixture.as_uri(), 'f' * 64)   # does not match the fixture
    assert not (base / 'pkg.zip').exists()
    assert not (base / 'pkg.zip.tmp').exists()


# -- _manifest: fetched fresh every run, verified against ANALOG_MANIFEST_PUBKEY, no network = offline fallback ----

def test_manifest_accepts_a_good_signature(monkeypatch):
    monkeypatch.setattr(analog_mod, 'ANALOG_MANIFEST_PUBKEY', TEST_PUBKEY)
    install_fake_urlopen(monkeypatch, {analog_mod.MANIFEST_URL: TEST_MANIFEST_BYTES,
                                        analog_mod.MANIFEST_SIG_URL: TEST_SIG})
    info = make_api()._manifest()
    assert info['tag'] == 'v9.9.9-test' and info['sha256'] == 'b' * 64
    assert info != analog_mod.AnalogApi._fallback_manifest()


def test_manifest_rejects_a_bad_signature(monkeypatch):
    monkeypatch.setattr(analog_mod, 'ANALOG_MANIFEST_PUBKEY', TEST_PUBKEY)
    bad_sig = bytes([TEST_SIG[0] ^ 1]) + TEST_SIG[1:]
    install_fake_urlopen(monkeypatch, {analog_mod.MANIFEST_URL: TEST_MANIFEST_BYTES,
                                        analog_mod.MANIFEST_SIG_URL: bad_sig})
    with pytest.raises(RuntimeError, match='signature'):
        make_api()._manifest()


def test_manifest_rejects_a_signature_for_a_different_message(monkeypatch):
    monkeypatch.setattr(analog_mod, 'ANALOG_MANIFEST_PUBKEY', TEST_PUBKEY)
    tampered = TEST_MANIFEST_BYTES.replace(b'v9.9.9-test', b'v9.9.9-evil')
    install_fake_urlopen(monkeypatch, {analog_mod.MANIFEST_URL: tampered,
                                        analog_mod.MANIFEST_SIG_URL: TEST_SIG})
    with pytest.raises(RuntimeError, match='signature'):
        make_api()._manifest()


def test_manifest_falls_back_when_the_fetch_itself_fails(monkeypatch):
    monkeypatch.setattr(analog_mod, 'ANALOG_MANIFEST_PUBKEY', TEST_PUBKEY)
    install_fake_urlopen(monkeypatch, {})   # neither URL answers: no network at all
    info = make_api()._manifest()
    assert info == analog_mod.AnalogApi._fallback_manifest()
    assert info['tag'] == analog_mod.FALLBACK_TAG


def test_run_asks_for_a_ggl_update_when_the_manifest_needs_a_newer_one(monkeypatch):
    api = make_api()
    monkeypatch.setattr(api, '_manifest', lambda: dict(TEST_MANIFEST, min_ggl_version='99.0.0'))
    monkeypatch.setattr(analog_mod.AnalogApi, '_ggl_version', staticmethod(lambda: '1.6.9'))
    monkeypatch.setattr(api, '_ensure_package', lambda *a: pytest.fail('must not download: version check must run first'))
    api._run()
    r = api.status()
    assert r['state'] == 'needs_update'
    assert '99.0.0' in r['text'] and 'v9.9.9-test' in r['text']


# -- stop(): signal the live run first, never race it with a second stop (HWQ-GGL-ANALOG-BUTTON-1, 12.12,
# real Goggles 3: a separate stop while the start was still alive lost the lock race and left "NOT FULLY RESTORED")

def test_rc_2_is_plain_words_not_an_exit_code():
    assert 'No video' in analog_mod.RC_TEXT[2]
    assert 'exit code' not in analog_mod.RC_TEXT[2]


def _write_summary(run_dir, text):
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / 'summary.txt').write_text(text, encoding='utf-8')


def test_restore_status_reads_the_runs_own_summary(tmp_path):
    api = make_api()
    restored = tmp_path / 'restored'; _write_summary(restored, 'blah\nRESTORED: ok\n')
    mixed = tmp_path / 'mixed'; _write_summary(mixed, 'blah\n!!! NOT FULLY RESTORED\n')
    empty = tmp_path / 'empty'; empty.mkdir()
    assert api._restore_status(restored) == 'restored'
    assert api._restore_status(mixed) == 'not_restored'
    assert api._restore_status(empty) == 'unknown'
    assert api._restore_status(None) == 'unknown'


def test_final_text_never_says_back_to_normal_without_a_confirmed_restore(tmp_path):
    api = make_api()
    mixed = tmp_path / 'mixed'; _write_summary(mixed, '!!! NOT FULLY RESTORED\n')
    state, text = api._final_text_and_state(mixed)
    assert state == 'error'
    assert 'off and on' in text.lower()
    assert 'back to normal' not in text.lower()

    unknown_with_rc2 = tmp_path / 'no-summary'; unknown_with_rc2.mkdir()
    state, text = api._final_text_and_state(unknown_with_rc2, rc=2)
    assert state == 'error'
    assert 'No video' in text and 'off and on' in text.lower()

    restored = tmp_path / 'restored'; _write_summary(restored, 'RESTORED: ok\n')
    (restored / 'RESULT.txt').write_text('How it ended: all good.', encoding='utf-8')
    state, text = api._final_text_and_state(restored, rc=2)
    assert state == 'done' and text == 'How it ended: all good.'


def test_read_child_pid(tmp_path):
    api = make_api()
    d = tmp_path / 'r'; d.mkdir(); (d / '.child.pid').write_text('21944\n', encoding='utf-8')
    assert api._read_child_pid(d) == 21944
    bad = tmp_path / 'bad'; bad.mkdir(); (bad / '.child.pid').write_text('not-a-pid', encoding='utf-8')
    assert api._read_child_pid(bad) is None
    assert api._read_child_pid(tmp_path / 'missing') is None
    assert api._read_child_pid(None) is None


def test_pid_alive_reads_tasklist_and_defaults_to_alive_when_unsure(monkeypatch):
    api = make_api()
    import types as _types

    monkeypatch.setattr(analog_mod.subprocess, 'run',
                        lambda *a, **k: _types.SimpleNamespace(stdout='python.exe  21944 Console  1  10,000 K'))
    assert api._pid_alive(21944) is True

    monkeypatch.setattr(analog_mod.subprocess, 'run',
                        lambda *a, **k: _types.SimpleNamespace(stdout='INFO: No tasks running.'))
    assert api._pid_alive(21944) is False

    def _raise(*a, **k):
        raise OSError('no tasklist')
    monkeypatch.setattr(analog_mod.subprocess, 'run', _raise)
    assert api._pid_alive(21944) is True   # unsure: never treat a possibly-live run as dead


def test_clear_stale_lock_only_touches_a_dead_runs_lock(tmp_path, monkeypatch):
    api = make_api()
    lock_dir = tmp_path / 'lock'; lock_dir.mkdir()
    (lock_dir / 'owner').write_text('analog v0.3.1 start, pid 21944', encoding='utf-8')
    paths = {'lock_dir': lock_dir}

    monkeypatch.setattr(api, '_pid_alive', lambda pid: True)
    api._clear_stale_lock(paths, 21944)
    assert lock_dir.is_dir()   # still live: untouched

    monkeypatch.setattr(api, '_pid_alive', lambda pid: False)
    api._clear_stale_lock(paths, 21944)
    assert not lock_dir.exists()   # confirmed dead: cleared


def test_stop_signals_the_live_run_and_never_races_it_with_a_second_stop(tmp_path, monkeypatch):
    api = make_api()
    run_dir = tmp_path / 'run'; run_dir.mkdir()
    (run_dir / '.child.pid').write_text('21944', encoding='utf-8')
    api._paths = {'launcher': tmp_path / 'launcher.ps1', 'tools_dir': tmp_path, 'runs_dir': tmp_path,
                 'lock_dir': tmp_path / 'lock'}
    api._run_dir = run_dir

    monkeypatch.setattr(api, '_pid_alive', lambda pid: True)
    signalled = []
    def _signal(pid):
        signalled.append(pid)
        _write_summary(run_dir, 'RESTORED: ok\n')   # as the start script's own EXIT trap would, after the signal
        return True
    monkeypatch.setattr(api, '_signal_graceful_stop', _signal)
    monkeypatch.setattr(api, '_wait_for_terminal', lambda run_dir, timeout_s: run_dir)

    def _must_not_run(paths):
        raise AssertionError('a second, separate stop must not run while the start pid is still alive')
    monkeypatch.setattr(api, '_run_direct_stop', _must_not_run)

    api._stop_now('button')
    assert signalled == [21944]
    assert api.status()['state'] == 'done'
    assert 'RESTORED' not in api.status()['text']   # the plain-words RESULT.txt wording, not the raw summary line


def test_stop_falls_back_to_a_direct_stop_only_once_the_start_pid_is_confirmed_gone(tmp_path, monkeypatch):
    api = make_api()
    run_dir = tmp_path / 'run'; run_dir.mkdir()
    (run_dir / '.child.pid').write_text('21944', encoding='utf-8')
    lock_dir = tmp_path / 'lock'; lock_dir.mkdir()
    api._paths = {'launcher': tmp_path / 'launcher.ps1', 'tools_dir': tmp_path, 'runs_dir': tmp_path,
                 'lock_dir': lock_dir}
    api._run_dir = run_dir

    monkeypatch.setattr(api, '_pid_alive', lambda pid: False)   # the start process has already exited
    stop_dir = tmp_path / 'run-stop'
    _write_summary(stop_dir, '!!! NOT FULLY RESTORED\n')
    monkeypatch.setattr(api, '_run_direct_stop', lambda paths: stop_dir)

    api._stop_now('button')
    assert not lock_dir.exists()                 # the stale lock was cleared, pid confirmed gone first
    st = api.status()
    assert st['state'] == 'error'
    assert 'off and on' in st['text'].lower()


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
