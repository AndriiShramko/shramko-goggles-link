"""1.10.4: a page test starts Chrome; Microsoft Edge only when GGL_TEST_BROWSER=edge asks for it. Pure files, no browser."""
import re
from pathlib import Path

import page_browser

TESTS = Path(__file__).resolve().parent


def test_chrome_is_the_browser_unless_the_variable_asks_for_edge():
    assert page_browser.pick({}) == page_browser.CHROME
    assert page_browser.pick({page_browser.ASK: ''}) == page_browser.CHROME
    assert page_browser.pick({page_browser.ASK: 'chrome'}) == page_browser.CHROME
    assert page_browser.pick({page_browser.ASK: ' Edge '}) == page_browser.EDGE_EXE


def test_no_page_test_names_the_edge_exe_itself():
    """`EDGE = r'C:\\...\\msedge.exe'` in a test file started Edge on every run of the window's tests."""
    path = re.compile(r'^\s*[A-Z_]+ = .*[\\/]msedge\.exe', re.M)
    own = {p.name for p in TESTS.glob('*.py') if path.search(p.read_text(encoding='utf-8'))}
    assert own == {'page_browser.py'}
