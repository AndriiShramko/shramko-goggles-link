"""u164-fix F2: `find_adb` says why the bundled adb.exe did not start (reports A-20261206-0002/0003: 1.6.2 on Windows
11, "adb not found; set SHRAMKO_ADB or install platform-tools" on a PC where the installer put adb.exe next to the
program). The candidate order stays as it was; only the failure says more. Since 1.10.3 an adb given with --adb is the
only candidate.

The bundled file is real in these tests (missing / present but not a program); the other candidates are answered by
a stand-in `subprocess.run` so an adb on the test machine's PATH cannot change the outcome.
"""
import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deploy_goggles3 as dg  # noqa: E402

_REAL_RUN = subprocess.run
DEV = r'C:\dev\_tools\platform-tools\adb.exe'


def _frozen(monkeypatch, bundled, windows=True):
    monkeypatch.setattr(dg, 'bundled_exe', lambda name: bundled)
    monkeypatch.setattr(dg, 'BUNDLES_ADB', windows, raising=False)    # absent before u164: the success test runs there
    monkeypatch.delenv('SHRAMKO_ADB', raising=False)
    monkeypatch.delenv('PYTEST_CURRENT_TEST', raising=False)     # the lookup as people have it; every start is faked here


def _run_for(monkeypatch, real=(), ok=(), code=None, calls=None):
    """subprocess.run as seen by the module: the real call for `real` paths, `adb version` success for `ok`, exit
    code `code` = (path, rc) for one path, a missing file for every other candidate."""
    def run(cmd, **kw):
        if calls is not None:
            calls.append(cmd[0])
        if cmd[0] in real:
            return _REAL_RUN(cmd, **kw)
        if cmd[0] in ok:
            return subprocess.CompletedProcess(cmd, 0, b'Android Debug Bridge version 1.0.41\n', b'')
        if code and cmd[0] == code[0]:
            raise subprocess.CalledProcessError(code[1], cmd, b'', b'')
        raise FileNotFoundError(2, 'The system cannot find the file specified')
    monkeypatch.setattr(dg.subprocess, 'run', run)


def _fail(capsys, explicit=None):
    with pytest.raises(SystemExit) as e:
        dg.find_adb(explicit)
    out = capsys.readouterr().out
    head, *rows = out.strip('\n').splitlines()
    assert head.startswith('adb lookup: no candidate answered'), out
    return str(e.value.code), rows


def test_bundled_adb_missing_names_its_path_the_reason_and_what_to_do(tmp_path, monkeypatch, capsys):
    adb = str(tmp_path / 'adb.exe')                 # quarantined by an antivirus: the file is gone
    _frozen(monkeypatch, adb)
    _run_for(monkeypatch, real=(adb,))
    msg, rows = _fail(capsys)
    assert msg == dg.BUNDLED_ADB_TEXT % ('file is missing', adb, dg._site()), msg
    assert '\n' not in msg and adb in msg and 'antivirus quarantine' in msg and 'reinstall' in msg
    assert 'antivirus exception' in msg and 'SHRAMKO_ADB' not in msg
    assert rows == ['  bundled %s: file is missing' % adb, '  platform-tools %s: file is missing' % DEV,
                    '  PATH adb: not on PATH'], rows


def test_bundled_adb_present_but_not_starting_gives_the_os_error(tmp_path, monkeypatch, capsys):
    adb = tmp_path / 'adb.exe'
    adb.write_bytes(b'not a program\n')             # a damaged or blocked file: the OS refuses to start it
    adb.chmod(0o755)
    adb = str(adb)
    _frozen(monkeypatch, adb)
    _run_for(monkeypatch, real=(adb,))
    msg, rows = _fail(capsys)
    why = rows[0].split(': ', 1)[1]
    assert rows[0].startswith('  bundled %s: did not start: ' % adb) and len(why) > len('did not start: '), rows
    assert msg == dg.BUNDLED_ADB_TEXT % (why, adb, dg._site()), msg
    assert '\n' not in msg and 'did not start' in msg


def test_bundled_adb_that_exits_with_an_error_gives_the_code(tmp_path, monkeypatch, capsys):
    adb = str(tmp_path / 'adb.exe')
    _frozen(monkeypatch, adb)
    _run_for(monkeypatch, code=(adb, 0xC0000135))     # STATUS_DLL_NOT_FOUND: AdbWinApi.dll quarantined
    msg, rows = _fail(capsys)
    assert rows[0] == '  bundled %s: exited with code 0xC0000135' % adb, rows
    assert msg == dg.BUNDLED_ADB_TEXT % ('exited with code 0xC0000135', adb, dg._site()), msg


def test_not_frozen_or_not_windows_keeps_the_old_line(tmp_path, monkeypatch, capsys):
    _frozen(monkeypatch, None)                       # dev tree: no bundled candidate
    _run_for(monkeypatch)
    msg, rows = _fail(capsys)
    assert msg == dg.NO_ADB_TEXT % (dg.PLATFORM_TOOLS_URL, dg._site())
    assert [r.split()[0] for r in rows] == ['platform-tools', 'PATH'], rows
    _frozen(monkeypatch, str(tmp_path / 'adb.exe'), windows=False)    # a frozen build elsewhere: adb is not ours
    msg, rows = _fail(capsys)
    assert msg == dg.NO_ADB_TEXT % (dg.PLATFORM_TOOLS_URL, dg._site()) and rows[0].startswith('  bundled '), rows


def test_success_path_order_and_choice_unchanged(tmp_path, monkeypatch, capsys):
    adb = str(tmp_path / 'adb.exe')
    _frozen(monkeypatch, adb)
    calls = []
    _run_for(monkeypatch, ok=(adb, DEV, 'adb'), calls=calls)
    assert dg.find_adb() == adb and calls == [adb]                       # the bundled one first when it works
    calls.clear()
    monkeypatch.setenv('SHRAMKO_ADB', 'E:/env/adb.exe')
    _run_for(monkeypatch, ok=(DEV, 'adb'), calls=calls)
    assert dg.find_adb() == DEV                                           # the bundled one failed: next as before
    assert calls == ['E:/env/adb.exe', adb, DEV], calls
    calls.clear()
    _run_for(monkeypatch, ok=('D:/my/adb.exe', adb), calls=calls)
    assert dg.find_adb('D:/my/adb.exe') == 'D:/my/adb.exe' and calls == ['D:/my/adb.exe']
    assert capsys.readouterr().out == ''                                   # nothing extra on success


def test_a_given_adb_that_does_not_answer_never_becomes_another_one(tmp_path, monkeypatch):
    """29.12.2026: a made-up --adb went on to the real adb of the PC and reached the owner's goggles."""
    adb, calls = str(tmp_path / 'adb.exe'), []
    _frozen(monkeypatch, adb)
    monkeypatch.setenv('SHRAMKO_ADB', 'E:/env/adb.exe')
    _run_for(monkeypatch, ok=('E:/env/adb.exe', adb, DEV, 'adb'), calls=calls)
    with pytest.raises(SystemExit) as e:
        dg.find_adb('D:/my/adb.exe')
    assert calls == ['D:/my/adb.exe'], calls
    assert str(e.value.code) == dg.GIVEN_ADB_TEXT % ('D:/my/adb.exe', 'file is missing') and '\n' not in str(e.value.code)


def test_under_pytest_the_adb_of_this_pc_is_left_out(monkeypatch):
    """A child process of a test inherits PYTEST_CURRENT_TEST and nothing else from conftest.py."""
    _frozen(monkeypatch, None)
    calls = []
    _run_for(monkeypatch, ok=(DEV, 'adb'), calls=calls)
    monkeypatch.setenv('PYTEST_CURRENT_TEST', 'tests/test_x.py::test_y (call)')
    with pytest.raises(SystemExit):
        dg.find_adb(log=lambda *_: None)
    assert calls == []
    monkeypatch.delenv('PYTEST_CURRENT_TEST')
    assert dg.find_adb() == DEV


def test_conftest_makes_a_real_adb_a_missing_file(tmp_path, monkeypatch):
    import conftest
    name = 'adb.exe' if os.name == 'nt' else 'adb'
    real, own = tmp_path / 'real', tmp_path / 'own'
    for d in (real, own):
        d.mkdir()
        (d / name).write_bytes(b'')
        (d / name).chmod(0o755)
    monkeypatch.setattr(conftest, '_TMP', [os.path.normcase(os.path.realpath(str(own))) + os.sep])
    assert conftest.is_real_adb([str(real / name), 'devices']) and conftest.is_real_adb('"%s" devices' % (real / name))
    assert not conftest.is_real_adb([str(own / name), 'devices'])
    assert not conftest.is_real_adb([str(tmp_path / 'none' / name)]) and not conftest.is_real_adb([sys.executable, 'adb'])
    monkeypatch.setenv('PATH', str(real))
    assert conftest.is_real_adb(['adb', 'version'])
    with pytest.raises(FileNotFoundError, match='a test never runs the real adb'):
        subprocess.run(['adb', 'version'])
