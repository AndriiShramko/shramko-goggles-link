"""Million Moves in the window (1.10.0, owner 25.12): the author's open game, built by the players' own AI agents.

A card on Home and a screen of its own say what it is, for whom (people who have an AI agent) and how to begin. The page
passes a kind ('ai', 'fly', 'site', 'code'), never an address; every page opens in the default browser.

What is new in the game comes from the game itself, so the screen stays true between two versions of this program:
`GET NEWS_URL` (one host, https only, 3 s, at most 128 KB, no redirect, no cookie, no query, no identifier), started only
when the person opens the Million Moves screen, once per run, never with --no-update-check. The game's server sees the
IP address, the time and the program's name without a version. Of the answer only a day and one sentence per entry
survive `parse_news`; the page shows them as text. The sentence for the person's AI is never taken from the network.
No answer: no block.
Nothing here touches the goggles, adb or USB.
"""
import http.client
import json
import socket
import threading
import time
import urllib.request
import webbrowser

from gui import community, i18n
from gui import jsapi as js
from gui.i18n import tr

HOST = 'moves.flyreelstudio.eu'
BASE = 'https://' + HOST
CODE = 'https://github.com/AndriiShramko/shramko-million-moves'
GUIDE = BASE + '/llms.txt'              # what an AI reads about the game; the page puts it into the person's question


def _page(path, button, anchor=''):
    """A page of the game with the tags its own counter knows (site/public/measure.js: words from its lists only)."""
    query = 'utm_source=goggles-link&utm_medium=button&utm_campaign=moves-app-' + button
    return BASE + path + ('&' if '?' in path else '?') + query + anchor


LINKS = {'ai': _page('/world/', 'ai', '#ai'),                  # the game's window "Connect your AI" is open at once
         'fly': _page('/world/?fly=1&from=goggles', 'fly'),    # the game's own way in for pilots: move a stick and fly
         'site': _page('/', 'site'),
         'code': CODE}
NEWS_URL = BASE + '/api/world/news'
NEWS_MAX_BYTES = 128 * 1024
NEWS_SHOWN = 4
NEWS_TEXT_CAP = 260
TIMEOUT_S = 3.0
WAIT_CAP_S = 3.5
CARD_KEY = 'moves_card'                 # false in the window's settings: the person closed the card on Home
NO_BROWSER_TEXT = 'Could not open the browser. Open {url} yourself.'
UNKNOWN_TEXT = 'This link is not offered here.'
NOT_SAVED_TEXT = 'The choice could not be saved: {error}'


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None                     # urllib then raises HTTPError: no data


class _Held(urllib.request.HTTPHandler, urllib.request.HTTPSHandler):
    """Keeps the connection, so the deadline can end it while the headers are still on their way."""
    conn = None

    def _hold(self, kind, req):
        def make(host, **kw):
            self.conn = kind(host, **kw)
            return self.conn
        return self.do_open(make, req)

    def http_open(self, req):
        return self._hold(http.client.HTTPConnection, req)

    def https_open(self, req):
        return self._hold(http.client.HTTPSConnection, req)

    def end(self):
        try:
            self.conn.sock.shutdown(socket.SHUT_RDWR)
        except (AttributeError, OSError):
            pass                        # no connection yet, or the answer has begun: the loop below watches the time


def http_get_news(url=NEWS_URL, timeout=TIMEOUT_S, cap=NEWS_MAX_BYTES):
    """The body bytes of the one address, or an exception (another address, a redirect, too slow, larger than `cap`)."""
    if url != NEWS_URL:
        raise ValueError('not the news address')
    req = urllib.request.Request(url, method='GET', headers={'User-Agent': 'ShramkoGogglesLink',
                                                             'Accept': 'application/json'})
    deadline = time.monotonic() + timeout       # `timeout` holds per read only: a dripping answer ends here
    held = _Held()
    timer = threading.Timer(timeout, held.end)
    timer.daemon = True
    timer.start()
    try:
        answer = urllib.request.build_opener(_NoRedirect, held).open(req, timeout=timeout)
    finally:
        timer.cancel()
    with answer as r:
        read, body = getattr(r, 'read1', r.read), b''
        while len(body) <= cap:
            if time.monotonic() > deadline:
                raise TimeoutError('the answer took longer than %g s' % timeout)
            piece = read(cap + 1 - len(body))
            if not piece:
                return body
            body += piece
    raise ValueError('the answer is larger than %d bytes' % cap)


def parse_news(body):
    """[{'day', 'text': {language: sentence}}], the newest first, at most NEWS_SHOWN; [] for anything else."""
    try:
        entries = json.loads(bytes(body).decode('utf-8'))['news']
    except Exception:  # noqa: BLE001  (bad JSON, bad UTF-8, another shape, nesting too deep)
        return []
    out = []
    for e in entries if isinstance(entries, list) else []:
        at, who = (e.get('at'), e.get('who')) if isinstance(e, dict) else (None, None)
        if not isinstance(at, str) or not community.clean_date(at[:10]) or not isinstance(who, dict):
            continue
        text = {k: community.clean_text(v, NEWS_TEXT_CAP) for k, v in who.items()
                if isinstance(k, str) and i18n.CODE.match(k)}
        text = {k: v for k, v in text.items() if v}
        if text.get('en'):
            out.append((at[:40], {'day': at[:10], 'text': text}))
    out.sort(key=lambda p: p[0], reverse=True)
    return [e for _at, e in out[:NEWS_SHOWN]]


def in_language(entries, lang):
    """[{'day', 'text'}] in the window's language where the game has it, else in English."""
    lang = lang if isinstance(lang, str) else 'en'
    return [{'day': e['day'], 'text': e['text'].get(lang) or e['text'].get(lang.split('-')[0]) or e['text']['en']}
            for e in entries]


class MovesApi(js.MovesApi):
    """`MovesApi(session, emit)`, built by gui/host.py lane_handler. Tests inject `get`, `opener`, `base` (the settings
    folder) and `off` (are the program's network checks switched off)."""

    def __init__(self, session, emit, get=None, opener=None, base=None, off=None, wait_cap_s=WAIT_CAP_S):
        self._get, self._open, self._base = get or http_get_news, opener or webbrowser.open, base
        self._argv, self._wait_cap_s = (), wait_cap_s
        self._off = off or self._switched_off
        self._lock = threading.Lock()
        self._worker, self._news = None, []

    def _use_argv(self, argv):
        self._argv = tuple(argv)

    def _switched_off(self):
        from gui import stats
        return stats.switched_off(self._argv)

    def _card(self):
        try:
            return i18n.read_settings(self._base).get(CARD_KEY) is not False
        except Exception:  # noqa: BLE001
            return True

    @staticmethod
    def _closed(data):
        data['window'] = dict(data.get('window') or {}, **{CARD_KEY: False})      # the other keys stay

    def state(self):
        return js.ok(card=self._card(), guide=GUIDE)

    def hide_card(self):
        try:
            if not i18n._settings().update(self._closed, i18n.settings_path(self._base)):
                raise OSError('the settings file could not be written')
        except Exception as e:  # noqa: BLE001 - an answer, never an exception out of the API
            return js.fail('not_saved', tr('py.home.match_not_saved', NOT_SAVED_TEXT, error=e))
        return js.ok(card=False)

    def open(self, kind):
        if not isinstance(kind, str) or kind not in LINKS:
            return js.fail('unknown', tr('py.link.unknown', UNKNOWN_TEXT))
        url = LINKS[kind]
        try:
            opened = self._open(url)
        except Exception:  # noqa: BLE001
            opened = False
        if opened is False:
            return js.fail('no_browser', tr('py.update.no_browser', NO_BROWSER_TEXT, url=url))
        return js.ok(kind=kind, url=url)

    def _read(self):
        try:
            news = parse_news(self._get(NEWS_URL, TIMEOUT_S, NEWS_MAX_BYTES))
        except Exception:  # noqa: BLE001
            news = []
        with self._lock:
            self._news = news

    def news(self, lang):
        try:
            off = self._off()
        except Exception:  # noqa: BLE001
            off = True
        if off:
            return js.ok(items=[])
        with self._lock:
            if self._worker is None:            # once per run: a failed read is not repeated
                self._worker = threading.Thread(target=self._read, name='ggl-moves-news', daemon=True)
                self._worker.start()
        self._worker.join(self._wait_cap_s)
        with self._lock:
            return js.ok(items=in_language(self._news, lang))
