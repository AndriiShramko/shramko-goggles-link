# SPDX-License-Identifier: AGPL-3.0-or-later
"""Goggles-safety adversary on the code of lane 171-coexist (f87cb7b..60bc281): stage C1a, C1b part 1, C2a.

Every test here states what must hold on goggles with tinkerglass' Analog FPV; each one fails on the bad behaviour.
Each one was a strict xfail on 60bc281; the review fix stage fixed them all and dropped the markers. No adb, no goggles."""
import pytest

import deploy_goggles3 as dg
import tg_coexist as tc
from test_tg_coexist_detect import base
from test_tg_coexist_handover import SES, Clock, UiAdb, stock_from


@pytest.fixture(autouse=True)
def _fresh_rule_r():
    tc.RULE_R.update(asked=False, ram=None)
    yield
    tc.RULE_R.update(asked=False, ram=None)


def tg_ui_until(t_end, pid=600):
    """tinkerglass' own UI (maps /vendor/tinkerglass), started long ago, still running before t_end."""
    return lambda t: [f'{pid} tg=1 ours=0 start=10000'] if t < t_end else []


def both(*uis):
    return lambda t: [u for f in uis for u in f(t)]


# -- 1. step 5: one UI only (design section 3, C order step 5; independent review of 6f52fc6, major) --------------
def test_after_stop_never_accepts_a_stock_ui_beside_tinkerglass_ui():
    clk, ses = Clock(), {'tg_paused': True}
    adb = UiAdb(clk, both(tg_ui_until(10 ** 6), stock_from(3)))
    with pytest.raises(tc.TgRefused) as e:          # the modded UI never went: B9, inject.sh never runs
        tc.after_stop(adb, log=lambda *_: None, clock=clk, session=ses)
    assert e.value.code == 'B9'


def test_after_stop_waits_until_tinkerglass_ui_is_gone():
    clk = Clock()
    adb = UiAdb(clk, both(tg_ui_until(30), stock_from(3)))
    assert tc.after_stop(adb, log=lambda *_: None, clock=clk, session={}) == '700'
    assert clk.t >= 30


def test_after_stop_never_accepts_two_stock_uis():
    clk = Clock()
    adb = UiAdb(clk, both(stock_from(3), stock_from(3, pid=701)))
    with pytest.raises(tc.TgRefused) as e:
        tc.after_stop(adb, log=lambda *_: None, clock=clk, session={})
    assert e.value.code == 'B9'


# -- 2. rule R: one `tgd status` per run, never an answer of another session (stale status) ----------------------
class Once:
    def __init__(self, out):
        self.out, self.calls = out, []

    def shell(self, cmd, timeout=60):
        self.calls.append(cmd)
        if isinstance(self.out, Exception):
            raise self.out
        return self.out


@pytest.mark.parametrize('first', ['ram=true\n', OSError('adb gone')], ids=['ram_true', 'no_answer'])
def test_rule_r_never_reuses_another_sessions_answer(first):
    st1 = tc.parse_tg_state(base())
    tc.tg_status_ram(Once(first), st1)
    ses2 = 'mode=boot tgd=501 ui=600 started=9 healthy=1 dir=v1'      # next power-on, another tgd
    st2 = tc.parse_tg_state(base(boot_id='b00t-2', tgd=['501 boot'], session=ses2))
    a2 = Once('ram=false\n')
    assert tc.tg_status_ram(a2, st2) is False and a2.calls == [tc.TGD_STATUS]


# -- 3. texts: a refusal never names a cause that is not there ---------------------------------------------------
class StateAdb:
    def __init__(self, text):
        self.text, self.calls = text, []

    def shell(self, cmd, timeout=60):
        self.calls.append(cmd)
        if cmd == tc.TG_STATE:
            return self.text
        if cmd == tc.TGD_STATUS:
            return 'ram=false\n'
        raise AssertionError('not a read of the coexist gate: %r' % cmd)


@pytest.fixture
def session(monkeypatch):
    for k in ('tg_installed', 'selinux_owner', 'tg_paused'):
        monkeypatch.setitem(dg.SESSION, k, dg.SESSION.get(k))
    return dg.SESSION


def test_gate_without_this_runs_lock_does_not_blame_another_program(session, monkeypatch):
    monkeypatch.setattr(tc.LOCK, 'held', False)
    adb = StateAdb(base())
    with pytest.raises(tc.TgRefused) as e:
        dg.coexist_gate(adb, log=lambda *_: None, wd_sha='a' * 64)
    assert adb.calls == [tc.TG_STATE]                   # zero writes, no `tgd status` (this part holds today)
    assert 'Another program' not in e.value.text and 'Another Shramko' not in e.value.text


def test_refusal_after_this_run_paused_analog_never_says_nothing_changed(session, monkeypatch):
    monkeypatch.setattr(tc.LOCK, 'held', True)
    session['tg_paused'] = True                         # round 1 of this run sent `tgd stop`
    st = base(marker='b00t-1 ' + SES, tgd=[], lock=[], ui=['700 tg=0 ours=0 start=100'], p_ui='running',
              sel='Enforcing', enf='1')                 # rule 3: our marker, no live session, enforcing: B3
    with pytest.raises(tc.TgRefused) as e:
        dg.coexist_gate(StateAdb(st), log=lambda *_: None, wd_sha='a' * 64)
    assert 'Nothing was changed' not in e.value.text


# -- 4. the stop hook after a zero-write refusal: never a second UI beside tinkerglass' UI ------------------------
class UiModel:
    """dji_glasses 600 maps /vendor/tinkerglass (tgd's UI); init's dji_glasses service is stopped (tgd stopped it)."""

    def __init__(self):
        self.calls = []

    def shell(self, cmd, timeout=60):
        self.calls.append(cmd)
        if 'pidof dji_glasses' in cmd:
            kind = 'foreign' if 'tinkerglass' in cmd else 'stock'     # a read that cannot tell sees it as stock
            return f'svc=stopped\n{kind}=600\n'
        return ''


def test_stop_hook_never_starts_a_second_ui_beside_tinkerglass(monkeypatch):
    monkeypatch.setattr(dg.time, 'sleep', lambda *_: None)
    adb = UiModel()
    dg.restore_stock_ui(adb, log=lambda *_: None, warn=lambda *_: None)
    assert not [c for c in adb.calls if 'start dji_glasses' in c or 'kill' in c and '600' in c]
