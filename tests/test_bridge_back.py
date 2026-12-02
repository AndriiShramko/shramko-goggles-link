"""Lane p131-b, stage 2: the bridge starts with -b (it holds the goggles buttons and ends on Back), the PC
reads a Back exit with ended_on_goggles (contract 2: read-only, never raises, doubt = False), and
stop_by_watchdog accepts a watchdog that already finished the stop by itself. Fake adb only."""
import pytest

import deploy_goggles3 as dg
import notices
from fake_adb import FakeAdb
from test_deadman import deploy_armed


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False,
                                        'receiver_started': False, 'unrestorable': False})
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT')
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)


# -- deploy starts the bridge with -b -------------------------------------------------------------

def test_deploy_starts_the_bridge_with_b_before_l(monkeypatch):
    adb = deploy_armed(monkeypatch)
    dg.deploy(adb, log=lambda s: None)
    starts = [c for c in adb.calls if 'exec ' + dg.BRIDGE_REMOTE in c]
    assert len(starts) == 1
    start = starts[0]
    assert f'exec {dg.BRIDGE_REMOTE} -b -l /data/local/tmp/eyepiece.log' in start
    assert start.index(' -b ') < start.index(' -l ')
    # an old session's Back line can never be read as this one's: the log is removed before the start
    assert start.index('rm -f /data/local/tmp/eyepiece.lock /data/local/tmp/eyepiece.log') < start.index('exec ')


# -- ended_on_goggles -----------------------------------------------------------------------------

def goggles(pid='', log='', reads=None):
    """Fake goggles answering the ended_on_goggles read with a bridge pid (maybe empty) and a log tail.
    reads: optional list of log tails, one per read (the last one repeats)."""
    seen = []

    def answer(m):
        tail = log if reads is None else reads[min(len(seen), len(reads) - 1)]
        seen.append(tail)
        return f'pid={pid}\n{tail}'
    adb = FakeAdb(handlers=[(r'^echo pid=\$\(pidof eyepiece_bridge\); tail -n 20 /data/local/tmp/eyepiece\.log',
                             answer)])
    adb.reads = seen
    return adb


BACK_CLICK = 'back: buttons grabbed (gpio_keys, omc_keys)\nback: key down at +7.41 s\nBack clicked\n exiting\n'
BACK_HELD = 'back: buttons grabbed (gpio_keys)\nBack held\n exiting\n'


@pytest.mark.parametrize('log', [BACK_CLICK, BACK_HELD, 'Back clicked\n exiting'])
def test_back_exit_is_read_as_ended(log):
    adb = goggles(pid='', log=log)
    assert dg.ended_on_goggles(adb) is True
    # read-only: one command, only pidof and tail
    assert adb.calls == [dg.ENDED_CMD]


def test_bridge_still_running_is_not_ended():
    adb = goggles(pid='4321', log=BACK_CLICK)
    assert dg.ended_on_goggles(adb) is False


def test_no_back_line_is_not_ended_after_one_retry():
    adb = goggles(pid='', log='back: buttons grabbed (gpio_keys)\nclient connected\n')
    assert dg.ended_on_goggles(adb) is False
    assert len(adb.reads) == 2          # one retry for a log not flushed yet, never more


def test_back_line_flushed_late_is_found_on_the_retry():
    adb = goggles(pid='', reads=['back: buttons grabbed (gpio_keys)\n', BACK_CLICK])
    assert dg.ended_on_goggles(adb) is True
    assert len(adb.reads) == 2


def test_adb_timeout_is_not_ended():
    adb = FakeAdb(handlers=[(r'pidof eyepiece_bridge', lambda m: 'adb timed out after 5 s')])
    assert dg.ended_on_goggles(adb) is False


@pytest.mark.parametrize('exc', [RuntimeError('adb: device offline'), TimeoutError('timed out'), OSError('gone')])
def test_adb_error_is_not_ended_and_never_raises(exc):
    class Broken(FakeAdb):
        def shell(self, cmd, check=False, timeout=60):
            self.calls.append((cmd, timeout))
            raise exc
    adb = Broken()
    assert dg.ended_on_goggles(adb) is False
    assert adb.calls[0][1] <= 5             # contract 2: timeout 5 s


# -- stop_by_watchdog on a watchdog that already finished --------------------------------------------

def test_stop_by_watchdog_on_done_returns_true_quietly():
    adb = FakeAdb()
    adb.watchdog = 'done'        # the watchdog saw the receiver end (Back) and did the whole stop itself
    lines = []
    assert dg.stop_by_watchdog(adb, log=lines.append) is True
    assert not any('did not finish' in ln for ln in lines)
    assert any('had already set their own state back' in ln for ln in lines)
    assert adb.wd_stop_requests == 0         # nothing left to ask


def test_stop_by_watchdog_without_a_watchdog_is_still_false():
    adb = FakeAdb()
    assert dg.stop_by_watchdog(adb, log=lambda s: None) is False
