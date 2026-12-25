# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lane 190, the adversary's seven findings of 23.12.2026, one block each. Fakes and a real shell; no goggles, no adb."""
import re
import subprocess
from pathlib import Path

import pytest

import deploy_goggles3 as dg
import foreign_mods as fm
import receiver_files as rf
import test_190_receiver_files as lane
from fake_adb import receiver_look, shipped_files
from test_190_foreign_mods import DATA, ENTRY, Device, run_scan, states
from watchdog_harness import find_sh

ROOT = Path(__file__).resolve().parent.parent
quiet = lane.quiet                  # the fixture: a fresh SESSION, no sleeping, short notices
FOLDER = rf.DIR + '/logs'


# ---- 1: what a mod's own remover leaves is not "installed", and nobody is asked to type a command ----------------------
@pytest.mark.parametrize('path', ['/vendor/libodji_loader.so', '/vendor/lib64/natartos_loader.so'])
def test_a_loader_its_own_remover_leaves_gives_no_note(path):
    res, lines = run_scan(Device([path]))
    assert fm.notes(res) == [] and [s for _, s in states(res)] == ['leftovers'] and 'leftovers' in lines[0]


@pytest.mark.parametrize('mid,path', [('opendji', '/vendor/libodji_loader.so'), ('natartos', '/vendor/lib64/natartos_loader.so')])
def test_the_same_loader_inside_the_screen_program_runs(mid, path):
    res, _ = run_scan(Device([path], ui_libs=(path,)))
    assert states(res) == [(mid, 'running')]
    assert fm.notes(res) == [fm.RUNNING.format(name=ENTRY[mid]['name'])]


def test_analg3n_with_the_same_loader_is_not_also_opendji():
    res, _ = run_scan(Device(['/vendor/odji/x', '/vendor/libodji_loader.so'], ui_libs=('/vendor/libodji_loader.so',)))
    assert states(res) == [('analg3n', 'installed')]


def test_no_text_asks_a_person_to_type_a_command():
    for m in DATA['mods']:
        for r in m['remove']:
            if r['kind'] == 'file':         # opened with a double click: Windows .bat, macOS .command
                assert all(re.fullmatch(r'[\w]+\.(bat|command)', f) for f in r['button'].split(' / ')), m['id']
        for state in ('installed', 'running'):
            assert not re.search(r'\.sh\b|\.py\b|--|autoboot|\badb\b|\bsudo\b', fm.note_text(m, state)), m['id']
    for text in (dg.RECEIVER_UNREAD, dg.UNINSTALL_UNCHECKED):
        assert '--' not in text


# ---- 3: an empty folder of another program -----------------------------------------------------------------------------
@pytest.mark.parametrize('kw', lane.KINDS)
def test_an_empty_folder_of_another_program_is_no_failure(kw):
    adb = lane.Goggles(shipped_files(), folders=[FOLDER], **kw)
    err, lines = lane.uninstall(adb)
    assert err is None, err
    said = [ln for ln in lines if 'stays' in ln and rf.DIR in ln]
    assert adb.tree == {} and len(said) == 1 and 'logs' in said[0] and 'none of our files' in said[0]
    assert 'UNINSTALL-DONE-TEXT' in lines


def test_the_look_sees_a_real_empty_folder(tmp_path):
    if not find_sh():
        pytest.skip('no sh on this PC')
    (tmp_path / 'natartos' / 'logs').mkdir(parents=True)
    (tmp_path / 'natartos' / 'mods').mkdir()
    cmd = rf.LOOK.replace(rf.DIR, './natartos')
    r = subprocess.run([find_sh(), '-c', cmd], capture_output=True, timeout=60, cwd=tmp_path)
    look = rf.parse(r.stdout.decode('utf-8', 'replace').replace('./natartos', rf.DIR))
    assert look.there and look.folders == [FOLDER] and look.left() == [] and not look.stays


# ---- 4: "removed" only after a check that answered ---------------------------------------------------------------------
class Lost(lane.Goggles):
    """adb answers `answer` for `n` commands from command number `at` on, then it is back."""

    def __init__(self, *a, at=None, n=1, answer='error: closed\n', **kw):
        super().__init__(*a, **kw)
        self.at, self.n, self.i, self.answer = at, n, -1, answer

    def shell(self, cmd, check=False, timeout=60):
        self.i += 1
        if self.at is not None and self.at <= self.i < self.at + self.n:
            return self.answer
        return super().shell(cmd, check, timeout)


@pytest.mark.parametrize('answer', ['error: closed\n', ''])
@pytest.mark.parametrize('mods', [False, True], ids=['ours', 'with-natartos'])
@pytest.mark.parametrize('kw', lane.KINDS)
def test_adb_lost_at_every_command_never_says_removed_wrongly(kw, mods, answer, monkeypatch):
    tree = {**shipped_files(), **(lane.NATARTOS if mods else {})}
    whole = Lost(tree, **kw)
    assert lane.uninstall(whole)[0] is None
    allowed, bad = {rf.START, rf.LOADER} if mods else set(), []
    for n in (1, 2, 3, 5, 6, 7, 8, 10, 14):
        for at in range(whole.i + 1):
            monkeypatch.setattr(dg, 'SESSION', lane.fresh())
            adb = Lost(tree, at=at, n=n, answer=answer, **kw)
            try:
                err, lines = lane.uninstall(adb)
            except Exception as e:  # noqa: BLE001 - another refusal of the way: not "removed" either
                err, lines = e, []
            ours = {p for p in adb.tree if p in rf.FILES or p in rf.MARKS or p in rf.UPLOADS}
            if rf.START in ours and rf.LOADER not in ours:
                bad.append((n, at, 'start file without loader'))
            if (err is None or 'UNINSTALL-DONE-TEXT' in lines) and ours - allowed:
                bad.append((n, at, 'said removed'))
            if err is not None and not ours and 'still on the goggles: /vendor' in str(err):
                bad.append((n, at, 'said left', str(err)[:120]))
    assert bad == []


@pytest.mark.parametrize('kw', lane.KINDS)
def test_a_lost_last_check_is_said_as_not_checked(kw):
    """adb is gone from the removal on and stays gone for the look and the list after it."""
    class Gone(lane.Goggles):
        after = False

        def shell(self, cmd, check=False, timeout=60):
            if cmd.startswith('rm -f /vendor/natartos/'):
                self.after = True
            if self.after and (cmd == rf.LOOK or cmd.startswith(('rm -f /vendor/natartos/', 'ls -d /vendor/natartos'))):
                return 'error: closed\n'
            return super().shell(cmd, check, timeout)
    adb = Gone(shipped_files(), **kw)
    err, lines = lane.uninstall(adb)
    assert isinstance(err, dg.UninstallFailed) and str(err) == dg.UNINSTALL_UNCHECKED
    assert 'UNINSTALL-DONE-TEXT' not in lines and set(adb.tree) == set(shipped_files())


def test_a_hash_that_cannot_be_read_is_no_answer():
    """sha256sum refused under enforcing prints nothing: a file of ours must not pass as another program's then."""
    text = receiver_look(shipped_files())
    assert rf.parse(text) is not None
    assert rf.parse(re.sub(r'(?m)^(sha \S+inject\.sh) \w+$', r'\1 ', text)) is None


# ---- 5: every package with this code carries the list ------------------------------------------------------------------
@pytest.mark.parametrize('spec', ['packaging/ShramkoGogglesLink-Setup.spec', 'packaging/macos/ShramkoGogglesLink-mac.spec'])
def test_the_package_carries_the_list_where_the_program_looks_for_it(spec):
    text = (ROOT / spec).read_text(encoding='utf-8')
    row = re.search(r"\(os\.path\.join\(ROOT, 'orchestrator', 'foreign_mods\.json'\), '([\w/]+)'\)", text)
    assert row and row[1] + '/foreign_mods.json' == fm.DATA_FILE
    assert "'foreign_mods'" in text and "'receiver_files'" in text


# ---- 6: natartos needs its own menu and overlay back -------------------------------------------------------------------
def test_natartos_is_told_to_be_installed_again_only_when_ours_had_taken_its_place():
    before = rf.parse(receiver_look({**shipped_files(), **lane.NATARTOS}))
    after = rf.parse(receiver_look({**lane.NATARTOS, rf.START: shipped_files()[rf.START], rf.LOADER: shipped_files()[rf.LOADER]}))
    line = rf.stays_line(after, before)
    assert "took the place of natartos' own" in line and 'install them again with toolya' in line and '\n' not in line
    assert 'took the place' not in rf.stays_line(after, after) and 'took the place' not in rf.stays_line(after)


@pytest.mark.parametrize('kw', lane.KINDS)
def test_natartos_own_build_under_our_names_keeps_the_start_file(kw):
    """Adversary 1c: its loader, overlay and menu (other hashes), its start file (the same bytes as ours), no other name."""
    own = {p: 'ab' * 32 for p in (rf.LOADER, *rf.REPLACED)}
    adb = lane.Goggles({**shipped_files(), **own}, **kw)
    err, lines = lane.uninstall(adb)
    assert err is None, err
    assert set(adb.tree) >= {rf.START, *own} and lane.BRIDGE not in adb.tree
    assert sum('What starts them stays with them: inject.sh.' in ln for ln in lines) == 1, lines


# ---- 7: a line break in a file name ------------------------------------------------------------------------------------
def test_a_line_break_in_a_real_file_name_names_no_mod_and_leaks_nothing(tmp_path):
    """The probe's own text over a real folder with a file `x<LF>@proc<LF>fb_receiver<LF>@own<LF>7`."""
    if not find_sh():
        pytest.skip('no sh on this PC')
    for d in ('vendor/lib64', 'data/local/tmp', 'cache', 'proc'):
        (tmp_path / d).mkdir(parents=True)
    (tmp_path / 'vendor/lib64/gps.default.so').write_bytes(b'x')
    make = "n=$(printf 'x\\n@proc\\nfb_receiver\\n@own\\n7'); : > \"./data/local/tmp/$n\"; : > \"./vendor/$n\"; "
    cmd = re.sub(r'(?<= )/(?=(vendor|data|cache|proc)\b)', './', fm.probe_command(DATA))
    r = subprocess.run([find_sh(), '-c', make + 'pidof(){ return 1; }; ' + cmd], capture_output=True, timeout=60, cwd=tmp_path)
    text = r.stdout.decode('utf-8', 'replace').replace('./', '/')
    listed = subprocess.run([find_sh(), '-c', 'ls -1 ./data/local/tmp'], capture_output=True, timeout=60, cwd=tmp_path).stdout
    assert b'\nfb_receiver' in listed                       # the name really has its line breaks
    parsed = fm.parse(text)
    assert parsed is not None and 'fb_receiver' not in text and text.count('@proc') == 1, text[-400:]
    res = fm.classify(parsed, DATA)
    assert res['mods'] == [] and res['procs'] == [] and res['tmp'] >= 1 and res['vendor'] >= 1


def test_an_answer_with_a_section_twice_or_out_of_order_is_no_answer():
    good = Device().answer()
    assert fm.parse(good) is not None
    assert fm.parse(good.replace('@own', 'x\n@proc\nfb_receiver\n@own')) is None
    assert fm.parse(good.replace('@vendor', '@x').replace('@tmp', '@vendor').replace('@x', '@tmp')) is None
