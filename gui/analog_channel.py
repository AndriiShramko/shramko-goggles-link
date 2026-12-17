"""The analog channel: the signed list of Shramko Analog FPV Link versions per goggles firmware (1.7.1 spec A0).

A new analog version reaches this program as a new signed `analog-channel.json` on the `channel` branch of the analog
repository, with no new Goggles Link release. This module fetches it (raw.githubusercontent.com, else jsDelivr),
checks it in the contract's order and keeps the last good copy. It never runs anything (the runner is
gui/analog_runner.py): the package part below downloads a version's zip, checks it and unpacks it for the runner.

Checks, in order; the serial and the cache are written only after all of them pass:
1. bytes: at most MAX_FILE; Ed25519 over SIG_PREFIX + the bytes exactly as fetched, by one of TRUSTED_KEYS; the
   `.sig` file is the 64 raw signature bytes;
2. JSON: ASCII only (so no BOM), duplicate keys and NaN/Infinity refused;
3. `type`, `contract` (a newer one asks for a newer program and is not used), every field typed, texts capped,
   `zip_url` and `notes_url` only under the analog repository; a channel with a non-withdrawn `permanent` version is
   accepted only when signed by a key in PERMANENT_SIGNERS (the laptop key: Temporary versions and withdrawals);
4. `serial`: a whole number of at most 10 digits. Higher than stored: used. Equal: only if byte-identical to the
   stored copy. Lower (also below the built-in copy's serial, the floor of a fresh install): refused, cache used.
A sha256 once seen `withdrawn` joins a per-PC sticky set and is never offered again, whatever a later channel says.
Install needs a channel validated online in the last 24 h; Try may use the cache. The copy built into a release
gives texts only: it never authorises a download or a run.

Startable (spec A0): an entry may run only when its kind and protocol are python / menu-cli/1, its `adb_version` is
the bundled adb's, every path in `writes` is inside the built-in allowlist and none in the deny list; `permanent`
only for the keys in PERMANENT_KEYS. Anything else is listed with its texts and no button.

The package (spec A0, contract "The zip"): the download reads at most size + 1 bytes; size and sha256, then the member
rules, are checked before the zip gets its name; it unpacks into `<sha>.partial`, the per-file sha256 list is written,
then the folder is renamed to `<sha>`. Before every run the kept zip's sha256 and the list are checked again (a
mismatch unpacks again from the kept zip). A package that ever ran `install` is never deleted.
"""
from __future__ import annotations

import collections
import hashlib
import http.client
import json
import os
import re
import shutil
import stat
import struct
import time
import unicodedata
import urllib.error
import urllib.request
import zipfile
import zlib
from pathlib import Path

from gui import _ed25519

ANALOG_REPO_URL = 'https://github.com/AndriiShramko/shramko-analog-fpv-link'
CHANNEL_URLS = (
    ('raw', 'https://raw.githubusercontent.com/AndriiShramko/shramko-analog-fpv-link/channel/analog-channel.json'),
    ('jsdelivr', 'https://cdn.jsdelivr.net/gh/AndriiShramko/shramko-analog-fpv-link@channel/analog-channel.json'),
)
SIG_PREFIX = b'shramko-analog-channel/1\n'
# Public keys from the contract (raw 32 bytes, hex). A new key set means a new `contract` number.
TRUSTED_KEYS = {
    'mainpc-2026-12': bytes.fromhex('e0ccf3d058580853d959675e989da6e4b1081f663fe6afdb6ba32a33be1a3071'),
    'laptop-2026-12': bytes.fromhex('a4e84f41879d8f2e76a616d1dd4efe615136be3a72c770658a84e0ff20b05400'),
}
PERMANENT_SIGNERS = frozenset({'mainpc-2026-12'})   # spec A0.1 / A8 q11: Keep only under the main PC's key
CHANNEL_TYPE = 'shramko-analog-channel'
CONTRACT = 1
MAX_FILE = 256 * 1024
SIG_LEN = 64
MAX_SERIAL_DIGITS = 10
FETCH_TIMEOUT_S = 20
INSTALL_FRESH_S = 24 * 3600
DEFAULT_DEVICE = 'e3t_zv902'                        # contract 1 covers DJI Goggles 3 only
ZIP_URL_PREFIX = ANALOG_REPO_URL + '/releases/download/'
NOTES_URL_PREFIX = ANALOG_REPO_URL + '/'
STATUSES = ('recommended', 'test', 'old', 'withdrawn')
MODES = ('temporary', 'permanent')                  # Try first, always
MAX_ZIP_SIZE = 512 * 1024 * 1024
RUNNABLE_KIND, RUNNABLE_PROTOCOL = 'python', 'menu-cli/1'
RUNNABLE_ENTRY_NAME = 'analog_cli.py'
BUILTIN_COPY = Path(__file__).with_name('analog_channel_builtin.json')

# The built-in allowlists of the Startable rule (spec A0, A6.1). Widening one is a Goggles Link release and the
# goggles-safety review; the channel can only narrow what runs.
PERMANENT_KEYS = frozenset({'e3t_zv902/38460'})      # Keep only on these device/incremental keys (01.00.1600)
# /data/vendor/tinkerglass: tinkerglass' own old folder, which `remove` purges (lead decision 6a item 5).
# /cache/upgrade_test: the folder of the two start-up files (tinkerglass writes `.tmp.<pid>` temps there, renames them
# and makes the folder 0700), lead decision 13.12 in place of the two file names.
# /mnt/media_rw/sdcard0/DCIM: videos recorded in analog mode get their timing fixed in place (lead decision 13.12).
# /data/shramko-analog: analog v0.5.2-alpha keeps its backup there (root, 0700; lead decision D1 14.12, in place of
# /data/local/shramko-analog, which is refused).
WRITES_ALLOWED_DIRS = ('/vendor/tinkerglass', '/data/tinkerglass', '/data/vendor/tinkerglass', '/data/local/tmp',
                       '/cache/upgrade_test', '/mnt/media_rw/sdcard0/DCIM', '/data/shramko-analog')
# v0.3.1's shared picture rows (tmpfs, gone at power-off)
WRITES_ALLOWED_FILES = ('/tmp/odji_rows.shm',)
# lead decision D11 (14.12 (2)): inside /data/local/tmp a declared write never names a file of Goggles Link's own (the
# copy of orchestrator/deploy_goggles3.py OUR_TMP_FILES; tests/test_analog_package.py pins it equal).
GGL_TMP = '/data/local/tmp'
# lead decision D16 (14.12 (3)), the only exception to D11, by exact name: /data/local/tmp/natartos_watchdog.state as a
# file. The analog lead declared it on 13.12 in v0.5.1's writes list ("natartos_watchdog.state from your
# deploy_goggles3.py"), the 13.12 writes decision accepted those lists, and v0.5.2-alpha is the main version for
# 01.00.1600. Its folder form, a nested path or a .tmp/.b64 form stays refused; a later answer may narrow this.
GGL_TMP_ANALOG = frozenset((GGL_TMP + '/natartos_watchdog.state',))
# lead decision D17 (14.12 (3)): the entries published and signed before D11 that declare the whole /data/local/tmp/
# folder stay startable as a documented exception, pinned by version and zip_sha256 (v0.5.1-alpha for 01.00.1600,
# v0.3.1-alpha for 01.00.1400); any other entry declaring the whole folder is refused ('writes'). The lead asks the
# analog lead to narrow v0.5.1's list in the next channel serial.
GGL_TMP_WHOLE_OK = frozenset((
    ('v0.5.1-alpha', '570d9d16e2cef25622d6fd1a2daa2a6a9259019d3d74838fecda057f327ce741'),
    ('v0.3.1-alpha', '9198c795008b288470b5d296d4908bb473a560d2c83a6346d66b5bd1bd1200d9'),
))
GGL_TMP_FILES = frozenset((
    'eyepiece.lock', 'eyepiece.log', 'eyepiece_fb.log', 'fb_shared', 'fb_stop', 'fb_override', 'fb_write.bin',
    'natartos.log', 'natartos_inject.log', 'natartos_restart', 'screencap.bin', 'screencap.log', 'natartos_watchdog.pid',
    'natartos_watchdog.log', 'natartos_watchdog.state', 'natartos_watchdog.restore', 'natartos_watchdog.stop',
    'natartos_watchdog.alive', 'natartos_watchdog.sh'))
# review 7m: our files in /data/local/tmp that OUR_TMP_FILES does not list (tests/test_analog_package.py sweeps the
# sources for every /data/local/tmp name and pins each one here): the coexist marker decide() reads
# (orchestrator/tg_coexist.py MARKER), the N3 bridge the launcher pushes and runs as root (shramko_goggles_link.py
# adb.push(bridge, '/data/local/tmp/eyepiece_bridge')), inject.sh's pid file (deploy_goggles3.INJECT_PID), the N3
# scripts orchestrator/n3_adb.py push_script writes (each through <name>.b64)
GGL_TMP_MORE = frozenset(('natartos_tg_paused', 'eyepiece_bridge', 'natartos_inject.pid', 'usb_adb.sh', 'stock_usb.sh',
                          'stop_root.sh', 'stop_revert.sh'))
# the in-between names our writers use first: a checked push's <name>.tmp (device-safety rule 6), n3_adb's <name>.b64
GGL_TMP_SUFFIXES = ('.tmp', '.b64')
# deploy_goggles3.TMP_PROBE's write probe: .ggl_probe_<pid>, renamed to .ggl_probe_<pid>.m
GGL_TMP_PREFIXES = ('.ggl_probe_',)
WRITES_DENIED_DIRS = ('/system', '/dev/block')
WRITES_DENIED_WORDS = ('bootloader', 'radio', 'reboot')
_GOGGLES_PATH = re.compile(r'(/[A-Za-z0-9._-]+)+\Z')

_SHA256 = re.compile(r'[0-9a-f]{64}\Z')
_INCREMENTAL = re.compile(r'[0-9]{1,12}\Z')
_DEVICE = re.compile(r'[a-z0-9_]{1,40}\Z')
_PLAIN = re.compile(r'[A-Za-z0-9._-]+\Z')
_GGL_VERSION = re.compile(r'[0-9]{1,4}(\.[0-9]{1,4}){0,3}\Z')


class ChannelError(ValueError):
    """A channel that failed a check. `why` is one short word for the log: size, signature, json, contract_newer,
    field, serial."""

    def __init__(self, why, detail=''):
        super().__init__('%s: %s' % (why, detail) if detail else why)
        self.why = why


# -- check 1: the bytes ---------------------------------------------------------------------------------------------
def signer_of(data, sig, keys=None):
    """The name of the trusted key whose signature `sig` is over SIG_PREFIX + data, else None."""
    if not isinstance(data, (bytes, bytearray)) or not isinstance(sig, (bytes, bytearray)) or len(sig) != SIG_LEN:
        return None
    msg = SIG_PREFIX + bytes(data)
    for name, pub in (TRUSTED_KEYS if keys is None else keys).items():
        if _ed25519.verify(pub, msg, bytes(sig)):
            return name
    return None


# -- check 2: strict JSON -------------------------------------------------------------------------------------------
def _no_duplicates(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ChannelError('json', 'duplicate key %r' % k)
        out[k] = v
    return out


def _no_constant(name):
    raise ChannelError('json', '%s is not JSON' % name)


def parse_strict(data):
    if bytes(data[:3]) == b'\xef\xbb\xbf':
        raise ChannelError('json', 'byte order mark')
    try:
        text = bytes(data).decode('ascii')
    except UnicodeDecodeError:
        raise ChannelError('json', 'not ASCII') from None
    try:
        return json.loads(text, object_pairs_hook=_no_duplicates, parse_constant=_no_constant)
    except ChannelError:
        raise
    except ValueError as e:
        raise ChannelError('json', str(e)[:120]) from None


# -- check 3: type, contract, fields --------------------------------------------------------------------------------
def _need(cond, detail):
    if not cond:
        raise ChannelError('field', detail)


def _int(v):
    return type(v) is int


def _text(v, cap, where):
    _need(isinstance(v, str) and len(v) <= cap, '%s: text of at most %d characters' % (where, cap))
    _need(not any(ord(c) < 32 or ord(c) == 127 for c in v), '%s: control character' % where)
    return v


def _lines(v, n, cap, where):
    _need(isinstance(v, list) and len(v) <= n, '%s: at most %d lines' % (where, n))
    return [_text(x, cap, where) for x in v]


def _repo_path_ok(rest, allow_anchor):
    path, _, anchor = rest.partition('#') if allow_anchor else (rest, '', '')
    if anchor and not _PLAIN.match(anchor):
        return False
    parts = path.split('/')
    if parts and parts[-1] == '':
        parts = parts[:-1]
    return all(p and p not in ('.', '..') and _PLAIN.match(p) for p in parts)


def notes_url_ok(url):
    return (isinstance(url, str) and len(url) <= 300 and url.startswith(NOTES_URL_PREFIX)
            and _repo_path_ok(url[len(NOTES_URL_PREFIX):], allow_anchor=True))


def zip_url_ok(url):
    if not (isinstance(url, str) and len(url) <= 300 and url.startswith(ZIP_URL_PREFIX)):
        return False
    rest = url[len(ZIP_URL_PREFIX):]
    parts = rest.split('/')
    return (len(parts) == 2 and parts[1].endswith('.zip') and _repo_path_ok(rest, allow_anchor=False))


def _version_entry(v, signer, where):
    _need(isinstance(v, dict), where + ': not an object')
    out = {}
    out['version'] = _text(v.get('version'), 40, where + '.version')
    _need(out['version'] != '', where + '.version empty')
    out['status'] = v.get('status')
    _need(out['status'] in STATUSES, where + '.status')
    modes = v.get('modes')
    _need(isinstance(modes, list) and modes and all(m in MODES for m in modes) and len(set(modes)) == len(modes),
          where + '.modes')
    out['modes'] = [m for m in MODES if m in modes]
    _need(zip_url_ok(v.get('zip_url')), where + '.zip_url outside the analog releases')
    out['zip_url'] = v['zip_url']
    _need(_int(v.get('zip_size')) and 0 < v['zip_size'] <= MAX_ZIP_SIZE, where + '.zip_size')
    out['zip_size'] = v['zip_size']
    _need(isinstance(v.get('zip_sha256'), str) and _SHA256.match(v['zip_sha256']), where + '.zip_sha256')
    out['zip_sha256'] = v['zip_sha256']
    entry = v.get('entry')
    _need(isinstance(entry, dict), where + '.entry')
    out['entry'] = {k: _text(entry.get(k), cap, where + '.entry.' + k)
                    for k, cap in (('kind', 20), ('path', 200), ('protocol', 40))}
    out['headline'] = _text(v.get('headline', ''), 120, where + '.headline')
    out['status_text'] = _text(v.get('status_text', ''), 300, where + '.status_text')
    out['limits'] = _lines(v.get('limits', []), 6, 200, where + '.limits')
    out['use'] = _lines(v.get('use', []), 8, 200, where + '.use')
    out['reason'] = _text(v.get('reason', ''), 300, where + '.reason')
    changes = v.get('changes', {})
    _need(isinstance(changes, dict) and all(k in MODES for k in changes), where + '.changes')
    out['changes'] = {k: _lines(changes[k], 6, 200, where + '.changes.' + k) for k in changes}
    if 'colour' in v:
        _need(isinstance(v['colour'], bool), where + '.colour')
    out['colour'] = v.get('colour')
    if 'notes_url' in v:
        _need(notes_url_ok(v['notes_url']), where + '.notes_url outside the analog repository')
    out['notes_url'] = v.get('notes_url')
    if 'min_ggl_version' in v:
        _need(isinstance(v['min_ggl_version'], str) and _GGL_VERSION.match(v['min_ggl_version']),
              where + '.min_ggl_version')
    out['min_ggl_version'] = v.get('min_ggl_version')
    if 'adb_version' in v:
        _text(v['adb_version'], 40, where + '.adb_version')
    out['adb_version'] = v.get('adb_version')
    if 'writes' in v:
        _lines(v['writes'], 20, 200, where + '.writes')
    out['writes'] = list(v.get('writes', []))
    if 'needs_channel' in v:
        _need(isinstance(v['needs_channel'], bool), where + '.needs_channel')
    out['needs_channel'] = bool(v.get('needs_channel', False))
    return out


def validate(doc, signer):
    """The checked, normalised channel, or ChannelError. `signer` is the key name from check 1; None only for the
    built-in copy, which gives texts and never authorises anything, so the Keep signer rule does not apply to it."""
    if not isinstance(doc, dict) or doc.get('type') != CHANNEL_TYPE:
        raise ChannelError('field', 'type is not %s' % CHANNEL_TYPE)
    contract = doc.get('contract')
    _need(_int(contract) and contract >= 1, 'contract')
    if contract > CONTRACT:
        raise ChannelError('contract_newer', 'contract %d' % contract)
    serial = doc.get('serial')
    if not (_int(serial) and 1 <= serial and len(str(serial)) <= MAX_SERIAL_DIGITS):
        raise ChannelError('serial', 'not a whole number of at most %d digits' % MAX_SERIAL_DIGITS)
    published = _text(doc.get('published', ''), 40, 'published')
    questions = _lines(doc.get('questions', []), 3, 300, 'questions')
    fws = doc.get('firmwares')
    _need(isinstance(fws, list) and len(fws) <= 20, 'firmwares')
    firmwares = {}
    for i, fw in enumerate(fws):
        where = 'firmwares[%d]' % i
        _need(isinstance(fw, dict), where)
        name = _text(fw.get('name'), 40, where + '.name')
        inc = fw.get('incremental')
        _need(isinstance(inc, str) and _INCREMENTAL.match(inc), where + '.incremental')
        device = fw.get('device', DEFAULT_DEVICE)
        _need(isinstance(device, str) and _DEVICE.match(device), where + '.device')
        key = '%s/%s' % (device, inc)
        _need(key not in firmwares, where + ': %s listed twice' % key)
        vs = fw.get('versions')
        _need(isinstance(vs, list) and len(vs) <= 30, where + '.versions')
        firmwares[key] = {'key': key, 'name': name, 'device': device, 'incremental': inc,
                          'versions': [_version_entry(v, signer, '%s.versions[%d]' % (where, j))
                                       for j, v in enumerate(vs)]}
    if signer is not None and signer not in PERMANENT_SIGNERS:
        # contract (analog lead 13.12 ~16:00): a channel offering a non-withdrawn `permanent` version is accepted
        # only under mainpc-2026-12; the laptop key may publish Temporary versions and withdrawals only.
        if any('permanent' in v['modes'] and v['status'] != 'withdrawn'
               for fw in firmwares.values() for v in fw['versions']):
            raise ChannelError('signature', 'a permanent version signed by %s, not by the main PC' % signer)
    return {'contract': contract, 'serial': serial, 'published': published, 'questions': questions,
            'firmwares': firmwares, 'signer': signer}


def check_bytes(data, sig, keys=None):
    """Checks 1-3 on fetched bytes; the serial rule (check 4) needs the store."""
    if not isinstance(data, (bytes, bytearray)) or not 0 < len(data) <= MAX_FILE:
        raise ChannelError('size')
    signer = signer_of(data, sig, keys)
    if signer is None:
        raise ChannelError('signature')
    return validate(parse_strict(data), signer)


# -- Startable -----------------------------------------------------------------------------------------------------------
def _under(path, root):
    return path == root or path.startswith(root + '/')


def _bare(path):
    """(path without its one trailing '/', True when it had one): the channel names a folder with a trailing '/'."""
    if isinstance(path, str) and len(path) > 1 and path.endswith('/'):
        return path[:-1], True
    return path, False


def _ggl_tmp_name(name):
    """True when `name` is a file name Goggles Link writes in /data/local/tmp (D11, review 7m): one of ours, one of ours
    with the in-between suffix our writers use first (GGL_TMP_SUFFIXES), or the write probe's prefix."""
    names = {name} | {name[:-len(s)] for s in GGL_TMP_SUFFIXES if name.endswith(s)}
    return any(n in GGL_TMP_FILES or n in GGL_TMP_MORE for n in names) or name.startswith(GGL_TMP_PREFIXES)


def write_allowed(path):
    """True when goggles path `path` is inside the built-in allowlist and outside the deny list. A path ending in '/'
    is a folder: allowed only at or inside an allowed folder, never as a named file."""
    path, folder = _bare(path)
    if not isinstance(path, str) or not _GOGGLES_PATH.match(path):
        return False
    if any(p in ('.', '..') for p in path.split('/')[1:]):
        return False
    low = path.lower()
    if any(_under(low, d) for d in WRITES_DENIED_DIRS) or any(w in low for w in WRITES_DENIED_WORDS):
        return False
    if _under(path, GGL_TMP) and _ggl_tmp_name(path.rsplit('/', 1)[-1]) \
            and (folder or path not in GGL_TMP_ANALOG):       # one of our own files (D11), except D16's one file
        return False
    return (not folder and path in WRITES_ALLOWED_FILES) or any(_under(path, d) for d in WRITES_ALLOWED_DIRS)


def writes_ok(writes):
    """An entry's `writes`: declared (not empty) and every path allowed."""
    return isinstance(writes, list) and bool(writes) and all(write_allowed(w) for w in writes)


def tmp_folder_ok(v):
    """D17 (14.12 (3)): False when version entry `v` declares the whole /data/local/tmp folder (which covers Goggles
    Link's own files there) and is not one of the entries pinned in GGL_TMP_WHOLE_OK by version and zip_sha256."""
    writes = v.get('writes') if isinstance(v.get('writes'), list) else []
    whole = any(isinstance(w, str) and _bare(w)[0] == GGL_TMP for w in writes)
    return not whole or (v.get('version'), v.get('zip_sha256')) in GGL_TMP_WHOLE_OK


def wrote_as_declared(writes, wrote):
    """False when a run's `result.wrote` names a path outside the entry's declared `writes` or the allowlist (spec A3
    "not as declared"). A run that reports no `wrote` (None) gives nothing to compare."""
    if wrote is None:
        return True
    if not isinstance(wrote, list) or not isinstance(writes, list):
        return False
    declared = [_bare(w)[0] for w in writes if isinstance(w, str)]
    return all(write_allowed(p) and any(_under(_bare(p)[0], w) for w in declared) for p in wrote)


def parse_adb_version(text):
    """'37.0.3-16887417' from the output of `adb version` (its "Version ..." line), else None."""
    m = re.search(r'^Version ([0-9][0-9A-Za-z.+-]{0,39})[ \t\r]*$', text or '', re.M)
    return m.group(1) if m else None


def start_problems(v, adb_version):
    """Why version entry `v` may not run on this program, as short words (empty: it may): protocol, entry,
    adb_version, writes. `adb_version` is the bundled adb's (parse_adb_version); None: nothing may run."""
    why = []
    e = v['entry']
    if not (e['kind'] == RUNNABLE_KIND and e['protocol'] == RUNNABLE_PROTOCOL):
        why.append('protocol')
    elif member_problem(e['path']) or e['path'].split('/')[-1] != RUNNABLE_ENTRY_NAME:
        why.append('entry')
    if not adb_version or v.get('adb_version') != adb_version:
        why.append('adb_version')
    if not writes_ok(v.get('writes')) or not tmp_folder_ok(v):
        why.append('writes')
    if v.get('needs_channel'):
        # contract 1 has no needs_channel and menu-cli/1 no --channel (analog release 13.12): never run such a version
        why.append('needs_channel')
    return why


# -- what the panel reads ----------------------------------------------------------------------------------------------
def _version_tuple(v):
    return tuple(int(p) for p in str(v).split('.')) if v and _GGL_VERSION.match(str(v)) else (0,)


def _program_version():
    try:
        import shramko_goggles_link as sl
        return str(getattr(sl, '__version__', '0') or '0')
    except Exception:  # noqa: BLE001 - a missing version only means "assume the oldest program"
        return '0'


class ChannelView:
    """One answer of the store: where the list came from, what went wrong, and what it allows."""

    def __init__(self, source, channel, problem=None, validated_at=0.0, now=0.0, withdrawn=(), ggl_version=None,
                 adb_version=None):
        self.source = source            # 'online' | 'cache' | 'builtin' | None
        self.channel = channel          # validated channel or None
        self.problem = problem          # None | 'offline' | 'check_failed' | 'contract_newer'
        self.validated_at = float(validated_at or 0)
        self.now = float(now or 0)
        self.withdrawn = frozenset(withdrawn)
        self.ggl_version = ggl_version
        self.adb_version = adb_version  # the bundled adb's version; None: no entry is startable

    @property
    def serial(self):
        return self.channel['serial'] if self.channel else None

    @property
    def downloads_allowed(self):
        return self.source in ('online', 'cache')

    @property
    def install_allowed(self):
        return (self.downloads_allowed and self.validated_at > 0
                and 0 <= self.now - self.validated_at <= INSTALL_FRESH_S)

    @property
    def date(self):
        """UTC day of the last online validation, for "Using the list from {date}"."""
        return time.strftime('%Y-%m-%d', time.gmtime(self.validated_at)) if self.validated_at else ''

    def known_firmware_names(self, device=DEFAULT_DEVICE):
        """Firmware names of this device in the channel, newest first (by incremental)."""
        fws = [fw for fw in (self.channel or {}).get('firmwares', {}).values() if fw['device'] == device]
        return [fw['name'] for fw in sorted(fws, key=lambda f: int(f['incremental']), reverse=True)]

    def _is_withdrawn(self, v):
        return v['status'] == 'withdrawn' or v['zip_sha256'] in self.withdrawn

    def _offer(self, v, main, key):
        e = dict(v)
        e['entry'] = dict(v['entry'])
        e['key'] = key
        protocol_ok = (v['entry']['kind'] == RUNNABLE_KIND and v['entry']['protocol'] == RUNNABLE_PROTOCOL)
        newer = self.ggl_version if self.ggl_version is not None else _program_version()
        e['needs_newer_program'] = _version_tuple(v['min_ggl_version']) > _version_tuple(newer)
        e['can_download'] = self.downloads_allowed and not e['needs_newer_program']
        e['protocol_ok'] = protocol_ok
        why = start_problems(v, self.adb_version)
        if not e['can_download']:
            why.append('program' if e['needs_newer_program'] else 'download')
        e['why_not'] = why
        e['runnable'] = not why         # the Startable rule; maintenance verbs need only this
        if main:
            cards = list(v['modes'])
        elif v['status'] == 'test':
            cards = ['temporary'] if v['modes'] == ['temporary'] else []   # contract: a test button only for Try
        else:
            cards = ['temporary'] if 'temporary' in v['modes'] else []
        if key not in PERMANENT_KEYS or not self.install_allowed:
            # Keep only on the built-in keys, and Install needs a channel from the last 24 h
            cards = [c for c in cards if c != 'permanent']
        e['cards'] = cards if e['runnable'] else []
        e['startable'] = bool(e['cards'])
        return e

    def for_goggles(self, device, incremental):
        """What the panel lists for goggles that answered `device` and `incremental`."""
        key = '%s/%s' % (device, incremental)
        fw = (self.channel or {}).get('firmwares', {}).get(key)
        if fw is None:
            return {'known': False, 'key': key, 'fw_list': self.known_firmware_names(device)}
        live = [v for v in fw['versions'] if not self._is_withdrawn(v)]
        main = next((v for v in live if v['status'] == 'recommended'), None)
        others = [v for v in live if v is not main and v['status'] in ('test', 'old')]
        return {'known': True, 'key': key, 'fw_name': fw['name'],
                'main': self._offer(main, True, key) if main else None,
                'others': [self._offer(v, False, key) for v in others]}

    def maintenance_entry(self, device, incremental):
        """The entry that runs status, end, remove, boot-off and usb-off on these goggles: the firmware's recommended
        menu-cli/1 version when it passes the Startable rule (contract). None: the cached package that made the
        install does it (PackageStore.prepare_installed)."""
        g = self.for_goggles(device, incremental)
        return g['main'] if g['known'] and g['main'] is not None and g['main']['runnable'] else None

    def installed_withdrawn(self, device, incremental, installed_sha256):
        """For goggles whose installed package `installed_sha256` is withdrawn: the reason, the entry that removes
        it (maintenance_entry, None = the cached installing package) and the version to install after. None when
        that package is not withdrawn."""
        fw = (self.channel or {}).get('firmwares', {}).get('%s/%s' % (device, incremental))
        if fw is None:
            return None
        mine = next((v for v in fw['versions'] if v['zip_sha256'] == installed_sha256), None)
        if installed_sha256 not in self.withdrawn and (mine is None or mine['status'] != 'withdrawn'):
            return None
        main = self.for_goggles(device, incremental)['main']
        return {'reason': mine['reason'] if mine else '', 'remover': self.maintenance_entry(device, incremental),
                'next_version': main['version'] if main else None}


# -- the store ---------------------------------------------------------------------------------------------------------
def default_dir():
    root = os.environ.get('LOCALAPPDATA') or str(Path.home())
    return Path(root) / 'ShramkoGogglesLink' / 'analog' / 'channel'


def _write_atomic(path, data):
    tmp = path.with_name(path.name + '.tmp')
    with open(tmp, 'wb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


class ChannelStore:
    """The channel cache of this PC: the last good file and signature, the highest serial with the sha256 of its
    bytes and the time of its last online validation, and the sticky withdrawn set."""

    def __init__(self, base_dir=None, *, keys=None, urlopen=None, clock=None, builtin_path=BUILTIN_COPY,
                 ggl_version=None, adb_version=None):
        self.dir = Path(base_dir) if base_dir is not None else default_dir()
        self.keys = TRUSTED_KEYS if keys is None else keys
        self._urlopen = urlopen or urllib.request.urlopen
        self._clock = clock or time.time
        self._builtin_path = builtin_path
        self._ggl_version = ggl_version
        self.adb_version = adb_version  # the bundled adb's (parse_adb_version); None: no entry is startable
        self.errors = []                # [(host, why)] of the last refresh, for the log and the report

    # files
    @property
    def _json(self):
        return self.dir / 'analog-channel.json'

    @property
    def _sig(self):
        return self.dir / 'analog-channel.json.sig'

    @property
    def _state_path(self):
        return self.dir / 'channel-state.json'

    @property
    def _withdrawn_path(self):
        return self.dir / 'withdrawn.json'

    def _read_json_file(self, path):
        try:
            return json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return None

    def state(self):
        st = self._read_json_file(self._state_path)
        return st if isinstance(st, dict) else {}

    def withdrawn(self):
        doc = self._read_json_file(self._withdrawn_path)
        shas = doc.get('sha256') if isinstance(doc, dict) else None
        return frozenset(s for s in (shas or []) if isinstance(s, str) and _SHA256.match(s))

    def _builtin(self):
        """(channel, sha256 of its bytes) of the copy built into this release, or (None, None)."""
        if self._builtin_path is None:
            return None, None
        try:
            data = Path(self._builtin_path).read_bytes()
            return validate(parse_strict(data), None), hashlib.sha256(data).hexdigest()
        except (OSError, ChannelError):
            return None, None

    def _serial_seen(self):
        """(highest serial seen, sha256 of those bytes): this PC's store, never below the built-in copy's serial
        (the floor of a fresh install, so a replayed old channel cannot bring back what it withdrew)."""
        st = self.state()
        b, b_sha = self._builtin()
        mine = _int(st.get('serial')) and st.get('contract') == CONTRACT      # the serial is kept per contract
        own = (st['serial'], st.get('sha256')) if mine else (0, None)
        floor = (b['serial'], b_sha) if b else (0, None)
        return max(own, floor, key=lambda p: p[0])

    def stored_serial(self):
        return self._serial_seen()[0]

    def _view(self, source, channel, problem, validated_at=0.0):
        return ChannelView(source, channel, problem, validated_at, self._clock(), self.withdrawn(), self._ggl_version,
                           self.adb_version)

    # reading
    def _fetch(self, url):
        with self._urlopen(url, timeout=FETCH_TIMEOUT_S) as r:
            data = r.read(MAX_FILE + 1)
        if len(data) > MAX_FILE:
            raise ChannelError('size')
        return data

    def refresh(self):
        """Fetch the channel (raw, else jsDelivr) and keep it if it passes every check; else the cache."""
        self.errors = []
        kinds = []
        for host, url in CHANNEL_URLS:
            try:
                data = self._fetch(url)
                sig = self._fetch(url + '.sig')
            except ChannelError as e:
                self.errors.append((host, e.why))
                kinds.append('check_failed')
                continue
            except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as e:
                # HTTPError is a URLError; timeouts and resets are OSError; a cut answer is an HTTPException
                self.errors.append((host, 'network: %s' % type(e).__name__))
                kinds.append('offline')
                continue
            try:
                channel = self._accept(data, sig)
            except ChannelError as e:
                self.errors.append((host, e.why))
                kinds.append('contract_newer' if e.why == 'contract_newer' else 'check_failed')
                continue
            return self._view('online', channel, None, self.state().get('validated_at', 0))
        problem = ('contract_newer' if 'contract_newer' in kinds
                   else 'check_failed' if 'check_failed' in kinds else 'offline')
        return self.cached(problem)

    def _accept(self, data, sig):
        channel = check_bytes(data, sig, self.keys)
        sha = hashlib.sha256(bytes(data)).hexdigest()
        stored, stored_sha = self._serial_seen()
        if channel['serial'] < stored:
            raise ChannelError('serial', 'serial %d is lower than %d seen before' % (channel['serial'], stored))
        if channel['serial'] == stored and stored_sha != sha:
            raise ChannelError('serial', 'serial %d was seen before with other bytes' % stored)
        # every check passed: now the sticky set, the cache and the serial
        self.dir.mkdir(parents=True, exist_ok=True)
        gone = {v['zip_sha256'] for fw in channel['firmwares'].values() for v in fw['versions']
                if v['status'] == 'withdrawn'}
        if not gone <= self.withdrawn():
            _write_atomic(self._withdrawn_path, json.dumps(
                {'sha256': sorted(self.withdrawn() | gone)}, indent=1).encode('ascii'))
        _write_atomic(self._json, bytes(data))
        _write_atomic(self._sig, bytes(sig))
        _write_atomic(self._state_path, json.dumps(
            {'serial': channel['serial'], 'sha256': sha, 'validated_at': self._clock(),
             'contract': channel['contract']}, indent=1).encode('ascii'))
        return channel

    def cached(self, problem=None):
        """The last good channel from disk (checked again), else the built-in copy (texts only), else nothing."""
        try:
            data, sig = self._json.read_bytes(), self._sig.read_bytes()
            channel = check_bytes(data, sig, self.keys)
            st = self.state()
            fresh = st.get('validated_at', 0) if st.get('sha256') == hashlib.sha256(data).hexdigest() else 0
            return self._view('cache', channel, problem, fresh)
        except (OSError, ChannelError):
            pass
        b, _sha = self._builtin()
        if b is not None:
            return self._view('builtin', b, problem or 'offline')
        return self._view(None, None, problem or 'offline')


# -- the package: zip rules --------------------------------------------------------------------------------------------
PACKAGE_TIMEOUT_S = 60
UNPACK_FACTOR = 10                  # all members together at most 10 x the zip's size
MAX_MEMBERS = 5000
MAX_MEMBER_NAME = 240
_RESERVED = frozenset(['CON', 'PRN', 'AUX', 'NUL', 'CONIN$', 'CONOUT$', 'CLOCK$']
                      + ['%s%s' % (p, n) for p in ('COM', 'LPT') for n in '0123456789¹²³'])
_BAD_NAME_CHARS = frozenset('<>:"|?*\\')
_BAD_EXTRA = (0x7075, 0x6375)       # Info-ZIP unicode path and unicode comment fields (contract "The zip")


class PackageError(ValueError):
    """A package that may not be used. `why`: not_allowed, url, network, size, sha256, zip, member, entry, unpack,
    hash, missing."""

    def __init__(self, why, detail=''):
        super().__init__('%s: %s' % (why, detail) if detail else why)
        self.why = why


def member_problem(name):
    """Why zip member name `name` may not be written on Windows (None: it may). Folders end in '/'."""
    if not isinstance(name, str) or not name or len(name) > MAX_MEMBER_NAME:
        return 'empty or too long'
    if name.startswith('/'):
        return 'absolute path'
    if len(name) > 1 and name[1] == ':':
        return 'drive letter'
    if any(c in _BAD_NAME_CHARS or ord(c) < 32 or ord(c) == 127 for c in name):
        return 'a backslash, colon or other character Windows refuses'
    for p in (name[:-1] if name.endswith('/') else name).split('/'):
        if p in ('', '.', '..'):
            return 'an empty, . or .. part'
        if p[-1] in '. ':
            return 'a part that ends in a dot or a space'
        if p.split('.')[0].rstrip(' ').upper() in _RESERVED:
            return 'a Windows device name'
    return None


def _extra_ids(extra):
    ids, i = [], 0
    while i + 4 <= len(extra):
        hid, n = struct.unpack_from('<HH', extra, i)
        ids.append(hid)
        i += 4 + n
    if i != len(extra):
        ids.append(None)            # a field that runs past the end
    return ids


def _local_header(f, info):
    f.seek(info.header_offset)
    h = f.read(30)
    if len(h) != 30 or h[:4] != b'PK\x03\x04':
        raise PackageError('zip', 'no local header for %r' % info.orig_filename)
    n, m = struct.unpack('<HH', h[26:30])
    name, extra = f.read(n), f.read(m)
    if len(name) != n or len(extra) != m:
        raise PackageError('zip', 'cut local header for %r' % info.orig_filename)
    return name, extra


def check_zip(path, size, entry_path):
    """[(ZipInfo, relative name, is_folder)] of the zip at `path`, or PackageError before anything is written:
    every member name (member_problem), plain files and folders only, no encryption, stored or deflated only, no
    Info-ZIP unicode fields, the local header's name equal to the central directory's, no two names that are one
    file on Windows, all members together at most UNPACK_FACTOR x `size`, `entry_path` a file member."""
    out, seen, implied, files, total = [], set(), set(), set(), 0
    try:
        with open(path, 'rb') as raw, zipfile.ZipFile(raw) as z:
            infos = z.infolist()
            if not infos or len(infos) > MAX_MEMBERS:
                raise PackageError('zip', '%d members' % len(infos))
            for info in infos:
                name = info.orig_filename
                bad = member_problem(name)
                if bad:
                    raise PackageError('member', '%r: %s' % (name, bad))
                is_dir = name.endswith('/')
                kind = (info.external_attr >> 16) & 0o170000
                if (kind not in (0, stat.S_IFREG, stat.S_IFDIR) or info.external_attr & 0x400
                        or (kind == stat.S_IFDIR and not is_dir) or (kind == stat.S_IFREG and is_dir)):
                    raise PackageError('member', '%r: not a plain file or folder' % name)
                if is_dir and (info.file_size or info.compress_size):
                    raise PackageError('member', '%r: a folder with data' % name)
                if info.flag_bits & 0x1:
                    raise PackageError('member', '%r: encrypted' % name)
                if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise PackageError('member', '%r: compression %d' % (name, info.compress_type))
                lname, lextra = _local_header(raw, info)
                try:
                    lname = lname.decode('utf-8' if info.flag_bits & 0x800 else 'cp437')
                except UnicodeDecodeError:
                    lname = None
                if lname != name:
                    raise PackageError('member', '%r: the local header names %r' % (name, lname))
                if any(i is None or i in _BAD_EXTRA for i in _extra_ids(info.extra) + _extra_ids(lextra)):
                    raise PackageError('member', '%r: an Info-ZIP unicode field' % name)
                rel = name.rstrip('/')
                folded = unicodedata.normalize('NFC', rel).casefold()
                if folded in seen:
                    raise PackageError('member', '%r: two names for one file on Windows' % name)
                seen.add(folded)
                parts = folded.split('/')
                implied.update('/'.join(parts[:i]) for i in range(1, len(parts)))
                if not is_dir:
                    files.add(folded)
                total += info.file_size
                out.append((info, rel, is_dir))
    except PackageError:
        raise
    except (zipfile.BadZipFile, zlib.error, EOFError, OSError, ValueError) as e:
        raise PackageError('zip', '%s: %s' % (type(e).__name__, str(e)[:120])) from None
    if files & implied:
        raise PackageError('member', 'a file and a folder with one name: %s' % sorted(files & implied)[0])
    if total > UNPACK_FACTOR * size:
        raise PackageError('zip', 'unpacks to %d bytes, more than %d x %d' % (total, UNPACK_FACTOR, size))
    if entry_path not in {rel for _i, rel, d in out if not d}:
        raise PackageError('entry', '%r is not a file in the zip' % entry_path)
    return out


# -- the package store ---------------------------------------------------------------------------------------------------
Package = collections.namedtuple('Package', 'sha256 version folder entry')


def default_packages_dir():
    return default_dir().parent / 'packages'


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _is_link(p):
    return os.path.islink(p) or getattr(os.path, 'isjunction', lambda _p: False)(p)


def _remove(p):
    """Removes file or folder `p` of the store; a link is removed, never followed."""
    if _is_link(p):
        try:
            os.unlink(p)
        except OSError:
            os.rmdir(p)                 # a junction
    elif os.path.isdir(p):
        shutil.rmtree(p)
    elif os.path.exists(p):
        os.unlink(p)


class PackageStore:
    """The analog packages of this PC: `zips/<sha>.zip` (kept, to unpack again), `<sha>/` (the unpacked folder the
    runner uses), `<sha>.files.json` (its per-file sha256 list) and `installed.json` (packages that ran install:
    never deleted, and the way out when the channel lists no recommended version)."""

    def __init__(self, base_dir=None, *, urlopen=None, chunk=1 << 16):
        self.dir = Path(base_dir) if base_dir is not None else default_packages_dir()
        self._urlopen = urlopen or urllib.request.urlopen
        self._chunk = chunk
        self.log = []                   # short lines for the run log and the report

    def _zip(self, sha):
        return self.dir / 'zips' / (sha + '.zip')

    def _folder(self, sha):
        return self.dir / sha

    def _partial(self, sha):
        return self.dir / (sha + '.partial')

    def _list(self, sha):
        return self.dir / (sha + '.files.json')

    @property
    def _installed_path(self):
        return self.dir / 'installed.json'

    # the offer
    @staticmethod
    def _check_offer(offer, view):
        if not isinstance(offer, dict) or offer.get('runnable') is not True:
            raise PackageError('not_allowed', 'this version may not run on this program')
        sha = offer.get('zip_sha256')
        if not (isinstance(sha, str) and _SHA256.match(sha)):
            raise PackageError('not_allowed', 'no sha256')
        if view is not None and (not view.downloads_allowed or sha in view.withdrawn):
            raise PackageError('not_allowed', 'withdrawn, or a list that allows no download')
        if member_problem(offer.get('entry', {}).get('path')):
            raise PackageError('entry', 'entry path')

    # download
    def download(self, offer, progress=None, cancel=None):
        """zips/<sha>.zip from the offer's `zip_url`: at most size + 1 bytes are read, then the size, the sha256 and
        the zip rules are checked before the file gets its name. Nothing is kept from a refused download. `cancel()`
        true before a chunk: PackageError('cancelled') and nothing kept (A3 Cancel)."""
        url, size, sha = offer.get('zip_url'), offer.get('zip_size'), offer['zip_sha256']
        if not zip_url_ok(url):
            raise PackageError('url', 'not under the analog releases')
        if not (_int(size) and 0 < size <= MAX_ZIP_SIZE):
            raise PackageError('size', 'zip_size')
        target = self._zip(sha)
        part = target.with_name(target.name + '.part')
        part.parent.mkdir(parents=True, exist_ok=True)
        h, got = hashlib.sha256(), 0
        try:
            with open(part, 'wb') as out:
                try:
                    with self._urlopen(url, timeout=PACKAGE_TIMEOUT_S) as r:
                        while got <= size:
                            if cancel is not None and cancel():
                                raise PackageError('cancelled', 'by the person')
                            chunk = r.read(min(self._chunk, size + 1 - got))
                            if not chunk:
                                break
                            out.write(chunk)
                            h.update(chunk)
                            got += len(chunk)
                            if progress is not None:
                                progress(min(got, size), size)
                except PackageError:
                    raise
                except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as e:
                    raise PackageError('network', type(e).__name__) from None
                out.flush()
                os.fsync(out.fileno())
            if got != size:
                raise PackageError('size', '%s bytes, the channel says %d' % ('more' if got > size else got, size))
            if h.hexdigest() != sha:
                raise PackageError('sha256', 'the download differs from the channel')
            check_zip(part, size, offer['entry']['path'])
            os.replace(part, target)
        finally:
            if part.exists():
                part.unlink()
        return target

    # unpack and verify
    def _zip_ok(self, sha, size):
        z = self._zip(sha)
        try:
            return z.is_file() and not _is_link(z) and z.stat().st_size == size and _sha256_file(z) == sha
        except OSError:
            return False

    def _unpack(self, sha, size, entry_path):
        members = check_zip(self._zip(sha), size, entry_path)        # again: nothing is written before this
        partial, folder = self._partial(sha), self._folder(sha)
        _remove(partial)
        partial.mkdir(parents=True)
        files, dirs = {}, set()
        try:
            with zipfile.ZipFile(self._zip(sha)) as z:
                for info, rel, is_dir in members:
                    parts = rel.split('/')
                    dirs.update('/'.join(parts[:i]) for i in range(1, len(parts) + (1 if is_dir else 0)))
                    dest = partial.joinpath(*parts)
                    if is_dir:
                        dest.mkdir(parents=True, exist_ok=True)
                        continue
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    h = hashlib.sha256()
                    with z.open(info) as src, open(dest, 'xb') as out:
                        for chunk in iter(lambda: src.read(1 << 16), b''):
                            out.write(chunk)
                            h.update(chunk)
                    files[rel] = h.hexdigest()
        except (zipfile.BadZipFile, zlib.error, EOFError) as e:
            raise PackageError('zip', '%s: %s' % (type(e).__name__, str(e)[:120])) from None
        except OSError as e:
            raise PackageError('unpack', '%s: %s' % (type(e).__name__, str(e)[:120])) from None
        _write_atomic(self._list(sha), json.dumps(
            {'zip_sha256': sha, 'files': files, 'dirs': sorted(dirs)}, indent=1, sort_keys=True).encode('ascii'))
        _remove(folder)
        os.replace(partial, folder)

    def verify(self, sha):
        """PackageError('hash') unless the unpacked folder holds exactly the files and folders of its list, each file
        with its sha256 (an edited file, a stray `json.py`, a link: refused); PackageError('missing') without it."""
        folder = self._folder(sha)
        doc = None
        try:
            doc = json.loads(self._list(sha).read_text(encoding='ascii'))
        except (OSError, ValueError):
            pass
        if not (isinstance(doc, dict) and doc.get('zip_sha256') == sha and isinstance(doc.get('files'), dict)
                and isinstance(doc.get('dirs'), list)) or not folder.is_dir() or _is_link(folder):
            raise PackageError('missing', 'no unpacked folder with its list')
        seen_files, seen_dirs = set(), set()
        for root, dnames, fnames in os.walk(folder):
            rel_root = Path(root).relative_to(folder).as_posix()
            prefix = '' if rel_root == '.' else rel_root + '/'
            for d in dnames:
                if _is_link(os.path.join(root, d)):
                    raise PackageError('hash', 'a link in the package: %s' % (prefix + d))
                seen_dirs.add(prefix + d)
            for f in fnames:
                if _is_link(os.path.join(root, f)):
                    raise PackageError('hash', 'a link in the package: %s' % (prefix + f))
                seen_files.add(prefix + f)
        want_files, want_dirs = set(doc['files']), set(doc['dirs'])
        if seen_files != want_files or seen_dirs != want_dirs:
            odd = sorted((seen_files ^ want_files) | (seen_dirs ^ want_dirs))
            raise PackageError('hash', 'files added or missing: %s' % ', '.join(odd[:5]))
        for rel, want in sorted(doc['files'].items()):
            if _sha256_file(folder.joinpath(*rel.split('/'))) != want:
                raise PackageError('hash', 'changed: %s' % rel)

    def _ready(self, sha, size, entry_path, version):
        try:
            self.verify(sha)
        except PackageError as e:
            self.log.append('package %s: %s; unpacking it again from the kept zip' % (sha[:12], e))
            self._unpack(sha, size, entry_path)
            self.verify(sha)
        folder = self._folder(sha)
        return Package(sha, version, folder, folder.joinpath(*entry_path.split('/')))

    def prepare(self, offer, view=None, progress=None, cancel=None):
        """The checked package of a channel offer (ChannelView.for_goggles), ready to run, before every run: the
        offer must be runnable (Startable) and, with `view`, neither withdrawn nor from a list that allows no
        download; the kept zip's size and sha256 again (else downloaded again); the unpacked folder against its list
        (a mismatch: unpacked again from the kept zip)."""
        self._check_offer(offer, view)
        sha, size = offer['zip_sha256'], offer['zip_size']
        if not self._zip_ok(sha, size):
            _remove(self._zip(sha))
            self.download(offer, progress, cancel)
        return self._ready(sha, size, offer['entry']['path'], offer.get('version'))

    # keep-installed
    def installed(self):
        """{sha256: record} of the packages that ran install on this PC."""
        try:
            doc = json.loads(self._installed_path.read_text(encoding='ascii'))
        except (OSError, ValueError):
            return {}
        recs = doc.get('packages') if isinstance(doc, dict) else None
        return {k: v for k, v in (recs or {}).items() if _SHA256.match(k) and isinstance(v, dict)}

    def mark_installed(self, offer, when=None):
        """Records the offer's package as one that ran install, before the install starts: it is never deleted and
        stays the way out (status, end, remove, boot-off, usb-off) when the channel has no recommended version."""
        sha = offer['zip_sha256']
        recs = self.installed()
        recs[sha] = {'version': offer.get('version'), 'zip_size': offer['zip_size'],
                     'entry': dict(offer['entry']), 'writes': list(offer.get('writes') or []),
                     'adb_version': offer.get('adb_version'), 'key': offer.get('key'),
                     'at': float(time.time() if when is None else when)}
        self.dir.mkdir(parents=True, exist_ok=True)
        _write_atomic(self._installed_path, json.dumps({'packages': recs}, indent=1, sort_keys=True).encode('ascii'))

    def prepare_installed(self, sha):
        """The package that made the install, offline: its kept zip must still have its sha256 (nothing is
        downloaded); the folder is checked against its list and unpacked again if it differs."""
        rec = self.installed().get(sha)
        if rec is None or not isinstance(rec.get('entry'), dict) or member_problem(rec['entry'].get('path')):
            raise PackageError('missing', 'no install was made with this package on this PC')
        if not self._zip_ok(sha, rec.get('zip_size')):
            raise PackageError('sha256', 'the kept zip of the installing package is missing or changed')
        return self._ready(sha, rec['zip_size'], rec['entry']['path'], rec.get('version'))

    def cleanup(self, keep=()):
        """Deletes the packages whose sha256 is not in `keep` (what the channel still lists) and never one that ran
        install; leftovers of a cut download or unpack go too. Returns the names removed."""
        protect = set(keep) | set(self.installed())
        removed = []
        for base in (self.dir, self.dir / 'zips'):
            if not base.is_dir():
                continue
            for p in sorted(base.iterdir()):
                name, sha = p.name, p.name[:64]
                if not _SHA256.match(sha) or name[64:] not in ('', '.partial', '.files.json', '.zip', '.zip.part'):
                    continue
                if name.endswith('.part') or name.endswith('.partial') or sha not in protect:
                    _remove(p)
                    removed.append(name)
        return removed
