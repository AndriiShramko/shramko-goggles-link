"""Lane p131-a, stage 1: one running copy per PC. The guard is an OS object the kernel frees when its owner dies
(named mutex on Windows, flock elsewhere), so a killed copy leaves no stale lock. Real child processes; no USB,
no adb. Each test uses its own guard name, never the product's, so a real running copy is not disturbed."""
import os
import subprocess
import sys
import time
import uuid

import pytest

import instance_guard as ig

HERE = os.path.dirname(os.path.abspath(ig.__file__))

HOLDER = r'''
import sys, time
sys.path.insert(0, sys.argv[1])
import instance_guard as ig
g = ig.acquire(sys.argv[2])
print('HELD' if g is not None else 'NONE', flush=True)
if g is not None:
    hold = float(sys.argv[3])
    if hold > 0:
        time.sleep(hold)
    else:
        sys.stdin.readline()
'''


def fresh_name():
    return 'ShramkoGogglesLinkTest-%s' % uuid.uuid4().hex[:12]


def start(name, hold=0.0):
    p = subprocess.Popen([sys.executable, '-c', HOLDER, HERE, name, str(hold)], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, text=True)
    return p, p.stdout.readline().strip()


def finish(p):
    if p.poll() is None:
        p.kill()
    p.wait(10)
    p.stdout.close()
    p.stdin.close()


def test_second_copy_gets_none_and_a_killed_copy_frees_the_guard():
    name = fresh_name()
    first, said = start(name)
    try:
        assert said == 'HELD'
        second, said2 = start(name)
        finish(second)
        assert said2 == 'NONE'
        first.kill()                 # killed program, no cleanup code runs
        first.wait(10)
        third, said3 = start(name)   # stale-lock case: the next start must get the guard
        finish(third)
        assert said3 == 'HELD'
    finally:
        finish(first)


def test_wait_free_returns_a_guard_once_the_holder_exits():
    name = fresh_name()
    holder, said = start(name, hold=1.5)
    calls = []
    try:
        assert said == 'HELD'
        t0 = time.monotonic()
        g = ig.wait_free(20, lambda: calls.append(1), name=name, poll_s=0.2)
        assert g is not None and calls == [1]
        assert time.monotonic() - t0 < 15
        g.release()
    finally:
        finish(holder)


def test_wait_free_times_out_and_ctrl_c_ends_the_wait():
    name = fresh_name()
    holder, said = start(name)
    try:
        assert said == 'HELD'
        calls = []
        assert ig.wait_free(0.5, lambda: calls.append(1), name=name, poll_s=0.1) is None
        assert calls == [1]

        def interrupt(s):
            raise KeyboardInterrupt
        assert ig.wait_free(600, lambda: None, name=name, sleep=interrupt) is None
    finally:
        finish(holder)


def test_wait_free_free_guard_does_not_wait():
    calls = []
    g = ig.wait_free(600, lambda: calls.append(1), name=fresh_name())
    assert g is not None and calls == []
    g.release()


def test_guard_is_kept_referenced_until_release():
    g = ig.acquire(fresh_name())
    try:
        assert g is not None and g in ig._HELD
    finally:
        g.release()
    assert g not in ig._HELD
    g.release()                      # second release is harmless


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows mutex')
def test_windows_mutex_is_global():
    g = ig.acquire(fresh_name())
    try:
        assert g.name.startswith('Global\\')
    finally:
        g.release()
    assert ig.mutex_name() == 'Global\\ShramkoGogglesLink-1'


@pytest.mark.skipif(sys.platform == 'win32', reason='POSIX lock file')
def test_posix_lock_file_name():
    assert os.path.basename(ig.lock_path()) == 'shramko-goggles-link.lock'


class FakeKernel32:
    """Shape of instance_guard._Kernel32. deny: names whose CreateMutexW fails with access denied."""

    def __init__(self, deny=(), state=ig.WAIT_OBJECT_0):
        self.deny, self.state, self.created, self.closed = set(deny), state, [], []

    def create_mutex(self, name):
        self.created.append(name)
        if name in self.deny:
            return None, ig.ERROR_ACCESS_DENIED
        return 100 + len(self.created), 0

    def wait(self, handle):
        return self.state

    def close(self, handle):
        self.closed.append(handle)


def test_default_name_is_the_global_mutex():
    k = FakeKernel32()
    g = ig.acquire(kernel32=k)
    assert k.created == ['Global\\ShramkoGogglesLink-1'] and g.name == 'Global\\ShramkoGogglesLink-1'
    g.release()
    assert k.closed == [101]


def test_global_refused_falls_back_to_local_with_one_log_line():
    k, lines = FakeKernel32(deny={'Global\\ShramkoGogglesLink-1'}), []
    g = ig.acquire(log=lines.append, kernel32=k)
    assert k.created == ['Global\\ShramkoGogglesLink-1', 'Local\\ShramkoGogglesLink-1']
    assert g is not None and g.name == 'Local\\ShramkoGogglesLink-1'
    assert len(lines) == 1 and 'Global\\ShramkoGogglesLink-1' in lines[0]
    g.release()


def test_abandoned_mutex_counts_as_ours():
    g = ig.acquire(kernel32=FakeKernel32(state=ig.WAIT_ABANDONED))
    assert g is not None
    g.release()


def test_taken_mutex_is_closed_and_gives_none():
    k = FakeKernel32(state=ig.WAIT_TIMEOUT)
    assert ig.acquire(kernel32=k) is None
    assert k.closed == [101]


def test_both_refused_gives_none():
    k, lines = FakeKernel32(deny={'Global\\ShramkoGogglesLink-1', 'Local\\ShramkoGogglesLink-1'}), []
    assert ig.acquire(log=lines.append, kernel32=k) is None
    assert len(lines) == 2


def test_guard_module_touches_no_device():
    src = open(ig.__file__, encoding='utf-8').read()
    for word in ('adb', 'usb', 'deploy', 'goggles_usb', 'winpnp', 'subprocess'):
        assert ('import %s' % word) not in src
