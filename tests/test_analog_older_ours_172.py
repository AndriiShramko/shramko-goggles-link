"""172-keep-screen, lead 38 item 8 (analog v0.5.4 moved its install folder).

v0.5.4's status says `ours` (installed by this package) and `ours_reason`; over a v0.5.0-v0.5.3 install it says
ours=false, ours_reason 'older_ours'. Only install, try and resume refuse that (code not_ours); end, remove and
boot-off never ask (analog lead, live: v0.5.4 `end` over a v0.5.3 Try gave ok/done). So:
(a) the read keeps the CLI's word apart: ours_pkg, ours_reason;
(b) read['ours'] (Stop of a Try left up, the restore rule, the rows) = our label or 'older_ours'; 'other_tinkerglass'
    is the 'foreign' row and nothing is sent;
(d) Try and Install over an earlier version of ours are never sent; the row says Remove first;
(e) a `not_ours` answer has its own text, never "press Check" in a loop, never the not_restored loop.
No goggles, no adb, no network: the stage-5 World of tests/test_analog_read.py.
"""
import time

import pytest

import test_analog_read as trd
import test_analog_runner as tr
from analog import panel as an

OURS = 'gl-20261214-1'


def _status(state, **kw):
    return tr.final('status', state, needs_power_cycle=True, **kw)


def older(state, label=None, where='top'):
    """A v0.5.4 status over an install of v0.5.0-v0.5.3: ours false, 'older_ours' (top level or in `result`)."""
    fin = _status(state, label=label)
    words = {'ours': False, 'ours_reason': an.OLDER_OURS}
    (fin if where == 'top' else fin['result']).update(words)
    return fin


def other(state, label=None):
    return _status(state, label=label, ours=False, ours_reason=an.OTHER_TINKERGLASS)


def _settle(w):
    t0 = time.monotonic()
    while (w.runner.busy() or w.api.status()['state'] in an.BUSY_STATES) and time.monotonic() - t0 < 10:
        time.sleep(0.01)


def _visible(row):
    return [row['primary']] + list(row['actions'])


# -- (a) the CLI's own word, kept apart ----------------------------------------------------------------------------------
@pytest.mark.parametrize('fin, want', [
    ({'ours': False, 'ours_reason': 'older_ours'}, (False, 'older_ours')),
    ({'result': {'ours': True, 'ours_reason': 'label'}}, (True, 'label')),
    ({'ours': False, 'result': {'ours_reason': 'other_tinkerglass'}}, (False, 'other_tinkerglass')),
    ({}, (None, None)),                                           # v0.5.0-v0.5.3 leave both out
    ({'ours': 'yes', 'ours_reason': 'Older Ours!'}, (None, None)),   # not of the contract's form
    (None, (None, None)),
])
def test_the_cli_ours_words_are_read_from_the_top_or_the_result(fin, want):
    assert an.cli_ours(fin) == want


@pytest.mark.parametrize('where', ['top', 'result'])
def test_a_check_keeps_ours_pkg_and_reason_and_counts_older_ours_as_ours(tmp_path, where):
    w = trd.World(tmp_path, script={'status': {'final': older('temporary_until_power_off', where=where)}})
    w.api.check()
    r = w.api._read
    assert r['ok'] and r['ours_pkg'] is False and r['ours_reason'] == 'older_ours'
    assert r['ours'] is True and not r['foreign']


# -- (b) item 7 and item 5 still restore an earlier version's analog ---------------------------------------------------
def test_stop_ends_an_older_versions_try_left_up(tmp_path):
    w = trd.World(tmp_path, script={'status': {'final': older('temporary_until_power_off')}})
    w.api.check()
    assert w.api.status()['row']['row'] == 'running'
    r = w.api.stop()
    assert r['ok'], r
    _settle(w)
    assert w.fp.verbs[:3] == ['status', 'status', 'end'], w.fp.verbs


@pytest.mark.parametrize('verb, state', [('end', 'leftovers'), ('remove', 'leftovers'),
                                         ('end', 'temporary_until_power_off'), ('remove', 'installed_not_at_power_on')])
def test_try_the_restore_again_restores_an_older_versions_install(tmp_path, verb, state):
    w0 = trd.World(tmp_path)
    # 172-c B1: the fact carries the key of the goggles it belongs to (here the World's own Goggles 3)
    w0.api._save(not_restored=True, restore_verb=verb, **{an.RESTORE_ON: an.bus_key('Goggles3-753XN9N702FSPF')})
    w = trd.World(tmp_path, script={'status': {'final': older(state)}})      # a new window: no read in memory
    w.api.open()
    assert w.api.retry_restore()['ok']
    _settle(w)
    assert w.fp.verbs[0] == 'status' and verb in w.fp.verbs, w.fp.verbs


def test_older_versions_leftovers_get_clean_up_not_the_foreign_row(tmp_path):
    w = trd.World(tmp_path, script={'status': {'final': older('leftovers')}})
    w.api.check()
    row = w.api.status()['row']
    assert row['row'] == 'leftovers' and row['primary'] == 'clean_up'
    assert w.api.clean_up()['ok']
    _settle(w)
    assert 'end' in w.fp.verbs


def test_after_stop_of_an_older_try_the_read_no_longer_says_older(tmp_path):
    w = trd.World(tmp_path, script={'status': {'final': older('temporary_until_power_off')},
                                    'end': {'final': tr.final('end', 'not_installed', stock_now=True,
                                                              needs_power_cycle=False), 'polls': 40}})
    w.api.check()
    w.api.stop()            # 172-c M1: the write gate's status still shows the older Try, so `end` goes
    w.fp.script['status'] = {'final': tr.final('status', 'not_installed', stock_now=True, needs_power_cycle=False)}
    _settle(w)
    assert 'end' in w.fp.verbs and w.api.status()['state'] == 'restored', (w.fp.verbs, w.api.status()['state'])
    assert not an.older_version_on(w.api._read)
    assert w.api.status()['row']['row'] != 'older_ours'


# -- (b) other_tinkerglass: the foreign row, nothing sent ----------------------------------------------------------------
def test_other_tinkerglass_is_the_foreign_row_and_start_is_never_sent(tmp_path):
    w = trd.World(tmp_path, script={'status': {'final': other('not_installed')}})
    w.api.check()
    assert w.api.status()['row']['row'] == 'foreign'
    r = w.api.start(consent=True)
    assert not r['ok'] and r['code'] == 'foreign'
    assert w.fp.verbs == ['status']


@pytest.mark.parametrize('label', [None, OURS])
def test_stop_never_ends_another_tinkerglass_temporary(tmp_path, label):
    w = trd.World(tmp_path, script={'status': {'final': other('temporary_until_power_off', label=label)}})
    w.api.check()
    w.api.stop()
    _settle(w)
    assert 'end' not in w.fp.verbs, w.fp.verbs


# -- (d) Try and Install over an earlier version are never sent ----------------------------------------------------------
def test_the_row_over_an_older_version_says_remove_first_and_offers_no_start_or_install(tmp_path):
    w = trd.World(tmp_path, script={'status': {'final': older('not_installed')}})
    w.api.check()
    row = w.api.status()['row']
    assert row['row'] == 'older_ours' and row['primary'] == 'remove'
    assert not {'start', 'install', 'update'} & set(_visible(row)), row
    assert an.choose_row({'usb': 'goggles3', 'channel_present': True,
                          'read': dict(w.api._read)})['row'] == 'older_ours'


@pytest.mark.parametrize('press', ['start', 'install'])
def test_try_and_install_over_an_older_version_are_never_sent(tmp_path, press):
    w = trd.World(tmp_path, script={'status': {'final': older('not_installed')}})
    w.api.check()
    r = getattr(w.api, press)(consent=True)
    assert not r['ok'] and r['code'] == 'not_ours', r
    _settle(w)
    assert w.fp.verbs == ['status'], w.fp.verbs            # the Check only
    assert 'check' not in _visible(r['row'])               # its text never asks for Check


@pytest.mark.parametrize('press, verb', [('start', 'try'), ('install', 'install')])
def test_the_status_right_before_try_or_install_saying_older_ours_refuses(tmp_path, press, verb):
    w = trd.World(tmp_path, script={'status': {'final': _status('not_installed', label=OURS, ours=True)}})
    w.api.check()
    w.fp.script['status'] = {'final': older('not_installed')}  # meanwhile: an older version was put on by another PC
    getattr(w.api, press)(consent=True)
    _settle(w)
    assert verb not in w.fp.verbs, w.fp.verbs
    assert w.api.status()['last_code'] == 'not_ours'


def test_goggles_the_package_calls_ours_start_as_before(tmp_path):
    w = trd.World(tmp_path, script={'status': {'final': _status('not_installed', label=OURS, ours=True,
                                                                ours_reason='label')}})
    w.api.check()
    assert w.api.status()['row']['row'] == 'ready'
    assert w.api.start(consent=True)['ok']
    _settle(w)
    assert 'try' in w.fp.verbs


# -- (e) a not_ours answer: its own text, no Check loop, no not_restored loop --------------------------------------------
def test_not_ours_has_its_own_text_that_never_asks_for_check():
    assert 'not_ours' in an.NO_CHECK_CODES and not an.asks_check('not_ours')
    en = trd.json.loads((trd.REPO / 'gui' / 'ui' / 'i18n' / 'en.json').read_text(encoding='utf-8'))
    for key in ('analog.code.not_ours', 'analog.row.older_ours'):
        assert key in en and 'Check' not in en[key], key


def test_a_try_the_cli_refuses_with_not_ours_leaves_the_facts_as_they_were(tmp_path):
    w = trd.World(tmp_path, script={'try': {'final': tr.final('try', 'not_installed', ok=False, code='not_ours'),
                                            'rc': 1}})
    w.api.check()
    assert w.api.start(consent=True)['ok']
    w.wait_state('error')
    s = w.api.status()
    assert s['last_code'] == 'not_ours' and 'check' not in _visible(s['row'])
    assert not w.api._saved.get('try_up')                  # nothing ran: the PC screen is not held by a Try
    assert w.api.pc_screen_gate() is None


def test_a_restore_verb_answering_not_ours_never_becomes_the_not_restored_loop(tmp_path):
    w = trd.World(tmp_path, script={'end': {'final': tr.final('end', 'temporary_until_power_off', ok=False,
                                                              code='not_ours'), 'rc': 3}})
    w.api.check()
    assert w.api.start(consent=True)['ok']
    w.wait_state('running')
    w.api.stop()
    w.wait_state('error')
    assert not w.api._saved.get('not_restored')
    assert w.api.status()['row']['row'] != 'not_restored'
    assert w.api.status()['last_code'] == 'not_ours'
