"""A path in a log names the person: the folder after Users (/Users, /home). The report's path rule (feedback._HOME_RE) takes it out in
every spelling, and every text that leaves the PC goes through that rule. Invented people only.
"""
import json
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for part in (ROOT, ROOT / 'orchestrator'):
    sys.path.insert(0, str(part))
import feedback as fb  # noqa: E402
from gui import community, home, report  # noqa: E402

PEOPLE = ['vorna', 'Ann Pylvon', 'ann.pylvon', 'Ann B. Pylvon', 'ANNPYL~1', 'Łukasz Żółw', 'ŁUKASZ~1', '山田 太郎', "Ann O'Pylvon"]
B = '\\'
SPELLINGS = {
    'single': 'C:{b}Users{b}{who}{b}Temp{b}x.log', 'doubled': 'C:{b}{b}Users{b}{b}{who}{b}{b}Temp{b}{b}x.log',
    'four': 'C:{b}{b}{b}{b}Users{b}{b}{b}{b}{who}{b}{b}{b}{b}Temp{b}{b}{b}{b}x.log', 'slashes': 'C:/Users/{who}/Temp/x.log',
    'mixed': 'C:{b}Users{b}{b}{who}/Temp/x.log', 'mixed 2': 'd:/users{b}{who}{b}{b}Temp{b}{b}x.log',
    'lower case': 'e:{b}{b}users{b}{b}{who}{b}{b}temp{b}{b}x.log', 'long': '{b}{b}?{b}C:{b}Users{b}{who}{b}Temp{b}x.log',
    'long, doubled': '{b}{b}{b}{b}?{b}{b}C:{b}{b}Users{b}{b}{who}{b}{b}Temp{b}{b}x.log',
    'another PC': '{b}{b}SYNTH-NAS{b}Users{b}{who}{b}Temp{b}x.log', 'device': '{b}Device{b}Disk3{b}Users{b}{who}{b}Temp{b}x.log',
    'Mac': '/Users/{who}/Temp/x.log', 'Linux': '/home/{who}/Temp/x.log', 'JSON': '{b}/home{b}/{who}{b}/Temp{b}/x.log',
}


@pytest.fixture(autouse=True)
def folders(monkeypatch, tmp_path):
    """Nothing here can reach this PC's own reports or settings."""
    for var in ('LOCALAPPDATA', 'APPDATA', 'USERPROFILE', 'HOME', 'TEMP', 'TMP'):
        monkeypatch.setenv(var, str(tmp_path))
    assert fb.base_dir() == tmp_path / 'ShramkoGogglesLink' and Path.home() == tmp_path
    assert str(fb.reports_dir()).startswith(str(tmp_path)) and str(fb.queue_dir()).startswith(str(tmp_path))


def stranger():
    """Another person's names: only the path rule can help, not the rule for this PC's own names."""
    return fb.Ctx(users=('Kowal',), hosts=('SYNTH-PC01',), homes=(r'C:\Users\Kowal',), salt=b's' * 16)


def named(text, who):
    return [part for part in who.replace('.', ' ').replace("'", ' ').split() if len(part) > 1 and part.lower() in text.lower()]


@pytest.mark.parametrize('who', PEOPLE)
@pytest.mark.parametrize('spelling', SPELLINGS)
def test_the_folder_after_users_is_hidden_in_every_spelling(spelling, who):
    path = SPELLINGS[spelling].format(b=B, who=who)
    for line in ('Problem: %s is gone' % path, "[WinError 5] Access is denied: '%s'" % path, 'log="%s"' % path, path):
        out = fb.sanitise(line, stranger())
        assert not named(out, who) and '~' in out, out
        assert line.split(path)[0] in out and line.split(path)[1] in out, out          # the words around it stay


def test_an_exceptions_own_text_with_a_short_name():
    exe = r'C:\Users\ANNPYL~1\AppData\Local\Temp\_MEI198282\bt709\ffmpeg.exe'
    assert fb.sanitise(str(PermissionError(13, 'Access is denied', exe)), stranger()) == (
        "[Errno 13] Access is denied: '~\\\\AppData\\\\Local\\\\Temp\\\\_MEI198282\\\\bt709\\\\ffmpeg.exe'")
    assert fb.sanitise(str(subprocess.TimeoutExpired([exe, '-version'], 60)), stranger()) == (
        "Command '['~\\\\AppData\\\\Local\\\\Temp\\\\_MEI198282\\\\bt709\\\\ffmpeg.exe', '-version']' timed out after 60 seconds")


@pytest.mark.parametrize('home', [r'E:\Profiles\Ann Pylvon', r'C:\Users\Ann Pylvon', '/srv/people/ann.pylvon'])
def test_the_persons_own_folder_elsewhere_and_at_the_end_of_a_path(home):
    ctx = fb.Ctx(homes=(home,), salt=b's' * 16)
    for sep in (B, B * 2, B * 4, '/'):
        path = home.replace(B, '/').replace('/', sep)
        assert fb.sanitise("no folder '%s'" % path, ctx) == "no folder '~'"


@pytest.mark.parametrize('text, want', [
    (r"no folder 'C:\\Users\\Ann Pylvon', 3", "no folder '~', 3"), ('{"home": "/home/Łukasz B. Żółw"}', '{"home": "~"}'),
    (r"'C:\Users\vorna is not there'", "'~ is not there'"), (r'C:\\Users\\vorna and Goggles 3 are there', '~ and Goggles 3 are there'),
    ("/home/vorna isn't there", "~ isn't there"), (r"C:\Users\vorna's folder is full", "~'s folder is full"),
])
def test_a_path_that_ends_with_the_name_leaves_the_words_after_it(text, want):
    assert fb.sanitise(text, stranger()) == want


@pytest.mark.parametrize('text', [
    'Users of Goggles 3 press Start; users/owners read on', 'the home screen, home/away, at home', r'HKEY_USERS\S-1-5 and DefaultUsers\x',
    r'C:\Windows\System32\libusb0.dll', r'C:\\Windows\\System32\\libusb0.dll', r'C:\\Program Files\\DJI\\x.dll and /data/local/tmp/w',
    '/system/usr/homestead/x and /usershare/x', r'a\\b, 1/2, and/or, n\a', r'regex \\d+ and "\"quoted\""', '~ 5 ms, ~/',
])
def test_ordinary_text_stays(text):
    assert fb.sanitise(text, stranger()) == text


def test_every_part_of_a_report_goes_through_the_rule(tmp_path):
    bad = r"cannot open 'C:\\Users\\ANNPYL~1\\AppData\\Local\\Temp\\_MEI1\\x.dll'"
    log, before = tmp_path / 'run-20261231-120000.log', tmp_path / 'run-20261231-110000.log'
    log.write_text('start\nProblem: %s\nautotune step-down failed %s\n' % (bad, bad), encoding='utf-8')
    before.write_text('Problem: %s\n' % bad, encoding='utf-8')
    row = {'t': '12:00:01', 'text': bad, bad: 1}
    b = fb.collect(log, 'error', release='1.10.4', argv=['--x=' + bad, bad], timeline=[row, [bad], bad], facts={'gpu': bad, 'd': {'e': [bad]}},
                   goggles={'g': bad}, watchdog=[row], refusal=[bad], foreground=[{'t': '12:00', 'exe': bad}], prev=('trouble', str(before)),
                   ctx=stranger())
    rep = fb.Report(b)
    rep.ctx = stranger()
    rep.toggle(4)
    rep.set_note(bad, 'pilot@example.com')
    shown = rep.write_preview()                                # what the person sees is what is sent, queued and kept
    assert fb.reports_dir() in shown.parents and shown.read_bytes() == rep.render()
    texts = [shown.read_text(encoding='utf-8'), fb.issue_bytes(shown.read_bytes()).decode('utf-8'), '\n'.join(rep.console_lines())]
    assert texts[0].count('_MEI1') >= 12 and json.loads(texts[0])['diagnostics']['prevLog']
    for text in texts:
        assert 'annpyl' not in text.lower(), text[max(0, text.lower().find('annpyl') - 80):][:160]


def test_the_copy_for_an_issue_names_the_saved_file_without_the_person(monkeypatch):
    """A refused report: the window shows where the file is, and its Copy button puts that text into a public issue."""
    path = r'C:\Users\Ann Pylvon\AppData\Local\ShramkoGogglesLink\reports\report-20261231-120000-1-for-issue.txt'
    kept = types.SimpleNamespace(last_path=types.SimpleNamespace(read_bytes=lambda: b'{}'), contact='', ticked=set(), ctx=stranger())
    api = report.ReportApi(None, lambda *a: None, launcher=types.SimpleNamespace(report_send=lambda rep: fb.SendResult('refused', path=path)))
    api._rep = kept
    monkeypatch.setattr(fb, 'ready_contact', lambda data: 'pilot@example.com')
    monkeypatch.setattr(api, '_contact_ready', lambda rep: True)
    monkeypatch.setattr(report, 'save_contact', lambda *a: True)
    r = api.send()
    assert r['ok'] and path in r['text'] and r['path'] == path                          # the person finds the file
    assert r'~\AppData\Local\ShramkoGogglesLink\reports\report-20261231-120000-1-for-issue.txt' in r['copy_text']
    assert not named(r['copy_text'], 'Ann Pylvon') and r['issue_url'] in r['copy_text']


def test_the_prompt_for_ones_own_ai_and_the_diagnostics_screen(monkeypatch):
    for spelling in SPELLINGS.values():
        for who in PEOPLE:
            path = spelling.format(b=B, who=who)
            out = community.scrub_problem('Picture froze, see %s now' % path)
            assert not named(out, who) and out.startswith('Picture froze, see ') and out.endswith(' now'), out
    import shramko_goggles_link as sl
    monkeypatch.setattr(sl, 'environment_report', lambda: r"Graphics: a card" + "\nprobe failed: OSError('C:\\\\Users\\\\ANNPYL~1\\\\x.dll')")
    api = home.HomeApi.__new__(home.HomeApi)
    assert api.environment() == {'ok': True, 'text': "Graphics: a card\nprobe failed: OSError('~\\\\x.dll')"}


def test_a_long_line_of_separators_is_quick():
    import time
    began = time.monotonic()
    for text in (B * 1000, '/' * 1000, 'C:' + B * 998, ('/home' * 200), ('C:' + B + 'Users' + B + 'a b ' * 240)):
        fb.sanitise(text, stranger())
    assert time.monotonic() - began < 5, os.name
    began = time.monotonic()                                    # a pasted row of slashes: 8 s when every one of them was a start
    for text in (B * 16000, '/' * 16000, (B + '/') * 8000):
        assert fb.hide_homes(text) == text
        fb._home(text, stranger())
        fb._home(text, fb.Ctx(homes=('/srv/people/ann.pylvon',), salt=b's' * 16))
    assert time.monotonic() - began < 4, os.name
