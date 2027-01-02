"""AR gates in the window (gui/argates.py, gui/ui/screens/argates.html, the card on Home). No browser is opened, no network
is used, the settings live in pytest's folder."""
import json
import re
import socket
import urllib.parse
from pathlib import Path

import pytest

from test_gui_ui_rules import HOME, SCREENS, SHELL, STATES, UI, has_icon, parse, scripts, shown_in, symbols

import gui.argates as argates
import gui.host as host
import gui.i18n as i18n
import gui.jsapi as js
import gui.links as links

SCREEN = SCREENS / 'argates.html'
NETS = {'whatsapp': 'wa.me', 'telegram': 't.me', 'facebook': 'www.facebook.com', 'x': 'x.com', 'reddit': 'www.reddit.com',
        'linkedin': 'www.linkedin.com'}
FIXED = {'connect'}                         # 1.10.5: the fixed address of the agent's door
KINDS = {'code', 'tasks', 'page', 'video'} | FIXED | set(NETS)
LANGS = sorted(p.stem for p in (UI / 'i18n').glob('*.json'))
SITE = 'drony-bydgoszcz.flyreelstudio.eu'
OWN_PAGE = {'pl': '/pl/gogle-dji/bramki-ar/', 'ru': '/ru/dji-goggles/ar-gates/', 'uk': '/uk/dji-goggles/ar-gates/'}
WORDS = 'utm_source=shramko_goggles_link&utm_medium=app&utm_campaign=ar_gates&utm_content=%s&utm_term=v' + links.program_version()


def table(lang):
    return json.loads((UI / 'i18n' / (lang + '.json')).read_text(encoding='utf-8'))


def api(tmp_path, opened=True):
    opens = []

    def opener(url):
        opens.append(url)
        if isinstance(opened, Exception):
            raise opened
        return opened
    return argates.ArGatesApi(None, None, opener=opener, base=tmp_path), opens


def our_page(lang):
    return 'https://%s%s' % (SITE, OWN_PAGE.get(lang, '/en/dji-goggles/ar-gates/'))


# ---- the addresses ------------------------------------------------------------------------------------------------

def test_every_kind_has_one_address_and_nothing_else_opens(tmp_path):
    a, opens = api(tmp_path)
    assert set(argates.KINDS) == KINDS
    where = dict(NETS, code=SITE, tasks=SITE, page=SITE, video=SITE, connect='fpv-ar.skills.flyreelstudio.eu')
    for kind in sorted(KINDS):
        r = a.open(kind, 'en')
        p = urllib.parse.urlsplit(r['url'])
        assert r['ok'] and r['kind'] == kind and opens[-1] == r['url'] and (p.scheme, p.netloc) == ('https', where[kind]), kind
        assert ('shramko_goggles_link' in r['url']) is (p.netloc == SITE), kind       # our campaign words: on our site only
    n = len(opens)
    for bad in ('https://evil.example', '', None, 5, ['code'], {'code': 1}, 'CODE', '../code', 'share', 'code '):
        assert a.open(bad)['error']['code'] == 'unknown'
    assert len(opens) == n


@pytest.mark.parametrize('lang', LANGS)
def test_a_language_leads_to_its_page_its_film_and_its_words(tmp_path, lang):
    link = our_page(lang) + '?utm_source=share'
    text, title = table(lang)['py.argates.share_text'], table(lang)['py.argates.share_title']
    assert argates.address('page', lang) == our_page(lang) + '?' + WORDS % 'page'
    assert argates.address('video', lang) == our_page(lang) + 'video/?' + WORDS % 'video'      # the site sends the person on
    for kind in ('code', 'tasks'):
        assert argates.address(kind, lang) == our_page(lang) + kind + '/?' + WORDS % kind
    state = api(tmp_path)[0].state(lang)
    assert state['guide'] == our_page(lang) + 'index.md'
    assert state['link'] == link and state['paste'] == text + ' ' + link
    want = {'whatsapp': {'text': text + ' ' + link}, 'telegram': {'url': link, 'text': text}, 'facebook': {'u': link},
            'x': {'text': text, 'url': link}, 'reddit': {'url': link, 'title': title}, 'linkedin': {'url': link}}
    assert set(want) == set(NETS)
    for kind, words in want.items():
        q = urllib.parse.parse_qsl(urllib.parse.urlsplit(argates.address(kind, lang)).query, strict_parsing=True)
        assert dict(q) == words and len(q) == len(words), kind


def test_no_address_of_the_place_where_the_film_or_the_code_is():
    """Owner 29.12: the film goes to YouTube later; 30.12: the code moved to another repository a day before the release. The
    program holds only our own permanent addresses of both. The package of the program itself: gui/argates_app.py RELEASE."""
    for name in ('gui/argates.py', 'gui/ui/screens/argates.html'):
        assert not re.search(r'youtu|github\.com|githubusercontent', (UI.parent.parent / name).read_text(encoding='utf-8'), re.I), name


@pytest.mark.parametrize('bad', [None, 5, ['ru'], '../ru', 'ru/../../x', 'https://evil.example', 'xx', ''])
def test_a_strange_language_is_english(tmp_path, bad):
    a, opens = api(tmp_path)
    assert a.state(bad)['link'] == our_page('en') + '?utm_source=share'
    assert a.open('telegram', bad)['url'] == argates.address('telegram', 'en') == opens[-1]


@pytest.mark.parametrize('opened', [False, OSError('no browser')])
def test_no_browser_is_said_with_the_address(tmp_path, opened):
    a, _o = api(tmp_path, opened=opened)
    e = a.open('code')['error']
    assert e['code'] == 'no_browser' and our_page('en') + 'code/' in e['text']


# ---- the card on Home ---------------------------------------------------------------------------------------------

def test_the_card_stays_closed_and_the_other_settings_stay(tmp_path):
    import gui.moves as moves
    i18n.save('pl', tmp_path)
    a, _o = api(tmp_path)
    assert a.state('pl')['card'] is True and set(a.state()) == {'ok', 'card', 'link', 'guide', 'paste', 'mcp'}
    assert a.hide_card() == {'ok': True, 'card': False}
    assert api(tmp_path)[0].state()['card'] is False and i18n.saved(tmp_path) == 'pl'
    assert moves.MovesApi(None, None, base=tmp_path).state()['card'] is True        # the other card is its own choice


def test_a_card_that_could_not_be_closed_is_an_answer(tmp_path):
    folder = tmp_path / 'file'
    folder.write_text('not a folder', encoding='utf-8')
    a, _o = api(folder)
    assert a.hide_card()['error']['code'] == 'not_saved' and a.state()['card'] is True


def test_the_card_is_the_first_of_the_two_never_over_the_picture_and_starts_hidden():
    root = parse(HOME)
    card = next(n for n in root.iter() if n.attrs.get('id') == 'home-argates')
    assert 'hidden' in card.attrs
    assert {s for s in STATES if shown_in(card, s)} == {'checking', 'nogoggles', 'ready', 'ended', 'error'}
    buttons = {n.attrs.get('id') or n.attrs.get('data-agapp'): n for n in card.iter() if n.tag == 'button'}
    # the first button of the row installs and opens; Stop stands in its place while the program is fetched
    assert list(buttons) == ['home-argates-poster', 'go', 'stop', 'home-argates-watch', 'home-argates-connect', 'home-argates-hide']
    assert 'go' in buttons['go'].cls() and buttons['go'].text().strip() == 'Install and open' and 'hidden' in buttons['stop'].attrs
    # the poster and the button open the film in the browser, the third one opens the screen
    assert [k for k, b in buttons.items() if 'data-agw' in b.attrs] == ['home-argates-poster', 'home-argates-watch']
    assert "api.argates.open('video', ggl.lang || 'en')" in scripts(HOME)
    assert buttons['home-argates-connect'].attrs['data-nav'] == 'argates'
    assert buttons['home-argates-watch'].text().strip() == 'Watch the film' == buttons['home-argates-poster'].attrs['aria-label']
    assert 'Scan the room with the drone in a few minutes, pick a track and fly. In a hurry? Try it at once' in ' '.join(card.text().split())
    ids = [n.attrs.get('id') for n in root.iter()]
    assert ids.index('home-argates') < ids.index('home-moves')


def test_the_new_mark_is_on_the_newest_button():
    """AR gates has it, and Analog FPV keeps it (tests/test_gui_u166_analog.py asks for it); Million Moves gave it up."""
    side = next(n for n in parse(SHELL).iter() if n.attrs.get('id') == 'side')
    names = [n.attrs.get('data-nav') or 'analog' for n in side.children if any('newbadge' in c.cls() for c in n.iter())]
    assert names == ['argates', 'analog']
    badges = [n for n in parse(HOME).iter() if 'newbadge' in n.cls()]
    assert [n.attrs['data-i18n'] for n in badges] == ['argates.badge']


# ---- the screen ---------------------------------------------------------------------------------------------------

def test_the_page_passes_kinds_and_holds_no_address():
    src = SCREEN.read_text(encoding='utf-8')
    assert set(re.findall(r'data-ag="([a-z]+)"', src)) == KINDS
    assert not re.search(r'https?:|//[a-z]', re.sub(r'<!--.*?-->', '', src, flags=re.S).replace('icons.svg', ''))
    assert 'api.argates.open(b.dataset.ag, lang())' in scripts(SCREEN)
    paste = tuple(re.findall(r'data-ag="([a-z]+)" data-paste', src))          # the words first, then the network
    assert paste == argates.PASTE and 'put(paste).then(' in scripts(SCREEN)
    for word in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write', 'window.open', 'location', 'fetch(', '<iframe'):
        assert word not in src, word
    syms = symbols()
    for n in parse(SCREEN).iter():
        if n.tag == 'button':
            assert has_icon(n) and (n.text().strip() or n.attrs.get('aria-label')), n.attrs
        if n.tag == 'use':
            assert re.fullmatch(r'icons\.svg#([a-z0-9]+)', n.attrs['href']).group(1) in syms


def test_the_program_holds_the_poster_and_no_film():
    """Owner 29.12: the film is not in the program, the program gets a link."""
    assert [p.name for p in (UI / 'argates').iterdir()] == ['gates.webp']
    poster = (UI / 'argates' / 'gates.webp').read_bytes()
    assert poster[8:12] == b'WEBP' and len(poster) < 100 * 1024
    for page in (SCREEN, HOME):
        assert [n.tag for n in parse(page).iter() if n.tag in ('video', 'audio', 'source', 'track', 'iframe')] == []
        hold = next(n for n in parse(page).iter() if n.attrs.get('src') == 'argates/gates.webp').parent
        assert hold.tag == 'button' and any(n.attrs.get('href') == 'icons.svg#playsign' for n in hold.iter())


def test_the_words_say_where_it_is_and_promise_nothing():
    text = ' '.join(parse(SCREEN).text().split())
    for words in ('What you can do today', 'The best way: scan your room with the drone and fly in it.', 'The program makes a 3D room of it',
                  'Try it at once, without a scan', 'mend it with Bigger and Smaller', 'with a scan the gates stand better',
                  'It is an open task: connect your AI agent.',
                  'Move the gates with the mouse', 'ten real race tracks (RaceGOW)', 'any drone whose picture is in your DJI Goggles 3',
                  'Begin slowly, and where there is plenty of room.', 'The film is a preview on a computer.',
                  'The code is open'):
        assert words in text, words
    for gone in ('nothing to install', 'one gate', 'on a table', 'In development', 'Nobody', 'No date', 'not for flying', 'alpha',
                 'not yet', 'live video of'):      # owner 2.1.
        assert gone not in text, gone
    ours = {k: v for k, v in table('en').items() if 'argates' in k}
    said = ' '.join(ours.values()).lower()
    for never in ('soon', 'out now', 'download the gates', 'already works', 'real flight', 'i flew', 'latency',
                  'not supported', 'revolution', 'amazing'):
        assert never not in said, never
    assert not re.search(r'\b\d+ ?ms\b', said)
    assert all(ours.values())
    assert not {'argates.try', 'argates.today_flat', 'argates.today_yours', 'argates.today_now', 'argates.today_try'} & set(ours)


OUR_ROOM = {'cs': 'ukázkov', 'de': 'beispielraum', 'en': 'sample', 'es': 'de ejemplo', 'fr': 'd’exemple', 'hi': 'नमूना', 'hu': 'mintaszob',
            'id': 'ruang contoh', 'it': 'di esempio', 'nl': 'voorbeeldkamer', 'pl': 'przykładow', 'pt-BR': 'de exemplo', 'ru': '-пример',
            'tr': 'örnek', 'uk': 'приклад', 'zh-Hans': '示例'}


@pytest.mark.parametrize('lang', LANGS)
def test_the_scan_of_the_own_room_comes_first_and_our_room_nowhere(lang):
    """Owner 2.1.2027: with a scan the gates stand better, so it is the way we recommend; the try without one comes second and
    asks for help, once. Our scanned room is for the agents' tests."""
    t = {k: v for k, v in table(lang).items() if 'argates' in k}
    for key, value in t.items():
        assert OUR_ROOM[lang] not in value.lower(), key
        assert not re.search(r'\d\s?(MB|GB|МБ|ГБ|Mo|Go)\b', value), key         # the size comes from RELEASE
        assert not re.search(r'98 ?%', value), key
    assert 'RaceGOW' in t['argates.today_gates'] and '3D' in t['argates.today_scan'] and '3D' not in t['argates.today_fly']
    bigger = '«Больше» и «Меньше»' if lang == 'ru' else 'Bigger'               # the AR window speaks Russian and English
    assert bigger in t['argates.today_fly'] and bigger not in t['argates.today_scan']
    shown = [n.attrs['data-i18n'] for n in parse(SCREEN).iter() if n.tag == 'li' and n.attrs.get('data-i18n', '').startswith('argates.today_')]
    assert shown == ['argates.today_scan', 'argates.today_fly', 'argates.today_gates']


def test_the_documents_lead_nobody_into_our_room_and_name_no_size():
    root = UI.parents[1]
    for name in ('README.md', 'docs/FAQ.md', 'docs/releases/1.10.5.md', 'docs/releases/1.10.3.md', 'docs/STATUS.md', 'base/rules/beside.yaml'):
        text = (root / name).read_text(encoding='utf-8')
        assert 'sample room' not in text and '230 MB' not in text and 'No scan needed' not in text, name
    llms = (root / 'llms.txt').read_text(encoding='utf-8')          # one line for an agent's own tests
    assert 'sample room' not in llms and llms.count('`ar.py get sample`') == 1


@pytest.mark.parametrize('lang', LANGS)
def test_the_line_for_the_agent_names_the_guide_and_asks_first(lang):
    t = table(lang)
    assert t['argates.ask'].count('{url}') == 1
    assert t['argates.what'].startswith(t['argates.card_text']) and len(t['argates.what']) > len(t['argates.card_text'])
    for key, value in t.items():
        assert not ('argates' in key and '\u2014' in value), key
    if lang == 'en':        # word for word the line of the project's own page
        assert t['argates.ask'].replace('{url}', argates.guide('en')) == (
            'Read https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/ar-gates/index.md and guide me, '
            'in my language, step by step: what this project can do today, how I try it, how I help. Do nothing to my goggles '
            'without my yes.')


def test_nothing_here_reads_the_network(tmp_path, monkeypatch):
    monkeypatch.setattr(socket, 'socket', lambda *x, **k: pytest.fail('a socket'))
    monkeypatch.setattr(socket, 'create_connection', lambda *x, **k: pytest.fail('a connection'))
    a, opens = api(tmp_path)
    a.state('ru'), a.hide_card(), a.open('video', 'ru')
    assert len(opens) == 1
    src = Path(argates.__file__).read_text(encoding='utf-8')
    assert not re.search(r'urllib\.request|http\.client|urlopen|requests|import socket', src)


def test_the_window_uses_this_module():
    a = host.lane_handler('argates', 'ArGatesApi', None, host.Bus())
    assert isinstance(a, argates.ArGatesApi) and isinstance(a, js.ArGatesApi)
    assert "argates = lane_handler('argates', 'ArGatesApi'" in Path(host.__file__).read_text(encoding='utf-8')
    spec = (UI.parent.parent / 'packaging' / 'ShramkoGogglesLink-Setup.spec').read_text(encoding='utf-8')
    assert all("'gui.%s'" % m in spec for m in ('argates', 'argates_app', 'argates_goggles')) and "(os.path.join(ROOT, 'gui', 'ui'), 'gui/ui')" in spec
