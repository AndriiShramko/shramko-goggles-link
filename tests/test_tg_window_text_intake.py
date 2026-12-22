"""Intake #155 (laptop check L36-2 item 5): the window shows the tinkerglass refusal in window words, whole."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'orchestrator'))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import tinkerglass_mode  # noqa: E402
from gui import texts  # noqa: E402


def test_window_keeps_the_reason_not_only_nothing_was_sent():
    shown = texts.window_text(tinkerglass_mode.WINDOW_TEXT)
    assert 'console version' in shown and 'tinkerglass' in shown
    assert 'Nothing was sent to the goggles.' in shown
    assert '--' not in shown
