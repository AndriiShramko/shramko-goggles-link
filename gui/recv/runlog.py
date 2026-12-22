"""The Goggles -> PC tab's run log in the window process (G8 59c28050 F2a).

The console's run log comes from start_log() in the launcher: main() opens it before anything else. The window opens no
log of its own: each PC -> goggles session opens one and closes it when it ends (gui/stream.py _close_log), so between
sessions log_only() wrote nothing and every line of this tab was lost, the service-mode step's own lines with them.

Here: a log of its own per Start of this tab, run-YYYYmmdd-HHMMSS-recv.log in the launcher's logs folder (the same folder
and the same keep-the-last-19 rule as start_log, the same run-*.log name so G8 and the rotation find it). Its path
becomes the launcher's LOG['path'], so Report a problem (gui/report.py) and the 360 tab's lines (gui/goggles.py _log) read
and write the log of this tab's last run, as they do after a PC -> goggles session. While a PC -> goggles session's log is
open (LOG['fh']) lines go there instead, as before. During the service-mode step `capture()` makes this log the
launcher's LOG['fh'] and tees sys.stdout into it, so reach_service_mode's say() and log_only() lines land in it as they
land in the console's log. Nothing here ever raises: a log line never stops a start.
"""
import contextlib
import sys
import threading
import time
from pathlib import Path

PREFIX, SUFFIX = 'run-', '-recv.log'
KEEP = 19                       # start_log() keeps the last 19 run-*.log files; one rule for both

_LOCK = threading.Lock()
_CUR = {'path': None}


def _launcher():
    try:
        import shramko_goggles_link as sl
        return sl
    except Exception:  # noqa: BLE001 - a bare test without the launcher: no log
        return None


def _folder(sl):
    get = getattr(sl, 'logs_folder', None)
    return Path(get()) if callable(get) else None


def _stamp():
    return time.strftime('%H:%M:%S')


def begin(title, launcher=None):
    """A new log for one Start of the tab: header lines (program, Windows, time, `title`), the launcher's LOG['path']
    pointed at it. -> its Path, or None when it cannot be written (then lines go nowhere, as before)."""
    sl = launcher or _launcher()
    if sl is None:
        return None
    try:
        base = _folder(sl)
        if base is None:
            return None
        base.mkdir(parents=True, exist_ok=True)
        with _LOCK:
            for f in sorted(base.glob(PREFIX + '*.log'))[:-KEEP]:     # as start_log: the last 19 and the new one
                f.unlink(missing_ok=True)
            path = base / time.strftime(PREFIX + '%Y%m%d-%H%M%S' + SUFFIX)
            n = 1
            while path.exists():        # two Starts in one second: never a second writer on one file
                path = base / time.strftime(PREFIX + '%Y%m%d-%H%M%S' + '-%d' % n + SUFFIX)
                n += 1
            head = []
            for part in ('program_text', 'windows_text'):
                fn = getattr(sl, part, None)
                try:
                    head.append(fn() if callable(fn) else '')
                except Exception:  # noqa: BLE001 - a header line is evidence only
                    pass
            head.append(time.strftime('Started %Y-%m-%d %H:%M:%S (window, Goggles -> PC tab): ') + str(title))
            with open(path, 'w', encoding='utf-8', errors='replace') as fh:
                fh.write('\n'.join(h for h in head if h) + '\n')
            _CUR['path'] = path
            if not sl.LOG.get('fh'):    # a PC -> goggles session's own log stays the one it reports on
                sl.LOG['path'] = path
        return path
    except Exception:  # noqa: BLE001
        return None


def line(text, launcher=None):
    """One line of this tab: to the open PC -> goggles session log if there is one (log_only), else to this tab's log
    of the last Start (opened here when there is none yet)."""
    sl = launcher or _launcher()
    if sl is None:
        return
    try:
        if sl.LOG.get('fh'):
            sl.log_only(text, mark=False)
            return
        path = _CUR['path'] or begin('(a line before any Start)', sl)
        if path is None:
            return
        with _LOCK, open(path, 'a', encoding='utf-8', errors='replace') as fh:
            fh.write('%s %s\n' % (_stamp(), str(text).rstrip('\n')))
    except Exception:  # noqa: BLE001
        pass


def current():
    """The path of this tab's log of the last Start, or None."""
    return _CUR['path']


@contextlib.contextmanager
def capture(launcher=None):
    """The service-mode step (gui/recv/api.reach_service): the launcher's say() and log_only() lines go to this tab's
    log, as start_log's Tee sends them to the console's. Only when no PC -> goggles session log is open (one cannot
    start meanwhile: the step holds the receive claim). sys.stdout / sys.stderr and LOG are put back afterwards."""
    sl = launcher or _launcher()
    fh = None
    saved = None
    try:
        if sl is not None and not sl.LOG.get('fh'):
            path = _CUR['path'] or begin('(the service-mode step)', sl)
            if path is not None:
                fh = open(path, 'a', encoding='utf-8', errors='replace')
                saved = (sys.stdout, sys.stderr, dict(sl.LOG))
                sl.LOG.update(fh=fh, path=path)
                sys.stdout = sl.Tee(saved[0], fh)
                sys.stderr = sl.Tee(saved[1], fh)
    except Exception:  # noqa: BLE001 - without the capture the step runs as before
        fh = None
    try:
        yield
    finally:
        if saved is not None:
            try:
                sys.stdout, sys.stderr = saved[0], saved[1]
                if sl.LOG.get('fh') is fh:
                    sl.LOG.update(fh=saved[2].get('fh'), console=saved[2].get('console'))
            except Exception:  # noqa: BLE001
                pass
        if fh is not None:
            try:
                fh.close()
            except Exception:  # noqa: BLE001
                pass
