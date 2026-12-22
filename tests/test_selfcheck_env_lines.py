"""Issue #57: --selfcheck prints what a tester used to type into a report by hand - the program version, the
Windows version and build, and the graphics adapters by name.

The three are INFO lines: they never change the PASS/FAIL verdict, and a read that fails says so in place of the
value instead of failing the check. The OS and GPU queries are faked here (a stand-in `winreg` module and a
stand-in `display_adapters`), so these tests run on every OS, with no goggles, no USB and no registry touched.
"""
import os
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / 'orchestrator', ROOT / 'eyepiece-pc', ROOT / 'tests'):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import deploy_goggles3 as dg  # noqa: E402
import eyepiece_pc  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402
import winpnp  # noqa: E402

# What the registry of a Windows 11 23H2 PC holds. ProductName still says "Windows 10": the trap #57 names, and
# the reason the build number decides the 10 / 11 name.
W11 = {'ProductName': 'Windows 10 Pro', 'CurrentBuild': '22631', 'DisplayVersion': '23H2'}
W10 = {'ProductName': 'Windows 10 Pro', 'CurrentBuild': '19045', 'DisplayVersion': '22H2'}
LAPTOP = ['NVIDIA GeForce RTX 3050 Laptop GPU', 'Intel(R) UHD Graphics']


def fake_winreg(values, fail=None):
    """A stand-in for the winreg module: only what windows_release() uses, no registry is opened."""
    mod = types.ModuleType('winreg')
    mod.HKEY_LOCAL_MACHINE = 'HKLM'

    class Key:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def open_key(root, path):
        if fail:
            raise OSError(fail)
        return Key()

    def query(key, name):
        if name not in values:
            raise OSError('no such value')       # a build that does not carry it
        return values[name], 1

    def open_key_ex(root, path, *a, **k):
        return open_key(root, path)

    def no_registry(name):
        def refuse(*a, **k):
            raise OSError('fake winreg: %s is not part of this test' % name)
        return refuse

    # Lead 39 (17.12): the stand-in replaces winreg whole. Python's own platform module (win32_ver, win32_edition)
    # calls winreg.OpenKeyEx and more while this module stands in sys.modules: Python 3.11 on the owner's PC got
    # "module 'winreg' has no attribute 'OpenKeyEx'" inside the "access is denied" handler. Every other name opens
    # nothing and raises OSError, which callers of the registry already expect.
    mod.OpenKey, mod.OpenKeyEx, mod.QueryValueEx = open_key, open_key_ex, query
    mod.__getattr__ = lambda name: no_registry(name)
    return mod


def as_windows(monkeypatch, values=None, adapters=None, fail=None, gpu_error=None):
    monkeypatch.setattr(sl.os, 'name', 'nt')
    monkeypatch.setitem(sys.modules, 'winreg', fake_winreg(values if values is not None else W11, fail))
    # the fallback text of windows_text() is platform.platform(): one fixed answer, not this PC's (nor its registry)
    monkeypatch.setattr(sl.platform, 'platform', lambda *a, **k: 'Windows-10-10.0.22631-SP0')

    def adapters_now(with_ids=False):
        if gpu_error:
            raise OSError(gpu_error)
        return list(adapters if adapters is not None else LAPTOP)

    monkeypatch.setattr(winpnp, 'display_adapters', adapters_now)


def value_of(lines, prefix):
    return next((t.split(': ', 1)[1] for t in lines if t.startswith(prefix + ':')), None)


def test_the_program_version_is_there_on_every_os():
    lines = sl.environment_info_lines()
    assert value_of(lines, 'program') == 'Shramko Goggles Link %s' % sl.__version__
    if os.name != 'nt':                          # #57 asks for Windows first; elsewhere, still name the system
        assert value_of(lines, 'system')


def test_windows_build_and_adapters(monkeypatch):
    as_windows(monkeypatch)
    lines = sl.environment_info_lines()
    # the build, not ProductName, decides that this is Windows 11
    assert value_of(lines, 'Windows') == 'Windows 11 Pro, 23H2, build 22631'
    assert value_of(lines, 'Graphics') == 'NVIDIA GeForce RTX 3050 Laptop GPU; Intel(R) UHD Graphics'


def test_windows_10_keeps_its_name(monkeypatch):
    as_windows(monkeypatch, values=W10)
    assert value_of(sl.environment_info_lines(), 'Windows') == 'Windows 10 Pro, 22H2, build 19045'


def test_a_build_without_displayversion_still_reports(monkeypatch):
    as_windows(monkeypatch, values={'ProductName': 'Windows 11 Pro', 'CurrentBuild': '22000'})
    assert value_of(sl.environment_info_lines(), 'Windows') == 'Windows 11 Pro, build 22000'


def test_a_registry_that_refuses_is_one_info_line_not_a_failure(monkeypatch):
    as_windows(monkeypatch, fail='access is denied')
    lines = sl.environment_info_lines()
    assert 'could not be read' in value_of(lines, 'Windows')
    assert value_of(lines, 'Graphics')           # the next line is still read
    assert not any(t.startswith(('FAIL', 'PASS')) for t in lines)


def test_a_gpu_query_that_refuses_is_one_info_line(monkeypatch):
    as_windows(monkeypatch, gpu_error='EnumDisplayDevicesW failed')
    lines = sl.environment_info_lines()
    assert 'could not be read' in value_of(lines, 'Graphics')
    assert value_of(lines, 'Windows')            # the line before it is unaffected
    assert not any(t.startswith(('FAIL', 'PASS')) for t in lines)


def test_a_pc_that_reports_no_adapter_says_so(monkeypatch):
    as_windows(monkeypatch, adapters=[])
    assert value_of(sl.environment_info_lines(), 'Graphics') == 'none reported'


def test_selfcheck_prints_them_as_info_and_keeps_its_verdict(monkeypatch, capsys, tmp_path):
    """In --selfcheck itself: the lines come out as INFO, ahead of the checks, and the return code is unchanged.

    On Windows --selfcheck goes on to the DJI device lines, so the PnP reads are faked here: no test reads this PC's
    real USB bus (conftest `_no_real_usb_bus_read`), and the OpenGL check starts no child process."""
    monkeypatch.setattr(winpnp, 'dji_devices', lambda: [])          # PnP enumeration: none, so no USB bus read
    monkeypatch.setattr(winpnp, 'list_goggles', lambda: [])
    monkeypatch.setattr(winpnp, 'mode', lambda nodes: 'absent')
    monkeypatch.setattr(sl, 'play360_gl_ready', lambda timeout=None: 'GL OK')
    monkeypatch.setattr(eyepiece_pc, 'find_ffmpeg', lambda: 'ffmpeg-simulated')
    monkeypatch.setattr(sl.subprocess, 'run',
                        lambda *a, **k: types.SimpleNamespace(stdout='libx264\nadb 1.0.41\n'))
    monkeypatch.setattr(dg, 'find_adb', lambda: 'adb-simulated')
    monkeypatch.setattr(dg, 'MODS', [])
    for m in ('natartos_loader.so', 'eyepiece_bridge', 'inject.sh'):
        (tmp_path / m).write_text('x')
    monkeypatch.setattr(dg, 'DIST', tmp_path)

    rc = sl.selfcheck()
    lines = capsys.readouterr().out.splitlines()

    version = 'INFO  program: Shramko Goggles Link %s' % sl.__version__
    assert lines[0] == version                   # ahead of the checks, where a tester copies it from
    assert rc == 0 and lines[-1] == 'selfcheck: PASS'
    assert not any(t.startswith('FAIL') for t in lines)


def test_the_log_names_the_same_windows_as_selfcheck(monkeypatch):
    """The review on #319: environment_report() (the log) reads the program, Windows and Graphics lines from the
    same functions as --selfcheck, so a Windows 11 PC is not "Windows-10-10.0.22631" in one and "Windows 11" in
    the other. The USB probe after them is stopped here: no test reads this PC's real USB bus."""
    import goggles_usb
    as_windows(monkeypatch)

    def stop():
        raise RuntimeError('stopped by the test')

    monkeypatch.setattr(goggles_usb, 'libusb0_dlls', stop)
    report = sl.environment_report().splitlines()
    info = sl.environment_info_lines()
    assert report[0] == 'Shramko Goggles Link %s' % sl.__version__
    assert value_of(report, 'Windows') == value_of(info, 'Windows') == 'Windows 11 Pro, 23H2, build 22631'
    assert value_of(report, 'Graphics') == value_of(info, 'Graphics')
    assert any(t.startswith('environment probe failed') for t in report)    # the rest of the probe, as before


def test_the_log_keeps_its_windows_line_when_the_registry_refuses(monkeypatch):
    import goggles_usb
    as_windows(monkeypatch, fail='access is denied')
    monkeypatch.setattr(goggles_usb, 'libusb0_dlls', lambda: [])
    monkeypatch.setattr(winpnp, 'dji_assistant_processes', lambda: [])
    monkeypatch.setattr(winpnp, 'usb_nodes', lambda: [])
    monkeypatch.setattr(winpnp, 'known_goggles', lambda: [])
    report = sl.environment_report().splitlines()
    assert 'could not be read' in value_of(report, 'Windows')
    assert value_of(report, 'Graphics') == 'NVIDIA GeForce RTX 3050 Laptop GPU; Intel(R) UHD Graphics'
