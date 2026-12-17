# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stage 7r fix (lane 171-analog, D19 regression): a Check decides its guard from the USB list and
tinkerglass_guard.present() as they are now, never from the guard an earlier read left in the row. No adb, no goggles."""
import test_analog_read as trd
import test_analog_runner as tr
from test_analog_keep_per_goggles import A, SwitchAdb, nodes_of


def _guard_world(tmp_path):
    fin = tr.final('status', 'on_at_power_on', tinkerglass_usb={'now': False, 'at_power_on': False})
    return trd.World(tmp_path, nodes=nodes_of(A), adb=SwitchAdb(), script={'status': {'final': fin}}, guard=True)


def test_7r_replug_of_the_same_goggles_after_usb_mode_off_asks_the_guard_again(tmp_path):
    w = _guard_world(tmp_path)
    assert w.api.check()['row']['row'] == 'guard'
    w.guard = False                     # USB mode off, the same goggles unplugged and plugged back in
    w.nodes = []
    assert w.api.open()['row']['row'] != 'guard'
    w.nodes = nodes_of(A)
    # 172-c M1: the read from before the replug was dropped when the goggles left USB: Check first, never Start
    assert w.api.open()['row']['row'] == 'goggles3'
    asked = []
    w.api._guard = lambda: asked.append(1) or w.guard
    r = w.api.check()
    assert asked == [1]                 # the new read asked tinkerglass_guard.present() itself
    assert r['ok'] and w.api._read.get('guard') is False
    assert r['row']['row'] != 'guard' and r['row'].get('primary') != 'usb_off'


def test_7r_a_guard_check_on_the_same_goggles_still_says_guard(tmp_path):
    w = _guard_world(tmp_path)
    assert w.api.check()['row']['row'] == 'guard'
    r = w.api.check()                   # USB mode still on: the fresh read finds the guard again
    assert w.api._read.get('guard') is True
    assert r['row']['row'] == 'guard' and r['row']['primary'] == 'usb_off' and r['row']['actions'] == ['remove']
