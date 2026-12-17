"""171 coexist, review round 2 major (a) (docs/wip/171-coexist.md): under enforcing the PC's su shell cannot see
u:r:dji_services:s0, the domain of tinkerglass' UI (tg boot.rc:11-12), so `pidof dji_glasses` and the 'foreign' class see
nothing. restore_stock_ui then decides from markers it can read (tinkerglass' run/session and its lock in /proc/locks,
init.svc props, our pause marker) and never sends `start dji_glasses` when a tinkerglass UI may run; deploy never runs
inject.sh beside tinkerglass' UI; the stop hook after a zero-write refusal sends nothing. No device is touched."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import deploy_goggles3 as dg  # noqa: E402
import notices  # noqa: E402
import tg_coexist as tc  # noqa: E402
from fake_adb import FakeAdb  # noqa: E402
from test_fix_tmp_order import fresh  # noqa: E402
from test_tg_coexist_detect import SL, STALE, base, flock  # noqa: E402
from test_tg_coexist_rule_e import TODAY_E  # noqa: E402
from test_tg_coexist_uninstall import TgGoggles  # noqa: E402

NO_TG = 't1=0\nt1dir=0\ntg_check=done\n'
# enforcing, no session file, no lock, init's UI stopped by something the PC cannot see: their UI may run
UNSEEN = base(session='', tgd=[], lock=[], ui=[], sel='Enforcing', enf='1', p_ui='stopped')
LIVE_BY_LOCK = base(tgd=[], ui=[], sel='Enforcing', enf='1', lock=[flock(SL)])     # tgd itself invisible
OURS_PAUSED = base(**dict(STALE, ui=[], p_ui='stopped'), sel='Enforcing', enf='1',
                   marker='b00t-1 mode=boot tgd=500')                              # we stopped tgd this power-on


class Blind(FakeAdb):
    """Goggles under enforcing (getenforce Enforcing): the su shell sees no dji_glasses; TG_STATE answers `tg`."""

    def __init__(self, tg, ui=None, enforcing=True):
        super().__init__(ui=ui or {'svc': 'stopped', 'loop': [], 'ours': [], 'stock': []},
                         selinux_addr=None if enforcing else 0x100, mem=None if enforcing else {0x101: 0})
        self.tg = tg

    def shell(self, cmd, check=False, timeout=60):
        if cmd.startswith('D=/data/tinkerglass;'):
            self.calls.append(cmd)
            return self.tg
        return super().shell(cmd, check, timeout)


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(dg, 'SESSION', fresh())
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT power-cycle')
    monkeypatch.setattr(tc.LOCK, 'held', True)
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)


def restore(adb, installed):
    dg.SESSION['tg_installed'] = installed
    lines = []
    ok = dg.restore_stock_ui(adb, log=lines.append, warn=lines.append)
    return ok, lines


@pytest.mark.parametrize('tg, installed', [(UNSEEN, True), (UNSEEN, None), (LIVE_BY_LOCK, True),
                                           (base(t1='', t1dir=''), None), ('', None)])
def test_blind_with_a_possible_tg_ui_never_starts(tg, installed):
    adb = Blind(tg)
    ok, lines = restore(adb, installed)
    assert ok is False and 'start dji_glasses' not in adb.calls
    assert any(dg.TG_UI_UNKNOWN in ln for ln in lines) and any('RECOVERY-TEXT' in ln for ln in lines)
    assert not any('Nothing was changed' in ln for ln in lines)


@pytest.mark.parametrize('tg, ui', [
    (OURS_PAUSED, None),                                                          # our marker for this boot_id
    (base(**dict(STALE, ui=[]), sel='Enforcing', enf='1'),                        # init's UI stopped by our own loop
     {'svc': 'running', 'loop': ['77'], 'ours': ['78'], 'stock': []}),
    (NO_TG, None),                                                                # no tinkerglass: today's start
])
def test_markers_that_prove_no_tg_ui_let_the_start_through(tg, ui):
    adb = Blind(tg, ui=ui)
    if ui:
        def stopped_after_kill(cmd, orig=adb._ui):
            out = orig(cmd)
            if cmd.startswith('kill'):
                adb.ui['svc'] = 'stopped'
            return out
        adb._ui = stopped_after_kill
    ok, _ = restore(adb, None)
    assert 'start dji_glasses' in adb.calls and ok is True


def test_no_marker_read_while_the_shell_sees():
    """Permissive: the PC sees tinkerglass' UI itself ('foreign'); no TG_STATE read, today's start when none runs."""
    adb = Blind(UNSEEN, enforcing=False)
    ok, _ = restore(adb, True)
    assert 'start dji_glasses' in adb.calls and not any(c.startswith('D=/data/tinkerglass;') for c in adb.calls)


def test_this_run_read_no_tinkerglass_keeps_todays_commands():
    adb = Blind(UNSEEN)
    restore(adb, False)
    assert 'start dji_glasses' in adb.calls and not any(c.startswith('D=/data/tinkerglass;') for c in adb.calls)


def test_stop_hook_after_a_zero_write_refusal_sends_nothing():
    """The round 2 (a) path: an earlier run of this process left 'selinux_wrote' (an owed restore); this run's gate
    refuses with zero writes; the stop hook (sgl stop_once) then sends nothing to the goggles."""
    dg.SESSION['selinux_wrote'] = True
    adb = Blind(base(**dict(STALE, p_ui='stopped', ui=[]), sel='Enforcing', enf='1'))
    with pytest.raises(tc.TgRefused) as e:
        dg.coexist_gate(adb, log=lambda s: None, wd_sha='a' * 64)
    assert e.value.code == 'B3' and dg.SESSION['tg_refused'] is True
    n = len(adb.calls)
    lines = []
    assert dg.stop_receiver(adb, log=lines.append, warn=lines.append) == 'left'
    assert adb.calls[n:] == [] and dg.TG_REFUSED_STOP_LINE.strip() in [ln.strip() for ln in lines]
    dg.new_run()
    assert dg.SESSION['tg_refused'] is False


def test_deploy_never_injects_beside_tinkerglass_ui():
    """A session started between the gate's read and the remount (their web tool takes no lock L): the read before the
    remount shows their UI ('foreign') -> B3 without "Nothing was changed", no remount, no inject.sh."""
    adb = TgGoggles(TODAY_E, closed=False, foreign=['600'])
    with pytest.raises(tc.TgRefused) as e:
        dg.deploy(adb, log=lambda s: None)
    assert e.value.code == 'B3' and 'Nothing was changed' not in e.value.text
    assert not any('inject.sh' in c and 'setsid' in c for c in adb.calls)
    assert not any('remount,rw' in c for c in adb.calls)
    assert 'start dji_glasses' not in adb.calls
