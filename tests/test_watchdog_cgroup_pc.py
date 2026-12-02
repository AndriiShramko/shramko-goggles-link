"""p132-a stage 2 (D4): after [6/6] the PC reads the watchdog's cgroup once, read-only, never refuses.
Against tests/fake_adb.py; no device is touched."""
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import deploy_goggles3 as dg
from fake_adb import WD_CGROUP_INSIDE, WD_CGROUP_OUTSIDE
from test_deploy_guard import vendor_adb

QUIET = 'runs outside the USB service'


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False})
    monkeypatch.setattr(dg, 'selinux_permissive', lambda adb, log=print: True)
    sleeps = []
    monkeypatch.setattr(dg.time, 'sleep', sleeps.append)
    return sleeps


def deploy(adb):
    lines, warns = [], []
    dg.deploy(adb, log=lines.append, warn=warns.append)     # must not raise in any case here
    return lines, warns


def cg_reads(adb):
    return [c for c in adb.calls if '/cgroup' in c]


def test_outside_is_one_quiet_line():
    adb = vendor_adb()
    lines, warns = deploy(adb)
    assert dg.SESSION['wd_cgroup'] == 'outside'
    assert cg_reads(adb) == [dg.WD_CGROUP_CMD]
    assert sum(QUIET in ln for ln in lines) == 1 and warns == []
    assert not any(dg.WD_CGROUP_WARN in ln for ln in lines)
    # read after [6/6] and the forward, never before
    assert adb.calls.index(dg.WD_CGROUP_CMD) > adb.calls.index('forward %d' % dg.EP_PORT)


def test_inside_warns_once_and_deploy_goes_on(clean):
    adb = vendor_adb()
    adb.wd_cgroup = WD_CGROUP_INSIDE
    lines, warns = deploy(adb)
    assert dg.SESSION['wd_cgroup'] == 'inside'
    assert warns == [dg.WD_CGROUP_WARN]
    assert sum(dg.WD_CGROUP_WARN in ln for ln in lines) == 1
    assert len(cg_reads(adb)) == dg.WD_CGROUP_WAIT_S + 1          # re-read once per second, up to 5 s
    assert clean.count(1) >= dg.WD_CGROUP_WAIT_S
    assert dg.WD_STOP_REQUEST not in adb.calls                     # no stop: the stream goes on
    # a reconnect round in the same launcher process: no new read, no second warning
    adb2 = vendor_adb()
    adb2.wd_cgroup = WD_CGROUP_INSIDE
    lines2, warns2 = deploy(adb2)
    assert cg_reads(adb2) == [] and warns2 == []
    assert not any(dg.WD_CGROUP_WARN in ln for ln in lines2)


def test_inside_then_outside_within_the_wait():
    adb = vendor_adb()
    adb.wd_cgroup = [WD_CGROUP_INSIDE, WD_CGROUP_INSIDE, WD_CGROUP_OUTSIDE]
    lines, warns = deploy(adb)
    assert dg.SESSION['wd_cgroup'] == 'outside' and warns == []
    assert len(cg_reads(adb)) == 3 and sum(QUIET in ln for ln in lines) == 1


def test_adb_timeout_is_unknown_and_deploy_goes_on():
    adb = vendor_adb()
    adb.handlers.insert(0, (r'/proc/\$p/cgroup', lambda m: 'adb timed out after 10 s'))
    lines, warns = deploy(adb)
    assert dg.SESSION['wd_cgroup'] == 'unknown' and warns == []
    assert any("could not read the watchdog's group" in ln and 'timed out' in ln for ln in lines)
    assert dg.WD_STOP_REQUEST not in adb.calls


def test_exception_in_the_read_is_unknown():
    adb = vendor_adb()

    def boom(m):
        raise RuntimeError('adb shell failed')
    adb.handlers.insert(0, (r'/proc/\$p/cgroup', boom))
    lines, warns = deploy(adb)
    assert dg.SESSION['wd_cgroup'] == 'unknown' and warns == []


def test_no_pid_file_is_unknown():
    adb = vendor_adb()
    adb.watchdog_fails = True              # the watchdog never started: no pid file
    lines, warns = deploy(adb)
    assert dg.SESSION['wd_cgroup'] == 'unknown'
    assert any('no pid file' in ln for ln in lines)


def test_command_is_read_only():
    cmd = dg.WD_CGROUP_CMD
    assert '>' not in cmd.replace('2>/dev/null', '')
    assert '/acct' not in cmd and 'cgroup.procs' not in cmd
    assert not re.search(r'\b(echo|printf)\b[^;]*\d', cmd)          # echo only of fixed markers
    assert re.findall(r'\becho (\S+)', cmd) == ['cg_nopid;;', 'cg_noread;;']


def test_parser():
    assert dg._cpuacct_path(WD_CGROUP_INSIDE) == '/uid_0/pid_5009'
    assert dg._cpuacct_path(WD_CGROUP_OUTSIDE) == '/'
    assert dg._cpuacct_path('3:cpu,cpuacct:/uid_0/pid_1\n') == '/uid_0/pid_1'
    assert dg._cpuacct_path('2:cpuacctx:/uid_0\n0::/\n') is None
    assert dg._cpuacct_path('') is None
