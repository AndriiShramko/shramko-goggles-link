"""AR gates in the window (gui/argates.py, gui/ui/screens/argates.html, the card on Home). No browser is opened, no network
is used, the settings live in pytest's folder. The tests set the video's address themselves, so they say the same before
and after it is known; only test_the_youtube_address_is_set looks at the real one."""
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

SCREEN = SCREENS / 'argates.html'
NETS = {'facebook': 'www.facebook.com', 'whatsapp': 'wa.me', 'telegram': 't.me', 'x': 'x.com', 'reddit': 'www.reddit.com'}
KINDS = {'code', 'tasks', 'page', 'video'} | set(NETS)
LANGS = sorted(p.stem for p in (UI / 'i18n').glob('*.json'))
SITE = 'drony-bydgoszcz.flyreelstudio.eu'
OWN_PAGE = {'pl': '/pl/gogle-dji/bramki-ar/', 'ru': '/ru/dji-goggles/ar-gates/', 'uk': '/uk/dji-goggles/ar-gates/'}
VIDEO = 'https://www.youtube.com/watch?v=abc_DEF-123'
WORDS = 'utm_source=goggles-link&utm_medium=button&utm_campaign=ar-gates-page'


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


# ---- the video ----------------------------------------------------------------------------------------------------

def test_the_youtube_address_is_set():
    assert argates.YOUTUBE, ('gui/argates.py YOUTUBE is empty: put the address of the video on YouTube there before the release. '
                             'Until then "Watch the video" and the share buttons use our own page.')
    assert argates.video() == argates.YOUTUBE, ('gui/argates.py YOUTUBE is not one of https://www.youtube.com/watch?v=<11>, '
                                                'https://youtu.be/<11>, https://www.youtube.com/shorts/<11>: ' + argates.YOUTUBE)


@pytest.mark.parametrize('good', [VIDEO, 'https://youtu.be/abc_DEF-123', 'https://www.youtube.com/shorts/abc_DEF-123'])
def test_the_video_is_watched_and_shared_where_it_is(tmp_path, monkeypatch, good):
    monkeypatch.setattr(argates, 'YOUTUBE', good)
    a, opens = api(tmp_path)
    assert a.open('video', 'ru')['url'] == good == opens[-1]
    assert a.state('ru')['link'] == good == argates.share_link('pl')
    for kind in NETS:
        assert urllib.parse.quote(good, safe='') in argates.address(kind, 'de') and SITE not in argates.address(kind, 'de'), kind
    assert argates.address('page', 'ru') == our_page('ru') + '?' + WORDS        # our page keeps its own button


@pytest.mark.parametrize('none', ['', 'https://www.youtube.com/watch?v=short', VIDEO + '4', VIDEO + '&t=1', VIDEO + '\n',
                                  'http://youtu.be/abc_DEF-123', 'https://youtube.com/watch?v=abc_DEF-123',
                                  'https://www.youtube.com.evil.example/watch?v=abc_DEF-123', 'https://youtu.be/abc DEF-123',
                                  'https://www.youtube.com/@shramko'])
def test_without_the_video_our_page_stands_in_and_no_button_is_dead(tmp_path, monkeypatch, none):
    monkeypatch.setattr(argates, 'YOUTUBE', none)
    a, opens = api(tmp_path)
    assert argates.video() == ''
    assert a.open('video', 'pl') == {'ok': True, 'kind': 'video', 'url': argates.address('page', 'pl')}
    assert opens == [our_page('pl') + '?' + WORDS]
    assert a.state('pl')['link'] == our_page('pl') + '?utm_source=share'


# ---- the addresses ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('video', ['', VIDEO], ids=['no video', 'video'])
def test_every_kind_has_one_address_and_nothing_else_opens(tmp_path, monkeypatch, video):
    monkeypatch.setattr(argates, 'YOUTUBE', video)
    a, opens = api(tmp_path)
    assert set(argates.KINDS) == KINDS
    where = dict(NETS, code='github.com', tasks='github.com', page=SITE, video='www.youtube.com' if video else SITE)
    for kind in sorted(KINDS):
        r = a.open(kind, 'en')
        p = urllib.parse.urlsplit(r['url'])
        assert r['ok'] and r['kind'] == kind and opens[-1] == r['url'] and (p.scheme, p.netloc) == ('https', where[kind]), kind
        assert ('goggles-link' in r['url']) is (p.netloc == SITE), kind       # our campaign words: on our site only
    n = len(opens)
    for bad in ('https://evil.example', VIDEO, '', None, 5, ['code'], {'code': 1}, 'CODE', '../code', 'share', 'code '):
        assert a.open(bad)['error']['code'] == 'unknown'
    assert len(opens) == n
    assert argates.address('code') == 'https://github.com/AndriiShramko/shramko-fpv-ar'
    assert argates.address('tasks') == 'https://github.com/AndriiShramko/shramko-fpv-ar/issues'


@pytest.mark.parametrize('video', ['', VIDEO], ids=['no video', 'video'])
@pytest.mark.parametrize('lang', LANGS)
def test_a_language_leads_to_its_page_and_its_words(monkeypatch, lang, video):
    monkeypatch.setattr(argates, 'YOUTUBE', video)
    link = video or our_page(lang) + '?utm_source=share'
    assert argates.share_link(lang) == link and argates.address('page', lang) == our_page(lang) + '?' + WORDS
    said = table(lang)['py.argates.share_text']
    for kind in NETS:
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(argates.address(kind, lang)).query, strict_parsing=True))
        if kind == 'whatsapp':
            assert q == {'text': said + ' ' + link}
        else:
            assert q.pop('u' if kind == 'facebook' else 'url') == link, kind
            assert set(q.values()) == (set() if kind == 'facebook' else {said}), kind


@pytest.mark.parametrize('bad', [None, 5, ['ru'], '../ru', 'ru/../../x', 'https://evil.example', 'xx', ''])
def test_a_strange_language_is_english(tmp_path, monkeypatch, bad):
    monkeypatch.setattr(argates, 'YOUTUBE', '')
    a, opens = api(tmp_path)
    assert a.state(bad)['link'] == our_page('en') + '?utm_source=share'
    assert a.open('telegram', bad)['url'] == argates.address('telegram', 'en') == opens[-1]


@pytest.mark.parametrize('opened', [False, OSError('no browser')])
def test_no_browser_is_said_with_the_address(tmp_path, opened):
    a, _o = api(tmp_path, opened=opened)
    e = a.open('code')['error']
    assert e['code'] == 'no_browser' and argates.REPO in e['text']


# ---- the card on Home ---------------------------------------------------------------------------------------------

def test_the_card_stays_closed_and_the_other_settings_stay(tmp_path):
    import gui.moves as moves
    i18n.save('pl', tmp_path)
    a, _o = api(tmp_path)
    assert a.state('pl') == {'ok': True, 'card': True, 'link': argates.share_link('pl'), 'repo': argates.REPO}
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
    buttons = {n.attrs.get('id'): n for n in card.iter() if n.tag == 'button'}
    assert list(buttons) == ['home-argates-poster', 'home-argates-watch', 'home-argates-more', 'home-argates-hide']
    # the poster and the button open the video in the browser, the third one opens the screen
    assert [k for k, b in buttons.items() if 'data-agw' in b.attrs] == ['home-argates-poster', 'home-argates-watch']
    assert "api.argates.open('video', ggl.lang || 'en')" in scripts(HOME)
    assert buttons['home-argates-more'].attrs['data-nav'] == 'argates'
    assert buttons['home-argates-watch'].text().strip() == 'Watch the video' == buttons['home-argates-poster'].attrs['aria-label']
    ids = [n.attrs.get('id') for n in root.iter()]
    assert ids.index('home-argates') < ids.index('home-moves')


def test_the_new_mark_is_on_the_newest_button():
    """AR gates has it, and Analog FPV keeps it (tests/test_gui_u166_analog.py asks for it); Million Moves gave it up."""
    side = next(n for n in parse(SHELL).iter() if n.attrs.get('id') == 'side')
    names = [n.attrs.get('data-nav') or 'analog' for n in side.children if any('newbadge' in c.cls() for c in n.iter())]
    assert names == ['argates', 'analog']
    assert HOME.read_text(encoding='utf-8').count('class="newbadge"') == 1


# ---- the screen ---------------------------------------------------------------------------------------------------

def test_the_page_passes_kinds_and_holds_no_address():
    src = SCREEN.read_text(encoding='utf-8')
    assert set(re.findall(r'data-ag="([a-z]+)"', src)) == KINDS
    assert not re.search(r'https?:|//[a-z]', re.sub(r'<!--.*?-->', '', src, flags=re.S).replace('icons.svg', ''))
    assert 'api.argates.open(b.dataset.ag, lang())' in scripts(SCREEN)
    for word in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write', 'window.open', 'location', 'fetch(', '<iframe'):
        assert word not in src, word
    syms = symbols()
    for n in parse(SCREEN).iter():
        if n.tag == 'button':
            assert has_icon(n) and (n.text().strip() or n.attrs.get('aria-label')), n.attrs
        if n.tag == 'use':
            assert re.fullmatch(r'icons\.svg#([a-z0-9]+)', n.attrs['href']).group(1) in syms


def test_the_program_holds_the_poster_and_no_film():
    """Owner 29.12: the video lives on YouTube, the program gets the link."""
    assert [p.name for p in (UI / 'argates').iterdir()] == ['gates.webp']
    poster = (UI / 'argates' / 'gates.webp').read_bytes()
    assert poster[8:12] == b'WEBP' and len(poster) < 100 * 1024
    for page in (SCREEN, HOME):
        assert [n.tag for n in parse(page).iter() if n.tag in ('video', 'audio', 'source', 'track', 'iframe')] == []
        hold = next(n for n in parse(page).iter() if n.attrs.get('src') == 'argates/gates.webp').parent
        assert hold.tag == 'button' and any(n.attrs.get('href') == 'icons.svg#play' for n in hold.iter())   # the play sign


def test_the_words_say_where_it_is_and_promise_nothing():
    text = ' '.join(parse(SCREEN).text().split())
    for words in ('In development', 'AGPL-3.0', 'ten minutes, on a table', 'With a live drone in a room: not yet',
                  'Only DJI Goggles 3 so far', 'does not install it'):
        assert words in text, words
    ours = {k: v for k, v in table('en').items() if 'argates' in k}
    said = ' '.join(ours.values()).lower()
    for never in ('soon', 'out now', 'download the gates', 'already works', 'real flight', 'i flew', 'latency',
                  'not supported', 'revolution', 'amazing'):
        assert never not in said, never
    assert not re.search(r'\b\d+ ?ms\b|\b20\d\d\b', said)
    assert all(ours.values()) and len(ours) == 26


@pytest.mark.parametrize('lang', LANGS)
def test_the_sentence_for_the_agent_names_the_repository_and_asks_first(lang):
    ask = table(lang)['argates.ask']
    for word in ('{url}', 'README.md', 'AGENTS.md', 'Shramko FPV AR', 'GitHub'):
        assert ask.count(word) == 1, word
    for key, value in table(lang).items():
        assert not ('argates' in key and '\u2014' in value), key
    if lang == 'en':
        assert ask.endswith('Do nothing to my goggles and send nothing to GitHub before I say yes.')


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
    assert "'gui.argates'" in spec and "(os.path.join(ROOT, 'gui', 'ui'), 'gui/ui')" in spec
