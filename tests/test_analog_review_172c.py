"""1.7.2 review round (worker 172-c): review.md B1 + adversary.md M1 + the minors, as tests of the Analog FPV panel.

B1  The not_restored fact (a restore verb that did not finish) carries the key of the goggles it ran on (RESTORE_ON,
    the per-goggles facts' key). Try the restore again on other goggles sends nothing and clears nothing (code
    restore_other, a row that says so and shows Check); a stock Check of other goggles leaves the fact; a fact saved
    without a key (1.7.1) is unknown goggles: the Check first, a verb only when that fresh read needs it without
    counting a Keep install. (The reviewer's probes U:/Temp/goggles-video/g8-172/review/tmp/test_review_other_goggles.py
    are the first two tests.)
M1  The write gate's fresh status passes the same rule before end / remove / boot-off (else not_needed, nothing sent,
    that status is the read); the read is dropped when the goggles leave USB.
m1  A Temporary started outside this program: its own row, no Stop, no Check loop; Stop sends nothing.
m3  A Try or power-cycle fact beside Keep: the window refuses with that fact's text, never the P1 question first.
m4  Console --pause-analog with facts that cannot be read: a text that does not ask for the flag.
m5  The end card of a session that ended at P1 is a statement (tests/test_gui_p1_restart_172b.py pins the end event).
No goggles, no adb, no network, the launcher is never run: the stage-5 World of tests/test_analog_read.py.
"""
import time

import pytest

import shramko_goggles_link as app
import test_analog_read as trd
import test_analog_runner as tr
import winpnp
from analog import panel as an
from gui import stream

OURS = 'gl-20261214-1'
BUS_A = 'Goggles3-AAAAAAAAAAAAAAAA'      # the goggles whose restore failed
BUS_B = 'Goggles3-BBBBBBBBBBBBBBBB'      # other goggles, with their own state the person never asked to change
KEY_A, KEY_B = an.bus_key(BUS_A), an.bus_key(BUS_B)
KEY_W = an.bus_key('Goggles3-753XN9N702FSPF')   # the World's default Goggles 3 (trd.G3)


def _nodes(bus, tag):
    parent = 'USB\\VID_2CA3&PID_0020\\' + tag
    return [trd.node(parent, bus), trd.node('USB\\VID_2CA3&PID_0020&MI_00\\7&' + tag, mi=0, parent=parent)]


NODES_A, NODES_B = _nodes(BUS_A, 'G3A'), _nodes(BUS_B, 'G3B')


def _status(state, **kw):
    kw.setdefault('needs_power_cycle', True)
    return tr.final('status', state, **kw)


TEMPORARY = _status('temporary_until_power_off', label=OURS)
KEEP_ONLY = _status('installed_not_at_power_on')
STOCK = _status('not_installed', stock_now=True, needs_power_cycle=False)


def _settle(w):
    t0 = time.monotonic()
    while (w.runner.busy() or w.api.status()['state'] in an.BUSY_STATES) and time.monotonic() - t0 < 10:
        time.sleep(0.01)


def _visible(row):
    return [row['primary']] + list(row['actions'])


# -- B1: the reviewer's probes (a fact saved without a key, as 1.7.1 and b94b2b8 saved it) ---------------------------------
def test_retry_restore_of_a_keyless_remove_never_removes_keep_from_other_goggles(tmp_path):
    w0 = trd.World(tmp_path)
    w0.api._save(not_restored=True, restore_verb='remove', unfinished='remove', **{an.KEEP_FACTS: [KEY_A]})
    w = trd.World(tmp_path, nodes=NODES_B, script={'status': {'final': KEEP_ONLY}})
    w.api.open()
    w.api.retry_restore()
    _settle(w)
    assert 'remove' not in w.fp.verbs, w.fp.verbs           # b94b2b8: ['status', 'status', 'remove', 'status']
    assert w.api.status()['row']['row'] != 'not_restored'   # the rows for what is on these goggles, never Try again


def test_a_stock_check_of_other_goggles_never_clears_a_keyless_not_restored(tmp_path):
    w0 = trd.World(tmp_path)
    w0.api._save(not_restored=True, restore_verb='end', try_up=True, try_on=KEY_A)
    w = trd.World(tmp_path, nodes=NODES_B, script={'status': {'final': STOCK}})
    w.api.open()
    w.api.check()
    _settle(w)
    assert w.api._saved.get('not_restored') is True


# -- B1: a fact with the key of the goggles it belongs to -------------------------------------------------------------------
def test_a_failed_restore_saves_the_key_of_the_goggles_it_ran_on(tmp_path):
    w = trd.World(tmp_path, script={'end': {'final': tr.final('end', 'temporary_until_power_off')}})
    w.api.check()
    assert w.api.start(consent=True)['ok']
    w.wait_state('running')
    w.api.stop()
    w.wait_state('not_restored')
    assert w.api._saved['not_restored'] is True and w.api._saved[an.RESTORE_ON] == KEY_W


def test_try_the_restore_again_on_other_goggles_sends_nothing_clears_nothing_and_says_so(tmp_path):
    for verb, state in (('remove', KEEP_ONLY), ('end', TEMPORARY), ('boot-off', _status('on_at_power_on'))):
        base = tmp_path / verb
        base.mkdir()
        w0 = trd.World(base)
        w0.api._save(not_restored=True, restore_verb=verb, **{an.RESTORE_ON: KEY_A, an.KEEP_FACTS: [KEY_A]})
        before = dict(w0.api._saved)
        w = trd.World(base, nodes=NODES_B, script={'status': {'final': state}})
        w.api.open()
        row = w.api.status()['row']
        assert row['row'] == 'not_restored_other' and row['primary'] == 'check', row     # not "Try the restore again"
        r = w.api.retry_restore()
        _settle(w)
        assert not r['ok'] and r['code'] == 'restore_other', r
        assert w.fp.verbs == [], (verb, w.fp.verbs)          # not even a status: the USB list said other goggles
        assert 'check' in _visible(r['row'])
        assert {k: w.api._saved.get(k) for k in before} == before        # nothing cleared
        w.api.check()                                        # Check reads B: B's own row, no loop back to this one
        assert w.api.status()['row']['row'] not in ('not_restored_other', 'not_restored')
        r = w.api.retry_restore()                            # a stale page still pressing it: still nothing
        _settle(w)
        assert r['code'] == 'restore_other' and w.fp.verbs == ['status'], w.fp.verbs
        assert w.api._saved['not_restored'] is True and w.api._saved['restore_verb'] == verb


def test_goggles_without_a_unit_serial_are_never_taken_for_the_goggles_of_the_fact(tmp_path):
    # the bus name has no unit serial: these goggles cannot be told apart from A, so they get nothing for A's fact
    w0 = trd.World(tmp_path)
    w0.api._save(not_restored=True, restore_verb='remove', **{an.RESTORE_ON: KEY_A})
    w = trd.World(tmp_path, nodes=trd.G3_TG,                 # tinkerglass' layout: a Goggles 3 with no bus name
                  script={'status': {'final': KEEP_ONLY}})
    w.api.open()
    r = w.api.retry_restore()
    _settle(w)
    assert w.fp.verbs == [] and r['code'] == 'restore_other', (w.fp.verbs, r.get('code'))
    assert w.api._saved['not_restored'] is True


def test_the_fact_of_these_goggles_still_runs_its_restore_and_a_stock_check_of_them_clears_it(tmp_path):
    w0 = trd.World(tmp_path)
    w0.api._save(not_restored=True, restore_verb='remove', **{an.RESTORE_ON: KEY_A})
    w = trd.World(tmp_path, nodes=NODES_A, script={'status': {'final': KEEP_ONLY}})
    w.api.open()
    assert w.api.status()['row']['row'] == 'not_restored'
    assert w.api.retry_restore()['ok']
    _settle(w)
    assert 'remove' in w.fp.verbs, w.fp.verbs
    (tmp_path / 'b').mkdir()
    w2 = trd.World(tmp_path / 'b')
    w2.api._save(not_restored=True, restore_verb='end', **{an.RESTORE_ON: KEY_A})
    w2.nodes = list(NODES_B)
    w2.fp.script['status'] = {'final': STOCK}
    w2.api.check()
    assert w2.api._saved['not_restored'] is True            # a stock Check of B: A's fact stays
    w2.nodes = list(NODES_A)
    w2.api.check()
    assert w2.api._saved['not_restored'] is False and w2.api._saved[an.RESTORE_ON] is None


def test_a_restored_verb_on_other_goggles_leaves_the_fact(tmp_path):
    w = trd.World(tmp_path, nodes=NODES_B, script={'status': {'final': _status('leftovers', label=OURS)},
                                                  'end': {'final': tr.final('end', 'not_installed', stock_now=True,
                                                                            needs_power_cycle=False), 'polls': 40}})
    w.api._save(not_restored=True, restore_verb='remove', **{an.RESTORE_ON: KEY_A})
    w.api.check()
    assert w.api.clean_up()['ok']                           # B's own Clean up (end), restored
    w.fp.script['status'] = {'final': STOCK}                # the End's own read-back
    w.wait_state('restored')
    assert w.api._saved['not_restored'] is True and w.api._saved[an.RESTORE_ON] == KEY_A


# -- B1: a fact of unknown goggles (saved by 1.7.1) -------------------------------------------------------------------------
def test_a_keyless_fact_checks_first_even_with_a_read_in_memory(tmp_path):
    w = trd.World(tmp_path, script={'status': {'final': TEMPORARY}})
    w.api.check()
    w.api._save(not_restored=True, restore_verb='end')       # as 1.7.1 left it: no key
    n = len(w.fp.verbs)
    assert w.api.retry_restore()['ok']
    _settle(w)
    assert w.fp.verbs[n] == 'status' and 'end' in w.fp.verbs[n:], w.fp.verbs[n:]    # Check, then the restore


def test_a_keyless_fact_never_removes_or_switches_off_a_keep_install_and_ends(tmp_path):
    for verb, state in (('remove', KEEP_ONLY), ('remove', _status('on_at_power_on')),
                        ('boot-off', _status('on_at_power_on'))):
        base = tmp_path / ('%s-%s' % (verb, state['state']))
        base.mkdir()
        w0 = trd.World(base)
        w0.api._save(not_restored=True, restore_verb=verb)
        w = trd.World(base, script={'status': {'final': state}})
        w.api.open()
        assert w.api.retry_restore()['ok']
        _settle(w)
        assert w.fp.verbs == ['status'], (verb, w.fp.verbs)
        assert w.api._saved['not_restored'] is False             # the row for what is on the goggles, no loop
        assert w.api.status()['row']['row'] != 'not_restored'


# -- M1 (adversary.md): the write gate's fresh status passes the same rule before end / remove / boot-off -----------------
# The adversary's three tests (U:/Temp/goggles-video/g8-172/review/adv_tests/test_adv_172_restore_stale.py), as they were
def test_stop_never_ends_goggles_whose_fresh_status_shows_keep_only(tmp_path):
    w = trd.World(tmp_path, script={'status': {'final': TEMPORARY}})
    w.api.check()
    assert w.api.status()['row']['row'] == 'running'
    w.fp.script['status'] = {'final': KEEP_ONLY}       # switched off and on within READ_FRESH_S: the Try is gone
    r = w.api.stop()
    _settle(w)
    assert 'end' not in w.fp.verbs, w.fp.verbs
    assert not r['ok'] and r['code'] == 'not_needed', r
    row = w.api.status()['row']                        # the fresh status is the read: Keep, no Stop, no loop
    assert row['row'] == 'installed' and 'stop' not in _visible(row), row
    assert w.api.status()['state'] == 'idle'


def test_try_the_restore_again_never_ends_keep_only_on_a_read_from_before_a_power_cycle(tmp_path):
    w0 = trd.World(tmp_path)
    w0.api._save(not_restored=True, restore_verb='end', **{an.RESTORE_ON: KEY_W})
    w = trd.World(tmp_path, script={'status': {'final': TEMPORARY}})
    w.api.check()
    w.fp.script['status'] = {'final': KEEP_ONLY}
    r = w.api.retry_restore()
    _settle(w)
    assert 'end' not in w.fp.verbs, w.fp.verbs
    assert r['code'] == 'not_needed' and w.api._saved['not_restored'] is False      # the fact ends, nothing sent
    assert w.api.status()['row']['row'] == 'installed'


def test_try_the_restore_again_in_the_same_window_after_a_check_and_a_power_cycle(tmp_path):
    w = trd.World(tmp_path, script={'end': {'final': tr.final('end', 'temporary_until_power_off')}})
    w.api.check()
    assert w.api.start(consent=True)['ok']
    w.wait_state('running')
    w.api.stop()
    w.wait_state('not_restored')
    w.fp.script['status'] = {'final': TEMPORARY}
    w.api.check()
    assert w.api._saved.get('not_restored')
    n = len(w.fp.verbs)
    w.fp.script['status'] = {'final': KEEP_ONLY}
    w.api.retry_restore()
    _settle(w)
    assert 'end' not in w.fp.verbs[n:], w.fp.verbs[n:]
    assert w.api.status()['row']['row'] == 'installed'


def test_the_persons_own_boot_off_and_clean_up_go_only_when_the_fresh_status_needs_them(tmp_path):
    w = trd.World(tmp_path, script={'status': {'final': _status('on_at_power_on')}})
    w.api.check()
    w.fp.script['status'] = {'final': KEEP_ONLY}       # boot-on was switched off elsewhere meanwhile
    r = w.api.boot(False)
    _settle(w)
    assert r['code'] == 'not_needed' and 'boot-off' not in w.fp.verbs, (r.get('code'), w.fp.verbs)
    assert w.api._read['state'] == 'installed_not_at_power_on'
    (tmp_path / 'c').mkdir()
    w = trd.World(tmp_path / 'c', script={'status': {'final': _status('leftovers', label=OURS)}})
    w.api.check()
    w.fp.script['status'] = {'final': STOCK}            # the leftovers are gone by the press
    r = w.api.clean_up()
    _settle(w)
    assert r['code'] == 'not_needed' and 'end' not in w.fp.verbs, (r.get('code'), w.fp.verbs)
    w.fp.script['status'] = {'final': _status('leftovers', label=OURS)}
    w.api.check()
    assert w.api.clean_up()['ok']                       # still there: Clean up runs
    _settle(w)
    assert 'end' in w.fp.verbs


def test_the_meaningful_rule_of_the_persons_own_buttons():
    m = an.meaningful_now
    assert m('end', {'state': 'temporary_until_power_off'}) and m('end', {'state': 'leftovers', 'ours': True})
    assert not m('end', {'state': 'installed_not_at_power_on'}) and not m('end', {'state': 'not_installed'})
    for st in ('installed_not_at_power_on', 'on_at_power_on', 'firmware_changed', 'leftovers'):
        assert m('remove', {'state': st}), st
    assert not m('remove', {'state': 'not_installed'})
    assert m('remove', {'state': 'not_installed'}, held=True)       # the D2 way out of a held fact stays
    assert m('boot-off', {'state': 'on_at_power_on'}) and not m('boot-off', {'state': 'installed_not_at_power_on'})
    assert m('usb-off', {}) and m('boot-on', {})


def test_the_read_is_dropped_when_the_goggles_leave_usb(tmp_path):
    w = trd.World(tmp_path, script={'status': {'final': TEMPORARY}})
    w.api.check()
    assert w.api._read['ok']
    w.nodes = []                                        # switched off: they leave USB
    w.api.open()
    assert w.api._read is None
    w.nodes = list(trd.G3)                              # back on: Check first, never the read from before
    w.api.open()
    assert w.api.status()['row']['row'] == 'goggles3'
    w.fp.script['status'] = {'final': KEEP_ONLY}
    w.api.stop()
    _settle(w)
    assert 'end' not in w.fp.verbs, w.fp.verbs


# -- m1: a Temporary started outside this program -------------------------------------------------------------------------
@pytest.mark.parametrize('final', [
    _status('temporary_until_power_off', label='gl-20261214-224601-e1e551', ours=False),    # F1: package says not ours
    _status('temporary_until_power_off', ours=False, ours_reason=an.OTHER_TINKERGLASS),        # tinkerglass' own
], ids=['package_not_ours', 'other_tinkerglass'])
def test_a_temporary_started_outside_has_its_own_row_and_stop_sends_nothing_without_a_loop(tmp_path, final):
    w = trd.World(tmp_path, script={'status': {'final': final}})
    row = w.api.check()['row']
    assert row['row'] == 'running_outside' and 'stop' not in _visible(row) and row['primary'] == 'check', row
    r = w.api.stop()                                    # a stale page still showing Stop
    _settle(w)
    assert not r['ok'] and r['code'] == 'started_outside', r
    assert w.fp.verbs == ['status'] and 'check' in _visible(r['row']), (w.fp.verbs, r['row'])


def test_our_own_temporary_keeps_the_running_row_with_stop(tmp_path):
    w = trd.World(tmp_path, script={'status': {'final': TEMPORARY}})
    row = w.api.check()['row']
    assert row['row'] == 'running' and row['primary'] == 'stop'
    (tmp_path / 'own').mkdir()
    w = trd.World(tmp_path / 'own')                     # the Check read no label; then this panel's own Try runs
    w.api.check()
    assert w.api.start(consent=True)['ok']
    w.wait_state('running')
    row = w.api.status()['row']
    assert row['row'] in ('running', 'running_older') and row['primary'] == 'stop', row


# -- m3: the window refuses with the fact's own text when a yes could not start it ---------------------------------------
class _Core:
    def __init__(self):
        self.ran = []

    def launcher(self):
        return app

    def _log(self, line):
        pass

    def run(self, options, events):
        self.ran.append(options)
        events.checked.set()
        return 0, ''

    def stop_once(self):
        pass

    def web360_stop(self):
        pass


@pytest.mark.parametrize('facts, text, panel', [
    ({'try_up': True}, stream.ANALOG_AFTER_TRY_TEXT, False),      # the panel itself answers after_try first
    ({an.POWER_CYCLE_FACTS: ['x' * 64]}, stream.ANALOG_POWER_CYCLE_TEXT, True),
    ({an.POWER_CYCLE_FACTS: ['x' * 64]}, stream.ANALOG_POWER_CYCLE_TEXT, False),
], ids=['try_up-file', 'power_cycle-panel', 'power_cycle-file'])
def test_a_try_or_power_cycle_fact_beside_keep_refuses_up_front_never_the_question(tmp_path, monkeypatch, facts, text,
                                                                                  panel):
    monkeypatch.setattr(winpnp, 'dji_assistant_processes', lambda: [])
    w = trd.World(tmp_path)
    w.api._save(**{an.KEEP_FACTS: [KEY_W]})
    w.api._save(**facts)
    monkeypatch.setattr(an, 'ACTIVE', w.api if panel else None)       # no panel: panel-state.json is read
    monkeypatch.setattr(an.ar, 'default_base', lambda: w.api._state_path.parent)
    monkeypatch.setattr(an.ar, 'journal_live', lambda base=None: None)
    assert an.pc_screen_gate() == 'keep'
    core = _Core()
    s = stream.Session(core, emit=lambda n, p: None)
    r = s.run_session('picture', [])
    assert r['ok'] is False and r['error']['code'] == 'analog_busy', r      # b94b2b8: analog_pause (the question)
    assert r['error']['text'] == text and core.ran == []
    s.allow_pause(True)                                                     # a yes cannot change it either
    r = s.run_session('picture', [])
    assert r['error']['code'] == 'analog_busy' and r['error']['text'] == text and core.ran == []


# -- m4: console, facts that cannot be read, with --pause-analog ----------------------------------------------------------
def test_console_unreadable_facts_with_the_flag_never_ask_for_the_flag(tmp_path, monkeypatch):
    (tmp_path / an.PANEL_STATE).write_text('{not json', encoding='utf-8')
    monkeypatch.setattr(an, 'ACTIVE', None)
    monkeypatch.setattr(an.ar, 'default_base', lambda: tmp_path)
    monkeypatch.setattr(an.ar, 'journal_live', lambda base=None: None)
    flag = app.PAUSE_ANALOG_FLAG
    assert app.start_gate(['--cli']) == 'keep'                      # without the flag: the Keep text, which names it
    gate = app.start_gate(['--cli', flag])
    assert gate == 'facts_unreadable', gate
    text = app.ANALOG_GATE_TEXTS[gate]
    assert flag not in text and 'panel-state.json' in text and 'program window' in text


# -- m5: the end card after P1 -------------------------------------------------------------------------------------------
def test_the_p1_end_text_is_a_statement_in_every_maintained_language():
    import json
    from pathlib import Path
    assert '?' not in stream.ANALOG_PAUSE_END_TEXT and 'Permanent' in stream.ANALOG_PAUSE_END_TEXT
    i18n = Path(__file__).resolve().parents[1] / 'gui' / 'ui' / 'i18n'
    for lang in ('en', 'fr', 'hu', 'pl', 'ru', 'tr', 'uk', 'zh-Hans'):
        t = json.loads((i18n / ('%s.json' % lang)).read_text(encoding='utf-8'))['py.stream.analog_pause_end']
        assert '?' not in t and '？' not in t, lang


# -- round 2 M-A: the outside row asks for a power cycle, so it carries Check to read again ------------------------------
def test_outside_row_after_the_power_cycle_it_asks_for_reads_again_with_check(tmp_path):
    w = trd.World(tmp_path, script={'status': {'final': _status('temporary_until_power_off', label='gl-20261214-224601-e1e551', ours=False)}})
    row = w.api.check()['row']
    assert row['row'] == 'running_outside' and row['primary'] == 'check', row
    w.fp.script['status'] = {'final': STOCK}                    # the person switched the goggles off and on
    w.api.check()
    _settle(w)
    assert w.api.status()['row']['row'] != 'running_outside', w.api.status()['row']


# -- round 2 minor 1: a keyless (1.7.1) fact never sends `end` to a Temporary that is not ours -----------------------------
def test_keyless_fact_never_ends_a_temporary_started_outside(tmp_path):
    w0 = trd.World(tmp_path)
    w0.api._save(not_restored=True, restore_verb='end')            # 1.7.1: no key
    w = trd.World(tmp_path, nodes=NODES_B, script={'status': {'final': _status('temporary_until_power_off', label='gl-20261214-224601-e1e551', ours=False)}})
    w.api.open()
    w.api.retry_restore()
    _settle(w)
    assert 'end' not in w.fp.verbs, w.fp.verbs
