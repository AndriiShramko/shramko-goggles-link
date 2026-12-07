"""u166-yt60: YouTube 360 stopped at 0:59 in the program's browser (laptop tester L36-3 C4, reproduced 07.12).

Chrome started with a debugging port says `navigator.webdriver === true` to every page; YouTube then serves a visitor
who is not signed in only the first 60 s of a film. Every launch of our browser carries
`--disable-blink-features=AutomationControlled` (webdriver false, measured: played to 150 s) and `--test-type` (no
"unsupported command-line flag" bar over the page); nothing later on the command line undoes the first one. Keys
still come by the CDP binding. No browser runs here: the process start is a spy, the CDP connection a fake.
"""
import pytest

from web360 import browser as wb
from web360 import session

NOT_AUTOMATED = '--disable-blink-features=AutomationControlled'
NO_BARS = '--test-type'


class _Proc:
    pid = 0
    returncode = None

    def poll(self):
        return None


def _launch_args(monkeypatch, tmp_path, environ=None, **kw):
    seen = []

    def popen(args, *a, **k):
        seen.append(list(args))
        return _Proc()
    monkeypatch.setattr(wb.subprocess, 'Popen', popen)
    monkeypatch.setattr(wb, 'end_left_behind', lambda *a, **k: 0)
    monkeypatch.setattr(wb.Browser, '_wait_port', lambda self, *a, **k: 1)
    if environ is not None:
        monkeypatch.setenv(wb.TESTER_SWITCHES_ENV, environ)
    wb.Browser.launch(str(tmp_path / 'web360-profile'), exe='chrome.exe', **kw)
    assert len(seen) == 1
    return seen[0]


@pytest.mark.parametrize('kw', [{}, {'headless': True}, {'extra_args': ['--start-fullscreen'], 'window_size': (800, 600)}],
                         ids=['window', 'headless', 'fullscreen'])
def test_every_launch_tells_pages_it_is_not_automated(monkeypatch, tmp_path, kw):
    args = _launch_args(monkeypatch, tmp_path, **kw)
    assert args.count(NOT_AUTOMATED) == 1, args
    assert args.count(NO_BARS) == 1, args
    assert args[-1] == 'about:blank'
    # Chromium takes the last --disable-blink-features: no later one may drop AutomationControlled
    assert [a for a in args if a.startswith('--disable-blink-features')] == [NOT_AUTOMATED]
    assert not [a for a in args if a.startswith('--enable-blink-features') and 'AutomationControlled' in a]
    assert '--enable-automation' not in args


def test_tester_switches_cannot_take_it_away(monkeypatch, tmp_path):
    args = _launch_args(monkeypatch, tmp_path,
                        environ='--disable-gpu-vsync --disable-blink-features=Foo --enable-automation')
    assert [a for a in args if a.startswith('--disable-blink-features')] == [NOT_AUTOMATED]
    assert '--enable-automation' not in args and '--disable-gpu-vsync' in args


class FakeCDP:
    def __init__(self):
        self.listeners, self.calls, self.dead = [], [], False

    def send(self, method, params=None, timeout=30.0, session_id=None):
        self.calls.append((method, params))
        return {}

    def evaluate(self, expression, await_promise=False, timeout=30.0):
        return 1


class FakeBrowser:
    def connect_page(self):
        return FakeCDP()


def test_keys_still_come_by_the_binding():
    s = session.Web360Session('youtube', pose=lambda: None, say=lambda ln: None)
    s.browser = FakeBrowser()
    s._connect()
    assert ('Runtime.addBinding', {'name': '__gglKey'}) in s.cdp.calls
    for f in s.cdp.listeners:
        f({'method': 'Runtime.bindingCalled', 'params': {'name': '__gglKey', 'payload': 'recentre'}})
        f({'method': 'Runtime.bindingCalled', 'params': {'name': '__gglKey', 'payload': 'level'}})
    assert list(s._keys) == ['recentre', 'level']
