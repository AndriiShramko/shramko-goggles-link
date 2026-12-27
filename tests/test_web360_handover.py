"""F6 (lead 37, report A-20261209-0003): the browser we start ends with code 0 because another process takes the start
over. That is not a crash: wait for the port, and the browser that opened it is ours; no port = a text that says what to
do. The lane's fake browser (headless, no window), no goggles."""
import os
import shutil
import subprocess
import sys
import tempfile
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, 'orchestrator'), os.path.join(ROOT, 'eyepiece-pc')):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from web360 import browser as wb  # noqa: E402
from web360 import session  # noqa: E402

_FAKE = os.path.join(ROOT, 'tests', 'web360_fixture', 'fake_browser.py')
_TMP = 'U:/Temp/goggles-video/web360-tests'


@pytest.fixture
def fake():
    if os.name != 'nt':
        pytest.skip('the fake browser wrapper is a .cmd (Windows)')
    root = _TMP if os.path.isdir('U:/Temp') else tempfile.gettempdir()
    os.makedirs(root, exist_ok=True)
    d = tempfile.mkdtemp(prefix='ho-', dir=root)
    cmd = os.path.join(d, 'fakebrowser.cmd')
    with open(cmd, 'w', encoding='ascii') as f:
        f.write('@"%s" -X utf8 "%s" %%*\r\n' % (sys.executable, _FAKE))
    prof = os.path.join(d, 'web360-profile')
    yield cmd, prof
    for pid in wb.process_ids_with_profile(prof):
        wb.Browser._kill_tree(pid)
    shutil.rmtree(d, ignore_errors=True)


def _gone(prof, wait=5.0):
    end = time.monotonic() + wait
    while time.monotonic() < end and wb.process_ids_with_profile(prof):
        time.sleep(0.2)
    return wb.process_ids_with_profile(prof) == []


def test_the_browser_that_took_over_is_ours(fake, monkeypatch):
    cmd, prof = fake
    monkeypatch.setenv('FAKE_BROWSER_MODE', 'handover')
    b = wb.Browser.launch(prof, headless=True, exe=cmd, start_timeout=60)
    try:
        assert b.port and b.proc.poll() is None
        assert b.proc.pid in wb.process_ids_with_profile(prof)
        with pytest.raises(subprocess.TimeoutExpired):
            b.proc.wait(0.2)
    finally:
        b.close(timeout=2.0)
    assert _gone(prof)
    assert b.proc.poll() == 0 and b.proc.wait(1) == 0


def test_the_dead_man_step_ends_it_too(fake, monkeypatch):
    cmd, prof = fake
    monkeypatch.setenv('FAKE_BROWSER_MODE', 'handover')
    b = wb.Browser.launch(prof, headless=True, exe=cmd, start_timeout=60)
    b.closed = True
    b.end_now()
    assert _gone(prof)


def test_nobody_took_over_the_text_says_what_to_do(fake, monkeypatch):
    cmd, prof = fake
    monkeypatch.setenv('FAKE_BROWSER_MODE', 'gone')
    t0 = time.monotonic()
    with pytest.raises(RuntimeError) as e:
        wb.Browser.launch(prof, headless=True, exe=cmd, start_timeout=3.0)
    assert str(e.value) == wb.HANDED_OVER_TEXT and time.monotonic() - t0 >= 3.0
    assert 'Close the Chrome or Edge window' in wb.HANDED_OVER_TEXT and len(wb.HANDED_OVER_TEXT) <= 200


def test_the_session_says_which_browser_before_it_fails_whole_text(fake, monkeypatch):
    cmd, prof = fake
    monkeypatch.setenv('FAKE_BROWSER_MODE', 'gone')
    real = wb.Browser.launch.__func__
    monkeypatch.setattr(wb.Browser, 'launch', classmethod(lambda c, *a, **k: real(c, *a, **dict(k, start_timeout=2.0))))
    lines = []
    s = session.Web360Session('deovr', {}, say=lines.append, headless=True, profile_dir=prof, exe=cmd)
    assert s.start()
    s._thread.join(30)
    s.stop()
    assert lines[0].startswith('web360: starting fakebrowser.cmd')
    assert any(ln.startswith('web360: stopped (') and wb.HANDED_OVER_TEXT in ln for ln in lines), lines


@pytest.mark.parametrize('code', [1, 21, -1073741819])
def test_another_exit_code_stops_at_once_as_before(tmp_path, code):
    class Proc:
        returncode = code

        def poll(self):
            return code
    b = wb.Browser(Proc(), str(tmp_path), None, 'x', False)
    t0 = time.monotonic()
    with pytest.raises(RuntimeError, match=r'browser exited at start \(code %d\)' % code):
        b._wait_port(str(tmp_path / 'DevToolsActivePort'), 20.0)
    assert time.monotonic() - t0 < 1.0


def test_a_stop_during_the_longer_wait_is_at_once(tmp_path):
    import threading

    class Proc:
        returncode = 0

        def poll(self):
            return 0
    stop = threading.Event()
    threading.Timer(0.3, stop.set).start()
    t0 = time.monotonic()
    with pytest.raises(RuntimeError, match='stopped during the browser start'):
        wb.Browser(Proc(), str(tmp_path), None, 'x', False)._wait_port(str(tmp_path / 'nope'), 20.0, stop)
    assert time.monotonic() - t0 < 3.0


def test_the_helpers_of_a_browser_are_not_taken_for_it(monkeypatch):
    prof = os.path.abspath('p')
    rows = [(11, 'chrome.exe --type=crashpad-handler --user-data-dir=%s' % prof),
            (40, '"C:\\x\\chrome.exe" --remote-debugging-port=0 --user-data-dir=%s' % prof),
            (41, 'chrome.exe "--type=gpu-process" --user-data-dir=%s' % prof)]
    monkeypatch.setattr(wb, 'processes_with_profile', lambda d: rows)
    assert wb.browser_pid(prof) == 40
    monkeypatch.setattr(wb, 'processes_with_profile', lambda d: rows[:1])
    assert wb.browser_pid(prof) is None


@pytest.mark.skipif(os.name != 'nt', reason='Windows')
def test_the_start_line_names_the_administrator(monkeypatch):
    import ctypes
    from types import SimpleNamespace
    for admin in (0, 1):
        monkeypatch.setattr(ctypes, 'windll', SimpleNamespace(shell32=SimpleNamespace(IsUserAnAdmin=lambda: admin)))
        line = wb.started_as('C:\\Users\\someone\\chrome.exe')
        assert line == 'web360: starting chrome.exe' + (' (this program runs as administrator)' if admin else '')
