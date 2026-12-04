"""Test setup: make orchestrator/ and eyepiece-pc/ importable as flat modules.

Tests use plain asserts; pytest is only the runner (gate G4).
Tests never open USB devices and never call adb against a real device.
"""
import os
import sys

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _sub in ('orchestrator', 'eyepiece-pc'):
    _p = os.path.join(_ROOT, _sub)
    if _p not in sys.path:
        sys.path.insert(0, _p)


@pytest.fixture(autouse=True)
def _no_deadman_left_from_another_test():
    """deadman.current() is the last Deadman made in the process; a test sees only the one it makes itself."""
    dm = sys.modules.get('deadman')
    if dm is not None and hasattr(dm, '_CURRENT'):
        dm._CURRENT[:] = []
    yield


@pytest.fixture(autouse=True)
def _one_copy_guard_freed_after_each_test():
    """The launcher keeps its one-copy guard (orchestrator/instance_guard.py) for the life of the process; the
    kernel frees it when the process ends. Tests start the launcher many times inside one pytest process. On
    Windows that works by itself: a named mutex can be taken again by the thread that owns it. On Linux and macOS
    a second flock() on the lock file is refused even inside the same process, so the next launcher test would
    get "already running" (exit code 3). Free what a test left behind; the program itself is not changed."""
    yield
    for name, mod in list(sys.modules.items()):
        if name.split('.')[-1] == 'instance_guard':
            for guard in list(getattr(mod, '_HELD', ())):
                guard.release()
