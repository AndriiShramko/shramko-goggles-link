# SPDX-License-Identifier: AGPL-3.0-or-later
"""B-051: Analog FPV installed and not running, goggles just switched on. The most usual state of such goggles, and every
start (1.7.1 to 1.9.1, six reports from people) ended with "this program cannot tell its state".

The answers below are what a Goggles 3 with firmware 01.00.1600 gives, not what we would like it to give: with their
protection on (enforcing) its policy lets the root shell (`u:r:su:s0`) read /proc/locks, boot_id, /data and /vendor, and
refuses `/sys/fs/selinux/enforce`, /proc/uptime, /data/local/tmp and the processes of `dji_services` (read from the
policy of our own goggles, 25.12.2026). The older tests answered `Enforcing`, which such goggles never say; that is why
they were green. No device is touched here."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import deploy_goggles3 as dg  # noqa: E402
import tg_coexist as tc  # noqa: E402
from test_tg_coexist_detect import STALE, UP, base, run  # noqa: E402
from test_tg_coexist_rule_e import PERMISSIVE_WRITE, TgUnit, enforcing_writes, restore_files, sleeps  # noqa: E402, F401
from test_tg_coexist_uninstall import TgGoggles  # noqa: E402

DENIED = {'sel': "getenforce: Couldn't get enforcing status: Permission denied",
          'enf': 'cat: /sys/fs/selinux/enforce: Permission denied'}
NO_SESSION = {'session': '', 'tgd': [], 'lock': [], 'p_boot': '', 'p_ui': 'running', 't5a': [], 'marker': ''}
# their own UI is a process this shell cannot see while enforcing, so there is no `ui=` line at all
OWN_STATE = dict(NO_SESSION, **DENIED, ui=[], uptime='', self_start=str(int(UP * 100)))
PERMISSIVE = dict(NO_SESSION, ui=['700 tg=0 ours=0 start=100'], self_start=str(int(UP * 100)))


def test_goggles_just_switched_on_are_let_through():
    d, sh, st = run(base(**OWN_STATE))
    assert st['doubt'] == [] and st['sel'] == 'enforcing' and st['uptime'] == pytest.approx(UP)
    assert d == 'today_e' and sh.calls == []


def test_a_session_file_left_from_before_is_let_through_too():
    assert run(base(**dict(OWN_STATE, session=STALE['session'])))[0] == 'today_e'


@pytest.mark.parametrize('over,code', [
    ({'self_start': '6000'}, 'B2b'),                      # one minute after power-on: Permanent may still be coming
    ({'self_start': ''}, 'B3'),                           # no clock at all stays doubt
    ({'p_boot': 'running'}, 'B2b'),
    ({'p_tg': 'running'}, 'B3'),
    ({'p_ui': 'stopped'}, 'B3'),
    ({'tgd': ['500 boot']}, 'B3'),
    ({'tg_check': None}, 'B3'),
    ({'locks_rc': '1'}, 'B3'),
    ({'state_rc': '1'}, 'B3'),
    ({'sel': '', 'enf': ''}, 'B3'),                       # no answer is not a refusal
    ({'sel': 'Permissive'}, 'B3'),                        # two readings that disagree
    ({'enf': '0'}, 'B3'),
])
def test_what_is_still_refused_with_the_protection_on(over, code):
    d, sh, _ = run(base(**dict(OWN_STATE, **over)))
    assert d == code and sh.calls == []


def test_one_reading_refused_and_the_other_enforcing_agree():
    assert tc._sel('Enforcing', DENIED['enf']) == 'enforcing' == tc._sel(DENIED['sel'], '1')


# our own run leaves the goggles permissive until the power-off (rule E): the next Start must work as the first one
def test_second_start_of_the_same_power_on():
    assert run(base(**PERMISSIVE))[0] == 'today_p'


def test_a_round_after_a_lost_cable_finds_our_own_screen_program():
    assert run(base(**dict(PERMISSIVE, p_ui='stopped', ui=['800 tg=0 ours=1 start=900'])))[0] == 'today_p'


@pytest.mark.parametrize('over', [
    {'tgd': ['500 other']}, {'ui': ['700 tg=1 ours=0 start=100']}, {'p_tg': 'running'}, {'p_tg': 'restarting'},
    {'p_boot': 'stopping'}, {'p_ui': 'stopped', 'ui': []}, {'state_rc': '1'}, {'locks_rc': '1'}, {'boot_id': ''}])
def test_permissive_with_anything_of_theirs_or_unread_stays_refused(over):
    assert run(base(**dict(PERMISSIVE, **over)))[0] == 'B3'


@pytest.mark.parametrize('closed', [False, True])
def test_start_stop_start_from_a_fresh_power_on(closed):
    """The person's case to its end: the picture's receiver is installed and started, twice in one power-on."""
    adb = TgUnit(base(**OWN_STATE), closed=closed)
    lines, warns = [], []
    dg.deploy(adb, log=lines.append, warn=warns.append)
    assert any('decision today_e (session none, enforcing)' in s for s in lines)
    assert adb.devmem_writes() == [PERMISSIVE_WRITE] and adb.watchdog == 'watching'
    assert dg.stop_receiver(adb, log=lines.append, warn=warns.append) != 'left'

    adb.tg = base(**PERMISSIVE)                 # what the same goggles answer now
    dg.new_run()
    tc.new_run()
    del lines[:]
    dg.deploy(adb, log=lines.append, warn=warns.append)
    assert any('decision today_p (session none, permissive)' in s for s in lines)
    assert dg.stop_receiver(adb, log=lines.append, warn=warns.append) != 'left'
    assert adb.devmem_writes() == [PERMISSIVE_WRITE]        # once per power-on; nothing sets it back (rule E)
    assert enforcing_writes(adb) == [] and restore_files(adb) == []
    assert 'RECOVERY' not in '\n'.join(lines + warns)


# what a Try of Analog FPV leaves after the power-off (our goggles, 14.12.2026): the folder, empty, without its program;
# /data/tinkerglass with or without its state folder
LEFT = {'t1': '0', 't1dir': '1', 'armed': '0'}


@pytest.mark.parametrize('state_rc', ['0', '1'])
@pytest.mark.parametrize('own,code', [(OWN_STATE, 'today_e'), (PERMISSIVE, 'today_p')])
def test_the_empty_folder_of_an_earlier_try_does_not_stop_the_pc_screen(own, code, state_rc):
    d, sh, st = run(base(**dict(own, **LEFT, state_rc=state_rc, t5d=[], t5d_rc='unread')))
    assert d == code and sh.calls == [] and st['installed'] is None        # still "installed" for rule E


@pytest.mark.parametrize('over', [{'tgd': ['500 start']}, {'tgd': ['500 other']}, {'analog_view': '901'},
                                  {'ui': ['700 tg=1 ours=0 start=100']}, {'t1': None}, {'boot_id': ''}])
def test_a_try_that_still_runs_is_refused_whatever_its_folder_says(over):
    assert run(base(**dict(PERMISSIVE, **LEFT, **over)) if 't1' not in over
               else base(**dict(PERMISSIVE, **dict(LEFT, **over))))[0] == 'B3'


def test_start_beside_the_empty_folder_reaches_the_picture():
    adb = TgUnit(base(**dict(OWN_STATE, **LEFT, state_rc='1')), closed=True)
    lines, warns = [], []
    dg.deploy(adb, log=lines.append, warn=warns.append)
    assert any('left its folder without its program: decision today_e' in s for s in lines) and adb.watchdog == 'watching'
    assert dg.stop_receiver(adb, log=lines.append, warn=warns.append) != 'left'
    assert enforcing_writes(adb) == [] and dg.SESSION['tg_installed'] is True


def test_a_refusal_says_in_the_log_what_was_not_read():
    adb = TgUnit(base(**dict(OWN_STATE, state_rc='1', self_start='')))
    lines = []
    with pytest.raises(dg.TgRefused):
        dg.coexist_gate(adb, log=lines.append, wd_sha='a' * 64)
    assert lines == ['      tinkerglass found: decision B3 (session none, enforcing; not read: uptime, state)']


# Review of the first version of this change (25.12.2026)
def test_an_installer_that_holds_vendor_or_runs_without_a_session_is_refused():
    held = dict(vendor_ino='77', lock=['1: FLOCK  ADVISORY  WRITE 900 fd:00:77 0 EOF'])
    for own in (OWN_STATE, PERMISSIVE):
        for left in ({}, LEFT):
            assert run(base(**dict(own, **left, **held)))[0] == 'B10'
            assert run(base(**dict(own, **left, tgd=['500 other'])))[0] == 'B3'


def test_a_start_that_fails_beside_analog_on_permissive_goggles_ends_its_watchdog():
    # no SELinux write in this process (an earlier run left permissive, rule E), yet the watchdog was started
    adb = TgGoggles(base(**PERMISSIVE), vendor_rw='REFUSED_B10\n', closed=True, permissive=True)
    with pytest.raises(tc.TgRefused):
        dg.deploy(adb, log=lambda *a: None, warn=lambda *a: None)
    assert not dg.SESSION['selinux_wrote'] and dg.WD_STOP in adb.calls and adb.watchdog != 'watching'


@pytest.mark.parametrize('own,permissive,closed', [(PERMISSIVE, True, True), (PERMISSIVE, True, False), (OWN_STATE, False, True)])
def test_uninstall_beside_analog_takes_the_watchdogs_files_too(own, permissive, closed):
    adb = TgGoggles(base(**own), permissive=permissive, closed=closed, vendor_files=True)
    lines = []
    dg.uninstall(adb, log=lines.append)
    assert any('rm -f' in c and 'natartos_watchdog.sh' in c and 'natartos_watchdog.log' in c for c in adb.calls)
    assert not any('it removes them itself' in ln for ln in lines) and enforcing_writes(adb) == []


def test_the_first_minutes_after_power_on_are_waited_for_an_installed_analog_only():
    early = dict(self_start='4500')
    assert run(base(**dict(OWN_STATE, **early)))[0] == 'B2b'
    assert run(base(**dict(OWN_STATE, **LEFT, **early)))[0] == 'today_e'       # nothing there that could start
    assert run(base(**dict(OWN_STATE, **LEFT, **early, p_boot='running')))[0] == 'B2b'
