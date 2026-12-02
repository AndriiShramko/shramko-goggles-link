"""One running copy of Shramko Goggles Link per PC (contract 1 of 1.3.1).

The guard is an OS object that the kernel frees when its owner process dies, so a killed copy never leaves a
stale lock behind:
- Windows: the named mutex ``Global\\ShramkoGogglesLink-1`` (all user sessions). If ``Global\\`` is refused
  (access denied), ``Local\\`` (this session) with one log line.
- macOS/Linux: ``fcntl.flock(LOCK_EX | LOCK_NB)`` on ``<tempdir>/shramko-goggles-link.lock``.

Nothing here talks to USB, adb or the goggles, and no stop path may read or wait on the guard. The launcher
decides it once, before the first device contact.
"""
import os
import sys
import tempfile
import time

DEFAULT_NAME = 'ShramkoGogglesLink'
LOCK_FILE = 'shramko-goggles-link.lock'

WAIT_OBJECT_0 = 0x00000000
WAIT_ABANDONED = 0x00000080
WAIT_TIMEOUT = 0x00000102
ERROR_ACCESS_DENIED = 5

# Guards taken by this process. A dropped mutex handle or lock file would free the guard silently, so every
# guard stays referenced here for the process lifetime; only Guard.release() (tests) removes it.
_HELD = []


def mutex_name(name=DEFAULT_NAME, scope='Global'):
    return '%s\\%s-1' % (scope, name)


def lock_path(name=DEFAULT_NAME):
    base = LOCK_FILE if name == DEFAULT_NAME else '%s.lock' % name
    return os.path.join(tempfile.gettempdir(), base)


class Guard:
    """Held guard. ``name`` is the mutex name (Windows) or the lock file path (POSIX)."""

    def __init__(self, name, closer):
        self.name = name
        self._closer = closer

    def release(self):
        if self._closer is None:
            return
        closer, self._closer = self._closer, None
        try:
            closer()
        finally:
            if self in _HELD:
                _HELD.remove(self)


class _Kernel32:
    """The three kernel32 calls the guard needs; tests replace it with a fake of the same shape."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self._ctypes = ctypes
        k = ctypes.WinDLL('kernel32', use_last_error=True)
        k.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
        k.CreateMutexW.restype = wintypes.HANDLE
        k.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        k.WaitForSingleObject.restype = wintypes.DWORD
        k.CloseHandle.argtypes = (wintypes.HANDLE,)
        k.CloseHandle.restype = wintypes.BOOL
        self._k = k

    def create_mutex(self, name):
        """-> (handle or None, last error)."""
        self._ctypes.set_last_error(0)
        h = self._k.CreateMutexW(None, False, name)
        return (h or None), self._ctypes.get_last_error()

    def wait(self, handle):
        return self._k.WaitForSingleObject(handle, 0)

    def close(self, handle):
        self._k.CloseHandle(handle)


def _acquire_windows(name, log, kernel32):
    k = kernel32 if kernel32 is not None else _Kernel32()
    full = mutex_name(name, 'Global')
    h, err = k.create_mutex(full)
    if h is None and err == ERROR_ACCESS_DENIED:
        log('instance guard: %s refused (access denied), using the session mutex' % full)
        full = mutex_name(name, 'Local')
        h, err = k.create_mutex(full)
    if h is None:
        log('instance guard: CreateMutexW(%s) failed, error %s; treated as another copy' % (full, err))
        return None
    state = k.wait(h)
    if state in (WAIT_OBJECT_0, WAIT_ABANDONED):
        # WAIT_ABANDONED: the previous owner died holding it; the kernel handed it to us.
        return Guard(full, lambda: k.close(h))
    if state != WAIT_TIMEOUT:
        log('instance guard: WaitForSingleObject(%s) = %#x; treated as another copy' % (full, state))
    k.close(h)
    return None


def _acquire_posix(name, log):
    import fcntl
    path = lock_path(name)
    try:
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o666)
    except OSError as e:
        log('instance guard: cannot open %s (%r); treated as another copy' % (path, e))
        return None
    try:
        os.fchmod(fd, 0o666)         # another user's later start must be able to open it too (umask)
    except OSError:
        pass
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return Guard(path, lambda: os.close(fd))


def acquire(name=DEFAULT_NAME, log=None, kernel32=None):
    """Take the one-copy guard now, without waiting. -> Guard if ours, None if another copy holds it."""
    log = log or (lambda text: None)
    if sys.platform == 'win32' or kernel32 is not None:
        g = _acquire_windows(name, log, kernel32)
    else:
        g = _acquire_posix(name, log)
    if g is not None:
        _HELD.append(g)
    return g


def wait_free(timeout_s, on_wait, name=DEFAULT_NAME, log=None, poll_s=1.0, sleep=time.sleep,
              clock=time.monotonic):
    """Poll acquire() every poll_s until the other copy is gone. Calls on_wait() once, when the first try finds
    the guard taken. -> Guard, or None on time-out or Ctrl+C."""
    try:
        g = acquire(name, log)
        if g is not None:
            return g
        on_wait()
        deadline = clock() + timeout_s
        while clock() < deadline:
            sleep(poll_s)
            g = acquire(name, log)
            if g is not None:
                return g
        return None
    except KeyboardInterrupt:
        return None
