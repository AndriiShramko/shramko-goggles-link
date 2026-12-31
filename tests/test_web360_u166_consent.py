"""u166-yt60 S5a: YouTube's cookie question counts only while its dialog is on screen.

Measured live 07.12 (fresh profile, film Npcv4vnD1LU, `docs/wip/train-166/consent_measure.py`): the host
`ytd-consent-bump-v2-lightbox` is display:inline, 0x0, one client rect, both while the question is shown and after
"Reject all". While shown, its child `tp-yt-paper-dialog` is position:fixed, 700x633; after the answer that child is
display:none with aria-hidden, and no descendant has a box. The old test (`!hidden && getClientRects().length>0` on the
host) stayed true after the answer, so head tracking waited on the consent line until a reload. The pages below copy
that structure into a headless browser and ask the product's own `sites.DETECT`.
"""
import json
import os
import shutil
import tempfile

import pytest

from web360 import browser as wb
from web360 import cdp_ws, sites

_EXE = wb.find_browser()
_ROOT = 'U:/Temp/goggles-video/web360-tests'
pytestmark = pytest.mark.skipif(_EXE is None, reason='no Chrome or Edge found')

# YouTube's structure as measured: an inline host, a fixed dialog inside, one more level of content.
LIGHTBOX = ('<ytd-consent-bump-v2-lightbox id="lb" class="style-scope ytd-app">'
            '<tp-yt-paper-dialog id="dialog" role="dialog" aria-modal="true" style="position:fixed;display:flex;'
            'left:290px;top:0;width:700px;height:633px;background:#fff"><div id="topbar" style="display:flex">'
            '<button>Reject all</button><button>Accept all</button></div></tp-yt-paper-dialog>'
            '</ytd-consent-bump-v2-lightbox>')
# What "Reject all" leaves behind: the dialog stays in the page, display:none and aria-hidden.
CLOSE = "(()=>{const d=document.getElementById('dialog');d.style.display='none';d.setAttribute('aria-hidden','true');return 1})()"
HOST_BOX = ("(()=>{const h=document.getElementById('lb'),r=h.getBoundingClientRect();"
            "return [Math.round(r.width),Math.round(r.height),h.getClientRects().length,getComputedStyle(h).display]})()")


@pytest.fixture(scope='module')
def page():
    root = _ROOT if os.path.isdir('U:/Temp') else tempfile.gettempdir()
    os.makedirs(root, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix='u166c-', dir=root)
    b = wb.Browser.launch(os.path.join(tmp, 'p'), headless=True, window_size=(1280, 720), start_timeout=60)
    c = None
    try:
        c = b.connect_page()

        def load(html, then=None):
            """`html` into the page body (None: keep the page as it is), then the script `then`."""
            if html is not None:
                c.evaluate('document.body.innerHTML=%s;1' % json.dumps(html))
            if then:
                c.evaluate(then)
            return c.evaluate(HOST_BOX), c.evaluate(sites.DETECT)
        yield load
    finally:
        if c is not None:
            try:
                c.close()
            except cdp_ws.CDPError:
                pass
        b.close()
        shutil.rmtree(tmp, ignore_errors=True)


def test_empty_lightbox_after_reject_is_no_consent(page):
    host, det = page(LIGHTBOX, then=CLOSE)
    # the host itself looks exactly as on YouTube after the answer: 0x0, inline, one client rect
    assert host == [0, 0, 1, 'inline'], host
    assert not det.get('consent'), det
    assert det.get('site') is None, det


def test_shown_dialog_is_consent_and_its_close_clears_it_in_place(page):
    host, det = page(LIGHTBOX)
    assert host == [0, 0, 1, 'inline'], host          # the host never has a box: the dialog child has
    assert det.get('consent') is True and det.get('site') == 'youtube', det
    # the answer on the same page, no reload: the next DETECT no longer says consent
    host2, det2 = page(None, then=CLOSE)
    assert host2 == host and not det2.get('consent'), det2


def test_consent_host_rule_and_hidden_host_kept():
    d = sites.DETECT
    assert r"/^consent\./.test(location.hostname)" in d
    assert d.count('ytd-consent-bump-v2-lightbox') == 1
    # the other visibility checks keep the old vis() (the player error overlay)
    assert "vis('#movie_player .ytp-error')" in d
