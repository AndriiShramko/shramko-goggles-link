"""The AR program on this PC (1.10.5, owner 02.01.2027: "press the button, it installs itself, it opens"): Shramko FPV AR,
fetched, checked, unpacked, opened and removed by the window's AR gates card and screen (gui/argates.py).

One package, one address: RELEASE below names the version, its zip on the GitHub release, its size and its SHA-256. The
steps, each with its own state in snapshot():
- fetching: https only, from that address; a redirect is followed only to GitHub's own hosts (address_ok). The bytes go to
  `downloads/<sha256>.part` and stay there after Stop or a broken line: the next press goes on from them (HTTP Range);
- checking: size and SHA-256 of the whole file, then every member of the zip (gui/analog_channel.check_zip, the same rules
  as the analog package: no absolute names, no `..`, no links, limits on size and count). Another file is deleted;
- unpacking: into `app/<version>.part`, renamed to `app/<version>` at the very end, so a half unpacked folder never runs;
- ready, running: open() starts the newest whole version by its own package.json, apart from this window: closing the
  window leaves it running, and closing it leaves the window running. A second open() brings its window to the front (the
  program does that itself).
The disk is looked at before the download and again before the unpacking.

Everything lies in `%LOCALAPPDATA%\\ShramkoFpvAr\\`: downloads/, app/<version>/, data/ (the person's rooms and tracks: never
touched here, also not by remove()), start.log and run.json (which process the window started). On its first start the
program makes icons and a line in Settings > Apps; remove() takes them away with it (_remove_icons).

`SHRAMKO_AR_PACKAGE=<path of a zip>`: that file in place of the download; its size and SHA-256 are checked just the same.
Only while RELEASE still holds the mark TEST_SHA (no released package yet) a file given this way is taken as it is, and
the snapshot says `test`. packaging/ShramkoGogglesLink-Setup.spec builds nothing with that mark.

No adb, no USB and no goggles here; who has the goggles: gui/argates_goggles.py.
"""
import ctypes
import errno
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
import zlib
from pathlib import Path

from gui import analog_channel as ch
from gui import analog_runner as ar
from gui.i18n import tr

# The package of this version of Goggles Link. scripts/argates_package.py <zip> writes this block from the released file.
TEST_SHA = '0' * 64                     # the mark "no released package yet"
RELEASE = {
    'version': '0.2.1-alpha',
    'url': 'https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/download/ar-gates-v0.2.1-alpha/'
           'Shramko-FPV-AR-0.2.1-alpha-win64.zip',
    'size': 160268398,
    'unpacked': 384555170,
    'sha256': '4be33bdf0fb44f8497a5fc632d80f9d5a2bba1ceb12204faac074ec96904dbbc',
}
NAME = 'shramko-fpv-ar'                 # package.json `name`
FOLDER = 'ShramkoFpvAr'                 # the zip's one folder, and the folder in %LOCALAPPDATA%
PACKAGE_ENV = 'SHRAMKO_AR_PACKAGE'
MAX_MEMBERS = 30000                     # a whole Python with its libraries
MARGIN = 300 * 10**6                    # free space that stays on the disk after everything is there
TIMEOUT_S = 30
TRIES = 4                               # broken lines in a row without one new byte; then the person is told
START_S = 20                            # ended sooner than this with an error: "did not start"
CHUNK = 1 << 18
VERSION = re.compile(r'(\d{1,4})\.(\d{1,4})\.(\d{1,4})(?:-(alpha|beta|rc)(?:\.?(\d{1,4}))?)?\Z')
DETACHED = ar.SPAWN_FLAGS
BUSY = ('fetching', 'checking', 'unpacking')
# what the program makes outside its folder (its install/first_start.py: NAME, KEY, places())
ICON = 'Shramko FPV AR.lnk'
ICON_FOLDERS = ('{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}', '{A77F5D77-2E2B-44C3-A6A2-ABA601054A51}')      # desktop, Start menu
UNINSTALL = r'Software\Microsoft\Windows\CurrentVersion\Uninstall\ShramkoFpvAr'

TEXTS = {
    'network': 'The line to GitHub broke off. Press the button again: it goes on from where it stopped.',
    'github': 'GitHub does not give the file at the moment ({error}). Press the button again in a few minutes.',
    'other_file': 'The file that came is not the one we made. It was deleted and not started. Press the button again to '
                  'fetch it anew.',
    'disk': '{need} GB of free space are needed on disk {disk}, {free} GB are free. Make some room and press the button '
            'again.',
    'unpack': 'The program could not be put on the disk ({error}). Press the button again.',
    'start': 'Shramko FPV AR did not start. Press Open again. Its last words: {error}',
    'not_there': 'The program is not on this PC yet. Press Install and open.',
    'open_now': 'Shramko FPV AR is open. Close its window first.',
    'held': 'Some files of the program are still in use, so they are still on your PC ({error}). Wait a minute and press Remove '
            'the program again. If that does not help, restart your PC first.',
}
OTHER_FILE = ('size', 'sha256', 'zip', 'member', 'entry')


# each key written out: tests/test_gui_i18n.py reads them here
_SAY = {
    'network': lambda lang, v: tr('py.argates.app_network', TEXTS['network'], lang=lang, **v),
    'github': lambda lang, v: tr('py.argates.app_github', TEXTS['github'], lang=lang, **v),
    'other_file': lambda lang, v: tr('py.argates.app_other_file', TEXTS['other_file'], lang=lang, **v),
    'disk': lambda lang, v: tr('py.argates.app_disk', TEXTS['disk'], lang=lang, **v),
    'unpack': lambda lang, v: tr('py.argates.app_unpack', TEXTS['unpack'], lang=lang, **v),
    'start': lambda lang, v: tr('py.argates.app_start', TEXTS['start'], lang=lang, **v),
    'not_there': lambda lang, v: tr('py.argates.app_not_there', TEXTS['not_there'], lang=lang, **v),
    'open_now': lambda lang, v: tr('py.argates.app_open_now', TEXTS['open_now'], lang=lang, **v),
    'held': lambda lang, v: tr('py.argates.app_held', TEXTS['held'], lang=lang, **v),
}


def text(code, lang=None, **values):
    return _SAY[code](lang, values)


def is_test(release):
    return release['sha256'] == TEST_SHA


def address_ok(url):
    """https, and GitHub itself or its file hosts (a release's zip comes from *.githubusercontent.com)."""
    try:
        p = urllib.parse.urlsplit(url)
        host = (p.hostname or '').lower()
        return (p.scheme == 'https' and p.port in (None, 443) and not p.username and not p.password
                and (host == 'github.com' or host.endswith('.githubusercontent.com')))
    except ValueError:
        return False


class _Redirects(urllib.request.HTTPRedirectHandler):
    def __init__(self, allowed):
        self._allowed = allowed

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not self._allowed(newurl):
            raise ch.PackageError('url', 'sent on to another place')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def key(version):
    """A version as something to compare: 0.2.0-alpha < 0.2.0-alpha.2 < 0.2.0-beta < 0.2.0. None: not a version."""
    m = VERSION.match(version) if isinstance(version, str) else None
    if not m:
        return None
    return (int(m[1]), int(m[2]), int(m[3]), {'alpha': 0, 'beta': 1, 'rc': 2, None: 3}[m[4]], int(m[5] or 0))


def default_base():
    return Path(os.environ.get('LOCALAPPDATA') or Path.home()) / FOLDER


def start_of(folder):
    """The command of a whole version folder, from its package.json: [program inside it, words...]; None when this is not
    a whole program of ours."""
    try:
        doc = json.loads((folder / 'package.json').read_text(encoding='utf-8'))
        words = doc['start']
        if doc['name'] != NAME or doc['version'] != folder.name or ch._is_link(folder):
            return None
        if not words or not all(isinstance(w, str) and w and '\0' not in w for w in words) or ch.member_problem(words[0]):
            return None
        exe = folder.joinpath(*words[0].split('/'))
        return [str(exe), *words[1:]] if exe.is_file() else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def child_env(more, base=None):
    """The program's own surroundings: no Python or PyInstaller settings of ours, no folder of this exe on PATH."""
    env = {k: v for k, v in (os.environ if base is None else base).items()
           if k.upper() not in ar._DROP_ENV and not k.upper().startswith('_PYI_')}
    ours = getattr(sys, '_MEIPASS', None)
    if ours:
        mine = os.path.normcase(ours)
        for k in [k for k in env if k.upper() == 'PATH']:
            env[k] = os.pathsep.join(p for p in env[k].split(os.pathsep) if not os.path.normcase(p).startswith(mine))
    env.pop(PACKAGE_ENV, None)
    env.update({'PYTHONNOUSERSITE': '1', 'PYINSTALLER_RESET_ENVIRONMENT': '1'})
    env.update({k: str(v) for k, v in more.items() if v})
    return env


def spawn(argv, env, cwd, log, popen=subprocess.Popen):
    """The program apart from this window: no console, a group of its own, out of this window's job when that is allowed. A
    onefile exe points Windows at its temp folder for DLLs and every child takes that over, so it is off meanwhile."""
    kw = dict(stdin=subprocess.DEVNULL, stdout=log, stderr=log, cwd=str(cwd), env=env, close_fds=True)
    if os.name != 'nt':
        return popen(argv, start_new_session=True, **kw)
    ours = getattr(sys, '_MEIPASS', None)
    if ours:
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    try:
        try:
            return popen(argv, creationflags=DETACHED, **kw)
        except OSError as e:
            if getattr(e, 'winerror', None) != 5:
                raise
            return popen(argv, creationflags=DETACHED & ~ar.CREATE_BREAKAWAY_FROM_JOB, **kw)
    finally:
        if ours:
            ctypes.windll.kernel32.SetDllDirectoryW(ctypes.c_wchar_p(ours))


def our_adb():
    """A copy of this program's adb for the AR program (`SHRAMKO_ADB`): the bundled one goes with this window's temp folder.
    Runs `adb version` only, which starts no server and asks no device."""
    import shramko_goggles_link  # noqa: F401 - puts orchestrator/ on sys.path
    from gui import analog
    path = analog._default_adb_path()
    return ar.adb_copy(path, analog._default_adb_version(path)) if path else None


def icon_places():
    """Where the program puts its icon: the desktop and the Start menu of this person, where Windows has them now."""
    out = []
    for what in ICON_FOLDERS if os.name == 'nt' else ():
        guid, path = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(what).bytes_le), ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(path)) == 0:
            out.append(Path(path.value) / ICON)
        ctypes.windll.ole32.CoTaskMemFree(path)
    return out


def registry():
    """winreg; None on another system."""
    if os.name != 'nt':
        return None
    import winreg
    return winreg


class ArApp:
    """What the card and the screen show and press. Every part that touches the PC can be given by a test: `base` (the
    folder), `release`, `allowed(url)`, `disk_free(path)`, `popen`, `start_time(pid)`, `adb()` -> path or None."""

    def __init__(self, emit=None, *, base=None, release=None, allowed=address_ok, disk_free=None, popen=subprocess.Popen,
                 start_time=ar.process_start_time, adb=None, offered=None, sleep=time.sleep, every_s=0.25, on_open=None):
        self.base = Path(base) if base is not None else default_base()
        self.release = dict(release or RELEASE)
        self._emit, self._allowed, self._popen, self._start_time = emit, allowed, popen, start_time
        self._free = disk_free or (lambda p: shutil.disk_usage(p).free)
        self._adb, self._sleep, self._every_s, self._on_open = adb, sleep, every_s, on_open
        self.offered = (os.name == 'nt') if offered is None else offered
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._state, self._done, self._fault, self._lang = None, 0, None, 'en'      # _state: a busy state or None
        self._said = 0.0
        self.thread = None                       # the install under way (tests join it)
        self._pid = None                         # (pid, create_time) of the program the window started
        self._watch_old()

    # -- what is there --------------------------------------------------------------------------------------------------
    @property
    def _downloads(self):
        return self.base / 'downloads'

    def _part(self):
        return self._downloads / (self.release['sha256'] + '.part')

    def versions(self):
        """The whole versions on this PC, newest first: [(version, folder)]."""
        found = []
        try:
            names = os.listdir(self.base / 'app')
        except OSError:
            names = []
        for name in names:
            if key(name) and start_of(self.base / 'app' / name):
                found.append((name, self.base / 'app' / name))
        return sorted(found, key=lambda v: key(v[0]), reverse=True)

    @staticmethod
    def _given():
        """The zip named by SHRAMKO_AR_PACKAGE, or None."""
        given = os.environ.get(PACKAGE_ENV)
        return Path(given) if given else None

    def _size(self):
        given = self._given()
        if given is not None and is_test(self.release):
            try:
                return given.stat().st_size
            except OSError:
                return 0
        return self.release['size']

    def running(self):
        """True while the program the window started (this window or the one before it) is there."""
        p = self._pid
        return p is not None and self._start_time(p[0]) == p[1]

    def _in_use(self):
        """True while the program is open or flies, whoever started it: this window, or its own icon. The program notes its
        process in data/ar/home.json; a process younger than that note is another one with the same number."""
        from gui import argates_goggles
        if self.running() or argates_goggles.flying(self.base):
            return True
        note = self.base / 'data' / 'ar' / 'home.json'
        try:
            born = self._start_time(json.loads(note.read_text(encoding='utf-8'))['pid'])
            return born is not None and born / 1e7 - 11644473600 < note.stat().st_mtime + 2         # 100 ns since 1601
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def _leftovers(self):
        """What an unpacking or a removal that was cut short left in app/: `<version>.part`, `<version>.old.part`."""
        try:
            names = os.listdir(self.base / 'app')
        except OSError:
            return []
        return [self.base / 'app' / n for n in names if n.endswith('.part') and _our_folder(self.base / 'app' / n)]

    def _sweep(self):
        """The leftovers go when the page looks the next time; what is still held waits for the look after that."""
        left = self._leftovers() if self._state is None else []
        if not left or self._in_use():
            return
        for p in left:
            try:
                _wipe(p)
            except OSError:
                pass
        if self._fault and self._fault[0] == 'held' and not self._leftovers():
            self._fault = None

    def snapshot(self, lang=None):
        """What the page draws. `state`: none, fetching, checking, unpacking, ready, running, failed (with `text`). `lang` is
        given when the page looks by itself."""
        with self._lock:
            if lang:
                self._lang = lang
                self._sweep()
            have = self.versions()
            installed = have[0][0] if have else None
            newer = installed is not None and key(self.release['version']) > key(installed)
            size = self._size()
            done = self._done
            if self._state is None:
                try:
                    done = 0 if is_test(self.release) else min(self._part().stat().st_size, size)
                except OSError:
                    done = 0
            state = self._state or ('failed' if self._fault else 'running' if self.running() else
                                    'ready' if installed else 'none')
            out = {'offered': bool(self.offered), 'state': state, 'version': self.release['version'],
                   'installed': installed, 'newer': newer, 'open': self.running(), 'size_mb': round(size / 1e6),
                   'left': self._state is None and bool(self._leftovers()),         # a removal to finish: its button stays
                   'done_mb': round(done / 1e6), 'percent': int(100 * done / size) if size else 0, 'test': is_test(self.release)}
            if self._fault and self._state is None:
                code, values = self._fault
                out.update(code=code, text=text(code, self._lang, **values))
            return out

    def _tell(self, often=False):
        """One event for the page; `often`: a step of the progress, at most one in every_s."""
        now = time.monotonic()
        if often and now - self._said < self._every_s:
            return
        self._said = now
        if self._emit is not None:
            try:
                self._emit('argates', self.snapshot())
            except Exception:  # noqa: BLE001 - a page that is gone never stops the install
                pass

    def _set(self, state=None, fault=None, done=None):
        with self._lock:
            self._state, self._fault = state, fault
            if done is not None:
                self._done = done
        self._tell()

    # -- install --------------------------------------------------------------------------------------------------------
    def install(self, lang=None, then_open=True):
        """Fetch what is missing, check, unpack and open. Returns at once; the steps come as `argates` events."""
        with self._lock:
            if lang:
                self._lang = lang
            if self._state is None:
                self._stop.clear()
                self._state, self._fault, self._done = 'fetching', None, 0
                self.thread = threading.Thread(target=self._work, args=(then_open,), name='ggl-ar-install', daemon=True)
                self.thread.start()
        self._tell()
        return self.snapshot()

    def stop(self):
        """Stop: what was fetched stays, the next press goes on from it."""
        self._stop.set()
        return self.snapshot()

    def _cancel(self):
        if self._stop.is_set():
            raise ch.PackageError('cancelled')

    def _work(self, then_open):
        fault = None
        try:
            zip_path, size = self._zip_here()
            self._unpack(zip_path, size)
            self._clean_downloads()
        except ch.PackageError as e:
            fault = None if e.why == 'cancelled' else self._fault_of(e)
            if e.why in OTHER_FILE:             # another file, or one that may not be unpacked: deleted, never started
                shutil.rmtree(self._downloads, ignore_errors=True)
        except OSError as e:
            fault = ('unpack', {'error': _short(e)})
        except Exception as e:  # noqa: BLE001 - never a button that hangs
            fault = ('unpack', {'error': _short(e)})
        whole = fault is None and not self._stop.is_set()
        self._set(None, fault, 0)
        if whole and then_open:
            self.open()

    @staticmethod
    def _fault_of(e):
        if e.why in OTHER_FILE:
            return 'other_file', {}
        if e.why in ('disk', 'github', 'unpack'):
            return e.why, getattr(e, 'values', None) or {'error': str(e)}
        return 'network', {}

    def _need(self, more):
        """PackageError('disk') unless `more` bytes and the margin are free."""
        self.base.mkdir(parents=True, exist_ok=True)
        free = self._free(str(self.base))
        if free < more + MARGIN:
            e = ch.PackageError('disk')
            e.values = {'need': '%.1f' % ((more + MARGIN) / 1e9), 'free': '%.1f' % (free / 1e9),
                        'disk': os.path.splitdrive(str(self.base))[0] or str(self.base)}
            raise e

    def _zip_here(self):
        """(path, size) of the checked zip: the given file, or the download."""
        given, r = self._given(), self.release
        if given is not None:
            self._set('checking')
            try:
                size = given.stat().st_size
            except OSError as e:
                raise ch.PackageError('entry', str(e)) from None
            if is_test(r):
                print('TEST BUILD: %s is taken as it is, no SHA-256 to compare with' % given, file=sys.stderr)
            else:
                self._check(given, size)
            return given, size
        if is_test(r):
            e = ch.PackageError('github', 'no released package in this build')
            e.values = {'error': 'test build'}
            raise e
        part = self._part()
        part.parent.mkdir(parents=True, exist_ok=True)
        try:
            have = part.stat().st_size
        except OSError:
            have = 0
        if have > r['size']:
            ch._remove(part)
            have = 0
        self._need(r['size'] - have + r['unpacked'])
        self._fetch(part)
        self._check(part, r['size'])
        return part, r['size']

    def _check(self, path, size):
        self._set('checking', done=size)
        r, h = self.release, ch.hashlib.sha256()
        if path.stat().st_size != r['size']:
            raise ch.PackageError('size')
        with open(path, 'rb') as f:
            for chunk in iter(lambda: f.read(1 << 20), b''):
                self._cancel()
                h.update(chunk)
        if h.hexdigest() != r['sha256']:
            raise ch.PackageError('sha256')

    def _fetch(self, part):
        """Every missing byte of RELEASE into `part`. A broken line is taken up again by itself, TRIES times in a row
        without a new byte at most."""
        size, tries = self.release['size'], 0
        while True:
            self._cancel()
            have = part.stat().st_size if part.exists() else 0
            self._done = have
            self._tell(often=have > 0)
            if have >= size:
                return
            try:
                self._fetch_from(part, have, size)
            except ch.PackageError:
                raise
            except urllib.error.HTTPError as e:
                with e:
                    if e.code == 416:                       # what lies there does not fit: from the beginning
                        ch._remove(part)
                    elif e.code < 500 and e.code not in (408, 429):
                        x = ch.PackageError('github')
                        x.values = {'error': e.code}
                        raise x from None
            except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError):
                pass
            now = part.stat().st_size if part.exists() else 0
            tries = 0 if now > have else tries + 1
            if now < size:
                if tries >= TRIES:
                    raise ch.PackageError('network')
                for _ in range(4 * 2 ** tries):             # 1, 2, 4, 8 s
                    self._cancel()
                    self._sleep(0.25)

    def _fetch_from(self, part, have, size):
        url = self.release['url']
        if not self._allowed(url):
            raise ch.PackageError('url')
        head = {'User-Agent': 'ShramkoGogglesLink', 'Accept-Encoding': 'identity'}
        if have:
            head['Range'] = 'bytes=%d-' % have
        opener = urllib.request.build_opener(_Redirects(self._allowed))
        with opener.open(urllib.request.Request(url, headers=head), timeout=TIMEOUT_S) as r:
            kept, begin = have, b''
            if have and not (r.status == 206 and re.match(r'bytes %d-\d+/%d\Z' % (have, size), r.headers.get('Content-Range') or '')):
                if r.status == 206:                         # another part than the one asked for: from the beginning
                    ch._remove(part)
                    return
                have = 0                                    # the server sends the whole file
            said = r.headers.get('Content-Length')
            fits = not (said and said.isdigit() and int(said) != size - have)
            if kept and not have:                           # a page of a proxy, say: what had come stays, _fetch asks again
                begin = r.read(2) if fits else b''
                if begin != b'PK':
                    return
            if not fits:
                raise ch.PackageError('size')
            with open(part, 'ab' if have else 'wb') as out:
                have += out.write(begin)
                while have < size:
                    self._cancel()
                    chunk = r.read1(CHUNK)
                    if not chunk:
                        return                              # cut short: _fetch goes on from here
                    have += len(chunk)
                    if have > size:
                        raise ch.PackageError('size')
                    out.write(chunk)
                    self._done = have
                    self._tell(often=True)

    def _unpack(self, zip_path, size):
        self._set('unpacking', done=0)
        members = ch.check_zip(zip_path, size, FOLDER + '/package.json', max_members=MAX_MEMBERS)
        if any(rel.split('/')[0] != FOLDER for _i, rel, _d in members):
            raise ch.PackageError('member', 'more than one folder')
        total = sum(i.file_size for i, _rel, _d in members)
        self._need(total)
        with zipfile.ZipFile(zip_path) as z:
            try:
                version = json.loads(z.read(FOLDER + '/package.json').decode('utf-8'))['version']
            except (ValueError, KeyError, TypeError):
                version = None
            if key(version) is None or (version != self.release['version'] and not is_test(self.release)):
                raise ch.PackageError('entry', 'version')
            target = self.base / 'app' / version
            part = target.with_name(version + '.part')
            ch._remove(part)
            part.mkdir(parents=True)
            try:
                done = 0
                for info, rel, is_dir in members:
                    self._cancel()
                    dest = part.joinpath(*rel.split('/')[1:])
                    if is_dir:
                        dest.mkdir(parents=True, exist_ok=True)
                        continue
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(info) as src, open(dest, 'xb') as out:
                        for chunk in iter(lambda src=src: src.read(1 << 20), b''):
                            out.write(chunk)
                            done += len(chunk)
                            self._cancel()
                            self._done = int(size * done / total) if total else 0
                            self._tell(often=True)
                if target.exists():                         # not whole, or it would have been started
                    _move(target, target.with_name(version + '.old.part'), self._sleep)
                    ch._remove(target.with_name(version + '.old.part'))
                _move(part, target, self._sleep)
            except (zipfile.BadZipFile, zlib.error, EOFError) as e:
                raise ch.PackageError('zip', _short(e)) from None
            finally:
                if part.exists():
                    shutil.rmtree(part, ignore_errors=True)
        if start_of(target) is None:
            ch._remove(target)
            raise ch.PackageError('entry', 'start')

    def _clean_downloads(self):
        shutil.rmtree(self._downloads, ignore_errors=True)

    # -- open and remove --------------------------------------------------------------------------------------------------
    def open(self, lang=None):
        """Start the newest whole version, or bring the open one to the front (the program does that itself)."""
        if lang:
            self._lang = lang
        have = self.versions()
        if not have:
            self._set(None, ('not_there', {}))
            return self.snapshot()
        folder = have[0][1]
        argv, was = start_of(folder), self.running()
        adb = None
        if self._adb is not None:
            try:
                adb = self._adb()
            except (Exception, SystemExit):  # noqa: BLE001 - find_adb ends so; the program has an adb of its own
                adb = None
        if self._on_open is not None:
            self._on_open()
        env = child_env({'FPVAR_DATA': self.base / 'data', 'SHRAMKO_ADB': adb, 'FPVAR_FROM': 'goggles-link',
                         'FPVAR_LANG': self._lang})
        try:
            (self.base / 'data').mkdir(parents=True, exist_ok=True)
            with open(self.base / 'start.log', 'ab' if was else 'wb') as log:
                proc = spawn(argv, env, folder, log, self._popen)
        except OSError as e:
            self._set(None, ('start', {'error': _short(e)}))
            return self.snapshot()
        if was:                                 # the second one only calls the first to the front and ends
            threading.Thread(target=proc.wait, name='ggl-ar-front', daemon=True).start()
            self._set()
            return self.snapshot()
        self._pid = (proc.pid, self._start_time(proc.pid))
        self._note()
        threading.Thread(target=self._watch, args=(proc, time.monotonic()), name='ggl-ar-run', daemon=True).start()
        self._set()
        return self.snapshot()

    def _note(self):
        try:
            ar._write_atomic(self.base / 'run.json', json.dumps({'pid': self._pid[0], 'create_time': self._pid[1]}))
        except OSError:
            pass

    def _watch_old(self):
        """The program a window before this one started is still there: known by its number and its time of start."""
        try:
            rec = json.loads((self.base / 'run.json').read_text(encoding='utf-8'))
            self._pid = (int(rec['pid']), rec['create_time'])
        except (OSError, ValueError, KeyError, TypeError):
            return
        if self._pid[1] is None or not self.running():
            self._pid = None
            return

        def wait():
            while self.running():
                time.sleep(1.5)
            self._pid = None
            self._set(self._state)
        threading.Thread(target=wait, name='ggl-ar-run', daemon=True).start()

    def _watch(self, proc, begun):
        rc = proc.wait()
        self._pid = None
        if rc and time.monotonic() - begun < START_S:
            self._set(self._state, ('start', {'error': self._last_words() or 'code %d' % rc}))
        else:
            self._set(self._state)              # a sentence like "it is open, close it first" goes with it

    def _last_words(self):
        try:
            lines = (self.base / 'start.log').read_bytes()[-4000:].decode('utf-8', 'replace').split('\n')
        except OSError:
            return ''
        return next((x.strip()[:200] for x in reversed(lines) if x.strip()), '')

    def remove(self):
        """The program goes with its icons, the person's rooms and tracks (data/) stay, and so does whatever in app/ is not
        ours (_our_folder). Never under an open program. What is held for longer than some seconds is said, and the button
        stays to press it again. -> snapshot."""
        with self._lock:
            if self._state is not None:
                return self.snapshot()
            if self._in_use():
                self._set(None, ('open_now', {}))
                return self.snapshot()
            fault = None
            self._remove_icons()                            # first: they lead into what goes now
            try:
                app = self.base / 'app'
                for name in os.listdir(app) if app.is_dir() else []:
                    p = app / name
                    if not _our_folder(p):
                        continue
                    if not name.endswith('.part'):          # first out of sight: a half removed one never starts
                        _move(p, app / (name + '.old.part'), self._sleep)
                        p = app / (name + '.old.part')
                    _again(lambda p=p: _wipe(p), self._sleep)
                self._clean_downloads()
                (self.base / 'run.json').unlink(missing_ok=True)
            except OSError as e:
                fault = ('held', {'error': _short(e)})
        self._set(None, fault)
        return self.snapshot()

    def _remove_icons(self):
        """What the program made on its first start: the icons, its line in Settings > Apps, and its note of them (with the
        note there, the program installed again would make none). Only what leads into our app/: another copy of the program
        on this PC keeps its own."""
        app = self.base / 'app'
        ours = {str(p).lower() + os.sep for p in (app, app.resolve())}

        def here(said):
            return any(o in said.lower() for o in ours)
        for icon in icon_places():
            try:
                raw = icon.read_bytes()                     # a .lnk holds its words as UTF-16, at an even or an odd place
                if here(raw.decode('utf-16-le', 'ignore')) or here(raw[1:].decode('utf-16-le', 'ignore')):
                    icon.unlink()
            except OSError:
                pass
        reg = registry()
        if reg is not None:
            try:
                with reg.OpenKey(reg.HKEY_CURRENT_USER, UNINSTALL) as k:
                    where = str(reg.QueryValueEx(k, 'InstallLocation')[0])
                if here(where + os.sep):
                    reg.DeleteKey(reg.HKEY_CURRENT_USER, UNINSTALL)
            except OSError:
                pass
        note = self.base / 'data' / 'ar' / 'icons.json'
        try:
            if here(json.loads(note.read_text(encoding='utf-8'))['package'] + os.sep):
                note.unlink()
        except (OSError, ValueError, KeyError, TypeError):
            pass


def _our_folder(p):
    """Is `p` in app/ a folder that this program made: `<version>`, or what was cut short, `<version>.part` and
    `<version>.old.part`? A link (a junction too) and every other name are somebody else's: nothing here deletes them."""
    name = p.name[:-5].removesuffix('.old') if p.name.endswith('.part') else p.name
    return key(name) is not None and not ch._is_link(p) and p.is_dir()


def _short(e):
    return str(getattr(e, 'strerror', None) or e or type(e).__name__)[:120]


def _again(do, sleep):
    """do(), and again while a virus scanner or a program that is just ending still holds a file (up to 10 s)."""
    for attempt in range(40):
        try:
            return do()
        except OSError as e:
            if attempt == 39 or not (isinstance(e, PermissionError) or e.errno == errno.ENOTEMPTY):
                raise
            sleep(0.25)


def _move(src, dst, sleep):
    """A rename that waits for whoever still holds a file."""
    def go():
        ch._remove(dst)
        os.replace(src, dst)
    _again(go, sleep)


def _wipe(p):
    """Deletes file or folder `p`, never through a link. Of a folder everything goes that can; then the fault of the rest."""
    if os.path.isdir(p) and not ch._is_link(p):
        shutil.rmtree(p, ignore_errors=True)
    ch._remove(p)
