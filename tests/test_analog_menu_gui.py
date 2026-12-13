"""The Analog drawer's two modes (gui/analog_menu_gui.py + shell.html + en.json). Fakes only: no adb, no goggles."""
import json
import re
from pathlib import Path
from types import SimpleNamespace

from gui import analog_menu_gui as g

ROOT = Path(__file__).resolve().parent.parent
EN = json.loads((ROOT / 'gui' / 'ui' / 'i18n' / 'en.json').read_text(encoding='utf-8'))
SHELL = (ROOT / 'gui' / 'ui' / 'shell.html').read_text(encoding='utf-8')


class FakeApi:
    class AnalogMenuError(Exception):
        pass

    def __init__(self, route='menu', fw='01.00.1600', state='not_installed'):
        self.r, self.fw, self.st, self.calls = route, fw, state, []

    def connect(self, adb, serial, log, enable_service_mode=None):
        self.service_mode = enable_service_mode
        return 'adb'

    def default_service_mode(self):
        return 'program-service-mode'

    def route(self, adb):
        return {'route': self.r, 'firmware': self.fw, 'build': 'b', 'incremental': 'i'}

    def status(self, adb):
        return {'state': self.st}

    def install(self, *a):
        self.calls.append('install')
        self.st = 'on_at_power_on'

    def try_ram(self, *a):
        self.calls.append('try_ram')
        self.st = 'temporary_until_power_off'

    def uninstall(self, *a):
        self.calls.append('uninstall')
        self.st = 'not_installed'

    def boot_off(self, *a):
        self.calls.append('boot_off')

    def boot_on(self, *a):
        self.calls.append('boot_on')


def call(action, ack, api, busy=False):
    return g.run(action, ack, lambda: busy, api=api)


def test_both_modes_render_three_lines_each():
    for mode in ('temp', 'perm'):
        assert 'id="am-%s"' % mode in SHELL
        for part in ('what', 'risk', 'undo'):
            key = 'shell.analog_%s_%s' % (mode, part)
            assert 'data-i18n="%s"' % key in SHELL and EN[key], key
    assert EN['shell.analog_temp_t'].startswith('Temporary') and EN['shell.analog_perm_t'].startswith('Permanent')
    assert 'wiped when you switch the goggles off' in EN['shell.analog_temp_risk']
    assert 'BACK' in EN['shell.analog_perm_undo'] and 'Remove' in EN['shell.analog_perm_undo']


def test_every_new_key_is_in_the_inline_table():
    m = re.search(r'<script type="application/json" id="i18n-en">(.*?)</script>', SHELL, re.S)
    assert json.loads(m.group(1)) == EN
    for k in re.findall(r"ggl\.t\('(shell\.analog_[a-z_0-9]+)'", SHELL):
        assert k in EN, k
    for k in ('not_installed', 'on_at_power_on', 'installed_not_at_power_on', 'paused_after_failed_starts', 'turned_off',
              'temporary_until_power_off', 'leftovers'):
        assert 'shell.analog_state_' + k in EN


def test_no_overclaim_words():
    text = ' '.join(v for k, v in EN.items() if k.startswith('shell.analog_')).lower()
    assert 'fully reversible' not in text and 'no root' not in text


def test_firmware_gating_1600():
    """1600: Temporary is tinkerglass in the goggles' memory (kind 'ram'), Permanent is the install."""
    r = call('read', False, FakeApi('menu'))
    assert r['ok'] and r['modes']['permanent']['available'] and r['modes']['temporary']['available']
    assert r['modes']['temporary']['kind'] == 'ram'


def test_unknown_firmware_offers_neither():
    r = call('read', False, FakeApi('unsupported', None))
    assert not r['modes']['temporary']['available'] and not r['modes']['permanent']['available']
    assert r['modes']['temporary']['kind'] is None and r['state'] == 'not_installed'


def test_firmware_gating_1400():
    r = call('read', False, FakeApi('pc', '01.00.1400'))
    assert r['modes']['temporary']['available'] and not r['modes']['permanent']['available']
    assert r['modes']['temporary']['kind'] == 'pc'         # v0.4 from this PC; no write from this panel
    assert r['modes']['permanent']['yours'] == '01.00.1400' and r['modes']['permanent']['needs'] == '01.00.1600'


def test_permanent_refused_on_1400_even_when_asked():
    api = FakeApi('pc', '01.00.1400')
    r = call('install', True, api)
    assert not r['ok'] and r['code'] == 'firmware' and '01.00.1400' in r['text'] and api.calls == []


def test_writes_need_the_tick_and_no_session():
    api = FakeApi()
    assert call('install', False, api)['code'] == 'risk'
    assert call('install', True, api, busy=True)['code'] == 'busy'
    assert call('bogus', True, api)['code'] == 'unknown' and api.calls == []


def test_install_remove_and_boot_actions():
    api = FakeApi()
    assert call('install', True, api)['state'] == 'on_at_power_on'
    assert call('boot_off', True, api)['ok'] and call('boot_on', True, api)['ok']
    assert call('remove', True, api)['state'] == 'not_installed'
    assert api.calls == ['install', 'boot_off', 'boot_on', 'uninstall']


def test_plain_error_text_passes_through():
    api = FakeApi()

    def boom(*a, **k):
        raise api.AnalogMenuError('adb does not see the goggles')
    api.connect = boom
    r = call('read', False, api)
    assert not r['ok'] and r['text'] == 'adb does not see the goggles'


def test_community_api_wraps_ok_and_fail(monkeypatch):
    from gui import community
    api = community.CommunityApi(SimpleNamespace(busy=lambda: False), lambda *a: None)
    monkeypatch.setattr(g, 'run', lambda *a, **k: {'ok': False, 'code': 'risk', 'text': 't'})
    assert api.analog_menu('install', False) == {'ok': False, 'error': {'code': 'risk', 'text': 't'}}
    monkeypatch.setattr(g, 'run', lambda *a, **k: {'ok': True, 'state': 'x'})
    assert api.analog_menu('read', False) == {'ok': True, 'state': 'x'}


def test_window_reaches_service_mode_through_the_program():
    """Stock 1600 goggles answer adb only in service mode: the window passes the program's own path to connect."""
    api = FakeApi()
    r = g.run('read', None, lambda: False, api=api)
    assert r['ok'] and api.service_mode == 'program-service-mode'


def test_temporary_on_1600_try_and_end():
    api = FakeApi()
    assert call('try', False, api)['code'] == 'risk' and api.calls == []
    assert call('try', True, api)['state'] == 'temporary_until_power_off'
    assert call('end', True, api)['state'] == 'not_installed'
    assert api.calls == ['try_ram', 'uninstall']


def test_temporary_in_memory_refused_on_1400():
    api = FakeApi('pc', '01.00.1400')
    r = call('try', True, api)
    assert not r['ok'] and r['code'] == 'firmware' and "memory needs firmware 01.00.1600" in r['text']
    assert '01.00.1400' in r['text'] and api.calls == []


def test_temporary_card_has_its_own_tick_and_buttons():
    """Each card sends its own tick: the Temporary buttons never ride on the Permanent consent, or the other way."""
    ram = SHELL[SHELL.index('id="am-temp-ram"'):SHELL.index('id="am-perm"')]
    assert 'id="am-temp-consent"' in ram and 'data-am="try"' in ram and 'data-am="end"' in ram
    assert 'id="am-consent"' not in ram
    assert "btn.closest('.anamode').querySelector('input[type=checkbox]')" in SHELL
    assert EN['shell.analog_temp_consent'] and EN['shell.analog_temp_try'] and EN['shell.analog_temp_end']
    for k in ('shell.analog_temp_what', 'shell.analog_temp_risk'):
        assert '01.00.1600' in EN[k], k
    assert '/data/tinkerglass' in EN['shell.analog_temp_risk'] and 'End' in EN['shell.analog_temp_undo']
