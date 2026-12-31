"""171 coexist stage C1e (design docs/wip/train-plan/171-analog-coexist.md, C1 tests 9 and 13): `--uninstall` on goggles
with tinkerglass' Analog FPV. Owner tinkerglass: the PC alone (no watchdog, no SELinux step, no start beside their UI);
the other states: deploy's refusals and rule E; rule V (the /vendor lock check) in deploy's and uninstall's remount.
Against the fix-tmp-order goggles model (tests/test_fix_tmp_order.Unit). No device is touched."""
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import deploy_goggles3 as dg  # noqa: E402
import notices  # noqa: E402
import tg_coexist as tc  # noqa: E402
from fake_adb import VENDOR_RM  # noqa: E402
from test_fix_tmp_order import WRITES, fresh  # noqa: E402
from test_tg_coexist_detect import STALE, base  # noqa: E402
from test_tg_coexist_rule_e import OWNER, TODAY_E, TgUnit  # noqa: E402

LIVE_C = base()                                     # a live boot session, Permissive, healthy: deploy's C (B0)
TG_UI = '600'                                       # tinkerglass' own dji_glasses (maps /vendor/tinkerglass)
WD_START = re.compile(r'setsid sh /data/local/tmp/natartos_watchdog\.sh')
VENDOR_RW_HEAD = 'I=$(stat -c %i /vendor'
RM = re.compile(VENDOR_RM)


class TgGoggles(TgUnit):
    """TgUnit plus rule R's `tgd status`, tinkerglass' UI in UI_STATE ('foreign') and a scripted rule V answer."""

    def __init__(self, tg, vendor_rw='VENDOR_RW_RC=0\n', foreign=(), **kw):
        super().__init__(tg, **kw)
        self.vendor_rw, self.foreign = vendor_rw, list(foreign)

    def shell(self, cmd, check=False, timeout=60):
        if 'tgd status' in cmd:
            self.calls.append(cmd)
            return 'ram=false\n'
        if cmd.startswith(VENDOR_RW_HEAD):
            self.calls.append(cmd)
            return self.vendor_rw
        out = super().shell(cmd, check, timeout)
        if cmd == dg.UI_STATE:
            out += ''.join(f'foreign={p}\n' for p in self.foreign)
        return out


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.delenv('SHRAMKO_SELINUX_SCAN', raising=False)
    monkeypatch.setattr(dg, 'SESSION', fresh())
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT power-cycle')
    monkeypatch.setattr(tc.LOCK, 'held', True)
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)


def uninstall(adb):
    lines = []
    dg.uninstall(adb, log=lines.append)
    return lines


def no_selinux_step(adb):
    return (not any('devmem' in c for c in adb.calls) and not any(WD_START.search(c) for c in adb.calls)
            and not any(c.endswith(dg.WD_RESTORE) and c.startswith('echo ') for c in adb.calls))


def test_uninstall_owner_tg_is_the_pc_alone():
    """C1 test 9: our own pause earlier in this power-on (owner tinkerglass): no watchdog, no SELinux step; the files
    go, /vendor goes back to ro, the remount runs behind the /vendor lock check."""
    adb = TgGoggles(OWNER, permissive=True, closed=False, vendor_files=True)
    lines = uninstall(adb)
    assert no_selinux_step(adb)
    assert dg.UNINSTALL_OWNER_TG_LINE in lines
    assert any(map(RM.match, adb.calls)) and not adb.vendor_files
    assert 'mount -o remount,rw /vendor' not in adb.calls                  # rule V: only behind the T10 check
    rw = [i for i, c in enumerate(adb.calls) if c.startswith(VENDOR_RW_HEAD)]
    assert len(rw) == 1 and rw[0] < [bool(RM.match(c)) for c in adb.calls].index(True)
    assert any(c.startswith('mount -o remount,ro') for c in adb.calls)
    tg = [i for i, c in enumerate(adb.calls) if c.startswith('D=/data/tinkerglass;')]
    assert len(tg) == 1 and not any(WRITES.search(c) for c in adb.calls[:tg[0]])
    assert not any(tc.MARKER in c for c in adb.calls[tg[0] + 1:])         # our pause marker stays (rule 3)
    assert not dg.SESSION['selinux_wrote'] and dg.SESSION['selinux_owner'] == 'tinkerglass'


def test_uninstall_beside_a_live_session_never_starts_init_ui():
    """G8 line 10: a live boot session, tinkerglass' UI runs (init's dji_glasses stopped): no watchdog, no start, no
    kill of their UI, nothing sent to tinkerglass but the reads (`tgd status` at most once)."""
    adb = TgGoggles(LIVE_C, permissive=True, closed=False, vendor_files=True, foreign=[TG_UI])
    adb.ui.update(svc='stopped', stock=[])
    uninstall(adb)
    assert no_selinux_step(adb)
    assert 'start dji_glasses' not in adb.calls
    assert not any(re.match(r'kill\b', c) and TG_UI in c.split() for c in adb.calls)
    assert sum('tgd status' in c for c in adb.calls) == 1
    assert not any(re.search(r'tgd (stop|start)|\bsafe\b|setprop', c) for c in adb.calls)
    assert not any(c.startswith('rm') and '/data/tinkerglass' in c for c in adb.calls)
    assert any(map(RM.match, adb.calls)) and not adb.vendor_files


@pytest.mark.parametrize('tg, code', [
    (base(**STALE, p_tg='running'), 'B3'),              # Permissive, no live session, their service runs
    (base(uptime='60.00'), 'B2b'),                      # early in a boot
    (base(session='mode=start tgd=500 ui=600 started=1 healthy=1 dir=v1', tgd=['500 start']), 'B7b'),
])
def test_uninstall_other_states_refuse_like_deploy_with_zero_writes(tg, code):
    adb = TgGoggles(tg, permissive=True, closed=False, vendor_files=True)
    with pytest.raises(tc.TgRefused) as e:
        uninstall(adb)
    assert e.value.code == code
    assert not any(WRITES.search(c) for c in adb.calls) and adb.vendor_files


def test_uninstall_today_p_removes_and_writes_nothing_to_selinux():
    """B-051: the same goggles later in that power-on, permissive since our own run: B3 until 1.9.1, so Clean up of our
    files was refused as well."""
    adb = TgGoggles(base(**STALE), permissive=True, closed=False, vendor_files=True)
    uninstall(adb)
    assert adb.devmem_writes() == [] and not adb.vendor_files
    assert 'mount -o remount,rw /vendor' not in adb.calls and any(c.startswith(VENDOR_RW_HEAD) for c in adb.calls)


def test_uninstall_today_e_keeps_permissive_and_finishes():
    """Rule E on --uninstall (enforcing, no live session): today's guarded removal, never an enforcing write, E2, and
    the stop counts as finished (the kept permissive is not an owed restore), so no UninstallFailed."""
    adb = TgGoggles(TODAY_E, closed=False, vendor_files=True)
    lines = uninstall(adb)
    assert not [c for c in adb.devmem_writes() if c.endswith(' 0x01')]
    assert any(tc.TEXTS['E2'] in ln for ln in lines)
    assert not adb.vendor_files and any(c.startswith(VENDOR_RW_HEAD) for c in adb.calls)
    assert 'mount -o remount,rw /vendor' not in adb.calls
    assert dg.stop_receiver(adb, log=lambda s: None, stays_on=False) == 'finished'


@pytest.mark.parametrize('kind', ['deploy', 'uninstall'])
def test_rule_v_b10_remounts_nothing(kind):
    """C1 test 13 (dg3 part): REFUSED_B10 from the check -> TgRefused B10, no remount, nothing removed or pushed; the
    text does not say "Nothing was changed" (the watchdog or SELinux step may be done already)."""
    tg, perm = (TODAY_E, False) if kind == 'deploy' else (OWNER, True)
    adb = TgGoggles(tg, vendor_rw='REFUSED_B10\n', permissive=perm, closed=False, vendor_files=(kind == 'uninstall'))
    with pytest.raises(tc.TgRefused) as e:
        (dg.deploy if kind == 'deploy' else dg.uninstall)(adb, log=lambda s: None)
    assert e.value.code == 'B10' and 'Nothing was changed' not in e.value.text
    assert e.value.text.startswith(tc.TEXTS['B10'].split('.')[0])
    assert 'mount -o remount,rw /vendor' not in adb.calls
    assert not any((c.startswith('push ') and ' /vendor/' in c) or RM.match(c) for c in adb.calls)
    assert not any(c.startswith('mount -o remount,ro') for c in adb.calls)


@pytest.mark.parametrize('kind', ['deploy', 'uninstall'])
def test_rule_v_clear_check_remounts(kind):
    """A FLOCK on another inode reads clear (the shell part is in test_tg_coexist_detect): the remount runs."""
    tg, perm = (TODAY_E, False) if kind == 'deploy' else (OWNER, True)
    adb = TgGoggles(tg, permissive=perm, closed=False, vendor_files=(kind == 'uninstall'))
    try:
        (dg.deploy if kind == 'deploy' else dg.uninstall)(adb, log=lambda s: None)
    except SystemExit:
        pass                    # the fake has no loader to come up after the remount; the push is what counts here
    after = adb.calls[[i for i, c in enumerate(adb.calls) if c.startswith(VENDOR_RW_HEAD)][0] + 1:]
    assert (any(c.startswith('push ') and ' /vendor/' in c for c in after) if kind == 'deploy'
            else any(map(RM.match, after)))


def test_no_tinkerglass_keeps_todays_remount():
    adb = TgGoggles('t1=0\nt1dir=0\ntg_check=done\n', closed=False, vendor_files=True)
    uninstall(adb)
    assert 'mount -o remount,rw /vendor' in adb.calls and not any(c.startswith(VENDOR_RW_HEAD) for c in adb.calls)
