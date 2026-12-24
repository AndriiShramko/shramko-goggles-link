"""pose_judge --horizons: a bad value is a short argparse error, not a traceback (issue #484)."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'tools' / 'latprobe' / 'pose_judge.py'


def run_pose_judge(*args):
    return subprocess.run(
        [sys.executable, '-X', 'utf8', str(SCRIPT), '--synthetic', '--seconds', '1', *args],
        cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace',
        timeout=60, check=False)


@pytest.mark.parametrize('bad', ['20,', '', '20,ms', '0', '-5', ' ', '20,0', '20,,40', '20.5'])
def test_bad_horizons_exits_cleanly_without_traceback(bad):
    result = run_pose_judge('--horizons', bad)
    assert result.returncode != 0
    assert 'Traceback' not in result.stdout + result.stderr
    assert '--horizons' in result.stderr


def test_valid_horizons_still_work():
    result = run_pose_judge('--horizons', '20,40')
    assert result.returncode == 0, result.stderr
    assert 'Traceback' not in result.stdout + result.stderr
    assert '| 20 |' in result.stdout
    assert '| 40 |' in result.stdout


def test_whitespace_around_horizons_is_accepted():
    result = run_pose_judge('--horizons', ' 20 , 40 ')
    assert result.returncode == 0, result.stderr
    assert 'Traceback' not in result.stdout + result.stderr
    assert '| 20 |' in result.stdout
    assert '| 40 |' in result.stdout
