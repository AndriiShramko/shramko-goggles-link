"""Lane 190, H3b: --uninstall removes only the files this program shipped from /vendor/natartos, natartos' own folder.

What is proven here, against the goggles model of test_fix_tmp_order and a real shell; no device is touched:
- receiver_files.FILES holds every name and hash of every released version (read from the git tags);
- uninstall with only our files, with natartos' mods beside them, with a changed file of ours, with a cut upload, with
  no answer; on open and closed /data/local/tmp and beside tinkerglass (owner_tg);
- the safety steps around the removal (watchdog, remount rw, ro, its check) are in the same order as before;
- the two commands do in a POSIX shell what the model says.
"""
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import deploy_goggles3 as dg  # noqa: E402
import notices  # noqa: E402
import receiver_files as rf  # noqa: E402
import tg_coexist as tc  # noqa: E402
from fake_adb import receiver_look, shipped_files  # noqa: E402
from test_fix_tmp_order import find_sh, fresh  # noqa: E402
from test_tg_coexist_rule_e import OWNER, TgUnit  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
NO_TG = 't1=0\nt1dir=0\ntg_check=done\n'
BRIDGE = rf.DIR + '/apps/eyepiece/eyepiece_bridge'
# natartos' own files as toolya installs them (names: natartos 82f1a7d scripts/build.sh, toolya 62ad6ab)
NATARTOS = {rf.DIR + '/' + n: 'aa' * 32 for n in (
    'manifest.json', 'installed.json', 'stock/precompiled_sepolicy.orig', 'mods/mod_bg.so', 'enabled/mod_bg.so',
    'mods/hook_bitmap.so', 'apps/doom/freedoom1.wad')}


class Goggles(TgUnit):
    """A Goggles 3 whose /vendor/natartos is a set of files: every command that touches the folder acts on it, the old
    `rm -rf` too. `unread`: the look gives no complete answer. `folders`: another program's folders in it."""

    def __init__(self, tree, tg=NO_TG, unread=False, folders=(), **kw):
        super().__init__(tg, **kw)
        self.tree, self.unread, self.folders = dict(tree), unread, list(folders)
        self.handlers = [h for h in self.handlers if '/vendor/natartos' not in h[0]]

    def shell(self, cmd, check=False, timeout=60):
        if cmd == rf.LOOK:
            self.calls.append(cmd)
            return 'error: closed\n' if self.unread else receiver_look(self.tree, self.folders)
        if cmd == 'rm -rf /vendor/natartos':
            self.calls.append(cmd)
            self.tree.clear()
            return ''
        if cmd.startswith(('rm -f /vendor/natartos/', 'rmdir /vendor/natartos')):
            self.calls.append(cmd)
            for p in cmd.split(';')[0].split()[2:] if cmd.startswith('rm -f') else ():
                self.tree.pop(p, None)
            return ''
        if cmd.startswith('ls -d /vendor/natartos'):
            self.calls.append(cmd)
            return ('/vendor/natartos\n' if self.tree or self.folders else '') + 'left=done\n'
        return super().shell(cmd, check, timeout)


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.delenv('SHRAMKO_SELINUX_SCAN', raising=False)
    monkeypatch.setattr(dg, 'SESSION', fresh())
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT power-cycle')
    monkeypatch.setattr(notices, 'UNINSTALL_DONE', 'UNINSTALL-DONE-TEXT')
    monkeypatch.setattr(tc.LOCK, 'held', True)
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)


def uninstall(adb):
    lines = []
    try:
        dg.uninstall(adb, log=lines.append)
    except SystemExit as e:
        return e, lines
    return None, lines


KINDS = [pytest.param({}, id='open'), pytest.param({'closed': True}, id='closed'),
         pytest.param({'tg': OWNER, 'permissive': True}, id='beside-tinkerglass')]


# -- the list -----------------------------------------------------------------------------------------------------------
def git(*args):
    r = subprocess.run(['git', '-C', str(ROOT), *args], capture_output=True)
    return r.stdout if r.returncode == 0 else b''


def sums_of(text):
    rows = [ln.split() for ln in text.splitlines()]
    return {r[1].lstrip('*'): r[0].lower() for r in rows if len(r) == 2}


def test_the_list_holds_todays_receiver():
    sums = sums_of((ROOT / 'goggles-mods' / 'dist' / 'SHA256SUMS.txt').read_text(encoding='utf-8'))
    for name in dg.VENDOR_PAYLOAD:
        assert rf.FILES[dg.REMOTE[name]][-1] == sums[name], name
    assert set(rf.FILES) == {dg.REMOTE[n] for n in dg.VENDOR_PAYLOAD}
    assert set(rf.MARKS) == {rf.DIR + '/enabled/' + m for m in dg.MODS}
    assert set(rf.DIRS) == set(dg.OUR_DIRS)


def test_the_list_is_complete_over_every_released_version():
    """Every release tag: each file its deploy pushed to /vendor/natartos, with the hash of the file it shipped."""
    tags = git('tag', '--list', 'v*').decode().split()
    if len(tags) < 30:
        pytest.skip('no release tags in this checkout (%d)' % len(tags))
    seen = set()
    for tag in tags:
        code = git('show', f'{tag}:orchestrator/deploy_goggles3.py').decode('utf-8')
        mods = re.search(r'^MODS ?= ?\[([^\]]+)\]', code, re.M)
        names = re.findall(r"'([^']+)'", mods.group(1))
        # the literal paths of that version's deploy, less the folders
        paths = {rf.DIR + '/mods/' + n for n in names} | {
            p for p in re.findall(r"/vendor/natartos/[\w./-]*\w\.\w+|/vendor/natartos/apps/eyepiece/\w+", code)
            if not p.endswith('/')}
        for path in paths:
            assert path in rf.FILES, (tag, path)
            sha = hashlib.sha256(git('show', f'{tag}:goggles-mods/dist/{path.split("/")[-1]}')).hexdigest()
            assert sha in rf.FILES[path], (tag, path, sha)
            seen.add((path, sha))
    assert seen == {(p, h) for p, hashes in rf.FILES.items() for h in hashes}        # and nothing invented


# -- uninstall ---------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize('kw', KINDS)
def test_only_our_files_everything_goes(kw):
    adb = Goggles(shipped_files(), **kw)
    err, lines = uninstall(adb)
    assert err is None, err
    assert adb.tree == {} and 'UNINSTALL-DONE-TEXT' in lines
    assert not any('stay in the folder' in ln or 'toolya' in ln for ln in lines)


@pytest.mark.parametrize('kw', KINDS)
def test_natartos_mods_beside_ours_stay_with_what_starts_them(kw):
    adb = Goggles({**shipped_files(), **NATARTOS}, **kw)
    err, lines = uninstall(adb)
    assert err is None, err
    # our receiver, menu, overlay and their marks are gone; natartos keeps its files, the loader and the start file
    assert set(adb.tree) == {*NATARTOS, rf.LOADER, rf.START}
    said = [ln for ln in lines if 'natartos' in ln and 'stay' in ln]
    assert len(said) == 1 and '7 files' in said[0] and 'Uninstall' in said[0] and 'loader' in said[0], lines
    # its overlay and menu had been replaced by ours, which are gone: its mods show nothing until they are installed again
    assert "took the place of natartos' own" in said[0] and 'install them again with toolya' in said[0]
    assert 'UNINSTALL-DONE-TEXT' in lines
    rmdir = [c for c in adb.calls if 'rmdir ' in c][0].split('rmdir ')[1]
    assert rf.DIR + '/enabled' not in rmdir.split() and rf.DIR + '/mods' not in rmdir.split()


@pytest.mark.parametrize('kw', KINDS)
def test_a_changed_file_of_ours_stays_and_is_named(kw):
    adb = Goggles({**shipped_files(), BRIDGE: 'bb' * 32}, **kw)
    err, lines = uninstall(adb)
    assert err is None, err
    assert set(adb.tree) == {BRIDGE}
    assert sum('eyepiece_bridge' in ln and 'stays too' in ln for ln in lines) == 1, lines


def test_a_start_file_of_natartos_keeps_its_loader():
    """An inject.sh this program never shipped, ours is the loader: a start file without its loader would stop the
    goggles' own screen program and could not start it again."""
    adb = Goggles({**shipped_files(), rf.START: 'cc' * 32})
    err, _lines = uninstall(adb)
    assert err is None and set(adb.tree) == {rf.START, rf.LOADER}


def test_only_natartos_files_nothing_is_removed():
    tree = {**NATARTOS, rf.LOADER: 'dd' * 32, rf.START: 'dd' * 32}
    adb = Goggles(tree)
    err, _lines = uninstall(adb)
    assert err is None and adb.tree == tree
    assert not any(c.startswith('rm -f /vendor/') for c in adb.calls)


def test_a_cut_upload_goes():
    adb = Goggles({**shipped_files(), BRIDGE + '.tmp': 'ee' * 32})
    err, _lines = uninstall(adb)
    assert err is None and adb.tree == {}


@pytest.mark.parametrize('kw', KINDS)
def test_no_answer_removes_nothing_and_says_so(kw):
    adb = Goggles({**shipped_files(), **NATARTOS}, unread=True, **kw)
    before = dict(adb.tree)
    err, lines = uninstall(adb)
    assert isinstance(err, dg.UninstallFailed) and 'could not be read' in str(err)
    assert adb.tree == before and 'UNINSTALL-DONE-TEXT' not in lines
    assert any(c.startswith('mount -o remount,ro /vendor') for c in adb.calls)


@pytest.mark.parametrize('kw', KINDS)
def test_a_file_that_does_not_go_is_a_failure(kw, monkeypatch):
    adb = Goggles(shipped_files(), **kw)
    adb.tree = type('Stuck', (dict,), {'pop': lambda self, *a: None})(adb.tree)
    err, lines = uninstall(adb)
    assert isinstance(err, dg.UninstallFailed) and rf.START in str(err)
    assert 'UNINSTALL-DONE-TEXT' not in lines


@pytest.mark.parametrize('extra', [{}, NATARTOS])
def test_the_safety_steps_keep_their_order(extra):
    """The watchdog is started, SELinux handled, the stock screen back, /vendor rw, the removal, ro and its check, the
    stop; with natartos' mods the same order as without."""
    adb = Goggles({**shipped_files(), **extra})
    err, _lines = uninstall(adb)
    assert err is None, err
    c = adb.calls
    at = [next(i for i, x in enumerate(c) if re.search(rx, x)) for rx in (
        r'setsid sh /data/local/tmp/natartos_watchdog', r'^echo svc=', r'^mount -o remount,rw /vendor$',
        r'^rm -f /vendor/natartos/', r'^cd /data/local/tmp && rm -f', r'^mount -o remount,ro /vendor$',
        r'natartos_watchdog\.stop$')]
    assert at == sorted(at), at
    assert c[at[5] + 1] == 'mount'
    rw = [x for x in c[at[2]:at[5]] if 'natartos' in x]
    assert not any(x == rf.LOOK for x in rw)                # hashing never lengthens the writable window


def test_the_removal_is_literal_paths_only():
    for tree in (shipped_files(), {**shipped_files(), **NATARTOS}, {}):
        cmd = rf.remove_command(rf.parse(receiver_look(tree)))
        assert '*' not in cmd and ' -r' not in cmd and '-rf' not in cmd and '$' not in cmd
        first = cmd.split(';')[0].split()
        if first[0] == 'rm':
            assert first[1] == '-f' and first[2:] and all(p.startswith(rf.DIR + '/') for p in first[2:])
            order = [p for p in first[2:] if p in (rf.START, rf.LOADER)]
            assert order == [p for p in (rf.START, rf.LOADER) if p in first]    # the start file before its loader


@pytest.mark.parametrize('text', [None, '', 'garbage\n\x00\xff', 'dir=1\n', 'look=done\n', 'error: device offline\n',
                                  f'dir=1\nsha {rf.START} {"0" * 64}\nlook=done\n'])
def test_an_incomplete_answer_is_no_answer(text):
    assert rf.parse(text) is None


def test_names_in_the_line_are_short_and_clean():
    look = rf.parse(receiver_look({rf.DIR + '/mods/a b;$(x)%d.so' % i: '0' * 64 for i in range(9)}))
    line = rf.stays_line(look)
    assert '9 files' in line and 'and 4 more' in line and not re.search(r'[;$()]\S*x', line.split('stay in')[1])


# -- the two commands in a real shell --------------------------------------------------------------------------------
@pytest.mark.skipif(find_sh() is None, reason='no POSIX shell on this machine')
@pytest.mark.parametrize('extra, stay', [((), ()), (('mods/mod_bg.so', 'enabled/mod_bg.so', 'manifest.json'), None)])
def test_the_commands_in_a_real_shell(tmp_path, extra, stay):
    box = tmp_path / 'natartos'
    dist = ROOT / 'goggles-mods' / 'dist'
    here = box.as_posix()
    if re.match(r'[A-Za-z]:', here):
        here = '/' + here[0].lower() + here[2:]             # Git Bash's name of the folder
    for p in rf.FILES:
        f = box / p[len(rf.DIR) + 1:]
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes((dist / f.name).read_bytes())
    for m in [*rf.MARKS, *(rf.DIR + '/' + e for e in extra)]:
        f = box / m[len(rf.DIR) + 1:]
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b'')

    def run(cmd):
        r = subprocess.run([find_sh(), '-c', cmd.replace(rf.DIR, here)], capture_output=True, timeout=60)
        return r.stdout.decode('utf-8', 'replace').replace(here, rf.DIR)

    look = rf.parse(run(rf.LOOK))
    assert look is not None and look.there and set(look.ours) == set(rf.FILES) and look.unknown == []
    assert look.others == sorted(rf.DIR + '/' + e for e in extra)
    run(rf.remove_command(look))
    if not extra:
        assert not box.exists()
    else:
        assert {f.relative_to(box).as_posix() for f in box.rglob('*') if f.is_file()} == {
            *extra, 'inject.sh', 'natartos_loader.so'}
    after = rf.parse(run(rf.LOOK))
    assert after.left() == [] and after.there == bool(extra)
