# SPDX-License-Identifier: AGPL-3.0-or-later
"""Review of stage 7o (lane 171-analog, D13-D17): failing tests for the fixer. No adb, no goggles."""
import test_analog_read as trd
import test_analog_runner as tr
from analog import panel as an
from test_analog_coexist_1412c import _swap_during_the_read
from test_analog_facts_1412b import _status
from test_analog_keep_per_goggles import A, B, SwitchAdb, nodes_of


def test_d15_keeps_the_guard_of_the_read_in_the_row(tmp_path):
    """D15's second USB look (check(), b00b76a) replaces self._usb from the USB census and drops the guard that
    tinkerglass_guard.present() gave the read (_read_goggles sets self._usb['guard']); the row then is 'installed'
    with its actions instead of 'guard' (usb_off, Remove only). Passes on e201631, fails on b00b76a..HEAD."""
    fin = tr.final('status', 'on_at_power_on', tinkerglass_usb={'now': False, 'at_power_on': False})
    w = trd.World(tmp_path, trd.G3, script={'status': {'final': fin}}, guard=True)
    r = w.api.check()
    assert r['ok'] and w.api._read.get('guard') is True
    assert r['row']['row'] == 'guard' and r['row']['actions'] == ['remove']


def test_d13_a_check_that_reads_the_analog_in_memory_records_analog_seen(tmp_path):
    """D13's fail-closed rule needs `analog_seen` on a PC whose panel saw the analog. A Check that reads the folder
    gone but the analog still running from this power-on (needs_power_cycle true, stock_now false) records nothing
    today (_note_keep only counts states other than not_installed), so a later cut TG_STATE read gives 'today'."""
    w = trd.World(tmp_path, nodes=nodes_of(A), adb=SwitchAdb())
    _status(w, stock_now=False, needs_power_cycle=True)
    assert w.api.check()['ok']
    assert w.api._read.get('needs_power_cycle') is True
    assert w.api._saved.get(an.ANALOG_SEEN) is True


def _world(tmp_path, name):
    p = tmp_path / name
    p.mkdir()
    return trd.World(p, nodes=nodes_of(A), adb=SwitchAdb())


def test_7p_each_in_memory_marker_of_a_check_records_analog_seen_and_a_stock_read_none(tmp_path):
    """Fix 7p: each marker alone (stock_now said false, needs_power_cycle true, tinkerglass USB mode now or at power-on)
    records analog_seen from a not_installed Check; a stock read, a read that leaves the fields out and a read whose
    goggles changed during it record nothing."""
    off = {'now': False, 'at_power_on': False}
    seen = [dict(stock_now=False, needs_power_cycle=False, tinkerglass_usb=off),
            dict(stock_now=True, needs_power_cycle=True, tinkerglass_usb=off),
            dict(stock_now=True, needs_power_cycle=False, tinkerglass_usb={'now': True, 'at_power_on': False}),
            dict(stock_now=True, needs_power_cycle=False, tinkerglass_usb={'now': False, 'at_power_on': True})]
    for i, kw in enumerate(seen):
        w = _world(tmp_path, 'seen%d' % i)
        _status(w, **kw)
        assert w.api.check()['ok'] and w.api._read.get('state') == 'not_installed', kw
        assert w.api._saved.get(an.ANALOG_SEEN) is True, kw
    for i, kw in enumerate([dict(stock_now=True, needs_power_cycle=False, tinkerglass_usb=off),
                            dict(stock_now=None, needs_power_cycle=None, tinkerglass_usb=None)]):
        w = _world(tmp_path, 'stock%d' % i)
        _status(w, **kw)
        assert w.api.check()['ok'] and w.api._read.get('state') == 'not_installed', kw
        assert not w.api._saved.get(an.ANALOG_SEEN), kw
    w = _world(tmp_path, 'changed')
    _status(w, stock_now=False, needs_power_cycle=True)
    _swap_during_the_read(w, nodes_of(B))
    assert w.api.check()['code'] == 'changed' and not w.api._saved.get(an.ANALOG_SEEN)
