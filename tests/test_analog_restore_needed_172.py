"""172-keep-screen, lead 38 items 5 and 7 (device safety).

5  Try the restore again runs the saved verb only when the goggles' read shows that restore is still needed: 'end' on
   a running Temporary or our leftovers, 'remove' on an installed / firmware-changed state or our leftovers, 'boot-off'
   on 'on_at_power_on'. Otherwise the not_restored fact ends (Keep and power-cycle facts stay) and nothing is run;
   never `end` on goggles that only have Keep. A read older than the not_restored fact is checked again first.
7  Stop in a new window while a Try that another program run left up runs on the goggles (live 1.7.1: "Analog is not
   running now"): the panel's read shows our Try -> `end` through the write-verb path; an old read -> Check first; a
   read without a Try -> nothing_runs, with Check on screen.
No goggles, no adb, no network: the stage-5 World of tests/test_analog_read.py.
"""
import time

import pytest

import test_analog_read as trd
import test_analog_runner as tr
from analog import panel as an

OURS = 'gl-20261214-1'
STATES = {   # name -> the status read-back of the goggles (needs_power_cycle true: never a stock read that clears facts)
    'temporary': dict(state='temporary_until_power_off', label=OURS),
    'leftovers_ours': dict(state='leftovers', label=OURS),
    'leftovers_foreign': dict(state='leftovers', label='gl-20261214-224601-e1e551', ours=False),  # F1: status run's own label
    'on_at_power_on': dict(state='on_at_power_on'),
    'keep_only': dict(state='installed_not_at_power_on'),
    'turned_off': dict(state='turned_off'),
    'paused': dict(state='paused_after_failed_starts'),
    'firmware_changed': dict(state='firmware_changed'),
    'not_installed': dict(state='not_installed', stock_now=True),
}
NEEDED = {
    'end': {'temporary', 'leftovers_ours'},
    'remove': {'leftovers_ours', 'on_at_power_on', 'keep_only', 'turned_off', 'paused', 'firmware_changed'},
    'boot-off': {'on_at_power_on'},
}
CASES = [(verb, name) for verb in NEEDED for name in STATES]


def _status(name):
    kw = dict(STATES[name])
    return tr.final('status', kw.pop('state'), needs_power_cycle=True, **kw)


def _settle(w):
    t0 = time.monotonic()
    while (w.runner.busy() or w.api.status()['state'] in an.BUSY_STATES) and time.monotonic() - t0 < 10:
        time.sleep(0.01)


@pytest.mark.parametrize('verb, name', CASES)
def test_the_rule_for_each_restore_verb_and_state(verb, name):
    read = dict(STATES[name], ok=True, ours=STATES[name].get('label') == OURS)
    assert an.restore_needed(verb, read) is (name in NEEDED[verb])


@pytest.mark.parametrize('verb, name', CASES)
def test_after_a_restart_the_saved_verb_runs_only_when_the_read_needs_it(tmp_path, verb, name):
    w0 = trd.World(tmp_path)
    # 172-c B1: the fact carries the key of the goggles it belongs to (here the World's own Goggles 3)
    w0.api._save(not_restored=True, restore_verb=verb, **{an.POWER_CYCLE_FACTS: ['x' * 64],
                                                          an.RESTORE_ON: an.bus_key('Goggles3-753XN9N702FSPF')})
    w = trd.World(tmp_path, script={'status': {'final': _status(name)}})      # a new window: no read in memory
    w.api.open()
    r = w.api.retry_restore()
    _settle(w)
    assert r['ok'], r
    if name in NEEDED[verb]:
        assert w.fp.verbs[0] == 'status' and verb in w.fp.verbs, w.fp.verbs
    else:
        assert w.fp.verbs == ['status'], w.fp.verbs                # the Check only: nothing written
        assert w.api._saved['not_restored'] is False and w.api._saved['restore_verb'] is None
        assert w.api._saved[an.POWER_CYCLE_FACTS] == ['x' * 64]    # the other facts stay as they were
        assert w.api.status()['row']['row'] != 'not_restored'


def test_end_is_never_sent_to_goggles_that_only_have_keep(tmp_path):
    w0 = trd.World(tmp_path)
    w0.api._save(not_restored=True, restore_verb='end')
    w = trd.World(tmp_path, script={'status': {'final': _status('keep_only')}})
    w.api.open()
    assert w.api.retry_restore()['ok']
    _settle(w)
    assert 'end' not in w.fp.verbs
    assert w.api.status()['row']['row'] == 'installed'      # the normal row for what is on the goggles
    assert w.api.pc_screen_gate() == 'keep'                 # the Keep fact the Check read stays


def test_a_read_older_than_the_not_restored_fact_is_checked_again_first(tmp_path):
    w = trd.World(tmp_path, script={'end': {'final': tr.final('end', 'temporary_until_power_off')}})
    w.api.check()
    assert w.api.start(consent=True)['ok']
    w.wait_state('running')
    w.api.stop()
    w.wait_state('not_restored')
    assert w.api._read.get('ok')                            # the read in memory is from before the failed End
    n = len(w.fp.verbs)
    w.fp.script['status'] = {'final': _status('keep_only')}  # meanwhile: switched off and on, the Try is gone
    assert w.api.retry_restore()['ok']
    _settle(w)
    assert w.fp.verbs[n:] == ['status'], w.fp.verbs[n:]      # 1.7.1: `end` at once on the old read


# -- 7: Stop in a new window while another run's Try is up ------------------------------------------------------------------
def test_stop_ends_a_try_another_run_left_up(tmp_path):
    w = trd.World(tmp_path, script={'status': {'final': _status('temporary')}})
    w.api.check()
    assert w.api.status()['row']['row'] == 'running' and w.runner.session is None
    r = w.api.stop()
    assert r['ok'], r                                       # 1.7.1: fail('nothing_runs') with only Stop on screen
    _settle(w)
    assert w.fp.verbs[:3] == ['status', 'status', 'end'], w.fp.verbs     # Check, the write gate's status, then end


def test_stop_with_an_old_read_checks_first(tmp_path, monkeypatch):
    w = trd.World(tmp_path, script={'status': {'final': _status('temporary')}})
    w.api.check()
    monkeypatch.setattr(an, 'READ_FRESH_S', -1.0)            # the read is older than READ_FRESH_S
    assert w.api.stop()['ok']
    _settle(w)
    assert w.fp.verbs[:4] == ['status', 'status', 'status', 'end'], w.fp.verbs    # + the Check again


def test_stop_with_no_read_checks_first_and_a_read_without_a_try_says_nothing_runs_with_check(tmp_path):
    w = trd.World(tmp_path, script={'status': {'final': _status('keep_only')}})
    w.api.open()
    r = w.api.stop()
    assert not r['ok'] and r['code'] == 'nothing_runs'
    assert w.fp.verbs == ['status'] and 'end' not in w.fp.verbs
    assert 'check' in [r['row']['primary']] + r['row']['actions']


def test_a_foreign_temporary_is_never_ended_by_stop(tmp_path):
    w = trd.World(tmp_path, script={'status': {'final': tr.final('status', 'temporary_until_power_off',
                                                                    label='gl-20261214-224601-e1e551', ours=False)}})
    w.api.check()
    r = w.api.stop()
    assert not r['ok'] and r['code'] == 'started_outside' and 'end' not in w.fp.verbs     # 172-c m1: its own code
