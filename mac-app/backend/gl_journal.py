"""Session journal: every event of the backend, with a timestamp, in a file on this Mac.

The app's log window is gone when the app closes and cannot be read from outside. The journal can:
``~/Library/Logs/Goggles Link/session.log`` (shown in Console.app as well). It holds what the log
window holds, nothing else, and never leaves the Mac.

    GL_JOURNAL=/some/file   write there instead
    GL_JOURNAL=off          write no journal

Part of Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
"""
import os
import time
from pathlib import Path
from typing import IO, Mapping, Optional

DEFAULT_PATH = Path.home() / 'Library' / 'Logs' / 'Goggles Link' / 'session.log'
MAX_BYTES = 2 * 1024 * 1024       # one older file is kept next to it
OFF = 'off'


def journal_path(env: Optional[Mapping[str, str]] = None) -> Optional[Path]:
    """Where the journal goes, or None when it is switched off."""
    chosen = (os.environ if env is None else env).get('GL_JOURNAL', '')
    if chosen.strip().lower() == OFF:
        return None
    return Path(chosen) if chosen else DEFAULT_PATH


def open_journal(path: Optional[Path]) -> Optional[IO[str]]:
    """The journal file, opened for appending. None when it is off or cannot be written: a session
    must never fail because of its journal."""
    if path is None:
        return None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > MAX_BYTES:
            path.replace(path.with_suffix('.1.log'))
        return open(path, 'a', encoding='utf-8', buffering=1)
    except OSError:
        return None


def stamped(line: str, now: Optional[float] = None) -> str:
    """`line` with the wall-clock time in front, to the millisecond."""
    moment = time.time() if now is None else now
    return '%s.%03d %s' % (time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(moment)),
                           int(moment * 1000) % 1000, line)
