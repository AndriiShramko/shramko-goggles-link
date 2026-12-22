"""172-keep-screen task 1: no dead end after a failed restore (owner 14.12.2026, 1.7.1 on Goggles 3: End ended
`not_restored`, the panel then said "Press Check my goggles first." with no Check button, and kept saying it after a
restart).

1a  Try the restore again with no ok read (a new window, another row chosen, a `changed` refusal) runs the Check first
    on the chosen row, then the restore; a Check whose read clears the fact (1b) ends it with nothing run.
1b  A stock Check (known bus key, not installed, stock_now, nothing in memory) also clears not_restored.
1c  A text that tells the person to press Check my goggles always comes with a Check button: the rows (en.json
    analog.row.*) and the answer codes (analog.code.*, as shell.html picks them).
No goggles, no adb, no network: the stage-5 World of tests/test_analog_read.py.
"""
import json
import re
from pathlib import Path

import pytest

import test_analog_read as trd
import test_analog_runner as tr
from analog import panel as an

HERE = Path(__file__).resolve().parent
UI = HERE.parent / 'gui' / 'ui'
EN = json.loads((UI / 'i18n' / 'en.json').read_text(encoding='utf-8'))
A2 = json.loads((HERE / 'fixtures' / 'analog' / 'a2_rows.json').read_text(encoding='utf-8'))['cases']
ASKS = re.compile(r'Check my goggles|press Check')

STILL_UP = tr.final('status', 'temporary_until_power_off', stock_now=False, needs_power_cycle=True)
STOCK = tr.final('status', 'not_installed', stock_now=True, needs_power_cycle=False)
RESTORED = tr.final('end', 'not_installed', stock_now=True, needs_power_cycle=False)


def _not_restored(tmp_path):
    """A Try whose End did not restore (the owner's 1.7.1 run), then the program restarted: no read in memory."""
    w = trd.World(tmp_path, script={'end': {'final': tr.final('end', 'temporary_until_power_off')}})
    w.api.check()
    assert w.api.start(consent=True)['ok']
    w.wait_state('running')
    w.api.stop()
    w.wait_state('not_restored')
    return w


def _visible(row):
    return [row['primary']] + list(row['actions'])


def test_after_a_restart_try_the_restore_again_checks_first_then_restores(tmp_path):
    _not_restored(tmp_path)
    again = trd.World(tmp_path, script={'status': {'final': STILL_UP}, 'end': {'final': RESTORED, 'polls': 40}})
    again.api.open()
    assert again.api.status()['row']['row'] == 'not_restored' and again.api._read is None
    r = again.api.retry_restore()
    assert r['ok'], r                                   # 1.7.1: fail('not_checked'), and no Check button
    assert again.fp.verbs[0] == 'status'                # the Check's read came first
    again.fp.script['status'] = {'final': STOCK}        # the End's own read-back: stock
    again.wait_state('restored')
    assert 'end' in again.fp.verbs
    assert again.api._saved['not_restored'] is False and again.api.status()['row']['row'] != 'not_restored'


def test_try_the_restore_again_ends_with_nothing_run_when_the_check_reads_stock(tmp_path):
    _not_restored(tmp_path)
    again = trd.World(tmp_path, script={'status': {'final': STOCK}})
    again.api.open()
    r = again.api.retry_restore()
    assert r['ok'], r
    assert again.fp.verbs == ['status']                 # the Check only: nothing more to restore
    assert again.api._saved['not_restored'] is False and again.api._saved['restore_verb'] is None
    assert again.api.status()['row']['row'] != 'not_restored'


def test_try_the_restore_again_answers_the_checks_own_refusal(tmp_path):
    _not_restored(tmp_path)
    again = trd.World(tmp_path, script={'status': {'final': STILL_UP}})
    again.api.open()
    again.assistant.append((4242, 'DJI Assistant 2.exe'))      # the Check is refused: never not_checked
    r = again.api.retry_restore()
    assert not r['ok'] and r['code'] == 'dji_assistant', r
    assert 'end' not in again.fp.verbs and again.api._saved['not_restored'] is True
    assert 'check' in _visible(r['row'])


def test_a_stock_check_clears_not_restored_and_a_check_with_analog_in_memory_does_not(tmp_path):
    w = trd.World(tmp_path, script={'status': {'final': STILL_UP}})
    w.api._save(not_restored=True, restore_verb='end', **{an.RESTORE_ON: an.bus_key('Goggles3-753XN9N702FSPF')})
    w.api.check()
    assert w.api._saved['not_restored'] is True         # Temporary still up: the restore is still needed
    w.fp.script['status'] = {'final': tr.final('status', 'not_installed', stock_now=True, needs_power_cycle=True)}
    w.api.check()
    assert w.api._saved['not_restored'] is True         # files gone, but something may still run from this power-on
    w.fp.script['status'] = {'final': STOCK}
    w.api.check()
    assert w.api._saved['not_restored'] is False and w.api._saved['restore_verb'] is None
    assert w.api.status()['row']['row'] != 'not_restored'


def test_a_stock_check_without_a_bus_name_clears_nothing(tmp_path):
    nodes = [trd.node('USB\\VID_2CA3&PID_0020\\G3A', '')]            # no unit serial: the unknown key
    w = trd.World(tmp_path, nodes=nodes, script={'status': {'final': STOCK}})
    w.api._save(not_restored=True, restore_verb='end')
    w.api.check()
    assert w.api._saved['not_restored'] is True


# -- 1c: Check visible wherever a text asks for it --------------------------------------------------------------------------
def test_the_not_restored_row_shows_check_and_keeps_try_the_restore_again_primary():
    row = an.choose_row({'usb': 'goggles3', 'channel_present': True, 'not_restored': True})
    assert row['row'] == 'not_restored' and row['primary'] == 'retry_restore'
    assert 'check' in row['actions'] and 'report' in row['actions']


@pytest.mark.parametrize('case', A2, ids=[c['name'] for c in A2])
def test_every_row_whose_text_asks_for_check_shows_check(case):
    row = an.choose_row(case['facts'])
    assert row['row'] == case['row'] and row['primary'] == case['primary']      # the A2 table stays as it was
    texts = [v for k, v in EN.items() if k in ('analog.row.' + row['row'], 'analog.row.' + row['row'] + '_nosize')]
    if any(ASKS.search(t) for t in texts) or row['row'] == 'not_restored':
        assert 'check' in _visible(row), (row['row'], texts)


def test_the_check_lists_match_the_english_texts():
    rows = {k[len('analog.row.'):].replace('_nosize', '') for k, v in EN.items()
            if k.startswith('analog.row.') and ASKS.search(v)}
    assert rows | {'not_restored'} == set(an.CHECK_ROWS)
    no_check = {k[len('analog.code.'):] for k, v in EN.items() if k.startswith('analog.code.') and not ASKS.search(v)}
    assert no_check == set(an.NO_CHECK_CODES)
    assert ASKS.search(EN['analog.code.other']) and ASKS.search(EN['analog.code.usb'])   # the page's fallbacks ask
    shell = (UI / 'shell.html').read_text(encoding='utf-8')
    says = re.search(r"const ANA_ROW_SAYS = \[([^\]]*)\]", shell).group(1)
    assert set(re.findall(r"'([a-z_0-9]+)'", says)) == set(an.ROW_SAYS_CODES)


@pytest.mark.parametrize('code', ['status:no_device', 'package:sha', 'changed', 'cancelled', 'not_read:timeout',
                                  'tampered', 'cli_busy', 'usb_none', 'nothing_runs', 'not_checked'])
def test_an_answer_code_that_asks_for_check_brings_the_check_button(code):
    ready = next(c for c in A2 if c['row'] == 'ready')['facts']
    row = an.choose_row(dict(ready, codes=[code]))
    assert row['row'] == 'ready' and 'check' in _visible(row), code
    assert 'check' not in _visible(an.choose_row(dict(ready, codes=['busy', 'consent'])))


def test_a_refusal_for_lack_of_a_read_comes_with_a_row_that_shows_check(tmp_path):
    w = trd.World(tmp_path, script={'status': {'final': tr.final('status', 'on_at_power_on')}})
    w.api.check()
    assert w.api._read.get('ok') and 'check' not in _visible(w.api.status()['row'])
    w.api._read = None                                   # dropped (another row chosen, a `changed` refusal)
    r = w.api.remove()
    assert not r['ok'] and r['code'] == 'not_checked'
    assert 'check' in _visible(r['row'])
