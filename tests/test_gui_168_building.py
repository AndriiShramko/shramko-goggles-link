"""1.6.8 (owner 11.12): the Being built now list of the Build it with us panel. Texts and links only: every item is
labelled honestly (experimental, in development, not supported yet, alpha), names no date and no number, and every
button opens a fixed link through community.open (the browser, never this window; the URL check stays strict). The
1.6.8 video and project page buttons of the Analog FPV drawer (community.ANALOG_MEDIA, `data-media`) are removed in
1.7.1 (lane 171-analog: the drawer is the Analog FPV panel); the tests here check that they are gone and that the
list's Analog FPV item still opens the drawer. Checked on the window's files, the Python API and the real shell.html
in headless Edge with a fake API; no goggles."""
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
from gui import links as utm
from test_gui_ui_rules import SHELL, UI, parse, scripts
from test_start_notice import BANNED, FUTURE_DATE, LATENCY_NUMBER

REPO = 'https://github.com/AndriiShramko/shramko-goggles-link'
BUILDING = {'vista_repo': 'https://github.com/EklavyaSehraway/vista-goggles-relay',
            'recv_issue': REPO + '/issues/229',
            # 1.6.9: the phone apps item (its own checks: tests/test_gui_169_phone_item.py); our site, so tagged
            'phone_page': 'https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/phone/',
            'n3_firmware': REPO + '/blob/main/docs/n3-firmware.md'}
PLAIN = [u for k, u in BUILDING.items() if k != 'phone_page']    # the links open() passes on unchanged
# the 1.6.8 drawer buttons removed in 1.7.1: their links are refused now
MEDIA = {'analog_video': 'https://youtube.com/shorts/_gJpaeRv9Hs',
         'analog_page': 'https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/?utm_source=app&utm_medium=program'
                        '&utm_campaign=analog-reel#analog'}
NEW = tuple('shell.' + k for k in (
    'building_title', 'building_lead', 'building_vista_t', 'building_vista', 'building_vista_btn', 'building_recv_t',
    'building_recv', 'building_recv_btn', 'building_n3_t', 'building_n3', 'building_n3_btn', 'building_analog_t',
    'building_analog', 'building_analog_btn'))
GONE = ('shell.analog_video', 'shell.analog_page', 'shell.analog_title')     # the 1.6.8 drawer's keys (1.7.1)
LANGS = sorted((UI / 'i18n').glob('*.json'))
from page_browser import BROWSER as EDGE, SKIP as NO_BROWSER  # noqa: E402 - Chrome; Edge only when GGL_TEST_BROWSER=edge
FAKE = Path(__file__).resolve().parent / 'u168_building_fake_api.js'
MONTHS = 'january|february|march|april|june|july|august|september|october|november|december'
# a promise of a time or of a working build (English), and a date or a measured-looking number (every language)
WORDS = re.compile(r'(?i)\b(?:soon|coming|shortly|upcoming|ready|released?|launch(?:es|ed)?|available|tomorrow)\b'
                   r'|\bQ[1-4]\b|\bnext (?:week|month|year|version)\b|\b(?:%s)\b' % MONTHS)
NUMBERS = re.compile(r'\b(?:19|20)\d\d\b|\b\d{1,2}[./]\d{1,2}[./]\d{2,4}\b|\b\d{2}[./]\d{2}\b'
                     r'|\d+\s*(?:ms|мс|fps|mbps|hz|毫秒|%)', re.I)
SOON = ('скоро', 'незабаром', 'wkrótce', 'hamarosan', 'yakında', '即将', '很快', '不久')


def _by_id(root, ident):
    return next(n for n in root.iter() if n.attrs.get('id') == ident)


def _inside(node, parent):
    return any(n is parent for n in node.chain())


def _table(path):
    return json.loads(path.read_text(encoding='utf-8'))


# ---- the list ------------------------------------------------------------------------------------------------------

def test_the_list_is_in_build_it_with_us_only_and_labels_every_item_honestly():
    root = parse(SHELL)
    build, lst = _by_id(root, 'build'), _by_id(root, 'building')
    assert _inside(lst, build) and not any(n.tag == 'section' for n in lst.chain())    # not on a screen
    built = [n for n in root.iter() if 'data-built' in n.attrs]
    assert [n.attrs['data-built'] for n in built] == list(community.BUILDING_DOORS) == list(BUILDING)
    assert all(_inside(n, lst) and n.tag == 'button' for n in built)
    text = ' '.join(lst.text().split())
    for must in ('Being built now', 'there are no dates',
                 'Vista / Air Unit picture on Goggles 3 — through DJI FPV Goggles V1 and a Mac (experimental)',
                 'A community project by EklavyaSehraway', 'not radio straight into Goggles 3',
                 'not for Goggles 2 or Integra', 'Testers and contributors wanted.',
                 'Not live-verified: we have not run it on our own goggles.',
                 'Stream from the goggles to a PC or phone — in development', 'Contributors wanted.',
                 'DJI Goggles N3, firmware 01.00.0900',
                 'The live PC picture into the N3, as the OpenN3Display community does it. Tested by the community '
                 'on firmware 01.00.0900 (also 01.00.0400). On other firmware, see the firmware page.',
                 'Which firmware, how to update or roll back', 'Analog FPV in DJI Goggles 3 — a sister project, alpha'):
        assert must in text, must
    # the panel's own doors stay as they were
    assert [n.attrs['data-door'] for n in build.iter() if 'data-door' in n.attrs] == list(community.BUILD_DOORS)
    # the Analog FPV item opens the drawer, it is no link and no second highlighted analog button
    item = _by_id(root, 'building-analog')
    assert 'data-built' not in item.attrs and 'data-analog' not in item.attrs and item.attrs['aria-controls'] == 'analog'
    assert len([n for n in root.iter() if 'data-analog' in n.attrs]) == 1
    # the screens (Home first) do not carry the list
    for path in sorted((UI / 'screens').glob('*.html')):
        page = path.read_text(encoding='utf-8')
        assert 'shell.building_' not in page and 'data-built' not in page and 'vista' not in page.lower(), path.name
    src = scripts(SHELL)
    for wire in ('doors = Object.assign({}, r.building, r.links);', "'#build [data-door], #build [data-built]'",
                 'doors[b.dataset.door || b.dataset.built]', "$('building-analog').addEventListener('click'"):
        assert wire in src, wire
    assert 'window.open' not in src and 'location.href' not in src


def test_the_analog_drawer_has_no_video_page_or_door_buttons():
    root = parse(SHELL)
    wrap = _by_id(root, 'analog')
    assert [n for n in root.iter() if 'data-media' in n.attrs] == []
    assert [n for n in wrap.iter() if 'data-door' in n.attrs] == []
    assert not hasattr(community, 'ANALOG_MEDIA') and not hasattr(community, 'ANALOG_DOORS')
    text = ' '.join(wrap.text().split())
    assert 'Watch the video' not in text and 'Project page' not in text
    more = _by_id(root, 'ana-more')                                 # the drawer's one link out
    assert _inside(more, wrap) and more.tag == 'button' and 'data-ext' in more.attrs
    src = scripts(SHELL)
    assert 'r.analog_media' not in src and 'dataset.media' not in src and "#analog [data-door]" not in src
    assert "anaCall('more')" in src


# ---- the links: fixed, exact, strict -------------------------------------------------------------------------------

def test_the_links_are_exact_and_open_through_community_open(tmp_path):
    opened = []
    api = community.CommunityApi(None, None, cache_dir=tmp_path, opener=lambda u: opened.append(u) or True)
    r = api.build_with_us('')
    assert r['ok'] and r['building'] == BUILDING and list(r['building']) == list(BUILDING)
    assert 'analog_media' not in r and 'analog' not in r            # 1.7.1: the drawer's buttons are gone
    assert set(r['links']) == set(community.BUILD_DOORS)
    for url in PLAIN:
        assert api.open(url) == js.ok(url=url), url                 # GitHub: opened unchanged
    phone = utm.tag(BUILDING['phone_page'], community.CAMPAIGN, 'phone_page')
    assert api.open(BUILDING['phone_page']) == js.ok(url=phone)     # our site: the window's one UTM rule
    assert urllib.parse.urlsplit(phone).netloc == 'drony-bydgoszcz.flyreelstudio.eu'
    assert opened == PLAIN + [phone]
    tagged = utm.tag(MEDIA['analog_page'], community.CAMPAIGN, 'analog_page')
    foreign = ('https://github.com/EklavyaSehraway/other-repo', BUILDING['vista_repo'] + '/issues',
               REPO + '/issues/230', REPO + '/blob/main/docs/n3.md', 'https://youtube.com/shorts/other',
               'https://www.youtube.com/shorts/_gJpaeRv9Hs', 'http://youtube.com/shorts/_gJpaeRv9Hs',
               MEDIA['analog_video'], MEDIA['analog_page'], MEDIA['analog_page'].split('#')[0], tagged, '', None)
    for url in foreign:
        assert api.open(url)['ok'] is False, url
    assert len(opened) == 4                                          # nothing foreign reached the browser
    api._show(None, 'snapshot')                                      # the board rebuilds the allowed set
    assert api.open(BUILDING['n3_firmware'])['ok']
    assert api.open(MEDIA['analog_video'])['ok'] is False and api.open(MEDIA['analog_page'])['ok'] is False


def test_the_n3_button_has_its_page_and_the_page_promises_nothing():
    # the page the N3 button opens says first that it is a beta on one firmware and that we have no N3 (owner 23.12:
    # name the firmware, never "not supported"), keeps the community's firmware notes and
    # DJI's own update path, and tells nobody to run a flag, a command or anything that writes to the goggles
    rel = BUILDING['n3_firmware'].split('/blob/main/', 1)[1]
    page = Path(__file__).resolve().parents[1] / rel
    assert rel == 'docs/n3-firmware.md' and page.is_file(), rel
    text = page.read_text(encoding='utf-8')
    top = ' '.join(text[:700].split())
    for must in ('The PC screen on the N3 is in beta, on firmware `01.00.0900` and `01.00.0400`.',
                 'we have no N3 and have not checked it ourselves'):
        assert must in top, must
    assert 'not supported' not in text
    for must in ('`01.00.0900` | Tested by the community', '`01.00.0500` | Partly tested', '`01.00.1600`',
                 'DJI Fly', 'DJI Assistant 2', 'https://www.dji.com/goggles-n3/downloads',
                 'This program never changes your firmware.', 'This program cannot roll back firmware',
                 'https://github.com/AndriiShramko/shramko-goggles-link/issues/112'):
        assert must in text, must
    low = text.lower()
    assert not [b for b in BANNED if b in low]
    for rx in (LATENCY_NUMBER, FUTURE_DATE, re.compile(r'\b(?:19|20)\d\d\b|\b(?:%s)\b' % MONTHS, re.I),
               re.compile(r'(?<!not )\bsupported\b|\bworks\b|\bworking\b|\bsoon\b', re.I),          # no promise
               re.compile(r'--[a-z]|\badb\b|\bshell\b|\broot\b|setprop|/vendor|/data/|\.exe\b|```|python', re.I)):
        assert not rx.search(text), rx.search(text).group(0)


# ---- the languages -------------------------------------------------------------------------------------------------

def test_every_language_has_the_new_keys_with_the_honest_labels_and_not_the_old_drawer_keys():
    files = list(LANGS)
    assert {p.stem for p in files} >= {'en', 'ru', 'uk', 'pl', 'hu', 'tr', 'zh-Hans'}
    for path in files:
        t = _table(path)
        missing = [k for k in NEW if not (isinstance(t.get(k), str) and t[k].strip())]
        assert not missing, (path.name, missing)
        assert [k for k in GONE if k in t] == [], path.name
        vista, title = t['shell.building_vista'], t['shell.building_vista_t']
        for must in ('EklavyaSehraway', 'vista-goggles-relay', 'AGPL-3.0', 'Goggles 3', 'Goggles 2', 'Integr'):  # Integrához
            assert must in vista, (path.name, must)
        for must in ('Vista', 'Air Unit', 'Goggles 3', 'V1', 'Mac'):
            assert must in title, (path.name, must)
        assert 'N3' in t['shell.building_n3_t'] and 'Goggles 3' in t['shell.building_analog_t'], path.name
    en = _table(UI / 'i18n' / 'en.json')
    assert en['shell.building_vista'].endswith(
        'Not live-verified: we have not run it on our own goggles.')   # #285: no text may say the relay works
    assert en['shell.building_n3'] == ('The live PC picture into the N3, as the OpenN3Display community does it. '
                                       'Tested by the community on firmware 01.00.0900 (also 01.00.0400). '
                                       'On other firmware, see the firmware page.')
    assert en['shell.building_n3_t'] == 'DJI Goggles N3, firmware 01.00.0900'   # 187: names the firmware, not "not supported"
    assert en['shell.building_n3_btn'] == 'Which firmware, how to update or roll back'
    # the window's inline English table (the fallback that needs no file) carries them too, and not the old keys
    inline = json.loads(re.search(r'<script type="application/json" id="i18n-en">(.*?)</script>',
                                  SHELL.read_text(encoding='utf-8'), re.S).group(1))
    assert {k: inline.get(k) for k in NEW} == {k: en[k] for k in NEW}
    assert [k for k in GONE if k in inline] == []


def test_the_vista_relay_texts_name_the_exact_path_the_limits_and_not_live_verified():
    # #285: our own texts (the relay README itself is the author's repo) give the exact path and its limits, the
    # safety rules and the licensing, and say plainly that the relay is not live-verified until it is checked
    root = Path(__file__).resolve().parents[1]
    eco = (root / 'docs' / 'ecosystem.md').read_text(encoding='utf-8')
    for must in ('| Mac | Experimental; not live-verified (we have not run it on our own goggles) |',
                 'Vista or DJI Air Unit, by radio, to **DJI FPV Goggles V1**',
                 'Two USB cables, both to the Mac; there is no direct V1 to Goggles 3 cable. Not for Goggles 2 or',
                 '| Windows | Not there yet: subtask R1', '| Linux | Not there yet: subtask R2',
                 'Nothing writes to `/system`; no reboot, no `setprop`, no `setenforce`',
                 'Address each device by its USB bus name, never by plugging order.',
                 'Remove serial numbers and tokens from every log you post.',
                 'the relay is AGPL-3.0 and reuses this program\'s receiver; this program is AGPL-3.0-or-later',
                 'do not open issues or pull requests in the author\'s'):
        assert must in eco, must
    for rel in ('README.md', 'CONTRIBUTORS.md'):
        text = (root / rel).read_text(encoding='utf-8')
        assert 'not live-verified' in text.lower(), rel
        assert 'we have not run it on our own goggles' in text, rel


def test_the_new_strings_name_no_date_no_number_and_no_banned_phrase():
    for path in LANGS:
        t = _table(path)
        for k in NEW:
            if k not in t:
                continue                                            # the test above names a missing key
            v = t[k]
            low = v.lower()
            assert not [b for b in BANNED if b in low], (path.name, k, v)
            # 187-n3-whole (owner): the N3 item now names the working firmware 01.00.0900 (a version, not a
            # promise or a benchmark), so it alone is exempt from the no-number rule; every other item stays bare.
            guards = (LATENCY_NUMBER, FUTURE_DATE) if k in ('shell.building_n3_t', 'shell.building_n3') \
                else (LATENCY_NUMBER, FUTURE_DATE, NUMBERS)
            for rx in guards:
                assert not rx.search(v), (path.name, k, v)
            assert not [s for s in SOON if s in low], (path.name, k, v)
            if path.stem == 'en':
                assert not WORDS.search(v), (k, v)
    # control: the checks are not blind
    for promise in ('Coming soon', 'ready in 2027', 'in March', 'next version', 'available now', 'Q2'):
        assert WORDS.search(promise) or NUMBERS.search(promise), promise
    for number in ('20 ms', 'by 15.01', '01.02.2027', '60 fps', 'loss 30%', '100 Hz'):
        assert NUMBERS.search(number), number
    assert any(b in 'it is fully reversible' for b in BANNED)


# ---- in the real window: headless Edge -----------------------------------------------------------------------------

def edge(tmp_path, shot=None, png=None, size=(1280, 900)):
    """Run the real shell.html in headless Edge with the fake API: the harness JSON, or a PNG when `png` is given
    (shot 'build' = Build it with us scrolled to the list, 'analog' = the drawer)."""
    ui = tmp_path / 'ui'
    shutil.copytree(UI, ui)
    shutil.copy(FAKE, ui / 'fake.js')
    shell = (ui / 'shell.html').read_text(encoding='utf-8')
    assert '<script>\n(function(){' in shell
    preamble = 'window.BWU = %s; window.SHOT = %s;' % (
        json.dumps(community.CommunityApi(None, None).build_with_us('')), json.dumps(shot))
    (ui / 'shell.html').write_text(shell.replace('<script>\n(function(){', '<script>' + preamble + '</script>'
                                                 '<script src="fake.js"></script>\n<script>\n(function(){', 1),
                                   encoding='utf-8')
    handler = type('Quiet', (http.server.SimpleHTTPRequestHandler,), {'log_message': lambda *a: None})
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), lambda *a, **k: handler(*a, directory=str(ui), **k))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = 'http://127.0.0.1:%d/shell.html' % srv.server_address[1]
    args = [EDGE, '--headless=new', '--disable-gpu', '--hide-scrollbars', '--user-data-dir=' + str(tmp_path / 'edge'),
            '--window-size=%d,%d' % size, '--virtual-time-budget=9000']
    try:
        args += ['--screenshot=' + str(png), url] if png else ['--dump-dom', url]
        r = subprocess.run(args, capture_output=True, timeout=120, text=True, encoding='utf-8', errors='replace')
    finally:
        srv.shutdown()
    if png:
        return r
    m = re.search(r'<pre id="b168-out">(.*?)</pre>', r.stdout, re.S)
    assert m, 'no harness output: ' + r.stdout[-400:] + r.stderr[-400:]
    return json.loads(m.group(1).replace('&quot;', '"').replace('&amp;', '&'))


def test_in_the_window_every_button_opens_its_link_and_the_analog_item_opens_the_drawer(tmp_path):
    if not os.path.exists(EDGE):
        pytest.skip(NO_BROWSER)
    out = edge(tmp_path)
    assert out['buildOpen'], out
    assert out['built'] == [{'door': d, 'url': u} for d, u in BUILDING.items()], out['built']
    assert out['buildMsg'] == '', out
    assert out['buildClosed'] and out['analogOpen'], out
    # 1.7.1: the drawer is the panel (it answered open()); no video, page or door button in it
    # 171-multi-panel: open() gets the row chosen on the Goggles screen (none in this page: null)
    # 1.10.4: the window's one question at its start (a run that another window left), before the drawer's open()
    assert out['analogCalls'] == [['snapshot'], ['open', None]] and out['mediaCount'] == 0 and out['doorCount'] == 0, out
    assert out['openedAfterBuild'] == [], out
    assert out['analogMsg'] == '' and out['windowStayed'] is True, out
