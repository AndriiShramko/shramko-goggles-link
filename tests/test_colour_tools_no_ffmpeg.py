"""tools/colour-tests without FFmpeg: one line that names FFmpeg, not a Python traceback (#468).

Both tools run as a person runs them, with --ffmpeg set to a name that does not exist. No FFmpeg is needed here.
"""
import subprocess
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent.parent / 'tools' / 'colour-tests'
MISSING = 'no-such-ffmpeg-468'


@pytest.mark.parametrize('tool', ['check_scale.py', 'make_film.py'])
def test_missing_ffmpeg_is_one_clear_line(tool, tmp_path):
    if tool == 'check_scale.py':
        target = tmp_path / 'stream.h264'
        target.write_bytes(b'\x00\x00\x00\x01')       # the tool reads the first bytes before it starts FFmpeg
    else:
        target = tmp_path / 'film'
    r = subprocess.run([sys.executable, '-X', 'utf8', str(TOOLS / tool), str(target), '--ffmpeg', MISSING],
                       capture_output=True, encoding='utf-8', timeout=60)
    assert r.returncode != 0
    assert 'Traceback' not in r.stderr
    lines = (r.stdout + r.stderr).splitlines()
    assert len(lines) == 1, lines
    assert 'FFmpeg was not found' in lines[0]
    assert MISSING in lines[0]
    assert '--ffmpeg PATH' in lines[0]
