"""Train 1.3.1, lane p131-a stage 2: one running copy per PC, placement of the guard in main() and rc 3 in run().

No device, no USB, no adb: the guard is replaced by a fake and every device step by a recorder. A second copy
must exit with rc 3 before any call to Adb, find_adb, reach_service_mode, restore_usb, selfcheck or winpnp.
"""
import builtins
import functools
import itertools
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import shramko_goggles_link as sl  # noqa: E402
import instance_guard  # noqa: E402
import notices  # noqa: E402

DEVICE_CALLS = ('Adb', 'find_adb', 'reach_service_mode', 'restore_usb', 'selfcheck', 'uninstall', 'scan_report',
                'deadman.install')


class Stop(Exception):
    """Raised by the first device step on paths that are allowed to go on (ends main() in the test)."""


class FakeGuard:
    def release(self):
        pass


def _forbidden_input(*a, **k):
    raise AssertionError('input() called')


@pytest.fixture
def rig(monkeypatch, tmp_path):
    import deploy_goggles3 as deploy
    calls, out, guard_calls = [], [], []
    monkeypatch.setenv('APPDATA', str(tmp_path))
    monkeypatch.setattr(builtins, 'input', _forbidden_input)
    monkeypatch.setattr(sl, 'start_log', lambda: None)
    monkeypatch.setattr(sl, 'environment_report', lambda: '')
    monkeypatch.setattr(sl, 'quick_edit_off', lambda *a: None)
    monkeypatch.setattr(sl, 'update_check_at_start', lambda *a: None)
    monkeypatch.setattr(sl, 'log_only', lambda text: None)
    monkeypatch.setattr(sl, 'say', lambda text='': out.append(text))

    def rec(name, result=None):
        def f(*a, **k):
            calls.append(name)
            return result
        return f

    monkeypatch.setattr(sl, 'reach_service_mode', rec('reach_service_mode'))
    monkeypatch.setattr(sl, 'restore_usb', rec('restore_usb', 0))
    monkeypatch.setattr(sl, 'selfcheck', rec('selfcheck', 0))
    monkeypatch.setattr(sl, 'bind_winusb_elevated', rec('bind_winusb_elevated', 0))
    monkeypatch.setattr(deploy, 'Adb', rec('Adb', object()))
    monkeypatch.setattr(deploy, 'find_adb', rec('find_adb', 'adb-simulated'))
    monkeypatch.setattr(deploy, 'uninstall', rec('uninstall'))
    monkeypatch.setattr(deploy, 'scan_report', rec('scan_report'))

    winpnp = types.ModuleType('winpnp')
    winpnp.__getattr__ = lambda name: rec('winpnp.' + name)
    monkeypatch.setitem(sys.modules, 'winpnp', winpnp)
    deadman = types.ModuleType('deadman')
    deadman.install = rec('deadman.install')
    deadman.session_active = lambda *a: False
    monkeypatch.setitem(sys.modules, 'deadman', deadman)

    answers = []                           # what acquire() returns, in order; empty = another copy (None)

    def acquire(*a, **k):
        guard_calls.append('acquire')
        return answers.pop(0) if answers else None

    monkeypatch.setattr(instance_guard, 'acquire', acquire)
    real_wait_free = instance_guard.wait_free
    tick = itertools.count()
    monkeypatch.setattr(instance_guard, 'wait_free',
                        functools.partial(real_wait_free, sleep=lambda s: None, clock=lambda: next(tick)))

    def main(*argv):
        monkeypatch.setattr(sys, 'argv', ['shramko_goggles_link.py', *argv])
        with pytest.raises(SystemExit) as e:
            sl.main()
        return e.value.code

    return types.SimpleNamespace(main=main, calls=calls, out=out, guard_calls=guard_calls, answers=answers,
                                 monkeypatch=monkeypatch)


def _device_calls(calls):
    return [c for c in calls if c in DEVICE_CALLS or c.startswith('winpnp.')]


def test_second_plain_start_prints_already_running_and_touches_nothing(rig):
    assert rig.main() == 3
    assert _device_calls(rig.calls) == []
    assert '\n'.join(rig.out).strip() == notices.ALREADY_RUNNING.strip()


@pytest.mark.parametrize('mode', ['--selfcheck', '--restore-usb', '--scan-report'])
def test_busy_modes_beside_a_running_copy(rig, mode):
    assert rig.main(mode) == 3
    assert _device_calls(rig.calls) == []
    assert rig.out == [notices.BUSY_OTHER_MODE.replace('{mode}', mode).rstrip()]
    assert '{mode}' not in rig.out[0] and mode in rig.out[0]


def test_uninstall_waits_then_times_out_with_rc_3(rig):
    assert rig.main('--uninstall') == 3
    assert _device_calls(rig.calls) == []
    assert rig.out == [notices.UNINSTALL_WAITS.rstrip()]          # said once, nothing else
    assert len(rig.guard_calls) > 3                               # it kept trying for the whole wait


def test_uninstall_after_two_waits_calls_uninstall_once(rig):
    rig.answers.extend([None, None, None, FakeGuard()])
    rig.monkeypatch.setattr(sys, 'argv', ['shramko_goggles_link.py', '--uninstall'])
    sl.main()
    assert rig.calls.count('uninstall') == 1
    assert rig.guard_calls == ['acquire'] * 4
    assert rig.out[0] == notices.UNINSTALL_WAITS.rstrip()
    assert rig.calls.index('deadman.install') < rig.calls.index('uninstall')


@pytest.mark.parametrize('argv', [['--help'], ['--version'], ['--about'], ['--bind-winusb', 'x', 'y', 'z']])
def test_modes_without_a_device_never_take_the_guard(rig, argv):
    rig.monkeypatch.setattr(sys, 'argv', ['shramko_goggles_link.py', *argv])
    try:
        sl.main()
    except SystemExit as e:
        assert e.code in (0, None)
    assert rig.guard_calls == []
    assert _device_calls(rig.calls) == []


def test_first_copy_takes_the_guard_before_the_first_device_step(rig):
    rig.answers.append(FakeGuard())
    order = []
    rig.monkeypatch.setattr(sl, 'reach_service_mode', lambda *a, **k: (_ for _ in ()).throw(Stop()))
    import deploy_goggles3 as deploy

    def find_adb(*a, **k):
        order.append(list(rig.guard_calls))
        return 'adb-simulated'

    rig.monkeypatch.setattr(deploy, 'find_adb', find_adb)
    rig.monkeypatch.setattr(sys, 'argv', ['shramko_goggles_link.py', '--scan-report'])
    with pytest.raises(Stop):
        sl.main()
    assert order == [['acquire']]


def _run_with(monkeypatch, code, owns_console=True):
    out, sleeps = [], []

    def main():
        raise SystemExit(code)

    monkeypatch.setattr(sl, 'main', main)
    monkeypatch.setattr(sl, 'say', lambda text='': out.append(text))
    monkeypatch.setattr(sl, '_owns_console', lambda: owns_console)
    monkeypatch.setattr(sl, '_stop_bundled_adb', lambda: None)
    monkeypatch.setattr(sl.time, 'sleep', lambda s: sleeps.append(s))
    monkeypatch.setattr(builtins, 'input', _forbidden_input)
    monkeypatch.setitem(sl.LOG, 'path', 'C:/somewhere/run.log')
    monkeypatch.setattr(sys, 'argv', ['shramko_goggles_link.py'])
    return sl.run(), out, sleeps


def test_rc_3_closes_its_own_window_after_10_s_without_enter(monkeypatch):
    code, out, sleeps = _run_with(monkeypatch, 3)
    assert code == 3 and sleeps == [10]
    assert not any('report' in t or 'Press Enter' in t for t in out)


def test_rc_3_in_a_terminal_returns_at_once(monkeypatch):
    code, out, sleeps = _run_with(monkeypatch, 3, owns_console=False)
    assert code == 3 and sleeps == [] and out == []


def test_rc_1_still_shows_the_report_and_asks_enter(monkeypatch):
    asked = []
    monkeypatch.setattr(builtins, 'input', lambda *a: asked.append(a) or '')
    out = []
    monkeypatch.setattr(sl, 'main', lambda: (_ for _ in ()).throw(SystemExit(1)))
    monkeypatch.setattr(sl, 'say', lambda text='': out.append(text))
    monkeypatch.setattr(sl, '_owns_console', lambda: True)
    monkeypatch.setattr(sl, '_stop_bundled_adb', lambda: None)
    monkeypatch.setitem(sl.LOG, 'path', 'C:/somewhere/run.log')
    monkeypatch.setattr(sys, 'argv', ['shramko_goggles_link.py'])
    assert sl.run() == 1
    assert len(asked) == 1 and any('report' in t for t in out)


def test_texts_are_contract_4_verbatim():
    flat = {n: ' '.join(getattr(notices, n).split()) for n in ('ALREADY_RUNNING', 'UNINSTALL_WAITS',
                                                                'BUSY_OTHER_MODE')}
    assert flat['ALREADY_RUNNING'] == ('Shramko Goggles Link is already running in another window. This window '
                                       'does nothing and closes by itself. To stop the picture, close the other '
                                       'window.')
    assert flat['UNINSTALL_WAITS'] == ('Shramko Goggles Link is still running in another window. Close that '
                                       'window; the removal starts here by itself as soon as it is closed.')
    assert flat['BUSY_OTHER_MODE'] == ('Shramko Goggles Link is running in another window, so {mode} was not '
                                       'started. Close that window first.')
