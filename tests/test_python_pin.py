"""The Windows installer is built with Python 3.13 only (packaging/python_pin.py, scripts/build_onefile.ps1, the spec).

Part of Shramko Goggles Link (AGPL-3.0-or-later). PyInstaller is not run; the build script runs in a copy of the tree with a
stand-in for the interpreter that notes what it was asked."""
import importlib.util
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HELPER = ROOT / 'packaging' / 'python_pin.py'
PS1 = ROOT / 'scripts' / 'build_onefile.ps1'
SPEC = ROOT / 'packaging' / 'ShramkoGogglesLink-Setup.spec'
_spec = importlib.util.spec_from_file_location('python_pin', HELPER)
pin = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pin)


def built(path, number=313, dll=b'python313.dll', tail=b''):
    path.write_bytes(b'MZ' + b'\0' * 5000 + pin.MAGIC + struct.pack('!IIII64s', 4000, 100, 50, number, dll) + tail)
    return path


# ---------------------------------------------------------------- the helper

@pytest.mark.parametrize('version', [(3, 11, 9), (3, 12, 1), (3, 14, 0), (2, 13, 0)])
def test_another_python_is_refused(version):
    with pytest.raises(SystemExit, match=r'refusing to build with Python %d\.%d .*needs Python 3\.13' % version[:2]):
        pin.require_python(version)


def test_python_313_builds():
    assert pin.require_python((3, 13, 3)) == (3, 13, 3)


def test_the_built_program_must_hold_313(tmp_path):
    assert pin.require_bundled(built(tmp_path / 'a.exe')) == 'python313.dll'
    assert pin.require_bundled(built(tmp_path / 'signed.exe', tail=b'\7' * 9000)) == 'python313.dll'
    for name, number, dll in (('b.exe', 311, b'python311.dll'), ('c.exe', 314, b'python314.dll'),
                              ('d.exe', 313, b'python311.dll'), ('f.exe', 311, b'python313.dll')):
        with pytest.raises(SystemExit, match='do not publish it'):
            pin.require_bundled(built(tmp_path / name, number, dll))
    (tmp_path / 'e.exe').write_bytes(b'MZ' + b'\0' * 100)
    with pytest.raises(SystemExit, match='not a program built by PyInstaller'):
        pin.require_bundled(tmp_path / 'e.exe')


def test_the_command_line(tmp_path):
    def run(*args):
        return subprocess.run([sys.executable, '-X', 'utf8', str(HELPER), *map(str, args)], capture_output=True, text=True,
                              timeout=60)
    r = run()
    assert r.returncode == (0 if sys.version_info[:2] == (3, 13) else 2), r.stderr
    assert run(built(tmp_path / 'a.exe')).returncode == 0
    r = run(built(tmp_path / 'b.exe', 311, b'python311.dll'))
    assert r.returncode == 2 and 'holds Python 3.11' in r.stderr
    assert run(tmp_path / 'missing.exe').returncode == 2


# ---------------------------------------------------------------- the spec and the script

def test_the_spec_stops_before_analysis():
    text = SPEC.read_text(encoding='utf-8')
    assert text.index('_py_pin.require_python()') < text.index('a = Analysis(')


def test_the_script_names_313_and_never_takes_the_default_python():
    raw = PS1.read_bytes()
    assert all(b < 128 for b in raw)
    text = raw.decode('ascii')
    assert 'Python 3.13' in text and '3.11' not in text and "= 'python'" not in text
    assert text.index("python_pin.py')") < text.index('ffmpeg_pin.py\')') < text.index('-m PyInstaller') < text.index(
        "python_pin.py') $exe")


windows = pytest.mark.skipif(sys.platform != 'win32' or not shutil.which('powershell'), reason='needs Windows PowerShell')
# answers as the interpreter: python_pin 0 or 2 (PIN), PyInstaller leaves the program, everything is noted in asked.txt
STAND_IN = r'''@echo off
echo %* >> "%~dp0asked.txt"
echo %* | findstr /c:"python_pin.py" >nul
if not errorlevel 1 goto pin
echo %* | findstr /c:"PyInstaller" >nul
if errorlevel 1 exit /b 0
mkdir "%~dp0..\installer-out\onefile-dist" 2>nul
echo built > "%~dp0..\installer-out\onefile-dist\ShramkoGogglesLink-Setup-9.9.9.exe"
exit /b 0
:pin
echo %* | findstr /c:".exe" >nul
if errorlevel 1 exit /b %PIN%
exit /b %BUILT_PIN%
'''


@pytest.fixture
def tree(tmp_path):
    for d in ('scripts', 'packaging/icon', 'bin'):
        (tmp_path / d).mkdir(parents=True)
    shutil.copy(PS1, tmp_path / 'scripts')
    (tmp_path / 'packaging' / 'icon' / 'shramko-goggles-link.ico').write_bytes(b'0')
    (tmp_path / 'shramko_goggles_link.py').write_text("__version__ = '9.9.9'\n", encoding='ascii')
    (tmp_path / 'bin' / 'python.cmd').write_text(STAND_IN, encoding='ascii')

    def run(own=True, built_pin='0', python_pin='0', path=None):
        env = {k: v for k, v in os.environ.items() if k.upper() not in ('SHRAMKO_PY', 'PATH')}
        system = os.path.join(os.environ['SYSTEMROOT'], 'System32')
        env.update(PATH=os.pathsep.join(filter(None, (path, system))), PIN=python_pin, BUILT_PIN=built_pin)
        if own:
            env['SHRAMKO_PY'] = str(tmp_path / 'bin' / 'python.cmd')
        r = subprocess.run([shutil.which('powershell'), '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                            str(tmp_path / 'scripts' / 'build_onefile.ps1')], capture_output=True, text=True, env=env, timeout=120)
        asked = tmp_path / 'bin' / 'asked.txt'
        return r.returncode, ' '.join((r.stdout + r.stderr).split()), asked.read_text('ascii') if asked.exists() else ''
    return run


@windows
def test_the_script_builds_with_313_and_checks_the_built_program(tree):
    rc, said, asked = tree()
    assert rc == 0 and 'version 9.9.9' in said, said
    lines = [ln for ln in asked.splitlines() if ln.strip()]
    assert ['python_pin' in ln for ln in lines] == [True, False, False, True]
    assert 'PyInstaller' in lines[2] and lines[3].rstrip().rstrip('"').endswith('ShramkoGogglesLink-Setup-9.9.9.exe')


@windows
def test_the_script_stops_with_another_python_and_builds_nothing(tree):
    rc, said, asked = tree(python_pin='2')
    assert rc != 0 and 'Python 3.13' in said and 'nothing was built' in said and 'PyInstaller' not in asked


@windows
def test_the_script_does_not_fall_back_to_the_python_of_the_path(tree, tmp_path):
    rc, said, asked = tree(own=False, path=str(tmp_path / 'bin'))      # a `python` is there, the launcher `py` is not
    assert rc != 0 and 'Python 3.13 was not found' in said and asked == ''


@windows
def test_the_script_refuses_a_built_program_with_another_python(tree):
    rc, said, _asked = tree(built_pin='2')
    assert rc != 0 and 'does not hold Python 3.13' in said and 'SHA256' not in said
