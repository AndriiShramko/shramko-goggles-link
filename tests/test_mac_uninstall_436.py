"""#436: `goggles_link_mac.py --uninstall` removes the receiver files and starts no picture; an option the launcher and
the sender both do not know is refused before the goggles are touched. Every device call is a fake and no signal
handler is set, so this runs on Windows and Linux too (test_mac_launcher_one_copy_sigterm.py is POSIX only)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'mac'))
import deadman  # noqa: E402
import deploy_goggles3 as deploy  # noqa: E402
import goggles_link_mac as launcher  # noqa: E402
import notices  # noqa: E402


class _Guard:
    def __init__(self, calls):
        self.calls = calls

    def release(self):
        self.calls.append('guard free')


@pytest.fixture
def calls(monkeypatch):
    seen = []

    class Adb:
        def __init__(self, executable):
            seen.append('adb')

        def forward(self, port):
            seen.append('forward')

    def acquire(name=None, log=None):
        seen.append('guard')
        return _Guard(seen)

    def deployed(*_a, **_k):
        seen.append('deploy')

    def removed(adb, log=print):
        seen.append('uninstall')
        log(notices.UNINSTALL_DONE)

    monkeypatch.setattr(launcher.instance_guard, 'acquire', acquire)
    monkeypatch.setattr(deploy, 'Adb', Adb)
    monkeypatch.setattr(deploy, 'find_adb', lambda explicit=None: 'adb')
    monkeypatch.setattr(deploy, 'deploy', deployed)
    monkeypatch.setattr(deploy, 'uninstall', removed)
    monkeypatch.setattr(deploy, 'stop_receiver', lambda *_a, **_k: seen.append('stop') or 'finished')
    monkeypatch.setattr(deploy, 'SESSION', {})
    monkeypatch.setattr(launcher.service_mode, 'tie_before_stop', lambda _adb: None)
    monkeypatch.setattr(launcher, 'already_deployed', lambda _adb: False)
    monkeypatch.setattr(launcher, 'reach_service_mode', lambda _adb: seen.append('service mode'))
    monkeypatch.setattr(launcher, 'people_note', lambda: seen.append('note'))
    monkeypatch.setattr(deadman, 'install', lambda *_a, **_k: seen.append('keep-alive'))
    monkeypatch.setattr(deadman, 'marking', lambda log: log)
    monkeypatch.setattr(deadman, 'run_stream', lambda _sender, argv: seen.append('stream'))
    return seen


def _main(monkeypatch, *argv):
    monkeypatch.setattr(sys, 'argv', ['goggles_link_mac.py', *argv])
    launcher.main()


@pytest.mark.parametrize('running', [False, True], ids=['no receiver', 'a receiver of an earlier run'])
def test_uninstall_removes_the_files_and_starts_no_picture(monkeypatch, capsys, calls, running):
    monkeypatch.setattr(launcher, 'already_deployed', lambda _adb: running)
    _main(monkeypatch, '--uninstall')
    # the keep-alive first: the goggles' watchdog acts without it; no people's note, no deploy, no stream
    assert calls == ['guard', 'adb', 'keep-alive', 'service mode', 'uninstall', 'guard free']
    out = capsys.readouterr().out
    assert 'Uninstall finished' in out and 'Streaming to the goggles' not in out


def test_uninstall_beside_a_running_copy_touches_nothing(monkeypatch, capsys, calls):
    monkeypatch.setattr(launcher.instance_guard, 'acquire', lambda name=None, log=None: None)
    with pytest.raises(SystemExit) as e:
        _main(monkeypatch, '--uninstall')
    assert e.value.code == launcher.SECOND_COPY_RC and calls == []
    assert notices.BUSY_OTHER_MODE.replace('{mode}', '--uninstall').rstrip() in capsys.readouterr().out


@pytest.mark.parametrize('error, wanted, absent', [
    (deploy.SelinuxWriteMismatch('not the value we wrote'), ['stopped for safety', 'not the value we wrote',
                                                            notices.RECOVERY], []),
    (deploy.SelinuxNoAnswer('no answer'), ['stopped for safety', 'no answer'], [notices.RECOVERY]),
    (deploy.TmpRefused('folder closed'), ['/data/local/tmp', 'folder closed'], ['report file']),   # none is written here
    (RuntimeError('Analog FPV runs on the goggles'), ['Uninstall stopped', 'Analog FPV runs on the goggles'], []),
    (deploy.UninstallFailed('some receiver files are still on the goggles'), ['still on the goggles'], []),
], ids=['selinux', 'silent', 'tmp', 'runtime', 'left'])
def test_a_failed_removal_says_why_and_is_not_a_success(monkeypatch, calls, error, wanted, absent):
    def fails(adb, log=print):
        raise error
    monkeypatch.setattr(deploy, 'uninstall', fails)
    with pytest.raises(SystemExit) as e:
        _main(monkeypatch, '--uninstall')
    text = str(e.value.code)
    assert all(w in text for w in wanted), text
    assert not any(a in text for a in absent), text
    assert calls[-1] == 'guard free' and 'stream' not in calls


@pytest.mark.parametrize('argv', [['--uninstal-all'], ['--fps', 'fast'], ['--uninstall', '--fps', '60'],
                                  ['--uninstall', '--detect']])
def test_a_wrong_option_stops_before_the_goggles(monkeypatch, capsys, calls, argv):
    with pytest.raises(SystemExit) as e:
        _main(monkeypatch, *argv)
    assert e.value.code == 2 and calls == []
    said = capsys.readouterr()
    assert argv[0].lstrip('-') in said.out + said.err


def test_the_streams_own_options_still_pass(monkeypatch, calls):
    _main(monkeypatch, '--source', 'test', '--zoom', '1.5', '--fps', '60')
    assert calls == ['guard', 'adb', 'keep-alive', 'service mode', 'deploy', 'stream', 'guard free', 'note']
