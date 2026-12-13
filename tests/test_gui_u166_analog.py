"""u166-analog (train 1.6.6, owner 08.12): the highlighted "Analog FPV in your goggles" button on every screen and its
drawer from the right about the sibling project Shramko Analog FPV Link. The doors are fixed GitHub links of that
repository, opened through community.open (the URL check stays strict); the panel says what works (a third alpha
for the bench, no rolling wave) and its limits, and its English promises nothing (lead's honesty rule: no "soon", no date). Checked on the window's files, the Python API and the real shell.html in headless
Edge with a fake API; no goggles."""
import http.server
import json
import os
import re
import shutil
import subprocess
import threading
import urllib.parse
from pathlib import Path

import pytest

from gui import community
from gui import jsapi as js
from test_gui_ui_rules import SHELL, STATES, UI, parse, scripts, shown_in

ANALOG = 'https://github.com/AndriiShramko/shramko-analog-fpv-link'
EN = json.loads((UI / 'i18n' / 'en.json').read_text(encoding='utf-8'))
# the window languages whose analog texts this file checks; a new gui/ui/i18n/<code>.json is added here on purpose
WINDOW_LANGS = {'en', 'fr', 'hu', 'pl', 'ru', 'tr', 'uk', 'zh-Hans', 'es', 'id', 'de', 'it', 'pt-BR', 'nl', 'cs'}
EDGE = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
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

def test_the_drawer_is_a_dialog_from_the_right_with_the_honest_content():
    root = parse(SHELL)
    wrap = _by_id(root, 'analog')
    assert 'hidden' in wrap.attrs and wrap.parent.tag == 'body'
    panel = next(n for n in wrap.children if 'anapanel' in n.cls())
    assert panel.attrs['role'] == 'dialog' and panel.attrs['aria-modal'] == 'true'
    assert panel.attrs['aria-labelledby'] == 'analog-title' and _by_id(root, 'analog-title').tag == 'h2'
    assert 'position:absolute;top:0;right:0;bottom:0' in _rules(r'\.anapanel')      # a drawer, not the centred modal
    text = ' '.join(panel.text().split())
    for must in ('Alpha 0.3.1: usable on the bench, at your own risk', 'It works on the bench: live video from an analog 5.8 GHz drone on the screen of '
                 'DJI Goggles 3.', 'Not for flying.', 'nobody has measured the delay yet', 'firmware 01.00.1400',
                 'A steady picture.', 'Less delay.', 'More firmware versions, both eyes.', 'The line we do not cross:',
                 'your goggles must keep working', 'gone when you switch them off', 'How you can help', 'issue #28', 'Light:',
                 'Medium:', 'Heavy:', 'Pro:', 'not made, endorsed or supported by DJI'):
        assert must in text, must
    doors = [n.attrs['data-door'] for n in panel.iter() if 'data-door' in n.attrs]
    assert tuple(doors) == community.ANALOG_DOORS
    close = _by_id(root, 'analog-close')
    assert close.attrs['aria-label'] == 'Close' and close.attrs['title'] == 'Close'
    src = scripts(SHELL)
    assert 'api.community.open(d[b.dataset.door])' in src and 'window.open' not in src and 'location.href' not in src


def test_every_language_tells_the_limits_of_the_alpha_and_where_to_start():
    files = sorted((UI / 'i18n').glob('*.json'))
    # 1.7.0: + fr (PR #291); 1.7.1: es, id, de, it, pt-BR, nl, cs registered before their files land
    assert len(files) >= 8 and {p.stem for p in files} <= WINDOW_LANGS, {p.stem for p in files} - WINDOW_LANGS
    for path in files:
        t = {k[len('shell.analog_'):]: v for k, v in json.loads(path.read_text(encoding='utf-8')).items()
             if k.startswith('shell.analog_')}
        assert 'Goggles 3' in t['what'] and 'Shramko Analog FPV Link' in t['honest'], path.name
        assert '01.00.1400' in t['honest'] and 'NTSC' in t['honest'] and 'Windows' in t['honest'].replace('windows', 'Windows'), path.name
        assert 'secure boot' not in t['line'], path.name         # the old rule of the project; it no longer stands
        assert '28' in t['help_lead'] and t['issues'] in t['help_lead'], path.name      # the button it names


def test_the_panel_english_promises_no_time_and_no_working_build():
    root = parse(SHELL)
    keys = sorted(set(_keys(_by_id(root, 'analog')) + _keys(_button(root)) + ['shell.analog_links_failed']))
    assert len(keys) >= 30 and all(k in EN for k in keys)
    bad = {k: EN[k] for k in keys if FORBIDDEN.search(EN[k].replace('01.00.1400', ''))}     # a firmware, not a date
    assert not bad, bad
    # control: the check is not blind
    for promise in ('Coming soon', 'ready in 2027', 'in March', 'by 15.01', 'next version', 'Q2', 'available now'):
        assert FORBIDDEN.search(promise), promise


# ---- the links: fixed, exact, strict -----------------------------------------------------------------------------

def test_every_door_is_an_exact_github_link_of_the_analog_project_and_foreign_links_stay_refused(tmp_path):
    opened = []
    api = community.CommunityApi(None, None, cache_dir=tmp_path, opener=lambda u: opened.append(u) or True)
    r = api.build_with_us('')
    assert r['ok'] and tuple(r['analog']) == community.ANALOG_DOORS
    assert set(r['links']) == set(community.BUILD_DOORS)            # the Build it with us panel is unchanged
    want = {'analog_repo': ANALOG, 'analog_contributing': ANALOG + '/blob/main/CONTRIBUTING.md',
            'analog_roadmap': ANALOG + '/blob/main/docs/ROADMAP.md', 'analog_issues': ANALOG + '/issues',
            'analog_join': ANALOG + '/issues/28'}
    assert r['analog'] == want
    for door, url in r['analog'].items():
        p = urllib.parse.urlsplit(url)
        assert p.scheme == 'https' and p.netloc == 'github.com' and not p.query, door
        assert api.open(url) == js.ok(url=url), door              # GitHub: opened unchanged, no UTM
    assert opened == list(want.values())
    foreign = ('https://example.com/', ANALOG + '/issues/3', ANALOG + '/blob/main/README.md', ANALOG + '/',
               'http://github.com/AndriiShramko/shramko-analog-fpv-link', ANALOG.upper(),
               'https://github.com.evil.example/AndriiShramko/shramko-analog-fpv-link', ANALOG + '?x=1',
               'https://github.com/AndriiShramko/shramko-analog-fpv-link-evil', '', None, 42)
    for url in foreign:
        assert api.open(url)['ok'] is False, url
    assert opened == list(want.values())                            # nothing foreign reached the browser
    # after the board was shown (feed rebuilds the allowed set) the doors still open and a foreign link does not
    api._show(None, 'snapshot')
    assert api.open(want['analog_join'])['ok'] is True and api.open(ANALOG + '/pulls')['ok'] is False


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
    doors = community.CommunityApi(None, None).build_with_us('')
    preamble = 'window.ANALOG = %s; window.DISCORD = %s; window.SHOT = %s;' % (
        json.dumps(doors['analog']), json.dumps(doors['discord']), json.dumps(shot))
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


def test_in_the_window_the_button_shows_everywhere_and_the_drawer_opens_closes_and_opens_doors(tmp_path):
    if not os.path.exists(EDGE):
        pytest.skip('Edge not on this PC')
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
    links = community.CommunityApi(None, None).build_with_us('')['analog']
    assert out['doors'] == [{'door': d, 'url': links[d]} for d in community.ANALOG_DOORS], out['doors']
    assert out['msg'] == '' and out['windowStayed'] is True, out
