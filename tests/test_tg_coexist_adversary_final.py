"""171 coexist: goggles-safety adversary on f87cb7b..1a23dbe (C1 + C2 + the train-171 e3t merge). Each test of 1-2
failed on that code (strict xfails until the fix stage after review, which dropped the markers). No device is touched.

1. (major) The e3t merge sends a Goggles 3 switched on by charging (bootmode 1, the field finding of 13.12; it shows
   as e3t-<serial>) on to the Goggles 3 path once it answers ZV902. Nothing on that path reads the boot mode, so deploy
   writes SELinux, remounts /vendor and starts inject.sh in a charger boot, and the stop then sends
   `start dji_glasses` where init never started it. tinkerglass refuses that boot outright (tgd boot.c:95-105,
   boot.h:13-14: "charger boot ... must not start the platform"; path tg_contract.h:17, normal = "0").
   Contract for the fake: the read of /sys/devices/platform/soc/soc:bootmode/bootmode answers `1` alone, or a line
   `bootmode=1` inside a key=value read (the TG_STATE style).
2. (minor, a text that lies) After rule S sent `tgd stop` and the goggles' own UI did not come back (B9), the stop hook
   logs TG_REFUSED_STOP_LINE "this run changed nothing on the goggles" (dg3 `_tg_handover` sets `tg_refused` also
   after the pause). Sending nothing stays right; only the line is wrong.
"""
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import deploy_goggles3 as dg  # noqa: E402
import tg_coexist as tc  # noqa: E402
from test_fix_tmp_order import TG_HEAD, WRITES, Unit  # noqa: E402
from test_tg_coexist_c2b import LIVE_C, TG_UI, CGoggles, clock, yes  # noqa: E402,F401 - clock: fixture
from test_tg_coexist_rule_e import OWNER  # noqa: E402
from test_tg_coexist_uninstall import quiet  # noqa: E402,F401 - quiet: the autouse fixture

BOOTMODE = 'soc:bootmode'


@pytest.fixture(autouse=True)
def no_metrics(monkeypatch):
    monkeypatch.delenv('SHRAMKO_RX_METRICS', raising=False)


class BootUnit(Unit):
    """Goggles like ours without tinkerglass (folder open), with a boot mode (`'0'` normal, `'1'` charger boot)."""

    def __init__(self, bootmode):
        super().__init__(closed=False)
        self.bootmode = bootmode

    def shell(self, cmd, check=False, timeout=60):
        if BOOTMODE in cmd and not cmd.startswith(TG_HEAD):
            self.calls.append(cmd)
            return self.bootmode + '\n'
        out = super().shell(cmd, check, timeout)
        if BOOTMODE in cmd:                 # a boot-mode line inside the key=value read
            out = f'bootmode={self.bootmode}\n' + (out or '')
        return out


def writes(adb):
    return [c for c in adb.calls if WRITES.search(c)]


def test_normal_boot_control_goes_on_with_todays_writes():
    adb = BootUnit('0')
    dg.deploy(adb, log=lambda s: None)
    assert any('setsid sh /vendor/natartos/inject.sh' in c for c in adb.calls)
    assert any(re.search(r'busybox devmem 0x\S+ 8 0x00', c) for c in adb.calls)


def test_charger_boot_goggles3_gets_no_write():
    adb = BootUnit('1')
    lines = []
    with pytest.raises((SystemExit, RuntimeError)):
        dg.deploy(adb, log=lines.append)
    assert writes(adb) == []
    assert any(BOOTMODE in c for c in adb.calls)            # the refusal comes from the read, not from chance


def test_stop_after_pause_and_b9_never_says_changed_nothing(clock):  # noqa: F811 - clock: the fixture
    adb = CGoggles(LIVE_C, after=OWNER, ui=TG_UI, clock=clock)
    with pytest.raises(tc.TgRefused) as e:
        dg.deploy(adb, log=lambda s: None, ask=yes([]))
    assert e.value.code == 'B9' and dg.SESSION['tg_paused']
    n, lines = len(adb.calls), []
    dg.stop_receiver(adb, log=lines.append)
    assert adb.calls[n:] == []                              # still nothing sent beside a UI it may not see
    assert not any('changed nothing' in ln for ln in lines), lines
