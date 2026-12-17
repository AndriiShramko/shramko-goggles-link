# SPDX-License-Identifier: AGPL-3.0-or-later
"""D20 (lead decisions 14.12 night, review r2 7qb, probe P6): when the read is ok and tinkerglass' guard is true, the
row is 'guard' whatever the read's state; USB off, plus Remove only when the analog is installed; never start, install,
update or boot_switch. No adb, no goggles."""
import pytest

import test_analog_read as trd
import test_analog_runner as tr
from gui import analog as an
from gui import analog_runner as ar
from test_analog_keep_per_goggles import A, SwitchAdb, nodes_of

NEVER = ('start', 'install', 'update', 'boot_switch', 'try')
NOT_RUNNING = [s for s in ar.STATES if s != 'temporary_until_power_off']


def _facts(state, **read):
    r = {'ok': True, 'known': True, 'main_fw': True, 'state': state, 'ours': True,
         'main': {'version': 'v0.5.1-alpha', 'cards': ['temporary', 'permanent']}}
    r.update(read)
    return {'usb': 'goggles3', 'guard': True, 'channel_present': True, 'install_allowed': True, 'read': r}


@pytest.mark.parametrize('state', NOT_RUNNING)
def test_d20_guard_row_whatever_the_read_state(state):
    row = an.choose_row(_facts(state))
    assert row['row'] == 'guard' and row['primary'] == 'usb_off', (state, row)
    assert not set(row['actions']) & set(NEVER), (state, row)
    # Remove stays for an installed analog and for firmware_changed (DJI updated the firmware after Keep; review 2j)
    want = ['remove'] if state in ar.INSTALLED_STATES or state == 'firmware_changed' else []
    assert row['actions'] == want, (state, row)


def test_d20_not_installed_on_guard_goggles_offers_no_start_or_install():
    row = an.choose_row(_facts('not_installed'))
    assert row['row'] == 'guard' and row['actions'] == []


@pytest.mark.parametrize('read', [{'known': False, 'incremental': '99999'}, {'main_fw': False}])
def test_d20_unknown_or_older_firmware_on_guard_goggles_is_still_guard(read):
    row = an.choose_row(_facts('not_installed', **read))
    assert row['row'] == 'guard' and row['actions'] == []


def test_d20_no_channel_on_guard_goggles_is_still_guard():
    f = _facts('on_at_power_on')
    f['channel_present'] = False
    row = an.choose_row(f)
    assert row['row'] == 'guard' and row['actions'] == ['remove']


def test_d20_without_the_guard_not_installed_is_ready():
    f = _facts('not_installed')
    f['guard'] = False
    assert an.choose_row(f)['row'] == 'ready'


def test_d20_check_on_guard_goggles_with_nothing_installed(tmp_path):
    fin = tr.final('status', 'not_installed', tinkerglass_usb={'now': False, 'at_power_on': False})
    w = trd.World(tmp_path, nodes=nodes_of(A), adb=SwitchAdb(), script={'status': {'final': fin}}, guard=True)
    r = w.api.check()
    assert r['ok'], r
    assert r['row']['row'] == 'guard' and r['row']['primary'] == 'usb_off' and r['row']['actions'] == [], r['row']
