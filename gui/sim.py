"""Simulator tab (train GUI, lane D): ShramkoGSFPV, the author's free FPV simulator in the browser.

Read-only. The tab opens one of three whitelisted pages in the default browser; the browser then shows in the
goggles through the running picture. The page passes a kind ('fly', 'more', 'sound'), never a URL. Nothing here
touches the goggles, adb, USB or a session (the screen's Start is Home's `home.start`).
"""
import webbrowser

from gui import jsapi as js
from gui.i18n import tr
from gui import links as utm

BASE = 'https://gsfpv.flyreelstudio.eu'
CAMPAIGN = 'gsfpv'
PAGES = {'fly': BASE + '/en/fly/', 'more': BASE + '/en/', 'sound': BASE + '/en/sound/'}
# Every button carries the app's UTM (gui/links.py): GA4 on the simulator counts which button of this program was
# pressed (utm_content sim_fly / sim_more / sim_sound) and which version (utm_term).
LINKS = {kind: utm.tag(url, CAMPAIGN, 'sim_' + kind) for kind, url in PAGES.items()}
NO_BROWSER_TEXT = 'Could not open the browser. Open {url} in Chrome or Edge.'
UNKNOWN_TEXT = 'This link is not offered here.'


class SimApi(js.SimApi):
    """`SimApi(session, emit)`, built by gui/host.py lane_handler. `opener` = webbrowser.open (tests inject one)."""

    def __init__(self, session, emit, opener=None):
        self._session = session
        self._emit = emit
        self._open = opener or webbrowser.open

    def links(self):
        return js.ok(links=dict(LINKS))

    def open(self, kind):
        if not isinstance(kind, str) or kind not in LINKS:
            return js.fail('unknown', tr('py.link.unknown', UNKNOWN_TEXT))
        url = LINKS[kind]
        try:
            opened = self._open(url)
        except Exception:  # noqa: BLE001
            opened = False
        if opened is False:
            return js.fail('no_browser', tr('py.sim.no_browser', NO_BROWSER_TEXT, url=url))
        return js.ok(kind=kind, url=url)

    def state(self):
        busy = False
        try:
            busy = bool(self._session.busy())
        except Exception:  # noqa: BLE001
            pass
        status = {}
        try:  # emit is host.Bus.emit: its bus keeps the last 'status' payload (what Home shows)
            status = (getattr(getattr(self._emit, '__self__', None), 'last', None) or {}).get('status') or {}
        except Exception:  # noqa: BLE001
            status = {}
        state = status.get('state') if isinstance(status, dict) else None
        return js.ok(picture=bool(busy and state == 'picture'), busy=busy, state=state)
