# SPDX-License-Identifier: AGPL-3.0-or-later
"""Issue 172: rule R reads `tgd status` as tgd prints it, one JSON object (`"ram": false`), not key=value.

Live G8 of candidate 7b7a30a, 14.12.2026: Analog FPV Permanent from power-on (boot session, permissive, healthy=1),
and every PC-screen start (window and `--cli --pause-analog`) refused B3 "cannot tell its state", because the
key=value regex `ram\\s*[=:]` never matches `"ram": false` (the quote) and read None. No adb, no goggles."""
import json

import pytest

import tg_coexist as tc
from test_tg_coexist_detect import Shell, base, run, zero_writes

# `tgd status` of the analog package's Permanent on firmware 01.00.1600, as the goggles printed it on 13.12.2026
# (trimmed; the analog repo's release/tests/test_analog_cli_v053.py OUR_TGD).
OUR_TGD = {
    'ok': True, 'installed': True, 'version': '0.3.0-dev-f5042f0', 'dir': 'v0.3.0-dev-f5042f0-676981d8',
    'mods': [{'id': i, 'version': '1', 'kind': 'core'} for i in
             ('core.display', 'core.hub', 'core.link', 'core.menu', 'core.settings')] +
    [{'id': 'analog', 'version': '0.3.2', 'kind': 'mod'}],
    'ram': False, 'armed': True, 'disabled': False, 'attempts': 0, 'attempts_max': 2,
    'usb': {'enabled': False, 'active': False}, 'build': {'current': 'B', 'installed': 'B'},
    'session': {'running': True, 'info': 'mode=boot tgd=2351 ui=2404 started=1 healthy=1 dir=v0.3.0-dev-f5042f0-676981d8',
                'health': 'ok'}, 'stock_ui': 'stopped'}


def printed(ram=False, compact=False, **over):
    """OUR_TGD as tgd may print it: `"ram": false` (json.dumps) or `"ram":false` (no spaces), one line."""
    d = dict(OUR_TGD, ram=ram, **over)
    return json.dumps(d, separators=(',', ':') if compact else None) + '\n'


@pytest.fixture(autouse=True)
def _fresh_rule_r():
    tc.new_run()
    yield
    tc.new_run()


def ram_of(answer):
    st = tc.parse_tg_state(base())
    sh = Shell(answer)
    return tc.tg_status_ram(sh, st)


def test_fixture_is_the_printed_form():
    assert '"ram": false' in printed() and '"ram":false' in printed(compact=True)


@pytest.mark.parametrize('compact', [False, True], ids=['spaced', 'compact'])
@pytest.mark.parametrize('ram', [False, True])
def test_real_json_ram(ram, compact):
    assert ram_of(printed(ram, compact)) is ram


@pytest.mark.parametrize('answer, want', [
    ('tgd: note: something on stderr\n' + printed(compact=True), False),     # a stderr line before the object
    (printed(True) + 'tgd: done\n', True),                                   # and after it
    (json.dumps(OUR_TGD, indent=1) + '\n', False),                           # pretty-printed over many lines
], ids=['stderr_before', 'stderr_after', 'multiline'])
def test_real_json_with_noise(answer, want):
    assert ram_of(answer) is want


@pytest.mark.parametrize('answer', [
    '',
    'Segmentation fault\n',
    '/vendor/tinkerglass/current/bin/tgd: not found\n',
    '{"ok":true,"installed":true}\n',                                       # no field
    '{"ok":true,"ram":"false"}\n',                                          # not a bool
    '{"ok":true,"ram":0}\n',
    '{"ok":true,"ram":null}\n',
    '{"ok":false,"error":"busy","ram":false}\n',                            # tgd said it failed
    '{"ok":true,"session":{"ram":false}}\n',                                # only a nested ram
    printed()[:-20],                                                        # cut answer
    '["ram", false]\n',
    '{"ok":true,"ram":false',                                               # no closing brace
], ids=['empty', 'segv', 'not_found', 'no_field', 'string', 'int', 'null', 'ok_false', 'nested', 'cut', 'list',
        'unclosed'])
def test_doubt_is_none(answer):
    assert ram_of(answer) is None


@pytest.mark.parametrize('answer, want', [('ram=false\n', False), ('ram=true pid=500', True), ('ram: no\n', False)])
def test_key_value_fallback(answer, want):
    assert ram_of(answer) is want


@pytest.mark.parametrize('compact', [False, True], ids=['spaced', 'compact'])
def test_boot_session_real_answer_reaches_c(compact):
    """The live 14.12.2026 state: Permanent boot session, permissive, armed, healthy=1, analog off -> C, not B3."""
    d, sh, st = run(base(), status=printed(compact=compact))
    assert st['session']['mode'] == 'boot' and st['sel'] == 'permissive' and st['armed'] and not st['disabled']
    assert d == 'C' and zero_writes(sh)
    assert sum('tgd status' in c for c in sh.calls) == 1


def test_boot_session_real_ram_true_is_b7():
    d, sh, _ = run(base(), status=printed(True))
    assert d == 'B7' and zero_writes(sh)


def test_rule_r_asks_once_with_real_answer():
    st = tc.parse_tg_state(base())
    sh = Shell(printed(compact=True))
    assert tc.tg_status_ram(sh, st) is False and tc.tg_status_ram(sh, st) is False
    assert sh.calls == [tc.TGD_STATUS]
