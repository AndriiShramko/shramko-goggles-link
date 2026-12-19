"""181-recv re-review (a), 18.12.2026: a Start that fails after the relay was copied to the goggles closes the source.

Before: the session closed a source only after it opened (gui/recv/session.py _run), and AdbLiveSource.open() took the
relay back only when the relay process did not start. adb timing out after the push (mv, chmod, the tile switch) left
/data/local/tmp/ggl_lvrelay on the goggles. Now both close: the source on any failure once the copy began, the
session on any failed open(). close() runs each step once, so the two never send the rm twice.
adb is a fake (tests/test_recv_adb_relay.py's FakeAdb); nothing here reaches goggles.
"""
import hashlib
import subprocess
import time

import pytest
from settings_guard import real_settings_untouched, real_settings_watch  # noqa: F401
from test_recv_adb_relay import REMOVE, REMOVE_TMP, FakeAdb, _only_tmp_writes, make_source

from gui.recv import session as session_mod
from gui.recv import source as src
from gui.recv.session import ReceiveSession
from gui.recv.source import Source

# what adb or the PC can raise once the push went through: a timeout (subprocess, not an OSError), adb gone, adb's
# own failure (deploy_goggles3.Adb), something unforeseen
FAILURES = [subprocess.TimeoutExpired(['adb', 'shell'], 30), OSError('adb vanished'),
            RuntimeError('adb shell failed: device offline'), ValueError('unexpected answer')]
IDS = ['timeout', 'oserror', 'runtimeerror', 'other']


@pytest.fixture
def relay(tmp_path):
    """A stand-in relay file and its SHA-256, as in tests/test_recv_adb_relay.py."""
    path = tmp_path / 'ggl_lvrelay'
    path.write_bytes(b'relay built by build.sh')
    return str(path), hashlib.sha256(path.read_bytes()).hexdigest()


class FailsAfterPush(FakeAdb):
    """Runs every command like FakeAdb, then raises `error` at the first shell command that starts with `at`
    (after doing it: the goggles ran it, the answer never came back)."""

    def __init__(self, at, error, **kw):
        super().__init__(**kw)
        self.at, self.error, self.raised = at, error, False

    def shell(self, cmd):
        out = super().shell(cmd)
        if not self.raised and cmd.startswith(self.at):
            self.raised = True
            raise self.error
        return out


@pytest.mark.parametrize('error', FAILURES, ids=IDS)
@pytest.mark.parametrize('at', ['mv ', 'chmod ', 'sha256sum /data/local/tmp/ggl_lvrelay.tmp'])
def test_the_source_takes_the_relay_back_on_a_failure_after_the_push(relay, at, error):
    adb = FailsAfterPush(at, error)
    s = make_source(adb, relay)
    assert s.ready()
    with pytest.raises(Exception) as caught:
        s.open()
    assert caught.value is error or isinstance(caught.value, OSError)       # adb's RuntimeError becomes an OSError
    assert ('push', src.RELAY_REMOTE + '.tmp') in adb.calls
    assert adb.calls.count(REMOVE) == 1 and adb.files == {}, adb.calls     # neither the relay nor its .tmp is left
    s.close()                                                              # the session closes it again: no 2nd rm
    assert adb.calls.count(REMOVE) == 1
    _only_tmp_writes(adb.calls)


@pytest.mark.parametrize('error', FAILURES, ids=IDS)
def test_the_source_takes_the_relay_back_when_it_was_already_there_and_chmod_fails(relay, error):
    adb = FailsAfterPush('chmod ', error, remote_sha=relay[1])                # pinned relay from an earlier Start
    s = make_source(adb, relay)
    assert s.ready()
    with pytest.raises(Exception):
        s.open()
    assert not [c for c in adb.calls if c[0] == 'push']
    assert adb.calls.count(REMOVE) == 1 and adb.files == {}


def test_a_failed_push_removes_the_tmp_and_the_relay(relay):
    class BrokenPush(FakeAdb):
        def push(self, local, remote):
            self.calls.append(('push', remote))
            self.files[remote] = 'part of the file'
            raise RuntimeError('push %s failed: device offline' % remote)

    adb = BrokenPush(remote_sha='an older relay')                           # an older build was on the goggles
    s = make_source(adb, relay)
    assert s.ready()
    with pytest.raises(OSError, match='device offline'):
        s.open()
    assert REMOVE_TMP in adb.calls and adb.calls[-1] == REMOVE and adb.files == {}


def test_a_failure_before_anything_reached_the_goggles_sends_nothing(tmp_path):
    adb = FakeAdb()
    wrong = tmp_path / 'ggl_lvrelay'
    wrong.write_bytes(b'not the pinned build')
    s = make_source(adb, (str(wrong), '0' * 64))
    assert s.ready()
    with pytest.raises(OSError, match='not the pinned build'):
        s.open()
    assert adb.calls == []                                                 # no rm for a copy that never began
    s.close()
    assert adb.calls == []


# -- the session ----------------------------------------------------------------------------------------------------
class HalfOpen(Source):
    """A source whose open() places something on the goggles and then fails."""
    name = 'fake'

    def __init__(self, error):
        self.error, self.calls, self.placed = error, [], False

    def ready(self):
        return True

    def open(self):
        self.calls.append('open')
        self.placed = True
        raise self.error

    def read(self):
        self.calls.append('read')
        return None

    def restart(self):
        self.calls.append('restart')

    def close(self):
        self.calls.append('close')
        self.placed = False


def _run_to_end(source, tmp_path):
    rx = ReceiveSession(source, folder=tmp_path, ffmpeg=None)
    rx.start()
    try:
        end = time.monotonic() + 10
        while rx.running() and time.monotonic() < end:
            time.sleep(0.02)
        assert not rx.running()
    finally:
        rx.stop(wait=10)
    assert not session_mod.receiving()
    return rx


@pytest.mark.parametrize('error', FAILURES, ids=IDS)
def test_the_session_closes_a_source_whose_open_failed(tmp_path, error):
    source = HalfOpen(error)
    rx = _run_to_end(source, tmp_path)
    assert source.calls == ['open', 'close'] and not source.placed
    snap = rx.snapshot()
    assert snap['phase'] == 'error'
    reason = rx._error
    assert str(error) in reason or type(error).__name__ in reason, reason  # the open() failure stays the reason


def test_a_close_that_fails_does_not_hide_the_open_failure(tmp_path):
    class CloseFails(HalfOpen):
        def close(self):
            self.calls.append('close')
            raise OSError('close broke too')

    source = CloseFails(OSError('adb timed out after the push'))
    rx = _run_to_end(source, tmp_path)
    assert source.calls == ['open', 'close'] and 'adb timed out after the push' in rx._error


@pytest.mark.parametrize('error', FAILURES, ids=IDS)
def test_the_session_and_the_adb_source_leave_nothing_on_the_goggles(relay, tmp_path, error):
    adb = FailsAfterPush('chmod ', error)
    rx = _run_to_end(make_source(adb, relay), tmp_path)
    assert rx.snapshot()['phase'] == 'error'
    assert adb.calls.count(REMOVE) == 1 and adb.files == {}, adb.calls
    _only_tmp_writes(adb.calls)
