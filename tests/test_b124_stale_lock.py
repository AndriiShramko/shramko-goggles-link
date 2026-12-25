# SPDX-License-Identifier: AGPL-3.0-or-later
"""B-124: a marker left by an earlier run never blocks a start for good (25.12.2026, Integra on 1.9.0; also 1.7.1).

Until 1.9.0 `shramko-analog-goggles.lock` without a readable owner line refused B6 at every start, for ever, and
tests pinned that as right. Every leftover below was made by a run that is over, so the next start must go through;
a live program must still refuse."""
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))
import tg_coexist as tc  # noqa: E402

DEAD = 'analog v0.7.0-alpha try, pid 77, 2026-12-25 10:00:00\n'


class Clock:
    """A clock that only sleeping moves: the quiet time is counted, never waited for."""

    def __init__(self):
        self.t = 0.0
        self.on_sleep = None

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s
        if self.on_sleep:
            self.on_sleep(self.t)


def lock(p, alive=lambda pid: False, **k):
    c = k.pop('clock', None) or Clock()
    k.setdefault('started', lambda pid: None)
    k.setdefault('booted', lambda: None)
    lk = tc.AnalogLock(p, pid=10, alive=alive, clock=c, sleep=c.sleep, **k)
    lk.test_clock = c
    return lk


def ours(p):
    return (p / 'owner').read_text(encoding='utf-8').startswith('analog goggles-link-')


LEFTOVERS = {
    'no owner file': None,
    'empty owner': b'',
    'zeros after a power cut': b'\x00' * 64,
    'half a line': b'analog goggles-li',
    'garbage': b'\xff\xfe\x00junk',
    'a dead program': DEAD.encode(),
}


@pytest.mark.parametrize('name', LEFTOVERS)
def test_a_leftover_never_blocks_the_next_start(tmp_path, name):
    p = tmp_path / tc.LOCK_NAME
    p.mkdir()
    if LEFTOVERS[name] is not None:
        (p / 'owner').write_bytes(LEFTOVERS[name])
    lk = lock(p)
    assert lk.take('1.9.1') is True and lk.held and ours(p)
    assert lk.test_clock.t <= 5                             # seconds a person waits once, not a refusal
    lk.free()
    assert list(tmp_path.iterdir()) == []                   # and nothing is left for the start after it


@pytest.mark.parametrize('name', LEFTOVERS)
def test_a_leftover_in_a_folder_windows_will_not_move_or_delete(tmp_path, monkeypatch, name):
    """A scanner, a console window or an Explorer view holds the folder: neither rename nor rmdir works."""
    p = tmp_path / tc.LOCK_NAME
    p.mkdir()
    if LEFTOVERS[name] is not None:
        (p / 'owner').write_bytes(LEFTOVERS[name])
    real_rename, real_rmdir = os.rename, os.rmdir

    def held(real):
        def f(a, *b):
            if Path(a) == p:
                raise PermissionError(32, 'in use')
            return real(a, *b)
        return f
    monkeypatch.setattr(os, 'rename', held(real_rename))
    monkeypatch.setattr(os, 'rmdir', held(real_rmdir))
    for _ in range(3):                                      # start, stop, start again ...
        lk = lock(p)
        assert lk.take('1.9.1') is True and ours(p)
        lk.free()
        assert not lk.held and p.exists()


def test_free_that_cannot_remove_the_folder_leaves_a_line_and_not_an_ownerless_marker(tmp_path, monkeypatch):
    """The analog command line (and Goggles Link 1.7.1-1.9.0) takes over a dead line, never an ownerless marker."""
    p = tmp_path / tc.LOCK_NAME
    lk = lock(p)
    lk.take('1.9.1')
    monkeypatch.setattr(os, 'rename', lambda *a: (_ for _ in ()).throw(PermissionError(32, 'in use')))
    monkeypatch.setattr(os, 'rmdir', lambda *a: (_ for _ in ()).throw(PermissionError(32, 'in use')))
    lk.free()
    assert not lk.held and ours(p)


def test_the_number_of_a_dead_program_was_given_to_another_one(tmp_path):
    """Windows reuses process numbers: pid 77 runs, but it started after the marker was written."""
    p = tmp_path / tc.LOCK_NAME
    p.mkdir()
    (p / 'owner').write_text(DEAD, encoding='utf-8')
    wrote = os.stat(p / 'owner').st_mtime
    lk = lock(p, alive=lambda pid: True, started=lambda pid: wrote + 3600)
    assert not lk.other_live()
    assert lk.take('1.9.1') is True and ours(p)


def test_a_marker_from_before_the_pc_started_is_dead_even_when_the_number_cannot_be_asked(tmp_path):
    p = tmp_path / tc.LOCK_NAME
    p.mkdir()
    (p / 'owner').write_text(DEAD, encoding='utf-8')
    wrote = os.stat(p / 'owner').st_mtime
    lk = lock(p, alive=lambda pid: True, booted=lambda: wrote + 600)
    assert not lk.other_live()
    assert lk.take('1.9.1') is True and ours(p)


# -- controls: a program that really works on the goggles still refuses ------------------------------------------------
@pytest.mark.parametrize('started', [None, -60])
def test_a_live_program_still_refuses(tmp_path, started):
    p = tmp_path / tc.LOCK_NAME
    p.mkdir()
    (p / 'owner').write_text(DEAD, encoding='utf-8')
    wrote = os.stat(p / 'owner').st_mtime
    lk = lock(p, alive=lambda pid: True, started=lambda pid: None if started is None else wrote + started,
              booted=lambda: wrote - 3600)
    with pytest.raises(tc.TgRefused) as e:
        lk.take('1.9.1')
    assert e.value.code == 'B6a' and (p / 'owner').read_text(encoding='utf-8') == DEAD and lk.other_live()


def test_a_program_between_its_folder_and_its_line_is_waited_for_and_refuses(tmp_path):
    p = tmp_path / tc.LOCK_NAME
    p.mkdir()
    lk = lock(p, alive=lambda pid: True)
    lk.test_clock.on_sleep = lambda t: (p / 'owner').write_text(DEAD, encoding='utf-8')
    with pytest.raises(tc.TgRefused) as e:
        lk.take('1.9.1')
    assert e.value.code == 'B6a' and (p / 'owner').read_text(encoding='utf-8') == DEAD


def test_an_owner_that_exists_but_cannot_be_read_is_doubt_until_the_pc_restarts(tmp_path, monkeypatch):
    p = tmp_path / tc.LOCK_NAME
    p.mkdir()
    (p / 'owner').write_text(DEAD, encoding='utf-8')
    wrote = os.stat(p / 'owner').st_mtime
    real = Path.read_text

    def held(self, *a, **k):
        if self.name == 'owner' and b'goggles-link' not in self.read_bytes():
            raise PermissionError(13, 'denied')
        return real(self, *a, **k)
    monkeypatch.setattr(Path, 'read_text', held)
    with pytest.raises(tc.TgRefused) as e:
        lock(p).take('1.9.1')
    assert e.value.code == 'B6' and (p / 'owner').exists()
    assert lock(p, booted=lambda: wrote + 600).take('1.9.1') is True


def test_before_the_analog_command_line_runs_a_leftover_is_cleared_and_a_live_or_fresh_marker_is_not(tmp_path):
    """The panel's buttons start the package's own program, and that one refuses for good without a readable line."""
    p = tmp_path / tc.LOCK_NAME
    old = time.time() - 60
    for text in LEFTOVERS.values():
        p.mkdir()
        if text is not None:
            (p / 'owner').write_bytes(text)
            os.utime(p / 'owner', (old, old))
        os.utime(p, (old, old))
        lock(p).sweep()
        assert not p.exists(), text
    p.mkdir()
    lock(p).sweep()                                         # fresh: a program may be between its folder and its line
    assert p.exists()
    (p / 'owner').write_text(DEAD, encoding='utf-8')
    lock(p, alive=lambda pid: True).sweep()                 # live
    assert (p / 'owner').read_text(encoding='utf-8') == DEAD


def test_a_marker_file_of_an_older_package(tmp_path):
    p = tmp_path / tc.LOCK_NAME
    p.write_text('77\n', encoding='utf-8')
    with pytest.raises(tc.TgRefused):
        lock(p, alive=lambda pid: True).take('1.9.1')
    assert p.read_text(encoding='utf-8') == '77\n'
    lk = lock(p)
    assert lk.take('1.9.1') is True and ours(p)


def test_the_end_line_reads_as_over_for_the_package_too():
    """Its rule: `analog X Y, pid N, ` and no process N. The number is never given to a program."""
    assert not tc.pid_alive(tc.ENDED_PID) and tc.pid_started(tc.ENDED_PID) is None


# -- the real thing: another process of this PC takes the marker and is ended ------------------------------------------
CHILD = '''
import os, sys, time
sys.path.insert(0, sys.argv[1])
import tg_coexist as tc
if sys.argv[3] == 'folder':                     # ended between the folder and its line
    os.mkdir(sys.argv[2])
else:
    tc.AnalogLock(sys.argv[2]).take('1.9.0')
print('ready', flush=True)
time.sleep(60)
'''


@pytest.mark.parametrize('stage', ['folder', 'line'])
def test_a_process_that_was_ended_does_not_block_the_next_start(tmp_path, stage):
    p = tmp_path / tc.LOCK_NAME
    child = subprocess.Popen([sys.executable, '-c', CHILD, str(ROOT / 'orchestrator'), str(p), stage],
                             stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == 'ready'
        lk = tc.AnalogLock(p)
        if stage == 'line':                     # control: while it runs, it is a live owner by the real rules
            with pytest.raises(tc.TgRefused) as e:
                lk.take('1.9.1')
            assert e.value.code == 'B6g'
    finally:
        child.kill()
        child.wait()
        child.stdout.close()
    t = time.monotonic()
    assert lk.take('1.9.1') is True and time.monotonic() - t < 6
    lk.free()
    assert list(tmp_path.iterdir()) == []


@pytest.mark.skipif(sys.platform != 'win32', reason='process and PC start times are read on Windows')
def test_start_times_of_this_process_and_this_pc():
    now = time.time()
    s, b = tc.pid_started(os.getpid()), tc.pc_booted()
    assert now - 6 * 3600 < s <= now + 1 and b < s
    assert tc.pid_started(0) is None
