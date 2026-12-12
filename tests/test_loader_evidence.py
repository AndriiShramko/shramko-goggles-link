"""F8 (lead 37, reports A-20261209-0012 and -0014): dji_glasses did not come up with the loader and the report could not
say why. The run log now gets the goggles' own facts, read only, before the stop. Fake adb, no device."""
import re

import pytest

import deploy_goggles3 as dg
from test_deploy_stale_bridge import clean, goggles, run  # noqa: F401 - clean is an autouse fixture there

INJECT_LOG = '10:00:01 stopped init service dji_glasses\n10:00:03 start dji_glasses LD_PRELOAD=x\n10:00:04 exited code=139\n'


def no_loader(answer=INJECT_LOG + '[init.svc.dji_glasses]: [stopped]\npid=\n'):
    adb, _ = goggles(1)
    looked = []
    plain = adb.shell

    def shell(cmd, check=False, timeout=60):
        if 'natartos_inject.log 2>&1' in cmd:
            adb.calls.append(cmd)
            looked.append((cmd, timeout))
            if isinstance(answer, Exception):
                raise answer
            return answer
        return plain(cmd, check=check, timeout=timeout)
    adb.shell = shell
    adb.handlers.insert(0, (r'echo loader=', lambda m: ''))
    return adb, looked


def test_the_run_log_gets_the_goggles_own_facts(clean):  # noqa: F811
    adb, looked = no_loader()
    err, lines = run(adb)
    assert str(err).startswith(dg.LOADER_FAILED + ' (inject.log: 10:00:04 exited code=139;')   # I4 (c): facts after it
    log = '\n'.join(lines)
    assert 'loader check: 10:00:04 exited code=139' in log
    assert 'loader check: [init.svc.dji_glasses]: [stopped]' in log and 'loader check: pid=' in log
    assert len(looked) == 1 and looked[0][1] <= 6


def test_they_are_read_before_the_stop_and_write_nothing(clean):  # noqa: F811
    adb, looked = no_loader()
    run(adb)
    cmd = looked[0][0]
    at = adb.calls.index(cmd)
    stop = next(i for i, c in enumerate(adb.calls) if i > at and c.startswith('busybox pkill -9 eyepiece_bridge'))
    assert at < stop
    for part in cmd.split(';'):
        assert re.match(r'\s*(tail -n 20 \S+ 2>&1|getprop 2>/dev/null \| grep \S+|echo pid=\$\(pidof dji_glasses\)|'
                        r'echo bin=\$\(ls /system/bin/dji_glasses 2>/dev/null\))$', part), part


@pytest.mark.parametrize('answer', ['', OSError('adb gone')])
def test_no_answer_never_hides_the_failure_or_the_stop(clean, answer):  # noqa: F811
    adb, _ = no_loader(answer)
    err, lines = run(adb)
    assert str(err).startswith('dji_glasses did not come up with the loader (')    # I4 (c): the start unchanged
    assert any('loader check: ' + ('could not be read' if answer else '(no answer)') in ln for ln in lines)
    assert any(c.startswith('busybox pkill -9 eyepiece_bridge') for c in adb.calls[-30:])


def test_the_recovery_steps_stand_in_the_run_log_once(clean):  # noqa: F811
    """The launcher's `warn` is say(), which writes the run log too, beside `log`."""
    run_log, window = [], []
    dg._recovery(run_log.append, lambda t: (window.append(t), run_log.append(t)), 'The goggles did not answer.')
    text = '\n'.join(run_log)
    assert text.count('RECOVERY-TEXT') == 1 and 'The goggles did not answer.' in run_log[0]
    assert len(window) == 1 and window[0].endswith('RECOVERY-TEXT power-cycle')


def test_without_another_place_to_warn_the_log_has_the_steps(clean):  # noqa: F811
    for warn in (None, 'same'):
        out = []
        log = out.append if warn is None else (lambda t: out.append(t))
        dg._recovery(log, log if warn else None, 'X.')
        assert len(out) == 1 and out[0].endswith('RECOVERY-TEXT power-cycle')
