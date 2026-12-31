"""u166-adbmsg: reports A-20261208-0001/0003 (1.6.5 run from source, no adb): the run log ended with the adb lookup and
the run exited as `error` with no `Problem:` line. The window's session now writes the console's `Problem: ...` line
for a SystemExit/Fatal text, and the no-adb text says what to do (source run vs. frozen build).
Nothing here starts the program or touches adb: subprocess.run is a stand-in that finds no file."""
import os
import subprocess
import sys
import types


sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deploy_goggles3 as dg  # noqa: E402
from gui import stream  # noqa: E402


def _no_adb(monkeypatch, bundled=None, ok=()):
    monkeypatch.setattr(dg, 'bundled_exe', lambda name: bundled)
    monkeypatch.setattr(dg, 'BUNDLES_ADB', True, raising=False)
    monkeypatch.delenv('SHRAMKO_ADB', raising=False)

    def run(cmd, **kw):
        if cmd[0] in ok:
            return subprocess.CompletedProcess(cmd, 0, b'Android Debug Bridge\n', b'')
        raise FileNotFoundError(2, 'missing')
    monkeypatch.setattr(dg.subprocess, 'run', run)


def _window_run(monkeypatch, finder):
    """LauncherCore.run over a fake launcher whose main() does only the adb lookup; returns (code, text, log lines)."""
    lines = []

    class Fatal(Exception):
        pass

    def main(argv=None, hooks=None):
        finder()
    sl = types.SimpleNamespace(main=main, Fatal=Fatal, log_only=lines.append)
    core = stream.LauncherCore(guard='g', launcher=sl)
    monkeypatch.setattr(stream, 'WindowHooks', lambda *a, **k: object())
    code, text = core.run([], None)
    return code, text, lines


def test_source_run_without_adb_says_platform_tools_and_shramko_adb(monkeypatch):
    _no_adb(monkeypatch, bundled=None)
    code, text, lines = _window_run(monkeypatch, dg.find_adb)
    assert code == 1
    assert 'platform-tools' in text and 'SHRAMKO_ADB' in text and dg.PLATFORM_TOOLS_URL in text and dg._site() in text
    assert '\nProblem: ' + text in lines                     # the log line the report signature needs


def test_frozen_build_with_missing_bundled_adb_says_reinstall(monkeypatch, tmp_path):
    _no_adb(monkeypatch, bundled=str(tmp_path / 'adb.exe'))
    code, text, lines = _window_run(monkeypatch, dg.find_adb)
    assert code == 1
    assert 'reinstall' in text and 'antivirus' in text and dg._site() in text and 'SHRAMKO_ADB' not in text
    assert '\nProblem: ' + text in lines


def test_an_adb_that_answers_gives_no_problem_line(monkeypatch):
    _no_adb(monkeypatch, bundled=None, ok=('made-up-adb',))
    monkeypatch.setenv('SHRAMKO_ADB', 'made-up-adb')          # PATH is not asked under pytest (find_adb)
    code, text, lines = _window_run(monkeypatch, dg.find_adb)
    assert (code, text) == (0, '') and not [x for x in lines if 'Problem:' in x]
