"""Lane 171-analog stage 6b-2: the Analog FPV panel in shell.html (spec 171-analog-panel.md A1-A5, A7 "DOM" and "i18n").
The A2 fixture table (tests/fixtures/analog/a2_rows.json, the same one gui/analog.py choose_row is tested with) drives a
DOM test in headless Edge: per row at most one primary button, it is the row's primary, exactly one link out. Static
checks: textContent only, no doors, banned words in the built-in English, every row/state/code has its English, the
removed keys are gone in all 8 languages. No goggles, no adb, no network."""
import http.server
import json
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from gui import analog as an
from gui import analog_channel as ch
from gui import community
from test_gui_ui_rules import SHELL, UI

HERE = Path(__file__).resolve().parent
A2 = json.loads((HERE / 'fixtures' / 'analog' / 'a2_rows.json').read_text(encoding='utf-8'))['cases']
EN = json.loads((UI / 'i18n' / 'en.json').read_text(encoding='utf-8'))
LANGS = sorted((UI / 'i18n').glob('*.json'))
SRC = SHELL.read_text(encoding='utf-8')
PANEL = SRC[SRC.index('<div class="anawrap" id="analog" hidden>'):SRC.index('<!-- i18n-en:begin -->')]
SCRIPT = SRC[SRC.index('  // ---- lane 171-analog (1.7.1): the Analog FPV panel.'):
             SRC.index('  // 1.6.8: the Analog FPV item of Being built now')]
from page_browser import BROWSER as EDGE, SKIP as NO_BROWSER  # noqa: E402 - Chrome; Edge only when GGL_TEST_BROWSER=edge
FAKE = HERE / 'analog_panel_fake_api.js'
REMOVED = ('shell.analog_status', 'shell.analog_title', 'shell.analog_what', 'shell.analog_honest', 'shell.analog_now',
           'shell.analog_r1', 'shell.analog_r2', 'shell.analog_r3', 'shell.analog_line', 'shell.analog_help',
           'shell.analog_help_lead', 'shell.analog_h1', 'shell.analog_h4', 'shell.analog_open_repo',
           'shell.analog_issues', 'shell.analog_join', 'shell.analog_small', 'shell.analog_links_failed',
           'shell.analog_video', 'shell.analog_page', 'shell.analog_line_t', 'shell.analog_h2_t')
BANNED = re.compile(r'(?i)release page|unzip|git bash|01\.00\.|selinux|service mode|download (?:it|the zip)'
                    r'|/vendor|/data/|/cache/|/system')
ACTS = {'boot_switch': ('boot_on', 'boot_off')}


def _acts():
    return set(re.findall(r'data-act="([a-z_]+)"', PANEL))


# -- static: the page ----------------------------------------------------------------------------------------------------
def test_every_row_primary_and_action_of_the_a2_table_has_its_button():
    have = _acts()
    for c in A2:
        for a in ([c['primary']] if c['primary'] else []) + c.get('actions', []):
            assert set(ACTS.get(a, (a,))) <= have, (c['name'], a)
    assert ' run"' not in PANEL and 'class="barbtn run' not in PANEL     # the primary is the script's, one per row


def test_exactly_one_link_out_and_no_doors():
    assert PANEL.count('data-ext') == 1 and 'id="ana-more" data-ext' in PANEL
    for bad in ('<a ', 'data-door', 'data-media', 'href="http'):
        assert bad not in PANEL, bad
    for bad in ('community.open', 'window.open', 'build_with_us', 'location.href'):
        assert bad not in SCRIPT, bad
    assert SCRIPT.count("anaCall('more')") == 1
    assert not hasattr(community, 'ANALOG_DOORS') and not hasattr(community, 'ANALOG_MEDIA')
    r = community.CommunityApi(None, None).build_with_us('')
    assert 'analog' not in r and 'analog_media' not in r
    for gone in ('analog_contributing', 'analog_roadmap', 'analog_video', 'analog_page'):
        assert gone not in community.LINKS, gone


def test_the_panel_script_writes_text_only():
    for bad in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write', 'eval(', 'new Function'):
        assert bad not in SCRIPT, bad
    assert 'textContent' in SCRIPT


# -- static: the English -------------------------------------------------------------------------------------------------
def test_every_row_banner_state_and_code_has_its_english():
    keys = set()
    for c in A2:
        keys.add('analog.row.' + c['row'])
    keys |= {'analog.row.goggles3_nosize', 'analog.row.internet_once_nosize', 'analog.row.unfinished_remove',
             'analog.row.other_goggles_n3', 'analog.banner.check_failed', 'analog.banner.offline'}
    keys |= {'analog.state.' + s for s in ('checking', 'downloading', 'verifying', 'starting', 'writing', 'removing',
                                          'working', 'installed', 'stopping', 'restored', 'still_working',
                                          'not_as_declared', 'error', 'power_cycle')}
    keys |= {'analog.code.' + c for c in an.CLI_REFUSALS + ('cancelled', 'update_timeout', 'busy', 'consent',
                                                            'not_checked', 'changed', 'usb', 'status', 'package',
                                                            'arguments', 'serial', 'other', 'no_panel')}
    keys |= {'analog.last.' + k for k in ('said', 'state', 'usb', 'stock_now', 'left', 'power_cycle')}
    keys |= {'analog.update.step1', 'analog.update.step2', 'analog.writes.dcim', 'py.stream.analog_busy',
             'py.stream.analog_after_try', 'analog.help_prompt'}
    assert sorted(k for k in keys if not EN.get(k)) == []
    assert '{size}' in EN['analog.row.goggles3'] and '{reason}' in EN['analog.row.installed_withdrawn']
    assert EN['analog.update.step1'] == 'Step 1 of 2: removing {old}...'
    for k in ('analog.label', 'analog.channel.band', 'analog.channel.channel', 'analog.channel.note', 'analog.code.channel'):
        assert k not in EN, k                                   # 6b-1 item 4: no channel picker


def test_the_backup_folder_gets_its_own_line_in_the_writes_list():
    # lead decision D1 (14.12): analog v0.5.2-alpha keeps its backup in /data/shramko-analog; the panel's list of
    # places it may write shows that folder (the declared path) with this line under it, in words without paths
    # (BANNED: no goggles path in a panel text)
    text = EN.get('analog.writes.backup', '')
    assert 'Remove' in text and not BANNED.search(text)
    m = re.search(r"const notes = (.*?);\n\s*anaFill\(ul, writes\.concat\(notes\)\);", SRC, re.S)
    assert m, 'writes list notes not found'
    assert "ggl.t('analog.writes.dcim')" in m.group(1) and "ggl.t('analog.writes.backup')" in m.group(1)
    rx = re.search(r"/\^(\\/data\\/shramko-analog\(\\/\|\$\))/\.test\(w\)", m.group(1))
    assert rx, 'backup folder test not found'
    py = re.compile('^' + rx.group(1).replace('\\/', '/'))
    assert py.search('/data/shramko-analog/') and py.search('/data/shramko-analog')
    assert not py.search('/data/shramko-analog-x/') and not py.search('/data/local/shramko-analog/')
    assert not py.search('/data/local/tmp/') and not py.search('/data/')


def test_the_built_in_english_has_no_banned_words_and_says_the_two_rules():
    texts = {k: v for k, v in EN.items() if k.startswith('analog.')}
    assert len(texts) > 150
    bad = {k: v for k, v in texts.items() if BANNED.search(v) and k != 'analog.writes.dcim'}
    assert bad == {}
    assert 'off and on' in EN['analog.state.restored'] and 'off and on' in EN['analog.try_undo']
    assert 'firmware update' in EN['analog.state.installed'] and 'firmware update' in EN['analog.row.installed']
    # owner 15.12.2026 (1.7.3): flying with it is fine; no "bench only" / "never fly" in the panel, in any language
    for k in ('analog.before1', 'analog.help_prompt', 'analog.try_consent', 'analog.disclaimer', 'analog.chip',
              'analog.chip_none', 'analog.use_fallback'):
        assert not re.search(r'never fly|bench|props off', EN[k], re.I), (k, EN[k])
    assert 'https:' not in EN['analog.help_prompt']


def test_the_removed_keys_are_gone_in_every_language_and_no_language_has_a_key_en_lacks():
    for p in LANGS:
        d = json.loads(p.read_text(encoding='utf-8'))
        assert [k for k in REMOVED if k in d] == [], p.name
        assert sorted(set(d) - set(EN)) == [], p.name
        stale = [k for k in d if k.startswith('shell.analog_') and ('"%s"' % k) not in SRC.split('<!-- i18n-en:begin -->')[0]]
        assert stale == [], (p.name, stale)


# -- Python: what the page gets ------------------------------------------------------------------------------------------
def _builtin_view(tmp_path):
    def offline(url, timeout=None):
        raise OSError('offline')
    serial1 = Path(__file__).resolve().parent / 'fixtures' / 'analog' / 'channel_serial1.json'   # D1: built-in is s2
    return ch.ChannelStore(tmp_path, urlopen=offline, adb_version='37.0.3-16887417', ggl_version='1.7.1',
                           builtin_path=serial1).refresh()


def _bare_api(view, opened):
    api = an.AnalogApi.__new__(an.AnalogApi)
    api._view, api._read, api._open = view, None, (lambda url: opened.append(url) or True)
    return api


def test_news_carries_the_six_limits_lines_of_the_newest_firmware_and_more_opens_only_the_analog_repo(tmp_path):
    opened = []
    api = _bare_api(_builtin_view(tmp_path), opened)
    n = api._news()
    assert n['version'] == 'v0.5.1-alpha' and n['fw_name'] == '01.00.1600' and len(n['limits']) == 6
    assert n['headline'] and n['date'] == '2026-12-13' and n['source'] == 'builtin'
    r = api.more()
    assert r['ok'] and opened == [r['url']] and r['url'].startswith(ch.ANALOG_REPO_URL + '/')
    api._read = {'ok': True, 'known': True, 'fw_name': 'X', 'main': {'version': 'v9', 'notes_url': 'https://example.com/'}}
    assert api._news()['version'] == 'v9' and api.more()['url'] == ch.ANALOG_REPO_URL     # a foreign notes_url: the repo
    api._open = lambda url: False
    assert api.more()['ok'] is False
    assert _bare_api(None, opened)._news() is None


# -- in the window: headless Edge, driven by the A2 table ------------------------------------------------------------------
def _snap(case, news):
    f = case['facts']
    return {'state': 'idle', 'still_working': False, 'step': None, 'last_code': None, 'last': None,
            'row': an.choose_row(f), 'news': news, 'read': f.get('read')}


def _serve(tmp_path, preamble):
    ui = tmp_path / 'ui'
    shutil.copytree(UI, ui)
    shutil.copy(FAKE, ui / 'fake.js')
    shell = (ui / 'shell.html').read_text(encoding='utf-8')
    assert '<script>\n(function(){' in shell
    (ui / 'shell.html').write_text(shell.replace('<script>\n(function(){', '<script>' + preamble + '</script>'
                                                 '<script src="fake.js"></script>\n<script>\n(function(){', 1),
                                   encoding='utf-8')
    handler = type('Quiet', (http.server.SimpleHTTPRequestHandler,), {'log_message': lambda *a: None})
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), lambda *a, **k: handler(*a, directory=str(ui), **k))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, 'http://127.0.0.1:%d/shell.html' % srv.server_address[1]


def _edge(tmp_path, cases, size='1280,900'):
    """Show `cases` ([{name, snap}]) in the real shell.html in headless Edge at window `size`; the harness output."""
    srv, url = _serve(tmp_path, 'window.CASES = %s;' % json.dumps(cases).replace('</', '<\\/'))
    try:
        r = subprocess.run([EDGE, '--headless=new', '--disable-gpu', '--user-data-dir=' + str(tmp_path / 'edge'),
                            '--window-size=' + size, '--virtual-time-budget=15000', '--dump-dom', url],
                           capture_output=True, timeout=120, text=True, encoding='utf-8', errors='replace')
    finally:
        srv.shutdown()
    m = re.search(r'<pre id="analog-out">(.*?)</pre>', r.stdout, re.S)
    assert m, 'no harness output: ' + r.stdout[-400:] + r.stderr[-400:]
    out = json.loads(m.group(1).replace('&quot;', '"').replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>'))
    assert 'error' not in out and out['open'], out
    return out


def test_the_keep_card_comes_first_and_try_follows_as_the_plain_second_choice():
    # T17-4 (owner 17.12): the permanent install (Keep) is the default offer; Try without installing follows it
    keep, try_ = PANEL.index('id="ana-keep"'), PANEL.index('id="ana-try"')
    assert keep < PANEL.index('data-act="install"') < try_ < PANEL.index('data-act="start"')
    assert 'class="anacard alt" id="ana-try"' in PANEL
    both = next(c for c in A2 if c['row'] == 'ready' and 'install' in c.get('actions', []))
    assert an.choose_row(both['facts'])['primary'] == 'install' and both['primary'] == 'install'
    only_try = next(c for c in A2 if c['row'] == 'ready' and 'install' not in c.get('actions', []))
    assert an.choose_row(only_try['facts'])['primary'] == 'start'      # Keep not allowed (offline): Try is the offer
    # the Keep gate stays: Install sends its own consent box, Try its own; nothing else is pressed for the person
    assert "install: () => anaCall('install', [$('ana-keep-consent').checked])" in SCRIPT
    assert "start: () => anaCall('start', [null, $('ana-try-consent').checked])" in SCRIPT
    assert 'Remove' in EN['analog.keep_t'] and 'without installing' in EN['analog.try_t']


def test_in_a_680px_window_keep_is_first_and_install_is_in_view_without_scrolling(tmp_path):
    # T17-4: at most the consent box and one button to the permanent install, both in view in a 680 px window
    if not os.path.exists(EDGE):
        pytest.skip(NO_BROWSER)
    news = _bare_api(_builtin_view(tmp_path / 'ch'), [])._news()
    ready = next(c for c in A2 if c['name'] == 'main fw, nothing installed')
    got = _edge(tmp_path, [{'name': ready['name'], 'snap': _snap(ready, news)}], '1100,680')['cases'][0]
    assert got['vh'] <= 680 and got['scrolled'] == 0, got
    assert got['order'] == ['ana-keep', 'ana-try'], got
    assert got['primary'] == ['install'] and 'install' in got['inview'], got
    assert 'start' in got['acts'] and got['primary'] != ['start'], got     # Try stays offered, as the plain choice


def test_in_the_window_each_a2_row_shows_its_text_and_at_most_its_one_primary_button(tmp_path):
    if not os.path.exists(EDGE):
        pytest.skip(NO_BROWSER)
    news = _bare_api(_builtin_view(tmp_path / 'ch'), [])._news()
    out = _edge(tmp_path, [{'name': c['name'], 'snap': _snap(c, news)} for c in A2])
    assert len(out['cases']) == len(A2) == 37        # 171-multi-panel: + 4 rows of the goggles choice
    for c, got in zip(A2, out['cases']):
        want = c['primary']
        assert got['primary'] == ([want] if want else []), (c['name'], got)
        assert want is None or want in got['acts'], (c['name'], got)
        if 'install' in got['acts'] and 'start' in got['acts']:
            assert got['order'] == ['ana-keep', 'ana-try'], (c['name'], got)   # T17-4: Keep first
        assert got['ext'] == 1, (c['name'], got)                       # More on GitHub, the one link out
        assert got['row'] and '{' not in got['row'], (c['name'], got)
        if not an.choose_row(c['facts'])['params'] and c['row'] not in ('goggles3', 'internet_once', 'unfinished'):
            assert got['row'] == EN['analog.row.' + c['row']], (c['name'], got)
        assert got['cards'] == (c['row'] in ('ready', 'ready_older')), (c['name'], got)
        assert got['chip'] == 'v0.5.1-alpha · alpha', got
        not_g3 = c['row'] in ('none', 'two', 'other_goggles', 'other_dji', 'chosen_not_g3', 'chosen_gone', 'adb_other',
                              'no_goggles3')
        assert got['limits'] == (0 if not_g3 else 6), (c['name'], got)  # the six limits lines of the channel
    assert out['opened'] == ['more']                                     # the page passes no address
