"""I4 (1.7.0, reports A-20261207-0008, A-20261209-0012/-0014): the [5/6] wait for dji_glasses with the loader.
(a) adb's own words for a lost device end the round at once (after [4/6], at the inject launch, at each poll), so
the launcher's 'Starting over' applies and inject.sh is never started or polled on a lost transport; (b) the wait goes
on past the 12 polls only while inject.sh's log shows a start in progress, bounded by time.monotonic(); (c) the stop's
text keeps its start and carries the goggles' facts. Fake adb and a fake clock, no device; nothing new is written."""
import pytest

import deploy_goggles3 as dg
import shramko_goggles_link as sl
from test_deploy_stale_bridge import clean, goggles, run  # noqa: F401 - clean is an autouse fixture there

LAUNCH = 'setsid sh /vendor/natartos/inject.sh'
POLL = 'echo loader='
LOOK = 'natartos_inject.log 2>&1'
LOST = 'error: no device with transport id 3'


def rig(polls=(), looks=(), launch='', after_ro=None):
    """polls: the answers of the loader polls in order (then '' for ever); looks: LOADER_LOOK's answers in order (the
    last one repeats); after_ro: every command after the [4/6] remount,ro answers this (a lost transport)."""
    adb, _ = goggles(1)
    plain, polls, looks, seen = adb.shell, list(polls), list(looks), {'ro': False, 'polls': 0, 'looks': 0}

    def shell(cmd, check=False, timeout=60):
        if after_ro is not None and seen['ro']:
            adb.calls.append(cmd)
            return after_ro
        if cmd.startswith('mount -o remount,ro /vendor'):
            seen['ro'] = True
        if LAUNCH in cmd:
            adb.calls.append(cmd)
            return launch
        if POLL in cmd:
            adb.calls.append(cmd)
            seen['polls'] += 1
            return polls.pop(0) if polls else ''
        if LOOK in cmd:
            adb.calls.append(cmd)
            seen['looks'] += 1
            return looks.pop(0) if len(looks) > 1 else (looks[0] if looks else '')
        return plain(cmd, check=check, timeout=timeout)
    adb.shell = shell
    return adb, seen


def tail(*lines):
    return ''.join('10:00:%02d %s\n' % (i, ln) for i, ln in enumerate(lines)) + \
        '[init.svc.dji_glasses]: [stopped]\npid=\nbin=/system/bin/dji_glasses\n'


STARTING = tail('stopped init service dji_glasses', 'start dji_glasses LD_PRELOAD=x')


# (a) adb's own words


def test_adbs_words_after_4_of_6_end_the_round_before_inject_sh(clean):  # noqa: F811
    adb, seen = rig(after_ro=LOST + '\n')
    err, lines = run(adb)
    assert err is not None and LOST in str(err) and sl.LEFT_IN_SETUP in str(err)    # the launcher starts over
    assert not any(LAUNCH in c for c in adb.calls) and seen['polls'] == 0 and seen['looks'] == 0
    assert not str(err).startswith(dg.LOADER_FAILED)


def test_adbs_words_at_the_inject_launch_end_it_without_a_poll(clean):  # noqa: F811
    adb, seen = rig(launch='error: device offline\n')
    err, _ = run(adb)
    assert err is not None and 'error: device offline' in str(err)
    assert seen['polls'] == 0 and seen['looks'] == 0


def test_adbs_words_at_a_poll_end_it_at_that_poll(clean):  # noqa: F811
    adb, seen = rig(polls=['', '', 'adb: error: closed\n'])
    err, _ = run(adb)
    assert err is not None and 'error: closed' in str(err) and seen['polls'] == 3 and seen['looks'] == 0


def test_a_shells_own_not_found_is_not_adbs_words(clean):  # noqa: F811
    adb, seen = rig(polls=['sh: pidof: not found\n'], looks=[tail('exited code=139')])
    err, _ = run(adb)
    assert str(err).startswith(dg.LOADER_FAILED) and seen['polls'] == dg.LOADER_POLLS


# (b) the wait while inject.sh is starting


def test_a_loader_that_comes_up_after_12_polls_within_the_deadline_is_taken(clean):  # noqa: F811
    adb, seen = rig(polls=[''] * 15 + ['loader=901\n'], looks=[STARTING])
    err, lines = run(adb)
    assert err is None, err
    assert seen['polls'] == 16 and any('still starting dji_glasses' in ln for ln in lines)
    assert any(ln.startswith('[6/6]') for ln in lines)


def test_the_wait_is_bounded_by_the_clock_not_by_polls(clean):  # noqa: F811
    adb, seen = rig(looks=[STARTING])
    start = clean.now
    err, _ = run(adb)
    assert str(err).startswith(dg.LOADER_FAILED + ' (')
    assert dg.LOADER_POLLS < seen['polls'] <= dg.LOADER_WAIT_S + 1
    assert clean.now - start <= dg.LOADER_WAIT_S + 15          # the stop after it waits a little on the fake clock


def test_give_up_ends_the_wait_at_once_with_its_words(clean):  # noqa: F811
    gave_up = tail('start dji_glasses LD_PRELOAD=x', 'exited code=139', 'respawn #1 in 2s',
                   'start dji_glasses LD_PRELOAD=x', 'exited code=139', 'GIVE UP: 5 crashes in 9s')
    adb, seen = rig(looks=[tail('start dji_glasses LD_PRELOAD=x', 'exited code=139', 'respawn #1 in 2s'), gave_up])
    err, _ = run(adb)
    assert 'GIVE UP: 5 crashes in 9s' in str(err) and str(err).startswith(dg.LOADER_FAILED)
    assert seen['polls'] == dg.LOADER_POLLS + 1


def test_a_new_exit_while_waiting_ends_it_at_once(clean):  # noqa: F811
    crashed = tail('stopped init service dji_glasses', 'start dji_glasses LD_PRELOAD=x', 'exited code=134')
    adb, seen = rig(looks=[STARTING, crashed])
    err, _ = run(adb)
    assert 'exited code=134' in str(err) and seen['polls'] == dg.LOADER_POLLS + 1


@pytest.mark.parametrize('look', [tail('exited code=139'), tail('GIVE UP: 5 crashes in 9s'), '',
                                  'could not be read: x'])
def test_no_start_in_progress_stops_after_12_polls_as_before(clean, look):  # noqa: F811
    adb, seen = rig(looks=[look])
    err, _ = run(adb)
    assert str(err).startswith(dg.LOADER_FAILED) and seen['polls'] == dg.LOADER_POLLS and seen['looks'] == 1


# (c) the facts in the stop's text


def test_the_stops_text_carries_the_goggles_facts(clean):  # noqa: F811
    look = (tail('exited code=139') + '[init.svc.dji_glasses]: [stopped]\n[init.svc.glasses_ui]: [running]\n')
    adb, _ = rig(looks=[look])
    err, _ = run(adb)
    text = str(err)
    assert text.startswith(dg.LOADER_FAILED + ' (inject.log: 10:00:00 exited code=139;')
    assert 'service dji_glasses: stopped' in text and 'pid: none' in text
    assert "services with 'glass': dji_glasses, glasses_ui" in text and '/system/bin/dji_glasses: present' in text


def test_nothing_read_says_unknown_not_a_guess():
    s = dg.loader_summary('could not be read: x')
    assert s == ("inject.log: no line; service dji_glasses: unknown; pid: unknown; services with 'glass': none; "
                 '/system/bin/dji_glasses: unknown')


def test_a_new_inject_sh_is_never_started_twice(clean):  # noqa: F811
    adb, _ = rig(looks=[STARTING])
    run(adb)
    assert sum(LAUNCH in c for c in adb.calls) == 1                     # (d) no automatic second inject.sh run


# the stop after it: the recovery ladder stays when 'nothing came back' was seen while permissive


def ladder(getenforce):
    from fake_adb import FakeAdb
    adb = FakeAdb(props={'ro.product.device': 'e3t_zv902'},
                  handlers=[(r'^getenforce', lambda m: getenforce), (r'natartos_watchdog\.log', lambda m: '')],
                  ui={'svc': 'running', 'loop': [], 'ours': [], 'stock': []})
    log, warned = [], []
    ok = dg.restore_stock_ui(adb, log=log.append, warn=warned.append)
    return ok, ' '.join(warned)


def test_nothing_came_back_while_permissive_keeps_the_recovery_ladder(clean):  # noqa: F811
    ok, warned = ladder('Permissive')
    assert ok is False and 'RECOVERY-TEXT' in warned and 'did not bring their own screen program back' in warned


def test_a_blind_shell_gives_the_power_cycle_words_not_the_ladder(clean):  # noqa: F811
    ok, warned = ladder('Enforcing')
    assert ok is False and warned == dg.BLIND_UNKNOWN and 'RECOVERY-TEXT' not in warned
