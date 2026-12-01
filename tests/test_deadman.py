"""Lane t1-d, PC side: closing the window / log-off / shutdown / SIGTERM sends the goggles one stop request
and exits in time; deploy starts the watchdog with the restore file; a new session, the quit and
--uninstall end it. Fake adb only."""
import threading
import time

import pytest

import deadman
import deploy_goggles3 as dg
import notices
from fake_adb import FakeAdb
from test_deploy_guard import KNOWN_ADDR, armed, mem_at, run_deploy, run_uninstall, uninstall_adb


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False,
                                        'receiver_started': False, 'unrestorable': False})
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT power-cycle')
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)


class Exited(Exception):
    pass


def make(adb, active=True, **kw):
    lines, codes = [], []

    def exit_(code):
        codes.append(code)
        raise Exited(code)
    dm = deadman.Deadman(lambda timeout: dg.request_stop(adb, timeout=timeout), lambda: active,
                         log=lines.append, exit=exit_, **kw)
    return dm, lines, codes


@pytest.mark.parametrize('event', [deadman.CTRL_CLOSE, deadman.CTRL_LOGOFF, deadman.CTRL_SHUTDOWN, deadman.CTRL_BREAK])
def test_console_event_sends_one_stop_request_and_exits(event):
    adb = FakeAdb()
    dm, lines, codes = make(adb)
    with pytest.raises(Exited):
        dm.on_ctrl(event)
    assert adb.calls == [dg.WD_STOP_REQUEST]
    assert adb.wd_stop_requests == 1 and codes == [deadman.EXIT_CODE]
    assert any('asked the goggles' in ln for ln in lines)


def test_ctrl_c_is_left_to_the_clean_stop():
    adb = FakeAdb()
    dm, _lines, codes = make(adb)
    assert dm.on_ctrl(deadman.CTRL_C) is False
    assert adb.calls == [] and codes == []


def test_signal_sends_stop_request():
    adb = FakeAdb()
    dm, _lines, codes = make(adb)
    with pytest.raises(Exited):
        dm.on_signal(15)
    assert adb.wd_stop_requests == 1 and codes == [deadman.EXIT_CODE]


def test_nothing_running_no_request_but_exits():
    adb = FakeAdb()
    dm, lines, codes = make(adb, active=False)
    with pytest.raises(Exited):
        dm.on_ctrl(deadman.CTRL_CLOSE)
    assert adb.calls == [] and codes == [deadman.EXIT_CODE]


def test_hanging_adb_still_exits_within_budget():
    gate = threading.Event()

    class Hang(FakeAdb):
        def shell(self, cmd, check=False, timeout=60):
            gate.wait(10)
            return ''
    dm, lines, codes = make(Hang(), budget_s=1.0)
    t0 = time.monotonic()
    with pytest.raises(Exited):
        dm.on_ctrl(deadman.CTRL_CLOSE)
    took = time.monotonic() - t0
    gate.set()
    assert took < 1.5 and codes == [deadman.EXIT_CODE]
    assert any('by themselves' in ln for ln in lines)


def test_default_budget_is_under_windows_close_limit():
    assert deadman.EXIT_BUDGET_S <= 3.0 and deadman.REQUEST_TIMEOUT_S < deadman.EXIT_BUDGET_S


def test_install_registers_signals(monkeypatch):
    got = {}
    monkeypatch.setattr(deadman.signal, 'signal', lambda s, h: got.setdefault(s, h))
    monkeypatch.setattr(deadman.os, 'name', 'posix')
    adb = FakeAdb()
    dm = deadman.install(adb, active=lambda: True, log=lambda s: None, request_stop=dg.request_stop)
    assert deadman.signal.SIGTERM in got and got[deadman.signal.SIGTERM] == dm.on_signal


# -- deploy and the watchdog ------------------------------------------------------------------------

def deploy_armed(monkeypatch, wrote=True):
    adb = armed()
    if wrote:
        def perm(adb, log=print):
            dg.SESSION['selinux_addr'], dg.SESSION['selinux_wrote'] = KNOWN_ADDR, True
            return True
        monkeypatch.setattr(dg, 'selinux_permissive', perm)
    return adb


def test_deploy_stops_old_watchdog_first_and_starts_new_one_last(monkeypatch):
    adb = deploy_armed(monkeypatch)
    adb.watchdog = 'watching'               # an earlier session's watchdog
    lines = []
    dg.deploy(adb, log=lines.append)
    stop_i = adb.calls.index(dg.WD_STOP)
    rw_i = next(i for i, c in enumerate(adb.calls) if 'remount,rw' in c)
    start_i = next(i for i, c in enumerate(adb.calls) if 'setsid sh ' + dg.WD_REMOTE in c)
    fwd_i = adb.calls.index('forward 42420')
    assert stop_i < rw_i < fwd_i < start_i
    assert adb.wd_starts == 1 and adb.watchdog == 'watching'
    assert adb.wd_restore == f'0x{KNOWN_ADDR:X} 0x{KNOWN_ADDR + 1:X} 0x01000000'
    assert any('watchdog on the goggles is watching' in ln for ln in lines)


def test_deploy_pushes_and_checks_the_watchdog(monkeypatch):
    adb = deploy_armed(monkeypatch)
    dg.deploy(adb, log=lambda s: None)
    assert 'natartos_watchdog.sh' in dg.PAYLOAD and dg.verify_dist()['natartos_watchdog.sh']
    assert any(c.startswith('push ') and c.endswith(dg.WD_REMOTE + '.tmp') for c in adb.calls)
    assert any(c.startswith(f'sha256sum {dg.WD_REMOTE}.tmp') for c in adb.calls)


def test_deploy_without_owed_restore_writes_no_restore_file(monkeypatch):
    adb = armed()
    run_deploy(adb, monkeypatch)             # selinux_permissive stand-in: nothing written by us
    assert adb.wd_restore is None and 'rm -f ' + dg.WD_RESTORE in adb.calls
    assert adb.wd_starts == 1


def test_watchdog_not_starting_warns_on_console(monkeypatch):
    adb = deploy_armed(monkeypatch)
    adb.watchdog_fails = True
    said = []
    dg.deploy(adb, log=lambda s: None, warn=said.append)
    assert len(said) == 1 and 'watchdog' in said[0] and 'powered off' in said[0]


def test_quit_ends_the_watchdog_before_the_stop():
    adb = uninstall_adb()
    adb.watchdog = 'watching'
    dg.stop_receiver(adb, log=lambda s: None)
    assert adb.calls[1] == dg.WD_STOP and adb.watchdog is None


def test_uninstall_ends_watchdog_and_removes_its_files(monkeypatch):
    adb = uninstall_adb()
    adb.watchdog = 'watching'
    err, _lines = run_uninstall(adb, monkeypatch)
    assert err is None, err
    assert adb.watchdog is None
    rm = next(c for c in adb.calls if c.startswith('cd /data/local/tmp && rm -f'))
    for n in ('natartos_watchdog.pid', 'natartos_watchdog.log', 'natartos_watchdog.state',
              'natartos_watchdog.restore', 'natartos_watchdog.stop'):
        assert n in rm.split()
    assert adb.calls.index(dg.WD_STOP) < adb.calls.index('rm -rf /vendor/natartos')


def test_watchdog_stop_command_waits_while_acting_and_never_matches_itself():
    assert 'natartos_watchdog.sh' not in dg.WD_STOP          # its own shell must not match the pattern
    assert '= acting ]' in dg.WD_STOP and 'kill -9' in dg.WD_STOP


def test_restore_file_never_written_after_blocked_write(monkeypatch):
    adb = deploy_armed(monkeypatch)
    adb.mem.update(mem_at(KNOWN_ADDR, [0, 0, 0, 1]))
    dg.SESSION['blocked'] = True
    dg.start_watchdog(adb, log=lambda s: None)
    assert adb.wd_restore is None
