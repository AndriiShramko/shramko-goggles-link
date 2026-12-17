"""Test-only helpers for the analog channel: Ed25519 key pairs made for the tests, a signer, a channel builder in the
contract's canonical form and a fake urlopen. Nothing here is a production key: the seeds below are sha256 of a fixed
label, the program never trusts them (gui/analog_channel.TRUSTED_KEYS holds only the contract's public keys); tests
hand them to ChannelStore(keys=...) under the production key names so the mainpc/laptop rule is exercised.
"""
from __future__ import annotations

import copy
import functools
import hashlib
import io
import json
import stat
import urllib.error
import zipfile
from pathlib import Path

from gui import _ed25519 as ed

ADB = '37.0.3-16887417'            # the bundled adb's version the fake channel names (`adb_version`)
FAKE_CLI = Path(__file__).with_name('fake_pkg') / 'analog_cli.py'
PKG_ROOT = 'analog-v0.5.1-alpha/v0.5.1/'
ENTRY = PKG_ROOT + 'analog_cli.py'
PREFIX = b'shramko-analog-channel/1\n'
REL = 'https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/download/'
RAW = 'https://raw.githubusercontent.com/AndriiShramko/shramko-analog-fpv-link/channel/analog-channel.json'
JSD = 'https://cdn.jsdelivr.net/gh/AndriiShramko/shramko-analog-fpv-link@channel/analog-channel.json'


def seed(label):
    return hashlib.sha256(b'shramko-goggles-link analog TEST key, never trusted by the program: ' +
                          label.encode()).digest()


def _encodepoint(p):
    x, y = p
    return (y | ((x & 1) << 255)).to_bytes(32, 'little')


def _expand(sk):
    h = hashlib.sha512(sk).digest()
    a = int.from_bytes(h[:32], 'little')
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:]


@functools.lru_cache(maxsize=None)
def public(label):
    a, _ = _expand(seed(label))
    return _encodepoint(ed._scalarmult(ed._B, a))


def sign(label, msg):
    a, prefix = _expand(seed(label))
    pk = public(label)
    r = int.from_bytes(hashlib.sha512(prefix + msg).digest(), 'little') % ed._Q
    rb = _encodepoint(ed._scalarmult(ed._B, r))
    k = int.from_bytes(hashlib.sha512(rb + pk + msg).digest(), 'little') % ed._Q
    return rb + ((r + k * a) % ed._Q).to_bytes(32, 'little')


def keys():
    """The production key names bound to test keys."""
    return {'mainpc-2026-12': public('mainpc'), 'laptop-2026-12': public('laptop')}


def sha(tag):
    return hashlib.sha256(tag.encode()).hexdigest()


def version(ver, status='recommended', modes=('temporary', 'permanent'), kind='python', protocol='menu-cli/1',
            **extra):
    v = {
        'version': ver, 'status': status, 'modes': list(modes), 'colour': True,
        'zip_url': REL + ver + '/Shramko-Analog-FPV-Link-' + ver + '.zip', 'zip_size': 123456,
        'zip_sha256': sha(ver),
        'entry': {'kind': kind, 'path': (ENTRY if kind == 'python' else '_oneclick/launcher.ps1'),
                  'protocol': protocol},
        'min_ggl_version': '1.7.1', 'headline': 'Colour analog ' + ver, 'status_text': 'Bench tested.',
        'limits': ['Bench only.'], 'notes_url': 'https://github.com/AndriiShramko/shramko-analog-fpv-link/'
                                                'releases/tag/' + ver,
        'adb_version': '37.0.3-16887417', 'writes': ['/vendor/tinkerglass', '/data/tinkerglass'],
    }
    v.update(extra)
    return v


def firmwares():
    return [
        {'name': '01.00.1600', 'incremental': '38460', 'versions': [
            version('v0.5.1-alpha'),
            version('v0.5.2-alpha', status='test', modes=['temporary']),
        ]},
        {'name': '01.00.1400', 'incremental': '32055', 'versions': [
            version('v0.4.2-alpha', modes=['temporary'], kind='powershell', protocol='oneclick/1'),
            version('v0.3.1-alpha', status='old', modes=['temporary'], kind='powershell', protocol='oneclick/1'),
        ]},
    ]


def channel(serial=5, fws=None, contract=1, **top):
    doc = {'type': 'shramko-analog-channel', 'contract': contract, 'serial': serial,
           'published': '2026-12-13T15:00:00Z', 'firmwares': copy.deepcopy(fws if fws is not None else firmwares())}
    doc.update(top)
    return doc


def dump(doc):
    """The contract's canonical form: ASCII, keys sorted, one-space indent."""
    return (json.dumps(doc, sort_keys=True, indent=1, ensure_ascii=True) + '\n').encode('ascii')


def signed(doc_or_bytes, label='mainpc', prefix=PREFIX):
    data = doc_or_bytes if isinstance(doc_or_bytes, bytes) else dump(doc_or_bytes)
    return data, sign(label, prefix + data)


def package_files():
    """{member name: bytes} of the fake menu-cli/1 package: the fake CLI, a stand-in menu module, a README and the
    package's own SHA256SUMS.txt, under the real zip's root folder."""
    files = {'analog_cli.py': FAKE_CLI.read_bytes(), 'README.md': b'Fake analog package for the tests only.\n',
             'menu/orchestrator/analog_menu.py': b'# fake: the real package has the menu logic here\n'}
    sums = ''.join('%s *%s\n' % (hashlib.sha256(b).hexdigest(), n) for n, b in sorted(files.items()))
    files['SHA256SUMS.txt'] = sums.encode('ascii')
    return {PKG_ROOT + n: b for n, b in files.items()}


def member(name, mode=0o100644):
    """A ZipInfo that keeps `name` exactly as given (ZipInfo would turn a backslash into '/' on Windows)."""
    zi = zipfile.ZipInfo('x', date_time=(2026, 12, 13, 0, 0, 0))
    zi.filename = zi.orig_filename = name
    zi.compress_type = zipfile.ZIP_DEFLATED
    zi.external_attr = (mode << 16) | (0x10 if stat.S_ISDIR(mode) else 0)
    zi.create_system = 3
    return zi


def make_zip(files=None, extra=()):
    """Zip bytes of `files` ({name: bytes}, default package_files()) plus `extra` [(ZipInfo or name, bytes)]."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        for name, data in list((files if files is not None else package_files()).items()) + list(extra):
            z.writestr(name if isinstance(name, zipfile.ZipInfo) else member(name), data)
    return buf.getvalue()


def zip_url(ver='v0.5.1-alpha'):
    return REL + ver + '/Shramko-Analog-FPV-Link-' + ver + '.zip'


def offer(data, ver='v0.5.1-alpha', entry=ENTRY, **extra):
    """A runnable offer as ChannelView.for_goggles gives it, for zip bytes `data` (package tests without a channel)."""
    o = {'version': ver, 'zip_url': zip_url(ver), 'zip_size': len(data),
         'zip_sha256': hashlib.sha256(data).hexdigest(),
         'entry': {'kind': 'python', 'path': entry, 'protocol': 'menu-cli/1'}, 'adb_version': ADB,
         'writes': ['/vendor/tinkerglass', '/data/tinkerglass'], 'key': 'e3t_zv902/38460', 'runnable': True,
         'startable': True, 'cards': ['temporary', 'permanent'], 'can_download': True}
    o.update(extra)
    return o


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class FakeNet:
    """urlopen stand-in: `routes` maps a URL to bytes or an exception; anything else answers HTTP 404. Records every
    URL asked for."""

    def __init__(self, routes=None):
        self.routes = dict(routes or {})
        self.calls = []

    def serve(self, host_url, data, sig):
        self.routes[host_url] = data
        self.routes[host_url + '.sig'] = sig

    def __call__(self, url, timeout=None, **kw):
        url = getattr(url, 'full_url', url)
        self.calls.append(url)
        got = self.routes.get(url)
        if got is None:
            raise urllib.error.HTTPError(url, 404, 'Not Found', None, None)
        if isinstance(got, BaseException):
            raise got
        return _Resp(got)
