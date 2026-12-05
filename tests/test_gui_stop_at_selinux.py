"""Lane fix-stop-at-selinux (G8 A3 FA3-1, lead 26): an exit while the launcher printed `[1/6] SELinux permissive...`
(window X, the fallback's tab close, a signal) ended the session with no line after `[1/6]`. The real
`deploy_goggles3.deploy` runs here in the window's real session path (LauncherCore + WindowHooks + Program exits),
with the device steps faked: no launcher, no window, no goggles, no adb.
  before the write: the stop ends the step, the log says plainly that nothing was changed, no restore runs;
  inside the write: the stop waits for the write's read-back (never torn), then the restore runs once;
  in both the process-exit hook (the window's destroy) comes only after."""
import signal
import threading
import time
import types

import pytest

import deploy_goggles3 as dg
from gui import stream
from test_gui_clean_stop import make

NOTHING_CHANGED = 'stopped before SELinux was switched: nothing was changed on the goggles'    # the lead's words


class RecWindow:
    def __init__(self, record):
        self.record = record

    def destroy(self):
        self.record.append('exit_hook')


class FakeAdb:
    def __init__(self, record, block_write):
        self.record, self.block_write = record, block_write
        self.inside, self.release = threading.Event(), threading.Event()

    def shell(self, cmd, timeout=None):
        if 'devmem' in cmd and ' 8 0x00' in cmd:
            self.record.append('write')
            if self.block_write:            # a slow adb call: the step is inside the write
                self.inside.set()
                while not self.release.is_set():
                    time.sleep(0.01)
        return ''


def _patch_device(monkeypatch, record, adb, block_search):
    sess = dict(dg.SESSION)
    sess.update(selinux_addr=None, selinux_wrote=False, blocked=False, receiver_started=False, wd_pending=False,
                unrestorable=False)
    monkeypatch.setattr(dg, 'SESSION', sess)
    monkeypatch.setattr(dg, 'verify_dist', lambda *a, **k: {n: 'sha' for n in dg.PAYLOAD})
    monkeypatch.setattr(dg, 'model_gate', lambda adb_: None)
    monkeypatch.setattr(dg, 'payload_kb', lambda: 1)
    monkeypatch.setattr(dg, 'vendor_gate', lambda *a, **k: None)
    monkeypatch.setattr(dg, 'take_guard', lambda *a, **k: 'selinux_first')     # live F2/F3/W5: closed folder
    monkeypatch.setattr(dg, '_selinux_is_permissive', lambda adb_: False)

    def address(adb_, log, firmware=None, enforcing=1):
        record.append('search')
        if block_search:                    # the structural search (live: "search, firmware unknown")
            adb.inside.set()
            while not adb.release.is_set():
                time.sleep(0.01)
        return 0x1000, {'source': 'search', 'firmware': 'unknown', 'matches': 1, 'address': '0x1000', 'read': None}

    def devmem_read(adb_, addr, width):
        if width == 8:
            record.append('read_back')
            return 0
        return dg.SELINUX_ENFORCING

    def restore(adb_, log=print, warn=None, **k):
        record.append('restore')
        dg.SESSION['selinux_wrote'] = False         # as restore_enforcing after it read enforcing
        return 'finished'

    monkeypatch.setattr(dg, '_selinux_address', address)
    monkeypatch.setattr(dg, '_devmem_read', devmem_read)
    monkeypatch.setattr(dg, 'stop_receiver', restore)
    monkeypatch.setattr(dg, 'request_stop', lambda adb_, timeout=None: record.append('request_stop'))


def fake_launcher(record, adb):
    """main(argv, hooks) as the launcher's: the hook's stream, deploy in it, stop_once in its finally."""
    logs = []
    ep = types.SimpleNamespace(web360_stop=lambda args: None)

    def log_only(text, mark=True):
        logs.append(text)

    def stream_rounds(argv, adb_, args, deploy, eyepiece_pc, hooks=None):
        hooks.park()
        deploy.deploy(adb_, log=log_only)
        raise AssertionError('deploy returned')

    def main(argv=None, hooks=None):
        hooks.instance_guard(list(argv or []))
        args = types.SimpleNamespace(on_stats=lambda line: None, on_picture=lambda *a: None,
                                     on_goggles_log=lambda line: None)

        def stop_once():
            if dg.SESSION.get('receiver_started') or dg.SESSION.get('selinux_wrote'):
                dg.stop_receiver(adb_, log=log_only)

        adb_ = adb
        args.on_stop = stop_once
        try:
            hooks.stream(argv, adb_, args, dg, ep)
        finally:
            stop_once()
            ep.web360_stop(args)

    class Fatal(Exception):
        pass

    sl = types.SimpleNamespace(main=main, stream_rounds=stream_rounds, log_only=log_only, Fatal=Fatal,
                               take_instance_guard=lambda argv: 'guard', park_if_deadman_stopping=lambda: None,
                               keys_stop=lambda: None, set_phase=lambda p: None, feedback_end=lambda c, t: None,
                               stop_trouble=lambda: [])
    return sl, logs


def _in_thread(fn, *a):
    th = threading.Thread(target=fn, args=a, daemon=True)
    th.start()
    return th


EXITS = {
    'window': lambda p: p.on_closing(),
    'tab_closed': lambda p: p.on_gone('the page was closed'),
    'signal': lambda p: _in_thread(p.on_signal, signal.SIGTERM),
}


def _wait(cond, s):
    end = time.monotonic() + s
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return cond()


def _start(monkeypatch, where):
    record = []
    adb = FakeAdb(record, block_write=(where == 'write'))
    _patch_device(monkeypatch, record, adb, block_search=(where == 'search'))
    sl, logs = fake_launcher(record, adb)
    core = stream.LauncherCore(guard='held-by-window', launcher=sl)
    _, session, program, reasons, bus = make(core, join_s=0.2)     # the stop's own join gives up after 0.2 s
    session._start_wait_s = 0.1
    program.window = RecWindow(record)
    assert session.run_session('picture', [])['ok'] is True
    assert adb.inside.wait(5), 'the session never reached the SELinux step'
    return record, logs, adb, session, program


@pytest.mark.parametrize('route', sorted(EXITS))
def test_exit_before_the_selinux_write_says_nothing_was_changed(monkeypatch, route):
    record, logs, adb, session, program = _start(monkeypatch, 'search')
    try:
        EXITS[route](program)
        assert _wait(lambda: 'exit_hook' in record, 10), 'the exit did not finish'
        assert any(NOTHING_CHANGED in line for line in logs), logs
        assert 'write' not in record and 'restore' not in record
        assert dg.SESSION['selinux_wrote'] is False
        assert not session.busy()
    finally:
        adb.release.set()


@pytest.mark.parametrize('route', sorted(EXITS))
def test_exit_inside_the_selinux_write_waits_for_the_read_back_then_restores(monkeypatch, route):
    record, logs, adb, session, program = _start(monkeypatch, 'write')
    try:
        EXITS[route](program)
        time.sleep(0.8)                         # well past the stop's join: the write is still running
        assert 'restore' not in record, 'the stop tore the SELinux write: restore before its read-back'
        assert 'exit_hook' not in record, 'the process exit came while the session was inside the SELinux step'
        assert session.busy()
        adb.release.set()
        assert _wait(lambda: 'exit_hook' in record, 10), 'the exit did not finish'
        assert record.count('restore') == 1
        assert record.index('write') < record.index('read_back') < record.index('restore') < record.index('exit_hook')
        assert stream.WRITE_HELD_LINE in logs
        assert not any(NOTHING_CHANGED in line for line in logs)
        assert not session.busy()
    finally:
        adb.release.set()


def test_console_ctrl_c_before_the_write_says_nothing_was_changed(monkeypatch):
    """The console path (1.5.1) had the same silent end: its Ctrl+C there goes through the same deploy unwind."""
    record = []
    adb = FakeAdb(record, block_write=False)
    _patch_device(monkeypatch, record, adb, block_search=False)

    def ctrl_c(*a, **k):
        raise KeyboardInterrupt

    monkeypatch.setattr(dg, '_selinux_address', ctrl_c)
    logs = []
    with pytest.raises(KeyboardInterrupt):
        dg.deploy(adb, log=logs.append)
    assert any(NOTHING_CHANGED in line for line in logs), logs
    assert 'write' not in record and 'restore' not in record


def test_write_hold_defers_only_inside_and_sends_outside():
    hold = dg.WriteHold()
    sent = []
    me = threading.current_thread()
    assert hold.interrupt(me, sent.append) == 'sent' and sent == [me]
    with pytest.raises(KeyboardInterrupt):
        with hold:
            assert hold.held(me)
            assert hold.interrupt(me, sent.append) == 'held' and sent == [me]
    assert not hold.held(me)
    with hold:                                   # a later write without a stop runs through
        pass
