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


# -- two programs that start at the same moment: clearing a leftover takes several steps, and only one may win ---------
# The analog package's own command line does not know our mutex. Its steps, from its analog_cli.py take_lock/free_lock:
# read the line; process over: delete the line, delete the folder; make the folder; write its line.
LIVE = 'analog v0.7.0-alpha try, pid 88, 2026-12-25 12:00:00\n'


def package_takes(p):
    (p / 'owner').unlink(missing_ok=True)
    os.rmdir(p)
    os.mkdir(p)
    (p / 'owner').write_text(LIVE, encoding='utf-8')


def old_marker(p, text=DEAD):
    p.mkdir()
    old = time.time() - 60
    if text is not None:
        (p / 'owner').write_text(text, encoding='utf-8')
        os.utime(p / 'owner', (old, old))
    os.utime(p, (old, old))


def one_number(lk, monkeypatch):
    """A disk that gives a new folder the number of the one just deleted."""
    real = lk._id
    monkeypatch.setattr(lk, '_id', lambda p=None: (lambda i: i and (7, i[1]))(real(p)))


def before(monkeypatch, name, nth, do):
    """Run `do` right before the nth os.<name> of the code under test: the other program's moment."""
    real, n = getattr(os, name), [0]

    def hooked(*a, **k):
        n[0] += 1
        if n[0] == nth:
            monkeypatch.setattr(os, name, real)
            do()
        return real(*a, **k)
    monkeypatch.setattr(os, name, hooked)


@pytest.mark.parametrize('reading', [False, True], ids=['closed', 'its line is still open'])
@pytest.mark.parametrize('who', ['take', 'sweep', 'in place'])
def test_the_package_took_the_leftover_between_our_look_and_our_change(tmp_path, monkeypatch, who, reading):
    """Review of B-124: we wrote over its live line, or marked it as ended, and both had the goggles."""
    p, opened = tmp_path / tc.LOCK_NAME, []
    old_marker(p)
    lk = lock(p, alive=lambda pid: pid == 88)

    def other():
        package_takes(p)
        if reading:
            opened.append(open(p / 'owner', encoding='utf-8'))
    if who == 'in place':                       # the folder has been stuck for its two seconds when it happens
        monkeypatch.setattr(lk, '_clear', lambda text, ident: 'stuck')
    before(monkeypatch, 'rename', 1, other)
    try:
        if who == 'sweep':
            lk.sweep()
        else:
            with pytest.raises(tc.TgRefused) as e:
                lk.take('1.9.1')
            assert e.value.code == 'B6a'
    finally:
        for f in opened:
            f.close()
    assert not lk.held and (p / 'owner').read_text(encoding='utf-8') == LIVE


def test_the_package_deletes_our_new_line_because_it_had_read_the_old_one(tmp_path):
    p = tmp_path / tc.LOCK_NAME
    old_marker(p)
    lk = lock(p, alive=lambda pid: pid == 88)

    def late(_t):
        lk.test_clock.on_sleep = None
        package_takes(p)
    lk.test_clock.on_sleep = late
    with pytest.raises(tc.TgRefused) as e:
        lk.take('1.9.1')
    assert e.value.code == 'B6a' and not lk.held and (p / 'owner').read_text(encoding='utf-8') == LIVE


@pytest.mark.parametrize('reused', [False, True], ids=['its own number', 'the number of the deleted folder'])
def test_a_folder_made_after_we_cleared_an_old_one_gets_its_own_quiet_time(tmp_path, monkeypatch, reused):
    p = tmp_path / tc.LOCK_NAME
    old_marker(p, None)
    lk = lock(p, alive=lambda pid: pid == 88)
    if reused:                                              # FAT and Linux do that, NTFS does not
        one_number(lk, monkeypatch)
    lk.test_clock.on_sleep = lambda t: t >= 1 and (p / 'owner').write_text(LIVE, encoding='utf-8')
    mk = os.mkdir
    before(monkeypatch, 'mkdir', 2, lambda: mk(p))          # the package's folder, a second before its line
    with pytest.raises(tc.TgRefused) as e:
        lk.take('1.9.1')
    assert e.value.code == 'B6a' and (p / 'owner').read_text(encoding='utf-8') == LIVE


def test_a_start_whose_folder_was_moved_away_does_not_touch_the_next_ones(tmp_path, monkeypatch):
    p, lk = tmp_path / tc.LOCK_NAME, None
    lk = lock(p, alive=lambda pid: pid == 88)

    def moved(*a, **k):
        monkeypatch.undo()
        os.rename(p, tmp_path / 'away')
        try:
            return open(*a, **k)
        finally:
            os.mkdir(p)
            (p / 'owner').write_bytes(LIVE.encode())
    monkeypatch.setattr(tc, 'open', moved, raising=False)
    with pytest.raises(tc.TgRefused) as e:
        lk.take('1.9.1')
    assert e.value.code == 'B6a' and (p / 'owner').read_bytes() == LIVE.encode()


@pytest.mark.parametrize('text', ['analog v1 try, pid 99999999999, x\n', 'analog v1 try, pid 4294967296, x\n'])
def test_a_number_no_program_can_have(tmp_path, text):
    p = tmp_path / tc.LOCK_NAME
    old_marker(p, text)
    lk = tc.AnalogLock(p)                                   # the real process checks
    assert lk.other_live() is False and lk.take('1.9.1') is True and ours(p)
    lk.free()


RACER = '''
import os, sys, time
sys.path.insert(0, sys.argv[1])
import tg_coexist as tc
for line in sys.stdin:
    while time.time() < float(line):
        pass
    lk = tc.AnalogLock(sys.argv[2])
    try:
        got = 'held' if lk.take('1.9.1') else 'without'
    except tc.TgRefused as e:
        got = e.code
    print(got, flush=True)
    sys.stdin.readline()                        # everybody has decided
    lk.free()
    print('freed', flush=True)
'''


@pytest.mark.skipif(sys.platform != 'win32', reason='the mutex and the marker folder in TEMP are Windows only')
@pytest.mark.parametrize('text', [DEAD, None], ids=['a dead program', 'no line'])
def test_two_goggles_links_started_together_beside_a_leftover(tmp_path, text):
    """Real processes. 187 of 1500 such starts had two holders before the mutex."""
    p = tmp_path / tc.LOCK_NAME
    two = [subprocess.Popen([sys.executable, '-c', RACER, str(ROOT / 'orchestrator'), str(p)], text=True,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE) for _ in range(2)]

    def tell(s):
        for c in two:
            c.stdin.write(s + '\n')
            c.stdin.flush()
        return sorted(c.stdout.readline().strip() for c in two)
    try:
        time.sleep(1)
        for _ in range(12):
            old_marker(p, text and text.replace('pid 77,', 'pid %d,' % tc.ENDED_PID))
            assert tell(repr(time.time() + 0.05)) == ['B6g', 'held']
            assert tell('') == ['freed', 'freed'] and list(tmp_path.iterdir()) == []
    finally:
        for c in two:
            c.stdin.close()
            c.wait(20)


@pytest.mark.skipif(sys.platform != 'win32', reason='a Windows mutex')
def test_the_mutex_keeps_a_second_process_out_and_is_never_a_leftover(tmp_path):
    p = tmp_path / tc.LOCK_NAME
    code = ('import sys, time; sys.path.insert(0, sys.argv[1]); from pathlib import Path; import tg_coexist as tc\n'
            'with tc.one_at_a_time(Path(sys.argv[2]), 1):\n    print("in", flush=True); time.sleep(60)')
    child = subprocess.Popen([sys.executable, '-c', code, str(ROOT / 'orchestrator'), str(p)],
                             stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == 'in'
        with tc.one_at_a_time(p, 0.2) as alone:
            assert alone is False
        with tc.one_at_a_time(tmp_path / 'another', 0.2) as alone:
            assert alone is True
    finally:
        child.kill()
        child.wait()
    with tc.one_at_a_time(p, 0.2) as alone:
        assert alone is True


# -- second review ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize('text', [DEAD, None], ids=['a dead program', 'no line'])
def test_a_disk_that_gives_a_renamed_folder_another_file_number(tmp_path, monkeypatch, text):
    """TEMP on exFAT or FAT: every takeover looked like somebody else's folder, and our own marker stayed after Stop."""
    p, real = tmp_path / tc.LOCK_NAME, os.stat

    def stat(f, *a, **k):
        st = real(f, *a, **k)
        if Path(f).parent != tmp_path:
            return st
        return os.stat_result([st[0], hash(str(f)) & 0xFFFFFF | 1, *st[2:]], {
            n: getattr(st, n) for n in ('st_mtime', 'st_mtime_ns')})
    monkeypatch.setattr(os, 'stat', stat)
    old_marker(p, text)
    lock(p).sweep()
    assert not p.exists()
    old_marker(p, text)
    lk = lock(p)
    assert lk.take('1.9.1') is True and lk.held and ours(p)
    lk.free()
    monkeypatch.undo()
    assert list(tmp_path.iterdir()) == []


def test_our_marker_is_freed_whatever_the_disk_says_about_its_folder(tmp_path, monkeypatch):
    p = tmp_path / tc.LOCK_NAME
    lk = lock(p)
    assert lk.take('1.9.1') is True
    n = iter(range(1, 1000))
    monkeypatch.setattr(lk, '_id', lambda p=None: (next(n),) * 2)
    lk.free()
    assert list(tmp_path.iterdir()) == []


def test_an_unreadable_line_from_a_wrong_clock_ends_with_the_restart_its_text_asks_for(tmp_path, monkeypatch):
    p = tmp_path / tc.LOCK_NAME
    old_marker(p)
    ahead = time.time() + 86400
    os.utime(p / 'owner', (ahead, ahead))
    monkeypatch.setattr(tc.AnalogLock, '_read', staticmethod(lambda q: (None, q / 'owner')))
    lk = lock(p, booted=lambda: time.time() - 600)
    assert lk._look()[0] == 'unread' and lk.other_live() is False
    lk.sweep()
    assert not p.exists()


@pytest.mark.skipif(sys.platform != 'win32', reason='a Windows mutex')
def test_a_path_windows_cannot_resolve_is_no_error_out_of_the_lock(tmp_path, monkeypatch):
    def locked(*a, **k):
        raise OSError(22, 'This drive is locked by BitLocker')
    monkeypatch.setattr(os.path, 'realpath', locked)
    for name in (tc.LOCK_NAME, 'odd\udc80'):
        with tc.one_at_a_time(tmp_path / name, 0.2) as alone:
            assert alone is True


def test_the_one_copy_guard_is_taken_before_the_marker():
    """take() may go on without the marker (a dead line somebody keeps open). Two copies of this program would then
    both work on the goggles, were it not for the guard: one copy per PC, taken first on every way to the goggles."""
    src = (ROOT / 'shramko_goggles_link.py').read_text(encoding='utf-8')
    body = src[src.index('\ndef main(argv=None'):]
    guard = body.index('\n    take_instance_guard(argv) if hooks is None else hooks.instance_guard(argv)')
    assert guard < body.index('\n        take_analog_lock()') and src.count('        take_analog_lock()') == 1


def test_a_new_folder_with_the_time_of_the_old_one_is_not_taken_for_it(tmp_path):
    """Windows' file times move in steps: the package's new folder had the time of the one it had just deleted, and
    ours was made in its place (1 of 600 starts of three programs at once)."""
    p = tmp_path / tc.LOCK_NAME
    p.mkdir()
    lk = lock(p)
    number, changed = lk._id()
    assert lk._clear(None, (number + 1, changed)) == 'changed' and p.exists()
    old = time.time() - 60
    os.utime(p, (old, old))                                 # control: an old time is the exFAT case above
    assert lk._clear(None, (number + 1, lk._id()[1])) == 'gone' and not p.exists()


def test_a_marker_that_goes_away_while_we_look_is_not_a_leftover(tmp_path):
    lk = lock(tmp_path / tc.LOCK_NAME)
    assert lk._fresh() is True


def test_our_line_is_never_written_over_another(tmp_path, monkeypatch):
    p, mk = tmp_path / tc.LOCK_NAME, os.mkdir

    def then_the_package_writes(q, *a, **k):
        mk(q, *a, **k)
        (Path(q) / 'owner').write_bytes(LIVE.encode())
    monkeypatch.setattr(os, 'mkdir', then_the_package_writes)
    lk = lock(p, alive=lambda pid: pid == 88)
    with pytest.raises(tc.TgRefused) as e:
        lk.take('1.9.1')
    assert e.value.code == 'B6a' and not lk.held and (p / 'owner').read_bytes() == LIVE.encode()


def test_a_new_folder_with_the_number_of_the_old_one_is_not_cleared_for_it(tmp_path, monkeypatch):
    """Between our look at an old empty folder and our rename the package deleted it and made its own."""
    p = tmp_path / tc.LOCK_NAME
    old_marker(p, None)
    lk = lock(p)
    one_number(lk, monkeypatch)
    old = lk._id()
    os.rmdir(p)
    os.mkdir(p)
    assert lk._clear(None, old) == 'changed' and p.exists()
    assert lk._clear(None, lk._id()) == 'gone' and not p.exists()       # control: the same folder goes
