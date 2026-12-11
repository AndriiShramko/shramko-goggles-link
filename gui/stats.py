"""Anonymous version statistics, opt-in (lane 169-stats, owner 11.12.2026: "see who updated, from which version to
which"). AGGREGATE only, OFF by default.

The switch is on the About screen (home.get_settings / home.set_settings {'stats': bool}) and is kept in the window
block of the program's settings file as `stats`, next to the language. Only while it is on, the same block keeps
`last_version` and `first_version` (the version of the first start that recorded one).

At window start (gui/host.py main -> `begin(argv)`), ONLY when the switch is on: one POST of at most 1024 bytes of
JSON to the site's /api/version (its `parse_version_ping` whitelist): `update` with `previous` and `first` when the
recorded last version differs from this one, else `startup`; plus `platform` and the window language `lang`. Only the
keys in KEYS: no identifier, no machine name, no time. A daemon thread, timeout 4 s, no retry; every error is
swallowed and logged as one line; the window never waits for it. `--no-update-check` / SHRAMKO_NO_UPDATE_CHECK=1:
nothing at all (no thread, no file read, no socket). Switch off: the thread reads the settings once and stops; no
write, no socket. Nothing here touches the goggles, adb or USB.
"""
import json
import os
import platform as _platform
import re
import sys
import threading
import urllib.request

from gui import i18n

URL = 'https://drony-bydgoszcz.flyreelstudio.eu/api/version'
KEYS = ('event', 'version', 'previous', 'first', 'platform', 'lang')   # the site's whitelist, in this order
MAX_BYTES = 1024                    # = the site's VERSION_PING_MAX
TIMEOUT_S = 4
FIELD_MAX = 40                      # = the site's APP_RELEASE_MAX: a longer version would be dropped there
THREAD_NAME = 'version-stats'       # tests/conftest.py joins it at the end of the test that started it
USER_AGENT = 'ShramkoGogglesLink'   # no version, no machine: the same for everyone
OFF_FLAG = '--no-update-check'      # = orchestrator/update_notice.py OFF_FLAG / OFF_ENV
OFF_ENV = 'SHRAMKO_NO_UPDATE_CHECK'
_LANG = re.compile(r'^[a-z]{2}(?:-[A-Za-z]{2})?$')       # the site's LANG_RE
_LANG_HEAD = re.compile(r'^([a-z]{2})(?:-|$)')


def _no_log(_line):
    return None


def _launcher():
    try:
        import shramko_goggles_link as sl
        return sl
    except Exception:  # noqa: BLE001
        return None


def switched_off(argv):
    """True when the user asked for no update check: then no version ping either."""
    return OFF_FLAG in list(argv or ()) or os.environ.get(OFF_ENV, '').strip() == '1'


def enabled(base=None):
    """The switch as saved: True only when the person switched it on (missing, broken or any other value = off)."""
    return i18n.read_settings(base).get('stats') is True


def save_enabled(on, base=None):
    """Store the switch in the window block; other keys stay. Returns the switch as now saved."""
    if not isinstance(on, bool):
        raise ValueError('stats must be true or false')

    def change(data):
        data['window'] = dict(data.get('window') or {}, stats=on)
    if not i18n._settings().update(change, i18n.settings_path(base)):
        raise OSError('the settings file could not be written')
    return enabled(base)


def platform_name(system=None, machine=None):
    """The site's platform words (its PLATFORM_RE: windows-x64, macos-arm64, macos-x86_64); '' = not sent."""
    system = sys.platform if system is None else system
    machine = str(_platform.machine() if machine is None else machine).lower()
    if system == 'win32' and machine in ('amd64', 'x86_64'):
        return 'windows-x64'
    if system == 'darwin':
        return {'arm64': 'macos-arm64', 'x86_64': 'macos-x86_64'}.get(machine, '')
    return ''


def lang_code(code):
    """The window language as the site's LANG_RE takes it: 'pl' and 'pt-BR' as they are, 'zh-Hans' -> 'zh'; else ''."""
    if not isinstance(code, str):
        return ''
    if _LANG.match(code):
        return code
    m = _LANG_HEAD.match(code)
    return m.group(1) if m else ''


def _short(v):
    return v if isinstance(v, str) and v.strip() and len(v) <= FIELD_MAX else ''


def plan(version, window):
    """(body, changes) for this start from the window block as it was. Pure: reads and writes nothing.
    `update` (with `previous` and `first`) when a different last version was recorded, else `startup`; `changes` =
    the window keys to store (empty when nothing changed). (None, {}) without a version number."""
    version = _short(version)
    if not version:
        return None, {}
    last = _short(window.get('last_version'))
    first = _short(window.get('first_version')) or last or version
    changes = {k: v for k, v in (('last_version', version), ('first_version', first)) if window.get(k) != v}
    if last and last != version:
        return {'event': 'update', 'version': version, 'previous': last, 'first': first}, changes
    return {'event': 'startup', 'version': version}, changes


def encode(body):
    """The bytes on the wire: only KEYS with a non-empty string, compact JSON; None when over MAX_BYTES."""
    clean = {k: body[k] for k in KEYS if isinstance(body.get(k), str) and body[k]}
    data = json.dumps(clean, separators=(',', ':'), ensure_ascii=True).encode('ascii')
    return data if len(data) <= MAX_BYTES else None


def run(version, lang=None, platform_word=None, base=None, opener=None, log=None):
    """The thread body. Switch off: returns None after one settings read. On: stores the versions first (a failed
    write sends nothing, so a start never counts one update twice), then one POST. Returns the body sent, or None.
    Never raises."""
    log = log or _no_log
    try:
        window = i18n.read_settings(base)
        if window.get('stats') is not True:
            return None
        body, changes = plan(version, window)
        if body is None:
            log('version stats: not sent (no version number)')
            return None
        word = platform_name() if platform_word is None else platform_word
        code = lang_code(i18n.current() if lang is None else lang)
        if word:
            body['platform'] = word
        if code:
            body['lang'] = code
        data = encode(body)
        if data is None:
            log('version stats: not sent (over %d bytes)' % MAX_BYTES)
            return None
        if changes:
            def change(d):
                d['window'] = dict(d.get('window') or {}, **changes)
            if not i18n._settings().update(change, i18n.settings_path(base)):
                log('version stats: not sent (the settings file could not be written)')
                return None
        req = urllib.request.Request(URL, data=data, method='POST',
                                     headers={'Content-Type': 'application/json', 'User-Agent': USER_AGENT})
        resp = (opener or urllib.request.urlopen)(req, timeout=TIMEOUT_S)
        try:
            status = getattr(resp, 'status', None)
        finally:
            close = getattr(resp, 'close', None)
            if callable(close):
                close()
        log('version stats: sent %s %s (HTTP %s)' % (body['event'], body['version'], status))
        return body
    except Exception as e:  # noqa: BLE001 - a ping problem is one log line, never an error of the window
        try:
            log('version stats: not sent (%s)' % type(e).__name__)
        except Exception:  # noqa: BLE001
            pass
        return None


def begin(argv, version=None, lang=None, platform_word=None, base=None, opener=None, log=None):
    """Once at window start: `run` in a daemon thread; returns the thread, or None when nothing was started
    (--no-update-check / SHRAMKO_NO_UPDATE_CHECK=1, or any problem). Never blocks, never raises."""
    sl = None
    try:
        if switched_off(argv):
            return None
        sl = _launcher()
        if version is None:
            version = str(getattr(sl, '__version__', '') or '')
        if log is None:
            log = getattr(sl, 'log_only', None) or _no_log
        th = threading.Thread(target=run, name=THREAD_NAME, daemon=True,
                              kwargs={'version': version, 'lang': lang, 'platform_word': platform_word,
                                      'base': base, 'opener': opener, 'log': log})
        th.start()
        return th
    except Exception as e:  # noqa: BLE001
        try:
            (log or getattr(sl, 'log_only', None) or _no_log)('version stats: window start failed: %s'
                                                             % type(e).__name__)
        except Exception:  # noqa: BLE001
            pass
        return None
