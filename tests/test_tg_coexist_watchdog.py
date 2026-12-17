"""171 coexist stage C1d (design docs/wip/train-plan/171-analog-coexist.md, C1 tests 8 and 10): the goggles-side
watchdog never starts init's dji_glasses beside tinkerglass' UI (`foreign`: a dji_glasses mapping /vendor/tinkerglass)
and never writes enforcing while /vendor/tinkerglass exists (rule E); the gate lets owner_tg through now. The script
runs in a POSIX shell against the made-up goggles of tests/watchdog_harness.py. No device is touched."""
import hashlib
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import deploy_goggles3 as dg  # noqa: E402
import tg_coexist as tc  # noqa: E402
from fake_adb import FakeAdb  # noqa: E402
from test_tg_coexist_detect import STALE, base  # noqa: E402
from watchdog_harness import BYTE, ENFORCING, PERMISSIVE, SCRIPT, Goggles, drop_client_at, find_sh  # noqa: E402

needs_sh = pytest.mark.skipif(find_sh() is None, reason='no POSIX shell on this machine')
TG_LIB = '/vendor/tinkerglass/current/lib/libanalog_view.so\n'


def foreign_ui(g, pid='600'):
    """tinkerglass' own UI (a dji_glasses that maps /vendor/tinkerglass), started by tgd, not by init."""
    g.proc_entry(pid, '/system/bin/dji_glasses\0-g\0-f\0', maps=TG_LIB)
    g.put('sim/pidof_dji_glasses', '400\n' + pid + '\n')


# (10) the watchdog's stop beside tinkerglass' UI: ours ends, no `start dji_glasses`, no kill of theirs, a log line
@needs_sh
def test_watchdog_never_starts_init_ui_beside_tinkerglass_ui(tmp_path):
    g = Goggles(tmp_path)
    foreign_ui(g)
    g.hook(drop_client_at(3))
    r = g.run(WD_TG=(tmp_path / 'no-tinkerglass').as_posix())
    assert r.returncode == 0, r.stderr
    calls = g.calls()
    assert 'kill 400' in calls and not any(c.startswith('start dji_glasses') for c in calls), calls
    assert not any(c.startswith('kill') and c.split()[-1] == '600' for c in calls), calls
    log = g.log()
    assert "tinkerglass' dji_glasses runs" in log and "did not come back" not in log
    assert g.read('tmp/natartos_watchdog.state').strip() == 'done'


# (10) rule E: /vendor/tinkerglass present -> no enforcing write, the log line; the restore file is still used once
@needs_sh
def test_watchdog_rule_e_no_enforcing_write_while_tinkerglass_installed(tmp_path):
    tg = tmp_path / 'vendor-tinkerglass'
    tg.mkdir()
    g = Goggles(tmp_path)
    g.hook(drop_client_at(3))
    r = g.run(WD_TG=tg.as_posix())
    assert r.returncode == 0, r.stderr
    assert g.writes() == [] and g.read('sim/word').strip() == PERMISSIVE
    assert 'Analog FPV (tinkerglass) is installed' in g.log() and 'set back to enforcing' not in g.log()
    assert g.read('tmp/natartos_watchdog.restore') is None
    assert g.read('tmp/natartos_watchdog.state').strip() == 'done'


# control (passes on both): no tinkerglass -> today's one write and init's dji_glasses back
@needs_sh
def test_watchdog_control_without_tinkerglass_writes_enforcing_once(tmp_path):
    g = Goggles(tmp_path)
    g.hook(drop_client_at(3))
    r = g.run(WD_TG=(tmp_path / 'no-tinkerglass').as_posix())
    assert r.returncode == 0, r.stderr
    assert g.writes() == [f'busybox devmem {BYTE} 8 0x01'] and g.read('sim/word').strip() == ENFORCING
    assert 'start dji_glasses' in g.calls()


def test_watchdog_default_tinkerglass_path_and_new_hash():
    text = SCRIPT.read_bytes()
    assert b'TG=${WD_TG:-/vendor/tinkerglass}' in text and b'\r\n' not in text
    sums = (SCRIPT.parent / 'SHA256SUMS.txt').read_text(encoding='utf-8')
    assert f'{hashlib.sha256(text).hexdigest()} *natartos_watchdog.sh' in sums.splitlines()
    assert dg.verify_dist(['natartos_watchdog.sh'])['natartos_watchdog.sh'] == hashlib.sha256(text).hexdigest()


# the gate: owner_tg goes on now that the watchdog carries rule E and the foreign skip
def test_gate_lets_owner_tg_through_with_the_marker_log(monkeypatch):
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False})
    monkeypatch.setattr(tc.LOCK, 'held', True)
    adb = FakeAdb(handlers=[(r'^D=/data/tinkerglass;', lambda m: base(**STALE, marker='b00t-1 mode=boot tgd=500'))])
    assert dg.coexist_gate(adb, log=lambda s: None, wd_sha='a' * 64) == 'owner_tg'
    assert dg.SESSION['selinux_owner'] == 'tinkerglass' and dg.SESSION['owner_log'] == tc.TEXTS['LOG_MARKER']
    assert adb.calls == [tc.TG_STATE]
