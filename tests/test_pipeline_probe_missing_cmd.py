"""scripts/pipeline_probe.py with a command that cannot be started: one clear line, non-zero exit, no traceback."""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROBE = os.path.join(ROOT, 'scripts', 'pipeline_probe.py')


def run_probe(tmp_path, *command):
    out = tmp_path / 'probe.txt'
    r = subprocess.run([sys.executable, '-X', 'utf8', PROBE, '--seconds', '1', '--out', str(out), '--', *command],
                       capture_output=True, text=True, encoding='utf-8', timeout=60)
    return r, out


def test_missing_program_is_one_clear_line(tmp_path):
    r, out = run_probe(tmp_path, 'no-such-ffmpeg-486', '-i', 'x')
    assert r.returncode == 2
    assert r.stderr.splitlines() == ['command not found: no-such-ffmpeg-486']
    assert r.stdout == ''
    assert not out.exists()


def test_file_that_is_not_a_program_is_one_clear_line(tmp_path):
    path = tmp_path / 'notes.txt'
    path.write_text('not a program')
    r, _ = run_probe(tmp_path, str(path))
    assert r.returncode == 2
    assert len(r.stderr.splitlines()) == 1
    assert r.stderr.startswith('cannot start %s: ' % path)
