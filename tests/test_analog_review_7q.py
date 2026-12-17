# SPDX-License-Identifier: AGPL-3.0-or-later
"""Review 7q (lane 171-analog, D19): the read's guard is kept only while it is true now. The person switches
tinkerglass' USB mode off (same goggles, same bus key) and Checks again: the new read asks tinkerglass_guard again
and the row leaves 'guard'. No adb, no goggles."""
import test_analog_read as trd
import test_analog_runner as tr
from test_analog_keep_per_goggles import A, SwitchAdb, nodes_of


def test_review_7q_a_check_after_usb_mode_off_clears_the_guard(tmp_path):
    fin = tr.final('status', 'on_at_power_on', tinkerglass_usb={'now': False, 'at_power_on': False})
    w = trd.World(tmp_path, nodes=nodes_of(A), adb=SwitchAdb(), script={'status': {'final': fin}}, guard=True)
    r = w.api.check()
    assert r['ok'] and r['row']['row'] == 'guard'
    w.guard = False                     # USB mode off on the same goggles; the USB list never showed it
    r = w.api.check()
    assert r['ok'] and w.api._read.get('guard') is False
    assert not w.api._usb.get('guard')
    assert r['row']['row'] != 'guard'
