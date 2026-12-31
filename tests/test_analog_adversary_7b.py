"""1.7.1 analog lane, stage 7b: the goggles-safety adversary's findings as tests (no goggles, no adb, no network).

Each test names what the panel must never do: let the PC screen run over a live analog session or a Permanent
install, hide the Permanent install after a DJI firmware update, or tell the person something false about what runs
on the goggles. The fakes are the stage-5 ones (tests/test_analog_read.py World): a fake adb, a fake Popen that starts
nothing, the real Runner and AnalogApi.
"""
import json
import re
from pathlib import Path

import pytest

import test_analog_read as trd
import test_analog_runner as tr

REPO = Path(__file__).resolve().parents[1]
EN = json.loads((REPO / 'gui' / 'ui' / 'i18n' / 'en.json').read_text(encoding='utf-8'))
SHELL = (REPO / 'gui' / 'ui' / 'shell.html').read_text(encoding='utf-8')


def _state_line(snap):
    """The panel's state line as gui/ui/shell.html anaStateText builds it for a non-busy state (no step, no
    still_working): the state's own text when the state is in the page's list, else the code text of last_code."""
    m = re.search(r"if \(\[([^\]]*)\]\.indexOf\(s\.state\) >= 0\)", SHELL)
    assert m, 'anaStateText state list not found'
    listed = re.findall(r"'([a-z_]+)'", m.group(1))
    if snap['state'] in listed:
        return EN.get('analog.state.' + snap['state'], '')
    code = snap.get('last_code')
    if not code:
        return ''
    return EN.get('analog.code.' + str(code).split(':')[0]) or EN['analog.code.other'].replace('{code}', str(code))


# -- what the panel tells the person after a verb that worked ----------------------------------------------------------
def test_after_a_try_the_panel_says_running_and_offers_stop(tmp_path):
    w = trd.World(tmp_path)
    w.api.check()
    assert w.api.start(consent=True)['ok']
    w.wait_state('running')
    snap = w.api.status()
    row = snap['row']
    # never "Analog is not on these goggles now" with Try and Keep while the Temporary runs; Stop analog is offered
    assert row['row'] in ('running', 'running_older') and row['primary'] == 'stop', row
    assert 'install' not in row['actions']
    assert _state_line(snap) != EN['analog.code.other'].replace('{code}', 'done'), 'says the Try did not finish'


def test_after_keep_no_try_or_keep_card_is_offered(tmp_path):
    w = trd.World(tmp_path)
    w.api.check()
    assert w.api.install(consent=True)['ok']
    w.wait_state('installed')
    row = w.api.status()['row']
    # Permanent is on the goggles: never the "ready" row ("Analog is not on these goggles now") with Try and Keep
    assert row['row'] not in ('ready', 'ready_older'), row
    assert 'install' not in row['actions'] and 'start' not in row['actions']


def test_after_remove_the_panel_does_not_say_installed(tmp_path):
    w = trd.World(tmp_path)
    w.fp.state = 'on_at_power_on'
    w.pk._installed[w.pk.pkg.sha256] = {'version': 'v0.5.1-alpha', 'key': 'e3t_zv902/38460', 'at': 1,
                                        'writes': ['/vendor/tinkerglass/']}
    w.api.check()
    assert w.api.status()['row']['row'] in ('installed', 'update')
    assert w.api.remove()['ok']
    w.wait_state('removed')
    snap = w.api.status()
    row = snap['row']
    # the remove worked: never "Installed: ANALOG ..." with Remove and the boot switch, never "did not finish"
    assert row['row'] not in ('installed', 'update', 'guard'), row
    assert 'boot_switch' not in row['actions']
    assert _state_line(snap) != EN['analog.code.other'].replace('{code}', 'done'), 'says the Remove did not finish'


# -- two things on the goggles at once -------------------------------------------------------------------------------------
def test_pc_screen_waits_after_a_failed_try_that_left_analog_running(tmp_path):
    # CLI change 5: after `failed` the CLI reads back where the goggles are; here the Temporary is up. A PC screen now
    # restarts adbd, and a tgd started from the adb shell dies with it (analog lead answer 2): the gate stays closed.
    fin = tr.final('try', 'temporary_until_power_off', ok=False, code='failed', text='analog_menu.py failed',
                   stock_now=False, needs_power_cycle=True)
    w = trd.World(tmp_path, script={'try': {'rc': 1, 'final': fin}})
    w.api.check()
    assert w.api.start(consent=True)['ok']
    w.wait_state('error')
    assert w.api.pc_screen_gate() is not None


def test_pc_screen_refused_while_keep_is_installed(tmp_path):
    # docs/wip/train-plan/171-analog-coexist.md section 1: the 1.7.0 PC screen path on Permanent goggles (usb-off, so
    # the tinkerglass guard sees nothing) kills tgd's UI, runs a second one and counts tgd's UI as stock. Until the
    # coexist rules (B or C) are built, the PC screen must not start on goggles the panel knows have Keep.
    w = trd.World(tmp_path)
    w.api.check()
    assert w.api.install(consent=True)['ok']
    w.wait_state('installed')
    assert w.api.pc_screen_gate() is not None

    again = trd.World(tmp_path / 'b')               # another day: the check reads a Permanent install
    again.fp.state = 'on_at_power_on'
    again.api.check()
    assert again.api.status()['row']['row'] in ('installed', 'update')
    assert again.api.pc_screen_gate() is not None


# -- a DJI firmware update after Keep ----------------------------------------------------------------------------------------
def test_firmware_changed_after_keep_is_read_with_the_installing_package(tmp_path):
    # Keep was made on 38460; DJI updated the goggles to a build the channel does not list yet. Contract: maintenance
    # verbs run through the cached package that installed. The panel must still read the goggles and offer Remove.
    w = trd.World(tmp_path, adb=trd.FakeAdb(incremental='38999\r\n'))
    w.fp.state = 'firmware_changed'
    w.pk._installed[w.pk.pkg.sha256] = {'version': 'v0.5.1-alpha', 'key': 'e3t_zv902/38460', 'at': 1,
                                        'writes': ['/vendor/tinkerglass/']}
    w.api.check()
    assert w.fp.verbs == ['status']                 # read-only status through the installing package
    row = w.api.status()['row']
    assert row['row'] == 'firmware_changed' and row['primary'] == 'remove', row


# -- refusals and the lock -------------------------------------------------------------------------------------------------
def test_a_refused_install_leaves_no_unfinished_row(tmp_path):
    # exit 3 (wrong_device, busy, refused, needs_service_mode): the CLI refused before any write
    fin = tr.final('install', None, ok=False, code='wrong_device', text='the adb device is X, not the expected Y',
                   stock_now=None, needs_power_cycle=None, result=None)
    w = trd.World(tmp_path, script={'install': {'rc': 3, 'final': fin, 'state': 'not_installed'}})
    w.api.check()
    assert w.api.install(consent=True)['ok']
    w.wait_state('error')
    w.api.check()
    row = w.api.status()['row']
    assert row['row'] != 'unfinished', 'says "The last install did not finish" when nothing was written'


@pytest.mark.parametrize('alive, held', [(False, False), (True, True)])
def test_the_clis_lock_folder_is_read_by_its_owner_pid(tmp_path, alive, held):
    # analog_cli.py v0.5.1 take_lock: the lock is a FOLDER with an `owner` line; a dead owner is taken over by the CLI
    w = trd.World(tmp_path)
    lock = w.runner.lock_path
    lock.mkdir()
    (lock / 'owner').write_text('analog v0.5.1-alpha try, pid 4321, 2026-12-13 10:00:00\n', encoding='utf-8')
    if alive:
        w.alive.add(4321)
    r = w.api.check()
    assert (r.get('code') == 'lock_held') is held
    assert (lock / 'owner').exists() is held        # a live one is only read; one of a run that is over goes (B-124)
