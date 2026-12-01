"""Stage 4 SELinux guard (device-safety rule 4) against tests/fake_adb.py. No device is touched."""
import os
import struct
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import deploy_goggles3 as dg
import notices
from fake_adb import FakeAdb

KNOWN_FW = '01.00.1400'
KNOWN_ADDR = dg.KNOWN_BUILDS[KNOWN_FW]
DUMP_START = 0x80000          # where the search reads when /proc/iomem is not readable
ENFORCING = [0x00, 0x01, 0x00, 0x01]
WRONG = [0x00, 0x01, 0x07, 0x01]


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.delenv('SHRAMKO_SELINUX_SCAN', raising=False)
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False})
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT power-cycle')
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)


def mem_at(addr, data):
    return {addr + i: b for i, b in enumerate(data)}


def dump_with(offsets):
    """4 MB of kernel data with a selinux_state-shaped record at each offset (multiple of 8)."""
    blob = bytearray(4 << 20)
    for off in offsets:
        blob[off:off + 8] = bytes([0, 1, 0, 1, 1, 1, 0, 0])
        struct.pack_into('<QQ', blob, off + 8, 0xFFFFFF8000001000, 0xFFFFFF8000002000)
    return bytes(blob)


def run(adb):
    lines = []
    ok = dg.selinux_permissive(adb, wait_s=0.5, log=lines.append)
    return ok, '\n'.join(lines)


def known(mem_bytes, stuck=()):
    return FakeAdb(mem=mem_at(KNOWN_ADDR, mem_bytes), props={'ro.build.version.incremental': KNOWN_FW},
                   stuck=stuck, selinux_addr=KNOWN_ADDR)


def test_zero_matches_no_write():
    adb = FakeAdb(dump=dump_with([]), mem=mem_at(dg.UNVERIFIED_ADDRS[0], ENFORCING))
    ok, log = run(adb)
    assert not ok and adb.devmem_writes() == []
    assert 'matches=0' in log and 'nothing written' in log


def test_two_matches_no_write():
    adb = FakeAdb(dump=dump_with([0x100000, 0x200000]),
                  mem={**mem_at(DUMP_START + 0x100000, ENFORCING), **mem_at(DUMP_START + 0x200000, ENFORCING)})
    ok, log = run(adb)
    assert not ok and adb.devmem_writes() == []
    assert 'matches=2' in log


def test_unknown_build_wrong_preread_no_write():
    addr = DUMP_START + 0x100000
    adb = FakeAdb(dump=dump_with([0x100000]), mem=mem_at(addr, WRONG), props={'ro.x.version': '09.09.9999'})
    ok, log = run(adb)
    assert not ok and adb.devmem_writes() == []
    assert 'read=0x01070100' in log and 'firmware=09.09.9999' in log


def test_known_build_wrong_preread_no_write():
    adb = known(WRONG)
    ok, log = run(adb)
    assert not ok and adb.devmem_writes() == []
    assert 'source=table' in log and f'address=0x{KNOWN_ADDR:X}' in log


def test_known_build_unreadable_no_write():
    adb = FakeAdb(props={'ro.build.version.incremental': KNOWN_FW})
    ok, log = run(adb)
    assert not ok and adb.devmem_writes() == []
    assert 'read=unreadable' in log


def test_readback_mismatch_one_write_then_never_again():
    adb = known(ENFORCING, stuck={KNOWN_ADDR + 1})
    lines = []
    with pytest.raises(dg.SelinuxWriteMismatch):
        dg.selinux_permissive(adb, wait_s=0.5, log=lines.append)
    assert len(adb.devmem_writes()) == 1
    assert 'RECOVERY-TEXT' in '\n'.join(lines)
    assert 'read_back=0x01' in '\n'.join(lines)
    with pytest.raises(dg.SelinuxWriteMismatch):
        dg.selinux_permissive(adb, wait_s=0.5, log=lines.append)
    assert len(adb.devmem_writes()) == 1
    assert not dg.SESSION['selinux_wrote']


def test_known_build_right_bytes_one_write():
    adb = known(ENFORCING)
    ok, _log = run(adb)
    assert ok
    assert adb.devmem_writes() == ['busybox devmem 0x%X 8 0x00' % (KNOWN_ADDR + 1)]
    assert dg.SESSION['selinux_wrote'] and dg.SESSION['selinux_addr'] == KNOWN_ADDR
    assert not any('if=/dev/mem' in c for c in adb.calls)      # table hit: no search needed


def test_unknown_build_single_match_one_write():
    addr = DUMP_START + 0x100000
    adb = FakeAdb(dump=dump_with([0x100000]), mem=mem_at(addr, ENFORCING), selinux_addr=addr)
    ok, _log = run(adb)
    assert ok and adb.devmem_writes() == ['busybox devmem 0x%X 8 0x00' % (addr + 1)]


def test_unverified_table_address_never_written():
    addr = dg.UNVERIFIED_ADDRS[0]
    adb = FakeAdb(dump=dump_with([]), mem=mem_at(addr, ENFORCING), selinux_addr=addr)
    ok, _log = run(adb)
    assert not ok and adb.devmem_writes() == []


def test_already_permissive_bytes_no_write():
    adb = known([0x00, 0x00, 0x00, 0x01])
    ok, _log = run(adb)
    assert ok and adb.devmem_writes() == []
    assert not dg.SESSION['selinux_wrote']


def test_scan_report_never_writes():
    adb = known(ENFORCING)
    adb.handlers.append((r'cat /proc/iomem', lambda m: '01400000-017fffff : Kernel data\n'))
    adb.dump = dump_with([KNOWN_ADDR - 0x1400000])
    lines = []
    rep = dg.scan_report(adb, log=lines.append)
    assert adb.devmem_writes() == []
    assert rep['matches'] == 1 and rep['candidates'] == f'0x{KNOWN_ADDR:X}' == rep['table']
    assert rep[f'read_0x{KNOWN_ADDR:X}'] == '0x01000100'
