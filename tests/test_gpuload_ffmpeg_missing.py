import sys
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def test_ffmpeg_missing_shows_message():
    # Run gpuload.py with a non-existent ffmpeg path
    cmd = [sys.executable, str(ROOT / 'scripts' / 'gpuload.py'), '1', '--ffmpeg', 'non-existent-ffmpeg-path-123']
    result = subprocess.run(cmd, capture_output=True, text=True)
    
    assert result.returncode != 0
    assert 'FFmpeg' in result.stdout
    assert 'not found' in result.stdout.lower()
    assert 'Traceback' not in result.stderr
