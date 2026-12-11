"""The DJI stock screen must come back after an N3 stream stops, on all three stop paths. The correct
sequence is: busybox pkill -9 eyepiece_bridge WITHOUT -f (with -f the pattern matches the stop shell's
own command line and it kills itself before the next step), then `start dji_glasses`, then a
`getprop init.svc.dji_glasses` check that warns the user to power-cycle when the screen did not return.

  (a) Ctrl+C and (c) closing the window both run shramko_goggles_link.n3_restore_stock: the finally of
      n3_video and the deadman request_stop callback both call it, so its one command covers both paths.
  (b) --stop runs the detached device script n3_adb.STOP_REVERT_SH.

No goggles, no adb, no network here: only the generated shell text and the warn behaviour are checked.
Goggles-path behaviour itself is NOT live-verified (needs an N3 tester).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import n3_adb                      # noqa: E402
import shramko_goggles_link as sl  # noqa: E402


class FakeAdb:
    """Records the shell command n3_restore_stock sends; answers getprop with a canned state."""

    def __init__(self, dji_state='running'):
        self.commands = []
        self._state = dji_state

    def shell(self, cmd, timeout=None):
        self.commands.append(cmd)
        return 'init.svc.dji_glasses]: [%s]' % self._state if 'getprop' in cmd else ''


def _assert_in_order(text, *parts):
    last = -1
    for part in parts:
        idx = text.find(part, last + 1)
        assert idx > last, 'expected %r after position %d in:\n%s' % (part, last, text)
        last = idx


def test_ctrlc_and_close_paths_send_pkill_then_start_then_getprop():
    """(a) Ctrl+C / (c) window close: both go through n3_restore_stock, which must emit the sequence."""
    adb = FakeAdb(dji_state='running')
    assert sl.n3_restore_stock(adb, log=lambda _m: None) is True
    assert len(adb.commands) == 1
    cmd = adb.commands[0]
    _assert_in_order(cmd, 'busybox pkill -9 eyepiece_bridge', 'start dji_glasses',
                     'getprop init.svc.dji_glasses')
    before_start = cmd.split('start dji_glasses')[0]
    assert '-f' not in before_start    # the bridge kill must NOT use -f


def test_restore_warns_to_power_cycle_when_screen_did_not_return():
    adb = FakeAdb(dji_state='stopped')
    messages = []
    assert sl.n3_restore_stock(adb, log=messages.append) is False
    assert any('off and on' in m for m in messages)


def test_stop_path_device_script_restores_in_order():
    """(b) --stop: the detached STOP_REVERT_SH must restore the screen in the same order."""
    script = n3_adb.STOP_REVERT_SH
    _assert_in_order(script, 'busybox pkill -9 eyepiece_bridge', 'start dji_glasses',
                     'getprop init.svc.dji_glasses')
    # The bridge kill (unlike the intentional 'nc -l' listener kill earlier) must not use -f.
    assert 'pkill -9 -f eyepiece_bridge' not in script
    assert "pkill -9 -f 'eyepiece_bridge'" not in script
