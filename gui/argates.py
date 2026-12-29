"""AR gates in the window (1.10.3, owner 29.12): Shramko FPV AR, the author's open project in development.

A card on Home and a screen of its own lead to its video on YouTube, say where the project is today and lead to its code.
The page passes a kind and the window's language, never an address; every page opens in the default browser. The addresses:
- YOUTUBE is the video: "Watch the video" opens it and people share it. While it is empty (or not an address of a YouTube
  video) our own page stands in for it, so no button is dead;
- our own site carries campaign words (utm_source=goggles-link, utm_medium=button, utm_campaign=ar-gates-page), and
  utm_source=share alone in the address people share;
- GitHub, YouTube and the networks get no words of ours.
The program holds only the poster (gui/ui/argates/gates.webp). Nothing here reads the network and nothing touches the
goggles, adb or USB.
"""
import re
import urllib.parse
import webbrowser

from gui import i18n
from gui import jsapi as js
from gui.i18n import tr

SITE = 'https://drony-bydgoszcz.flyreelstudio.eu'
REPO = 'https://github.com/AndriiShramko/shramko-fpv-ar'      # the screen puts it into the sentence for the person's agent
PAGES = {'en': SITE + '/en/dji-goggles/ar-gates/',            # every language without a page of its own reads this one
         'pl': SITE + '/pl/gogle-dji/bramki-ar/',
         'ru': SITE + '/ru/dji-goggles/ar-gates/',
         'uk': SITE + '/uk/dji-goggles/ar-gates/'}
YOUTUBE = ''                            # the video on YouTube: this one line, one of the three forms below
YOUTUBE_FORM = re.compile(r'https://(?:www\.youtube\.com/(?:watch\?v=|shorts/)|youtu\.be/)[A-Za-z0-9_-]{11}')
SHARE_TEXT = ('Shramko FPV AR: racing gates drawn inside DJI Goggles 3, over the live picture of an analog FPV drone. '
              'In development, open source.')
# Each network's own share address; {url} is share_link() below, {text} the sentence above in the person's language.
SHARE = {'facebook': 'https://www.facebook.com/sharer/sharer.php?u={url}',
         'whatsapp': 'https://wa.me/?text={text}%20{url}',
         'telegram': 'https://t.me/share/url?url={url}&text={text}',
         'x': 'https://x.com/intent/post?url={url}&text={text}',
         'reddit': 'https://www.reddit.com/submit?url={url}&title={text}'}
KINDS = ('code', 'tasks', 'page', 'video') + tuple(SHARE)     # all the page may ask for
CARD_KEY = 'argates_card'               # false in the window's settings: the person closed the card on Home
NO_BROWSER_TEXT = 'Could not open the browser. Open {url} yourself.'
UNKNOWN_TEXT = 'This link is not offered here.'
NOT_SAVED_TEXT = 'The choice could not be saved: {error}'


def video():
    """The video on YouTube, or '' while its address is not known."""
    return YOUTUBE if YOUTUBE_FORM.fullmatch(YOUTUBE) else ''


def language(lang):
    """The window's language code as the page gave it, or 'en' for anything that is not a code."""
    return lang if isinstance(lang, str) and i18n.CODE.match(lang) else 'en'


def page(lang):
    return PAGES.get(language(lang), PAGES['en'])


def share_link(lang):
    """The address a person sends to others: the video, else the page in their language."""
    return video() or page(lang) + '?utm_source=share'


def address(kind, lang='en'):
    """The whitelisted address of `kind`; None for anything else."""
    if not isinstance(kind, str) or kind not in KINDS:
        return None
    if kind in SHARE:
        text = tr('py.argates.share_text', SHARE_TEXT, lang=language(lang))
        return SHARE[kind].format(url=urllib.parse.quote(share_link(lang), safe=''), text=urllib.parse.quote(text, safe=''))
    ours = page(lang) + '?utm_source=goggles-link&utm_medium=button&utm_campaign=ar-gates-page'
    return {'code': REPO, 'tasks': REPO + '/issues', 'page': ours, 'video': video() or ours}[kind]


class ArGatesApi(js.ArGatesApi):
    """`ArGatesApi(session, emit)`, built by gui/host.py lane_handler. Tests inject `opener` and `base` (the settings
    folder)."""

    def __init__(self, session, emit, opener=None, base=None):
        self._open, self._base = opener or webbrowser.open, base

    def _card(self):
        try:
            return i18n.read_settings(self._base).get(CARD_KEY) is not False
        except Exception:  # noqa: BLE001
            return True

    @staticmethod
    def _closed(data):
        data['window'] = dict(data.get('window') or {}, **{CARD_KEY: False})      # the other keys stay

    def state(self, lang='en'):
        return js.ok(card=self._card(), link=share_link(lang), repo=REPO)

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
