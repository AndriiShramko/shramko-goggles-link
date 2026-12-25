"""171 coexist stage C1f: lock L in the launcher's main() (design rule L) and the kill-server rule.

C1 tests (5) sgl part and (11): the picture run and --uninstall take lock L before their first adb or DUML action and
hold it through stop_once; a busy lock refuses with zero adb commands and no DUML send; --scan-report neither takes
nor refuses on it; our own line is re-entrant; a live other owner means no adb kill-server. No adb, no goggles, no USB.
"""
import os
import sys
import time
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import shramko_goggles_link as sl  # noqa: E402

import deploy_goggles3 as dg  # noqa: E402
import tg_coexist as tc  # noqa: E402

THEIRS = 'analog v0.5.1-alpha menu, pid 77, 2026-12-13 10:00:00\n'           # the analog CLI, alive below
OLD_GL = 'analog goggles-link-1.7.0 pc-screen, pid 77, 2026-12-13 10:00:00\n'   # another Goggles Link copy


class Stop(Exception):
    pass


@pytest.fixture
def lock(monkeypatch, tmp_path):
    p = tmp_path / 'analog.lock'
    monkeypatch.setenv('ANALOG_LOCK', str(p))
    monkeypatch.setattr(tc.LOCK, 'held', False)
    monkeypatch.setattr(tc.LOCK, 'alive', lambda pid: pid in (77, os.getpid()))
    return p


def ours():
    return 'pid %d, ' % os.getpid()


def foreign(p, line):
    p.mkdir()
    (p / 'owner').write_text(line, encoding='utf-8')


def rig(monkeypatch, lock, rec, stream=None, reach=None):
    """main() with every step outside rule L replaced; `rec` gets each goggles step with the lock state at that time."""
    def seen(name):
        own = (lock / 'owner').read_text(encoding='utf-8') if (lock / 'owner').exists() else ''
        rec.append((name, tc.LOCK.held, ours() in own))

    for name in ('cli_console', 'start_log', 'update_check_at_start', 'feedback_start', 'show_start_notice',
                 'take_instance_guard', 'display_check_at_start', 'sim_cap_leftover', 'quick_edit_off', 'say',
                 'log_only', 'bridge_import_stop', 'sampler_stop'):
        monkeypatch.setattr(sl, name, lambda *a, **k: None)
    monkeypatch.setattr(sl, 'window_default', lambda: False)
    monkeypatch.setattr(sl, 'environment_report', lambda: '')
    monkeypatch.setattr(sl, 'tune_before_goggles', lambda options: options)
    monkeypatch.setattr(sl, 'bridge_path', lambda argv: seen('bridge_path DUML') or True)

    class Adb:
        def __init__(self, *a, **k):
            seen('adb')

        def __getattr__(self, name):
            def call(*a, **k):
                seen('adb ' + name)
                return ''
            return call
    monkeypatch.setattr(dg, 'Adb', Adb)
    monkeypatch.setattr(dg, 'find_adb', lambda *a, **k: 'adb-simulated')
    monkeypatch.setattr(dg, 'SESSION', dict(dg.SESSION))
    monkeypatch.setattr(dg, 'scan_report', lambda adb, log=None: seen('scan_report'))
    monkeypatch.setattr(dg, 'uninstall', lambda adb, log=None: seen('uninstall'))
    monkeypatch.setattr(dg, 'stop_receiver', lambda adb, log=None, warn=None: seen('stop_receiver'))
    import deadman
    monkeypatch.setattr(deadman, 'install', lambda *a, **k: None)

    def reach_default(adb, first=True, **k):
        seen('reach_service_mode')
    monkeypatch.setattr(sl, 'reach_service_mode', reach or reach_default)

    def stream_default(argv, adb, args, deploy, ep, hooks=None):
        seen('stream')
        deploy.SESSION['receiver_started'] = True          # stop_once then runs the checked stop
    monkeypatch.setattr(sl, 'stream_rounds', stream or stream_default)


# -- the picture run and --uninstall hold lock L from before the first goggles step to after stop_once ---------------
@pytest.mark.parametrize('exit_with', [None, sl.Fatal, KeyboardInterrupt])
def test_picture_run_holds_the_lock_through_stop_once_and_frees_it_after(monkeypatch, lock, exit_with):
    rec = []

    def stream(argv, adb, args, deploy, ep, hooks=None):
        rec.append(('stream', tc.LOCK.held, ours() in (lock / 'owner').read_text(encoding='utf-8')))
        deploy.SESSION['receiver_started'] = True
        if exit_with is not None:
            raise exit_with('lost')
    rig(monkeypatch, lock, rec, stream=stream)
    if exit_with is None:
        sl.main([])
    else:
        with pytest.raises(exit_with):
            sl.main([])
    assert [r[0] for r in rec] == ['adb', 'stream', 'stop_receiver']
    assert all(held and mine for _name, held, mine in rec), rec        # held by this pid at every goggles step
    assert not tc.LOCK.held and not lock.exists()                      # freed after main()'s last exit step


def test_uninstall_holds_the_lock_and_frees_it_after(monkeypatch, lock):
    rec = []
    rig(monkeypatch, lock, rec)
    sl.main(['--uninstall'])
    assert [r[0] for r in rec] == ['adb', 'reach_service_mode', 'uninstall']
    assert all(held and mine for _name, held, mine in rec), rec
    assert not tc.LOCK.held and not lock.exists()


def test_window_session_takes_the_lock_too(monkeypatch, lock):
    rec = []
    rig(monkeypatch, lock, rec)
    hooks = types.SimpleNamespace(instance_guard=lambda argv: None, park=lambda: None, ask=lambda p: '',
                                  stream=lambda argv, adb, args, deploy, ep: rec.append(('window stream',
                                                                                         tc.LOCK.held, True)))
    sl.main([], hooks)
    assert ('window stream', True, True) in rec and not tc.LOCK.held and not lock.exists()


@pytest.mark.parametrize('line,code', [(THEIRS, 'B6a'), (OLD_GL, 'B6g')])
@pytest.mark.parametrize('argv', [[], ['--uninstall'], [sl.BRIDGE_FLAG]])
def test_busy_lock_refuses_with_no_adb_command_and_no_duml_send(monkeypatch, lock, line, code, argv):
    foreign(lock, line)
    rec = []
    rig(monkeypatch, lock, rec)
    with pytest.raises(sl.Fatal) as e:
        sl.main(list(argv))
    assert str(e.value) == tc.TEXTS[code]
    assert rec == []                                       # no Adb object, no service mode, no bridge DUML, no stop
    assert (lock / 'owner').read_text(encoding='utf-8') == line and not tc.LOCK.held


@pytest.mark.parametrize('line', [None, '', 'not an owner line\n', THEIRS.replace('pid 77', 'pid 78')])
def test_a_marker_a_run_left_behind_does_not_stop_main(monkeypatch, lock, line):
    """B-124, the whole main(): 1.7.1-1.9.0 refused here at every start until the folder was deleted by hand."""
    if line is None:
        lock.mkdir()
    else:
        foreign(lock, line)
    old = time.time() - 3600
    for f in (lock / 'owner', lock):
        if f.exists():
            os.utime(f, (old, old))
    rec = []
    rig(monkeypatch, lock, rec)
    sl.main(['--uninstall'])
    assert [r[0] for r in rec] == ['adb', 'reach_service_mode', 'uninstall'] and all(r[1] for r in rec)
    assert not lock.exists() and not tc.LOCK.held


def test_scan_report_neither_takes_nor_refuses_on_the_lock(monkeypatch, lock):
    foreign(lock, THEIRS)                                  # the analog CLI holds it while it runs us with --scan-report
    rec = []
    rig(monkeypatch, lock, rec)
    sl.main(['--scan-report'])
    assert [r[0] for r in rec] == ['adb', 'reach_service_mode', 'scan_report']
    assert not any(held for _name, held, _mine in rec)
    assert (lock / 'owner').read_text(encoding='utf-8') == THEIRS


def test_our_own_line_is_reentrant(monkeypatch, lock):
    foreign(lock, 'analog goggles-link-1.7.1 pc-screen, pid %d, 2026-12-13 10:00:00\n' % os.getpid())
    rec = []
    rig(monkeypatch, lock, rec)
    sl.main(['--uninstall'])
    assert [r[0] for r in rec] == ['adb', 'reach_service_mode', 'uninstall'] and all(r[1] for r in rec)
    assert not lock.exists()


# -- the kill-server rule: a live other owner of lock L -> no adb kill-server ------------------------------------------
@pytest.fixture
def no_journal(monkeypatch):
    from gui import analog_runner
    monkeypatch.setattr(analog_runner, 'journal_live', lambda *a, **k: None)


def test_analog_run_live_reads_lock_l(lock, no_journal):
    assert sl._analog_run_live() is False                  # no lock
    foreign(lock, THEIRS)
    assert sl._analog_run_live() is True                   # a live analog CLI holds it
    (lock / 'owner').write_text(THEIRS.replace('pid 77', 'pid 78'), encoding='utf-8')
    assert sl._analog_run_live() is False                  # its owner is dead: nothing runs
    (lock / 'owner').unlink()
    (lock / 'owner').mkdir()                               # owner unreadable: doubt counts as live
    assert sl._analog_run_live() is True


def test_own_lock_is_not_an_other_run(lock, no_journal):
    tc.LOCK.take('1.7.1')
    try:
        assert sl._analog_run_live() is False
    finally:
        tc.LOCK.free()


@pytest.mark.parametrize('held_by_them', [True, False])
def test_reach_sends_no_kill_server_while_another_program_holds_the_lock(monkeypatch, lock, no_journal,
                                                                          held_by_them):
    import test_adb_not_seen as ans
    from test_analog_wiring import _launcher_fakes
    if held_by_them:
        foreign(lock, THEIRS)
    adb = _launcher_fakes(monkeypatch, list(ans.NODES))
    monkeypatch.setattr(sl, '_bind_allowed', lambda n: True)
    monkeypatch.setattr(sl, 'setup_winusb', lambda *a, **k: True)
    monkeypatch.setattr(sl, 'adb_evidence', lambda *a, **k: None)
    monkeypatch.setattr(sl, 'adb_wait_text', lambda *a, **k: 'gave up')
    with pytest.raises(sl.Fatal):
        sl.reach_service_mode(adb)                         # the fake clock runs past 45 s and up to 150 s
    assert (adb.restarts == []) is held_by_them, adb.restarts


@pytest.mark.parametrize('held_by_them', [True, False])
def test_exit_stops_no_bundled_adb_while_another_program_holds_the_lock(monkeypatch, lock, no_journal, tmp_path,
                                                                         held_by_them):
    import winpnp
    base = tmp_path / 'meipass'
    base.mkdir()
    (base / 'adb.exe').write_bytes(b'')
    if held_by_them:
        foreign(lock, THEIRS)
    monkeypatch.setattr(sys, '_MEIPASS', str(base), raising=False)
    monkeypatch.setattr(winpnp, '_processes', lambda: [(4242, 'adb.exe')])
    monkeypatch.setattr(winpnp, '_process_path', lambda pid: str(base / 'adb.exe'))
    runs = []
    monkeypatch.setattr(sl.subprocess, 'run', lambda cmd, **k: runs.append(cmd))
    sl._stop_bundled_adb()
    assert (runs == []) is held_by_them, runs


def test_runner_lock_path_is_the_launchers(monkeypatch, tmp_path):
    from gui import analog_runner
    monkeypatch.setenv('ANALOG_LOCK', str(tmp_path / 'x'))
    monkeypatch.setenv('TMP', str(tmp_path / 't'))
    assert analog_runner.default_lock_path() == tc.lock_path() == tmp_path / 'x'
    monkeypatch.delenv('ANALOG_LOCK')
    assert analog_runner.default_lock_path() == tc.lock_path() == tmp_path / 't' / tc.LOCK_NAME
