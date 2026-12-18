"""#69, Mac launcher: one copy per Mac for every run, and SIGTERM / SIGHUP end in Deadman.on_signal, which sends
the stop request to the goggles at once (not SIGTERM with --no-restore, which the menu-bar app uses for zoom and
restart). The Linux launcher's tests (test_launcher_one_copy_sigterm.py) for mac/goggles_link_mac.py: no goggles,
no adb, no USB, every device call is a recorder, and the one-copy guard is a fake (never the real one of this
machine: a copy of the program may run there)."""
import importlib.util
import signal
import sys
from pathlib import Path

import pytest

import deadman
import notices

if sys.platform == 'win32':
    pytest.skip('the Mac launcher: POSIX signals (SIGHUP) and flock', allow_module_level=True)

REPO = Path(__file__).resolve().parents[1]
MAC = 'mac/goggles_link_mac.py'


class Exited(Exception):
    pass


class FakeGuards:
    """instance_guard.acquire() with `others` refusals first (another copy runs), then a guard of this run."""

    def __init__(self, calls, others=0):
        self.calls, self.others = calls, others

    def acquire(self, name=None, log=None):
        if self.others:
            self.others -= 1
            return None
        self.calls.append(('guard',))
        return type('Guard', (), {'release': lambda _self: self.calls.append(('guard free',))})()


class _FakeGoggles:
    iface_summary = ['fake']

    def detect(self):
        return {'model': 'fake'}


def _load(name):
    path = REPO / name
    spec = importlib.util.spec_from_file_location(path.stem + '_one_copy_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _rig(monkeypatch, argv, others=0):
    """The launcher with every device call recorded in `calls`; deadman.install stays real."""
    module = _load(MAC)
    calls = []

    class Adb:
        def __init__(self, executable):
            calls.append(('adb', executable))

        def forward(self, port):
            calls.append(('forward', port))

    def fake_deploy(*_a, **_k):
        calls.append(('deploy',))
        module.deploy.SESSION['receiver_started'] = True     # as the real deploy() marks a started receiver

    def stop_receiver(*_a, **_k):
        calls.append(('stop_receiver',))
        return 'finished'

    monkeypatch.setattr(module.instance_guard, 'acquire', FakeGuards(calls, others).acquire)
    monkeypatch.setattr(module.time, 'sleep', lambda s: None)
    monkeypatch.setattr(module.deploy, 'Adb', Adb)
    monkeypatch.setattr(module.deploy, 'find_adb', lambda explicit=None: explicit or 'adb')
    monkeypatch.setattr(module.deploy, 'deploy', fake_deploy)
    monkeypatch.setattr(module.deploy, 'stop_receiver', stop_receiver)
    monkeypatch.setattr(module.deploy, 'request_stop', lambda adb, timeout: calls.append(('request_stop',)))
    monkeypatch.setattr(module.deploy, 'keep_alive', lambda adb, timeout=3.0: None)
    monkeypatch.setattr(module.deploy, 'SESSION', {})
    monkeypatch.setattr(module.service_mode, 'tie_before_stop', lambda _adb: None)
    monkeypatch.setattr(module, 'already_deployed', lambda _adb: False)
    monkeypatch.setattr(module, 'reach_service_mode', lambda _adb: calls.append(('service-mode',)))
    monkeypatch.setattr(module, 'wait_for_goggles', lambda *a, **k: calls.append(('usb',)) or _FakeGoggles())
    monkeypatch.setattr(module, 'people_note', lambda: None)     # the line of thanks has its own tests
    monkeypatch.setattr(deadman, 'run_stream', lambda _sender, _argv: calls.append(('stream',)))
    monkeypatch.setattr(sys, 'argv', [str(REPO / MAC), *argv])
    return module, calls


@pytest.fixture
def signals_restored():
    """deadman.install() sets the process's SIGTERM / SIGHUP handlers: give pytest its own back."""
    saved = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGHUP)}
    yield
    for s, h in saved.items():
        signal.signal(s, h)
    for ka in deadman._INSTALLED:
        ka.stopped.set()


# -- one copy per Mac -----------------------------------------------------------------------------------------

@pytest.mark.parametrize('argv, text', [
    ([], None),
    (['--no-stream'], None),
    (['--detect'], notices.BUSY_OTHER_MODE.replace('{mode}', '--detect').rstrip()),
], ids=['stream', 'no-stream', 'detect'])
def test_second_copy_is_refused_before_any_device_call(monkeypatch, capsys, argv, text):
    module, calls = _rig(monkeypatch, argv, others=1)
    with pytest.raises(SystemExit) as e:
        module.main()
    assert e.value.code == module.SECOND_COPY_RC == 3
    assert calls == []                               # no USB, no adb, nothing sent to the goggles
    assert (text or module.SECOND_COPY_TEXT) in capsys.readouterr().out


@pytest.mark.parametrize('argv', [[], ['--no-stream'], ['--detect']], ids=['stream', 'no-stream', 'detect'])
def test_every_run_takes_the_guard_first_and_frees_it_last(monkeypatch, argv, signals_restored):
    module, calls = _rig(monkeypatch, argv)
    module.main()
    assert calls[0] == ('guard',) and calls[-1] == ('guard free',)
    assert calls.count(('guard free',)) == 1


def test_the_guard_is_freed_after_the_stop_that_gives_the_goggles_back(monkeypatch, signals_restored):
    module, calls = _rig(monkeypatch, [])
    module.main()
    assert calls[-2:] == [('stop_receiver',), ('guard free',)]


def test_stop_receiver_waits_for_a_copy_that_is_ending(monkeypatch, capsys):
    module, calls = _rig(monkeypatch, ['--stop-receiver'], others=2)
    module.main()
    assert calls == [('guard',), ('adb', 'adb'), ('stop_receiver',), ('guard free',)]
    assert 'waiting for it to end' in capsys.readouterr().out


def test_stop_receiver_is_never_refused(monkeypatch, capsys):
    module, calls = _rig(monkeypatch, ['--stop-receiver'], others=10 ** 6)
    monkeypatch.setattr(module, 'STOP_WAIT_S', 0)
    module.main()
    assert calls == [('adb', 'adb'), ('stop_receiver',)]
    assert 'stopping the receiver anyway' in capsys.readouterr().out


# -- quick stop on SIGTERM / SIGHUP ---------------------------------------------------------------------------

def _signal_in_stream(monkeypatch, calls, signum):
    """run_stream that sends `signum` to the launcher through the handler it left in place."""
    seen = {}

    def run_stream(_sender, _argv):
        calls.append(('stream',))
        handler = seen['handler'] = signal.getsignal(signum)
        dm = getattr(handler, '__self__', None)
        if isinstance(dm, deadman.Deadman):
            def exit_(code):
                raise Exited(code)
            dm.exit = exit_                          # never os._exit inside pytest
        handler(signum, None)                        # the menu-bar app's Stop / logout / kill

    monkeypatch.setattr(deadman, 'run_stream', run_stream)
    return seen


@pytest.mark.parametrize('signum', [signal.SIGTERM, signal.SIGHUP], ids=['SIGTERM', 'SIGHUP'])
def test_signal_during_the_stream_sends_the_stop_request(monkeypatch, signum, signals_restored):
    module, calls = _rig(monkeypatch, [])
    seen = _signal_in_stream(monkeypatch, calls, signum)
    with pytest.raises(Exited) as e:
        module.main()
    assert e.value.args == (deadman.EXIT_CODE,)
    assert getattr(seen['handler'], '__func__', None) is deadman.Deadman.on_signal
    assert calls.index(('request_stop',)) > calls.index(('stream',))


def test_sigterm_with_no_restore_sends_no_stop_request(monkeypatch, signals_restored):
    module, calls = _rig(monkeypatch, ['--no-restore'])
    _signal_in_stream(monkeypatch, calls, signal.SIGTERM)
    module.main()                                    # unwinds like Ctrl+C: the receiver stays for the next start
    assert ('stream',) in calls
    assert ('request_stop',) not in calls and ('stop_receiver',) not in calls
