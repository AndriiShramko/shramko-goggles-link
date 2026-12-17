"""171 coexist stage C1c (design docs/wip/train-plan/171-analog-coexist.md, C1 tests 6, 7, 12): rule E (never write
enforcing while tinkerglass is installed) and owner tinkerglass (no search, no devmem, nothing owed) in
deploy_goggles3, against the fix-tmp-order goggles model (tests/test_fix_tmp_order.Unit). No device is touched."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import deploy_goggles3 as dg  # noqa: E402
import notices  # noqa: E402
import tg_coexist as tc  # noqa: E402
from fake_adb import FakeAdb  # noqa: E402
from test_fix_tmp_order import ADDR, TG_HEAD, Unit, fresh, ls_line  # noqa: E402
from test_tg_coexist_detect import STALE, base  # noqa: E402

# tinkerglass installed, no live session (a stale file), the stock UI runs, SELinux enforcing: decision today_e
TODAY_E = base(**STALE, sel='Enforcing', enf='1')
# our own pause earlier in this power-on (marker for this boot_id), no live session, permissive: decision owner_tg
OWNER = base(**STALE, marker='b00t-1 mode=boot tgd=500')
PERMISSIVE_WRITE = f'busybox devmem 0x{ADDR + 1:X} 8 0x00'


class TgUnit(Unit):
    """The fix-tmp-order Goggles 3 with tinkerglass: TG_STATE answers `tg` (T1 reads /vendor, a shut folder does
    not hide it)."""

    def __init__(self, tg, closed=False, permissive=False, **kw):
        super().__init__(closed, **kw)
        self.tg = tg
        if permissive:
            self.mem[ADDR + 1] = 0

    def shell(self, cmd, check=False, timeout=60):
        if cmd.startswith(TG_HEAD):
            self.calls.append(cmd)
            return self.tg
        return super().shell(cmd, check, timeout)


@pytest.fixture(autouse=True)
def sleeps(monkeypatch):
    monkeypatch.delenv('SHRAMKO_SELINUX_SCAN', raising=False)
    monkeypatch.delenv('SHRAMKO_RX_METRICS', raising=False)
    monkeypatch.setattr(dg, 'SESSION', fresh())
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT power-cycle')
    monkeypatch.setattr(tc.LOCK, 'held', True)
    got = []
    monkeypatch.setattr(dg.time, 'sleep', got.append)
    return got


def enforcing_writes(adb):
    return [c for c in adb.devmem_writes() if c.endswith(' 0x01')]


def restore_files(adb):
    return [c for c in adb.calls if c.startswith("echo '") and c.endswith(dg.WD_RESTORE)]


def test_gate_lets_today_e_through_read_only():
    """Replaces the interim case of test_gate_refuses_with_zero_writes (today_e was B3 until C1c)."""
    adb = TgUnit(TODAY_E)
    assert dg.coexist_gate(adb, log=lambda s: None, wd_sha='a' * 64) == 'today_e'
    assert dg.SESSION['tg_installed'] is True and dg.SESSION['selinux_owner'] is None
    assert adb.calls == [tc.TG_STATE]


# (7) rule E: T1 + Enforcing -> our own permissive write, never undone; no restore file, no enforcing write, E2
def test_rule_e_open_folder_no_restore_file_no_enforcing_write_e2():
    adb = TgUnit(TODAY_E)
    lines, warns = [], []
    dg.deploy(adb, log=lines.append, warn=warns.append)
    assert adb.devmem_writes() == [PERMISSIVE_WRITE]          # our own write, once (rule 4)
    assert dg.SESSION['selinux_wrote'] and dg.SESSION['selinux_kept'] and dg._rule_e()
    assert restore_files(adb) == [] and adb.wd_restore is None and adb.watchdog == 'watching'
    got = dg.stop_receiver(adb, log=lines.append, warn=warns.append)
    assert got != 'left'
    assert enforcing_writes(adb) == [] and getattr(adb, 'wd_writes', 0) == 0 and not adb._enforcing()
    text = '\n'.join(lines + warns)
    assert tc.TEXTS['E2'] in text and 'RECOVERY' not in text
    assert tc.end_lines(dg.SESSION) == [tc.TEXTS['E2']]


def test_rule_e_closed_folder_stop_neither_writes_nor_waits(sleeps):
    adb = TgUnit(TODAY_E, closed=True)
    lines, warns = [], []
    dg.deploy(adb, log=lines.append, warn=warns.append)
    assert adb.devmem_writes() == [PERMISSIVE_WRITE] and restore_files(adb) == []
    adb.wd_stuck = True                 # a watchdog that never acts: today's stop would wait WD_FINISH_S for it
    sleeps.clear()
    n = len(adb.calls)
    got = dg.stop_receiver(adb, log=lines.append, warn=warns.append)
    assert got != 'left' and enforcing_writes(adb) == [] and not adb._enforcing()
    assert dg.WD_STOP_REQUEST not in adb.calls[n:] and dg.WD_STOP in adb.calls[n:]
    assert len(sleeps) < dg.WD_REACT_S          # no wait for an enforcing that never comes
    assert adb.ui['loop'] == [] and adb.ui['ours'] == [] and adb.mode == '771'     # the PC did the visible steps
    assert tc.TEXTS['E2'] in '\n'.join(lines) and 'RECOVERY' not in '\n'.join(lines + warns)


def test_rule_e_closed_watchdog_stop_returns_at_once(sleeps):
    adb = TgUnit(TODAY_E, closed=True, permissive=True)
    adb.watchdog, adb.wd_stuck = 'watching', True
    dg.SESSION.update(tg_installed=True, selinux_wrote=True, selinux_addr=ADDR)
    assert dg._closed_watchdog_stop(adb, log=lambda s: None) == 'kept'
    assert sleeps == [] and adb.devmem_writes() == [] and adb.wd_stop_requests == 0


def test_rule_e_closed_failure_before_the_watchdog_pc_writes_no_enforcing():
    """Today (no T1) the PC sets SELinux back itself when no watchdog ever watched (_pc_restore); never under rule E."""
    adb = TgUnit(TODAY_E, closed=True)
    adb.corrupt.add('natartos_watchdog.sh')
    lines, warns = [], []
    with pytest.raises(dg.PushMismatch):
        dg.deploy(adb, log=lines.append, warn=warns.append)
    assert adb.devmem_writes() == [PERMISSIVE_WRITE] and not adb._enforcing()
    assert tc.TEXTS['E2'] in '\n'.join(lines)


def test_rule_e_holds_in_a_later_run_of_the_same_process():
    adb = TgUnit(TODAY_E)
    dg.deploy(adb, log=lambda s: None)
    dg.new_run()            # the window's next run: tg_installed back to None, the owed state stays per process
    assert dg.SESSION['tg_installed'] is None and dg._rule_e()
    dg.SESSION['wd_pending'] = True         # even the PC's own restore (no watchdog watched) is not made
    dg.write_restore(adb)
    dg.restore_enforcing(adb, log=lambda s: None)
    assert enforcing_writes(adb) == [] and restore_files(adb) == [] and not adb._enforcing()


def test_rule_e_permissive_found_is_not_adopted():
    adb = TgUnit(TODAY_E, permissive=True)
    dg.SESSION['tg_installed'] = True
    lines = []
    assert dg.selinux_permissive(adb, log=lines.append) is True
    assert not any('devmem' in c or '/dev/mem' in c for c in adb.calls)
    assert not dg.SESSION['selinux_wrote'] and not dg.SESSION.get('unrestorable')
    assert 'cause not known' in '\n'.join(lines)


# (6) owner tinkerglass: Permissive by tinkerglass -> no search, no devmem, selinux_wrote False, no "earlier run"
def test_owner_tinkerglass_selinux_step_reads_only():
    adb = TgUnit(OWNER, permissive=True)
    dg.SESSION.update(selinux_owner='tinkerglass', tg_installed=True)
    lines = []
    assert dg.selinux_permissive(adb, log=lines.append) is True
    assert not any('devmem' in c or '/dev/mem' in c for c in adb.calls)
    assert not dg.SESSION['selinux_wrote'] and not dg.SESSION.get('unrestorable')
    text = '\n'.join(lines)
    assert tc.TEXTS['LOG_BOOT'] in text and 'earlier run' not in text


def test_owner_tinkerglass_enforcing_now_refuses_without_devmem():
    adb = TgUnit(OWNER)
    dg.SESSION.update(selinux_owner='tinkerglass', tg_installed=True)
    with pytest.raises(dg.TgRefused) as e:
        dg.selinux_permissive(adb, log=lambda s: None)
    assert e.value.code == 'B3' and not any('devmem' in c or '/dev/mem' in c for c in adb.calls)


def test_owner_tinkerglass_probe_ignores_permissive():
    out = ls_line('777') + 'tmp_write=ok\nPermissive\n0\n'
    adb = FakeAdb(handlers=[(r'^ls -ld /data/local/tmp 2>&1', lambda m: out)])
    assert dg.tmp_probe(adb) == (True, '777')            # today: permissive = the closed order
    dg.SESSION['selinux_owner'] = 'tinkerglass'
    assert dg.tmp_probe(adb) == (False, '777')           # tinkerglass keeps it permissive: the open order


def test_owner_tinkerglass_deploy_and_stop_never_touch_devmem(monkeypatch):
    """owner_tg opens in the gate with C1d (watchdog rule E); this runs the dg3 side of it ahead of the gate."""
    monkeypatch.setattr(dg, 'COEXIST_GO', ('today', 'today_e', 'owner_tg'))
    adb = TgUnit(OWNER, permissive=True)
    lines, warns = [], []
    dg.deploy(adb, log=lines.append, warn=warns.append)
    assert dg.SESSION['selinux_owner'] == 'tinkerglass' and not dg.SESSION.get('closed_tmp')
    dg.stop_receiver(adb, log=lines.append, warn=warns.append)
    assert not any('devmem' in c or '/dev/mem' in c for c in adb.calls)
    assert restore_files(adb) == [] and not dg.SESSION['selinux_wrote'] and not adb._enforcing()
    text = '\n'.join(lines + warns)
    assert tc.TEXTS['LOG_MARKER'] in text and 'earlier run' not in text and 'RECOVERY' not in text


# (12) controls: no T1 keeps today's restore (the watchdog writes enforcing once); the adopt line says the cause
# is not known
def test_control_no_tinkerglass_restore_as_today():
    adb = Unit(closed=False)
    lines = []
    dg.deploy(adb, log=lines.append)
    assert dg.SESSION['tg_installed'] is False and adb.wd_restore and restore_files(adb)     # passes on both
    dg.stop_receiver(adb, log=lines.append)
    assert adb.wd_writes == 1 and adb._enforcing() and adb.devmem_writes() == [PERMISSIVE_WRITE]


def test_no_tinkerglass_adopt_line_says_cause_not_known():
    adb = Unit(closed=False)
    adb.mem[ADDR + 1] = 0
    dg.SESSION['tg_installed'] = False
    lines = []
    assert dg.selinux_permissive(adb, log=lines.append) is True
    assert dg.SESSION['selinux_wrote'] and dg.SESSION['selinux_kept'] is False
    text = '\n'.join(lines)
    assert 'already permissive (cause not known)' in text and 'earlier run' not in text
