"""172-c item 4: rule R's `tgd status` parser (orchestrator/tg_coexist.py status_ram, ef25559) against REAL answers.

The fixtures are the `tgd` objects of live G8 runs (1.7.1 run 1214b, 14.12.2026, tgd 0.3.0-dev-f5042f0 on a Goggles 3),
copied from the analog CLI v0.5.2 run.log files where the CLI printed tgd's status answer inside its own JSON (see
`_source` in each file). They are not the raw adb stdout of `tgd status` itself: whether tgd prints that object on one
line or pretty, with or without other lines, is not captured anywhere, so each form is tried here. The live check of
the raw answer stays with the lead (G8).
"""
import json
from pathlib import Path

import pytest

import tg_coexist as tc

FIX = Path(__file__).resolve().parent / 'fixtures' / 'tgd'


def _answer(name):
    return json.loads((FIX / name).read_text(encoding='utf-8'))['answer']


def _forms(obj):
    one = json.dumps(obj)
    pretty = json.dumps(obj, indent=1)
    return {
        'one_line': one,
        'one_line_crlf': one + '\r\n',
        'pretty': pretty + '\n',
        'noise_before': 'WARNING: linker: /system/bin/tgd: unused DT entry\n' + one + '\n',
        'noise_after': pretty + '\ntgd: done\n',
    }


@pytest.mark.parametrize('name, ram', [('status_live_ram_false.json', False), ('status_live_ram_true.json', True)])
@pytest.mark.parametrize('form', ['one_line', 'one_line_crlf', 'pretty', 'noise_before', 'noise_after'])
def test_the_live_tgd_answers_give_their_own_ram(name, ram, form):
    obj = _answer(name)
    assert obj['ram'] is ram and obj['ok'] is True       # the capture itself
    assert tc.status_ram(_forms(obj)[form]) is ram, form


def test_the_live_answer_says_ram_at_the_top_level_beside_nested_objects():
    obj = _answer('status_live_ram_false.json')
    nested = [k for k, v in obj.items() if isinstance(v, dict)]
    assert 'ram' in obj and nested                        # session, usb, build, battery are objects beside it
    assert all('ram' not in obj[k] for k in nested)       # no nested `ram` that could be read instead


def test_a_live_answer_with_ok_false_or_ram_not_a_bool_is_doubt():
    obj = dict(_answer('status_live_ram_false.json'))
    assert tc.status_ram(json.dumps(dict(obj, ok=False))) is None
    assert tc.status_ram(json.dumps(dict(obj, ram='false'))) is None
    assert tc.status_ram(json.dumps(obj)[:-40]) is None   # a cut answer
