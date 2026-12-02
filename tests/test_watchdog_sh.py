"""natartos_watchdog.sh in a POSIX shell against a made-up goggles (tests/watchdog_harness.py), lane t1-d.
Timeouts in these runs: no client 3 ticks, first client 5, stall 4 (the script's defaults are 20/90/60 s)."""
import pytest

from watchdog_harness import (ADDR, BYTE, ENFORCING, FLOWING, PERMISSIVE, WD_PID_OTHER, Goggles, drop_client_at,
                              find_sh, pc_blocked_at)

pytestmark = pytest.mark.skipif(find_sh() is None, reason='no POSIX shell on this machine')

ORDER = ['busybox pkill -9 eyepiece_bridge', 'kill -9 700', 'kill 400', 'start dji_glasses',
         'mount -o remount,ro /vendor', f'busybox devmem {BYTE} 8 0x01']


def in_order(calls, wanted):
    i = 0
    for c in calls:
        if i < len(wanted) and c.startswith(wanted[i]):
            i += 1
    return i == len(wanted)


def test_client_present_and_frames_flowing_never_acts(tmp_path):
    g = Goggles(tmp_path)
    g.hook(FLOWING)
    r = g.run(WD_MAX_TICKS=40)
    assert g.ticks() > 40, r.stderr            # ran until the tick limit stopped it
    assert g.calls() == [c for c in g.calls() if c.startswith(('kill -0', 'tick limit'))]
    assert g.writes() == [] and g.read('sim/word').strip() == PERMISSIVE
    assert g.read('tmp/natartos_watchdog.state').strip() == 'watching'


def test_client_gone_acts_once_in_order_after_timeout(tmp_path):
    g = Goggles(tmp_path)
    g.hook(drop_client_at(6))
    r = g.run()
    assert r.returncode == 0, r.stderr
    calls = g.calls()
    assert in_order(calls, ORDER), calls
    assert sum(c.startswith('busybox pkill') for c in calls) == 1
    assert g.writes() == [f'busybox devmem {BYTE} 8 0x01']          # exactly one write
    assert g.read('sim/word').strip() == ENFORCING
    lines = g.read('sim/calls').splitlines()
    pk = next(i for i, c in enumerate(lines) if c.startswith('busybox pkill'))
    assert sum(c.startswith('sleep') for c in lines[:pk]) == 6 + 3 - 1   # client gone at tick 6, 3 ticks later
    log = g.log()
    assert 'no PC client for 3 s' in log and 'set back to enforcing' in log and 'done' in log
    assert g.read('sim/svc').strip() == 'running' and g.read('sim/vendor').strip() == 'ro'
    assert g.read('tmp/natartos_inject.pid') is None and g.read('tmp/natartos_watchdog.restore') is None
    assert g.read('tmp/natartos_watchdog.pid') is None
    assert g.read('tmp/natartos_watchdog.state').strip() == 'done'


def test_short_gap_shorter_than_timeout_does_not_act(tmp_path):
    g = Goggles(tmp_path)
    # client away for ticks 4-5 (2 ticks < 3), then back with frames
    g.hook(FLOWING + 'case "$1" in 4|5) head -2 "$ROOT/proc/net/tcp" > "$ROOT/t.n"; mv "$ROOT/t.n" "$ROOT/proc/net/tcp";; '
           '6) printf "%s\\n" "   3: 0100007F:A5B4 0100007F:9C40 01 0" >> "$ROOT/proc/net/tcp";; esac\n')
    g.run(WD_MAX_TICKS=20)
    assert not any(c.startswith('busybox pkill') for c in g.calls())
    assert g.writes() == []


def test_wrong_bytes_no_write(tmp_path):
    g = Goggles(tmp_path, word='0x01000101')
    g.hook(drop_client_at(2))
    r = g.run()
    assert r.returncode == 0, r.stderr
    assert g.writes() == []
    assert 'nothing written' in g.log() and 'read=0x01000101' in g.log()
    assert in_order(g.calls(), ORDER[:-1])                 # the rest of the stop still happens


def test_already_enforcing_no_write(tmp_path):
    g = Goggles(tmp_path, word=ENFORCING)
    g.hook(drop_client_at(2))
    g.run()
    assert g.writes() == []


def test_bad_restore_file_no_write(tmp_path):
    g = Goggles(tmp_path)
    g.put('tmp/natartos_watchdog.restore', f'{ADDR} 0x17B7000 {PERMISSIVE}\n')   # byte is not addr+1
    g.hook(drop_client_at(2))
    g.run()
    assert g.writes() == [] and 'restore file not valid' in g.log()


def test_no_restore_file_no_write(tmp_path):
    g = Goggles(tmp_path, restore=False)
    g.hook(drop_client_at(2))
    g.run()
    assert g.writes() == [] and 'no restore file' in g.log()


def test_read_back_mismatch_never_writes_twice(tmp_path):
    g = Goggles(tmp_path)
    g.put('sim/stuck', '1')
    g.hook(drop_client_at(2))
    g.run()
    assert len(g.writes()) == 1 and 'read-back mismatch' in g.log()


def test_stop_request_acts_at_once_when_frames_stop(tmp_path):
    g = Goggles(tmp_path)
    # frames flow until tick 3; at tick 3 the PC writes the stop file and stops sending (client still there)
    g.hook('[ "$1" -lt 3 ] && { ' + FLOWING.strip() + '; }; [ "$1" -eq 3 ] && : > "$ROOT/tmp/natartos_watchdog.stop"\n')
    r = g.run()
    assert r.returncode == 0, r.stderr
    assert 'the PC asked to stop' in g.log()
    assert g.ticks() < 3 + 4 + 16          # acted before the stall time (4) would have; +16 = stop's own waits
    first = g.read('sim/calls').splitlines()
    pk = next(i for i, c in enumerate(first) if c.startswith('busybox pkill'))
    assert sum(c.startswith('sleep') for c in first[:pk]) <= 4
    assert in_order(g.calls(), ORDER)


def test_stop_request_waits_while_frames_flow(tmp_path):
    g = Goggles(tmp_path)
    g.put('tmp/natartos_watchdog.stop', '')
    g.hook(FLOWING)
    g.run(WD_MAX_TICKS=15)
    assert not any(c.startswith('busybox pkill') for c in g.calls())


def test_stalled_client_acts_after_stall_time(tmp_path):
    g = Goggles(tmp_path)               # client connected, nothing arrives (PC asleep with the link up)
    g.run()
    assert 'nothing arrived for 4 s' in g.log()
    assert in_order(g.calls(), ORDER)


def test_no_first_client_acts_after_grace(tmp_path):
    g = Goggles(tmp_path, client=False)
    g.run()
    assert 'no PC client came within 5 s' in g.log()
    assert in_order(g.calls(), ORDER)


def test_second_instance_refuses(tmp_path):
    g = Goggles(tmp_path)
    g.proc_entry(WD_PID_OTHER, 'sh\0/vendor/natartos/natartos_watchdog.sh\0')
    g.put('tmp/natartos_watchdog.pid', WD_PID_OTHER + '\n')
    r = g.run()
    assert r.returncode == 3
    assert 'another watchdog runs' in g.log()
    assert g.read('tmp/natartos_watchdog.pid').strip() == WD_PID_OTHER
    assert [c for c in g.calls() if not c.startswith('kill -0')] == []


def test_stale_pid_file_is_taken_over(tmp_path):
    g = Goggles(tmp_path)
    g.put('tmp/natartos_watchdog.pid', '4242\n')        # no such process
    g.hook(drop_client_at(2))
    r = g.run()
    assert r.returncode == 0 and 'done' in g.log()


def test_new_session_takes_the_pid_file_and_old_one_exits_without_acting(tmp_path):
    g = Goggles(tmp_path)
    g.hook(FLOWING.strip() + '; [ "$1" -eq 3 ] && echo 9999 > "$ROOT/tmp/natartos_watchdog.pid"\n')
    r = g.run()
    assert r.returncode == 0
    assert 'not ours any more' in g.log()
    assert not any(c.startswith('busybox pkill') for c in g.calls())


# -- the PC's keep-alive (adversary review: probes and pauses without a client or frames) ------------------
ALIVE_UNTIL_12 = '[ "$1" -le 12 ] && [ $(($1 % 2)) = 0 ] && touch "$ROOT/tmp/natartos_watchdog.alive"\n'


def ticks_before_act(g):
    lines = g.read('sim/calls').splitlines()
    pk = next(i for i, c in enumerate(lines) if c.startswith('busybox pkill'))
    return sum(c.startswith('sleep') for c in lines[:pk])


def test_keepalive_holds_off_no_client_then_acts_when_it_stops(tmp_path):
    g = Goggles(tmp_path)
    g.hook(drop_client_at(2) + ALIVE_UNTIL_12)             # client gone at 2, the PC still there (probing)
    r = g.run()
    assert r.returncode == 0, r.stderr
    assert ticks_before_act(g) >= 12 + 3 - 1 and 'no PC client for 3 s' in g.log()
    assert g.writes() == [f'busybox devmem {BYTE} 8 0x01']
    assert g.read('tmp/natartos_watchdog.alive') is None


def test_keepalive_holds_off_the_stall_rule(tmp_path):
    g = Goggles(tmp_path)                                   # client connected, nothing read (a pause)
    g.hook(ALIVE_UNTIL_12)
    g.run()
    assert ticks_before_act(g) >= 12 + 4 - 1 and 'nothing arrived for 4 s' in g.log()


def test_keepalive_holds_off_the_first_client_grace(tmp_path):
    g = Goggles(tmp_path, client=False)                     # deploy and probes before the first client
    g.hook(ALIVE_UNTIL_12)
    g.run()
    assert ticks_before_act(g) >= 12 + 5 - 1 and 'no PC client came within 5 s' in g.log()


def test_stop_request_wins_over_keepalive(tmp_path):
    g = Goggles(tmp_path)
    g.hook('touch "$ROOT/tmp/natartos_watchdog.alive"; [ "$1" -eq 3 ] && touch "$ROOT/tmp/natartos_watchdog.stop"\n')
    g.run()
    assert ticks_before_act(g) <= 4 and 'the PC asked to stop' in g.log()


# -- round 5, rule B: a read-back mismatch is remembered on the goggles as state 'blocked' --------------

def test_read_back_mismatch_leaves_state_blocked_not_done(tmp_path):
    g = Goggles(tmp_path)
    g.put('sim/stuck', '1')
    g.hook(drop_client_at(2))
    g.run()
    assert len(g.writes()) == 1 and g.state() == 'blocked'


def test_pc_blocked_state_survives_the_watchdogs_stop(tmp_path):
    g = Goggles(tmp_path)
    g.hook(pc_blocked_at(1) + drop_client_at(2))
    g.run()
    assert g.writes() == [] and 'kill -9 700' in g.calls() and g.state() == 'blocked'
