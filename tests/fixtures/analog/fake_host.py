"""FAKE program exe for the analog runner tests: does what the hidden `--analog-run` dispatch at the top of
shramko_goggles_link.py does (gui.analog_runner.hidden_main), without the launcher. Never runs adb, never opens USB.

    python -X utf8 fake_host.py --analog-run <package dir> <verb> <CLI options...>
"""
import sys
from pathlib import Path

if sys.argv[1:2] != ['--analog-run']:
    sys.exit(64)
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from gui.analog_runner import hidden_main  # noqa: E402

sys.exit(hidden_main(sys.argv[2:]))
