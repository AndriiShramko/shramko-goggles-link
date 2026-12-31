# SPDX-License-Identifier: AGPL-3.0-or-later
"""B-124: every order of the steps of two programs that start at the same moment beside a leftover marker.

Clearing a leftover takes several steps, and so does the analog package's own command line. Starting many real processes
together finds the bad orders by luck only (once in 600 starts, and never again in the next 500). Here the real AnalogLock
and the package's steps run on real files, and a scheduler tries every place where one of them can get in between the
other's steps, with up to two such switches. 1.9.0 has 16 orders in which both end up with the goggles, the first fix of
B-124 had 55. Folder times are made coarse, as the steps of Windows' clock can make them.

A program that sleeps goes on only when the other one is done: SETTLE_S and QUIET_S are long against these steps."""
import io
import itertools
import os
import re
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))
import tg_coexist as tc  # noqa: E402

DEAD = 'analog v0.7.0-alpha try, pid 2147483640, 2026-12-25 10:00:00\n'
PACKAGE = 'analog v0.7.0-alpha try, pid %d, 2026-12-25 12:00:00\n' % os.getpid()


class Busy(Exception):
    pass


def package_takes(lock, alive, again=True):
    """take_lock and free_lock of the package's analog_cli.py, step by step as they are there (0.4.2 to 0.7.0)."""
    try:
        os.mkdir(lock)
    except FileExistsError:
        try:
            with tc.open(lock / 'owner', encoding='utf-8') as f:
                owner = f.read()
        except OSError:
            owner = '?'
        m = re.match(r'analog \S+ \S+, pid (\d+), ', owner)
        if again and m and not alive(int(m.group(1))):
            for step in (lambda: os.unlink(lock / 'owner'), lambda: os.rmdir(lock)):
                try:
                    step()
                except OSError:
                    pass
            return package_takes(lock, alive, again=False)
        raise Busy from None
    with tc.open(lock / 'owner', 'w', encoding='utf-8') as f:
        f.write(PACKAGE)


class Turns:
    """Two threads, one runs at a time. At the steps numbered in `cuts` the other one gets its turn."""

    def __init__(self, first, cuts):
        self.first, self.cuts, self.n, self.me = first, set(cuts), 0, threading.local()
        self.go = [threading.Semaphore(0), threading.Semaphore(0)]
        self.done, self.asleep = [False, False], [False, False]

    def step(self, sleeping=False):
        i = getattr(self.me, 'i', None)
        if i is None:                               # the test itself
            return False
        self.n += 1
        other = 1 - i
        self.asleep[i] = sleeping
        if (sleeping or self.n in self.cuts) and not self.done[other] and (sleeping or not self.asleep[other]):
            self.go[other].release()
            self.go[i].acquire()
        self.asleep[i] = False
        return True

    def run(self, *programs):
        errors = []

        def body(i):
            self.me.i = i
            self.go[i].acquire()
            try:
                programs[i]()
            except Exception as e:  # noqa: BLE001 - reported by the test
                errors.append(repr(e))
            self.done[i] = True
            self.go[1 - i].release()
        threads = [threading.Thread(target=body, args=(i,), daemon=True) for i in (0, 1)]
        for t in threads:
            t.start()
        self.go[self.first].release()
        for t in threads:
            t.join(30)
            assert not t.is_alive(), 'both programs wait for each other'
        return errors


@pytest.fixture
def steps(monkeypatch):
    """Every look at the marker and every change of it is a step. `steps.turns` is the running pair, or None."""
    class S:
        turns = None
    real_open = io.open

    def step():
        return S.turns is not None and S.turns.step()

    def hook(real):
        def f(*a, **k):
            step()
            return real(*a, **k)
        return f

    def coarse(real):
        def f(*a, **k):
            stepped = step()
            st = real(*a, **k)
            if not stepped or time.time() - st.st_mtime > 1800:
                return st
            t = int(S.began)                        # everything of this start has one time
            return os.stat_result(tuple(st)[:10], {'st_mtime': float(t), 'st_mtime_ns': t * 10 ** 9})
        return f

    class File:
        def __init__(self, *a, **k):
            step()
            self.f = real_open(*a, **k)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            step()                                  # what was written is seen by others from here on
            self.f.close()

        def __getattr__(self, name):
            return getattr(self.f, name)
    for name in ('mkdir', 'rmdir', 'rename', 'unlink'):
        monkeypatch.setattr(os, name, hook(getattr(os, name)))
    monkeypatch.setattr(os, 'stat', coarse(os.stat))
    for name in ('lexists', 'isfile'):
        monkeypatch.setattr(os.path, name, hook(getattr(os.path, name)))
    monkeypatch.setattr(io, 'open', File)           # Path.read_text and Path.write_text
    monkeypatch.setattr(tc, 'open', File, raising=False)
    return S


def both(steps, folder, action, leftover, first, cuts):
    """One order. Returns (what is wrong or None, how many steps it took)."""
    p, alive = folder / tc.LOCK_NAME, lambda pid: pid == os.getpid()
    clock = [0.0]

    def sleep(s):
        clock[0] += s
        steps.turns.step(sleeping=True)
    lk = tc.AnalogLock(p, alive=alive, started=lambda pid: None, booted=lambda: None, clock=lambda: clock[0], sleep=sleep)
    old = time.time() - 3600
    if action == 'free':
        assert lk.take('1.9.1') is True
    elif leftover != 'nothing':
        os.mkdir(p)
        if leftover == 'a dead program':
            (p / 'owner').write_text(DEAD, encoding='utf-8')
            os.utime(p / 'owner', (old, old))
        os.utime(p, (old, old))
    got = {}

    def ours():
        try:
            lk.take('1.9.1') if action == 'take' else getattr(lk, action)()
        except tc.TgRefused:
            pass

    def package():
        try:
            package_takes(p, alive)
            got['package'] = True
        except (Busy, FileNotFoundError):           # refused, or its folder was gone before its line: it stops too
            pass
    steps.began = time.time()
    steps.turns = Turns(first, cuts)
    try:
        errors, n = steps.turns.run(ours, package), steps.turns.n
    finally:
        steps.turns = None
    line = (p / 'owner').read_text(encoding='utf-8') if (p / 'owner').exists() else None
    wrong = None
    if errors:
        wrong = errors[0]
    elif lk.held and got.get('package'):
        wrong = 'both have the goggles'
    elif lk.held and not lk._mine(line) or got.get('package') and line != PACKAGE:
        wrong = 'the one that has the goggles has no marker: %r' % line
    for f in sorted(folder.rglob('*'), reverse=True):
        f.rmdir() if f.is_dir() else f.unlink()
    return wrong, n


@pytest.mark.parametrize('action, leftover, switches', [
    ('take', 'a dead program', 2), ('take', 'no line', 2), ('take', 'nothing', 1),
    ('sweep', 'a dead program', 2), ('sweep', 'no line', 1), ('free', 'our own line', 1)])
def test_no_order_of_the_steps_gives_the_goggles_to_both(tmp_path, steps, action, leftover, switches):
    tried = 0
    for first in (0, 1):
        last = both(steps, tmp_path, action, leftover, first, ())[1] + 14       # a switch can make the way longer
        for k in range(switches + 1):
            for cuts in itertools.combinations(range(1, last + 1), k):
                wrong, _n = both(steps, tmp_path, action, leftover, first, cuts)
                tried += 1
                assert wrong is None, 'first %d, switches at %s: %s' % (first, cuts, wrong)
    assert tried > (400 if switches == 2 else 30)


def test_the_search_finds_an_order_when_there_is_one(tmp_path, steps, monkeypatch):
    """Control: without the second look at our line after a takeover (SETTLE_S) the package can have it as well."""
    monkeypatch.setattr(tc.AnalogLock, '_settled', lambda self: True)
    found = [cuts for first in (0, 1) for cuts in itertools.combinations(range(1, 40), 2)
             if both(steps, tmp_path, 'take', 'a dead program', first, cuts)[0] == 'both have the goggles']
    assert found
