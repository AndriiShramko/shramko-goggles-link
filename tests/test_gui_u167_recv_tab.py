"""u167-recv-tab (1.6.7, owner 08.12): the second tab "Goggles -> PC / phone" on Home, research status only. Checked on
the window's files, the Python API (three fixed doors) and the real shell.html in headless Edge with a fake API that
records every call; no goggles. The tab promises nothing, calls no device API and keeps the PC -> goggles tab as it was."""
import http.server
import json
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from gui import community
from gui import jsapi as js
from test_gui_ui_rules import SHELL, UI, parse

EN = json.loads((UI / 'i18n' / 'en.json').read_text(encoding='utf-8'))
from page_browser import BROWSER as EDGE, SKIP as NO_BROWSER  # noqa: E402 - Chrome; Edge only when GGL_TEST_BROWSER=edge
FAKE = Path(__file__).resolve().parent / 'u167_recv_fake_api.js'
REPO = 'https://github.com/AndriiShramko/shramko-goggles-link'
WANT = {'recv_plan': REPO + '/blob/main/docs/goggles-to-device/PLAN.md',
        'recv_prompt': REPO + '/blob/main/docs/goggles-to-device/AGENT_PROMPT.md',
        'recv_issue': REPO + '/issues/229'}
RECV_KEYS = [k for k in EN if k.startswith('shell.recv_')]
RX_KEYS = [k for k in EN if k.startswith('shell.rx_')]          # 181-recv: the working tab's own keys
# 181-recv: 'Goggles → PC' (brand word, arrow, PC) and 'beta' may be the same words as in English in some languages
SAME_AS_EN_OK = {'shell.recv_tab_recv', 'shell.recv_badge'}
# wording that would say the direction works or is supported, or promise a time
CLAIMS = re.compile(r'(?i)\b(?:works?|working|supports?|supported|soon|coming|shortly|upcoming|ready|released?|launch(?:es|ed)?'
                    r'|available)\b|\b(?:19|20)\d\d\b|\bnext (?:week|month|year|version)\b')


def _by_id(root, ident):
    return next(n for n in root.iter() if n.attrs.get('id') == ident)


# ---- the files -----------------------------------------------------------------------------------------------------

def test_the_tabs_are_a_real_tablist_and_the_pc_tab_holds_every_screen():
    root = parse(SHELL)
    bar, pc, recv = _by_id(root, 'tabbar'), _by_id(root, 'tp-pc'), _by_id(root, 'tp-recv')
    assert bar.attrs['role'] == 'tablist' and bar.attrs['data-i18n-aria-label'] == 'shell.recv_tabs_aria'
    tabs = [n for n in bar.iter() if n.attrs.get('role') == 'tab']
    assert [t.attrs['id'] for t in tabs] == ['tab-pc', 'tab-recv']
    assert [t.attrs['aria-controls'] for t in tabs] == ['tp-pc', 'tp-recv']
    assert [t.attrs['aria-selected'] for t in tabs] == ['true', 'false']       # the PC tab is selected at every start
    assert [t.attrs['tabindex'] for t in tabs] == ['0', '-1']
    assert pc.attrs['role'] == recv.attrs['role'] == 'tabpanel'
    assert pc.attrs['aria-labelledby'] == 'tab-pc' and recv.attrs['aria-labelledby'] == 'tab-recv'
    assert 'hidden' in recv.attrs and 'hidden' not in pc.attrs
    assert {s.attrs['id'] for s in pc.iter() if s.tag == 'section'} >= {'scr-home', 'scr-goggles', 'scr-community'}
    assert not any(n.tag == 'section' for n in recv.iter())
    assert [n.text() for n in tabs[1].children if n.tag == 'span'] == ['Goggles \u2192 PC', 'beta']
    assert tabs[0].text() == 'PC \u2192 goggles'


def test_the_tab_is_dark_has_a_focus_ring_and_no_motion():
    text = SHELL.read_text(encoding='utf-8')
    block = text[text.index('/* u167-recv-tab'):text.index('.missing{')]
    assert '.tab:focus-visible{outline:2px solid var(--accent)' in block
    assert 'animation' not in block and 'transition' not in block         # nothing moves, so reduced motion has nothing to drop
    assert re.search(r'#[0-9a-fA-F]{3,6}', block) is None                  # colours come from the theme variables


def test_the_panel_is_the_honest_beta_tab_with_three_doors():
    """181-recv: the research status became the working Goggles -> PC tab (beta); the wording still claims nothing more."""
    root = parse(SHELL)
    panel = _by_id(root, 'tp-recv')
    keys = [v for n in panel.iter() for k, v in n.attrs.items() if k == 'data-i18n' or k.startswith('data-i18n-')]
    assert keys and all(k.startswith(('shell.recv_', 'shell.rx_')) for k in keys), keys
    assert set(keys) <= set(RECV_KEYS) | set(RX_KEYS)
    assert [n.attrs['data-door'] for n in panel.iter() if 'data-door' in n.attrs] == list(community.RECV_DOORS)
    text = ' '.join(EN[k] for k in RECV_KEYS + RX_KEYS)
    assert not CLAIMS.search(text), CLAIMS.search(text).group(0)
    assert EN['shell.recv_badge'] == 'beta'
    # the old research lines said nothing receives video: they are gone, not left to contradict the tab
    assert not [k for k in EN if k.startswith('shell.recv_') and 'receives video' in EN[k]]
    assert 'no re-encode' in EN['shell.rx_lead'] and 'no re-encode' in EN['shell.rx_quality']
    assert 'the goggles decide it' in EN['shell.rx_osd'] and 'we are checking' in EN['shell.rx_osd']
    # 18.12: analog and the goggles' menus checked in service mode (they come through); the row does not rule them
    # out (tests/test_gui_181_recv_live1812.py)
    analog = EN['shell.rx_analog']
    assert 'Analog drones' in analog and 'checked' in analog and 'we are checking' not in analog, analog
    assert not re.search(r"(?i)\bnot\b|\bonly\b|cannot|can't|\bO4\b", analog), analog
    steps = EN['shell.rx_help_steps'].split('\n')
    assert (len(steps) == 5 and '"OTG Wired Connection to Computer"' in steps[1]
            and '"Share Liveview to Mobile Device via Wi-Fi"' in steps[2]), steps


RECV_LANGS = ['ru', 'uk', 'pl', 'tr', 'hu', 'zh-Hans', 'fr', 'es', 'id', 'de', 'it', 'pt-BR', 'nl', 'cs', 'hi']


def test_every_window_language_is_in_the_recv_list():
    """1.7.1: a new gui/ui/i18n/<code>.json is registered in RECV_LANGS (its recv tab in its own words)."""
    assert {p.stem for p in (UI / 'i18n').glob('*.json')} - {'en'} <= set(RECV_LANGS)


@pytest.mark.parametrize('lang', [c for c in RECV_LANGS if (UI / 'i18n' / (c + '.json')).exists()])  # files present
def test_every_other_language_has_every_recv_key_in_its_own_words(lang):
    t = json.loads((UI / 'i18n' / (lang + '.json')).read_text(encoding='utf-8'))
    assert all(k in t and t[k] and (t[k] != EN[k] or k in SAME_AS_EN_OK) for k in RECV_KEYS), lang


def test_the_doors_are_three_fixed_github_links_of_this_repository_and_foreign_links_stay_refused(tmp_path):
    opened = []
    api = community.CommunityApi(None, None, cache_dir=tmp_path, opener=lambda u: opened.append(u) or True)
    r = api.build_with_us('')
    assert r['ok'] and tuple(r['recv']) == community.RECV_DOORS and r['recv'] == WANT
    assert set(r['links']) == set(community.BUILD_DOORS)
    assert 'analog' not in r and 'analog_media' not in r    # 1.7.1: the analog doors are gone (analog.more only)
    for url in WANT.values():
        assert api.open(url) == js.ok(url=url), url                # GitHub: opened unchanged
    assert opened == list(WANT.values())
    for url in ('https://example.com/', REPO + '/blob/main/README.md', REPO + '/blob/main/docs/goggles-to-device/OTHER.md',
                REPO + '/issues?q=is%3Aissue', 'http://github.com/AndriiShramko/shramko-goggles-link', '', None):
        assert api.open(url)['ok'] is False, url
    assert opened == list(WANT.values())


# ---- in the real window: headless Edge -----------------------------------------------------------------------------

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


def edge(tmp_path, size=(1100, 760), brk=None, extra=()):
    if not os.path.exists(EDGE):
        pytest.skip(NO_BROWSER)
    preamble = 'window.RECV = %s; window.BREAK = %s;' % (json.dumps(WANT), json.dumps(brk))
    srv, url = _serve(tmp_path, preamble)
    args = [EDGE, '--headless=new', '--disable-gpu', '--hide-scrollbars', '--user-data-dir=' + str(tmp_path / 'edge'),
            '--window-size=%d,%d' % size, '--virtual-time-budget=9000', *extra, '--dump-dom', url]
    try:
        r = subprocess.run(args, capture_output=True, timeout=120, text=True, encoding='utf-8', errors='replace')
    finally:
        srv.shutdown()
    m = re.search(r'<pre id="recv-out">(.*?)</pre>', r.stdout, re.S)
    assert m, 'no harness output: ' + r.stdout[-400:] + r.stderr[-400:]
    return json.loads(m.group(1).replace('&quot;', '"').replace('&amp;', '&'))


def _check_behaviour(out):
    assert out['tablist'] == 'tablist' and out['tabRoles'] == ['tab:tp-pc', 'tab:tp-recv'], out
    assert out['panelRoles'] == ['tabpanel:tab-pc', 'tabpanel:tab-recv'], out
    assert out['tabbarShown'] and out['defaultSel'] == [True, False] and out['defaultShown'] == [True, False], out
    # opening the tab: the panel shows; 181-recv: the only api call is the read-only receive.state() poll, no fetch
    assert out['afterClickSel'] == [False, True] and out['afterClickShown'] == [False, True], out
    assert 'receive.state' in out['callsOnOpen'] and set(out['callsOnOpen']) == {'receive.state'}, out['callsOnOpen']
    assert out['fetchesOnOpen'] == 0, out
    assert out['statusText'] == 'beta'
    assert not CLAIMS.search(out['panelText']), CLAIMS.search(out['panelText']).group(0)
    assert out['panelDoors'] == list(community.RECV_DOORS)
    assert out['stateKept'] and out['runKept'], out
    # arrow keys, Home and End move the selection and the focus; one tab stop
    assert out['leftSel'] == [True, False] and out['leftFocus'] == 'tab-pc' and out['leftShown'] == [True, False], out
    assert out['rightSel'] == [False, True] and out['rightFocus'] == 'tab-recv', out
    assert out['homeSel'] == [True, False] and out['endSel'] == [False, True] and out['tabIndexes'] == [-1, 0], out
    # the doors open only the three allowed urls, through community.open
    assert out['opened'] == list(WANT.values()) and out['msg'] == '', out
    # back: the PC tab is byte for byte as it was, the Start/Stop button too, nothing moved
    assert out['backSel'] == [True, False] and out['backShown'] == [True, False], out
    assert out['pcSame'] and out['runSame'] and out['topSame'], out
    # leaving Home goes back to the PC tab; the bar shows on Home only
    assert out['faqSel'] == [True, False] and out['faqBar'] is False and out['faqShown'] == [True, False], out
    assert out['homeBar'] is True, out
    # off Home the PC panel is plain content, not the tab panel of a hidden tab; on Home it is the tab panel again
    assert out['faqPcRole'] == [None, None] and out['homePcRole'] == ['tabpanel', 'tab-pc'], out


def test_in_the_window_the_tabs_switch_by_click_and_keys_and_call_no_device_api(tmp_path):
    out = edge(tmp_path)
    _check_behaviour(out)
    assert out['win']['scrollW'] <= out['win']['w'] and out['panelScrollW'] <= out['win']['w'], out
    assert out['tabTransition'].startswith('0s') and out['tabTransition'].endswith('none'), out   # nothing moves


def test_a_tab_that_called_a_device_api_would_be_caught(tmp_path):
    # the negative control built in: the harness calls goggles.devices() when the tab opens; the check must see it
    out = edge(tmp_path, brk='goggles')
    assert [c for c in out['callsOnOpen'] if c != 'receive.state'] == ['goggles.devices']
    assert set(out['callsOnOpen']) != {'receive.state'}           # so the check in _check_behaviour fails on it


def test_the_smallest_window_and_reduced_motion_still_fit(tmp_path):
    # the window has no minimum of its own; the shell's narrow layout starts at 720 px, so 640 x 480 is tighter than any
    out = edge(tmp_path, size=(640, 480), extra=('--force-prefers-reduced-motion',))
    _check_behaviour(out)
    w = out['win']['w']
    assert out['win']['scrollW'] <= w and out['panelScrollW'] <= w, out
    assert all(0 <= t['l'] and t['r'] <= w for t in out['tabRects']), out['tabRects']
    assert 0 <= out['panelRect']['l'] and out['panelRect']['r'] <= w, out['panelRect']
    assert out['reduced'] is True, out
