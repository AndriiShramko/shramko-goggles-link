"""Train 1.3.1, lane p131-a stage 2: one running copy per PC, placement of the guard in main() and rc 3 in run().

No device, no USB, no adb: the guard is replaced by a fake and every device step by a recorder. A second copy
must exit with rc 3 before any call to Adb, find_adb, reach_service_mode, restore_usb, selfcheck or winpnp.
"""
import builtins
import functools
import itertools
import os
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import shramko_goggles_link as sl  # noqa: E402

REAL_UPDATE_HOOK = sl.update_check_at_start           # the rig stubs it; stage 3 tests put it back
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
    monkeypatch.setattr(sl, 'window_default', lambda: False)   # lead 25: no options = the window on Windows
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
    deadman.reset_stats_progress = lambda: None          # t3-d d0 (R-b1 part 2): called before every sender run
    deadman.in_picture_retry = lambda: False
    deadman.stats_progress = lambda line: True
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


@pytest.mark.parametrize('mode', ['--restore-usb', '--scan-report'])
def test_busy_modes_beside_a_running_copy(rig, mode):
    assert rig.main(mode) == 3
    assert _device_calls(rig.calls) == []
    assert rig.out == [notices.BUSY_OTHER_MODE.replace('{mode}', mode).rstrip()]
    assert '{mode}' not in rig.out[0] and mode in rig.out[0]


@pytest.mark.parametrize('extra', [[], [sl.BRIDGE_FLAG]])
def test_selfcheck_runs_beside_a_running_copy_without_the_guard(rig, extra):
    """Lead 18.12.2026: --selfcheck opens no USB link, no adb server and no goggles, so a user runs it while the
    program is open (G7 got rc 3 "running in another window"). It never asks for the guard and never treats the
    open copy's frame cap as a leftover."""
    rig.monkeypatch.setattr(sl, 'sim_cap_leftover', lambda: rig.calls.append('sim_cap_leftover'))
    rig.monkeypatch.setattr(sl, 'assistant_gate', lambda *a, **k: rig.calls.append('assistant_gate'))
    assert rig.main('--selfcheck', *extra) == 0
    assert rig.calls == ['selfcheck']
    assert rig.guard_calls == []
    assert rig.out == []


@pytest.mark.parametrize('argv, text', [
    ([], notices.ALREADY_RUNNING.strip()),
    (['--cli'], notices.ALREADY_RUNNING.strip()),
    (['--selfcheck', '--restore-usb'], notices.BUSY_OTHER_MODE.replace('{mode}', '--restore-usb').rstrip()),
])
def test_other_starts_still_refuse_a_second_copy(rig, argv, text):
    """Only --selfcheck alone goes without the guard: a plain start (the stream) and --selfcheck next to a mode that
    talks to the goggles still exit with rc 3 before any device step."""
    assert rig.main(*argv) == 3
    assert rig.guard_calls == ['acquire']
    assert _device_calls(rig.calls) == []
    assert '\n'.join(rig.out).strip() == text


def test_uninstall_waits_then_times_out_with_rc_3(rig):
    assert rig.main('--uninstall') == 3
    assert _device_calls(rig.calls) == []
    # WAITS said once; at the end one calm line that nothing was removed (review a r1 finding 2)
    assert rig.out == [notices.UNINSTALL_WAITS.rstrip(), notices.UNINSTALL_NOT_DONE.rstrip()]
    assert len(rig.guard_calls) > 3                               # it kept trying for the whole wait
    flat = ' '.join(notices.UNINSTALL_NOT_DONE.split())
    assert flat == ('Nothing was removed, because the other window is still open. Close that window, then start '
                    'the removal again.')
    assert all(len(line) <= 80 for line in notices.UNINSTALL_NOT_DONE.splitlines())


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


# --- stage 3: wiring of lanes b, c, d (contracts 2, 3, 4, 6) ---

BACK_TEXT = ('You pressed Back on the goggles: the picture has stopped and the goggles go back to their own menu; '
             'their own screen comes back in about 15 seconds. To show the screen again, start Shramko Goggles '
             'Link again.')                     # lane b2: the 15 s sentence (G8 H3/H4: 13 s and 15 s)
READY_TEXT = ('Put the goggles on. Leave this window open; to stop, press Back on the goggles, close this window '
              'or press Ctrl+C.')
UPDATE_TEXT = ('Once a day this program asks GitHub whether a newer version exists. Nothing about you or your '
               'goggles is sent. To switch this off, start it with --no-update-check.')


def test_back_stopped_and_start_sentence_are_contract_texts():
    assert ' '.join(notices.BACK_STOPPED.split()) == BACK_TEXT
    assert ' '.join(notices.START.split()).endswith(UPDATE_TEXT)
    assert ' '.join(sl.start_notice_text().split()).endswith(UPDATE_TEXT)


def test_launcher_passes_option_on():                 # contract 3, taken from 7731f89:tests/test_x264_args.py
    assert sl.check_argv(['--x264-threads=2']) is None
    assert sl.check_argv(['--x264-threads', '2']) == '--x264-threads'
    assert '--x264-threads' in sl.STREAM_PREFIXES
    usage = sl.usage()
    assert ('  --x264-threads=<n>        processor encoder only: 1 (default) = one slice per frame;\n'
            '                            more is faster on a weak PC but may break the picture') in usage
    assert usage.index('--encoder=') < usage.index('--x264-threads=')


class _Lost(Exception):
    pass


class _StreamError(Exception):
    pass


def _stream_rig(monkeypatch, back, lost_rounds=1, argv=('--goggles-buttons',)):
    """stream_rounds with a fake deploy and a fake sender; the sender loses the goggles `lost_rounds` times."""
    calls, out = [], []
    monkeypatch.setattr(sl, 'say', lambda text='': out.append(text))
    monkeypatch.setattr(sl, 'log_only', lambda text: None)
    monkeypatch.setattr(sl, 'remember_device', lambda name: None)
    monkeypatch.setattr(sl, 'reach_service_mode', lambda adb, first=False: calls.append('reach_service_mode'))
    monkeypatch.setattr(sl.time, 'sleep', lambda s: None)

    def ended_on_goggles(adb):
        calls.append(('ended_on_goggles', adb))
        return back

    deploy = types.SimpleNamespace(deploy=lambda adb, log=None, warn=None, **k: calls.append('deploy'),
                                   ended_on_goggles=ended_on_goggles,
                                   SelinuxWriteMismatch=type('SelinuxWriteMismatch', (Exception,), {}))
    left = [lost_rounds]

    def run(args, log=None):
        calls.append('run')
        if left[0]:
            left[0] -= 1
            raise _Lost('no frames')

    eyepiece_pc = types.SimpleNamespace(run=run, GogglesLost=_Lost, StreamError=_StreamError)
    sl.stream_rounds(list(argv), 'adb-simulated', object(), deploy, eyepiece_pc)
    return calls, out


def test_back_on_the_goggles_ends_after_one_round(monkeypatch):
    calls, out = _stream_rig(monkeypatch, back=True)
    assert calls == ['reach_service_mode', 'deploy', 'run', ('ended_on_goggles', 'adb-simulated')]
    assert notices.BACK_STOPPED.rstrip() in out
    assert not any('connection to the goggles ended' in t for t in out)


def test_lost_goggles_without_back_redeploys_as_1_3_0(monkeypatch):
    calls, out = _stream_rig(monkeypatch, back=False)
    assert calls == ['reach_service_mode', 'deploy', 'run', ('ended_on_goggles', 'adb-simulated'),
                     'reach_service_mode', 'deploy', 'run']
    assert notices.BACK_STOPPED.rstrip() not in out
    assert any('connection to the goggles ended' in t for t in out)


def test_back_check_error_counts_as_no_back(monkeypatch):
    log = []
    monkeypatch.setattr(sl, 'log_only', log.append)
    deploy = types.SimpleNamespace(ended_on_goggles=lambda adb: (_ for _ in ()).throw(OSError('adb gone')))
    assert sl.ended_on_goggles(deploy, 'adb') is False
    assert sl.ended_on_goggles(types.SimpleNamespace(), 'adb') is False          # lane b not merged yet
    assert sl.ended_on_goggles(types.SimpleNamespace(ended_on_goggles=lambda adb: 'yes'), 'adb') is False


def _plain_start(rig, run, *argv):
    """A first copy's plain stream start up to the sender, with every device step faked."""
    import deploy_goggles3 as deploy
    import eyepiece_pc
    rig.answers.append(FakeGuard())
    rig.monkeypatch.setattr(sl, 'remember_device', lambda name: None)
    rig.monkeypatch.setattr(deploy, 'deploy', lambda adb, log=None, warn=None, **k: rig.calls.append('deploy'))
    rig.monkeypatch.setattr(deploy, 'SESSION', {})
    rig.monkeypatch.setattr(eyepiece_pc, 'run', run)
    rig.monkeypatch.setattr(sys, 'argv', ['shramko_goggles_link.py', *argv])
    sl.main()


def test_ready_line_names_back_window_and_ctrl_c(rig):          # lane b2: only with --goggles-buttons
    def run(args, log=None):
        args.on_picture('desktop', 'libx264', 30, {'shown': 12})

    _plain_start(rig, run, '--goggles-buttons')
    assert READY_TEXT in rig.out
    assert any(t.startswith('READY: the goggles are showing your screen (12 frames') for t in rig.out)


def test_update_check_runs_on_a_plain_start_right_after_the_start_notice(rig):
    seen = []
    fake = types.ModuleType('update_notice')
    fake.at_start = lambda version, argv, page, say, log: seen.append((version, argv, page, say, log,
                                                                       len(rig.out)))
    fake.remember_device = lambda name: None
    rig.monkeypatch.setitem(sys.modules, 'update_notice', fake)
    rig.monkeypatch.setattr(sl, 'update_check_at_start', REAL_UPDATE_HOOK)
    _plain_start(rig, lambda args, log=None: None)
    assert len(seen) == 1
    version, argv, page, say, log, printed = seen[0]
    assert (version, argv, page, say, log) == (sl.__version__, [], sl.PAGE, sl.say, sl.log_only)
    assert rig.out[printed - 2] == sl.start_notice_text()          # START, then one empty line, then the check
    assert 'Adb' in rig.calls


@pytest.mark.parametrize('mode', ['--uninstall', '--scan-report'])
def test_update_check_never_runs_in_other_modes(rig, mode):
    seen = []
    fake = types.ModuleType('update_notice')
    fake.at_start = lambda *a: seen.append(a)
    rig.monkeypatch.setitem(sys.modules, 'update_notice', fake)
    rig.monkeypatch.setattr(sl, 'update_check_at_start', REAL_UPDATE_HOOK)
    rig.answers.append(FakeGuard())
    rig.monkeypatch.setattr(sys, 'argv', ['shramko_goggles_link.py', mode])
    sl.main()
    assert seen == []


def test_update_check_failure_is_only_logged(rig):
    log = []
    fake = types.ModuleType('update_notice')
    fake.at_start = lambda *a: (_ for _ in ()).throw(RuntimeError('feed down'))
    rig.monkeypatch.setitem(sys.modules, 'update_notice', fake)
    rig.monkeypatch.setattr(sl, 'log_only', log.append)
    REAL_UPDATE_HOOK([])
    assert any('update check: start hook failed' in t for t in log)


# -- 1.10.4: the elevated copy of --restore-usb runs while the copy that asked holds the one-copy guard ------------------
ELEVATED = ['--restore-usb-elevated']


@pytest.fixture
def elevated(monkeypatch):
    """The real restore_usb() of both copies, a PC with one goggles interface on WinUSB: (run(argv), what happened)."""
    import winpnp
    node = {'id': 'USB\\VID_2CA3&PID_0020&MI_04\\X', 'mi': 4, 'service': 'WINUSB'}
    seen = types.SimpleNamespace(admin=False, assistant=[], pnputil=[], asked=[], guard=[], out=[], in_child=False,
                                 opened_meanwhile=[], child_goggles=None)
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    monkeypatch.setitem(winpnp.SELECT, 'bus_name', None)
    monkeypatch.setattr(sl, 'start_log', lambda: None)
    monkeypatch.setattr(sl, 'log_only', lambda text: None)
    monkeypatch.setattr(sl, 'say', lambda text='': seen.out.append(text))
    monkeypatch.setattr(sl, 'cli_console', lambda: None)
    monkeypatch.setattr(builtins, 'input', _forbidden_input)
    monkeypatch.setattr(sl.time, 'sleep', lambda s: None)
    monkeypatch.setattr(winpnp, 'list_goggles', lambda *a, **k: [dict(node)])
    monkeypatch.setattr(winpnp, 'is_admin', lambda: seen.admin)
    monkeypatch.setattr(winpnp, 'dji_assistant_processes', lambda: list(seen.assistant))

    def pnputil(cmd, **kw):
        assert seen.admin, 'pnputil without administrator rights'
        seen.pnputil.append(cmd[1])
        node['service'] = 'usbccgp'
        return types.SimpleNamespace(returncode=0, stdout=b'', stderr=b'')
    monkeypatch.setattr(sl.subprocess, 'run', pnputil)

    def acquire(*a, **k):                       # the kernel object: taken by the first copy, refused to the second
        seen.guard.append(seen.in_child)
        return None if seen.in_child else FakeGuard()
    monkeypatch.setattr(instance_guard, 'acquire', acquire)

    def run(argv):
        with pytest.raises(SystemExit) as e:
            sl.main(list(argv))
        return e.value.code

    def run_elevated(args, wait_s=120, cancel=None):
        seen.asked.append(list(args))
        assert not seen.in_child, 'the hidden copy asked Windows again'
        seen.in_child, was = True, seen.admin
        seen.admin = True
        chosen = os.environ.pop('SHRAMKO_GOGGLES', None)       # Windows gives the elevated copy a fresh environment
        seen.assistant = seen.assistant or seen.opened_meanwhile
        try:
            code = run(args)
            seen.child_goggles = os.environ.pop('SHRAMKO_GOGGLES', None)
            return code
        finally:
            seen.in_child, seen.admin = False, was
            if chosen is not None:
                os.environ['SHRAMKO_GOGGLES'] = chosen
    monkeypatch.setattr(winpnp, 'run_elevated', run_elevated)
    return run, seen


def test_restore_usb_without_admin_rights_really_restores(elevated):
    run, seen = elevated
    assert run(['--restore-usb']) == 0
    assert seen.asked == [ELEVATED] and seen.guard == [False]              # the hidden copy never asks for the guard
    assert seen.pnputil == ['/remove-device', '/scan-devices']
    assert any(line.startswith('Restored: ') for line in seen.out)
    assert 'Done. DJI Assistant 2 can use the goggles again.' in seen.out


def test_the_elevated_restore_does_nothing_while_the_assistant_runs(elevated):
    run, seen = elevated
    seen.admin, seen.in_child, seen.assistant = True, True, [(7, 'DJI Assistant 2.exe')]
    assert run(ELEVATED) == sl.ASSISTANT_OPEN_RC and seen.pnputil == []


def test_the_elevated_restore_works_on_the_goggles_the_person_chose(elevated):
    run, seen = elevated
    assert run(['--restore-usb', '--goggles', 'Goggles Integra-B']) == 0
    assert seen.asked == [ELEVATED + ['--goggles', 'Goggles Integra-B']] and seen.child_goggles == 'Goggles Integra-B'
    seen.asked.clear()
    os.environ.pop('SHRAMKO_GOGGLES', None)


def test_the_assistant_opened_while_windows_asks_is_named_and_nothing_is_changed(elevated):
    run, seen = elevated
    seen.opened_meanwhile = [(7, 'DJI Assistant 2.exe')]
    with pytest.raises(sl.AssistantOpen) as e:
        sl.main(['--restore-usb'])
    assert str(e.value) == sl.ASSISTANT_OPEN_TEXT and seen.pnputil == []
    assert not any('Unplug' in line or line.startswith('Not changed') for line in seen.out)


@pytest.mark.parametrize('extra', [['--goggles'], ['--goggles', 'a', 'b'], ['--uninstall', 'x'], ['--cli']])
def test_the_elevated_restore_takes_no_other_command_line(elevated, extra):
    run, seen = elevated
    seen.admin = True
    run(ELEVATED + extra)
    assert seen.pnputil == []


def test_windows_tools_are_started_by_their_full_path():
    import winpnp
    path = winpnp.system_tool('pnputil.exe')
    assert path.lower().replace('/', '\\').endswith('\\system32\\pnputil.exe') and path[1:2] == ':'
    for f in ('shramko_goggles_link.py', 'orchestrator/winpnp.py'):
        assert "['pnputil'" not in (Path(sl.__file__).parent / f).read_text('utf-8')


def test_the_elevated_restore_without_the_rights_changes_nothing_and_never_asks_again(elevated):
    run, seen = elevated
    assert run(ELEVATED) == 1
    assert seen.pnputil == [] and seen.asked == []


def test_the_elevated_restore_is_not_an_option_for_people():
    assert sl.check_argv(ELEVATED) == ELEVATED[0] and ELEVATED[0] not in sl.usage()
    assert sl.is_elevated_copy(ELEVATED) and sl.is_elevated_copy(['--bind-winusb', 'x', 'y', 'z'])
    assert not sl.is_elevated_copy([]) and not sl.is_elevated_copy(['--restore-usb'])


@pytest.mark.parametrize('argv, asked', [(ELEVATED, 0), (ELEVATED + ['--goggles', 'Goggles Integra-B'], 0), (['--restore-usb'], 1)])
def test_only_a_person_at_the_console_is_asked_for_enter_when_the_assistant_is_open(monkeypatch, argv, asked):
    pressed = []
    monkeypatch.setattr(sl.sys, 'argv', ['shramko_goggles_link.py'] + argv)
    monkeypatch.setattr(sl, '_console_read', lambda: True)
    monkeypatch.setattr(sl, '_press_enter', lambda *a: pressed.append(1))
    monkeypatch.setattr(sl, '_stop_bundled_adb', lambda: None)
    monkeypatch.setattr(sl, 'LOG', dict(sl.LOG, path=None))
    sl._run_end(sl.ASSISTANT_OPEN_RC)
    assert len(pressed) == asked


def test_the_console_says_it_too_when_windows_has_no_dji_driver(elevated, monkeypatch):
    import winpnp
    run, seen = elevated
    seen.admin = False
    monkeypatch.setattr(sl, 'restore_after_lines', lambda nodes, after: ['Restored: X is no longer on WinUSB (driver now: none).'])
    assert run(['--restore-usb']) == 0
    assert sl.RESTORE_NO_DRIVER in '\n'.join(seen.out) and winpnp.system_tool('x.exe').endswith('x.exe')
