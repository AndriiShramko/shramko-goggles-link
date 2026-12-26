"""scripts/gates.py tells the truth in the CI log (CI fix 17): a failed gate names its failed tests and shows the
tail of its log; a hung gate is ended at its time limit, with its children, and names the test it was running.

The gates are stand-in python commands; no real gate, no USB, no adb, no ffmpeg runs here.
"""
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import gates  # noqa: E402

FAILING = ("print('tests/test_a.py::test_ok PASSED');"
           "print('=== short test summary info ===');"
           "print('FAILED tests/test_a.py::test_broken - AssertionError: no moderngl');"
           "print('1 failed, 1 passed in 0.1s');"
           "raise SystemExit(1)")

# the hung "test" starts a child that would outlive a plain kill of the gate process
HANGING = ("import subprocess,sys,time;"
           "print('tests/test_a.py::test_ok PASSED');"
           "print('tests/test_b.py::test_hangs ', end='', flush=True);"
           "subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)']);"
           "time.sleep(60)")


def _run(monkeypatch, tmp_path, capsys, code, *args):
    monkeypatch.setattr(gates, 'ROOT', tmp_path)
    monkeypatch.setattr(gates, 'gate_commands', lambda base: {'G4': [sys.executable, '-c', code]})
    t0 = time.time()
    rc = gates.main(['--only', 'G4', *args])
    return rc, capsys.readouterr().out, time.time() - t0


def test_failed_gate_names_the_failed_tests_and_the_tail(monkeypatch, tmp_path, capsys):
    rc, out, _ = _run(monkeypatch, tmp_path, capsys, FAILING)
    assert rc == 1
    assert 'G4    FAIL rc=1' in out
    assert '  FAILED tests/test_a.py::test_broken - AssertionError: no moderngl' in out
    assert 'last 4 lines of logs/gates/G4.log' in out and '  | 1 failed, 1 passed in 0.1s' in out
    assert (tmp_path / 'logs' / 'gates' / 'G4.log').read_text(encoding='utf-8').count('FAILED') == 1


def test_passing_gate_stays_one_line(monkeypatch, tmp_path, capsys):
    rc, out, _ = _run(monkeypatch, tmp_path, capsys, "print('3 passed in 0.1s')")
    assert rc == 0
    assert out.splitlines() == [out.splitlines()[0], 'gates: 1 run, 0 failed']
    assert out.startswith('G4    PASS rc=0') and '3 passed' in out


def test_missing_link_is_a_failed_links_check_not_a_crash(monkeypatch, tmp_path, capsys):
    # `--only LINKS` with a missing link ended with UnboundLocalError (no time limit set for the in-process check)
    monkeypatch.setattr(gates, 'ROOT', tmp_path)
    (tmp_path / 'README.md').write_text('[ok](README.md) and [gone](docs/missing.md)\n', encoding='utf-8')
    rc = gates.main(['--only', 'LINKS'])
    out = capsys.readouterr().out
    assert rc == 1
    assert 'LINKS FAIL rc=1' in out and 'README.md: docs/missing.md' in out
    assert 'time limit' not in out and out.rstrip().endswith('gates: 1 run, 1 failed (LINKS)')
    (tmp_path / 'docs').mkdir()
    (tmp_path / 'docs' / 'missing.md').write_text('here\n', encoding='utf-8')
    assert gates.main(['--only', 'LINKS']) == 0 and 'LINKS PASS rc=0' in capsys.readouterr().out


def test_hung_gate_is_ended_and_names_the_hung_test(monkeypatch, tmp_path, capsys):
    rc, out, took = _run(monkeypatch, tmp_path, capsys, HANGING, '--timeout', '3')
    assert rc == 1
    assert took < 30, 'the time limit did not end the gate'
    assert 'G4    FAIL rc=124' in out
    assert 'G4 hit its time limit of 3 s; last test started: tests/test_b.py::test_hangs' in out


def test_each_gate_has_its_own_default_limit_and_timeout_sets_all(monkeypatch, tmp_path, capsys):
    """Train 1.8.1: the whole suite (G4) takes ~56 min on the lead's PC, so G4's default limit is its own (measured
    run plus margin), every other gate keeps 900 s, and an explicit --timeout (CI: 2700) is every gate's limit."""
    seen = {}

    def fake_run_gate(cmd, log, env, timeout):
        seen[cmd[-1]] = timeout
        return 0, 'ok\n', False

    monkeypatch.setattr(gates, 'ROOT', tmp_path)
    monkeypatch.setattr(gates, 'gate_commands', lambda base: {'G1': ['G1'], 'G4': ['G4']})
    monkeypatch.setattr(gates, 'run_gate', fake_run_gate)
    assert gates.main(['--only', 'G1,G4']) == 0
    assert seen == {'G1': 900.0, 'G4': 5400.0}
    assert gates.main(['--only', 'G1,G4', '--timeout', '2700']) == 0
    assert seen == {'G1': 2700.0, 'G4': 2700.0}
    capsys.readouterr()


def test_hung_gate_leaves_no_child(monkeypatch, tmp_path, capsys):
    code = HANGING.replace("subprocess.Popen(", "open(sys.argv[1],'w').write(str(subprocess.Popen(").replace(
        "time.sleep(60)']);", "time.sleep(60)']).pid));")
    pidfile = tmp_path / 'child.pid'
    monkeypatch.setattr(gates, 'ROOT', tmp_path)
    monkeypatch.setattr(gates, 'gate_commands', lambda base: {'G4': [sys.executable, '-c', code, str(pidfile)]})
    assert gates.main(['--only', 'G4', '--timeout', '3']) == 1
    pid = int(pidfile.read_text())
    end = time.time() + 10
    while time.time() < end and _alive(pid):
        time.sleep(0.2)
    assert not _alive(pid), 'the hung gate left its child running'


def _alive(pid):
    if sys.platform == 'win32':
        r = subprocess.run(['tasklist', '/FI', 'PID eq %d' % pid, '/NH'], capture_output=True, text=True,
                           check=False)
        return str(pid) in r.stdout
    import os
    try:
        os.waitpid(pid, os.WNOHANG)   # reap it if it is our zombie (it is not: the gate started it)
    except ChildProcessError:
        pass
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:
        with open('/proc/%d/stat' % pid) as f:
            return f.read().split(')')[-1].split()[0] != 'Z'
    except OSError:
        return True
