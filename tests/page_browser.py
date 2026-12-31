"""The browser that opens the real shell.html headless in the page tests: Google Chrome.

Microsoft Edge only when the person asks for it: GGL_TEST_BROWSER=edge. Without Chrome on this PC the page tests skip;
they never fall back to Edge by themselves. Every page test takes BROWSER from here, so there is one place to change
(tests/test_page_browser.py fails when a test names a browser's exe itself)."""
import os

CHROME = r'C:\Program Files\Google\Chrome\Application\chrome.exe'
EDGE_EXE = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
ASK = 'GGL_TEST_BROWSER'
SKIP = 'no Chrome on this PC (Edge only with %s=edge)' % ASK


def edge_asked(environ=None):
    """True only when the variable says edge."""
    return str((os.environ if environ is None else environ).get(ASK, '')).strip().lower() == 'edge'


def pick(environ=None):
    """The exe the page tests start; the caller skips when this file does not exist."""
    return EDGE_EXE if edge_asked(environ) else CHROME


BROWSER = pick()
