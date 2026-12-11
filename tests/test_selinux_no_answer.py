"""C5 (train 1.6.9): goggles that stop answering right after the one SELinux write are told so, not "firmware not
supported" (A-20261210-0018, 1.6.7: read-back 0, then 30 s of polls without an answer) and not the reflash list
(A-20261210-0011: the read-back itself got no answer). Real Enforcing and a wrong read-back byte keep the old path.
Goggles-safety: the same commands go to the goggles in every case (compared call by call). Fakes only."""
import os
import sys
import time as real_time

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deploy_goggles3 as dg  # noqa: E402
import notices  # noqa: E402
from fake_adb import FakeAdb  # noqa: E402

KNOWN_FW = '01.00.1400'
KNOWN_ADDR = dg.KNOWN_BUILDS[KNOWN_FW]
ENFORCING = [0x00, 0x01, 0x00, 0x01]
SELINUX_READ = r'^getenforce 2>/dev/null; cat /sys/fs/selinux/enforce'
READ_BACK = r'^busybox devmem 0x%X 8 2>/dev/null$' % (KNOWN_ADDR + 1)


class Clock:
    """time for deploy_goggles3 only: every time() is 0.125 s later (exact in binary), sleep() returns at once (same polls each run)."""

    def __init__(self):
        self.now = 0.0

    def __getattr__(self, name):
        return getattr(real_time, name)

    def time(self):
        self.now += 0.125
        return self.now

    def sleep(self, s):
        pass


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.delenv('SHRAMKO_SELINUX_SCAN', raising=False)
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False})
    monkeypatch.setattr(dg, '_LAST', {'sel': None, 'devmem': None, 'silent': False}, raising=False)
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT 3. Reflash the goggles firmware')
    monkeypatch.setattr(dg, 'time', Clock())


def goggles(after_write=None, read_back=None, stuck=()):
    """A Goggles 3 on the known build, enforcing. `after_write`: what the SELinux read answers once the byte was
    written ('kernel' = the model: Enforcing/Permissive from the byte); `read_back`: the read-back's answer."""
    adb = FakeAdb(mem={KNOWN_ADDR + i: b for i, b in enumerate(ENFORCING)},
                  props={'ro.build.version.incremental': KNOWN_FW}, selinux_addr=KNOWN_ADDR, stuck=stuck)

    def sel(m):
        if adb.devmem_writes() and after_write is not None:
            return after_write
        return 'Enforcing\n1\n' if adb._enforcing() else 'Permissive\n0\n'
    adb.handlers.append((SELINUX_READ, sel))
    if read_back is not None:
        adb.handlers.append((READ_BACK, lambda m: read_back))
    return adb


def run(adb):
    lines = []
    ok = dg.selinux_permissive(adb, wait_s=0.2, log=lines.append)
    return ok, '\n'.join(lines)


def test_permissive_after_the_write_is_true_as_before():
    adb = goggles()
    ok, log = run(adb)
    assert ok and not dg._LAST['silent'] and len(adb.devmem_writes()) == 1 and 'permissive after' in log


def test_real_enforcing_after_the_write_keeps_not_supported():
    """The kernel kept saying Enforcing: today's behaviour (False, NOT_SUPPORTED), the answer is logged."""
    adb = goggles(after_write='Enforcing\n1\n')
    ok, log = run(adb)
    assert ok is False and dg._LAST['silent'] is False
    assert "last answer: 'Enforcing\\n1\\n'" in log and dg.GOGGLES_SILENT_TEXT not in log


@pytest.mark.parametrize('answer', ['', '\n', 'error: closed\n', 'adb timed out after 60 s',
                                    "error: no device with transport id '3'\n"])
def test_no_answer_after_the_write_says_the_goggles_stopped_answering(answer):
    adb = goggles(after_write=answer)
    ok, log = run(adb)
    assert ok is False and dg._LAST['silent'] is True
    assert 'last answer: ' + repr(answer) in log and dg.GOGGLES_SILENT_TEXT in log
    assert len(adb.devmem_writes()) == 1                  # one write, as always


def test_the_same_commands_reach_the_goggles_silent_or_enforcing():
    """Goggles-safety: C5 only reads answers that already came back; it adds no command and no retry."""
    calls = []
    for answer in ('Enforcing\n1\n', ''):
        adb = goggles(after_write=answer)
        run(adb)
        calls.append(adb.calls)
    assert calls[0] == calls[1]


def test_unreadable_before_the_write_is_not_called_silence():
    """Goggles whose SELinux read never said a word keep NOT_SUPPORTED: they did not stop, they never answered."""
    adb = goggles(after_write='')
    adb.handlers.insert(0, (SELINUX_READ, lambda m: ''))
    ok, log = run(adb)
    assert ok is False and dg._LAST['silent'] is False and dg.GOGGLES_SILENT_TEXT not in log


@pytest.mark.parametrize('answer', ['', 'error: closed'])
def test_a_read_back_without_answer_says_so_without_the_reflash_list(answer):
    adb = goggles(read_back=answer)
    lines = []
    with pytest.raises(dg.SelinuxNoAnswer) as e:
        dg.selinux_permissive(adb, wait_s=0.2, log=lines.append)
    log = '\n'.join(lines)
    assert str(e.value) == dg.GOGGLES_SILENT_TEXT and isinstance(e.value, dg.SelinuxWriteMismatch)
    assert 'Reflash' not in log and 'read_back=unreadable' in log and 'answer=' + repr(answer) in log
    # the same stop as a mismatch: blocked, the marker on the goggles, and never a second write
    assert dg.SESSION['blocked'] and any('echo blocked >' in c for c in adb.calls)
    try:
        dg.selinux_permissive(adb, wait_s=0.2, log=lines.append)
    except dg.SelinuxWriteMismatch:
        pass
    assert len(adb.devmem_writes()) == 1


def test_a_wrong_read_back_byte_keeps_the_reflash_list():
    adb = goggles(stuck={KNOWN_ADDR + 1})
    lines = []
    with pytest.raises(dg.SelinuxWriteMismatch) as e:
        dg.selinux_permissive(adb, wait_s=0.2, log=lines.append)
    assert not isinstance(e.value, dg.SelinuxNoAnswer) and 'Reflash' in '\n'.join(lines)
    assert 'read_back=0x01' in '\n'.join(lines)


def _deploy(monkeypatch, adb):
    """dg.deploy up to its SELinux step with the real selinux_permissive; the stop is recorded, not run."""
    stops = []
    monkeypatch.setattr(dg, 'verify_dist', lambda *a, **k: {n: 'sha' for n in dg.PAYLOAD})
    monkeypatch.setattr(dg, 'model_gate', lambda a: None)
    monkeypatch.setattr(dg, 'payload_kb', lambda: 1)
    monkeypatch.setattr(dg, 'vendor_gate', lambda *a, **k: None)
    monkeypatch.setattr(dg, 'take_guard', lambda *a, **k: 'guarded')
    monkeypatch.setattr(dg, 'permissive_guarded', lambda a, log=print: dg.selinux_permissive(a, wait_s=0.2, log=log))
    monkeypatch.setattr(dg, 'stop_receiver', lambda *a, **k: stops.append('stop'))
    with pytest.raises(SystemExit) as e:
        dg.deploy(adb, log=lambda s: None)
    return str(e.value), stops


def test_deploy_says_stopped_answering_instead_of_not_supported(monkeypatch):
    text, stops = _deploy(monkeypatch, goggles(after_write=''))
    assert text == dg.GOGGLES_SILENT_TEXT and stops == ['stop']        # the unwind runs as before


def test_deploy_keeps_not_supported_for_real_enforcing(monkeypatch):
    text, stops = _deploy(monkeypatch, goggles(after_write='Enforcing\n1\n'))
    assert text == dg.NOT_SUPPORTED and stops == ['stop']


def test_an_earlier_silent_round_does_not_colour_the_next_refusal(monkeypatch):
    dg._LAST['silent'] = True
    monkeypatch.setattr(dg, 'selinux_permissive', lambda a, wait_s=30.0, log=print, firmware=None: False)
    text, _ = _deploy(monkeypatch, goggles())
    assert text == dg.NOT_SUPPORTED


def test_the_launcher_tells_the_read_back_case_without_the_reflash_list():
    """Both launcher places (deploy and --uninstall) catch the subclass right before its parent, without RECOVERY."""
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / 'shramko_goggles_link.py').read_text(encoding='utf-8')
    assert src.count('except deploy.SelinuxNoAnswer as e:') == 2
    i = 0
    for _ in range(2):
        i = src.index('except deploy.SelinuxNoAnswer as e:', i)
        j = src.index('except deploy.SelinuxWriteMismatch as e:', i)
        assert j - i < 300 and 'RECOVERY' not in src[i:j] and 'raise Fatal(' in src[i:j]
        i = j
