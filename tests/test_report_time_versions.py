"""Report gaps, safe first part (docs/wip/report-gaps-plan.md): gap 2 the report's time inside `diagnostics.run` and
the `report: built at` log line; gap 5 the ffmpeg and web360 browser version lines; gap 7A the after-Send text.
No browser, no ffmpeg, no site: fakes and files in tmp."""
import datetime as dt
import json
import os
import re
import sys
import threading
import time
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_p = os.path.join(ROOT, 'eyepiece-pc')
if _p not in sys.path:
    sys.path.insert(0, _p)

import eyepiece_pc as e  # noqa: E402
import feedback as fb  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402
from gui import report as rp  # noqa: E402
from web360 import browser as wb  # noqa: E402
from web360 import session as ws  # noqa: E402

USER_EXE = 'C:\\Users\\Pylvon\\AppData\\Local\\Google\\Chrome\\Application\\chrome.exe'
LOG_TEXT = 'Shramko Goggles Link 1.6.6\nWindows 11 Home 26300, Python 3.13\n'
ISO = re.compile(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d')


def ctx():
    return fb.Ctx(users=('Pylvon',), hosts=('SYNTH-PC01',), salt=b's' * 16)


def _local(*parts):
    return time.mktime(dt.datetime(*parts).timetuple())


# ---- gap 2: reportedAt, logStart, secondsIntoRun --------------------------------------------------------------------
def test_run_carries_the_three_times_and_they_agree(tmp_path):
    log = tmp_path / 'run-20261204-120000.log'
    log.write_text(LOG_TEXT, encoding='utf-8')
    b = fb.collect(log, 'user', release='1.6.6', ctx=ctx(), now=_local(2026, 12, 4, 12, 5, 30))
    run = b.groups[1]['run']
    assert ISO.fullmatch(run['reportedAt']) and ISO.fullmatch(run['logStart']), run
    assert run['reportedAt'].startswith('2026-12-04T12:05:30') and run['logStart'].startswith('2026-12-04T12:00:00')
    assert run['secondsIntoRun'] == 330
    a, s = dt.datetime.fromisoformat(run['reportedAt']), dt.datetime.fromisoformat(run['logStart'])
    assert a.tzinfo is not None and s.tzinfo is not None
    assert int((a - s).total_seconds()) == run['secondsIntoRun']
    assert str(tmp_path) not in json.dumps(run) and 'run-2026' not in json.dumps(run)     # the time, not the name


def test_odd_log_names_give_null_start(tmp_path):
    for name in ('issue87-run.txt', 'run-2026-12-04.log', 'run-20261340-250000.log', 'xrun-20261204-120000.log'):
        log = tmp_path / name
        log.write_text(LOG_TEXT, encoding='utf-8')
        run = fb.collect(log, 'user', release='1.6.6', ctx=ctx()).groups[1]['run']
        assert ISO.fullmatch(run['reportedAt']), (name, run)
        assert run['logStart'] is None and run['secondsIntoRun'] is None, (name, run)
    assert fb.run_times(None) == dict(fb.run_times(None), logStart=None, secondsIntoRun=None)


def test_the_times_show_in_the_preview(tmp_path):
    log = tmp_path / 'run-20261204-120000.log'
    log.write_text(LOG_TEXT, encoding='utf-8')
    rep = fb.Report(fb.collect(log, 'user', release='1.6.6', ctx=ctx()), base=tmp_path)
    body = json.loads(rep.write_preview().read_text(encoding='utf-8'))
    assert {'reportedAt', 'logStart', 'secondsIntoRun'} <= set(body['diagnostics']['run'])
    rep.toggle(1)                                                          # unticked group 1: nothing of `run`
    assert 'run' not in json.loads(rep.write_preview().read_text(encoding='utf-8'))['diagnostics']


class _Sess:
    last_options = ['--preset', 'quality']

    def busy(self):
        return False


def test_window_build_writes_one_built_at_line(monkeypatch, tmp_path):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    log = tmp_path / 'ShramkoGogglesLink' / 'logs' / 'run-20261204-120000.log'
    log.parent.mkdir(parents=True)
    log.write_text(LOG_TEXT, encoding='utf-8')
    monkeypatch.setattr(sl, 'FB', {'phase': 'ended', 'state': None, 'prev': None, 'keys': None, 'sampler': None,
                                   'samples': [], 'report': None, 'play360': False})
    monkeypatch.setitem(sl.LOG, 'path', log)
    fh = open(log, 'a', encoding='utf-8')
    monkeypatch.setitem(sl.LOG, 'fh', fh)
    try:
        r = rp.ReportApi(_Sess(), lambda n, p: None, launcher=sl).build('user')
    finally:
        fh.close()
    assert r['ok'], r
    at = json.loads(r['preview'])['diagnostics']['run']['reportedAt']
    lines = [ln for ln in log.read_text(encoding='utf-8').splitlines() if ln.startswith('report:')]
    assert lines == ['report: built at %s' % at[11:19]], lines
    assert re.fullmatch(r'report: built at \d\d:\d\d:\d\d', lines[0])


# ---- gap 5: ffmpeg version, web360 browser and version --------------------------------------------------------------
def test_ffmpeg_version_line_once_without_the_path(monkeypatch):
    monkeypatch.setattr(e, '_SIZE_SUPPORT', {})
    monkeypatch.setattr(e, '_SIZE_WHY', {})
    monkeypatch.setattr(e, 'FFMPEG_BUILD', {})
    monkeypatch.setattr(e, '_VERSION_SAID', [])
    calls = []

    def run(*a, **k):
        calls.append(a)
        return SimpleNamespace(stdout=b'-stats_enc_post_fmt <string>',
                               stderr=b'ffmpeg version 9.1-essentials_build-www.gyan.dev Copyright (c) 2000-2026')
    monkeypatch.setattr(e.subprocess, 'run', run)
    ff = 'C:\\Users\\Pylvon\\ffmpeg\\bin\\ffmpeg.exe'
    assert e.ffmpeg_version_line(ff) == ''                        # nothing read yet: no line, no ffmpeg call
    assert calls == []
    e.size_lines_supported(ff)
    assert e.ffmpeg_version_line(ff) == 'ffmpeg version 9.1-essentials_build-www.gyan.dev'
    assert e.ffmpeg_version_line(ff) == ''                        # once per process
    assert len(calls) == 1


def test_ffmpeg_version_line_needs_a_banner(monkeypatch):
    monkeypatch.setattr(e, '_SIZE_SUPPORT', {})
    monkeypatch.setattr(e, '_SIZE_WHY', {})
    monkeypatch.setattr(e, 'FFMPEG_BUILD', {})
    monkeypatch.setattr(e, '_VERSION_SAID', [])
    monkeypatch.setattr(e.subprocess, 'run', lambda *a, **k: SimpleNamespace(stdout=b'', stderr=b'garbage'))
    e.size_lines_supported('ff')
    assert e.ffmpeg_version_line('ff') == ''


def test_browser_line_keeps_base_name_and_version_only():
    info = {'Browser': 'Chrome/131.0.6778.86', 'User-Agent': 'Mozilla/5.0 (Windows NT 10.0)',
            'webSocketDebuggerUrl': 'ws://127.0.0.1:1234/devtools/browser/abc'}
    assert wb.browser_line(USER_EXE, info) == 'web360: browser chrome.exe Chrome/131.0.6778.86'
    assert wb.browser_line('/usr/bin/msedge', {'Browser': 'Edg/131.0.2903.86'}) == 'web360: browser msedge Edg/131.0.2903.86'
    odd = wb.browser_line(USER_EXE, {'Browser': 'Chrome/1 C:\\Users\\Pylvon\\x'})
    assert odd == 'web360: browser chrome.exe unknown'
    assert wb.browser_line(None, None) == 'web360: browser unknown unknown'
    for line in (odd, wb.browser_line(USER_EXE, info)):
        assert 'Pylvon' not in line and '\\' not in line and 'ws://' not in line


def test_the_start_keeps_the_version_answer(monkeypatch, tmp_path):
    port_file = tmp_path / 'DevToolsActivePort'
    port_file.write_text('1234\n/devtools/browser/abc\n', encoding='ascii')
    monkeypatch.setattr(wb.cdp_ws, 'http_json', lambda port, path, timeout=3.0: {'Browser': 'Chrome/131.0.6778.86'})
    b = wb.Browser(SimpleNamespace(poll=lambda: None, returncode=None), str(tmp_path), None, USER_EXE, False)
    assert b.version_info is None
    assert b._wait_port(str(port_file), 2.0) == 1234
    assert b.version_info == {'Browser': 'Chrome/131.0.6778.86'}


def test_session_says_the_browser_line_at_launch(monkeypatch):
    s = ws.Web360Session('deovr', {}, say=lambda line: None)

    class B:
        left_ended, profile_note, exe = 0, None, USER_EXE
        version_info = {'Browser': 'Chrome/131.0.6778.86'}

        def system_info(self, timeout):
            return {}

        def pids(self):
            return []

    class C:
        def send(self, *a, **k):
            return {}
    monkeypatch.setattr(ws.wb.Browser, 'launch', classmethod(lambda cls, *a, **k: B()))
    monkeypatch.setattr(s, '_connect', lambda: setattr(s, 'cdp', C()))
    s._launch()
    for t in threading.enumerate():
        if t.name == 'web360-gpu':
            t.join(5.0)
    assert [x for x in s.lines if x.startswith('web360: browser')] == ['web360: browser chrome.exe Chrome/131.0.6778.86']


# ---- gap 7A: the text after a successful Send ----------------------------------------------------------------------
def test_sent_text_names_the_id_and_who_reads_it():
    t = fb.SendResult('sent', report_id='A-20261209-0042').text
    assert 'A-20261209-0042' in t
    assert 'A person reads every report' in t and 'e-mail' in t
    assert 'A-20261209-0042' not in fb.SendResult('queued', report_id='A-20261209-0042').text
