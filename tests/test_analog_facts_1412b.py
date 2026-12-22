"""1.7.1 analog lane, lead decisions 14.12 (2): D7, a Check with a known bus key.

A Check whose read of the same goggles (same bus key) says not installed, stock_now true and nothing in memory
(needs_power_cycle false) clears every fact of that key (Keep, power cycle) and try_up when the Try ran on that key.
A Check under the unknown key (no bus name: layout REV_0540, trd.G3_TG) clears nothing; a Check of goggles B leaves
every fact of goggles A.
D8, facts under the unknown key: keep and try_up stored under it end on a restored Remove/End whose read-back says
stock_now true, under any key; such a Remove under the unknown key sets the unknown key's power-cycle fact (never
try_up) while the analog may still be in memory. That fact is cleared by a restored Remove or End whose read-back says
stock_now and nothing in memory, and (D14, 14.12 (3), with D13's coexist gate at Start) by a Check under a known bus
key that reads stock and nothing in memory.
No goggles, no adb, no network: the stage-5 World of tests/test_analog_read.py.
"""
import time

import test_analog_read as trd
import test_analog_runner as tr
from analog import panel as an
from test_analog_keep_per_goggles import A, B, SwitchAdb, _keep_on_a, nodes_of, plug


def _status(w, **kw):
    """The goggles' next status reads: not installed, with these read-back fields."""
    fin = tr.final('status', 'not_installed', **kw)
    for k in [k for k, v in kw.items() if v is None]:
        del fin[k]                                  # a field the read-back did not carry
    w.fp.state = 'not_installed'
    w.fp.script['status'] = {'final': fin}


def _stock(w):
    _status(w, stock_now=True, needs_power_cycle=False)     # after the power cycle: nothing of ours, nothing running


def _facts_of(w):
    s = w.api._saved
    return (sorted(s.get(an.KEEP_FACTS) or []), sorted(s.get(an.POWER_CYCLE_FACTS) or []), bool(s.get('try_up')),
            s.get('try_on'), bool(s.get('keep')))


def _try_on_a(tmp_path):
    w = trd.World(tmp_path, nodes=nodes_of(A), adb=SwitchAdb())
    w.api.check()
    assert w.api.start(consent=True)['ok']
    w.wait_state('running')
    assert w.api.pc_screen_gate(A) == 'after_try'
    assert _facts_of(w) == ([], [an.bus_key(A)], True, an.bus_key(A), False)
    return w


def test_a_check_after_the_power_cycle_of_the_goggles_that_ran_the_try_opens_the_gate(tmp_path):
    w = _try_on_a(tmp_path)
    _stock(w)
    w.api.check()
    r = w.api._read
    assert r['ok'] and r['bus_key'] == an.bus_key(A) and r['stock_now'] is True and r['nothing_in_memory'] is True
    assert _facts_of(w) == ([], [], False, None, False)
    assert w.api.pc_screen_gate(A) is None and w.api.pc_screen_gate() is None
    assert not w.api.facts()['held'] and 'remove' not in w.api.snapshot()['row']['actions']


def test_a_check_that_reads_keep_gone_and_nothing_in_memory_clears_the_keep_of_those_goggles(tmp_path):
    w = _keep_on_a(tmp_path)
    assert _facts_of(w)[0] == [an.bus_key(A)]
    _stock(w)
    w.api.check()
    assert _facts_of(w) == ([], [], False, None, False)
    assert w.api.pc_screen_gate(A) is None and w.api.pc_screen_gate(B) is None and w.api.pc_screen_gate() is None


def test_a_check_that_reads_something_in_memory_or_no_answer_on_it_clears_nothing(tmp_path):
    w = _try_on_a(tmp_path)
    before = _facts_of(w)
    for kw in (dict(stock_now=True, needs_power_cycle=True), dict(stock_now=True, needs_power_cycle=None),
               dict(stock_now=False, needs_power_cycle=False), dict(stock_now=None, needs_power_cycle=False)):
        _status(w, **kw)
        w.api.check()
        assert w.api._read['ok'] and w.api._read['state'] == 'not_installed', kw
        assert _facts_of(w) == before, kw
        assert w.api.pc_screen_gate(A) == 'after_try', kw
    w.fp.state = 'on_at_power_on'                   # installed meanwhile: a Check adds Keep, never clears
    w.fp.script.pop('status')
    w.api.check()
    assert _facts_of(w)[0] == [an.bus_key(A)] and _facts_of(w)[1:] == before[1:]


def test_a_check_under_the_unknown_key_clears_nothing(tmp_path):
    w = _try_on_a(tmp_path)
    w.api._save(**{an.KEEP_FACTS: [an.bus_key(A)]})
    before = _facts_of(w)
    w.nodes = list(trd.G3_TG)                       # the guard layout: no bus name, the key is unknown
    _stock(w)
    w.api.check()
    r = w.api._read
    assert r['ok'] and r['bus_key'] is None and r['stock_now'] is True and r['nothing_in_memory'] is True
    assert _facts_of(w) == before
    assert w.api.pc_screen_gate(A) == 'after_try' and w.api.pc_screen_gate() == 'after_try'     # try_up first


def test_a_check_of_goggles_b_leaves_every_fact_of_goggles_a(tmp_path):
    w = trd.World(tmp_path, nodes=nodes_of(B), adb=SwitchAdb())
    ka = an.bus_key(A)
    w.api._save(**{an.KEEP_FACTS: [ka], an.POWER_CYCLE_FACTS: [ka], 'try_up': True, 'try_on': ka})
    before = _facts_of(w)
    _stock(w)
    w.api.check()
    assert w.api._read['bus_key'] == an.bus_key(B) != ka and w.api._read['nothing_in_memory'] is True
    assert _facts_of(w) == before                   # B's stock read says nothing about A
    assert w.api.pc_screen_gate(A) == 'after_try' and w.api.pc_screen_gate(B) == 'after_try'    # try_up first
    assert an.keep_gate(w.api._saved, A) == 'keep' and an.keep_gate(w.api._saved, B) == 'after_try'
    plug(w, A)                                      # now A itself, after its power cycle
    w.api.check()
    assert w.api._read['bus_key'] == ka
    assert _facts_of(w) == ([], [], False, None, False)
    assert w.api.pc_screen_gate(A) is None and w.api.pc_screen_gate(B) is None and w.api.pc_screen_gate() is None


# -- D8 ------------------------------------------------------------------------------------------------------------------
def _cycle_unknown(w):
    return w.api._saved.get(an.CYCLE_UNKNOWN) is True


def _remove(w, **kw):
    w.fp.script['remove'] = {'final': tr.final('remove', 'not_installed', **kw)}
    assert w.api.remove()['ok']
    w.wait_state('removed')


def test_the_round_2_probe_a_remove_under_the_unknown_key_then_the_power_cycle(tmp_path):
    w = trd.World(tmp_path, nodes=list(trd.G3_TG), adb=SwitchAdb())     # layout REV_0540: no bus name
    w.fp.state = 'on_at_power_on'
    w.api.check()                                   # installed, on at power-on: Keep under the unknown key, PC-wide
    assert w.api._read['bus_key'] is None and w.api._saved.get('keep') is True
    assert w.api.pc_screen_gate() == 'keep' and w.api.pc_screen_gate(A) == 'keep'
    _remove(w, stock_now=True, needs_power_cycle=True)      # restored; the analog may still be in memory
    assert w.api._saved.get('keep') is False and _cycle_unknown(w)
    assert w.api._saved.get('try_up') is not True and _facts_of(w)[:4] == ([], [], False, None)
    assert w.api.pc_screen_gate() == 'power_cycle' and w.api.pc_screen_gate(A) == 'power_cycle'
    assert an.keep_gate(w.api._saved, B) == 'power_cycle'   # the no-panel path (console, restart) too
    w.nodes = nodes_of(A)                           # power cycle: the goggles come back with a bus name
    _stock(w)
    w.api.check()                                   # stock and nothing in memory under the bus key
    assert w.api._read['bus_key'] == an.bus_key(A) and w.api._read['nothing_in_memory'] is True
    # D14 (14.12 (3)): with D13's coexist gate (the goggles' own state at Start) in place, D8's main sentence: this
    # Check clears the unknown key's power-cycle fact, every goggles and the no-panel path start again
    assert not _cycle_unknown(w) and _facts_of(w) == ([], [], False, None, False)
    assert not w.api.facts()['held'] and an.keep_gate(w.api._saved, B) is None and an.keep_gate(w.api._saved) is None
    assert w.api.pc_screen_gate(A) is None and w.api.pc_screen_gate() is None


def test_d14_only_a_stock_check_with_nothing_in_memory_under_a_bus_key_clears_the_unknown_keys_power_cycle(tmp_path):
    w = trd.World(tmp_path, nodes=nodes_of(A), adb=SwitchAdb())
    w.api._save(**{an.CYCLE_UNKNOWN: True})
    for kw in (dict(stock_now=True, needs_power_cycle=True), dict(stock_now=True, needs_power_cycle=None),
               dict(stock_now=False, needs_power_cycle=False)):
        _status(w, **kw)
        w.api.check()
        assert w.api._read['bus_key'] == an.bus_key(A) and _cycle_unknown(w), kw
        assert w.api.pc_screen_gate(A) == 'power_cycle', kw
    w.nodes = list(trd.G3_TG)                       # no bus name: the key is unknown
    _stock(w)
    w.api.check()
    assert w.api._read['bus_key'] is None and w.api._read['nothing_in_memory'] is True and _cycle_unknown(w)
    w.api._save(keep=True)                          # the unknown key's Keep: a Check never clears it (D14 risk note)
    w.nodes = nodes_of(B)                           # other goggles with a bus name, stock, nothing in memory
    w.api.check()
    assert w.api._read['bus_key'] == an.bus_key(B) and not _cycle_unknown(w)
    assert w.api._saved.get('keep') is True and w.api.pc_screen_gate(B) == 'keep'


def test_an_end_under_the_unknown_key_with_nothing_in_memory_clears_its_keep_and_sets_nothing(tmp_path):
    w = trd.World(tmp_path, nodes=list(trd.G3_TG), adb=SwitchAdb())
    # a panel-state.json of an older build: try_up without a key, and an End that did not restore (Retry sends end)
    w.api._save(keep=True, try_up=True, not_restored=True, restore_verb='end')
    w.fp.state = 'temporary_until_power_off'
    w.fp.script['status'] = {'final': tr.final('status', 'temporary_until_power_off', label='gl-20261214-1', needs_power_cycle=True)}   # ours by label (172-c round 2)
    w.api.check()
    w.fp.script['end'] = {'final': tr.final('end', 'not_installed', stock_now=True, needs_power_cycle=False)}
    assert w.api.retry_restore()['ok']
    t0 = time.monotonic()
    while 'end' not in w.fp.verbs and time.monotonic() - t0 < 10:      # the gate's status saw our Temporary; the read-back sees stock
        time.sleep(0.001)
    w.fp.script['status'] = {'final': tr.final('status', 'not_installed', stock_now=True, needs_power_cycle=False)}
    w.wait_state('restored')
    assert 'end' in w.fp.verbs
    assert w.api._saved.get('keep') is False and w.api._saved.get('try_up') is False and not _cycle_unknown(w)
    assert w.api.pc_screen_gate() is None


def test_a_remove_whose_read_back_says_not_stock_under_the_unknown_key_sets_only_the_power_cycle_fact(tmp_path):
    w = trd.World(tmp_path, nodes=list(trd.G3_TG), adb=SwitchAdb())
    w.fp.state = 'on_at_power_on'
    w.api.check()
    _remove(w, stock_now=False, needs_power_cycle=True)     # "a removed version still in memory": restored
    assert _cycle_unknown(w) and w.api._saved.get('keep') is True and w.api._saved.get('try_up') is not True


def test_a_stock_remove_under_any_key_never_clears_a_try_of_other_goggles(tmp_path):
    ka = an.bus_key(A)
    for nodes, key in ((list(trd.G3_TG), None), (nodes_of(B), an.bus_key(B))):
        w = trd.World(tmp_path / str(key)[:6], nodes=nodes, adb=SwitchAdb())
        w.api._save(**{'try_up': True, 'try_on': ka, an.POWER_CYCLE_FACTS: [ka], 'keep': True})
        w.fp.state = 'on_at_power_on'
        w.api.check()
        _remove(w, stock_now=True, needs_power_cycle=False)
        assert w.api._saved.get('try_up') is True and w.api._saved.get('try_on') == ka, key   # A's Try stays
        assert w.api._saved.get(an.POWER_CYCLE_FACTS) == [ka] and w.api._saved.get('keep') is False, key
        assert w.api.pc_screen_gate(A) == 'after_try' and not _cycle_unknown(w), key


def _final(verb, **kw):
    fin = tr.final(verb, 'not_installed', **kw)
    for k in [k for k, v in kw.items() if v is None]:
        del fin[k]                                  # a field the read-back did not carry
    return fin


def test_a_known_key_end_or_remove_that_may_leave_the_analog_in_memory_waits_for_the_power_cycle(tmp_path):
    # review 7m (D8 "under its own key"): a restored End/Remove under a known bus key whose read-back says stock_now
    # but needs_power_cycle true or no answer keeps these goggles waiting (the power-cycle fact of the key; a Try of
    # the key keeps try_up); a D7 stock Check after the power cycle opens the gate, so nobody is locked out
    ka = an.bus_key(A)
    for n, npc in enumerate((True, None)):
        w = _try_on_a(tmp_path / f'end{n}')
        w.fp.script['end'] = {'final': _final('end', stock_now=True, needs_power_cycle=npc)}
        assert w.api.stop()['ok']
        w.wait_state('restored')
        assert 'end' in w.fp.verbs, npc
        assert _facts_of(w) == ([], [ka], True, ka, False), npc
        assert w.api.pc_screen_gate(A) == 'after_try' and an.keep_gate(w.api._saved, A) == 'after_try', npc
        _stock(w)                                   # switched off and on: stock, nothing in memory
        w.api.check()
        assert _facts_of(w) == ([], [], False, None, False) and w.api.pc_screen_gate(A) is None, npc

        w = _keep_on_a(tmp_path / f'remove{n}')
        w.api.check()
        _remove(w, stock_now=True, needs_power_cycle=npc)
        assert _facts_of(w) == ([], [ka], False, None, False), npc    # the Keep fact became the power-cycle fact
        assert w.api.pc_screen_gate(A) == 'power_cycle' and an.keep_gate(w.api._saved, A) == 'power_cycle', npc
        assert w.api.pc_screen_gate(B) is None, npc  # other goggles are not held by it
        _stock(w)
        w.api.check()
        assert _facts_of(w) == ([], [], False, None, False) and w.api.pc_screen_gate(A) is None, npc


def test_a_restored_remove_under_a_known_key_clears_a_try_up_stored_without_a_key(tmp_path):
    w = trd.World(tmp_path, nodes=nodes_of(A), adb=SwitchAdb())
    w.api._save(try_up=True, **{an.CYCLE_UNKNOWN: True})    # older file, and the unknown key's power-cycle fact
    w.fp.state = 'on_at_power_on'
    w.api.check()
    _remove(w, stock_now=True, needs_power_cycle=True)      # stock, but something may still be in memory
    assert w.api._saved.get('try_up') is False and _cycle_unknown(w)
    assert w.api.pc_screen_gate(A) == 'power_cycle'
    _remove(w, stock_now=True, needs_power_cycle=False)
    assert not _cycle_unknown(w) and w.api.pc_screen_gate(A) is None and w.api.pc_screen_gate() is None
