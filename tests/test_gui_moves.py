"""Million Moves in the window (gui/moves.py, gui/ui/screens/moves.html, the card on Home). No browser is opened, no
network is used, the settings live in pytest's folder."""
import io
import json
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import pytest

from test_gui_ui_rules import HOME, SCREENS, STATES, UI, has_icon, parse, scripts, shown_in, symbols

import gui.host as host
import gui.i18n as i18n
import gui.jsapi as js
import gui.moves as moves

MOVES = SCREENS / 'moves.html'
KINDS = {'ai', 'fly', 'site', 'code'}


def entry(n, day='2026-12-25', **who):
    return {'id': 'n%d' % n, 'at': '%sT10:%02d:00.000Z' % (day, n), 'kind': 'new', 'who': who or {'en': 'News %d' % n}}


def body(*entries):
    return json.dumps({'news': list(entries)}).encode('utf-8')


def api(tmp_path, answer=b'', opened=True, off=False, **kw):
    reads, opens = [], []

    def get(url, timeout, cap):
        reads.append((url, timeout, cap))
        if isinstance(answer, Exception):
            raise answer
        return answer

    def opener(url):
        opens.append(url)
        if isinstance(opened, Exception):
            raise opened
        return opened
    return moves.MovesApi(None, None, get=get, opener=opener, base=tmp_path, off=lambda: off, **kw), reads, opens


# ---- the pages it opens -------------------------------------------------------------------------------------------

def test_the_four_pages_and_nothing_else(tmp_path):
    a, _reads, opens = api(tmp_path)
    assert set(moves.LINKS) == KINDS
    for kind in sorted(KINDS):
        r = a.open(kind)
        assert r == {'ok': True, 'kind': kind, 'url': moves.LINKS[kind]} and opens[-1] == moves.LINKS[kind]
        p = urllib.parse.urlsplit(moves.LINKS[kind])
        assert p.scheme == 'https' and p.netloc == ('github.com' if kind == 'code' else moves.HOST)
    n = len(opens)
    for bad in ('https://evil.example', '', None, 5, ['ai'], 'AI', '../ai'):
        assert a.open(bad)['error']['code'] == 'unknown'
    assert len(opens) == n


def test_the_links_carry_words_the_games_counter_knows():
    """site/public/measure.js of the game: a campaign outside this form is counted as `other`; the anchor that opens
    "Connect your AI" must stay the last part of the address."""
    for kind in ('ai', 'fly', 'site'):
        p = urllib.parse.urlsplit(moves.LINKS[kind])
        q = dict(urllib.parse.parse_qsl(p.query))
        assert q['utm_source'] == 'goggles-link' and q['utm_medium'] == 'button'
        assert re.fullmatch(r'moves(-[a-z]{2,14}|-[0-9]{1,4}){1,3}', q['utm_campaign'])
    assert moves.LINKS['ai'].endswith('#ai') and urllib.parse.urlsplit(moves.LINKS['ai']).path == '/world/'
    assert dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(moves.LINKS['fly']).query))['fly'] == '1'


@pytest.mark.parametrize('opened', [False, OSError('no browser')])
def test_no_browser_is_said_with_the_address(tmp_path, opened):
    a, _r, _o = api(tmp_path, opened=opened)
    e = a.open('ai')['error']
    assert e['code'] == 'no_browser' and moves.LINKS['ai'] in e['text']


# ---- the card on Home ---------------------------------------------------------------------------------------------

def test_the_card_stays_closed_and_the_other_settings_stay(tmp_path):
    i18n.save('pl', tmp_path)
    a, _r, _o = api(tmp_path)
    assert a.state() == {'ok': True, 'card': True, 'guide': 'https://moves.flyreelstudio.eu/llms.txt'}
    assert a.hide_card() == {'ok': True, 'card': False}
    again, _r, _o = api(tmp_path)
    assert again.state()['card'] is False and i18n.saved(tmp_path) == 'pl'


def test_a_card_that_could_not_be_closed_is_an_answer(tmp_path):
    folder = tmp_path / 'file'
    folder.write_text('not a folder', encoding='utf-8')
    a, _r, _o = api(folder)
    assert a.hide_card()['error']['code'] == 'not_saved' and a.state()['card'] is True


def test_the_card_is_never_over_the_picture_and_starts_hidden():
    card = next(n for n in parse(HOME).iter() if n.attrs.get('id') == 'home-moves')
    assert 'hidden' in card.attrs
    assert {s for s in STATES if shown_in(card, s)} == {'checking', 'nogoggles', 'ready', 'ended', 'error'}
    ids = [n.attrs.get('id') for n in card.iter() if n.tag == 'button']
    assert ids == ['home-moves-ai', 'home-moves-more', 'home-moves-hide']
    assert 'only for people who have an AI agent' in ' '.join(card.text().split())


# ---- what is new in the game --------------------------------------------------------------------------------------

def test_the_newest_four_in_the_windows_language(tmp_path):
    es = [entry(n, en='E%d' % n, ru='Р%d' % n) for n in range(1, 7)] + [entry(9, '2026-12-01', en='old')]
    a, reads, _o = api(tmp_path, body(*es))
    assert [i['text'] for i in a.news('ru')['items']] == ['Р6', 'Р5', 'Р4', 'Р3']
    assert a.news('pl')['items'][0] == {'day': '2026-12-25', 'text': 'E6'}      # the game has no Polish here: English
    assert a.news(None)['items'][0]['text'] == 'E6' and a.news({'x': 1})['items'][0]['text'] == 'E6'
    assert reads == [(moves.NEWS_URL, moves.TIMEOUT_S, moves.NEWS_MAX_BYTES)]       # one read per run
    assert urllib.parse.urlsplit(moves.NEWS_URL).query == ''


def test_a_region_falls_back_to_its_language():
    got = moves.parse_news(body(entry(1, en='E', pt='P', zh='Z')))
    assert moves.in_language(got, 'pt-BR')[0]['text'] == 'P' and moves.in_language(got, 'zh-Hans')[0]['text'] == 'Z'


def test_nothing_is_read_before_the_screen_or_when_the_checks_are_off(tmp_path, monkeypatch):
    a, reads, _o = api(tmp_path, body(entry(1)))
    a.state(), a.open('ai'), a.hide_card()
    assert reads == []
    a, reads, _o = api(tmp_path, body(entry(1)), off=True)
    assert a.news('en') == {'ok': True, 'items': []} and reads == []
    b = moves.MovesApi(None, None, get=lambda *x: pytest.fail('read'), base=tmp_path)
    b._use_argv(['--gui', '--no-update-check'])
    assert b.news('en')['items'] == []
    c = moves.MovesApi(None, None, get=lambda *x: pytest.fail('read'), base=tmp_path)
    monkeypatch.setenv('SHRAMKO_NO_UPDATE_CHECK', '1')
    assert c.news('en')['items'] == []


@pytest.mark.parametrize('answer', [
    b'', b'\xff\xfe', b'[]', b'{}', b'{"news": 5}', b'{"news": [1, null, [], {}]}', b'[' * 100000,
    body({'at': '2026-12-25T10:00:00Z', 'who': 'text'}), body({'at': 5, 'who': {'en': 'x'}}),
    body({'at': 'yesterday', 'who': {'en': 'x'}}), body(entry(1, en='')), body(entry(1, ru='без английского')),
    body(entry(1, en=['x'])), OSError('no network'), ValueError('too large')], ids=lambda v: type(v).__name__)
def test_anything_else_is_no_news(tmp_path, answer):
    a, _r, _o = api(tmp_path, answer)
    assert a.news('en') == {'ok': True, 'items': []}


def test_the_text_is_one_clean_short_line():
    t = moves.parse_news(body(entry(1, en='a\u202eb\n<b>c</b>\x00' + 'x' * 900)))[0]['text']['en']
    assert t.startswith('a b <b>c</b> ') and len(t) == moves.NEWS_TEXT_CAP


def test_a_slow_answer_does_not_hold_the_screen(tmp_path):
    gate = threading.Event()
    a = moves.MovesApi(None, None, get=lambda *x: gate.wait(20) and body(entry(1)), base=tmp_path, off=lambda: False,
                       wait_cap_s=0.05)
    assert a.news('en')['items'] == []
    gate.set()
    a._worker.join(5)
    assert a.news('en')['items'][0]['text'] == 'News 1'


class Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_the_read_is_one_plain_get(monkeypatch):
    seen = []

    class Opener:
        def open(self, req, timeout):
            seen.append((req, timeout))
            return Answer(b'x' * size)
    handlers = []
    monkeypatch.setattr(urllib.request, 'build_opener', lambda *h: handlers.extend(h) or Opener())
    size = 10
    assert moves.http_get_news() == b'x' * 10
    req, timeout = seen[0]
    assert req.full_url == moves.NEWS_URL and req.get_method() == 'GET' and req.data is None and timeout == 3.0
    assert {k.lower() for k in req.headers} == {'user-agent', 'accept'} and req.headers['User-agent'] == 'ShramkoGogglesLink'
    assert handlers[0] is moves._NoRedirect and isinstance(handlers[1], moves._Held) and len(handlers) == 2
    size = moves.NEWS_MAX_BYTES + 1
    with pytest.raises(ValueError):
        moves.http_get_news()
    with pytest.raises(ValueError):
        moves.http_get_news('https://evil.example/news')
    assert len(seen) == 2


@pytest.mark.parametrize('piece', [b'HTTP/1.1 100 Continue\r\n\r\n', b'X-A: 1\r\n'], ids=['continue', 'headers'])
def test_an_answer_that_never_begins_ends_at_the_deadline(monkeypatch, piece):
    """The time limit of a socket holds per read; a server that keeps talking before the answer must not keep the thread."""
    srv, stop = socket.create_server(('127.0.0.1', 0)), threading.Event()

    def talk():
        c, _ = srv.accept()
        with c:
            c.recv(4096)
            try:
                if piece.startswith(b'X'):
                    c.sendall(b'HTTP/1.1 200 OK\r\n')
                while not stop.wait(0.02):
                    c.sendall(piece)
            except OSError:
                pass
    t = threading.Thread(target=talk, daemon=True)
    t.start()
    monkeypatch.setattr(moves, 'NEWS_URL', 'http://127.0.0.1:%d/' % srv.getsockname()[1])
    began = time.monotonic()
    try:
        with pytest.raises(Exception):      # noqa: B017  (which one depends on where the end met it)
            moves.http_get_news(moves.NEWS_URL, timeout=0.5)
        assert time.monotonic() - began < 2
    finally:
        stop.set()
        t.join(3)
        srv.close()


def test_a_day_that_does_not_exist_is_dropped():
    body = json.dumps({'news': [{'at': '2026-19-39', 'who': {'en': 'no'}}, {'at': '2026-12-25T10:00', 'who': {'en': 'yes'}}]})
    assert [e['day'] for e in moves.parse_news(body.encode())] == ['2026-12-25']


def test_a_redirect_is_not_followed():
    assert moves._NoRedirect().redirect_request(None, None, 302, 'Found', {}, 'https://evil.example/') is None
    assert issubclass(moves._NoRedirect, urllib.request.HTTPRedirectHandler) and urllib.error.HTTPError


# ---- the screen ---------------------------------------------------------------------------------------------------

def test_the_first_words_say_for_whom_the_game_is():
    text = ' '.join(parse(MOVES).text().split())
    first = 'This game is only for people who have an AI agent.'
    assert text.index(first) < text.index('Start in three steps')
    for words in ('Without an agent the game has no point', 'the only limit is your imagination', 'blocks today',
                  'The usual ChatGPT chat can not enter yet', 'early test', 'are public'):
        assert words in text, words
    for never in ('photoreal', 'realistic', 'reward', 'earn', 'prize'):       # the game has none of these today
        assert never not in text.lower(), never


def test_the_page_passes_kinds_and_shows_news_as_text():
    src = MOVES.read_text(encoding='utf-8')
    assert set(re.findall(r'data-mm="([a-z]+)"', src)) == KINDS
    code = scripts(MOVES)
    assert not re.search(r'https?:|//[a-z]', re.sub(r'<!--.*?-->', '', src, flags=re.S).replace('icons.svg', ''))
    assert 'api.moves.open(b.dataset.mm)' in code and 's.textContent = n.text' in code
    for word in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write', 'window.open', 'location', 'fetch('):
        assert word not in src, word
    syms = symbols()
    for n in parse(MOVES).iter():
        if n.tag == 'button':
            assert has_icon(n) and n.text().strip(), n.attrs
        if n.tag == 'use':
            assert re.fullmatch(r'icons\.svg#([a-z0-9]+)', n.attrs['href']).group(1) in syms


def test_the_question_for_the_agent_is_ours_and_asks_before_it_joins():
    """The sentence a person pastes into their agent comes from this program, never from the network, and names the
    game's own guide."""
    for f in sorted((UI / 'i18n').glob('*.json')):
        d = json.loads(f.read_text(encoding='utf-8'))
        assert d['moves.question'].count('{url}') == 1 and 'Shramko Million Moves' in d['moves.question'], f.name
    en = json.loads((UI / 'i18n' / 'en.json').read_text(encoding='utf-8'))
    assert en['moves.question'].endswith('Do not join before I say yes.')
    assert (UI / 'moves' / 'fly.webp').read_bytes()[8:12] == b'WEBP'


def test_the_window_uses_this_module():
    a = host.lane_handler('moves', 'MovesApi', None, host.Bus())
    assert isinstance(a, moves.MovesApi) and isinstance(a, js.MovesApi)
    spec = (UI.parent.parent / 'packaging' / 'ShramkoGogglesLink-Setup.spec').read_text(encoding='utf-8')
    assert "'gui.moves'" in spec
