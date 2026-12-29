"""Acceptance test: RawWriter._work must finish on any exception, not just OSError.

A non-OSError (e.g. ValueError from a closed file, MemoryError from join)
must not leave the writer thread with _done unset and a stale _ENDED entry.
"""
import time

from gui.recv import rawwriter


class FakeFile:
    """A file stand-in that raises ValueError on write or close (a non-OSError)."""

    def __init__(self, error_on='write', after=1):
        self.error_on = error_on
        self.after = after
        self.writes = []
        self.closed = False
        self._calls = 0

    def write(self, data):
        self._calls += 1
        if self.error_on == 'write' and self._calls >= self.after:
            raise ValueError('I/O operation on closed file (simulated)')
        self.writes.append(data)

    def close(self):
        self.closed = True
        if self.error_on == 'close':
            raise ValueError('close on a closed file (simulated)')


def test_write_valueerror_sets_done_and_clears_ended():
    """A non-OSError on write must report the failure, set _done, and clear _ENDED."""
    rawwriter._ENDED.clear()
    f = FakeFile(error_on='write', after=1)
    w = rawwriter.RawWriter(f, backlog_s=30)
    w.offer(b'chunk', 0.0)
    w.end()
    ok, cause = w.wait_done(time.monotonic() + 5)

    assert ok is False, f'expected failure, got ok={ok}, cause={cause!r}'
    assert 'writing the file failed' in cause, f'cause={cause!r}'
    assert w._done.is_set(), '_done was never set'
    assert rawwriter.ended_writers() == 0, f'stale _ENDED: {rawwriter.ended_writers()}'
    assert f.writes == [], f'wrote after the error: {f.writes}'


def test_close_valueerror_sets_done_and_clears_ended():
    """A non-OSError on close must report the failure, set _done, and clear _ENDED."""
    rawwriter._ENDED.clear()
    f = FakeFile(error_on='close')
    w = rawwriter.RawWriter(f, backlog_s=30)
    w.offer(b'data', 0.0)
    w.end()
    ok, cause = w.wait_done(time.monotonic() + 5)

    assert ok is False, f'expected failure, got ok={ok}, cause={cause!r}'
    assert 'closing the file failed' in cause, f'cause={cause!r}'
    assert w._done.is_set(), '_done was never set'
    assert rawwriter.ended_writers() == 0, f'stale _ENDED: {rawwriter.ended_writers()}'
    assert f.writes == [b'data'], f'unexpected writes: {f.writes}'


def test_guard_oserror_still_works():
    """GUARD: OSError on write still behaves as before — the existing path is preserved."""
    rawwriter._ENDED.clear()

    class OSErrFile:
        def __init__(self):
            self.writes = []
            self.closed = False
            self._calls = 0
        def write(self, data):
            self._calls += 1
            if self._calls >= 1:
                raise OSError(28, 'No space left on device')
            self.writes.append(data)
        def close(self):
            self.closed = True

    f = OSErrFile()
    w = rawwriter.RawWriter(f, backlog_s=30)
    w.offer(b'good', 0.0)
    w.end()
    ok, cause = w.wait_done(time.monotonic() + 5)

    assert ok is False and 'No space' in cause, f'{ok=} {cause=}'
    assert w._done.is_set()
    assert rawwriter.ended_writers() == 0
    assert f.writes == []
