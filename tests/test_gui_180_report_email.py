"""1.8.0 (owner 17.12): the e-mail of Report a problem is required and kept for the next report.

Owner's words: the e-mail must be required; once a person has filled it in, it stays filled in; so the project can
write to these people that the error they found has been fixed. In the window (the manual report only):
- Send stays off without an address of a valid form (a simple check, no DNS); the line beside Send says why;
- the text at the field says what the address is for (writing back when the problem is fixed, nothing else), in all
  14 languages;
- the address is kept in report-contact.json beside settings.json (the program's settings folder) and filled in the
  next report; an emptied field deletes it;
- the address reaches the site with group 5 ticked by the field itself (the site keeps `contact` only with group 5);
- no log line, no self-check line and no file of the logs folder carries it; the Copy fallback (a public GitHub issue)
  carries `<email>` instead.
No goggles; the window part runs the real shell.html in headless Edge with a fake API (tests/u180_report_email_fake_api.js).
"""
import http.server
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

import feedback
import shramko_goggles_link as sl
from gui import i18n
from gui import report as rp
from test_gui_report import LOG_TEXT, FakeSession, Site
from test_gui_ui_rules import UI, scripts

ROOT = Path(__file__).resolve().parent.parent
REPORT_HTML = UI / 'screens' / 'report.html'
FAKE = Path(__file__).resolve().parent / 'u180_report_email_fake_api.js'
from page_browser import BROWSER as EDGE, SKIP as NO_BROWSER  # noqa: E402 - Chrome; Edge only when GGL_TEST_BROWSER=edge
SITE = 'C:/dev/shramko-drony-bydgoszcz/api/server.py'
ADDR = 'pilot.one+fpv@example.com'
KEYS = ('report.email_label', 'report.email_placeholder', 'report.email_why', 'report.email_needed', 'report.email_bad')
LANGS = sorted((UI / 'i18n').glob('*.json'))


def _table(path):
    return json.loads(path.read_text(encoding='utf-8'))


EN = _table(UI / 'i18n' / 'en.json')


@pytest.fixture
def env(monkeypatch, tmp_path):
    """The real launcher module and feedback.py, logs in tmp, a local fake site; every log line and console line the
    report path writes is recorded (`api.lines`)."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    log = tmp_path / 'local' / 'ShramkoGogglesLink' / 'logs' / 'run-20261217-120000.log'
    log.parent.mkdir(parents=True)
    log.write_text(LOG_TEXT, encoding='utf-8')
    monkeypatch.setattr(sl, 'FB', {'phase': 'ended', 'state': None, 'prev': None, 'keys': None, 'sampler': None,
                                   'samples': [], 'report': None, 'play360': False})
    monkeypatch.setitem(sl.LOG, 'path', log)
    lines = []
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: lines.append(str(text)))
    monkeypatch.setattr(sl, '_console', lambda *a, **k: lines.append(' '.join(map(str, a))))
    sites = []

    def api(code=201, url=None):
        if url is None:
            s = Site(code)
            sites.append(s)
            url = s.url
            api.site = s
        monkeypatch.setattr(sl, 'REPORT_URL', url)
        return rp.ReportApi(FakeSession(('--preset', 'quality')), lambda n, p: None, launcher=sl)
    api.lines, api.log, api.local = lines, log, tmp_path / 'local'
    yield api
    for s in sites:
        s.close()


def _kept_file():
    return i18n.settings_path().with_name('report-contact.json')


# ---- the form check -------------------------------------------------------------------------------------------------

GOOD = ['a@b.co', ADDR, 'jan.kowalski@poczta.onet.pl', 'x_y-z@sub.domain.example', 'ім\'я@пошта.укр', 'a' * 60 + '@ex.com']
BAD = ['', ' ', 'pilot', 'pilot@', '@example.com', 'pilot@example', 'pilot@example.c', 'pilot @example.com',
       'pilot@exa mple.com', 'a@b@c.com', '.pilot@example.com', 'pi..lot@example.com', 'pilot@example..com',
       'pilot@.example.com', '<pilot@example.com>', 'pilot@example.com,other@example.com', 'pilot@example.com;',
       '"pilot"@example.com', 'pilot@example.com\n', 'a' * 190 + '@example.com', None, 5, ['a@b.co']]


@pytest.mark.parametrize('value', GOOD)
def test_a_plain_address_is_accepted(value):
    assert rp.contact_ok(value)


@pytest.mark.parametrize('value', BAD, ids=range(len(BAD)))
def test_anything_else_is_refused(value):
    assert not rp.contact_ok(value)


def test_the_window_checks_the_same_pattern_and_the_same_length():
    assert feedback.CONTACT_MAX == 200 and rp.contact_ok is not None
    js = scripts(REPORT_HTML)
    m = re.search(r"const EMAIL = /\^(.*?)\$/;", js)
    assert m and m.group(1) == feedback.CONTACT_RE.pattern, (m and m.group(1), feedback.CONTACT_RE.pattern)
    assert 'c.length <= 200 && EMAIL.test(c)' in js
    page = REPORT_HTML.read_text(encoding='utf-8')
    assert re.search(r'<input type="text" id="rp-contact" maxlength="200" inputmode="email" autocomplete="email"', page)


# ---- Send needs the address; it reaches the site with group 5 --------------------------------------------------------

def test_send_without_an_address_sends_nothing_and_says_why(env):
    a = env()
    assert a.build('user')['contact_ok'] is False
    for contact in ('', 'pilot@example'):
        r = a.set_note('Problem: it froze', contact)
        assert r['ok'] and r['contact_ok'] is False
        s = a.send()
        assert s == {'ok': False, 'error': {'code': 'no_contact', 'text': EN['py.report.no_contact']}}, s
    assert env.site.bodies == []
    assert not _kept_file().exists()


def test_group_5_unticked_by_a_page_call_blocks_send(env):
    a = env()
    a.build('user')
    assert a.set_note('Problem: it froze', ADDR)['contact_ok'] is True
    assert 5 not in a.toggle(5)['ticked']                     # no page asks this; Send refuses it all the same
    assert a.send()['error']['code'] == 'no_contact' and env.site.bodies == []


def test_the_address_goes_to_the_site_with_group_5(env):
    a = env()
    a.build('user')
    st = a.set_note('Problem: it froze', '  ' + ADDR + ' ')
    assert st['contact_ok'] is True and 5 in st['ticked']
    r = a.send()
    assert r['ok'] and r['sent'], r
    body = json.loads(env.site.bodies[0])
    assert body['contact'] == ADDR and 5 in body['groups']
    assert env.site.bodies[0] == open(st['path'], 'rb').read()      # still exactly the preview the person saw


def test_the_site_keeps_the_contact_of_such_a_report(env):
    if not os.path.exists(SITE):
        pytest.skip('site repo not on this machine')
    a = env()
    a.build('user')
    a.set_note('Problem: it froze', ADDR)
    a.send()
    spec = importlib.util.spec_from_file_location('site_server_copy_180', SITE)
    try:
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except Exception as e:  # noqa: BLE001
        pytest.skip('site module not importable here: %r' % (e,))
    out = mod.parse_app_report(json.loads(env.site.bodies[0]))
    assert out['contact'] == ADDR and 5 in out['groups']


# ---- kept for the next report, deleted by an empty field -------------------------------------------------------------

def test_the_address_is_kept_beside_the_settings_and_filled_in_the_next_report(env):
    a = env()
    assert a.build('user')['contact'] == ''
    a.set_note('Problem: x', ADDR)
    assert not _kept_file().exists()                          # typing keeps nothing; Send does
    assert a.send()['sent']
    f = _kept_file()
    assert f.parent == i18n.settings_path().parent and f.name == feedback.CONTACT_FILE
    assert json.loads(f.read_text(encoding='utf-8'))['contact'] == ADDR
    settings = i18n.settings_path()
    assert not settings.exists() or ADDR not in settings.read_text(encoding='utf-8')
    b = env()                                                 # the next start of the program
    assert b.build('user')['contact'] == ADDR


def test_a_queued_or_refused_send_keeps_it_too(env):
    a = env(code=400)
    a.build('user')
    a.set_note('', ADDR)
    assert a.send()['ok'] and json.loads(_kept_file().read_text(encoding='utf-8'))['contact'] == ADDR


def test_an_emptied_field_deletes_it_and_a_new_address_replaces_it(env):
    a = env()
    a.build('user')
    a.set_note('', ADDR)
    a.send()
    b = env()
    assert b.build('user')['contact'] == ADDR
    b.set_note('Problem: y', ADDR[:5])                        # half typed: the kept one stays
    assert _kept_file().exists()
    b.set_note('Problem: y', '')
    assert not _kept_file().exists()
    assert env().build('user')['contact'] == ''
    c = env()
    c.build('user')
    c.set_note('', 'new@example.org')
    c.send()
    assert env().build('user')['contact'] == 'new@example.org'


@pytest.mark.parametrize('text', ['', 'not json', '[]', '{"contact": 5}', '{"contact": "x@y"}', '{"contact": "a b@c.de"}'])
def test_a_broken_kept_file_fills_nothing(env, text):
    f = _kept_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding='utf-8')
    assert env().build('user')['contact'] == ''


def test_the_file_is_in_the_settings_folder_not_the_logs_folder(tmp_path):
    assert rp.contact_path(tmp_path) == tmp_path / 'report-contact.json'
    assert i18n.settings_path(tmp_path).parent == tmp_path
    assert rp.save_contact(ADDR, tmp_path) and rp.load_contact(tmp_path) == ADDR
    assert rp.save_contact('', tmp_path) and not (tmp_path / 'report-contact.json').exists()
    assert rp.save_contact('', tmp_path)                       # nothing to delete: still done
    assert not rp.save_contact('bad', tmp_path) and not (tmp_path / 'report-contact.json').exists()


# ---- never in a log, a self-check or the logs folder -----------------------------------------------------------------

@pytest.mark.parametrize('code', [201, 400, 'dead'])
def test_no_log_line_and_no_log_file_carries_the_address(env, code):
    if code == 'dead':
        import socket
        s = socket.socket()
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
        s.close()
        a = env(url='http://127.0.0.1:%d/api/app-report' % port)
    else:
        a = env(code=code)
    a.build('user')
    a.set_note('Problem: it froze, write to ' + ADDR, ADDR)
    note = json.loads(open(a.preview()['path'], 'rb').read())['note']
    assert ADDR not in note and '<email>' in note                                   # the note is masked as before
    a.send()
    a.build('user')
    a.set_note('', '')
    assert any(line.startswith('report: ') for line in env.lines), env.lines        # the path did log
    assert not [line for line in env.lines if ADDR in line or 'example.com' in line], env.lines
    for p in env.local.rglob('*'):
        if p.is_file() and 'reports' not in p.relative_to(env.local).parts:      # the report itself, as shown
            assert ADDR not in p.read_text(encoding='utf-8', errors='replace'), p
    assert not list(env.local.rglob('report-contact.json'))


def test_only_the_report_window_reads_the_kept_file():
    users = []
    for p in ROOT.rglob('*.py'):
        rel = p.relative_to(ROOT).as_posix()
        if rel.startswith(('tests/', '.git/', 'build/', 'dist/')) or '/node_modules/' in rel:
            continue
        text = p.read_text(encoding='utf-8', errors='replace')
        if 'report-contact' in text or 'load_contact' in text or 'CONTACT_FILE' in text:
            users.append(rel)
    assert sorted(users) == ['gui/report.py', 'orchestrator/feedback.py', 'shramko_goggles_link.py'], users
    src = (ROOT / 'gui' / 'report.py').read_text(encoding='utf-8')
    assert 'log_only(' in src and src.count('log_only(') == 1                    # the one `report: built at` line
    built = src.split('def _mark_built', 1)[1].split('\n    def ', 1)[0]
    assert 'contact' not in built
    lines = [v for k, v in vars(sl).items() if k.startswith('CONTACT_') and isinstance(v, str)]
    assert len(lines) == 8 and not [t for t in lines if '%' in t or '{' in t]       # no console line names it


# ---- a refused send: the file to attach to a (public) GitHub issue carries <email> ----------------------------------

def test_window_refused_send_saves_the_issue_file_without_the_address(env):
    a = env(code=400)
    a.build('user')
    st = a.set_note('Problem: it froze', ADDR)
    r = a.send()
    assert r['ok'] and r['status'] == 'refused' and r['path'] != st['path'], r
    saved = Path(r['path']).read_text(encoding='utf-8')
    assert ADDR not in saved and '"contact": "<email>"' in saved and r['path'] in r['text']
    assert json.loads(saved)['note'] == json.loads(Path(st['path']).read_text(encoding='utf-8'))['note']
    assert env.site.bodies == [Path(st['path']).read_bytes()]          # what went is the preview, address included


def test_a_hand_edited_file_that_is_no_report_is_masked_too(tmp_path):
    p = tmp_path / 'report-20261217-120000-1.txt'
    p.write_text('my notes, write to ' + ADDR + '\n', encoding='utf-8')
    res = feedback.send(p, release='1.8.0', url='http://127.0.0.1:9/api/app-report')
    assert res.status == 'refused' and ADDR not in Path(res.path).read_text(encoding='utf-8')
    assert '<email>' in Path(res.path).read_text(encoding='utf-8') and res.path in res.text


# ---- the console's R / N / S: the same order as the window -----------------------------------------------------------

@pytest.fixture
def con(monkeypatch, tmp_path):
    """The launcher's console report (report_offer after a run, on_key before a stream) on the real feedback.py,
    a local fake site, scripted keys and input() answers; console lines, prompts and the run log recorded."""
    import builtins
    import io
    import types
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    log = tmp_path / 'local' / 'ShramkoGogglesLink' / 'logs' / 'run-20261217-120000.log'
    log.parent.mkdir(parents=True)
    log.write_text(LOG_TEXT, encoding='utf-8')
    fh = open(log, 'a', encoding='utf-8')
    console = io.StringIO()
    monkeypatch.setattr(sl, 'FB', {'phase': 'setup', 'state': None, 'prev': None, 'keys': None, 'sampler': None,
                                   'samples': [], 'report': None, 'play360': False})
    monkeypatch.setitem(sl.LOG, 'path', log)
    monkeypatch.setitem(sl.LOG, 'fh', fh)
    monkeypatch.setitem(sl.LOG, 'console', console)
    e = types.SimpleNamespace(log=log, console=console, keys=[], answers=[], prompts=[], opened=[], sites=[])

    def say(text='', mark=True):
        fh.write(str(text) + '\n')
        fh.flush()

    def ask(prompt=''):
        e.prompts.append(prompt)
        fh.write(prompt)                 # the Tee: a prompt of input() reaches the run log
        return e.answers.pop(0)
    monkeypatch.setattr(sl, 'say', say)
    monkeypatch.setattr(sl, '_open_file', e.opened.append)
    monkeypatch.setattr(builtins, 'input', ask)
    monkeypatch.setattr(sl, '_offer_key', lambda: e.keys.pop(0) if e.keys else '\r')
    monkeypatch.setattr(sys, 'argv', ['shramko_goggles_link.py'])

    def site(code=201):
        s = Site(code)
        e.sites.append(s)
        monkeypatch.setattr(sl, 'REPORT_URL', s.url)
        return s
    e.site = site
    e.text = lambda: console.getvalue()
    e.logged = lambda: (fh.flush(), log.read_text(encoding='utf-8'))[1]
    yield e
    fh.close()
    for s in e.sites:
        s.close()


def _kept():
    return feedback.load_contact()


def test_console_s_without_an_address_sends_nothing_and_says_why(con):
    s = con.site()
    con.keys[:] = ['r', 's', '\r']
    assert sl.report_offer('user', 'offer', 'stopped')
    assert s.bodies == [] and sl.CONTACT_NEEDED in con.text() and sl.CONTACT_MISSING in con.text()
    assert json.loads(Path(con.opened[0]).read_text(encoding='utf-8'))['groups'] == [1, 2, 3]


def test_console_n_asks_with_the_purpose_and_s_sends_it_with_group_5(con):
    s = con.site()
    con.keys[:] = ['r', 'n', 's']
    con.answers[:] = ['it froze', ADDR]
    assert sl.report_offer('user', 'offer', 'stopped')
    body = json.loads(s.bodies[0])
    assert body['contact'] == ADDR and 5 in body['groups'] and _kept() == ADDR
    assert con.prompts == ['Note (one line, Enter to skip): ', sl.CONTACT_PROMPT]
    assert feedback.CONTACT_WHY in con.text() and sl.CONTACT_GIVEN in con.text()
    assert EN['report.email_why'].startswith(feedback.CONTACT_WHY.rstrip('.'))   # the window's sentence
    assert ADDR not in con.text() and ADDR not in con.logged()


def test_console_r_fills_the_kept_address_and_s_sends_it(con):
    feedback.save_contact(ADDR)
    s = con.site()
    con.keys[:] = ['r', 's']
    assert sl.report_offer('user', 'offer', 'stopped')
    first = json.loads(Path(con.opened[0]).read_text(encoding='utf-8'))
    assert first['contact'] == ADDR and first['groups'] == [1, 2, 3, 5]
    assert json.loads(s.bodies[0])['contact'] == ADDR and con.prompts == []
    assert ADDR not in con.logged()


def test_console_enter_keeps_the_kept_address(con):
    feedback.save_contact(ADDR)
    s = con.site()
    con.keys[:] = ['r', 'n', 's']
    con.answers[:] = ['', '']
    assert sl.report_offer('user', 'offer', 'stopped')
    assert con.prompts[-1] == sl.CONTACT_PROMPT_KEPT and ADDR not in ''.join(con.prompts)
    assert json.loads(s.bodies[0])['contact'] == ADDR and _kept() == ADDR


def test_console_dash_deletes_the_kept_address_and_then_s_refuses(con):
    feedback.save_contact(ADDR)
    s = con.site()
    con.keys[:] = ['r', 'n', 's', '\r']
    con.answers[:] = ['', '-']
    assert sl.report_offer('user', 'offer', 'stopped')
    assert _kept() == '' and not feedback.contact_path().exists()
    assert sl.CONTACT_DELETED in con.text() and sl.CONTACT_NEEDED in con.text() and s.bodies == []


@pytest.mark.parametrize('typed,sent', [('new@example.org', 'new@example.org'), ('pilot@example', None)])
def test_console_a_new_address_replaces_it_a_bad_one_sends_nothing(con, typed, sent):
    feedback.save_contact(ADDR)
    s = con.site()
    con.keys[:] = ['r', 'n', 's', '\r']
    con.answers[:] = ['', typed]
    sl.report_offer('user', 'offer', 'stopped')
    if sent:
        assert json.loads(s.bodies[0])['contact'] == sent and _kept() == sent
    else:
        assert s.bodies == [] and sl.CONTACT_NEEDED in con.text() and _kept() == ADDR


def test_console_early_keys_need_a_kept_address(con):
    s = con.site()
    sl.on_key('r')
    sl.on_key('s')
    assert s.bodies == [] and sl.CONTACT_NEEDED_EARLY in con.text() and sl.FB['report'] is not None
    feedback.save_contact(ADDR)
    sl.on_key('r')
    sl.on_key('s')
    assert len(s.bodies) == 1 and json.loads(s.bodies[0])['contact'] == ADDR and sl.FB['report'] is None


def test_console_refused_send_points_at_a_file_without_the_address(con):
    feedback.save_contact(ADDR)
    con.site(code=400)
    con.keys[:] = ['r', 's']
    sl.report_offer('user', 'offer', 'stopped')
    m = re.search(r'It is saved here: (.+)', con.text())
    assert m, con.text()
    saved = Path(m.group(1).strip()).read_text(encoding='utf-8')
    assert ADDR not in saved and '"contact": "<email>"' in saved and ADDR not in con.logged()


# ---- texts ----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('path', LANGS, ids=lambda p: p.stem)
def test_every_language_says_what_the_address_is_for(path):
    t = _table(path)
    for k in KEYS + ('py.report.no_contact',):
        assert isinstance(t.get(k), str) and t[k].strip(), (path.stem, k)
        assert '{' not in t[k], (path.stem, k)
    assert t['report.email_placeholder'] == 'name@example.com'
    assert 'name@example.com' in t['report.email_bad']
    for k in ('report.contact_optional', 'report.email_so_we_can_reply'):
        assert k not in t, (path.stem, k)                     # "optional" is gone everywhere
    keys = list(t)
    at = keys.index('report.the_picture_froze_when_i_opened')
    assert keys[at + 1:at + 6] == list(KEYS), (path.stem, keys[at + 1:at + 6])    # beside the report's keys
    assert keys[keys.index('py.report.open_first') + 1] == 'py.report.no_contact'


def test_the_english_names_the_purpose_and_nothing_else():
    why = EN['report.email_why']
    assert 'only to answer you about this report and to tell you when it is fixed' in why and 'nothing else' in why
    assert 'never shown in public' in why
    # lead 39 (F3): what clearing the field does, and what it does not (the unsent queue goes out with the address)
    assert ('clearing the field removes it from the settings and from the saved copies of reports on this PC, while '
            'reports not sent yet still go out with it') in why
    assert EN['report.email_label'] == 'Your e-mail (required)'
    page = REPORT_HTML.read_text(encoding='utf-8')
    assert '>%s</span>' % EN['report.email_why'] in page and 'Contact (optional)' not in page


ERASE_TO = 'zmei116@gmail.com'      # the address for a request to delete, as in the site's privacy text (owner 17.12)


def test_the_address_is_kept_until_the_person_asks_and_every_text_says_where_to_ask():
    """Owner 17.12: a reporter's address is not deleted after the fix, nor after a year; it is kept while Goggles Link
    is developed and deleted when the person asks. Every language of the window and the console's N line say where to
    ask; none names a time limit."""
    why = EN['report.email_why']
    assert 'while Shramko Goggles Link is developed' in why and 'delete it when you ask: write to %s' % ERASE_TO in why
    assert ERASE_TO in feedback.CONTACT_WHY and why.startswith(feedback.CONTACT_WHY.rstrip('.'))
    for path in LANGS:
        table = _table(path)
        text = table['report.email_why']
        assert ERASE_TO in text and 'Shramko Goggles Link' in text, path.name
        assert not re.search(r'\d', text.replace(ERASE_TO, '')), (path.name, text)   # no "12 months", no "365 days"
    for line in (feedback.CONTACT_WHY, sl.CONTACT_GIVEN, sl.CONTACT_NEEDED, EN['py.report.no_contact']):
        assert 'when this problem is fixed' not in line and not re.search(r'(?i)\b(month|year|days?)\b', line), line


# ---- the window: headless Edge -------------------------------------------------------------------------------------

def edge(tmp_path, kept='', scen='type', shot=None, png=None, size=(1100, 900)):
    ui = tmp_path / 'ui'
    shutil.copytree(UI, ui)
    shutil.copy(FAKE, ui / 'fake.js')
    shell = (ui / 'shell.html').read_text(encoding='utf-8')
    assert '<script>\n(function(){' in shell
    preamble = 'window.KEPT = %s; window.SCEN = %s; window.SHOT = %s;' % (json.dumps(kept), json.dumps(scen),
                                                                          json.dumps(shot))
    (ui / 'shell.html').write_text(shell.replace('<script>\n(function(){', '<script>' + preamble + '</script>'
                                                 '<script src="fake.js"></script>\n<script>\n(function(){', 1),
                                   encoding='utf-8')
    handler = type('Quiet', (http.server.SimpleHTTPRequestHandler,), {'log_message': lambda *a: None})
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), lambda *a, **k: handler(*a, directory=str(ui), **k))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = 'http://127.0.0.1:%d/shell.html' % srv.server_address[1]
    args = [EDGE, '--headless=new', '--disable-gpu', '--hide-scrollbars', '--user-data-dir=' + str(tmp_path / 'edge'),
            '--window-size=%d,%d' % size, '--virtual-time-budget=12000']
    try:
        args += ['--screenshot=' + str(png), url] if png else ['--dump-dom', url]
        r = subprocess.run(args, capture_output=True, timeout=120, text=True, encoding='utf-8', errors='replace')
    finally:
        srv.shutdown()
    if png:
        return r
    m = re.search(r'<pre id="r180-out">(.*?)</pre>', r.stdout, re.S)
    assert m, 'no harness output: ' + r.stdout[-400:] + r.stderr[-400:]
    return json.loads(m.group(1).replace('&quot;', '"').replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>'))


def _need_edge():
    if not Path(EDGE).exists():
        pytest.skip(NO_BROWSER)


def test_in_the_window_send_waits_for_a_valid_address_and_says_why(tmp_path):
    _need_edge()
    out = edge(tmp_path, kept='', scen='type')
    assert out['built'] and out['field'] == '', out
    assert out['label'] == EN['report.email_label'] and out['placeholder'] == 'name@example.com', out
    assert out['why'] == EN['report.email_why'], out
    assert out['send0'] is True and out['need0'] == {'shown': True, 'text': EN['report.email_needed']}, out
    assert out['send1'] is True and out['need1'] == {'shown': True, 'text': EN['report.email_bad']}, out
    assert out['send2'] is False and out['need2']['shown'] is False, out
    assert out['sends'] == 1 and out['done'], out
    assert out['notes'][-1][1] == 'pilot@example.com', out['notes']


def test_in_the_window_the_kept_address_is_filled_in_and_sent(tmp_path):
    _need_edge()
    out = edge(tmp_path, kept=ADDR, scen='kept')
    assert out['field'] == ADDR and out['send0'] is False and out['need0']['shown'] is False, out
    assert out['sends'] == 1 and out['done'] and out['notes'][-1][1] == ADDR, out


def test_in_the_window_clearing_the_field_forgets_it_and_blocks_send(tmp_path):
    _need_edge()
    out = edge(tmp_path, kept=ADDR, scen='clear')
    assert out['field'] == ADDR, out
    assert out['send1'] is True and out['need1'] == {'shown': True, 'text': EN['report.email_needed']}, out
    assert out['notes'][-1][1] == '', out['notes']             # set_note('') = the kept address is deleted
    assert out['sends'] == 0 and not out['done'], out


def test_in_the_window_the_copy_for_github_never_carries_the_address(tmp_path):
    _need_edge()
    out = edge(tmp_path, kept=ADDR, scen='fail')
    assert out['sends'] == 1 and out['fallback'], out
    assert len(out['copied']) == 1, out
    assert ADDR not in out['copied'][0] and '"contact": "<email>"' in out['copied'][0], out['copied']


# ---- lead 39 (F3): a cleared field takes the address out of the saved copies, never out of the unsent queue ----------

def _saved_copies():
    return sorted(feedback.reports_dir().glob('report-*.txt'))


def _queue_item(addr):
    """One unsent report in reports/queue (the person sent it with the address; it goes out with it)."""
    q = feedback.queue_dir()
    q.mkdir(parents=True, exist_ok=True)
    item = q / 'q-20261217-120000-1.json'
    item.write_text(json.dumps({'contact': addr, 'groups': [1, 5]}), encoding='utf-8')
    return item, item.read_bytes()


def test_in_the_window_a_cleared_field_takes_the_address_out_of_every_saved_copy(env):
    feedback.save_contact(ADDR)
    a = env()
    a.build('user')
    a.set_note('it froze', ADDR)
    a.set_note('it froze', 'pilot.one+fp')                    # typing: a part of the address in a preview too
    older = _saved_copies()[0]
    os.utime(older, (1_700_000_000, 1_700_000_000))           # cleanup_previews counts 14 days from this time
    item, queued = _queue_item(ADDR)
    before = len(_saved_copies())
    assert before >= 3 and any(ADDR in p.read_text(encoding='utf-8') for p in _saved_copies())
    a.set_note('it froze', '')
    assert not _kept_file().exists()
    copies = _saved_copies()
    assert len(copies) == before + 1                           # nothing deleted; the new preview has no address
    for p in copies:
        text = p.read_text(encoding='utf-8')
        body = json.loads(text)
        assert ADDR not in text and 'pilot.one+fp' not in text, p.name
        assert body['contact'] in ('', '<email>'), (p.name, body['contact'])
    assert older.stat().st_mtime == 1_700_000_000
    assert item.read_bytes() == queued                         # the unsent report still goes out with the address


def test_in_the_window_an_empty_field_with_nothing_kept_rewrites_nothing(env):
    a = env()
    a.build('user')
    a.set_note('one', '')
    stamps = {p: p.stat().st_mtime_ns for p in _saved_copies()}
    a.set_note('two', '')
    assert all(p.stat().st_mtime_ns == t for p, t in stamps.items())


def test_console_dash_takes_the_address_out_of_every_saved_copy_but_not_the_queue(con):
    feedback.save_contact(ADDR)
    con.site()
    item, queued = _queue_item(ADDR)
    con.keys[:] = ['r', 'n', '\r']
    con.answers[:] = ['', '-']
    sl.report_offer('user', 'offer', 'stopped')
    assert sl.CONTACT_DELETED in con.text() and _kept() == ''
    copies = _saved_copies()
    assert len(copies) >= 2 and not [p.name for p in copies if ADDR in p.read_text(encoding='utf-8')]
    assert item.read_bytes() == queued


# ---- lead 39 (F9): the console refuses a longer address, it never cuts it ---------------------------------------------

def test_console_a_longer_address_is_refused_with_the_reason_not_cut(con):
    long_addr = 'a' * 189 + '@example.community'               # cut at 200 it would read ...@example.co
    assert len(long_addr) > feedback.CONTACT_MAX and feedback.contact_ok(long_addr[:feedback.CONTACT_MAX])
    s = con.site()
    con.keys[:] = ['r', 'n', 's', '\r']
    con.answers[:] = ['', long_addr]
    sl.report_offer('user', 'offer', 'stopped')
    assert sl.CONTACT_TOO_LONG in con.text() and s.bodies == [] and _kept() == ''
    for p in _saved_copies():
        assert json.loads(p.read_text(encoding='utf-8'))['contact'] == '', p.name


def test_a_longer_address_never_reaches_the_report_cut(env):
    long_addr = 'a' * 189 + '@example.community'
    a = env()
    a.build('user')
    r = a.set_note('', long_addr)
    assert json.loads(r['preview'])['contact'] == '' and r['contact_ok'] is False
    assert a.send()['ok'] is False and env.site.bodies == []
