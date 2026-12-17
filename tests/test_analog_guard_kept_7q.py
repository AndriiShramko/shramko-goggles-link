# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stage 7q (lane 171-analog, D19): the guard the read took survives every later USB look while the bus key is the
same; goggles swapped in between carry nothing over. No adb, no goggles."""
import test_analog_read as trd
import test_analog_runner as tr
from test_analog_keep_per_goggles import A, B, SwitchAdb, nodes_of


def _guard_world(tmp_path):
    fin = tr.final('status', 'on_at_power_on', tinkerglass_usb={'now': False, 'at_power_on': False})
    return trd.World(tmp_path, nodes=nodes_of(A), adb=SwitchAdb(), script={'status': {'final': fin}}, guard=True)


def test_d19_open_after_a_check_on_guard_goggles_keeps_the_row_guard(tmp_path):
    w = _guard_world(tmp_path)
    r = w.api.check()
    assert r['ok'] and r['row']['row'] == 'guard'
    r = w.api.open()
    assert r['row']['row'] == 'guard' and r['row']['actions'] == ['remove']


def test_d19_the_look_of_a_spawned_check_keeps_the_guard_in_one_place(tmp_path):
    w = _guard_world(tmp_path)
    assert w.api.check()['ok']
    w.api._look_usb()
    assert w.api._usb.get('guard') is True
    assert w.api.snapshot()['row']['row'] == 'guard'


def test_d19_swapped_goggles_do_not_inherit_the_old_guard(tmp_path):
    w = _guard_world(tmp_path)
    assert w.api.check()['row']['row'] == 'guard'
    w.nodes = nodes_of(B)
    w.api._guard = lambda: False
    w.api.open()
    assert not w.api._usb.get('guard')
    assert w.api.snapshot()['row']['row'] != 'guard'
