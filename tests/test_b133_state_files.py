"""B-133: --uninstall also removes the two state files our loader leaves in /data (receiver_files.STATE).

A person ran --uninstall, the files stayed, tinkerglass refused to install beside them, and the program had said
"removed". natartos writes files of the same names, so they go only when the folder /vendor/natartos holds nothing of
ours and nothing foreign after the removal; without an answer they stay, and the person reads it.
Against the goggles model of test_190_receiver_files and a real shell; no device is touched."""
import os
import re
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import deploy_goggles3 as dg  # noqa: E402
import receiver_files as rf  # noqa: E402
import test_190_receiver_files as lane  # noqa: E402
from fake_adb import receiver_look, shipped_files  # noqa: E402
from test_fix_tmp_order import find_sh  # noqa: E402

quiet = lane.quiet                  # the same fixture: fresh session, short texts, no sleeps
STATUS, COUNT = '/data/.natartos_status', '/data/.natartos_bootcount'
SWITCH = '/data/.natartos_disabled'     # natartos' off switch: the loader only reads it, so it is never ours
DONE = 'UNINSTALL-DONE-TEXT'
FOREIGN = [pytest.param({**shipped_files(), **lane.NATARTOS}, (), id='natartos-beside-ours'),
           pytest.param(dict(lane.NATARTOS), (), id='only-natartos'),
           pytest.param({**shipped_files(), lane.BRIDGE: 'bb' * 32}, (), id='a-changed-file'),
           pytest.param(shipped_files(), [rf.DIR + '/logs'], id='an-empty-foreign-folder')]


class Goggles(lane.Goggles):
    """The model plus /data: `state` is what is there. `stuck`: rm does not remove it. `shut`: /data cannot be listed.
    On closed-folder goggles /data answers only while SELinux is permissive."""

    def __init__(self, tree, state=(STATUS, COUNT, SWITCH), stuck=(), shut=False, **kw):
        super().__init__(tree, **kw)
        self.state, self.stuck, self.data_shut = set(state), stuck, shut

    def shell(self, cmd, check=False, timeout=60):
        if '/data/.natartos' not in cmd:
            return super().shell(cmd, check, timeout)
        self.calls.append(cmd)
        if self.data_shut or self.shut():
            return ''
        if cmd.startswith('rm '):
            self.state -= {p for p in cmd.split(';')[0].split()[2:] if p not in self.stuck}
            return ''
        assert cmd == rf.STATE_LOOK, cmd
        return ''.join(p + '\n' for p in rf.STATE if p in self.state) + 'state=done\n'


def removals(adb):
    return [c for c in adb.calls if c.startswith('rm') and '/data/.natartos' in c]


def said(lines):
    return [ln for ln in lines if STATUS in ln and COUNT in ln]


# -- ours only ------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize('tree', [shipped_files(), {}], ids=['installed', 'after-an-older-uninstall'])
@pytest.mark.parametrize('kw', lane.KINDS)
def test_only_ours_the_state_files_go(kw, tree):
    adb = Goggles(tree, **kw)
    err, lines = lane.uninstall(adb)
    assert err is None, err
    assert adb.state == {SWITCH} and DONE in lines
    assert removals(adb) == [f'rm -f {STATUS} {COUNT}; sync']       # exact paths: no pattern, no -r
    at = adb.calls.index(removals(adb)[0])
    look = [i for i, c in enumerate(adb.calls) if c == rf.LOOK]
    assert len(look) == 2 and look[1] < at                          # decided by the look after our removal
    assert adb.calls[at + 1] == rf.STATE_LOOK                       # and read back


# -- another program's ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize('tree, folders', FOREIGN)
@pytest.mark.parametrize('kw', lane.KINDS)
def test_something_foreign_in_the_folder_keeps_them(kw, tree, folders):
    adb = Goggles(tree, folders=folders, **kw)
    err, lines = lane.uninstall(adb)
    assert err is None, err
    assert adb.state == {STATUS, COUNT, SWITCH} and removals(adb) == []
    assert len(said(lines)) == 1 and 'stay too' in said(lines)[0] and 'natartos' in said(lines)[0], lines
    assert lines.index(said(lines)[0]) < lines.index(DONE)


# -- refused by the system ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize('stuck', [(STATUS, COUNT), (COUNT,)])
@pytest.mark.parametrize('kw', lane.KINDS)
def test_a_refused_removal_is_said(kw, stuck):
    adb = Goggles(shipped_files(), stuck=stuck, **kw)
    err, lines = lane.uninstall(adb)
    assert isinstance(err, dg.UninstallFailed) and DONE not in lines
    assert str(err) == 'some receiver files are still on the goggles: ' + ' '.join(stuck)


def test_our_files_that_do_not_go_keep_them_and_both_are_named():
    adb = Goggles(shipped_files())
    adb.tree = type('Stuck', (dict,), {'pop': lambda self, *a: None})(adb.tree)
    err, lines = lane.uninstall(adb)
    assert isinstance(err, dg.UninstallFailed) and DONE not in lines
    assert all(p in str(err) for p in (rf.LOADER, STATUS, COUNT)) and removals(adb) == []


# -- no answer -----------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize('how', ['folder', 'folder-after', 'data'])
@pytest.mark.parametrize('kw', lane.KINDS)
def test_no_answer_keeps_them_and_says_so(kw, how):
    class Unread(Goggles):
        def shell(self, cmd, check=False, timeout=60):
            if cmd == rf.LOOK and how == 'folder-after':
                self.unread = any(c.startswith('rm -f /vendor/natartos/') for c in self.calls)
            return super().shell(cmd, check, timeout)
    adb = Unread(shipped_files(), unread=how == 'folder', shut=how == 'data', **kw)
    err, lines = lane.uninstall(adb)
    assert isinstance(err, dg.UninstallFailed) and DONE not in lines
    assert str(err) == (dg.RECEIVER_UNREAD if how == 'folder' else dg.UNINSTALL_UNCHECKED)
    assert adb.state == {STATUS, COUNT, SWITCH} and removals(adb) == []
    assert len(said(lines)) == 1 and 'not touched' in said(lines)[0], lines


def test_a_folder_that_could_not_be_listed_is_no_answer():
    """`find` refused with none of our names in the folder: it read as "the folder is empty", so nothing foreign."""
    assert rf.parse('dir=1\nlook=done\n') is None
    empty = rf.parse(f'dir=1\nfolder {rf.DIR}\nlook=done\n')
    assert empty.there and not empty.foreign and empty.left() == []


@pytest.mark.parametrize('mods', [False, True], ids=['ours', 'with-natartos'])
def test_adb_lost_at_every_command_never_removes_wrongly_or_says_removed(mods, monkeypatch):
    class Lost(Goggles):
        i, at, n = -1, 10 ** 6, 0

        def shell(self, cmd, check=False, timeout=60):
            self.i += 1
            return 'error: closed\n' if self.at <= self.i < self.at + self.n else super().shell(cmd, check, timeout)
    tree = {**shipped_files(), **(lane.NATARTOS if mods else {})}
    whole = Lost(tree)
    assert lane.uninstall(whole)[0] is None and whole.state == ({STATUS, COUNT, SWITCH} if mods else {SWITCH})
    bad = []
    for n in (1, 2, 3, 4, 6, 9):
        for at in range(whole.i + 1):
            monkeypatch.setattr(dg, 'SESSION', lane.fresh())
            adb = Lost(tree)
            adb.at, adb.n = at, n
            try:
                err, lines = lane.uninstall(adb)
            except Exception as e:  # noqa: BLE001 - another refusal of the way: not "removed" either
                err, lines = e, []
            if mods and adb.state != {STATUS, COUNT, SWITCH}:
                bad.append((n, at, "natartos' files removed"))
            if not mods and DONE in lines and adb.state != {SWITCH}:
                bad.append((n, at, 'said removed'))
            if mods and err is None and not said(lines):
                bad.append((n, at, 'not said'))
    assert bad == []


# -- the commands ---------------------------------------------------------------------------------------------------------------
def test_the_paths_are_the_ones_the_shipped_loader_writes():
    loader = (lane.ROOT / 'goggles-mods' / 'dist' / 'natartos_loader.so').read_bytes()
    assert {m.decode() for m in re.findall(rb'/data/\.[\w.]+', loader)} == {*rf.STATE, SWITCH}
    assert rf.STATE == (STATUS, COUNT)


@pytest.mark.skipif(find_sh() is None, reason='no POSIX shell on this machine')
def test_the_commands_in_a_real_shell(tmp_path):
    def run(cmd):
        r = subprocess.run([find_sh(), '-c', cmd.replace('/data', './data')], capture_output=True, timeout=60, cwd=tmp_path)
        return r.stdout.decode('utf-8', 'replace').replace('./data', '/data')
    assert rf.state_there(run(rf.STATE_LOOK)) is None               # /data cannot be listed: no answer
    data = tmp_path / 'data'
    data.mkdir()
    assert rf.state_there(run(rf.STATE_LOOK)) == []
    for p in (STATUS, COUNT, SWITCH, '/data/.natartos_status.old'):
        (tmp_path / p[1:]).write_bytes(b'x')
    assert rf.state_there(run(rf.STATE_LOOK)) == [STATUS, COUNT]
    run(rf.STATE_REMOVE)
    assert rf.state_there(run(rf.STATE_LOOK)) == []
    assert sorted(f.name for f in data.iterdir()) == ['.natartos_disabled', '.natartos_status.old']


@pytest.mark.parametrize('text', [None, '', 'error: closed\n', STATUS + '\n', 'state=done\nerror: closed\n'])
def test_an_incomplete_list_is_no_answer(text):
    assert rf.state_there(text) is None
    assert not rf.parse(receiver_look()).foreign and rf.parse(receiver_look(lane.NATARTOS)).foreign
