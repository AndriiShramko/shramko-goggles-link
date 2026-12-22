"""Adversary tests of lane 171-multi-panel (review of b4197d3..96e4677): ways the Analog FPV panel could still send
service mode / DUML / adb to goggles other than the ones it checked. Each test FAILS on 96e4677 and names the fix.

ADV-1 (major): Update step 2 (`AnalogApi._await_power_cycle`) raises service mode on whatever Goggles 3 is on USB
after the power cycle. With no row chosen on the Goggles screen `usb_facts` takes "the only Goggles 3", so another
pair of Goggles 3 plugged in while the first one was off gets `_reach_chosen` (the pinned reach: DUML service-mode
switch) BEFORE `_spawn_checked` compares its bus key with the one the Update's read was made on. The install is then
refused ('changed'), but the service-mode switch already went to goggles nobody checked.
Fix: before `_reach_chosen` in `_await_power_cycle` require bus_key(self._bus) == self._read['bus_key'] (not None),
or let the wait loop treat goggles under another bus key as "not back yet".

No goggles, no adb, no network: the fakes of tests/test_analog_read.py and the Update world of test_analog_wiring.py.
"""
import os
import time

import pytest

import test_analog_read as tar
from analog import panel as an
from test_analog_wiring import _installed_world

G3_BUS = 'Goggles3-753XN9N702FSPF'
OTHER_BUS = 'Goggles3-SECONDPAIR01'
OTHER_ID = 'USB\\VID_2CA3&PID_0020\\G3B'
# another pair of Goggles 3 as it comes back after switching on: stock mode (bulk MI_04), or already in ADB mode
OTHER_G3_STOCK = [tar.node(OTHER_ID, OTHER_BUS), tar.node(OTHER_ID + '&MI_04', mi=4, parent=OTHER_ID)]
OTHER_G3_ADB = [tar.node(OTHER_ID, OTHER_BUS), tar.node(OTHER_ID + '&MI_00', mi=0, parent=OTHER_ID)]


@pytest.mark.parametrize('other, adb_up', [(OTHER_G3_STOCK, False), (OTHER_G3_ADB, True)], ids=['stock', 'adb'])
def test_adv1_update_step2_never_raises_service_mode_on_other_goggles3(tmp_path, monkeypatch, other, adb_up):
    monkeypatch.setattr(an, 'POLL_S', 0.005)
    monkeypatch.delenv(an.GOGGLES_ENV, raising=False)
    w = _installed_world(tmp_path)
    pins = []
    w.api._reach = lambda adb: pins.append(os.environ.get(an.GOGGLES_ENV))
    r = w.api.check()                                   # no row chosen on the Goggles screen: the only Goggles 3
    assert r['row']['row'] == 'update' and pins == [G3_BUS]
    assert w.api.update(consent=True)['ok']
    w.wait_state('power_cycle')
    w.adb.is_online = False
    w.nodes = []                                        # the checked goggles are switched off ...
    time.sleep(0.05)
    w.adb.is_online = adb_up
    w.nodes = list(other)                               # ... and another pair of Goggles 3 comes on USB instead
    w.wait_state('error', 'installed', 'idle', 'removed')
    assert 'install' not in w.fp.verbs                  # holds on 96e4677 too: _spawn_checked refuses 'changed'
    # the device-safety rule: service mode only to the goggles the Update's read was made on
    assert pins == [G3_BUS], 'service mode was raised on %s, not the checked goggles' % pins[1:]
