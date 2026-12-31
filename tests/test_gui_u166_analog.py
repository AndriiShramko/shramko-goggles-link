"""u166-analog (train 1.6.6, owner 08.12): the highlighted "Analog FPV in your goggles" button on every screen and its
drawer from the right. Since 1.7.1 (lane 171-analog) the drawer is the Analog FPV panel (gui/analog.py through
api.analog): the five GitHub doors of 1.6.6 (community.ANALOG_DOORS, `data-door`, `#analog [data-door]`) are removed,
the one link out is More on GitHub (`#ana-more` -> api.analog.more(), the page never passes an address), and the
dialog, drawer, focus, Escape and backdrop rules stay. Its English still promises nothing (lead's honesty rule: no
"soon", no date). Checked on the window's files, the Python API and the real shell.html in headless Edge with a fake
API; no goggles."""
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
from test_gui_ui_rules import SHELL, STATES, UI, parse, scripts, shown_in

ANALOG = 'https://github.com/AndriiShramko/shramko-analog-fpv-link'
EN = json.loads((UI / 'i18n' / 'en.json').read_text(encoding='utf-8'))
# the window languages whose analog texts this file checks; a new gui/ui/i18n/<code>.json is added here on purpose
WINDOW_LANGS = {'en', 'fr', 'hu', 'pl', 'ru', 'tr', 'uk', 'zh-Hans', 'es', 'id', 'de', 'it', 'pt-BR', 'nl', 'cs', 'hi'}
from page_browser import BROWSER as EDGE, SKIP as NO_BROWSER  # noqa: E402 - Chrome; Edge only when GGL_TEST_BROWSER=edge
FAKE = Path(__file__).resolve().parent / 'u166_analog_fake_api.js'
MONTHS = 'january|february|march|april|june|july|august|september|october|november|december'
# a promise of a time or of a working build: the lead's honesty rule for this panel
FORBIDDEN = re.compile(r'(?i)\b(?:soon|coming|shortly|upcoming|ready|released?|launch(?:es|ed)?|available)\b'
                       r'|\b(?:19|20)\d\d\b|\b(?:%s)\b|\bQ[1-4]\b|\bnext (?:week|month|year|version)\b'
                       r'|\b\d{2}[./]\d{2}\b|\b\d{1,2}[./]\d{1,2}[./]\d{2,4}\b' % MONTHS)


def _by_id(root, ident):
    return next(n for n in root.iter() if n.attrs.get('id') == ident)


def _button(root):
    found = [n for n in root.iter() if 'data-analog' in n.attrs]
    assert len(found) == 1, 'one analog button in the page (the narrow-window copy is made by the script)'
    return found[0]


def _keys(node):
    return [v for n in node.iter() for k, v in n.attrs.items() if k == 'data-i18n' or k.startswith('data-i18n-')]


def _rules(selector_re):
    text = SHELL.read_text(encoding='utf-8')
    return ' '.join(re.findall(r'(?:^|[}\s])' + selector_re + r'\s*\{([^}]*)\}', text, re.M))


# ---- the button ----------------------------------------------------------------------------------------------------

def test_the_button_is_in_the_side_navigation_of_every_screen_and_state():
    root = parse(SHELL)
    b, side = _button(root), _by_id(root, 'side')
    assert b.tag == 'button' and b.attrs.get('type') == 'button' and b.parent is side    # outside every screen
    assert not any(n.tag == 'section' for n in b.chain())
    assert all(shown_in(b, s) for s in STATES)                     # no data-when: no state hides it
    assert b.attrs['aria-haspopup'] == 'dialog' and b.attrs['aria-controls'] == 'analog'
    assert b.attrs['aria-label'] == EN['shell.analog_aria'] and b.attrs['data-i18n-aria-label'] == 'shell.analog_aria'
    assert [n.text() for n in b.children if n.tag == 'span'] == ['Analog FPV in your goggles', 'NEW']
    assert any(n.tag == 'use' and n.attrs.get('href') == 'icons.svg#antenna' for n in b.iter())
    badge = next(n for n in b.iter() if 'newbadge' in n.cls())
    assert badge.text() == 'NEW' and badge.attrs.get('aria-hidden') == 'true'
    # the narrow window (side navigation hidden) gets a copy in its top row; a click anywhere opens the drawer
    src = scripts(SHELL)
    assert "#side > [data-analog]" in src and "const ab = e.target.closest('[data-analog]');" in src


def test_the_button_stands_out_without_blinking():
    btn, badge = _rules(r'\.navbtn\.analogbtn'), _rules(r'\.newbadge')
    assert 'border:1px solid var(--accent)' in btn and 'gradient' in btn
    assert 'background:var(--warn)' in badge
    assert 'animation' not in btn + badge and 'blink' not in btn + badge


# ---- the drawer ----------------------------------------------------------------------------------------------------

def test_the_drawer_is_a_dialog_from_the_right_with_no_old_doors():
    root = parse(SHELL)
    wrap = _by_id(root, 'analog')
    assert 'hidden' in wrap.attrs and wrap.parent.tag == 'body'
    panel = next(n for n in wrap.children if 'anapanel' in n.cls())
    assert panel.attrs['role'] == 'dialog' and panel.attrs['aria-modal'] == 'true'
    assert panel.attrs['aria-labelledby'] == 'analog-title' and _by_id(root, 'analog-title').tag == 'h2'
    assert _by_id(root, 'analog-title').attrs['data-i18n'] == 'analog.title'
    assert 'position:absolute;top:0;right:0;bottom:0' in _rules(r'\.anapanel')      # a drawer, not the centred modal
    # 1.7.1: the 1.6.6 doors and the 1.6.8 media buttons are gone; the one link out is More on GitHub
    assert [n for n in panel.iter() if 'data-door' in n.attrs or 'data-media' in n.attrs] == []
    ext = [n for n in panel.iter() if 'data-ext' in n.attrs]
    assert [n.attrs.get('id') for n in ext] == ['ana-more'] and ext[0].tag == 'button'
    text = ' '.join(panel.text().split())
    for gone in ('Alpha 0.3.1', 'issue #28', 'How you can help'):     # the 1.6.6 drawer's content
        assert gone not in text, gone
    close = _by_id(root, 'analog-close')
    assert close.attrs['aria-label'] == 'Close' and close.attrs['title'] == 'Close'
    src = scripts(SHELL)
    assert "#analog [data-door]" not in src and 'dataset.media' not in src and 'r.analog_media' not in src
    assert "anaCall('more')" in src and 'window.open' not in src and 'location.href' not in src


def test_every_language_keeps_the_button_and_has_no_old_drawer_texts():
    files = sorted((UI / 'i18n').glob('*.json'))
    # 1.7.0: + fr (PR #291); 1.7.1: es, id, de, it, pt-BR, nl, cs registered before their files land
    assert len(files) >= 8 and {p.stem for p in files} <= WINDOW_LANGS, {p.stem for p in files} - WINDOW_LANGS
    keep = ['shell.analog_aria', 'shell.analog_button', 'shell.analog_new']
    for path in files:
        t = json.loads(path.read_text(encoding='utf-8'))
        assert sorted(k for k in t if k.startswith('shell.analog_')) == keep, path.name
        assert all(isinstance(t[k], str) and t[k].strip() for k in keep), path.name
    inline = json.loads(re.search(r'<script type="application/json" id="i18n-en">(.*?)</script>',
                                  SHELL.read_text(encoding='utf-8'), re.S).group(1))
    assert sorted(k for k in inline if k.startswith('shell.analog_')) == keep


def test_the_panel_english_promises_no_time_and_no_working_build():
    root = parse(SHELL)
    assert 'shell.analog_links_failed' not in EN                    # the doors' error line went with the doors
    keys = sorted(set(_keys(_by_id(root, 'analog')) + _keys(_button(root))))
    assert len(keys) >= 30 and all(k in EN for k in keys)
    bad = {k: EN[k] for k in keys if FORBIDDEN.search(EN[k].replace('01.00.1400', ''))}     # a firmware, not a date
    assert not bad, bad
    # control: the check is not blind
    for promise in ('Coming soon', 'ready in 2027', 'in March', 'by 15.01', 'next version', 'Q2', 'available now'):
        assert FORBIDDEN.search(promise), promise


# ---- the links: fixed, exact, strict -----------------------------------------------------------------------------

def test_the_old_doors_are_gone_from_the_api_and_their_links_stay_refused(tmp_path):
    opened = []
    api = community.CommunityApi(None, None, cache_dir=tmp_path, opener=lambda u: opened.append(u) or True)
    r = api.build_with_us('')
    assert r['ok'] and 'analog' not in r and 'analog_media' not in r
    assert not hasattr(community, 'ANALOG_DOORS') and not hasattr(community, 'ANALOG_MEDIA')
    assert set(r['links']) == set(community.BUILD_DOORS)            # the Build it with us panel is unchanged
    # the two doors that only the drawer had: no button opens them any more, so community.open refuses them
    gone = (ANALOG + '/blob/main/CONTRIBUTING.md', ANALOG + '/blob/main/docs/ROADMAP.md')
    foreign = ('https://example.com/', ANALOG + '/issues/3', ANALOG + '/blob/main/README.md', ANALOG + '/',
               'http://github.com/AndriiShramko/shramko-analog-fpv-link', ANALOG.upper(),
               'https://github.com.evil.example/AndriiShramko/shramko-analog-fpv-link', ANALOG + '?x=1',
               'https://github.com/AndriiShramko/shramko-analog-fpv-link-evil', '', None, 42)
    for url in gone + foreign:
        assert api.open(url)['ok'] is False, url
    assert opened == []                                             # nothing of them reached the browser
    api._show(None, 'snapshot')                                     # the board rebuilds the allowed set
    for url in gone + (ANALOG + '/pulls',):
        assert api.open(url)['ok'] is False, url
    assert opened == []


# ---- in the real window: headless Edge -----------------------------------------------------------------------------

def _serve_shell(tmp_path, preamble):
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


def edge(tmp_path, shot=None, png=None, size=(1280, 800)):
    """Run the real shell.html in headless Edge with the fake API: the harness JSON, or a PNG when `png` is given."""
    bwu = community.CommunityApi(None, None).build_with_us('')
    preamble = 'window.DISCORD = %s; window.SHOT = %s;' % (json.dumps(bwu['discord']), json.dumps(shot))
    srv, url = _serve_shell(tmp_path, preamble)
    args = [EDGE, '--headless=new', '--disable-gpu', '--hide-scrollbars', '--user-data-dir=' + str(tmp_path / 'edge'),
            '--window-size=%d,%d' % size, '--virtual-time-budget=9000']
    try:
        args += ['--screenshot=' + str(png), url] if png else ['--dump-dom', url]
        r = subprocess.run(args, capture_output=True, timeout=120, text=True, encoding='utf-8', errors='replace')
    finally:
        srv.shutdown()
    if png:
        return r
    m = re.search(r'<pre id="analog-out">(.*?)</pre>', r.stdout, re.S)
    assert m, 'no harness output: ' + r.stdout[-400:] + r.stderr[-400:]
    return json.loads(m.group(1).replace('&quot;', '"').replace('&amp;', '&'))


def test_in_the_window_the_button_shows_everywhere_and_the_drawer_opens_closes_and_has_one_link_out(tmp_path):
    if not os.path.exists(EDGE):
        pytest.skip(NO_BROWSER)
    out = edge(tmp_path)
    assert out['sideCount'] == 1 and out['mobCount'] == 1, out
    disc = out['discord']                                          # the Discord button: same place, one press
    assert disc['mob'] == 1 and set(disc['screens']) == set(out['screens']) and all(disc['screens'].values()), disc
    assert disc['opened'] == [community.LINKS['discord']], disc
    manifest = json.loads((UI / 'manifest.json').read_text(encoding='utf-8'))
    assert set(out['screens']) == {s['id'] for s in manifest['screens']} and all(out['screens'].values()), out['screens']
    assert set(out['states']) == set(STATES) and all(out['states'].values()), out['states']
    assert out['open1'] and out['focusClose'] and out['insideKeepsOpen'], out
    # the drawer slides in, except on a PC that asks for less motion (GitHub's Windows runners do): then it just appears
    assert out['slideCss'] == ('none' if out['reduced'] else 'ggl-slide'), out
    assert out['slide'] in ([], ['ggl-slide']) and (out['slide'] == [] or not out['reduced']), out
    rect = out['rect']
    assert rect['right'] == rect['w'] and rect['top'] == 0 and rect['bottom'] == rect['h'], rect   # docked right
    assert rect['left'] > rect['w'] / 2, rect
    assert out['tabWraps'] and out['shiftTabWraps'], out
    assert out['escCloses'] and out['focusBack'], out
    assert out['open2'] and out['closeCloses'] and out['open3'] and out['backdropCloses'], out
    # 1.7.1: no door or media button; the panel answered open(); More on GitHub asks api.analog.more() with no
    # address, once, and nothing goes through community.open
    assert out['doorCount'] == 0 and out['mediaCount'] == 0, out
    # 171-multi-panel: open() gets the row chosen on the Goggles screen (none chosen in the fake: null)
    # 1.10.3: before it the window's one question at its start (a run that another window left)
    assert out['analogCalls'][:2] == [['snapshot'], ['open', None]] and out['analogCalls'].count(['snapshot']) == 1, out
    assert out['analogCalls'].count(['more']) == 1, out['analogCalls']
    assert out['moreShown'] and out['opened'] == [], out
    assert out['msg'] == '' and out['helpMsg'] == '' and out['windowStayed'] is True, out
