"""1.10.1 review fixes (points 1, 4, 5, 6): the N3 start is not refused for OpenN3Display's own staging folder, and
three device-side failure paths no longer strand the goggles or end the run early. Each test fails on the old code."""
import os
import sys
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, 'orchestrator'), os.path.join(ROOT, 'eyepiece-pc')):
    if p not in sys.path:
        sys.path.insert(0, p)

import n3_screen                                   # noqa: E402
from gui import analog, analog_channel as ch       # noqa: E402

TMP_ODJI = ch.MODEL_TMP_ALLOWED_DIRS[0]            # /data/local/tmp/odji
VENDOR = '/vendor/shramko-analog/kept'


def _view(writes):
    chan = {'models': {'e3t_zv300': {'firmwares': {'01.00.0900': {'versions': [{'writes': list(writes)}]}}}}}
    return types.SimpleNamespace(channel=chan)


def _shell_with(product='e3t_zv300', present=()):
    def shell(cmd):
        if 'ro.build.product' in cmd:
            return product + '\n'
        if cmd.startswith('ls -d'):
            return '\n'.join(p for p in present) + '\n'
        return ''
    return shell


def test_point1_odji_staging_folder_is_not_a_kept_install():
    """B-127: an N3 that ran OpenN3Display has /data/local/tmp/odji; it must not be read as 'Analog FPV kept'."""
    view = _view([TMP_ODJI + '/', VENDOR])
    # Both exist on the goggles. Only the /vendor one counts as kept; the odji staging folder is dropped.
    kept = analog.model_kept_on(_shell_with(present=[TMP_ODJI, VENDOR]), view)
    assert kept == [VENDOR]
    # The OpenN3Display-only case (no /vendor install): nothing kept, so the start is not refused.
    assert analog.model_kept_on(_shell_with(present=[TMP_ODJI]), _view([TMP_ODJI + '/'])) == []


class Dev(n3_screen.DevicePort):
    """A fake N3 whose root check, display properties and sockets can be steered."""

    def __init__(self, root=True):
        self._root_ok = root
        self.svc = 'running'
        self.sock = 1
        self.rx = False
        self.t = 0.0
        self.setprops = []
        self.restored = False

    def adb_forward(self, local_port, remote_port):
        return True, ''

    def adb_remove_forward(self, local_port):
        pass

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s

    def shell(self, cmd, timeout=20.0):
        self.t += 0.01
        if cmd.startswith('id; echo DEV') or cmd.startswith('id;echo'):
            return (0, 'uid=0(root)\nDEV=e3t_zv300\n') if self._root_ok else (0, 'uid=2000(shell)\n')
        if cmd == 'setprop dji.glasses_service 0':
            self.setprops.append(0)
            self.svc, self.sock = 'stopped', 0
            return 0, ''
        if cmd == 'setprop dji.glasses_service 1':
            self.setprops.append(1)
            self.svc, self.sock, self.restored = 'running', 1, True
            return 0, ''
        if cmd.startswith('getprop init.svc'):
            return 0, self.svc
        if cmd.startswith('getprop dji.glasses'):
            return 0, '1'
        if cmd.startswith('grep -c 0x1c00'):
            return 0, str(self.sock)
        if cmd.startswith('grep -q 0x1c00'):
            return 0, '0'
        if cmd.startswith('pgrep'):
            return 1, ''
        if cmd.startswith('nohup'):
            self.rx = True
            return 0, ''
        if 'grep -i' in cmd:
            return 0, 'LISTEN' if self.rx else ''
        return 0, ''

    def find_sender(self):
        raise RuntimeError('the sender is not our build (deadbeef), it is not started')


def test_point5_receiver_again_sends_nothing_when_root_is_lost():
    """The cable moved to other goggles during the encoder tests: _receiver_again sends no setprop and gives up."""
    dev = Dev(root=False)
    screen = n3_screen.N3Screen(dev, n3_screen.N3ScreenConfig(), log=lambda _t: None)
    assert screen._receiver_again() is False
    assert dev.setprops == []        # no setprop dji.glasses_service to the wrong goggles


def test_point6_stream_sender_returns_zero_when_the_sender_is_gone():
    """A sender that passed its test but is blocked/removed: stream() must get 0, not an exception, to fall through."""
    dev = Dev()
    screen = n3_screen.N3Screen(dev, n3_screen.N3ScreenConfig(), log=lambda _t: None)
    import threading
    assert screen._stream_sender(n3_screen.SENDER, threading.Event()) == 0


def test_point4_a_failed_old_receiver_stop_still_restores_the_dji_screen():
    """If the old receiver will not die after the pending-restore helper was killed, the DJI screen is brought back."""
    dev = Dev()
    screen = n3_screen.N3Screen(dev, n3_screen.N3ScreenConfig(), log=lambda _t: None)
    screen.run_checks = lambda on_check=lambda *_: None: (True, '')
    screen.sync_receiver = lambda: (True, 'ok')
    screen.verify_device_receiver = lambda: True
    dev.before_change = lambda: ''
    screen.stop_video0_receiver = lambda: False          # the old receiver will not terminate
    ok, _msg = screen.start_receiver()
    assert ok is False
    assert dev.restored is True                          # restore_stock_ui ran instead of leaving the screen off
