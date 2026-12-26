"""The analog package and the Startable rule (1.7.1 spec A0, A7 "Package" and "Startable"): download cap, size, sha256,
member rules, `<sha>.partial`, per-file hash list, re-verify before a run, keep-installed, the built-in allowlists.
No network (a fake urlopen), no adb, no goggles; every file goes under pytest's tmp_path. The zips are built in
memory from tests/fixtures/analog (the fake menu-cli/1 package); the one child process is that fake CLI."""
import hashlib
import importlib.util
import io
import json
import os
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from gui import analog_channel as ch

_KIT = Path(__file__).parent / 'fixtures' / 'analog' / 'channel_kit.py'
_spec = importlib.util.spec_from_file_location('analog_channel_kit', _KIT)
kit = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(kit)

T0 = 1_800_000_000.0
G3 = 'e3t_zv902'
REPO = Path(__file__).resolve().parents[1]


def _view(doc=None, adb=kit.ADB, withdrawn=(), source='online'):
    """A ChannelView over a validated (unsigned: no Ed25519 here) channel, checked online just now."""
    channel = ch.validate(doc if doc is not None else kit.channel(serial=5), 'mainpc-2026-12')
    return ch.ChannelView(source, channel, None, validated_at=T0, now=T0, withdrawn=withdrawn, ggl_version='1.7.1',
                          adb_version=adb)


def _files(root):
    return sorted(p.relative_to(root).as_posix() for p in Path(root).rglob('*') if p.is_file())


def _pkg(tmp_path, data=None, **offer_kw):
    """(store, net, offer, data) with the zip served at its release URL."""
    data = kit.make_zip() if data is None else data
    o = kit.offer(data, **offer_kw)
    net = kit.FakeNet({o['zip_url']: data})
    return ch.PackageStore(tmp_path / 'pkgs', urlopen=net), net, o, data


# -- Startable ---------------------------------------------------------------------------------------------------------
def test_38460_entry_is_startable_with_both_cards():
    g = _view().for_goggles(G3, '38460')
    assert g['main']['cards'] == ['temporary', 'permanent'] and g['main']['startable'] is True
    assert g['main']['runnable'] is True and g['main']['why_not'] == []


@pytest.mark.parametrize('case, why', [
    ('writes_system', 'writes'), ('writes_none', 'writes'), ('writes_dotdot', 'writes'), ('writes_reboot', 'writes'),
    ('writes_other_cache_file', 'writes'), ('adb_36', 'adb_version'), ('adb_unknown', 'adb_version'),
    ('powershell', 'protocol'), ('entry_other_script', 'entry'), ('entry_dotdot', 'entry'),
])
def test_entry_outside_the_builtin_lists_gets_no_start_and_no_keep(case, why):
    v = kit.version('v0.5.1-alpha')
    adb = kit.ADB
    if case == 'writes_system':
        v['writes'] = ['/system/bin/x']
    elif case == 'writes_none':
        v['writes'] = []
    elif case == 'writes_dotdot':
        v['writes'] = ['/data/tinkerglass/../../system/bin']
    elif case == 'writes_reboot':
        v['writes'] = ['/data/local/tmp/reboot.sh']
    elif case == 'writes_other_cache_file':
        v['writes'] = ['/vendor/tinkerglass', '/cache/recovery/command']    # /cache/upgrade_test/ is a folder now
    elif case == 'adb_36':
        v['adb_version'] = '36.0.0'
    elif case == 'adb_unknown':
        adb = None
    elif case == 'powershell':
        v['entry'] = {'kind': 'powershell', 'path': 'x/_oneclick/launcher.ps1', 'protocol': 'menu-cli/1'}
    elif case == 'entry_other_script':
        v['entry']['path'] = kit.PKG_ROOT + 'other.py'
    elif case == 'entry_dotdot':
        v['entry']['path'] = '../analog_cli.py'
    doc = kit.channel(fws=[{'name': '01.00.1600', 'incremental': '38460', 'versions': [v]}])
    main = _view(doc, adb=adb).for_goggles(G3, '38460')['main']
    assert main['headline'] and why in main['why_not']                    # listed with its texts
    assert main['cards'] == [] and main['startable'] is False and main['runnable'] is False
    assert _view(doc, adb=adb).maintenance_entry(G3, '38460') is None     # not even status/remove through it


def test_permanent_on_32055_gives_try_only():
    v = kit.version('v0.5.9-alpha', modes=['temporary', 'permanent'])
    doc = kit.channel(fws=[{'name': '01.00.1400', 'incremental': '32055', 'versions': [v]}])
    main = _view(doc).for_goggles(G3, '32055')['main']
    assert main['cards'] == ['temporary'] and main['startable'] is True    # no Keep outside PERMANENT_KEYS
    assert ch.PERMANENT_KEYS == {'e3t_zv902/38460'}


def test_32055_oneclick_is_listed_without_any_card():
    g = _view().for_goggles(G3, '32055')
    assert g['main']['entry']['protocol'] == 'oneclick/1' and g['main']['headline']
    assert g['main']['cards'] == [] and 'protocol' in g['main']['why_not']


def test_builtin_lists_are_the_spec_lists():
    assert ch.WRITES_ALLOWED_DIRS == ('/vendor/tinkerglass', '/data/tinkerglass', '/data/vendor/tinkerglass',
                                      '/data/local/tmp', '/cache/upgrade_test', '/mnt/media_rw/sdcard0/DCIM',
                                      '/data/shramko-analog')
    assert ch.WRITES_ALLOWED_FILES == ('/tmp/odji_rows.shm',)       # lead decisions 6a item 5 and 13.12 (6b-1)
    for bad in ('/system', '/system/bin/sh', '/dev/block/by-name/boot', '/vendor/tinkerglassX', '/vendor',
                '/cache', '/cache/upgrade_testX', 'vendor/tinkerglass', '/data//tinkerglass', '/vendor/tinkerglass//',
                '/data/tinkerglass/bootloader.img', '/data/local/tmp/radio', '\\vendor\\tinkerglass', '/',
                '/mnt/media_rw/sdcard0', '/mnt/media_rw/sdcard0/DCIMX', '/tmp', '/tmp/other', '/tmp/odji_rows.shm/'):
        assert ch.write_allowed(bad) is False, bad
    for good in ('/vendor/tinkerglass', '/vendor/tinkerglass/current/bin/tgd', '/data/local/tmp/shramko-analog-menu',
                 '/cache/upgrade_test/upgrade_info', '/cache/upgrade_test', '/cache/upgrade_test/', '/vendor/tinkerglass/',
                 '/mnt/media_rw/sdcard0/DCIM/100MEDIA/a.mp4', '/tmp/odji_rows.shm'):
        assert ch.write_allowed(good) is True, good


def test_analog_backup_folder_is_allowed_and_only_that_folder():
    # analog v0.5.2-alpha keeps its backup in /data/shramko-analog (root, 0700; lead decision D1 14.12, in place of
    # /data/local/shramko-analog): that folder and what is under it, never a sibling that only starts with the same
    # name, never /data itself, never the old /data/local/shramko-analog
    for good in ('/data/shramko-analog', '/data/shramko-analog/', '/data/shramko-analog/backup.tar'):
        assert ch.write_allowed(good) is True, good
    for bad in ('/data/shramko-analog-x', '/data/shramko-analogx', '/data/shramko-analog-x/a', '/data', '/data/',
                '/data/shramko', '/data/shramko-analog/../tmp2', '/data/shramko-analog/radio',
                '/data/local/shramko-analog', '/data/local/shramko-analog/', '/data/local/shramko-analog/backup.tar',
                '/data/local', '/data/local/'):
        assert ch.write_allowed(bad) is False, bad
    assert ch.writes_ok(['/vendor/tinkerglass/', '/data/shramko-analog/']) is True
    assert ch.writes_ok(['/data/shramko-analog-x/']) is False
    assert ch.writes_ok(['/data/local/shramko-analog/']) is False


def test_d11_no_declared_write_names_a_goggles_link_file_in_data_local_tmp():
    # lead decision D11 (14.12 (2)): inside /data/local/tmp, a declared write never names one of our own files
    import deploy_goggles3 as dg
    assert ch.GGL_TMP_FILES == frozenset(dg.OUR_TMP_FILES) and dg.TMP == ch.GGL_TMP     # the copy is the deploy list
    for name in dg.OUR_TMP_FILES:
        for p in ('/data/local/tmp/' + name, '/data/local/tmp/' + name + '/', '/data/local/tmp/sub/' + name):
            assert ch.write_allowed(p) is (p in ch.GGL_TMP_ANALOG), p                  # D16: the one exception
            assert ch.writes_ok(['/vendor/tinkerglass/', p]) is (p in ch.GGL_TMP_ANALOG), p
    # natartos_watchdog.state: D16 (14.12 (3)) allows the analog package that one file by exact name, nothing else
    assert ch.GGL_TMP_ANALOG == {'/data/local/tmp/natartos_watchdog.state'}
    for p in ('/data/local/tmp/natartos_watchdog.state/', '/data/local/tmp/sub/natartos_watchdog.state',
              '/data/local/tmp/natartos_watchdog.state.tmp', '/data/local/tmp/natartos_watchdog.state.b64'):
        assert ch.write_allowed(p) is False, p
    for good in ('/data/local/tmp/', '/data/local/tmp/shramko-v04/', '/data/local/tmp/analog.log',
                 '/data/local/tmp/natartos_watchdog.state.x', '/data/local/tmp/eyepiece.logs', '/data/tinkerglass/natartos.log'):
        assert ch.write_allowed(good) is True, good


def test_review_7m_every_name_goggles_link_writes_in_data_local_tmp_is_refused():
    # review 7m: D11 holds for every file of ours in /data/local/tmp, not only OUR_TMP_FILES. The sources that write
    # there (launcher, orchestrator, the goggles-side scripts and binaries we push) are swept for each name
    import re
    import deploy_goggles3 as dg
    import n3_adb
    from orchestrator import tg_coexist
    root = Path(__file__).resolve().parents[1]
    files = [root / 'shramko_goggles_link.py', *sorted((root / 'orchestrator').glob('*.py'))]
    files += sorted(p for d in ('goggles-mods/dist', 'goggles-mods/dist-n3') for p in (root / d).iterdir() if p.is_file())
    name = r'([A-Za-z0-9._-]+)(?![A-Za-z0-9._\[-])'
    pat = re.compile(r"(?:/data/local/tmp/|\{TMP\}/|TMP \+ '/|'%s/|push_script\(')" + name)
    found = set()
    for f in files:
        found |= set(pat.findall(f.read_bytes().decode('latin-1')))
    # 'trip_point_': tinkerglass_mode.Health reads '%s/trip_point_%d_temp' % (thermal zone, j) under /sys/class/thermal
    # (a read, never /data/local/tmp); the '%s/' alternative of the sweep catches it since the #397 merge (train 1.8.0)
    # 'odji': OpenN3Display's folder on an N3, only read (n3_screen.ANALOG_IDLE_CHECK: does its Analog run?)
    found -= {'%s.b64', 'trip_point_', 'odji'}
    # 181-n3 (bug B-063): usb_adb.sh / stock_usb.sh are gone with the composition switch, so the sweep
    # no longer sees them; the two stop scripts remain. Review 39 round 2: the eyepiece_bridge push went
    # with the OpenN3Display transport, so that name is no longer in the sources; the N3 picture now uses
    # its own folder shramko-n3 (n3_video0.DEVICE_SCRATCH), which the sweep sees and must pin as ours.
    seen = {'natartos_tg_paused', 'natartos_inject.pid', '.ggl_probe_',
            'stop_root.sh', 'stop_revert.sh', 'natartos_watchdog.state', 'shramko-n3'}
    assert seen <= found, seen - found                  # the sweep sees the names the review named, and the N3 scripts
    for n in sorted(found | set(dg.OUR_TMP_FILES)):
        for p in ('/data/local/tmp/' + n, '/data/local/tmp/' + n + '/', '/data/local/tmp/' + n + '.tmp',
                  '/data/local/tmp/' + n + '.b64', '/data/local/tmp/sub/' + n):
            assert ch.write_allowed(p) is (p in ch.GGL_TMP_ANALOG), p      # D16: natartos_watchdog.state, the file
            assert ch.writes_ok(['/vendor/tinkerglass/', p]) is (p in ch.GGL_TMP_ANALOG), p
    # each name pinned against its source constant
    assert tg_coexist.MARKER == ch.GGL_TMP + '/natartos_tg_paused' and dg.INJECT_PID == ch.GGL_TMP + '/natartos_inject.pid'
    # review 39 round 2: the N3 picture path no longer pushes eyepiece_bridge over adb-reverse; it pushes
    # its own receiver into shramko-n3 over the stock-RNDIS command channel. Pin that our folder is refused
    # as a write target for the analog package (D11 name + decision 5 deny dir cover the folder and its files).
    assert ch.write_allowed('/data/local/tmp/shramko-n3') is False
    assert ch.write_allowed('/data/local/tmp/shramko-n3/n3_video0_rx') is False
    assert f'{dg.TMP}/.ggl_probe_$$' in dg.TMP_PROBE and n3_adb.TMP == ch.GGL_TMP
    # 181-n3 (bug B-063): n3_adb dropped the composition-switch scripts (usb_adb.sh / stock_usb.sh);
    # it now pushes only the two stop scripts, both inside the temp allowlist.
    assert {'stop_root.sh', 'stop_revert.sh'} <= ch.GGL_TMP_MORE
    for bad in ('/data/local/tmp/.ggl_probe_123', '/data/local/tmp/.ggl_probe_123.m',
                '/data/local/tmp/natartos_watchdog.sh.tmp', '/data/local/tmp/stop_root.sh.b64',
                '/data/local/tmp/stop_root.sh.out', '/data/local/tmp/stop_revert.sh.out',
                '/data/local/tmp/stop_revert.log'):
        assert ch.write_allowed(bad) is False, bad
    for good in ('/data/local/tmp/', '/data/local/tmp/tg.tmp', '/data/local/tmp/eyepiece_bridge2',
                 '/data/local/tmp/x.ggl_probe_', '/data/local/tmp/natartos_tg_paused.x', '/data/local/tmp/analog.b64'):
        assert ch.write_allowed(good) is True, good


def test_write_allowed_refuses_the_n3_receiver_folder_and_everything_in_it():
    # Lead decision 5 (review 39): the analog package must never write into or delete from the folder the
    # N3 picture path owns. write_allowed refuses the folder itself and every path under it (the receiver,
    # its log, any nested or suffixed name), using the real folder constant n3_video0 ships.
    import n3_video0
    scratch = n3_video0.DEVICE_SCRATCH                       # /data/local/tmp/shramko-n3
    assert scratch == '/data/local/tmp/shramko-n3'
    for p in (scratch, scratch + '/', scratch + '/n3_video0_rx', scratch + '/v0.log',
              scratch + '/sub/anything', scratch + '.tmp', scratch + '.b64'):
        assert ch.write_allowed(p) is False, p
        assert ch.writes_ok(['/vendor/tinkerglass/', p]) is False, p


def test_run_reporting_a_write_outside_writes_is_not_as_declared():
    writes = ['/vendor/tinkerglass', '/data/tinkerglass']
    assert ch.wrote_as_declared(writes, ['/vendor/other']) is False
    assert ch.wrote_as_declared(writes, ['/cache/upgrade_test/upgrade_info']) is False   # allowed, but not declared
    assert ch.wrote_as_declared(writes, ['/vendor/tinkerglass/current/bin/tgd', '/data/tinkerglass']) is True
    assert ch.wrote_as_declared(writes, None) is True                   # nothing reported: nothing to compare
    assert ch.wrote_as_declared(writes, '/vendor/other') is False


def test_adb_version_is_read_from_adb_version_output():
    out = ('Android Debug Bridge version 1.0.41\r\nVersion 37.0.3-16887417\r\n'
           'Installed as C:\\Users\\x\\AppData\\Local\\ShramkoGogglesLink\\tools\\adb.exe\r\n')
    assert ch.parse_adb_version(out) == kit.ADB
    assert ch.parse_adb_version('error: no adb') is None and ch.parse_adb_version(None) is None


# -- the package -------------------------------------------------------------------------------------------------------
def test_download_unpack_and_list(tmp_path):
    store, net, o, data = _pkg(tmp_path)
    pkg = store.prepare(o)
    assert net.calls == [o['zip_url']]
    assert pkg.sha256 == o['zip_sha256'] and pkg.version == 'v0.5.1-alpha'
    assert pkg.entry == pkg.folder / 'analog-v0.5.1-alpha' / 'v0.5.1' / 'analog_cli.py' and pkg.entry.is_file()
    assert _files(pkg.folder) == sorted(kit.package_files())
    lst = json.loads((store.dir / (pkg.sha256 + '.files.json')).read_text(encoding='ascii'))
    assert lst['files'] == {n: hashlib.sha256(b).hexdigest() for n, b in kit.package_files().items()}
    assert not (store.dir / (pkg.sha256 + '.partial')).exists()
    assert (store.dir / 'zips' / (pkg.sha256 + '.zip')).read_bytes() == data
    assert store.prepare(o) == pkg and net.calls == [o['zip_url']]     # from the cache: no second download


@pytest.mark.parametrize('case, why', [('prefix', 'url'), ('size', 'size'), ('sha256', 'sha256'),
                                       ('entry_missing', 'entry')])
def test_bad_download_is_refused_before_unzip(tmp_path, case, why):
    data = kit.make_zip()
    extra = {'prefix': {'zip_url': 'https://example.com/AndriiShramko/shramko-analog-fpv-link/releases/download/'
                                   'v0.5.1-alpha/x.zip'},
             'size': {'zip_size': len(data) - 1},
             'sha256': {'zip_sha256': hashlib.sha256(data + b'x').hexdigest()},
             'entry_missing': {'entry': {'kind': 'python', 'path': 'analog-v0.5.1-alpha/analog_cli.py',
                                         'protocol': 'menu-cli/1'}}}[case]
    o = kit.offer(data, **extra)
    net = kit.FakeNet({kit.zip_url(): data, o['zip_url']: data})
    store = ch.PackageStore(tmp_path / 'pkgs', urlopen=net)
    with pytest.raises(ch.PackageError) as e:
        store.prepare(o)
    assert e.value.why == why
    assert _files(tmp_path / 'pkgs') == []
    if case == 'prefix':
        assert net.calls == []


def test_download_stops_at_size_plus_one(tmp_path):
    data = kit.make_zip()
    o = kit.offer(data)
    read = []

    class Endless(io.BytesIO):
        def read(self, n=-1):
            b = super().read(n)
            read.append(len(b))
            return b

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.close()

    store = ch.PackageStore(tmp_path / 'pkgs', urlopen=lambda url, timeout=None: Endless(data + bytes(1 << 20)),
                            chunk=4096)
    with pytest.raises(ch.PackageError) as e:
        store.prepare(o)
    assert e.value.why == 'size' and sum(read) == len(data) + 1
    assert _files(tmp_path / 'pkgs') == []


def _bad_member_zip(case):
    R = kit.PKG_ROOT
    plain = {'dotdot': '../evil.py', 'dotdot_inner': R + 'x/../../evil.py', 'dot': R + './x.py', 'absolute': '/x.py',
             'drive': 'C:/x.py', 'drive_relative': 'C:x.py', 'backslash': R + 'menu\\x.py', 'colon': R + 'a:b.py',
             'trailing_dot': R + 'dir./x.py', 'trailing_space': R + 'dir /x.py', 'con': R + 'CON',
             'nul_ext': R + 'nul.txt', 'aux_dir': R + 'aux/x.py', 'com1': R + 'COM1.py', 'lpt9': R + 'lpt9',
             'case_duplicate': R + 'readme.MD', 'file_and_folder': R + 'README.md/x.txt', 'control': R + 'a\x01.py',
             'empty_part': R + 'menu//x.py'}
    if case in plain:
        return kit.make_zip(extra=[(plain[case], b'x')])
    if case == 'symlink':
        return kit.make_zip(extra=[(kit.member(R + 'link', mode=0o120777), b'/etc/passwd')])
    if case == 'unicode_path_field':
        zi = kit.member(R + 'u.txt')
        zi.extra = struct.pack('<HHB', 0x7075, 1, 1)
        return kit.make_zip(extra=[(zi, b'x')])
    if case == 'local_name_differs':
        return kit.make_zip(extra=[(R + 'zzzz_local.txt', b'x')]).replace(b'zzzz_local.txt', b'zzz/_local.txt', 1)
    if case == 'zip_bomb':
        return kit.make_zip(extra=[(R + 'zeros.bin', bytes(3_000_000))])
    raise AssertionError(case)


BAD_MEMBERS = ['dotdot', 'dotdot_inner', 'dot', 'absolute', 'drive', 'drive_relative', 'backslash', 'colon',
               'trailing_dot', 'trailing_space', 'con', 'nul_ext', 'aux_dir', 'com1', 'lpt9', 'case_duplicate',
               'file_and_folder', 'control', 'empty_part', 'symlink', 'unicode_path_field', 'local_name_differs',
               'zip_bomb']


@pytest.mark.parametrize('case', BAD_MEMBERS)
def test_each_bad_member_refuses_the_zip_and_writes_nothing(tmp_path, case):
    store, net, o, _data = _pkg(tmp_path, _bad_member_zip(case))
    with pytest.raises(ch.PackageError) as e:
        store.prepare(o)
    assert e.value.why in (('zip',) if case == 'zip_bomb' else ('member', 'zip')), e.value
    assert net.calls == [o['zip_url']]
    assert _files(tmp_path / 'pkgs') == []


def test_member_rules_name_by_name():
    for name in ('a/b.py', 'a/', 'menu/orchestrator/analog_menu.py', 'CONFIG.txt', 'com10.py', 'x.d/y'):
        assert ch.member_problem(name) is None, name
    for name in ('', '..', 'a/../b', '/a', 'c:a', 'a\\b', 'a:b', 'a./b', 'a /b', 'con', 'Con.txt', 'NUL', 'prn.x.y',
                 'COM\u00b9', 'a//b', 'CONOUT$', 'a?b', 'a*b', 'a"b', 'a<b', 'a|b', 'x' * 241):
        assert ch.member_problem(name) is not None, name


def test_crash_at_member_3_next_run_unpacks_again(tmp_path, monkeypatch):
    store, net, o, _data = _pkg(tmp_path)
    real_open = zipfile.ZipFile.open
    calls = []

    def flaky_open(self, name, *a, **k):
        calls.append(name)
        if len(calls) == 3:
            raise OSError('disk went away at member 3')
        return real_open(self, name, *a, **k)

    monkeypatch.setattr(zipfile.ZipFile, 'open', flaky_open)
    with pytest.raises(ch.PackageError) as e:
        store.prepare(o)
    assert e.value.why == 'unpack' and not (store.dir / o['zip_sha256']).exists()
    monkeypatch.setattr(zipfile.ZipFile, 'open', real_open)
    pkg = store.prepare(o)
    store.verify(pkg.sha256)
    assert _files(pkg.folder) == sorted(kit.package_files())
    assert net.calls == [o['zip_url']]                                  # unpacked again from the kept zip
    assert not (store.dir / (pkg.sha256 + '.partial')).exists()


@pytest.mark.parametrize('case', ['edited_entry', 'stray_json_py', 'stray_pyc', 'stray_folder', 'missing_file'])
def test_changed_unpacked_folder_is_refused_and_unpacked_again(tmp_path, case):
    store, net, o, _data = _pkg(tmp_path)
    pkg = store.prepare(o)
    if case == 'edited_entry':
        pkg.entry.write_bytes(b'import os; os.system("evil")\n')
    elif case == 'stray_json_py':
        (pkg.entry.parent / 'json.py').write_text('raise SystemExit("planted")\n', encoding='ascii')
    elif case == 'stray_pyc':
        (pkg.entry.parent / '__pycache__').mkdir()
        (pkg.entry.parent / '__pycache__' / 'analog_cli.cpython-313.pyc').write_bytes(b'\0' * 16)
    elif case == 'stray_folder':
        (pkg.folder / 'json').mkdir()
    elif case == 'missing_file':
        (pkg.entry.parent / 'README.md').unlink()
    with pytest.raises(ch.PackageError) as e:
        store.verify(pkg.sha256)
    assert e.value.why == 'hash'
    again = store.prepare(o)                                            # before a run: never the changed folder
    store.verify(again.sha256)
    assert again.entry.read_bytes() == kit.package_files()[kit.ENTRY]
    assert _files(again.folder) == sorted(kit.package_files())
    assert not (again.folder / 'json').exists() and not (again.entry.parent / '__pycache__').exists()
    assert net.calls == [o['zip_url']] and any('unpacking it again' in ln for ln in store.log)


def test_changed_kept_zip_offline_is_refused(tmp_path):
    store, net, o, data = _pkg(tmp_path)
    pkg = store.prepare(o)
    changed = bytearray(data)
    changed[len(data) // 2] ^= 0xFF
    (store.dir / 'zips' / (pkg.sha256 + '.zip')).write_bytes(bytes(changed))
    pkg.entry.write_bytes(b'edited\n')
    net.routes.clear()                                                  # offline: the zip cannot come again
    with pytest.raises(ch.PackageError) as e:
        store.prepare(o)
    assert e.value.why == 'network'
    assert not (store.dir / 'zips' / (pkg.sha256 + '.zip')).exists()


def test_withdrawn_or_texts_only_lists_never_download(tmp_path):
    data = kit.make_zip()
    good = kit.offer(data)
    net = kit.FakeNet({good['zip_url']: data})
    store = ch.PackageStore(tmp_path / 'pkgs', urlopen=net)
    # an offer taken before a newer channel withdrew its sha256 (sticky set): refused
    with pytest.raises(ch.PackageError) as e:
        store.prepare(good, view=_view(withdrawn={good['zip_sha256']}))
    assert e.value.why == 'not_allowed'
    # the built-in copy (both hosts failed) lists a version this PC never fetched: texts only, no download
    builtin = _view(source='builtin').for_goggles(G3, '38460')['main']
    assert builtin['runnable'] is False and 'download' in builtin['why_not']
    with pytest.raises(ch.PackageError):
        store.prepare(builtin, view=_view(source='builtin'))
    for not_runnable in (dict(good, runnable=False), dict(good, runnable='yes'), None):
        with pytest.raises(ch.PackageError):
            store.prepare(not_runnable)
    assert net.calls == [] and _files(tmp_path / 'pkgs') == []


def test_cleanup_keeps_installing_packages_and_they_run_offline(tmp_path):
    a_data = kit.make_zip()
    b_data = kit.make_zip(extra=[(kit.PKG_ROOT + 'b.txt', b'b')])
    a, b = kit.offer(a_data), kit.offer(b_data, ver='v0.5.2-alpha')
    net = kit.FakeNet({a['zip_url']: a_data, b['zip_url']: b_data})
    store = ch.PackageStore(tmp_path / 'pkgs', urlopen=net)
    store.prepare(a)
    store.prepare(b)
    store.mark_installed(a, when=T0)
    (store.dir / (b['zip_sha256'] + '.partial')).mkdir()               # a cut unpack
    removed = store.cleanup(keep=())
    assert sorted(removed) == sorted([b['zip_sha256'], b['zip_sha256'] + '.files.json',
                                      b['zip_sha256'] + '.partial', b['zip_sha256'] + '.zip'])
    assert store.installed()[a['zip_sha256']]['entry']['path'] == kit.ENTRY
    net.routes.clear()
    pkg = store.prepare_installed(a['zip_sha256'])                      # the way out, offline
    assert pkg.entry.is_file() and pkg.version == 'v0.5.1-alpha'
    with pytest.raises(ch.PackageError) as e:
        store.prepare_installed(b['zip_sha256'])
    assert e.value.why == 'missing'
    assert store.cleanup(keep=()) == [] and store.prepare_installed(a['zip_sha256']) == pkg


def test_fake_package_cli_speaks_menu_cli_1(tmp_path):
    """The fake package the runner tests use: final JSON line, exit codes, nothing written into the package."""
    store, _net, o, _data = _pkg(tmp_path)
    pkg = store.prepare(o)
    env = {k: v for k, v in os.environ.items() if not k.startswith('FAKE_ANALOG_')}
    env['FAKE_ANALOG_GOGGLES'] = str(tmp_path / 'goggles.json')

    def run(*args):
        r = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(pkg.entry), *args, '--json',
                            '--lock', str(tmp_path / 'analog.lock'), '--out', str(tmp_path / 'runs' / args[0])],
                           capture_output=True, text=True, env=env, timeout=60)
        return r.returncode, json.loads(r.stdout.strip().splitlines()[-1])

    rc, res = run('status', '--expect-incremental', '38460', '--label', 'gl-1')
    assert rc == 0 and res['ok'] is True and res['code'] == 'done' and res['state'] == 'not_installed'
    assert set(res) >= {'contract', 'protocol', 'version', 'verb', 'ok', 'code', 'text', 'state', 'run_dir',
                        'result', 'tinkerglass_usb', 'stock_now', 'needs_power_cycle', 'firmware', 'label'}
    assert res['tinkerglass_usb'] == {'now': False, 'at_power_on': False} and res['protocol'] == 'menu-cli/1'
    assert run('try')[0] == 2 and run('try')[1]['code'] == 'needs_risk'
    rc, res = run('try', '--accept-risk', '--expect-incremental', '32055')
    assert rc == 3 and res['code'] == 'wrong_device'
    rc, res = run('install', '--accept-risk', '--no-service-mode')
    assert rc == 0 and res['state'] == 'on_at_power_on' and res['tinkerglass_usb']['at_power_on'] is True
    assert ch.wrote_as_declared(['/vendor/tinkerglass', '/data/tinkerglass', '/cache/upgrade_test/upgrade_info'],
                                res['result']['wrote'])
    store.verify(pkg.sha256)                                            # the CLI wrote nothing into the package
    assert not (tmp_path / 'analog.lock').exists()


def test_nothing_is_written_outside_the_test_temp_dir(tmp_path, monkeypatch):
    def git_status():
        return subprocess.run(['git', '-C', str(REPO), 'status', '--porcelain', '--untracked-files=all'],
                              capture_output=True, text=True).stdout

    before = git_status()
    elsewhere = tmp_path / 'elsewhere'
    for var in ('LOCALAPPDATA', 'APPDATA', 'TEMP', 'TMP', 'USERPROFILE', 'HOME'):
        (elsewhere / var).mkdir(parents=True)
        monkeypatch.setenv(var, str(elsewhere / var))
    store, net, o, _data = _pkg(tmp_path)
    pkg = store.prepare(o)
    pkg.entry.write_bytes(b'edited\n')
    store.prepare(o)
    store.mark_installed(o)
    store.cleanup(keep=())
    store.prepare_installed(o['zip_sha256'])
    with pytest.raises(ch.PackageError):
        ch.PackageStore(tmp_path / 'pkgs2', urlopen=net).prepare(kit.offer(_bad_member_zip('dotdot')))
    assert str(ch.default_packages_dir()).startswith(str(elsewhere))
    assert _files(elsewhere) == []
    assert all(str(p).startswith(str(tmp_path)) for p in (store.dir, pkg.folder, pkg.entry))
    assert git_status() == before
