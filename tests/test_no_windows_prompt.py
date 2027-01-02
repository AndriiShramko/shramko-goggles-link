"""No test asks Windows for administrator rights (tests/conftest.py, `_dll_function`).

Here the shell32 under the guard is a made-up one that writes down who called it, so Windows is not asked when the guard is
broken either: the test fails."""
import ctypes
import os
import sys
import threading
import types

import pytest

import n3_adb
import winpnp
from gui.recv import netsetup

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='the prompt is a Windows thing')


@pytest.fixture
def called(monkeypatch):
    """What reached the made-up DLLs that stand under the guard: [function name]."""
    names = []

    class Dll(ctypes.CDLL):
        def __init__(self, *_a, **_k):                  # nothing is loaded
            self._name = 'made up'

        def _FuncPtr(self, key):
            return lambda *_a: names.append(key[0]) or 0
    monkeypatch.setattr(ctypes, 'WinDLL', Dll)
    monkeypatch.setattr(ctypes, 'windll', ctypes.LibraryLoader(Dll))
    return names


def test_the_made_up_dll_is_reached_by_every_other_function(called):
    assert ctypes.WinDLL('shell32').IsUserAnAdmin() == 0 and ctypes.windll.shell32.SHGetFolderPathW() == 0
    assert called == ['IsUserAnAdmin', 'SHGetFolderPathW']


@pytest.mark.parametrize('ask', [
    lambda: winpnp.run_elevated_exe('x.exe', '', 1), lambda: winpnp.run_elevated(['--restore-usb'], 1),
    lambda: winpnp.run_elevated(['--x'], 1, cancel=threading.Event()), lambda: netsetup.run_elevated('x.exe', '', 1)])
def test_every_way_to_the_prompt_ends_declined_and_windows_is_not_asked(called, ask):
    assert ask() == winpnp.ELEVATION_DECLINED and called == []


def test_the_two_network_steps_end_as_after_a_no(called):
    said = []
    assert netsetup.setup(1) == {'result': 'cancelled', 'detail': ''}
    assert n3_adb._set_host_ip_elevated(said.append) == 'ERROR' and 'declined' in said[0]
    assert called == []


@pytest.mark.parametrize('name', ['ShellExecuteW', 'ShellExecuteA', 'ShellExecuteExW', 'ShellExecuteExA'])
def test_the_other_doors_of_shell32_are_shut_too(called, name):
    assert getattr(ctypes.windll.shell32, name)() == 0 and ctypes.WinDLL('shell32')[name]() == 0 and called == []


def test_the_real_shell32_has_the_guard_in_front():
    """Nothing is called: the function that a test would get is the guard's own, not one of Windows."""
    for dll in (ctypes.WinDLL('shell32'), ctypes.windll.shell32):
        assert dll.ShellExecuteExW is sys.modules['conftest']._shell_execute and dll.ShellExecuteW is dll.ShellExecuteExW
        assert dll.IsUserAnAdmin is not dll.ShellExecuteExW


def test_a_test_with_its_own_shell32_still_runs_the_real_function(monkeypatch):
    asked = []

    def execute(ref):
        info = ref._obj
        asked.append((info.lpVerb, info.lpFile, info.lpParameters, info.nShow))
        info.hProcess = 5
        return 1

    def exit_code(_process, ref):
        ref._obj.value = 7
        return 1
    monkeypatch.setattr(ctypes, 'WinDLL', lambda *_a, **_k: types.SimpleNamespace(ShellExecuteExW=execute))
    monkeypatch.setattr(ctypes, 'windll', types.SimpleNamespace(kernel32=types.SimpleNamespace(
        WaitForSingleObject=lambda *_a: 0, GetExitCodeProcess=exit_code, CloseHandle=lambda *_a: 1)))
    assert winpnp.run_elevated_exe('x.exe', '--y', 1) == 7 and asked == [('runas', 'x.exe', '--y', 0)]
