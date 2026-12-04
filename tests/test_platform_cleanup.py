"""macOS/Linux launchers must use the checked receiver stop on hard exits."""
import importlib.util
import sys
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parents[1]


def _load(name):
    path = REPO / name
    spec = importlib.util.spec_from_file_location(path.stem.replace('-', '_') + '_cleanup_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _rig(monkeypatch, name, argv, stream=None):
    module = _load(name)
    calls = []

    class Adb:
        def __init__(self, executable):
            calls.append(('adb', executable))

        def forward(self, port):
            calls.append(('forward', port))

    monkeypatch.setattr(module.deploy, 'Adb', Adb)
    monkeypatch.setattr(module.deploy, 'find_adb', lambda explicit=None: explicit or 'adb')
    monkeypatch.setattr(module.deploy, 'deploy', lambda *args, **kwargs: calls.append(('deploy',)))
    def stop_receiver(*args, **kwargs):
        calls.append(('stop_receiver',))
        return 'finished'

    monkeypatch.setattr(module.deploy, 'stop_receiver', stop_receiver)
    monkeypatch.setattr(module.deploy, 'SESSION', {})
    monkeypatch.setattr(module, 'already_deployed', lambda _adb: False)
    monkeypatch.setattr(module, 'reach_service_mode', lambda _adb: calls.append(('service-mode',)))
    monkeypatch.setattr(module.signal, 'signal', lambda *args: calls.append(('signal',)))

    import deadman
    monkeypatch.setattr(deadman, 'install', lambda *args, **kwargs: calls.append(('keepalive',)))
    monkeypatch.setattr(deadman, 'marking', lambda log: log)
    monkeypatch.setattr(deadman, 'session_active', lambda session: False)

    def run_stream(_sender, _argv):
        calls.append(('stream',))
        if stream is not None:
            raise stream

    monkeypatch.setattr(deadman, 'run_stream', run_stream)
    monkeypatch.setattr(sys, 'argv', [str(REPO / name), *argv])
    return module, calls


@pytest.mark.parametrize('name', ['mac/goggles_link_mac.py', 'linux/goggles_link_linux.py'])
@pytest.mark.parametrize('stream', [None, KeyboardInterrupt()])
def test_hard_exit_stops_receiver(monkeypatch, name, stream):
    module, calls = _rig(monkeypatch, name, [], stream=stream)
    module.main()
    assert calls[-1] == ('stop_receiver',)


@pytest.mark.parametrize('name', ['mac/goggles_link_mac.py', 'linux/goggles_link_linux.py'])
def test_error_exit_stops_receiver(monkeypatch, name):
    module, calls = _rig(monkeypatch, name, [], stream=RuntimeError('sender failed'))
    with pytest.raises(RuntimeError, match='sender failed'):
        module.main()
    assert calls[-1] == ('stop_receiver',)


@pytest.mark.parametrize('name', ['mac/goggles_link_mac.py', 'linux/goggles_link_linux.py'])
@pytest.mark.parametrize('mode', [['--no-restore'], ['--no-stream']])
def test_explicit_handoff_does_not_stop_receiver(monkeypatch, name, mode):
    module, calls = _rig(monkeypatch, name, mode)
    module.main()
    assert ('stop_receiver',) not in calls


@pytest.mark.parametrize('name', ['mac/goggles_link_mac.py', 'linux/goggles_link_linux.py'])
def test_stop_receiver_command_runs_only_checked_stop(monkeypatch, name):
    module, calls = _rig(monkeypatch, name, ['--stop-receiver'])
    module.main()
    assert calls == [('adb', 'adb'), ('stop_receiver',)]


@pytest.mark.parametrize('name', ['mac/goggles_link_mac.py', 'linux/goggles_link_linux.py'])
@pytest.mark.parametrize('result', ['finished', 'ended', 'left'])
def test_stop_receiver_command_reports_cleanup_result_to_process(monkeypatch, name, result):
    module, _calls = _rig(monkeypatch, name, ['--stop-receiver'])
    monkeypatch.setattr(module.deploy, 'stop_receiver', lambda *args, **kwargs: result)
    if result == 'finished':
        module.main()
    else:
        with pytest.raises(SystemExit, match=f'incomplete \\({result}\\)'):
            module.main()


@pytest.mark.parametrize('name', ['mac/goggles_link_mac.py', 'linux/goggles_link_linux.py'])
@pytest.mark.parametrize('result', ['ended', 'left'])
def test_stop_receiver_command_reports_adopted_cleanup_from_fresh_session(monkeypatch, name, result):
    """The menu's helper starts in a fresh process, so it has no prior SESSION ownership."""
    module, _calls = _rig(monkeypatch, name, ['--stop-receiver'])
    session = {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False,
               'receiver_started': False, 'unrestorable': False}
    monkeypatch.setattr(module.deploy, 'SESSION', session)

    def adopted_stop(_adb, **_kwargs):
        assert session['receiver_started'] is False
        return result

    monkeypatch.setattr(module.deploy, 'stop_receiver', adopted_stop)
    with pytest.raises(SystemExit, match=f'incomplete \\({result}\\)'):
        module.main()


def test_mac_gui_hard_stop_invokes_checked_launcher_cleanup():
    text = (REPO / 'mac' / 'menubar_app.py').read_text(encoding='utf-8')
    hard_stop = text[text.index('def _restore_goggles'):text.index('# ---- the flow')]
    assert "[PYTHON, LAUNCHER, '--stop-receiver']" in hard_stop
    assert "'touch /data/local/tmp/fb_stop'" in hard_stop
