"""AR gates in the window (1.10.3, owner 29.12): Shramko FPV AR, the author's open project in development.

A card on Home and a screen of its own lead to its film, say where the project is today and bring people to its code. The
page passes a kind and the window's language, never an address; every page opens in the default browser. The addresses:
- film, code and tasks are our own permanent addresses <page>/video/, /code/, /tasks/: the site sends the person on, so a
  film or a repository that moves needs no new version of the program (the code moved once before the first release);
- the person's agent reads <page>/index.md, the page as plain text: what works, the way to the code and its guide;
- since 1.10.5 the page that connects a person's agent to what the project knows, and that page's address for agents
  (text to copy, never opened): fixed addresses, no tags;
- people share the project's page (its picture, its film and the way to the code) with utm_source=share only;
- the buttons to our site are tagged by gui/links.py like every other button of the window, the networks get no tags.
The program holds only the poster (gui/ui/argates/gates.webp). Nothing here reads the network and nothing touches the
goggles, adb or USB. Since 1.10.5 the first button installs and opens the AR program itself: gui/argates_app.py.
"""
import threading
import urllib.parse
import webbrowser

from gui import i18n
from gui import jsapi as js
from gui import links as utm
from gui.i18n import tr

SITE = 'https://drony-bydgoszcz.flyreelstudio.eu'
PAGES = {'en': SITE + '/en/dji-goggles/ar-gates/',            # every language without a page of its own reads this one
         'pl': SITE + '/pl/gogle-dji/bramki-ar/',
         'ru': SITE + '/ru/dji-goggles/ar-gates/',
         'uk': SITE + '/uk/dji-goggles/ar-gates/'}
# 1.10.5: a fixed address, opened as it is (the door for the person's own agent)
FIXED = {'connect': 'https://fpv-ar.skills.flyreelstudio.eu/en/#connect'}
MCP = 'https://fpv-ar.skills.flyreelstudio.eu/mcp'      # for agents that take an address; the screen copies it
SHARE_TEXT = ("Race gates that aren't there, standing in a real room: for a small drone and DJI Goggles 3. Open "
              "source, and anyone can help build it:")
SHARE_TITLE = 'Virtual race gates for your own room, in DJI Goggles 3 (open source)'
# Each network's own share address; {url} is share_link(), {text} and {title} the words above in the person's language.
SHARE = {'whatsapp': 'https://wa.me/?text={text}%20{url}',
         'telegram': 'https://t.me/share/url?url={url}&text={text}',
         'facebook': 'https://www.facebook.com/sharer/sharer.php?u={url}',
         'x': 'https://x.com/intent/post?text={text}&url={url}',
         'reddit': 'https://www.reddit.com/submit?url={url}&title={title}',
         'linkedin': 'https://www.linkedin.com/sharing/share-offsite/?url={url}'}
PASTE = ('facebook', 'linkedin')        # these take only the link: the screen puts text and link on the clipboard first
OURS = {'code': 'code/', 'tasks': 'tasks/', 'page': '', 'video': 'video/'}        # under the page in the person's language
KINDS = tuple(OURS) + tuple(FIXED) + tuple(SHARE)      # all the page may ask for
CAMPAIGN = 'ar_gates'                   # utm_campaign of every button here; utm_content is the kind
CARD_KEY = 'argates_card'               # false in the window's settings: the person closed the card on Home
NO_BROWSER_TEXT = 'Could not open the browser. Open {url} yourself.'
UNKNOWN_TEXT = 'This link is not offered here.'
NOT_SAVED_TEXT = 'The choice could not be saved: {error}'


def language(lang):
    """The window's language code as the page gave it, or 'en' for anything that is not a code."""
    return lang if isinstance(lang, str) and i18n.CODE.match(lang) else 'en'


def page(lang):
    return PAGES.get(language(lang), PAGES['en'])


def share_link(lang):
    """The address a person sends to others: the page in their language."""
    return page(lang) + '?utm_source=share'


def guide(lang):
    """What the person's agent reads first; the screen puts it into the line for the agent."""
    return page(lang) + 'index.md'


def share_words(lang):
    """(text, title) in the person's language."""
    lang = language(lang)
    return (tr('py.argates.share_text', SHARE_TEXT, lang=lang), tr('py.argates.share_title', SHARE_TITLE, lang=lang))


def address(kind, lang='en'):
    """The whitelisted address of `kind`; None for anything else."""
    if not isinstance(kind, str) or kind not in KINDS:
        return None
    if kind in FIXED:
        return FIXED[kind]
    if kind in SHARE:
        url, text, title = (urllib.parse.quote(s, safe='') for s in (share_link(lang),) + share_words(lang))
        return SHARE[kind].format(url=url, text=text, title=title)
    return utm.tag(page(lang) + OURS[kind], CAMPAIGN, kind)


class ArGatesApi(js.ArGatesApi):
    """`ArGatesApi(session, emit)`, built by gui/host.py lane_handler. Tests inject `opener`, `base` (the settings
    folder) and `app` (gui/argates_app.ArApp)."""

    def __init__(self, session, emit, opener=None, base=None, app=None):
        self._open, self._base = opener or webbrowser.open, base
        self._emit, self._made, self._making = emit, app, threading.Lock()

    def _app(self):
        """The AR program on this PC; made when the page first asks for it."""
        with self._making:
            if self._made is None:
                from gui import argates_app
                self._made = argates_app.ArApp(self._emit, adb=argates_app.our_adb)
            return self._made

    def app(self, lang='en'):
        return js.ok(**self._app().snapshot(language(lang)))

    def app_install(self, lang='en'):
        return js.ok(**self._app().install(language(lang)))

    def app_stop(self):
        return js.ok(**self._app().stop())

    def app_open(self, lang='en'):
        return js.ok(**self._app().open(language(lang)))

    def app_remove(self):
        return js.ok(**self._app().remove())

    def _card(self):
        try:
            return i18n.read_settings(self._base).get(CARD_KEY) is not False
        except Exception:  # noqa: BLE001
            return True

    @staticmethod
    def _closed(data):
        data['window'] = dict(data.get('window') or {}, **{CARD_KEY: False})      # the other keys stay

    def state(self, lang='en'):
        link = share_link(lang)
        return js.ok(card=self._card(), link=link, guide=guide(lang), mcp=MCP, paste=share_words(lang)[0] + ' ' + link)

    def hide_card(self):
        try:
            if not i18n._settings().update(self._closed, i18n.settings_path(self._base)):
                raise OSError('the settings file could not be written')
        except Exception as e:  # noqa: BLE001 - an answer, never an exception out of the API
            return js.fail('not_saved', tr('py.home.match_not_saved', NOT_SAVED_TEXT, error=e))
        return js.ok(card=False)

    def open(self, kind, lang='en'):
        url = address(kind, lang)
        if url is None:
            return js.fail('unknown', tr('py.link.unknown', UNKNOWN_TEXT))
        try:
            opened = self._open(url)
        except Exception:  # noqa: BLE001
            opened = False
        if opened is False:
            return js.fail('no_browser', tr('py.update.no_browser', NO_BROWSER_TEXT, url=url))
        return js.ok(kind=kind, url=url)
