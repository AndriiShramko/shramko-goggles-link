"""1.10.1 lane n3-window: the N3 card of the Goggles screen (gui/ui/screens/goggles.html, gg-n3streambox).

(a) the choice of the screen: shown only on a PC with more than one monitor, filled from home.monitors(), the main one
picked already, and passed on as `--monitor=ID`; on a PC with one monitor the start is exactly what it was;
(b) the texts: no English text says the N3 is "not supported", and the texts changed in this lane lost that sentence in
every language and carry the facts (the firmware, whose way of showing the picture it is, root adb).

No goggles, no adb, no USB: pure files and the real shell.html in headless Edge over a fake api
(tests/u1101_n3_fake_api.js); what the window hands to goggles.n3_stream goes on into the real GogglesApi with a fake
session, so the options are the ones the launcher would get.
"""
import html
import http.server
import json
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / 'gui' / 'ui'
FAKE = Path(__file__).resolve().parent / 'u1101_n3_fake_api.js'
LANGS = sorted((UI / 'i18n').glob('*.json'))
from page_browser import BROWSER as EDGE, SKIP as NO_BROWSER  # noqa: E402 - Chrome; Edge only when GGL_TEST_BROWSER=edge
MAIN = {'id': '0', 'name': 'LG ULTRAGEAR', 'width': 2560, 'height': 1440, 'refresh': 144, 'adapter': 'GTX 970', 'primary': True}
SIDE = {'id': '1', 'name': '\\\\.\\DISPLAY2', 'width': 1920, 'height': 1080, 'refresh': 60, 'adapter': 'GTX 970', 'primary': False}

WHAT = 'goggles.the_n3_is_not_officially_supported'
RISK = 'goggles.this_turns_on_root_adb_on_the_n3'
HOME = 'py.home.n3'
SCREEN = 'goggles.n3_which_screen'
# the sentence each language had in WHAT up to 1.10.0 (literal, so the check is not a guess about a language)
OLD = {'cs': 'nejsou oficiálně podporovány', 'de': 'offiziell nicht unterstützt', 'en': 'not officially supported',
       'es': 'no tienen soporte oficial', 'fr': 'ne sont pas officiellement prises en charge',
       'hi': 'आधिकारिक रूप से समर्थित नहीं',
       'hu': 'hivatalosan nem támogatott', 'id': 'tidak didukung secara resmi', 'it': 'non è supportato ufficialmente',
       'nl': 'niet officieel ondersteund', 'pl': 'nie są oficjalnie obsługiwane', 'pt-BR': 'não é suportado oficialmente',
       'ru': 'официально не поддерживаются', 'tr': 'resmi olarak desteklenmiyor', 'uk': 'офіційно не підтримуються',
       'zh-Hans': '未获官方支持'}


def _table(path):
    return json.loads(path.read_text(encoding='utf-8'))


# ---- (b) the texts ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('path', LANGS, ids=lambda p: p.stem)
def test_the_changed_n3_texts_carry_the_facts_and_not_the_old_sentence(path):
    t, en = _table(path), _table(UI / 'i18n' / 'en.json')
    assert set(OLD) == {p.stem for p in LANGS}
    for k in (WHAT, RISK, HOME, SCREEN):
        assert t.get(k), (path.name, k)
        assert OLD[path.stem] not in t[k], (path.name, k)
        if path.stem != 'en':
            assert t[k] != en[k], (path.name, k)                    # translated, not English copied in
    for must in ('01.00.0900', '01.00.0400', 'DJI', 'OpenN3Display', 'nitinbngowda'):
        assert must in t[WHAT], (path.name, must)
    for must in ('adb', 'USB', 'DJI', 'Windows', t['goggles.stop']):
        assert must in t[RISK], (path.name, must)
    assert re.search(r'\broot\b', t[RISK], re.I), path.name
    # Home sends the person to the Goggles screen and to the button, both by the names the window shows
    button = re.split(r'\s*[(（]', t['goggles.show_my_screen_on_the_n3'])[0]
    assert button in t[HOME] and t['shell.goggles'] in t[HOME].replace('DJI Goggles N3', ''), path.name


def test_no_english_n3_text_of_the_window_says_not_supported():
    bad = re.compile(r'not (?:officially |yet )?supported|unsupported|no official support', re.I)
    en = _table(UI / 'i18n' / 'en.json')
    n3 = {k: v for k, v in en.items() if 'N3' in v or re.search(r'(?:^|[._])n3(?:[._]|$)', k)}
    assert WHAT in n3 and HOME in n3 and len(n3) > 20
    assert {k: v for k, v in n3.items() if bad.search(v)} == {}
    from gui import goggles, home
    assert home.N3_HOME_TEXT == en[HOME]
    for name in dir(goggles):
        if name.startswith('N3_') and isinstance(getattr(goggles, name), str):
            assert not bad.search(getattr(goggles, name)), name
    page = (UI / 'screens' / 'goggles.html').read_text(encoding='utf-8')
    for k in (WHAT, RISK, SCREEN):                               # the words the page has before the table is read
        said = re.search(r'data-i18n="%s">([^<]*)<' % re.escape(k), page).group(1)
        assert html.unescape(said) == en[k], k


# ---- (a) the card in the real window --------------------------------------------------------------------------------------

def _window(tmp_path, monitors, pick=''):
    if not os.path.exists(EDGE):
        pytest.skip(NO_BROWSER)
    ui = tmp_path / 'ui'
    shutil.copytree(UI, ui)
    shutil.copy(FAKE, ui / 'fake.js')
    shell = (ui / 'shell.html').read_text(encoding='utf-8')
    assert '<script>\n(function(){' in shell
    (ui / 'shell.html').write_text(shell.replace(
        '<script>\n(function(){', '<script>window.MONS = %s; window.PICK = %s;</script><script src="fake.js"></script>\n'
        '<script>\n(function(){' % (json.dumps(monitors), json.dumps(pick)), 1), encoding='utf-8')
    handler = type('Quiet', (http.server.SimpleHTTPRequestHandler,), {'log_message': lambda *a: None})
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), lambda *a, **k: handler(*a, directory=str(ui), **k))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        r = subprocess.run([EDGE, '--headless=new', '--disable-gpu', '--user-data-dir=' + str(tmp_path / 'edge'),
                            '--virtual-time-budget=12000', '--dump-dom',
                            'http://127.0.0.1:%d/shell.html' % srv.server_address[1]],
                           capture_output=True, timeout=120, text=True, encoding='utf-8', errors='replace')
    finally:
        srv.shutdown()
    m = re.search(r'<pre id="n3-out">(.*?)</pre>', r.stdout, re.S)
    assert m, 'no harness output: ' + r.stdout[-400:] + r.stderr[-400:]
    out = json.loads(html.unescape(m.group(1)))
    assert out['card'] and out['locked'] and out['startEnabled'], out
    assert out['readsOnHome'] == 0, out                          # Home shown: nothing reads this PC's screens
    # the N3 has its own start on this screen: neither its row nor its card says it is not supported
    assert 'experimental' in out['row'] and 'not supported' not in out['text'], out
    return out


def _options(start):
    """The options the launcher gets for the arguments the window gave goggles.n3_stream."""
    from test_gui_goggles import make_api
    api, session = make_api([])
    assert api.n3_stream(*start)['ok'] is True
    assert [k for k, _ in session.calls] == ['n3_stream']
    return session.calls[0][1]


TODAY = ['--experimental-n3-stream', '--n3-firmware=01.00.0900']


@pytest.mark.parametrize('monitors', [[MAIN], [], None], ids=['one', 'none', 'unreadable'])
def test_without_a_second_monitor_there_is_no_choice_and_the_start_is_as_before(tmp_path, monitors):
    out = _window(tmp_path, monitors)
    assert out['choice'] is False, out
    assert out['starts'] == [[True, '01.00.0900', None]], out
    assert _options(out['starts'][0]) == TODAY


def test_two_monitors_the_main_one_is_picked_already(tmp_path):
    out = _window(tmp_path, [SIDE, MAIN])                        # the main one is not the first row
    assert out['choice'] is True and out['preselected'] == '0', out
    assert out['options'] == [['1', '1: DISPLAY2, 1920 \u00d7 1080'], ['0', '2: LG ULTRAGEAR, 2560 \u00d7 1440']], out
    assert _options(out['starts'][0]) == TODAY + ['--monitor=0']


def test_two_monitors_the_other_one_is_passed_on_and_stays_picked(tmp_path):
    out = _window(tmp_path, [MAIN, SIDE], pick='1')
    assert out['preselected'] == '0' and out['kept'] == '1', out
    assert out['reads'] == 1 and out['readsAfterVisit'] == 2, out       # once per visit, not with every USB refresh
    assert out['keptAfterVisit'] == '1', out
    assert out['starts'] == [[True, '01.00.0900', '1']], out
    assert _options(out['starts'][0]) == TODAY + ['--monitor=1']
