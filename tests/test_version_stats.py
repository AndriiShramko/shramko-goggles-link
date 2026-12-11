"""169-stats: the anonymous version statistics switch (gui/stats.py), off by default.

Owner 11.12.2026: "see who updated, from which version to which", opt-in, AGGREGATE only. The site's contract
(drony-bydgoszcz api/server.py parse_version_ping): POST /api/version, JSON <= 1024 bytes, only event / version /
previous / first / platform / lang. These tests never open a socket: the opener is a fake that records the request.
"""
import json
import threading
import urllib.error

import pytest

from gui import host, i18n
from gui import home as home_mod
from gui import stats

ALLOWED = {'event', 'version', 'previous', 'first', 'platform', 'lang'}


class _Resp:
    status = 200

    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


class _Opener:
    """urllib.request.urlopen's place: records (request, timeout); raises `exc` or waits for `gate` when given."""

    def __init__(self, exc=None, gate=None):
        self.calls, self.exc, self.gate, self.resp = [], exc, gate, _Resp()

    def __call__(self, req, timeout=None):
        self.calls.append((req, timeout))
        if self.gate is not None:
            self.gate.wait(10)
        if self.exc is not None:
            raise self.exc
        return self.resp

    def body(self, i=0):
        return json.loads(self.calls[i][0].data.decode('ascii'))


def _window(base, **kv):
    def change(d):
        d['window'] = dict(d.get('window') or {}, **kv)
    assert i18n._settings().update(change, i18n.settings_path(base))


def _run(base, opener, version='1.6.9', argv=(), lang='pl', log=None):
    th = stats.begin(list(argv), version=version, lang=lang, platform_word='windows-x64', base=base,
                     opener=opener, log=log if log is not None else (lambda _l: None))
    if th is not None:
        th.join(10)
        assert not th.is_alive()
    return th


def test_switch_off_sends_nothing_and_writes_nothing(tmp_path):
    opener = _Opener()
    _run(tmp_path, opener)                                   # no settings file at all: off
    assert opener.calls == []
    assert not i18n.settings_path(tmp_path).exists()         # off: not even the versions are recorded
    _window(tmp_path, stats=False, last_version='1.6.7')
    before = i18n.settings_path(tmp_path).read_bytes()
    _run(tmp_path, opener, version='1.6.9')
    assert opener.calls == []
    assert i18n.settings_path(tmp_path).read_bytes() == before
    _window(tmp_path, stats='yes')                           # anything but true is off
    _run(tmp_path, opener)
    assert opener.calls == []
    assert stats.enabled(tmp_path) is False


@pytest.mark.parametrize('how', ['flag', 'env'])
def test_no_update_check_means_no_ping_even_when_on(tmp_path, monkeypatch, how):
    _window(tmp_path, stats=True)
    opener = _Opener()
    argv = ['--gui']
    if how == 'flag':
        argv.append('--no-update-check')
    else:
        monkeypatch.setenv('SHRAMKO_NO_UPDATE_CHECK', '1')
    assert _run(tmp_path, opener, argv=argv) is None          # no thread at all
    assert opener.calls == []
    assert 'last_version' not in i18n.read_settings(tmp_path)


def test_on_and_same_version_sends_the_startup_body_exactly(tmp_path):
    _window(tmp_path, stats=True, last_version='1.6.9', first_version='1.6.7')
    opener, lines = _Opener(), []
    _run(tmp_path, opener, log=lines.append)
    assert len(opener.calls) == 1
    req, timeout = opener.calls[0]
    assert req.full_url == 'https://drony-bydgoszcz.flyreelstudio.eu/api/version'
    assert req.get_method() == 'POST' and timeout == 4
    assert req.get_header('Content-type') == 'application/json'
    assert req.data == b'{"event":"startup","version":"1.6.9","platform":"windows-x64","lang":"pl"}'
    assert opener.resp.closed
    assert lines == ['version stats: sent startup 1.6.9 (HTTP 200)']
    w = i18n.read_settings(tmp_path)
    assert (w['last_version'], w['first_version'], w['stats']) == ('1.6.9', '1.6.7', True)


def test_first_start_with_the_switch_on_is_a_startup_and_records_both_versions(tmp_path):
    stats.save_enabled(True, tmp_path)
    opener = _Opener()
    _run(tmp_path, opener, version='1.6.9')
    assert opener.body() == {'event': 'startup', 'version': '1.6.9', 'platform': 'windows-x64', 'lang': 'pl'}
    w = i18n.read_settings(tmp_path)
    assert (w['last_version'], w['first_version']) == ('1.6.9', '1.6.9')


def test_on_and_new_version_sends_one_update_with_previous_and_first(tmp_path):
    _window(tmp_path, stats=True, last_version='1.6.8', first_version='1.6.5', language='uk')
    opener = _Opener()
    _run(tmp_path, opener, version='1.6.9', lang='uk')
    assert len(opener.calls) == 1
    assert opener.calls[0][0].data == (b'{"event":"update","version":"1.6.9","previous":"1.6.8","first":"1.6.5",'
                                       b'"platform":"windows-x64","lang":"uk"}')
    w = i18n.read_settings(tmp_path)
    assert (w['last_version'], w['first_version'], w['language']) == ('1.6.9', '1.6.5', 'uk')   # other keys stay
    _run(tmp_path, opener, version='1.6.9', lang='uk')       # the next start of the same version: a startup
    assert opener.body(1)['event'] == 'startup' and 'previous' not in opener.body(1)


@pytest.mark.parametrize('window,version', [
    ({'stats': True}, '1.6.9'),
    ({'stats': True, 'last_version': '1.6.8', 'first_version': '1.6.5'}, '1.6.9'),
    ({'stats': True, 'last_version': '1.6.9', 'user_id': 'secret', 'machine': 'PC-ANDRII'}, '1.6.9'),
])
def test_the_body_has_only_the_allowed_keys_and_fits_1024_bytes(tmp_path, window, version):
    _window(tmp_path, **window)
    opener = _Opener()
    _run(tmp_path, opener, version=version, lang='zh-Hans')
    raw = opener.calls[0][0].data
    body = json.loads(raw)
    assert len(raw) <= 1024 and set(body) <= ALLOWED, body
    assert body['lang'] == 'zh'                               # the site's LANG_RE takes xx or xx-YY
    assert b'secret' not in raw and b'PC-ANDRII' not in raw


def test_encode_drops_unknown_keys_and_refuses_an_oversize_body():
    assert stats.encode({'event': 'startup', 'version': '1.6.9', 'host': 'PC', 'time': '12:00', 'lang': ''}) == \
        b'{"event":"startup","version":"1.6.9"}'
    assert stats.encode({'event': 'startup', 'version': '1.6.9', 'lang': 'x' * 1100}) is None
    assert stats.plan('1' * 41, {}) == (None, {})              # longer than the site keeps: nothing is sent


def test_a_network_error_is_one_log_line_and_the_window_still_starts(tmp_path):
    _window(tmp_path, stats=True, last_version='1.6.8')
    lines = []
    opener = _Opener(exc=urllib.error.URLError('offline'))
    th = _run(tmp_path, opener, log=lines.append)
    assert th is not None and len(opener.calls) == 1
    assert lines == ['version stats: not sent (URLError)']
    assert i18n.read_settings(tmp_path)['last_version'] == '1.6.9'     # no retry at the next start


def test_begin_never_waits_for_the_network(tmp_path):
    _window(tmp_path, stats=True)
    gate = threading.Event()
    opener = _Opener(gate=gate)
    th = stats.begin([], version='1.6.9', lang='en', platform_word='', base=tmp_path, opener=opener,
                     log=lambda _l: None)
    try:
        assert th is not None and th.daemon and th.name == 'version-stats'
        assert th.is_alive() or opener.calls                  # returned while the request may still be open
    finally:
        gate.set()
        th.join(10)
    assert opener.body() == {'event': 'startup', 'version': '1.6.9', 'lang': 'en'}   # no platform word: not sent


def test_host_start_survives_a_broken_stats_module():
    def boom(_argv):
        raise RuntimeError('broken')
    assert host.start_version_stats(['--gui'], begin=boom) is None


def test_platform_and_language_words_follow_the_site():
    assert stats.platform_name('win32', 'AMD64') == 'windows-x64'
    assert stats.platform_name('win32', 'ARM64') == ''
    assert stats.platform_name('darwin', 'arm64') == 'macos-arm64'
    assert stats.platform_name('linux', 'x86_64') == ''
    assert [stats.lang_code(c) for c in ('pl', 'pt-BR', 'zh-Hans', 'zh-Hant', '', None, 'English')] == \
        ['pl', 'pt-BR', 'zh', 'zh', '', '', '']


class _Busy:
    def busy(self):
        return True


def test_the_window_switch_is_off_by_default_and_saves_any_time(program_settings_file):
    api = home_mod.HomeApi(_Busy(), host.Bus())
    assert api.get_settings()['settings']['stats'] is False
    r = api.set_settings({'stats': True})                     # a session runs: this switch may still change
    assert r['ok'] and r['settings']['stats'] is True
    saved = json.loads(program_settings_file.read_text(encoding='utf-8'))
    assert saved['window']['stats'] is True
    bad = api.set_settings({'stats': 'yes'})
    assert not bad['ok'] and bad['error']['code'] == 'invalid'
    assert api.set_settings({'stats': False})['settings']['stats'] is False
