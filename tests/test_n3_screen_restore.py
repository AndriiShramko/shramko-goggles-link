"""The DJI screen must come back after an N3 stream stops, on all stop paths. The N3 picture path is
now OpenN3Display's (orchestrator/n3_video0.py): the receiver is `n3_video0_rx`, and the DJI screen is
restored OpenN3Display's way (`setprop dji.glasses_service 1`), not the old eyepiece_bridge / start.

  (a) Ctrl+C and (c) closing the window both end n3_video0.run, whose finally calls
      n3_video0.restore_stock_ui over the stock-RNDIS root command channel: SIGKILL the receiver,
      setprop dji.glasses_service 1, remove the receiver + its log. The receiver also restores the DJI
      screen by itself if the PC link drops (OpenN3Display --no-restore-ui is off by default).
  (b) --stop runs the detached device script n3_adb.STOP_REVERT_SH, which must do the same.

No goggles, no adb, no network here: only the generated commands and the warn behaviour are checked.
Goggles-path behaviour itself is NOT live-verified (needs an N3 tester).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "orchestrator"))

import n3_adb                      # noqa: E402
import n3_video0                   # noqa: E402


def _assert_in_order(text, *parts):
    last = -1
    for part in parts:
        idx = text.find(part, last + 1)
        assert idx > last, 'expected %r after position %d in:\n%s' % (part, last, text)
        last = idx


def test_restore_stock_ui_kills_the_receiver_and_restores_the_screen():
    """(a) Ctrl+C / (c) window close: restore_stock_ui issues the OpenN3Display restore over the channel."""
    sent = []

    def shot(cmd):
        sent.append(cmd)
        return 'running' if 'getprop' in cmd else ''

    assert n3_video0.restore_stock_ui(shot, log=lambda _m: None) is True
    joined = '\n'.join(sent)
    # Lead decision 4 (review 39): the receiver is killed by its FULL PATH, never a bare process name.
    assert ('pkill -9 -f %s' % n3_video0.DEVICE_RX) in joined
    assert 'pkill -9 -x n3_video0_rx' not in joined
    assert 'setprop dji.glasses_service 1' in joined
    assert ('rm -rf %s' % n3_video0.DEVICE_SCRATCH) in joined    # only our own folder, nothing left behind
    assert 'eyepiece_bridge' not in joined and 'odji' not in joined


def test_restore_warns_to_power_cycle_when_the_screen_did_not_return():
    messages = []

    def shot(cmd):
        return 'stopped' if 'getprop' in cmd else ''

    assert n3_video0.restore_stock_ui(shot, log=messages.append) is False
    assert any('off and on' in m for m in messages)


def test_stop_path_device_script_restores_the_openn3display_way():
    """(b) --stop: the detached STOP_REVERT_SH must stop the receiver and restore the screen in order."""
    script = n3_adb.STOP_REVERT_SH
    _assert_in_order(script, 'pkill -9 -f $D/shramko-n3/n3_video0_rx', 'setprop dji.glasses_service 1',
                     'getprop init.svc.dji_glasses')
    assert 'eyepiece_bridge' not in script
    assert 'start dji_glasses' not in script
