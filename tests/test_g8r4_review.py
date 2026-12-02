"""Review of the gate-4 fix: WD_STOP waits for an acting watchdog, patterns with or without a separator."""
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
for sub in ('orchestrator', 'tests'):
    p = str(REPO / sub)
    if p not in sys.path:
        sys.path.insert(0, p)

import deploy_goggles3 as dg                      # noqa: E402
from watchdog_harness import find_sh               # noqa: E402

needs_sh = pytest.mark.skipif(find_sh() is None, reason='no POSIX shell')


def _wd_stop_in_fake(root, state='acting'):
    """WD_STOP against a fake /proc and state file; kill/sleep/rm are recorded, nothing real is touched.
    The third sleep turns the state to 'done'. Reading /proc/17/cmdline removes pid 17 (a short-lived fork)."""
    r = root.as_posix()
    (root / 'state').write_text(state + '\n')
    prelude = (
        f'R={r}; '
        'pidof() { command cat "$R/pidof_$1"; }; '
        'rm() { :; }; '
        'sleep() { echo s >> "$R/sleeps"; n=$(( $(wc -l < "$R/sleeps") )); '
        '[ "$n" -ge 3 ] && echo done > "$R/state"; return 0; }; '
        'kill() { if [ "$1" = -0 ]; then shift; for x in "$@"; do [ -d "$R/proc/$x" ] || return 1; done; '
        'return 0; fi; n=0; [ -f "$R/sleeps" ] && n=$(( $(wc -l < "$R/sleeps") )); '
        'echo "kill $* after $n" >> "$R/kills"; return 0; }; '
        'cat() { command cat "$@"; rc=$?; case "$1" in "$R/proc/17/cmdline") command rm -rf "$R/proc/17";; esac; '
        'return $rc; }; ')
    script = prelude + dg.WD_STOP.replace(dg.WD_STATE, f'{r}/state').replace('/proc/', f'{r}/proc/')
    return subprocess.run([find_sh(), '-c', script], capture_output=True, text=True, timeout=60)


def _kills(root):
    f = root / 'kills'
    return f.read_text().splitlines() if f.exists() else []


@needs_sh
def test_wd_stop_waits_while_the_watchdog_acts_even_if_a_fork_of_it_exits(tmp_path):
    for pid in ('11', '17'):
        (tmp_path / 'proc' / pid).mkdir(parents=True)
        (tmp_path / 'proc' / pid / 'cmdline').write_bytes(b'sh\0/data/local/tmp/natartos_watchdog.sh\0')
    (tmp_path / 'pidof_sh').write_text('11 17\n')
    r = _wd_stop_in_fake(tmp_path)
    assert 'watchdog_stopped' in r.stdout, r.stderr
    kills = _kills(tmp_path)
    assert kills and all(int(k.rsplit(' ', 1)[1]) >= 3 for k in kills), kills


@needs_sh
def test_wd_stop_does_not_wait_when_every_watchdog_pid_is_gone(tmp_path):
    (tmp_path / 'proc' / '17').mkdir(parents=True)
    (tmp_path / 'proc' / '17' / 'cmdline').write_bytes(b'sh\0/data/local/tmp/natartos_watchdog.sh\0')
    (tmp_path / 'pidof_sh').write_text('17\n')
    r = _wd_stop_in_fake(tmp_path)
    assert 'watchdog_stopped' in r.stdout, r.stderr
    assert [k.rsplit(' ', 1)[1] for k in _kills(tmp_path)] == ['0']
