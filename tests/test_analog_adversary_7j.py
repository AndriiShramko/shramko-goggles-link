"""1.7.1 analog lane, review + goggles-safety adversary 7j (2501b37..48627b7 against lead decisions D1-D6, 14.12).

Invariants: (1) goggles with a Permanent install (or analog still in memory) never get the PC screen; (2) a fact of
goggles A is never cleared by goggles B, and the adb serial (shared by DJI goggles, deploy_goggles3 D9) keys nothing;
(3) a write outside the D1 allowlist is never startable. Each test is a strict xfail (AssertionError only): it fails on
48627b7 by design (the finding) and turns red as XPASS once fixed, so the fix removes the marker.
Goggles A and B below report the SAME adb serial (trd.SERIAL) and differ only in the Windows bus name (D2's key).
No goggles, no adb, no network: the stage-5 World of tests/test_analog_read.py.
"""
import json
from pathlib import Path

import test_analog_read as trd
import test_analog_runner as tr
from gui import analog as an
from gui import analog_channel as ch
from gui import analog_runner as ar

REPO = Path(__file__).resolve().parents[1]
FIX = REPO / 'tests' / 'fixtures' / 'analog'
G3_B = [trd.node('USB\\VID_2CA3&PID_0020\\G3B', 'Goggles3-0QZ7TEST0000B1'),
        trd.node('USB\\VID_2CA3&PID_0020&MI_00\\7&2', mi=0, parent='USB\\VID_2CA3&PID_0020\\G3B')]
STILL = dict(stock_now=False, needs_power_cycle=True)     # "a removed version still in memory" (contract)
REFUSED = {'rc': 3, 'state': 'not_installed'}             # exit 3: the CLI refused before any write


def _keep_on_a(tmp_path):
    w = trd.World(tmp_path, nodes=trd.G3)
    w.api.check()
    assert w.api.install(consent=True)['ok']
    w.wait_state('installed')
    assert w.api.pc_screen_gate() == 'keep'
    return w


def _check_b_stock(w):
    w.nodes = list(G3_B)                            # goggles A unplugged, goggles B (same adb serial) plugged in
    w.fp.state = 'not_installed'
    w.api.check()
    r = w.api._read
    assert r['ok'] and r['state'] == 'not_installed' and r['stock_now'] is True, r


# -- D1: the allowlist -------------------------------------------------------------------------------------------------
def test_d1_backup_folder_is_data_shramko_analog_and_only_that():
    assert ch.write_allowed('/data/shramko-analog/') and ch.write_allowed('/data/shramko-analog/backup/x')
    for p in ('/data/shramko-analog-x', '/data/shramko-analogx', '/data', '/data/', '/data/local/shramko-analog',
              '/data/local/shramko-analog/', '/data/local/shramko-analog/backup'):
        assert not ch.write_allowed(p), p


def test_d1_real_serial2_channel_both_1600_entries_startable_1400_protocol():
    doc = ch.check_bytes((FIX / 'channel_serial2.json').read_bytes(), (FIX / 'channel_serial2.json.sig').read_bytes())
    assert doc['signer'] == 'mainpc-2026-12' and doc['serial'] == 2
    got = {(f['incremental'], v['version']): ch.start_problems(v, '37.0.3-16887417')
           for f in doc['firmwares'].values() for v in f['versions']}
    assert got[('32055', 'v0.4.2-alpha')] == ['protocol'] and got[('32055', 'v0.3.1-alpha')] == ['protocol']
    assert got[('38460', 'v0.5.1-alpha')] == []
    # lead decision D16 (14.12 (3)): v0.5.2 declares /data/local/tmp/natartos_watchdog.state, the one file D16 gives to
    # the analog package by name: startable again, every write allowed, and that file its only /data/local/tmp write
    assert got[('38460', 'v0.5.2-alpha')] == []
    w52 = [w for f in doc['firmwares'].values() if f['incremental'] == '38460' for v in f['versions']
           if v['version'] == 'v0.5.2-alpha' for w in v['writes']]
    assert all(ch.write_allowed(w) for w in w52) and \
        [w for w in w52 if w.startswith('/data/local/tmp')] == ['/data/local/tmp/natartos_watchdog.state']


# -- D2: a refused verb restores, never clears -------------------------------------------------------------------------
def test_d2_a_refused_try_keeps_the_power_cycle_fact_a_remove_left(tmp_path):
    # review 7h probe: Keep, remove read back with analog still in memory, Check, a Try the CLI refuses (exit 3)
    w = _keep_on_a(tmp_path)
    w.fp.script['remove'] = {'final': tr.final('remove', 'not_installed', **STILL)}
    w.fp.script['status'] = {'final': tr.final('status', 'not_installed', **STILL)}
    assert w.api.remove()['ok']
    w.wait_state('removed')
    assert w.api.pc_screen_gate() is not None
    w.api.check()
    assert w.api._read['ok'] and w.api._read['stock_now'] is False
    w.fp.script['try'] = dict(REFUSED, final=tr.final('try', 'not_installed', ok=False, code='needs_service_mode',
                                                    **STILL))
    assert w.api.start(consent=True)['ok']
    w.wait_state('error', 'idle')
    assert w.api._last_code is not None and 'try' in w.fp.verbs
    assert w.api.pc_screen_gate() is not None       # tgd still in memory from this power-on: no PC screen


def test_d2_a_refused_install_on_goggles_b_keeps_the_keep_of_goggles_a(tmp_path):
    w = _keep_on_a(tmp_path)                        # goggles A: Permanent installed
    _check_b_stock(w)
    w.fp.script['install'] = dict(REFUSED, final=tr.final('install', 'not_installed', ok=False,
                                                         code='needs_service_mode'))
    w.api.install(consent=True)
    w.wait_state('error', 'idle')
    assert w.fp.verbs.count('install') == 2         # A's install, then B's refused one
    assert w.api.pc_screen_gate() is not None       # A still has Permanent: the PC screen must wait


# -- D2: goggles B never clears a fact of goggles A (shared adb serial) ------------------------------------------------
def test_d2_a_restored_remove_on_goggles_b_keeps_the_keep_of_goggles_a(tmp_path):
    w = _keep_on_a(tmp_path)
    _check_b_stock(w)
    # 172-c M1: Remove goes only when the write gate's fresh status needs it (stock B: refused, nothing sent);
    # B has our leftovers by the press, so a Remove runs on B and restores
    w.fp.script['status'] = {'final': tr.final('status', 'leftovers', label='gl-20261214-1', needs_power_cycle=True)}
    w.fp.script['remove'] = {'final': tr.final('remove', 'not_installed', stock_now=True, needs_power_cycle=False),
                             'polls': 40}
    assert w.api.remove()['ok']                     # the panel accepts Remove on goggles B
    w.fp.script['status'] = {'final': tr.final('status', 'not_installed', stock_now=True, needs_power_cycle=False)}
    w.wait_state('removed', 'restored', 'error', 'idle')
    assert w.fp.verbs.count('remove') == 1
    assert w.api.pc_screen_gate() is not None       # A still has Permanent


def test_d2_a_check_of_goggles_b_never_ends_the_try_of_goggles_a(tmp_path):
    w = trd.World(tmp_path, nodes=trd.G3)
    w.api.check()
    assert w.api.start(consent=True)['ok']
    w.wait_state('running')
    assert w.api.pc_screen_gate() == 'after_try'    # A runs the Temporary until it is switched off
    _check_b_stock(w)
    assert w.api.pc_screen_gate() is not None       # "a Check never clears" (D2): A may come back still running


# -- D2 / 7h minor: the no-panel path (console, restart) reads try_up -------------------------------------------------
def test_d2_the_no_panel_gate_reads_try_up(tmp_path, monkeypatch):
    base = tmp_path / 'analog'
    base.mkdir()
    (base / an.PANEL_STATE).write_text(json.dumps({'try_up': True}), encoding='utf-8')
    monkeypatch.setattr(ar, 'default_base', lambda: base)
    monkeypatch.setattr(an, 'ACTIVE', None)
    assert an.pc_screen_gate() is not None
