"""The writer of one raw .h264 recording: one thread per file, fed through a memory queue.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

Why this exists: the receiving thread must never wait for the
disk, so offer() only appends to memory and every write/flush/close of the file happens on the writer's own
thread. The unwritten backlog is bounded by time, never by a queue capacity: a burst above any capacity on a
disk that keeps up is stored complete (the arrival size alone is never exhaustion), but storage that keeps
falling behind -- the oldest unwritten unit has waited backlog_s -- fails its recording at once, at the price of
nothing: every accepted byte stays queued and is written when the disk answers again, so the file always holds
an exact prefix of the accepted units, in order. A write or close error stops the writing right there: the
file keeps the prefix it has (a later op is never written over a gap), the first error is the one reported,
and the close still runs so the file is finished as far as the disk allows.

Every writer whose recording already ended (a stop or a failure) while it is still writing out is counted
process-wide in ended_writers(): a new recording is refused past STUCK_WRITERS_MAX, so stuck writers cannot
pile up without limit across recordings and sessions.
"""
import threading
import time
from collections import deque

#: provisional -- the one approved per-wait value: unwritten
#: video may wait this long before its recording is failed (the backlog limit and the stop store limit).
#: Set once per wait, never renewed by progress.
WAIT_LIMIT_S = 5.0

#: provisional: a new recording is refused while this many writers whose recording already
#: ended are still writing out a stuck disk, over every recording and session of the process together.
STUCK_WRITERS_MAX = 3

#: provisional: the memory backstop of the unwritten backlog -- far above what WAIT_LIMIT_S
#: of the real stream could ever be (about 6 MB/s from the goggles, so about 30 MB per limit), so a healthy disk
#: never reaches it and a burst's arrival size alone never fires it; it ends only a pathological flood over
#: a disk that takes nothing (the backlog is bounded in bytes as well as in time).
QUEUE_BYTES_MAX = 256 * 1024 * 1024

_ENDED = set()
_ENDED_LOCK = threading.Lock()


def ended_writers():
    """Writers of this process whose recording already ended (stopped or failed) while they are still writing
    out or closing their file: they hold a slow or stuck disk and keep unwritten data in memory."""
    with _ENDED_LOCK:
        return len(_ENDED)


class RawWriter:
    """The thread that writes one file exactly once, in offer order.

    offer(data, at) -> the problem ('' while sound). It never waits for the disk. After a non-empty answer
    (the backlog limit fired, or a write/close error was already seen) the recording ends and nothing more is
    accepted. end() closes the input; the thread then writes out everything accepted, flushes and closes the
    file, and answers through wait_done().
    """

    def __init__(self, file, backlog_s=WAIT_LIMIT_S, clock=time.monotonic):
        self._file = file
        self._backlog_s = backlog_s
        self._clock = clock
        self._items = deque()                       # (bytes to write, offered-at) -- the only order there is
        self._queued_bytes = 0                      # the memory the backlog holds right now
        self._cond = threading.Condition()
        self._ended = False
        self.problem = ''                           # the backlog limit fired (no disk error yet: it is behind)
        self.cause = ''                             # the first write or close error seen (the one reported)
        self.written = 0                            # bytes handed to the file so far (diagnostics)
        self._done = threading.Event()
        self._done_at = None                        # when the file was closed, on this writer's clock
        self._thread = threading.Thread(target=self._work, name='recv-rawwrite', daemon=True)
        self._thread.start()

    def offer(self, data, at):
        """Queue `data` (offered at the monotonic-ish time `at`) for writing, memory only. -> '' or the problem
        this recording ends with. The unit is queued before the problem answer: accepted data is never dropped
        just to make the bound look smaller."""
        data = bytes(data)
        with self._cond:
            if self.cause or self.problem or self._ended:
                return self.cause or self.problem or 'the recording already ended'
            if data:
                self._items.append((data, at))
                self._queued_bytes += len(data)
                self._cond.notify_all()
            if self._items and at - self._items[0][1] >= self._backlog_s:
                self.problem = ('storing the recording fell behind: the disk has not taken the queued video for '
                                'at least %g s' % self._backlog_s)
            elif self._queued_bytes >= QUEUE_BYTES_MAX:
                self.problem = ('storing the recording fell behind: more than %d MB of unwritten video are '
                                'waiting for the disk' % (QUEUE_BYTES_MAX // (1024 * 1024)))
            return self.problem

    def end(self):
        """No more input: everything accepted is written out, then the file is flushed and closed."""
        with self._cond:
            if self._ended:
                return
            with _ENDED_LOCK:
                _ENDED.add(self)    # until the close below has really happened. Inside the condition
                                    # lock, before the notify: the writer thread can run its discard only
                                    # after it, so no stale entry can be left behind to refuse a Record
            self._ended = True
            self._cond.notify_all()

    def wait_done(self, deadline=None):
        """(ok, cause): ok True -- everything accepted is stored and the file is closed; ok False -- the first
        store error stopped it (cause names it); ok None -- not done by `deadline` (a time of this writer's
        clock): the caller fails the recording at its stop limit while this thread writes on alone.
        Waits for ever with deadline None (used only where a wait cannot stall the receiving thread)."""
        if deadline is None:
            self._done.wait()
        else:
            self._done.wait(max(0.0, deadline - self._clock()))
        if not self._done.is_set():
            return None, ''
        if deadline is not None and not self.cause and self._done_at > deadline:
            return None, ''                         # closed after the limit: late, however late it is looked at
        return not self.cause, self.cause

    # -- the writer thread ----------------------------------------------------------------------------------
    def _work(self):
        while True:
            with self._cond:
                while not self._items and not self._ended:
                    self._cond.wait()
                if not self._items:
                    break                           # ended and everything accepted is written
                parts = []                          # everything waiting right now, in offer order, as one write:
                while self._items:                  # the drain keeps up even with a burst
                    data, _at = self._items.popleft()
                    parts.append(data)
                    self._queued_bytes -= len(data)
            if self.cause:
                continue                            # after a store failure nothing more is written: the file
                                                    # stays an exact prefix of the accepted bytes
            try:
                data = parts[0] if len(parts) == 1 else b''.join(parts)
                self._file.write(data)
                self.written += len(data)
            except Exception as error:
                self._first('writing the file failed: %s' % error)
        try:
            self._file.close()                      # flushes what the buffer still holds; may fail too
        except Exception as error:
            self._first('closing the file failed: %s' % error)
        self._done_at = self._clock()
        with _ENDED_LOCK:
            _ENDED.discard(self)
        self._done.set()

    def _first(self, cause):
        with self._cond:
            if not self.cause:
                self.cause = cause
