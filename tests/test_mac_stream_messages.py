"""Failure dialogs explain recovery and never include raw Python or encoder output."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'mac'))
from stream_messages import failure_message  # noqa: E402


def test_frame_limit_dialog_for_the_reported_traceback():
    title, message = failure_message([
        'Traceback (most recent call last):',
        'File "/Users/judge/project/bridge_goggles2.py", line 172, in stream_link',
        "raise eyepiece_pc.StreamError('Encoded frames exceed the Virtual Flight size limit. '",
        'eyepiece_pc.StreamError: Encoded frames exceed the Virtual Flight size limit. Try --mbit=12.'
    ], 1)
    assert title == 'Video could not start'
    assert 'automatic adjustment' in message and 'test pattern' in message and 'Virtual Flight' in message
    for internal in ('Traceback', 'Users/judge', 'StreamError', '--mbit', '172'):
        assert internal not in title + message


def test_unknown_failure_is_readable_without_exposing_diagnostics():
    title, message = failure_message(['Traceback', '/private/file.py', 'SecretInternalError: x'], 1)
    assert title == 'Streaming stopped' and 'Open log' in message
    assert 'file.py' not in message and 'SecretInternalError' not in message


def test_capture_permission_and_closed_window_have_specific_actions():
    assert failure_message(['Screen Recording denied'], 1)[0] == 'Allow screen recording'
    assert failure_message(['Window not found (closed or minimised)'], 1)[0] == 'Choose another window'
