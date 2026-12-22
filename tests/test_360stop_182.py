"""Lane 182-360stop (G8 1.8.1, 19.12.2026 13:37, Goggles 3): DeoVR pressed while the PC picture ran. The window stopped
the picture session cleanly (its closed-path watchdog set SELinux back at 13:37:09) and started the 360 session at
once. That session's probe of /data/local/tmp passed although these goggles close the folder under enforcing, so it
took the 1.5.0 order: its watchdog was started at 13:37:14, 5 s after the restore, under enforcing and before the
SELinux write, without WD_CLOSED. Right after [1/6] the PC read "could not read the watchdog's group (cg_noread)": the
watchdog had already ended without a line in its log. The session streamed with no watchdog, its stop said "did not
finish the stop", SELinux stayed permissive and every later stop said Problem until a reboot. In the four clean A/B
tries (14:27-14:42) the same switch took the closed order and the new watchdog started 10-12 s after the restore.

Reading (not proven on the device): for a few seconds after our watchdog sets SELinux back, these goggles still let
the root shell write in the folder (round 3 saw the stat and the reads pass after a permissive period), so the probe
passes; a watchdog started then loses its folder on its first tick and exits silently. Fake adb only."""
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import deploy_goggles3 as dg
import notices
from test_fix_tmp_order import PROBE, Unit, fresh, ls_line
from test_fix_tmp_order_r3 import START, Cached, assert_clean_end, run

WD_PROC = dg.WD_PROC
STOP_REQUEST = f'touch {dg.WD_STOPF}'
PC_SELINUX_WRITE = re.compile(r'^busybox devmem 0x[0-9A-F]+ 8 0x0[01]$')


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.delenv('SHRAMKO_SELINUX_SCAN', raising=False)
    monkeypatch.delenv('SHRAMKO_RX_METRICS', raising=False)
    monkeypatch.setattr(dg, 'SESSION', fresh())
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT power-cycle')
    monkeypatch.setattr(notices, 'UNINSTALL_DONE', 'UNINSTALL-DONE-TEXT')
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)


class AfterSession(Cached):
    """Closed-folder goggles (Cached) as the 13:37 switch met them. When a watchdog of ours sets SELinux back, a short
    leftover begins: while it lasts and SELinux is enforcing, the probe's write passes and a watchdog start lands and
    writes 'watching', but that watchdog ends on its first tick without a word: its state file keeps 'watching',
    WD_PROC shows no process, its cgroup file cannot be read and nothing acts on a stop request. The next SELinux
    write of the PC ends the leftover (in the field it was over within seconds)."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.leftover, self.wd_dead, self.dead_starts = False, False, 0

    def shell(self, cmd, check=False, timeout=60):
        if self.leftover and self.shut():
            if cmd == PROBE:
                self.calls.append(cmd)
                return ls_line(self.mode) + 'tmp_write=ok\n'
            if START in cmd:
                self.calls.append(cmd)
                self.wd_env = re.search(r'((?:WD_\w+=\S+ )*)setsid', cmd).group(1)
                self.wd_starts += 1
                self.dead_starts += 1
                self.watchdog, self.wd_proc, self.wd_dead = 'watching', False, True
                return ''
        if self.wd_dead and cmd == dg.WD_CGROUP_CMD:
            self.calls.append(cmd)
            return 'cg_noread\n'
        if self.wd_dead and cmd == STOP_REQUEST:
            self.calls.append(cmd)
            self.wd_stop_requests += 1
            return ''
        out = super().shell(cmd, check=check, timeout=timeout)
        if cmd == dg.WD_STOP or START in cmd:
            self.wd_dead = False
        if PC_SELINUX_WRITE.match(cmd):
            self.leftover = False
        return out

    def _watchdog_acts(self):
        super()._watchdog_acts()
        if self._enforcing():
            self.leftover = True


class OpenActingLeft(Unit):
    """Goggles like ours (open folder) with 'acting' left in the state file by a watchdog cut off in its stop; WD_PROC
    answers from the fake watchdog model."""

    def __init__(self, **kw):
        super().__init__(closed=False, **kw)
        self.watchdog = 'acting'

    def shell(self, cmd, check=False, timeout=60):
        if cmd == WD_PROC:
            self.calls.append(cmd)
            return ('wd=4242\n' if self.watchdog == 'watching' else '') + 'wd_check=done\n'
        return super().shell(cmd, check=check, timeout=timeout)


def one_session(adb):
    """One window session in the same process (gui/stream.py runs the launcher in a thread: SESSION stays, new_run
    resets the per-run flags): deploy, then the stop hook."""
    dg.new_run()
    lines = []
    dg.deploy(adb, log=lines.append, warn=lines.append)
    dg.stop_receiver(adb, log=lines.append, warn=lines.append)
    return '\n'.join(lines)


def permissive_writes(adb, since=0):
    return [i for i, c in enumerate(adb.calls) if i >= since and PC_SELINUX_WRITE.match(c) and c.endswith(' 0x00')]


def starts(adb, since=0):
    return [i for i, c in enumerate(adb.calls) if i >= since and START in c]


def test_360_switch_right_after_the_restore_keeps_the_closed_order():
    """The 13:37 switch: the picture session, then the 360 session at once in the same window process."""
    adb = AfterSession()
    assert_clean_end(adb, one_session(adb))
    assert dg.SESSION['closed_tmp'] and adb.leftover            # the folder answered closed; the leftover begins
    text = one_session(adb)
    assert_clean_end(adb, text)
    assert adb.dead_starts == 0, text                             # no watchdog started under enforcing
    assert dg.SESSION['closed_tmp'] and adb.wd_env.startswith('WD_CLOSED=deploy '), text
    assert 'found /data/local/tmp closed on these goggles' in text
    assert len(permissive_writes(adb)) == 2 and adb.wd_writes == 2        # one permissive write, one restore each


def test_new_process_right_after_a_closed_session_checks_its_watchdog_before_the_selinux_write():
    """The same moment in a new window process (nothing remembered): the closed watchdog's 'acting' with no process
    is the only trace of the last session, so the 1.5.0-order watchdog must still run two ticks after it reported
    'watching' before SELinux is switched; it does not, so the closed order follows."""
    adb = AfterSession()
    assert_clean_end(adb, run(adb, 'deploy'))
    assert adb.leftover and adb.watchdog == 'acting'
    n = len(adb.calls)
    text = run(adb, 'deploy')
    assert_clean_end(adb, text)
    assert adb.dead_starts == 1 and dg.SESSION['closed_tmp'] and dg.SESSION.get('closed_seen'), text
    assert 'ended within its first seconds' in text
    c, dead = adb.calls, starts(adb, n)[0]
    check = c.index(WD_PROC, dead)
    write = permissive_writes(adb, n)[0]
    assert dead < check < c.index(dg.WD_STOP, check) < write, c[dead:write + 1]     # no SELinux write unguarded
    assert starts(adb, write) and adb.wd_env.startswith('WD_CLOSED=deploy ')


def test_control_open_folder_with_acting_left_keeps_the_1_5_0_order_after_one_check():
    adb = OpenActingLeft()
    text = run(adb, 'deploy')
    assert_clean_end(adb, text)
    assert not dg.SESSION['closed_tmp'] and adb.wd_env == '' and not dg.SESSION.get('closed_seen'), text
    c, start = adb.calls, starts(adb)[0]
    assert c.index(WD_PROC, start) < permissive_writes(adb)[0]      # the one extra read, before the SELinux write
    n = len(adb.calls)
    text = run(adb, 'deploy')                                       # its own stop wrote 'done': no extra read now
    assert_clean_end(adb, text)
    assert not dg.SESSION['closed_tmp'] and adb.wd_env == '' and WD_PROC not in adb.calls[n:]


def test_control_fresh_closed_goggles_take_the_closed_order_by_the_probe_alone():
    adb = AfterSession()
    text = one_session(adb)
    assert_clean_end(adb, text)
    assert 'found /data/local/tmp closed on these goggles' not in text
    assert dg.SESSION['closed_tmp'] and dg.SESSION.get('closed_seen') and adb.dead_starts == 0


def test_control_a_permissive_start_is_remembered_as_doubt_for_the_window():
    """adversary r3 A2 kept a permissive start's closed order for that run only. 183-stopfix 5c (G8 1.8.2 A/B: Analog
    FPV's Try, a picture session, then DeoVR lost its watchdog in 1 of 3 runs) replaces that: a permissive start cannot
    tell an open folder from a closed one, so the next session of the same window on the same unit keeps the closed
    order (1.2.0, works on every unit); review 3 scopes it to that unit and power-on (tests/test_183_stopfix.py), and a
    unit whose boot id is not read (this fake) keeps it for its serial. It is not a closed folder (closed_seen). A new
    process (nothing remembered) on goggles like ours takes the 1.5.0 order again."""
    adb = Unit(closed=False)
    adb.mem[dg.KNOWN_BUILDS['01.00.1400'] + 1] = 0
    assert_clean_end(adb, one_session(adb))
    assert dg.SESSION['closed_tmp'] and not dg.SESSION.get('closed_seen') and list(dg.SESSION['permissive_seen'].values()) == [None]
    text = one_session(adb)
    assert_clean_end(adb, text)
    assert dg.SESSION['closed_tmp'] and 'found these goggles permissive at an earlier start' in text, text
    text = run(adb, 'deploy')
    assert_clean_end(adb, text)
    assert not dg.SESSION['closed_tmp'] and adb.wd_env == '', text
