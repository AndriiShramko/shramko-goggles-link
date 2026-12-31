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
