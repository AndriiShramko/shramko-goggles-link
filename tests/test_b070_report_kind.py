"""B-070, review of 595c72f0 #3: after "Ask for analog" a later error report must go out as a Problem, not as "Idea:".

The real script of gui/ui/screens/report.html runs in Node (tests/b070_report_kind.js: a small fake page, fake ggl and
api); each Send records the note and the trigger of the last build. Skipped without Node.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
PAGE = HERE.parent / 'gui' / 'ui' / 'screens' / 'report.html'
NODE = shutil.which('node')
ASK = {'screen': 'Analog FPV', 'request': 'Please add analog on DJI Goggles N3.'}
ERROR = {'screen': 'Home', 'error': 'The goggles did not answer.'}

pytestmark = pytest.mark.skipif(not NODE, reason='node is not installed')


def play(*steps):
    r = subprocess.run([NODE, str(HERE / 'b070_report_kind.js'), str(PAGE), json.dumps(list(steps))],
                       capture_output=True, text=True, encoding='utf-8', timeout=60)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout)


def test_ask_for_analog_goes_as_an_idea_with_a_request_and_trigger_user():
    (sent,) = play({'open': ASK}, {'send': True})
    assert sent['note'] == 'Idea: On the Analog FPV screen. Request: ' + ASK['request']
    assert sent['trigger'] == 'user' and sent['radios'] == ['Idea']


def test_a_later_error_after_ask_for_analog_is_a_problem():
    first, second = play({'open': ASK}, {'send': True}, {'open': ERROR}, {'send': True})
    assert first['note'].startswith('Idea: ')
    assert second['note'] == 'Problem: On the Home screen. Last error: ' + ERROR['error']
    assert second['trigger'] == 'error' and second['radios'] == ['Problem']


def test_a_plain_open_after_ask_for_analog_takes_the_idea_back():
    _, second = play({'open': ASK}, {'send': True}, {'open': {'screen': 'Home'}}, {'send': True})
    assert second['note'].startswith('Problem: On the Home screen.') and second['trigger'] == 'user'


def test_an_idea_the_person_clicked_stays_on_a_plain_open_but_not_on_an_error():
    a, b = play({'click': 'Idea'}, {'open': {'screen': 'Home'}}, {'send': True}, {'open': ERROR}, {'send': True})
    assert a['note'].startswith('Idea: On the Home screen.') and a['radios'] == ['Idea']
    assert b['note'].startswith('Problem: ') and b['trigger'] == 'error'


# G8 1.8.4 N1: the real request of Ask for analog ends with "run_log: " (no analog run yet): a trailing space
ASK_EMPTY_LAST = {'screen': 'Analog FPV', 'request': 'Analog FPV: please look at analog on the Integra. states: run_log: '}


def test_an_error_after_a_request_with_an_empty_last_field_replaces_the_request():
    (sent,) = play({'open': ASK_EMPTY_LAST}, {'open': ERROR}, {'send': True})
    assert sent['note'] == 'Problem: On the Home screen. Last error: ' + ERROR['error']
    assert 'Request:' not in sent['note'] and sent['trigger'] == 'error'


def test_the_persons_words_after_such_a_request_stay_after_an_error():
    (sent,) = play({'open': ASK_EMPTY_LAST}, {'append': 'It froze at 40 s.'}, {'open': ERROR}, {'send': True})
    assert sent['note'] == 'Problem: On the Home screen. Last error: ' + ERROR['error'] + ' It froze at 40 s.'
