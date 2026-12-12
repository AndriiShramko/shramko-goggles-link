"""170-ffpin: the installer build bundles only the FFmpeg pinned in packaging/licenses/ffmpeg-SOURCE.txt.

1.7.0 was first built with SHRAMKO_FFMPEG pointing at the gates' FFmpeg (Shutter Encoder, 6.x, shared DLLs):
the spec bundled it without a check, the licence file named another build and the Goggles 3 video plane ran at
about 49 fps. packaging/ffmpeg_pin.py now stops the build unless the file has the SHA-256 of the
'SHA-256 of ffmpeg.exe:' line. Small temp files stand in for ffmpeg.exe; nothing is built, nothing is bundled.
"""
import hashlib
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HELPER = ROOT / 'packaging' / 'ffmpeg_pin.py'
SPEC = ROOT / 'packaging' / 'ShramkoGogglesLink-Setup.spec'
PS1 = ROOT / 'scripts' / 'build_onefile.ps1'
REAL_PIN = 'ed8f66cb877087a96f5bbb40a2944f0e764f2ad8870d5cb647360d912e62bc07'


def _pin():
    spec = importlib.util.spec_from_file_location('ffmpeg_pin_under_test', HELPER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _fake(tmp_path, body=b'not really ffmpeg\n'):
    exe = tmp_path / 'ffmpeg.exe'
    exe.write_bytes(body)
    return exe, hashlib.sha256(body).hexdigest()


def _source(tmp_path, line):
    txt = tmp_path / 'ffmpeg-SOURCE.txt'
    txt.write_text('FFmpeg bundled with Shramko Goggles Link\n\n' + line + 'Size: 18 bytes\n', encoding='utf-8')
    return txt


def test_real_source_txt_has_the_pin():
    assert _pin().expected_sha256() == REAL_PIN


def test_accepts_the_pinned_file(tmp_path):
    exe, digest = _fake(tmp_path)
    txt = _source(tmp_path, f'SHA-256 of ffmpeg.exe: {digest.upper()}\n')
    assert _pin().require_pinned(str(exe), str(txt)) == digest


def test_refuses_another_ffmpeg_naming_both_hashes_and_the_file(tmp_path):
    exe, digest = _fake(tmp_path)
    txt = _source(tmp_path, f'SHA-256 of ffmpeg.exe: {REAL_PIN}\n')
    with pytest.raises(SystemExit) as e:
        _pin().require_pinned(str(exe), str(txt))
    msg = str(e.value.code)
    assert 'refusing to bundle' in msg and str(exe) in msg
    assert f'found    SHA-256 {digest}' in msg and f'expected SHA-256 {REAL_PIN}' in msg


@pytest.mark.parametrize('line', ['', 'SHA-256: 0123\n', 'SHA-256 of ffmpeg.exe: not-a-hash\n',
                                  f'SHA-256 of ffmpeg.exe: {REAL_PIN}\nSHA-256 of ffmpeg.exe: {"0" * 64}\n'])
def test_refuses_without_exactly_one_pin_line(tmp_path, line):
    exe, digest = _fake(tmp_path)
    txt = _source(tmp_path, line)
    with pytest.raises(SystemExit) as e:
        _pin().require_pinned(str(exe), str(txt))
    assert "'SHA-256 of ffmpeg.exe: <64 hex digits>' line" in str(e.value.code)


def test_refuses_a_missing_ffmpeg(tmp_path):
    txt = _source(tmp_path, f'SHA-256 of ffmpeg.exe: {REAL_PIN}\n')
    with pytest.raises(SystemExit) as e:
        _pin().require_pinned(str(tmp_path / 'nope.exe'), str(txt))
    assert 'does not exist' in str(e.value.code) and REAL_PIN in str(e.value.code)


def test_refuses_a_relative_path_pyinstaller_would_resolve_against_the_spec_folder(tmp_path, monkeypatch):
    """review-ffpin: the guard hashed ./ffmpeg.exe while PyInstaller bundled packaging/ffmpeg.exe."""
    exe, digest = _fake(tmp_path)
    txt = _source(tmp_path, f'SHA-256 of ffmpeg.exe: {digest}\n')
    (tmp_path / 'packaging').mkdir()
    (tmp_path / 'packaging' / 'ffmpeg.exe').write_bytes(b'another build\n')
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as e:
        _pin().require_pinned('ffmpeg.exe', str(txt))
    assert 'is not an absolute path' in str(e.value.code) and digest in str(e.value.code)


def test_refuses_a_path_pyinstaller_would_read_as_a_glob(tmp_path):
    body = b'pinned build in a folder with brackets\n'
    exe = tmp_path / 'ffmpeg[1].exe'
    exe.write_bytes(body)
    digest = hashlib.sha256(body).hexdigest()
    txt = _source(tmp_path, f'SHA-256 of ffmpeg.exe: {digest}\n')
    with pytest.raises(SystemExit) as e:
        _pin().require_pinned(str(exe), str(txt))
    assert 'glob pattern' in str(e.value.code)


def test_cli_the_build_script_runs_exits_2_on_another_ffmpeg(tmp_path):
    exe, digest = _fake(tmp_path)
    r = subprocess.run([sys.executable, '-X', 'utf8', str(HELPER), str(exe)], capture_output=True, text=True,
                       timeout=60)
    assert r.returncode == 2
    assert digest in r.stderr and REAL_PIN in r.stderr and 'refusing to bundle' in r.stderr


def test_cli_uses_shramko_ffmpeg_like_the_spec(tmp_path):
    exe, _ = _fake(tmp_path)
    env = dict(os.environ, SHRAMKO_FFMPEG=str(exe))
    r = subprocess.run([sys.executable, '-X', 'utf8', str(HELPER)], capture_output=True, text=True, env=env,
                       timeout=60)
    assert r.returncode == 2 and str(exe) in r.stderr


def test_spec_stops_before_analysis_on_another_ffmpeg(tmp_path, monkeypatch):
    """Run the spec's own lines up to the ADB folder, as PyInstaller would, with a foreign SHRAMKO_FFMPEG."""
    exe, digest = _fake(tmp_path)
    monkeypatch.setenv('SHRAMKO_FFMPEG', str(exe))
    text = SPEC.read_text(encoding='utf-8')
    head = text[text.index('ROOT = '):text.index('ADB_DIR = ')]
    assert text.index('ADB_DIR = ') < text.index('a = Analysis(')
    scope = {'SPECPATH': str(SPEC.parent), 'os': os, 'importlib': importlib}
    with pytest.raises(SystemExit) as e:
        exec(compile(head, str(SPEC), 'exec'), scope)  # noqa: S102 - our own spec, the lines before Analysis
    assert digest in str(e.value.code) and REAL_PIN in str(e.value.code)


def test_build_script_checks_before_pyinstaller_and_stays_ascii():
    raw = PS1.read_bytes()
    assert all(b < 128 for b in raw), 'build_onefile.ps1 must stay ASCII'
    text = raw.decode('ascii')
    guard = text.index("packaging\\ffmpeg_pin.py')")
    assert guard < text.index('-m PyInstaller')
    assert 'if ($LASTEXITCODE -ne 0) { throw' in text[guard:text.index('-m PyInstaller')]
