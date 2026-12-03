"""Lane t3-c-h8-read (H8 stage 1): when the goggles refuse the first upload, the PC reads a fixed read-only set
and logs it; nothing new is written and nothing has to be undone. Against tests/fake_adb.py only."""
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import deploy_goggles3 as dg
import notices
from fake_adb import FakeAdb

REFUSAL = ('push C:\\x\\natartos_watchdog.sh -> /data/local/tmp/natartos_watchdog.sh.tmp failed: adb: error: '
           'stat failed when trying to push to /data/local/tmp/natartos_watchdog.sh.tmp: Permission denied')
VENDOR_OK = '/dev/block/by-name/vendor on /vendor type ext4 (ro,seclabel,relatime)\n'
DF = ('Filesystem 1K-blocks Used Available Use% Mounted on\n'
      '/dev/block/by-name/vendor 300000 250000 50000 50% /vendor\n')
MOUNT_ALL = (VENDOR_OK + '/dev/block/by-name/userdata on /data type ext4 (rw,seclabel)\n'
             '/dev/fuse on /data/local/tmp type fuse (rw,nosuid)\n/proc on /proc type proc (rw)\n')
STATUS = 'Name:\tsh\nUid:\t0\t0\t0\t0\nCapEff:\t0000003fffffffff\nNoNewPrivs:\t0\nSeccomp:\t0\nVmRSS:\t1 kB\n'
LS_TMP = ('drwxr-xr-x root root u:object_r:rootfs:s0 /\ndrwxrwx--x system system u:object_r:system_data_file:s0 /data\n'
          'drwxr-x--x root root u:object_r:system_data_file:s0 /data/local\n'
          'drwxrwx--x shell shell u:object_r:shell_data_file:s0 /data/local/tmp\n')
FORBIDDEN = re.compile(r'remount|/dev/mem|devmem|setenforce|chmod|mkdir|\bmv\b|\btouch\b|\bstart |setprop')


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False,
                                        'receiver_started': False})
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT power-cycle')
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)


class RefusingAdb(FakeAdb):
    """FakeAdb whose push answers like the refusing units of #71/#79/#85/#87, recording each shell timeout."""

    def __init__(self, push_error=REFUSAL, pidof='1234\n', **kw):
        handlers = [
            (r'^mount$', lambda m: VENDOR_OK),                        # vendor_gate's own read
            (r'^df -k /vendor', lambda m: DF),
            (r'^mount 2>&1$', lambda m: MOUNT_ALL),
            (r'^id 2>&1$', lambda m: 'uid=0(root) gid=0(root) context=u:r:su:s0\n'),
            (r'^cat /proc/self/attr/current 2>&1$', lambda m: 'u:r:su:s0\x00'),
            (r'^cat /proc/self/status 2>&1$', lambda m: STATUS),
            (r'^ls -ldZ ', lambda m: LS_TMP),
            (r'^cat /sys/fs/selinux/enforce 2>&1$', lambda m: '1\n'),
            (r'^pidof adbd 2>&1$', lambda m: pidof),
            (r'^cat /proc/1234/attr/current 2>&1$', lambda m: 'u:r:adbd:s0\x00'),
            (r'^cat /proc/uptime 2>&1$', lambda m: '1234.5 2000.1\n'),
        ]
        props = {'ro.product.device': 'e3t_zv902', 'ro.build.version.incremental': '01.00.1400',
                 'ro.build.fingerprint': 'DJI/e3t/zv902:11/RKQ1/1400:user/release-keys',
                 'ro.serialno': 'SECRETSERIAL42'}
        super().__init__(props=props, handlers=handlers, **kw)
        self.push_error = push_error
        self.timeouts = []

    def shell(self, cmd, check=False, timeout=60):
        self.timeouts.append((cmd, timeout))
        return super().shell(cmd, check=check, timeout=timeout)

    def push(self, local, remote):
        self.calls.append(f'push {local} {remote}')
        raise RuntimeError(self.push_error)


def expected_h8(adbd=True):
    cmds = [f'{c} 2>&1' for c in dg.H8_READS]
    if adbd:
        cmds.append('cat /proc/1234/attr/current 2>&1')
    return cmds + ['getprop 2>/dev/null']        # firmware_of, only its return value is logged


def refused_deploy(adb):
    lines = []
    with pytest.raises(dg.TmpRefused) as ei:
        dg.deploy(adb, log=lines.append)
    return ei.value, lines


def after_push(adb):
    i = max(n for n, c in enumerate(adb.calls) if c.startswith('push '))
    return adb.calls[i + 1:]


# -- T1 -----------------------------------------------------------------------------------------------

def test_t1_refused_push_reads_the_set_and_names_it():
    adb = RefusingAdb()
    err, lines = refused_deploy(adb)
    assert isinstance(err, RuntimeError)
    log = '\n'.join(lines)
    assert dg.H8_HEADER in log
    assert after_push(adb) == expected_h8()
    sent = {c for c in expected_h8()}
    assert all(t <= dg.H8_TIMEOUT_S for c, t in adb.timeouts if c in sent)
    block = log[log.index(dg.H8_HEADER):]
    assert 'SECRETSERIAL42' not in block and '[ro.serialno]' not in block    # A1: no raw getprop dump
    assert 'firmware: 01.00.1400' in block and 'u:r:adbd:s0' in block
    assert '/dev/fuse on /data/local/tmp' in block and '/proc on /proc' not in block   # D8 kept, filtered
    assert 'CapEff' in block and 'VmRSS' not in block
    for part in ('shell context u:r:su:s0', '/data/local/tmp statable yes', 'enforce readable yes',
                 'fingerprint DJI/e3t/zv902', 'firmware 01.00.1400'):
        assert part in err.summary and part in log


def test_t1_set_is_cut_at_the_budget(monkeypatch):
    clock = {'t': 0.0}

    def tick():
        clock['t'] += 7.0
        return clock['t']
    monkeypatch.setattr(dg.time, 'monotonic', tick)
    adb = RefusingAdb()
    _err, lines = refused_deploy(adb)
    sent = after_push(adb)
    assert 0 < len(sent) < len(expected_h8()) and sent == expected_h8()[:len(sent)]
    assert any(f'stopped after {dg.H8_BUDGET_S} s; skipped' in ln for ln in lines)


# -- T2: every read is read-only by its text ------------------------------------------------------------

READ_START = ('id', 'cat ', 'ls -l', 'getprop ', 'getenforce', 'mount', 'pidof ')


def read_only(cmd):
    c = cmd.replace('2>&1', '')
    if not c.startswith(READ_START):
        return False
    return not any(bad in c for bad in ('>', '&', '|', ';', '`', '$(')) and '/data/local/tmp/' not in c


def test_t2_every_read_is_whitelisted():
    assert isinstance(dg.H8_READS, tuple) and len(dg.H8_READS) == 19
    assert all(read_only(c) and read_only(c + ' 2>&1') for c in dg.H8_READS)


@pytest.mark.parametrize('bad', ['touch x', 'id; touch x', 'cat a > /data/local/tmp/x', 'ls -l | sh',
                                 'cat $(x)', 'getprop a && rm b', 'cat /data/local/tmp/x'])
def test_t2_whitelist_mutation_fails(bad):
    assert not read_only(bad)


# -- T2b: D11 only from one pid ------------------------------------------------------------------------

def test_t2b_adbd_read_only_from_one_pid():
    assert dg.h8_adbd_read('1234\n') == 'cat /proc/1234/attr/current'
    assert read_only(dg.h8_adbd_read('1234'))
    for bad in ('12 34', 'pidof: Permission denied', '', '12;id', '-1', '1234\n5678'):
        assert dg.h8_adbd_read(bad) is None


@pytest.mark.parametrize('pidof', ['12 34\n', 'pidof: denied\n', ''])
def test_t2b_several_pids_or_text_skip_d11(pidof):
    adb = RefusingAdb(pidof=pidof)
    _err, lines = refused_deploy(adb)
    assert after_push(adb) == expected_h8(adbd=False)
    assert any('adbd domain: skipped' in ln for ln in lines)


# -- T7: other push errors go the old way -------------------------------------------------------------

@pytest.mark.parametrize('msg', ['push a -> b failed: adb timed out after 120 s',
                                 'push a -> b failed: adb: error: no devices/emulators found'])
def test_t7_other_push_errors_unchanged(msg):
    adb = RefusingAdb(push_error=msg)
    lines = []
    with pytest.raises(RuntimeError) as ei:
        dg.deploy(adb, log=lines.append)
    assert not isinstance(ei.value, dg.TmpRefused) and str(ei.value) == msg
    assert after_push(adb) == [] and dg.H8_HEADER not in '\n'.join(lines)
