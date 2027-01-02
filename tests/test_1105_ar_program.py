"""The AR program on this PC (gui/argates_app.py): fetched, checked, unpacked, opened, removed. The "GitHub" here is a server
on 127.0.0.1, the program a fake process, every folder pytest's own. No goggles, no adb, no USB."""
import contextlib
import hashlib
import http.server
import io
import json
import os
import re
import stat
import subprocess
import threading
import time
import urllib.parse
import zipfile
from pathlib import Path

import pytest

import gui.argates as argates
import gui.argates_app as app
import gui.argates_goggles as gg
from gui import analog_channel as ch

ROOT = Path(__file__).resolve().parents[1]
VERSION = '0.2.0-alpha'
START = ['python/python.exe', '-X', 'utf8', 'ar-gates/ar.py', 'open']


def package(version=VERSION, more=(), start=START, links=()):
    """The bytes of a small package: the folder, its Python, its package.json."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('ShramkoFpvAr/package.json', json.dumps({'name': 'shramko-fpv-ar', 'version': version, 'start': start}))
        z.writestr('ShramkoFpvAr/python/python.exe', b'MZ')
        z.writestr('ShramkoFpvAr/ar-gates/ar.py', os.urandom(300_000).hex())
        for name in more:
            z.writestr(name, b'x')
        for name in links:
            info = zipfile.ZipInfo(name)
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(info, '/etc/passwd')
    return out.getvalue()


class GitHub:
    """Serves `data` at every path. `cut`: a list of byte counts after which an answer breaks off (None: whole).
    `ranges` off: every answer is the whole file. `says`: what it was asked for. `pages`: for each answer None, or
    (a page that a proxy gives in its place, whether its length is told)."""

    def __init__(self, data, cut=(), ranges=True, status=None, pages=()):
        hub, self.cut, self.says, self.pages = self, list(cut), [], list(pages)

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                asked = self.headers.get('Range')
                hub.says.append(asked)
                if status:
                    self.send_error(status)
                    return
                page = hub.pages.pop(0) if hub.pages else None
                if page:
                    self.send_response(200)
                    if page[1]:
                        self.send_header('Content-Length', str(len(page[0])))
                    self.end_headers()
                    self.wfile.write(page[0])
                    return
                begin = int(re.match(r'bytes=(\d+)-', asked)[1]) if asked and ranges else 0
                body = data[begin:]
                self.send_response(206 if asked and ranges else 200)
                self.send_header('Content-Length', str(len(body)))
                if asked and ranges:
                    self.send_header('Content-Range', 'bytes %d-%d/%d' % (begin, len(data) - 1, len(data)))
                self.end_headers()
                cut_at = hub.cut.pop(0) if hub.cut else None
                self.wfile.write(body if cut_at is None else body[:cut_at])

            def log_message(self, *_a):
                pass
        self.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
        self.url = 'http://127.0.0.1:%d/Shramko-FPV-AR.zip' % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def hub():
    made = []

    def make(data, **kw):
        made.append(GitHub(data, **kw))
        return made[-1]
    yield make
    for h in made:
        h.server.shutdown()
        h.server.server_close()


class Proc:
    """A program that runs until end(rc)."""
    count = 4000

    def __init__(self):
        Proc.count += 1
        self.pid, self._rc, self._done = Proc.count, None, threading.Event()

    def end(self, rc=0):
        self._rc = rc
        self._done.set()

    def wait(self):
        assert self._done.wait(20)
        return self._rc


class Popen:
    def __init__(self):
        self.calls, self.procs = [], []

    def __call__(self, argv, **kw):
        self.calls.append((argv, kw))
        self.procs.append(Proc())
        return self.procs[-1]

    def start_time(self, pid):
        return next((7 for p in self.procs if p.pid == pid and not p._done.is_set()), None)


def release(data, url='http://127.0.0.1:9/x.zip', **more):
    return dict({'version': VERSION, 'url': url, 'size': len(data), 'unpacked': 10**6,
                 'sha256': hashlib.sha256(data).hexdigest()}, **more)


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.delenv(app.PACKAGE_ENV, raising=False)
    monkeypatch.setattr(app, 'icon_places', lambda: [], raising=False)           # never this PC's desktop and registry
    monkeypatch.setattr(app, 'registry', lambda: None, raising=False)
    popen = Popen()

    def make(rel, **kw):
        events = []
        kw.setdefault('disk_free', lambda _p: 10**12)
        a = app.ArApp(lambda n, p: events.append((n, p)), base=tmp_path / 'ShramkoFpvAr', release=rel,
                      allowed=lambda _u: True, popen=popen, start_time=popen.start_time, offered=True, sleep=lambda _s: None,
                      every_s=0, **kw)
        a.events, a.popen = events, popen
        return a
    yield make
    for p in popen.procs:
        p.end()


def done(a):
    a.thread.join(20)
    assert not a.thread.is_alive()
    return a.snapshot()


def until(what, s=10):
    end = time.monotonic() + s
    while not what():
        assert time.monotonic() < end
        time.sleep(0.01)


def nothing_there(a):
    """No version, no half one, and nothing was started."""
    there = a.base / 'app'
    return (not there.exists() or os.listdir(there) == []) and a.popen.calls == []


# ---- the whole way -----------------------------------------------------------------------------------------------------

def test_one_press_fetches_checks_unpacks_and_opens(make, hub):
    data = package()
    h = hub(data)
    a = make(release(data, h.url), adb=lambda: r'C:\x\adb.exe')
    assert a.snapshot()['state'] == 'none' and a.snapshot()['size_mb'] == round(len(data) / 1e6)
    a.install('ru')
    s = done(a)
    assert (s['state'], s['installed'], s['open'], s['newer']) == ('running', VERSION, True, False)
    states = [p['state'] for n, p in a.events if n == 'argates']
    order = [x for i, x in enumerate(states) if i == 0 or states[i - 1] != x]
    assert order[:3] == ['fetching', 'checking', 'unpacking'] and order[-1] == 'running', order
    seen = [p['percent'] for _n, p in a.events if p['state'] == 'fetching']
    assert seen == sorted(seen) and seen[-1] == 100
    folder = a.base / 'app' / VERSION
    (argv, kw), = a.popen.calls
    assert argv == [str(folder / 'python' / 'python.exe'), *START[1:]] and kw['cwd'] == str(folder)
    env = kw['env']
    assert env['FPVAR_DATA'] == str(a.base / 'data') and env['FPVAR_LANG'] == 'ru' and env['FPVAR_FROM'] == 'goggles-link'
    assert env['SHRAMKO_ADB'] == r'C:\x\adb.exe' and (a.base / 'data').is_dir()
    assert os.listdir(a.base / 'app') == [VERSION] and not (a.base / 'downloads').exists() and h.says == [None]


def test_a_broken_line_is_taken_up_from_where_it_broke(make, hub):
    data = package()
    h = hub(data, cut=[100_000, 50_000])
    a = make(release(data, h.url))
    a.install()
    assert done(a)['state'] == 'running'
    assert h.says == [None, 'bytes=100000-', 'bytes=150000-']


def test_a_line_that_stays_broken_is_said_and_the_next_press_goes_on(make, hub):
    data = package()
    h = hub(data, cut=[120_000] + [0] * (app.TRIES + 1))
    a = make(release(data, h.url))
    a.install()
    s = done(a)
    assert s['state'] == 'failed' and s['code'] == 'network' and s['text'] == app.TEXTS['network'] and nothing_there(a)
    assert a._part().stat().st_size == 120_000
    h.cut = []
    a.install()
    assert done(a)['state'] == 'running' and h.says[-1] == 'bytes=120000-'


def test_stop_keeps_what_came_and_opens_nothing(make, hub):
    data = package()
    h = hub(data)
    a = make(release(data, h.url))
    a._emit = lambda _n, p: a.stop() if p['state'] == 'fetching' and a._done else None
    a.install()
    s = done(a)
    kept = a._part().stat().st_size
    assert s['state'] == 'none' and 0 < kept <= len(data) and nothing_there(a)
    a._emit = None
    a.install()
    assert done(a)['state'] == 'running' and (kept == len(data) or h.says[-1] == 'bytes=%d-' % kept)


def test_stop_while_it_is_unpacked_leaves_no_half_program(make, hub):
    data = package(more=['ShramkoFpvAr/a%03d' % i for i in range(50)])
    a = make(release(data, hub(data).url))
    a._emit = lambda _n, p: a.stop() if p['state'] == 'unpacking' and p['percent'] else None
    a.install()
    assert done(a)['state'] == 'none' and nothing_there(a) and a._part().stat().st_size == len(data)


def test_a_server_without_ranges_sends_it_all_again(make, hub):
    data = package()
    h = hub(data, cut=[90_000], ranges=False)
    a = make(release(data, h.url))
    a.install()
    assert done(a)['state'] == 'running' and h.says == [None, 'bytes=90000-']


PAGE = b'<html>Please sign in to the network</html>'


@pytest.mark.parametrize('told', [True, False])
def test_a_page_in_the_place_of_the_file_never_costs_what_had_come(make, hub, told):
    data = package()
    h = hub(data, cut=[90_000], pages=[None, (PAGE, told)])
    a = make(release(data, h.url))
    a.install()
    assert done(a)['state'] == 'running' and h.says == [None, 'bytes=90000-', 'bytes=90000-']      # and the line goes on by itself


@pytest.mark.parametrize('told', [True, False])
def test_a_page_every_time_is_a_broken_line_not_another_file(make, hub, told):
    data = package()
    a = make(release(data, hub(data, cut=[90_000], pages=[None] + [(PAGE, told)] * 20).url))
    a.install()
    assert done(a)['code'] == 'network' and a._part().read_bytes() == data[:90_000]


# ---- every refusal -----------------------------------------------------------------------------------------------------

def test_another_file_is_deleted_and_not_started(make, hub):
    data = package()
    other = bytes([data[0]]) + data[1:-1] + bytes([data[-1] ^ 1])
    a = make(release(data, hub(other).url))
    a.install()
    s = done(a)
    assert s['code'] == 'other_file' and s['text'] == app.TEXTS['other_file'] and nothing_there(a) and not a._part().exists()


@pytest.mark.parametrize('more', [1, -1])
def test_a_file_of_another_size_is_deleted(make, hub, more):
    data = package()
    a = make(release(data, hub(data + b'x' if more > 0 else data[:-1]).url))
    a.install()
    assert done(a)['code'] == 'other_file' and nothing_there(a) and not a._part().exists()


@pytest.mark.parametrize('kw', [
    {'more': ['ShramkoFpvAr/../../evil.txt']}, {'more': ['/evil.txt']}, {'more': ['C:/evil.txt']},
    {'more': ['ShramkoFpvAr\\..\\..\\evil.txt']}, {'more': ['other/evil.txt']}, {'links': ['ShramkoFpvAr/link']},
    {'more': ['ShramkoFpvAr/CON']}, {'version': '../../x'}, {'version': '0.1.0'}, {'start': []},
    {'start': ['../evil.exe']}, {'start': ['C:/Windows/System32/cmd.exe']}, {'start': ['python/other.exe']}])
def test_a_zip_that_wants_out_of_its_folder_is_refused_whole(make, hub, tmp_path, kw):
    data = package(**kw)
    a = make(release(data, hub(data).url))
    a.install()
    s = done(a)
    assert s['code'] == 'other_file' and nothing_there(a) and not a._part().exists()
    assert not list(tmp_path.rglob('evil*')) and not list(tmp_path.rglob('link'))


def test_too_many_files_and_too_big_ones_are_refused(make, hub, monkeypatch):
    data = package(more=['ShramkoFpvAr/a%d' % i for i in range(20)])
    monkeypatch.setattr(app, 'MAX_MEMBERS', 20)
    a = make(release(data, hub(data).url))
    a.install()
    assert done(a)['code'] == 'other_file' and nothing_there(a)
    monkeypatch.setattr(app, 'MAX_MEMBERS', 30000)
    monkeypatch.setattr(ch, 'UNPACK_FACTOR', 1)
    a.install()
    assert done(a)['code'] == 'other_file' and nothing_there(a)


def test_a_full_disk_is_said_before_anything_is_fetched(make, hub):
    data = package()
    h = hub(data)
    a = make(release(data, h.url, unpacked=10**9), disk_free=lambda _p: 900 * 10**6)
    a.install()
    s = done(a)
    assert s['code'] == 'disk' and '1.3 GB' in s['text'] and '0.9 GB' in s['text'] and h.says == [] and nothing_there(a)


def test_a_disk_that_fills_up_meanwhile_is_said_before_the_unpacking(make, hub):
    data = package()
    frees = iter([10**12, 0])
    a = make(release(data, hub(data).url), disk_free=lambda _p: next(frees))
    a.install()
    assert done(a)['code'] == 'disk' and nothing_there(a) and a._part().exists()      # the next press need not fetch it again


def test_github_without_the_file_says_its_number(make, hub):
    a = make(release(b'x' * 10, hub(b'', status=404).url))
    a.install()
    s = done(a)
    assert s['code'] == 'github' and '404' in s['text'] and nothing_there(a)


def test_only_github_itself_is_asked_and_followed(make):
    for good in ('https://github.com/a/b', 'https://objects.githubusercontent.com/x?y=1', 'https://release-assets.githubusercontent.com/x'):
        assert app.address_ok(good), good
    for bad in ('http://github.com/a', 'https://github.com.evil.example/a', 'https://evilgithubusercontent.com/a', 'https://evil.example/',
                'https://github.com@evil.example/a', 'https://user@github.com/a', 'https://github.com:444/a', 'file:///c:/x', '', 'https://['):
        assert not app.address_ok(bad), bad
    with pytest.raises(ch.PackageError):
        app._Redirects(app.address_ok).redirect_request(None, None, 302, '', {}, 'https://evil.example/x.zip')
    a = make(release(b'x' * 10))
    a._allowed = app.address_ok                        # the release's own address is looked at too
    a.install()
    assert done(a)['state'] == 'failed' and nothing_there(a)


def test_a_redirect_to_another_place_is_not_followed(make, hub):
    data, seen = package(), []
    there = hub(data)

    class Sends(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(302)
            self.send_header('Location', there.url)
            self.end_headers()

        def log_message(self, *_a):
            pass
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Sends)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        first = 'http://127.0.0.1:%d/a' % server.server_address[1]
        a = make(release(data, first))
        a._allowed = lambda u: seen.append(u) or u == first
        a.install()
        assert done(a)['state'] == 'failed' and there.says == [] and there.url in seen and nothing_there(a)
        a._allowed = lambda _u: True                   # and an allowed one is
        a.install()
        assert done(a)['state'] == 'running' and there.says == [None]
    finally:
        server.shutdown()
        server.server_close()


# ---- a file that is on the PC already ------------------------------------------------------------------------------------

def test_a_given_file_is_checked_just_the_same_and_stays(make, tmp_path, monkeypatch):
    data, other = package(), package()
    good, bad = tmp_path / 'good.zip', tmp_path / 'bad.zip'
    good.write_bytes(data)
    bad.write_bytes(other)
    a = make(release(data))
    monkeypatch.setenv(app.PACKAGE_ENV, str(bad))
    a.install()
    assert done(a)['code'] == 'other_file' and nothing_there(a) and bad.exists()
    monkeypatch.setenv(app.PACKAGE_ENV, str(good))
    a.install()
    assert done(a)['state'] == 'running' and good.exists()
    assert app.PACKAGE_ENV not in a.popen.calls[0][1]['env']


def test_the_mark_of_a_test_build_takes_a_given_file_and_says_so(make, tmp_path, monkeypatch, capsys):
    a = make(release(b'', sha256=app.TEST_SHA))
    a.install()
    assert done(a)['code'] == 'github' and a.snapshot()['test'] is True and nothing_there(a)      # nothing to fetch from
    file = tmp_path / 'try.zip'
    file.write_bytes(package(version='0.9.9-beta'))
    monkeypatch.setenv(app.PACKAGE_ENV, str(file))
    assert a.snapshot()['size_mb'] == round(file.stat().st_size / 1e6)
    a.install()
    assert done(a)['installed'] == '0.9.9-beta' and 'TEST BUILD' in capsys.readouterr().err


# ---- versions, open, remove ------------------------------------------------------------------------------------------------

def put(a, version, whole=True, folder=None):
    d = a.base / 'app' / (folder or version)
    (d / 'python').mkdir(parents=True)
    (d / 'python' / 'python.exe').write_bytes(b'MZ')
    if whole:
        (d / 'package.json').write_text(json.dumps({'name': 'shramko-fpv-ar', 'version': version, 'start': START}), encoding='utf-8')
    return d


def test_the_newest_whole_version_is_opened_never_a_half_one(make):
    a = make(release(b'x'))
    put(a, '0.2.0-alpha')
    newest = put(a, '0.10.0-alpha')
    put(a, '0.11.0', whole=False)
    put(a, '0.12.0', folder='0.12.0.part')
    put(a, '0.13.0', folder='0.14.0')
    assert [v for v, _f in a.versions()] == ['0.10.0-alpha', '0.2.0-alpha']
    a.open()
    assert a.popen.calls[0][0][0] == str(newest / 'python' / 'python.exe')
    order = ['0.2.0-alpha', '0.2.0-alpha.2', '0.2.0-beta', '0.2.0-rc1', '0.2.0', '0.2.1-alpha', '1.0.0']
    assert sorted(reversed(order), key=app.key) == order
    assert [app.key(x) for x in ('', 'x', '1.2', '..', '0.2.0-alpha.part', None, 5)] == [None] * 7


def test_an_older_program_can_be_opened_and_the_new_one_is_offered(make, hub):
    data = package(version='0.3.0-alpha')
    a = make(release(data, hub(data).url, version='0.3.0-alpha'))
    put(a, VERSION)
    s = a.snapshot()
    assert (s['state'], s['installed'], s['newer'], s['version']) == ('ready', VERSION, True, '0.3.0-alpha')
    a.install()
    s = done(a)
    assert (s['installed'], s['newer'], s['state']) == ('0.3.0-alpha', False, 'running')


def test_open_twice_calls_the_first_one_to_the_front(make):
    a = make(release(b'x'))
    put(a, VERSION)
    assert a.open()['state'] == 'running'
    assert a.open()['state'] == 'running' and len(a.popen.calls) == 2
    first, second = a.popen.procs
    second.end()
    time.sleep(0.05)
    assert a.snapshot()['state'] == 'running'
    first.end()
    until(lambda: a.snapshot()['state'] == 'ready')
    until(lambda: a.events[-1][1]['state'] == 'ready')


def test_a_window_opened_later_knows_the_program_of_the_one_before(make):
    a = make(release(b'x'))
    put(a, VERSION)
    a.open()
    b = make(release(b'x'))                             # Goggles Link was closed and opened again
    assert b.snapshot()['state'] == 'running'
    a.popen.procs[0].end()
    until(lambda: b.snapshot()['state'] == 'ready')
    assert make(release(b'x')).snapshot()['state'] == 'ready'


def test_a_program_that_does_not_start_says_its_last_words(make):
    a = make(release(b'x'))
    put(a, VERSION)

    def dies(argv, **kw):
        kw['stdout'].write(b'first line\nno module named cv2\n\n')
        kw['stdout'].flush()
        p = Proc()
        p.end(1)
        return p
    a._popen = dies
    a.open()
    until(lambda: a.snapshot()['state'] == 'failed')
    s = a.snapshot()
    assert s['code'] == 'start' and 'no module named cv2' in s['text'] and s['installed'] == VERSION

    def gone(argv, **kw):
        raise FileNotFoundError(2, 'no such file')
    a._popen = gone
    assert a.open()['code'] == 'start'


def test_open_without_a_program_says_what_to_press(make):
    s = make(release(b'x')).open()
    assert s['state'] == 'failed' and s['text'] == app.TEXTS['not_there']


def test_remove_takes_the_program_and_leaves_the_rooms(make):
    a = make(release(b'x'))
    put(a, VERSION)
    put(a, '0.1.0', whole=False, folder='0.1.0.part')
    room = a.base / 'data' / 'rooms-own' / 'my' / 'course.txt'
    room.parent.mkdir(parents=True)
    room.write_text('gate', encoding='utf-8')
    a.open()
    s = a.remove()
    assert s['code'] == 'open_now' and s['installed'] == VERSION                  # not under an open program
    a.popen.procs[0].end()
    until(lambda: a.snapshot()['state'] == 'ready')
    s = a.remove()
    assert s['state'] == 'none' and os.listdir(a.base / 'app') == [] and room.read_text(encoding='utf-8') == 'gate'


def link(at, to):
    """A link to a folder that needs no rights: on Windows a junction."""
    if os.name == 'nt':
        import _winapi
        _winapi.CreateJunction(str(to), str(at))
    else:
        os.symlink(to, at, target_is_directory=True)


def test_remove_takes_only_version_folders_of_ours_and_never_a_link(make, tmp_path):
    a = make(release(b'x'))
    put(a, VERSION)
    put(a, '0.1.0', folder='0.1.0.old.part')
    where, other = a.base / 'app', tmp_path / 'work'
    (other / 'rooms').mkdir(parents=True)
    (other / 'rooms' / 'course.txt').write_text('gate', encoding='utf-8')
    for name in ('0.3.0', '0.3.1.part', '0.3.2.old.part'):          # named like ours, and lead out of app/
        link(where / name, other)
    (where / 'my tracks').mkdir()
    (where / 'my tracks' / 'a.toml').write_text('mine', encoding='utf-8')
    (where / 'notes.txt').write_text('mine', encoding='utf-8')
    for s in (a.remove(), a.snapshot('en'), a.remove()):            # the look after it takes nothing either
        assert (s['state'], s.get('code'), s['left']) == ('none', None, False)
        assert sorted(os.listdir(where)) == ['0.3.0', '0.3.1.part', '0.3.2.old.part', 'my tracks', 'notes.txt']
    for name in ('0.3.0', '0.3.1.part', '0.3.2.old.part'):
        assert ch._is_link(where / name) and (where / name / 'rooms' / 'course.txt').read_text(encoding='utf-8') == 'gate'
    assert (where / 'my tracks' / 'a.toml').read_text(encoding='utf-8') == 'mine'


def test_remove_waits_for_a_file_that_is_held_for_a_moment(make, monkeypatch):
    a = make(release(b'x'))
    put(a, VERSION)
    real, held = ch._remove, [3]

    def remove(p):                                      # an adb.exe of the program that is still ending
        if str(p).endswith('.old.part') and os.path.exists(p) and held[0]:
            held[0] -= 1
            raise PermissionError(13, 'Access is denied')
        real(p)
    monkeypatch.setattr(ch, '_remove', remove)
    monkeypatch.setattr(app.shutil, 'rmtree', lambda p, ignore_errors=False, _real=app.shutil.rmtree: None if held[0] else _real(p, ignore_errors))
    s = a.remove()
    assert s['state'] == 'none' and not s['left'] and os.listdir(a.base / 'app') == [] and held == [0]


@pytest.mark.skipif(os.name != 'nt', reason='an open file can be deleted there')
def test_what_stays_held_is_said_and_the_button_finishes_it_later(make):
    a = make(release(b'x'))
    old = put(a, '0.1.0', folder='0.1.0.old.part')      # the rename went well, a program out of it still runs
    with open(old / 'python' / 'python.exe', 'rb'):
        s = a.remove()
        assert (s['state'], s['code'], s['installed'], s['left']) == ('failed', 'held', None, True)
        assert s['text'] == app.TEXTS['held'].format(error=s['text'].split('(')[1].split(')')[0])
        assert not (old / 'package.json').exists()      # everything else is gone at once
        assert a.snapshot('en')['code'] == 'held'       # a look takes nothing from whoever holds it
        assert make(release(b'x')).snapshot('en')['left'] is True
    s = a.remove()
    assert s['state'] == 'none' and s['left'] is False and os.listdir(a.base / 'app') == []


def test_what_a_removal_left_goes_at_the_next_look_never_under_an_open_program(make):
    a = make(release(b'x'))
    put(a, VERSION)
    for folder in ('0.1.0.old.part', '0.1.1.part', 'mine.part'):
        put(a, '0.1.0', folder=folder)
    a.open()
    assert a.snapshot('en')['left'] is True and len(os.listdir(a.base / 'app')) == 4
    a.popen.procs[0].end()
    until(lambda: a.snapshot()['state'] == 'ready')
    s = make(release(b'x')).snapshot('en')              # the window opened again
    assert s['state'] == 'ready' and s['left'] is False and sorted(os.listdir(a.base / 'app')) == [VERSION, 'mine.part']


@pytest.mark.parametrize('how', ['open', 'flies'])
def test_a_program_opened_by_its_own_icon_is_not_removed_either(make, monkeypatch, how):
    a = make(release(b'x'))
    put(a, VERSION)
    if how == 'open':
        note = a.base / 'data' / 'ar' / 'home.json'
        note.parent.mkdir(parents=True)
        note.write_text(json.dumps({'port': 42484, 'pid': 777}), encoding='utf-8')
        born = [note.stat().st_mtime - 1]
        a._start_time = lambda pid: int((born[0] + 11644473600) * 1e7) if pid == 777 else None
    else:
        fly = [True]
        monkeypatch.setattr(gg, 'flying', lambda base=None: base == a.base and fly[0])
    s = a.remove()
    assert s['code'] == 'open_now' and s['text'] == app.TEXTS['open_now'] and s['installed'] == VERSION
    if how == 'open':
        born[0] += 60                                   # it has ended, another program has its number
    else:
        fly[0] = False
    assert a.remove()['state'] == 'none'


class Registry:
    """winreg with the one key."""
    HKEY_CURRENT_USER = 'HKCU'

    def __init__(self, where):
        self.where, self.gone = where, []

    def OpenKey(self, root, name):
        assert (root, name) == ('HKCU', app.UNINSTALL)
        if self.where is None:
            raise FileNotFoundError(2, 'no such key')
        return contextlib.nullcontext(name)

    def QueryValueEx(self, _key, name):
        assert name == 'InstallLocation'
        return self.where, 1

    def DeleteKey(self, root, name):
        self.gone.append((root, name))


@pytest.mark.parametrize('ours', [True, False])
def test_the_icons_and_the_line_in_settings_go_with_the_program_only_when_they_are_its_own(make, monkeypatch, tmp_path, ours):
    a = make(release(b'x'))
    top = put(a, VERSION) if ours else tmp_path / 'unpacked by hand' / 'ShramkoFpvAr'
    if not ours:
        put(a, VERSION)
    icons = [tmp_path / 'desktop' / 'Shramko FPV AR.lnk', tmp_path / 'menu' / 'Shramko FPV AR.lnk', tmp_path / 'no such' / 'x.lnk']
    for odd, f in enumerate(icons[:2]):
        f.parent.mkdir()
        f.write_bytes(b'L\0\0\0' + b'x' * odd + ('"%s" open' % (top / 'ar-gates' / 'ar.py')).upper().encode('utf-16-le'))
    note = a.base / 'data' / 'ar' / 'icons.json'
    note.parent.mkdir(parents=True)
    note.write_text(json.dumps({'package': str(top), 'version': VERSION}), encoding='utf-8')
    reg = Registry(str(top))
    monkeypatch.setattr(app, 'icon_places', lambda: icons, raising=False)
    monkeypatch.setattr(app, 'registry', lambda: reg, raising=False)
    assert a.remove()['state'] == 'none'
    assert [f.exists() for f in icons[:2]] == [not ours] * 2 and note.exists() is not ours
    assert reg.gone == ([('HKCU', app.UNINSTALL)] if ours else [])
    reg.where = None
    assert a.remove()['state'] == 'none'                # nothing there any more: nothing to say


@pytest.mark.skipif(os.name != 'nt', reason='the package is for Windows')
def test_windows_says_where_the_icons_lie():
    desktop, menu = app.icon_places()
    assert desktop.name == menu.name == 'Shramko FPV AR.lnk' and desktop.parent.is_dir() and menu.parent.is_dir()


def test_the_program_gets_nothing_of_our_python():
    env = app.child_env({'FPVAR_DATA': Path('d'), 'SHRAMKO_ADB': None},
                        {'PYTHONPATH': 'x', 'PYTHONHOME': 'x', '_PYI_ARCHIVE_FILE': 'x', '_MEIPASS2': 'x', 'PATH': 'p',
                         'SHRAMKO_AR_PACKAGE': 'x', 'USERNAME': 'u'})
    assert env == {'PATH': 'p', 'USERNAME': 'u', 'FPVAR_DATA': 'd', 'PYTHONNOUSERSITE': '1', 'PYINSTALLER_RESET_ENVIRONMENT': '1'}


@pytest.mark.skipif(os.name != 'nt', reason='the package is for Windows')
def test_the_program_lives_on_when_what_started_it_has_ended(tmp_path):
    """Two real processes: a Python that starts the "program" through spawn() and ends at once, and the program itself."""
    out = tmp_path / 'out.txt'
    child = 'import time,pathlib; time.sleep(1.5); pathlib.Path(%r).write_text("alive")' % str(out)
    code = ('import sys, os; from gui import argates_app as a; '
            'a.spawn([sys.executable, "-c", %r], dict(os.environ), %r, open(%r, "wb"))' % (child, str(tmp_path), str(tmp_path / 'log')))
    import sys
    r = subprocess.run([sys.executable, '-X', 'utf8', '-c', code], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert not out.exists()
    until(lambda: out.exists() and out.read_text() == 'alive', 20)


# ---- the release, the window -------------------------------------------------------------------------------------------------

def test_the_fixed_package_is_ours_on_github():
    r = app.RELEASE
    p = urllib.parse.urlsplit(r['url'])
    assert app.address_ok(r['url']) and app.key(r['version']) and set(r) == {'version', 'url', 'size', 'unpacked', 'sha256'}
    assert p.path == ('/AndriiShramko/shramko-analog-fpv-link/releases/download/ar-gates-v%s/Shramko-FPV-AR-%s-win64.zip'
                      % (r['version'], r['version']))
    assert re.fullmatch(r'[0-9a-f]{64}', r['sha256'])
    assert app.is_test(r) or (r['size'] > 10**6 and r['unpacked'] > r['size'])


def test_the_page_presses_through_the_api(make, tmp_path, hub):
    data = package()
    a = make(release(data, hub(data).url))
    api = argates.ArGatesApi(None, None, base=tmp_path, app=a)
    assert api.app('ru') == dict(a.snapshot(), ok=True) and a._lang == 'ru'
    assert api.app_install('ru')['ok']
    done(a)
    assert api.app_open('xx"')['state'] == 'running' and a.popen.calls[-1][1]['env']['FPVAR_LANG'] == 'en'
    assert api.app_stop()['ok'] and api.app_remove()['code'] == 'open_now'
    assert argates.ArGatesApi(None, None, base=tmp_path)._made is None                 # nothing is read before the page asks


# ---- scripts/argates_package.py and the build ------------------------------------------------------------------------------------

def maker():
    import importlib.util
    spec = importlib.util.spec_from_file_location('argates_package', ROOT / 'scripts' / 'argates_package.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_the_block_of_a_release_is_written_from_the_zip_itself(tmp_path, capsys):
    m, data = maker(), package()
    z = tmp_path / ('Shramko-FPV-AR-%s-win64.zip' % VERSION)
    z.write_bytes(data)
    r = m.look(z)
    assert r['sha256'] == hashlib.sha256(data).hexdigest() and r['size'] == len(data) and r['files'] == 3
    file = tmp_path / 'argates_app.py'
    file.write_bytes((ROOT / 'gui' / 'argates_app.py').read_bytes())
    m.write(r, file)
    space = {'TEST_SHA': app.TEST_SHA}
    exec(re.search(r'^RELEASE = \{.*?^\}', file.read_text(encoding='utf-8'), re.M | re.S)[0], space)
    assert space['RELEASE'] == {k: r[k] for k in ('version', 'url', 'size', 'unpacked', 'sha256')} and app.address_ok(r['url'])
    assert r['url'].endswith('/ar-gates-v%s/%s' % (VERSION, z.name)) and not app.is_test(space['RELEASE'])
    assert "'sha256': TEST_SHA," not in file.read_text(encoding='utf-8')
    assert m.main([str(z)]) == 0 and r['sha256'] in capsys.readouterr().out


@pytest.mark.parametrize('name, kw', [
    ('Shramko-FPV-AR-9.9.9-win64.zip', {}), (None, {'more': ['ShramkoFpvAr/../../evil.txt']}), (None, {'more': ['other/x']}),
    (None, {'start': ['python/other.exe']}), (None, {'start': ['../x.exe']}), (None, {'more': ['ShramkoFpvAr/' + 'd' * 95 + '/' + 'f' * 95]})])
def test_a_zip_people_could_not_install_is_no_release(tmp_path, capsys, name, kw):
    z = tmp_path / (name or 'Shramko-FPV-AR-%s-win64.zip' % VERSION)
    z.write_bytes(package(**kw))
    assert maker().main([str(z)]) == 1 and 'REFUSED' in capsys.readouterr().err


@pytest.mark.parametrize('over', [0, 1])
def test_the_longest_path_is_the_one_on_the_way_out(tmp_path, capsys, over):
    """Remove and an update call the folder `<version>.old.part` first: 259 signs fit there too, 260 do not."""
    top = len('C:/Users/' + 'n' * 20 + '/AppData/Local/ShramkoFpvAr/app/%s.old.part/' % VERSION)
    file = 'd' * 90 + '/' + 'f' * (259 - top - 91 + over)
    z = tmp_path / ('Shramko-FPV-AR-%s-win64.zip' % VERSION)
    z.write_bytes(package(more=['ShramkoFpvAr/' + file]))
    assert maker().main([str(z)]) == over
    said = capsys.readouterr()
    assert ('a path of 260 signs' in said.err) if over else ('the longest path 259 signs' in said.out)


def test_no_installer_is_built_with_the_mark():
    """The spec's own lines, run with the file as it is now and with a fixed package."""
    spec = (ROOT / 'packaging' / 'ShramkoGogglesLink-Setup.spec').read_text(encoding='utf-8')
    lines = re.search(r"^with open\(os\.path\.join\(ROOT, 'gui', 'argates_app\.py'\).*?nothing was built'\)\n", spec, re.M | re.S)[0]

    def build(text, env=()):
        fake = type('O', (), {'path': os.path, 'environ': dict(env)})
        exec(lines, {'os': fake, 're': re, 'ROOT': 'x', 'open': lambda *_a, **_k: io.StringIO(text)})
    marked = "RELEASE = {\n    'sha256': TEST_SHA,\n}\n"
    with pytest.raises(SystemExit):
        build(marked)
    build(marked, {'GGL_AR_TEST_BUILD': 'yes'})
    build(marked.replace('TEST_SHA', repr('a' * 64)))
    src = (ROOT / 'gui' / 'argates_app.py').read_text(encoding='utf-8')
    assert app.is_test(app.RELEASE) == ("    'sha256': TEST_SHA," in src)
