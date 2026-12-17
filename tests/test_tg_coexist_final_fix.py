"""171 coexist: the fix stage after the review of f87cb7b..f43f97f and the adversary final (docs/wip/171-coexist.md).
The adversary's own tests (tests/test_tg_coexist_adversary_final.py) pin the deploy path of the charger boot and the
stop line after a pause; these pin the rest. No device is touched.

1. (major) boot mode: the read is in TG_STATE (deploy's and --uninstall's read-only gate), a value other than 0 is
   B11 with zero writes, also for --uninstall (B11_u), and the stop hook then sends nothing and names the charger boot.
   Not read (older firmware, an answer without the line): today's path (lead decides).
2. (minor) the window without a P1 dialog: P1_win names --cli --pause-analog, never "was left running".
3. (minor) lock L in a missing or read-only TMP: TgRefused B6t (Fatal in main()), not an OSError out of main().
4. (minor) blind stop hook: "installed" only when the read shows T1 installed, else "could not check".
5. (minor) a later run that read no tinkerglass keeps an earlier rule-E permissive: its line never says installed.
"""
import os
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import deploy_goggles3 as dg  # noqa: E402
import tg_coexist as tc  # noqa: E402
from test_fix_tmp_order import TG_HEAD, WRITES  # noqa: E402
from test_tg_coexist_adversary_final import BootUnit  # noqa: E402
from test_tg_coexist_blind import UNSEEN, Blind, restore  # noqa: E402
from test_tg_coexist_uninstall import quiet  # noqa: E402,F401 - quiet: the autouse fixture

NO_TG = 't1=0\nt1dir=0\ntg_check=done\n'


@pytest.fixture(autouse=True)
def no_metrics(monkeypatch):
    monkeypatch.delenv('SHRAMKO_RX_METRICS', raising=False)


class StateOnly:
    """Answers only TG_STATE (with a boot mode line); any other command is a failure of the test."""

    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def shell(self, cmd, check=False, timeout=60):
        self.calls.append(cmd)
        if not cmd.startswith(TG_HEAD):
            raise AssertionError('a command after the gate: %r' % cmd[:80])
        return self.answer


# 1: the boot mode ----------------------------------------------------------------------------------------------------
def test_tg_state_reads_the_boot_mode_read_only():
    assert tc.BOOTMODE_PATH == '/sys/devices/platform/soc/soc:bootmode/bootmode'
    assert f'cat {tc.BOOTMODE_PATH}' in tc.TG_STATE and not WRITES.search(tc.TG_STATE)
    assert tc.parse_tg_state(NO_TG + 'bootmode=1\n')['bootmode'] == '1'
    assert tc.parse_tg_state(NO_TG + 'bootmode=\n')['bootmode'] is None
    assert 'bootmode' not in tc.parse_tg_state(NO_TG + 'bootmode=\n')['doubt']


@pytest.mark.parametrize('installed', [NO_TG, 't1=1\nt1dir=1\ntg_check=done\n'])
def test_uninstall_gate_refuses_a_charger_boot_before_anything(installed):
    adb = StateOnly(installed + 'bootmode=1\n')
    with pytest.raises(tc.TgRefused) as e:
        dg.coexist_gate(adb, log=lambda s: None, wd_sha='x', kind='uninstall')
    assert e.value.code == 'B11' and e.value.text == tc.TEXTS['B11_u'] and len(adb.calls) == 1
    assert dg.SESSION['tg_refused'] is True


def test_charger_boot_deploy_then_stop_sends_nothing_and_names_the_boot():
    adb = BootUnit('1')
    with pytest.raises(tc.TgRefused) as e:
        dg.deploy(adb, log=lambda s: None)
    assert e.value.code == 'B11' and 'switched on by charging' in str(e.value)
    n, lines = len(adb.calls), []
    dg.stop_receiver(adb, log=lines.append)
    assert adb.calls[n:] == []                      # no stop request, no `start dji_glasses` in a charger boot
    assert dg.BOOT_REFUSED_STOP_LINE in lines and not any('Analog FPV' in ln for ln in lines), lines
    dg.new_run()
    assert dg.SESSION['charger_boot'] is None and dg.SESSION['tg_refused'] is False


def test_boot_mode_not_read_goes_on_as_today():
    adb = StateOnly(NO_TG)
    assert dg.coexist_gate(adb, log=lambda s: None, wd_sha='x') == 'today'
    assert not dg.SESSION.get('tg_refused')


# 2: the window has no P1 dialog yet ----------------------------------------------------------------------------------
def test_window_refusal_names_the_console_flag_not_left_running():
    from gui import stream
    logs = []
    hooks = stream.WindowHooks(types.SimpleNamespace(_log=logs.append), None, types.SimpleNamespace(kind='stream'))
    session = {}
    with pytest.raises(tc.TgRefused) as e:
        tc.handover(None, {}, log=lambda s: None, ask=hooks.ask_pause, session=session)
    assert e.value.code == 'P1_win' and '--cli --pause-analog' in str(e.value)
    assert 'left running' not in str(e.value) and not session.get('tg_paused')
    with pytest.raises(tc.TgRefused) as e:                  # a real "no" (the console's ask) stays P1_no
        tc.handover(None, {}, log=lambda s: None, ask=lambda text: False, session={})
    assert e.value.code == 'P1_no'


# 3: lock L in a missing TMP ------------------------------------------------------------------------------------------
def test_lock_in_a_missing_tmp_is_a_refusal(monkeypatch, tmp_path):
    missing = tmp_path / 'no-such-folder'
    monkeypatch.delenv('ANALOG_LOCK', raising=False)
    monkeypatch.setenv('TMP', str(missing))
    lock = tc.AnalogLock()
    with pytest.raises(tc.TgRefused) as e:
        lock.take('1.7.1')
    assert e.value.code == 'B6t' and not lock.held and not missing.exists()
    import shramko_goggles_link as sl
    monkeypatch.setattr(tc, 'LOCK', lock)
    with pytest.raises(sl.Fatal) as f:
        sl.take_analog_lock()
    assert str(f.value) == tc.TEXTS['B6t']


# 4: the blind stop hook never claims "installed" without T1 ----------------------------------------------------------
@pytest.mark.parametrize('tg, installed, name', [('', None, 'TG_UI_UNCHECKED'), (UNSEEN, True, 'TG_UI_INSTALLED')])
def test_blind_text_claims_installed_only_from_the_read(tg, installed, name):
    said = getattr(dg, name, 'missing: ' + name)
    adb = Blind(tg)
    ok, lines = restore(adb, installed)
    assert ok is False and 'start dji_glasses' not in adb.calls
    assert any(dg.TG_UI_UNKNOWN + said in ln for ln in lines), lines
    if name == 'TG_UI_UNCHECKED':
        assert not any('is installed' in ln for ln in lines), lines


# 5: rule E kept from an earlier run ----------------------------------------------------------------------------------
def test_later_run_without_tinkerglass_never_says_installed():
    dg.SESSION.update(selinux_wrote=True, selinux_addr=0x100, selinux_kept=True, tg_installed=False)
    lines = []
    assert dg.restore_enforcing(StateOnly(''), log=lines.append) is False
    assert lines == ['      ' + dg.E2_KEPT] and 'is installed' not in dg.E2_KEPT
