"""Issue #453: the Diagnostics Copy button must not empty the clipboard.

The real script of gui/ui/screens/diagnostics.html runs in Node (tests/diagnostics_copy.js: a small fake page, fake ggl
and api; the Clipboard writes are recorded, never touched for real). Each scenario prints snapshots of the Copy button,
the diagnostic text and the label. Skipped without Node.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
PAGE = HERE.parent / 'gui' / 'ui' / 'screens' / 'diagnostics.html'
NODE = shutil.which('node')
SENTINEL = 'clipboard before Copy'
TEXT = 'Windows: 11 Pro\nProcessor: test CPU\n  indented\tline\n'

pytestmark = pytest.mark.skipif(not NODE, reason='node is not installed')


def play(*steps):
    plan = {'sentinel': SENTINEL, 'steps': list(steps)}
    r = subprocess.run([NODE, str(HERE / 'diagnostics_copy.js'), str(PAGE), json.dumps(plan)],
                       capture_output=True, text=True, encoding='utf-8', timeout=60)
    assert r.returncode == 0, r.stderr[-2000:]
    return {s['name']: s for s in json.loads(r.stdout)['snapshots']}


def test_copy_is_disabled_before_any_diagnostic_text_is_loaded():
    s = play({'snap': 'initial'})['initial']
    assert s['disabled'] is True, 'Copy must start disabled'
    assert s['reads'] == 0
    assert s['writes'] == [] and s['clipboard'] == SENTINEL


def test_copy_stays_disabled_while_the_read_is_pending_and_no_clipboard_write_happens():
    snaps = play({'screen': 'diag'}, {'snap': 'pending'}, {'clickCopy': True}, {'snap': 'after'})
    pending, after = snaps['pending'], snaps['after']
    assert pending['reads'] == 1 and pending['pendingReads'] == 1
    assert pending['disabled'] is True, 'Copy must stay disabled while the read is pending'
    assert after['disabled'] is True
    assert after['writes'] == []
    assert after['clipboard'] == SENTINEL


def test_a_valid_read_enables_copy_and_copies_the_exact_text_once():
    snaps = play({'screen': 'diag'}, {'resolve': {'ok': True, 'text': TEXT}}, {'snap': 'loaded'},
                 {'clickCopy': True}, {'snap': 'copied'})
    assert snaps['loaded']['disabled'] is False, 'Copy must be enabled when diagnostic text is available'
    assert snaps['loaded']['text'] == TEXT
    assert snaps['copied']['writes'] == [TEXT]
    assert snaps['copied']['clipboard'] == TEXT
    assert snaps['copied']['label'] == 'diagnostics.copied'


def test_an_empty_read_keeps_copy_disabled_with_no_write_or_success_label():
    snaps = play({'screen': 'diag'}, {'resolve': {'ok': True, 'text': ''}}, {'snap': 'loaded'},
                 {'clickCopy': True}, {'fireCopy': True}, {'snap': 'after'})
    assert snaps['loaded']['disabled'] is True, 'empty text must keep Copy disabled'
    assert snaps['after']['writes'] == []
    assert snaps['after']['clipboard'] == SENTINEL
    assert snaps['after']['label'] != 'diagnostics.copied'


def test_a_failed_read_keeps_copy_disabled_and_preserves_the_clipboard():
    snaps = play({'screen': 'diag'}, {'resolve': {'ok': False, 'error': {'text': 'Could not read: boom'}}},
                 {'snap': 'failed'}, {'clickCopy': True}, {'fireCopy': True}, {'snap': 'after'})
    assert snaps['failed']['note'] == 'Could not read: boom'
    assert snaps['failed']['disabled'] is True, 'a failed read must keep Copy disabled'
    assert snaps['after']['writes'] == []
    assert snaps['after']['clipboard'] == SENTINEL
    assert snaps['after']['label'] != 'diagnostics.copied'


def test_a_rejected_read_keeps_copy_disabled_with_no_clipboard_write():
    snaps = play({'screen': 'diag'}, {'reject': 'read failed'}, {'snap': 'failed'},
                 {'clickCopy': True}, {'fireCopy': True}, {'snap': 'after'})
    assert snaps['failed']['disabled'] is True, 'a rejected read must keep Copy disabled'
    assert snaps['after']['writes'] == []
    assert snaps['after']['clipboard'] == SENTINEL
    assert snaps['after']['label'] != 'diagnostics.copied'


def test_whitespace_only_text_is_unavailable_for_copy():
    snaps = play({'screen': 'diag'}, {'resolve': {'ok': True, 'text': '  \n\t '}}, {'snap': 'loaded'},
                 {'clickCopy': True}, {'fireCopy': True}, {'snap': 'after'})
    assert snaps['loaded']['disabled'] is True, 'visually blank text must keep Copy disabled'
    assert snaps['after']['writes'] == []
    assert snaps['after']['clipboard'] == SENTINEL
    assert snaps['after']['label'] != 'diagnostics.copied'


def test_a_later_empty_read_disables_copy_again():
    snaps = play({'screen': 'diag'}, {'resolve': {'ok': True, 'text': TEXT}}, {'snap': 'first'},
                 {'refresh': True}, {'resolve': {'ok': True, 'text': ''}}, {'snap': 'second'},
                 {'clickCopy': True}, {'fireCopy': True}, {'snap': 'after'})
    assert snaps['first']['disabled'] is False
    assert snaps['second']['disabled'] is True, 'an empty report must disable Copy again'
    assert snaps['after']['writes'] == [], 'an empty report must not be copied'
    assert snaps['after']['clipboard'] == SENTINEL
    assert snaps['after']['label'] != 'diagnostics.copied'


def test_an_outstanding_copy_does_not_reenable_copy_after_an_empty_read():
    snaps = play({'screen': 'diag'}, {'resolve': {'ok': True, 'text': TEXT}},
                 {'holdClipboard': True}, {'clickCopy': True},
                 {'refresh': True}, {'resolve': {'ok': True, 'text': ''}}, {'snap': 'empty'},
                 {'resolveClipboard': True}, {'snap': 'settled'})
    assert snaps['empty']['disabled'] is True, 'Copy must be disabled when the empty report arrives'
    assert snaps['settled']['disabled'] is True, 'a finishing copy must not re-enable Copy with no text'
    assert snaps['settled']['writes'] == [TEXT]
    assert snaps['settled']['clipboard'] == TEXT
