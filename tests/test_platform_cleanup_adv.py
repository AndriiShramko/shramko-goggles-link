"""Adversarial checks of PR #118 round 2 (intake 20): exit status of `--stop-receiver` on macOS and Linux.

The menu-bar Stop treats exit status 0 as "the goggles are clean" and skips its fallback, so every result
other than 'finished' (and any result we do not know yet) must end the process with a non-zero status.
Nothing here starts a launcher process or talks to adb: the launchers are imported with deploy patched.
"""
import pytest

from test_platform_cleanup import _rig

LAUNCHERS = ['mac/goggles_link_mac.py', 'linux/goggles_link_linux.py']


def _exit_status(code):
    """The status the interpreter gives for SystemExit(code): None -> 0, int -> itself, anything else -> 1."""
    if code is None:
        return 0
    if isinstance(code, int):
        return code
    return 1


@pytest.mark.parametrize('name', LAUNCHERS)
@pytest.mark.parametrize('result', ['ended', 'left', None, 'unknown-future-state'])
def test_stop_receiver_not_finished_exits_non_zero(monkeypatch, name, result):
    module, _calls = _rig(monkeypatch, name, ['--stop-receiver'])
    monkeypatch.setattr(module.deploy, 'stop_receiver', lambda *args, **kwargs: result)
    with pytest.raises(SystemExit) as caught:
        module.main()
    assert _exit_status(caught.value.code) != 0


@pytest.mark.parametrize('name', LAUNCHERS)
def test_stop_receiver_finished_exits_zero(monkeypatch, name):
    module, calls = _rig(monkeypatch, name, ['--stop-receiver'])
    assert module.main() is None
    assert calls == [('adb', 'adb'), ('stop_receiver',)]


@pytest.mark.parametrize('name', LAUNCHERS)
def test_stop_receiver_mode_never_deploys_or_streams(monkeypatch, name):
    module, calls = _rig(monkeypatch, name, ['--stop-receiver'])
    monkeypatch.setattr(module.deploy, 'stop_receiver',
                        lambda *args, **kwargs: calls.append(('stop_receiver',)) or 'left')
    with pytest.raises(SystemExit):
        module.main()
    names = [call[0] for call in calls]
    assert not {'deploy', 'service-mode', 'keepalive', 'stream', 'forward'} & set(names)


@pytest.mark.xfail(strict=True, reason='round-1 major finding still open at faea11b: the stop in finally '
                                       'is unconditional (Windows guards it with stop_once)')
@pytest.mark.parametrize('name', LAUNCHERS)
def test_no_stop_when_goggles_were_never_reached(monkeypatch, name):
    module, calls = _rig(monkeypatch, name, [])

    def refused(_adb):
        raise SystemExit('service mode refused')

    monkeypatch.setattr(module, 'reach_service_mode', refused)
    with pytest.raises(SystemExit):
        module.main()
    assert ('stop_receiver',) not in calls
