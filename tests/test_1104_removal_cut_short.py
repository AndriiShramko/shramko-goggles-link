# SPDX-License-Identifier: AGPL-3.0-or-later
"""1.10.4: Stop during "Remove from the goggles" beside Analog FPV. The window's Stop is an asynchronous KeyboardInterrupt: it
lands after the adb command that runs now. On this path no watchdog of ours sets anything back, so /vendor can stay writable and
the goggles' own screen off, while the window said "Stopped. The goggles are back to their own state". Fakes only."""
import pytest

import deploy_goggles3 as dg
import notices
import shramko_goggles_link as sl
import tg_coexist as tc
from gui import stream
from test_fix_tmp_order import fresh
from test_tg_coexist_rule_e import OWNER
from test_tg_coexist_uninstall import VENDOR_RW_HEAD, TgGoggles


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.delenv('SHRAMKO_SELINUX_SCAN', raising=False)
    monkeypatch.setattr(dg, 'SESSION', dict(fresh(), stop_doubt=''))
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT power-cycle')
    monkeypatch.setattr(tc.LOCK, 'held', True)
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)
    monkeypatch.setitem(sl.FB, 'stop_open', False)
    monkeypatch.setitem(sl.FB, 'stop_doubt', '')


class Stopped(TgGoggles):
    """Goggles on which the person's Stop lands right after the first command that holds `at`."""

    def __init__(self, at):
        super().__init__(OWNER, permissive=True, closed=False, vendor_files=True)
        self.at, self.after = at, []

    def shell(self, cmd, check=False, timeout=60):
        if self.at is None:
            self.after.append(cmd)
        out = super().shell(cmd, check, timeout)
        if cmd.startswith(VENDOR_RW_HEAD):              # the fake answers this command by a script: do what it does
            self.mount_state = self.mount_state.replace('(ro,', '(rw,')
        if self.at and self.at in cmd:
            self.at = None
            raise KeyboardInterrupt
        return out

    def vendor(self):
        return 'rw' if '(rw,' in next(ln for ln in self.mount_state.splitlines() if '/vendor' in ln) else 'ro'


def last_words(adb, monkeypatch):
    """What the window ends with: its session core over the real removal, then own_end (the removal's own words)."""
    monkeypatch.setattr(sl, 'main', lambda options, hooks: dg.uninstall(adb, log=lambda s: None))
    for name in ('keys_stop', 'set_phase', 'feedback_end'):
        monkeypatch.setattr(sl, name, lambda *a: None)
    events = stream.Events(type('S', (), {'_emit': lambda *a: None})(), 'uninstall')
    code, text = stream.LauncherCore(launcher=sl).run(['--uninstall'], events)
    return stream.own_end(events, 'uninstall', code, text)


@pytest.mark.parametrize('at', [VENDOR_RW_HEAD, 'rm -f /vendor/natartos/', 'mount -o remount,ro', 'kill 901', 'pkill -9'])
def test_the_window_says_to_switch_the_goggles_off_and_on(at, monkeypatch):
    adb = Stopped(at)
    if at == 'kill 901':        # our receiver still runs from a cut run: its screen program was ended, theirs is not started yet
        adb.ui.update(svc='stopped', stock=[], ours=['901'], loop=['900'])
    assert last_words(adb, monkeypatch) == (1, stream.STOP_UNCONFIRMED_TEXT)
    assert adb.at is None and 'Switch the goggles off and on' in stream.STOP_UNCONFIRMED_TEXT
    if at == VENDOR_RW_HEAD:    # what the words are for; nothing is set back blindly: their installer may hold /vendor
        assert adb.vendor() == 'rw' and adb.after == []
    if at == 'kill 901':
        assert adb.ui['svc'] == 'stopped' and 'start dji_glasses' not in adb.calls


def test_a_removal_that_was_not_stopped_leaves_no_doubt(monkeypatch):
    adb = Stopped('no such command')
    lines = []
    dg.uninstall(adb, log=lines.append)
    assert sl.stop_unconfirmed() == '' and adb.vendor() == 'ro' and not adb.vendor_files


def test_a_stop_before_the_removal_began_keeps_todays_words(monkeypatch):
    adb = Stopped('D=/data/tinkerglass;')           # the read-only question about Analog FPV: nothing was changed yet
    code, text = last_words(adb, monkeypatch)
    assert (code, text) == (0, stream.texts.UNINSTALL_STOPPED_TEXT)
