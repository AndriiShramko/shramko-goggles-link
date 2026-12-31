import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "gpuload.py"
MISSING = "ffmpeg-definitely-missing-for-test-485"


def test_missing_ffmpeg_gives_clear_error_not_traceback():
    r = subprocess.run(
        [sys.executable, str(SCRIPT), "1", "--ffmpeg", MISSING],
        capture_output=True,
        text=True,
        timeout=30,
    )
    out = (r.stdout or "") + "\n" + (r.stderr or "")
    assert r.returncode != 0
    assert "ffmpeg" in out.lower()
    assert MISSING in out
    assert "traceback" not in out.lower()


def test_a_file_that_cannot_start_gives_clear_error_not_traceback(tmp_path):
    broken = tmp_path / "ffmpeg.exe"
    broken.write_text("this is not a program", encoding="utf-8")
    r = subprocess.run(
        [sys.executable, str(SCRIPT), "1", "--ffmpeg", str(broken)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert r.returncode == 1
    assert "Could not start FFmpeg" in r.stderr and str(broken) in r.stderr
    assert "traceback" not in r.stderr.lower()
    assert r.stdout == ""       # the table goes to stdout, a message must not land in it
