# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lane 171-coexist, fix stage after the review of f87cb7b..11b82fc: one UI after the stop (B9 beside a second UI),
rule R per session and per run, analog.conf absent vs unreadable, both SELinux readings, lock L takeover by rename,
the honest text without lock L, no "Nothing was changed" after a pause, the per-run reset. No adb, no goggles."""
import inspect
import re
import subprocess

import pytest

import deploy_goggles3 as dg
import shramko_goggles_link as sgl
import tg_coexist as tc
from test_tg_coexist_detect import base, posix_sh
from test_tg_coexist_handover import Clock, Goggles, UiAdb, c_state, stock_from, yes

SH = posix_sh()
needs_sh = pytest.mark.skipif(SH is None, reason='no POSIX shell here')
WD = 'a' * 64


@pytest.fixture(autouse=True)
def _fresh():
    tc.new_run() if hasattr(tc, 'new_run') else tc.RULE_R.update(asked=False, ram=None)
    saved = dict(dg.SESSION)
    yield
    dg.SESSION.clear()
    dg.SESSION.update(saved)
    tc.RULE_R.update(asked=False, ram=None, key=None)


def tg_ui(pid=600):
    return lambda t: [f'{pid} tg=1 ours=0 start=10000']


def both(*uis):
    return lambda t: [u for f in uis for u in f(t)]


# -- step 5: exactly one UI, of neither tree, >= 20 s old ------------------------------------------------------------
def test_old_stock_ui_beside_tinkerglass_ui_is_b9_and_inject_never_sent():
    clk = Clock()
    adb = UiAdb(clk, both(tg_ui(), stock_from(-25)))         # the probe: a stock UI 25 s old and tgd's UI
    with pytest.raises(tc.TgRefused) as e:
        tc.after_stop(adb, log=lambda *_: None, clock=clk, session={})
    assert e.value.code == 'B9' and set(adb.calls) == {tc.UI_AFTER} and clk.t >= tc.UI_BOUND_S


def test_a_second_ui_after_one_was_seen_keeps_waiting():
    clk = Clock()                                           # one stock UI at t=0, a second from t=4, radio late
    adb = UiAdb(clk, both(stock_from(-25), stock_from(4, pid=701)), sdrs=lambda t: 'stopped')
    with pytest.raises(tc.TgRefused) as e:
        tc.after_stop(adb, log=lambda *_: None, clock=clk, session={})
    assert e.value.code == 'B9'


# -- rule R: per session, and again at the start of every run --------------------------------------------------------
class Once:
    def __init__(self, out):
        self.out, self.calls = out, []

    def shell(self, cmd, timeout=60):
        self.calls.append(cmd)
        if isinstance(self.out, Exception):
            raise self.out
        return self.out


def test_rule_r_asks_again_after_new_run_and_once_within_a_run():
    st = tc.parse_tg_state(base())
    assert tc.tg_status_ram(Once(OSError('adb gone')), st) is None
    a = Once('ram=false\n')
    assert tc.tg_status_ram(a, st) is None and a.calls == []        # same run, same session: asked once
    tc.new_run()
    assert tc.tg_status_ram(a, st) is False and a.calls == [tc.TGD_STATUS]


# -- T5d: absent = mode 0 (tinkerglass' own reading), unreadable or unreported = doubt -------------------------------
@pytest.mark.parametrize('rc,want', [('absent', 'C'), ('unread', 'B3'), (None, 'B3')])
def test_analog_conf_absent_is_mode_0_unreadable_is_doubt(rc, want):
    st = tc.parse_tg_state(base(t5d=[], t5d_rc=rc))
    assert tc.decide(st, WD, ram=lambda: False) == want


@needs_sh
@pytest.mark.parametrize('kind,want', [('file', '0'), ('absent', 'absent'), ('dir', 'unread')])
def test_tg_state_reports_how_analog_conf_was_read(tmp_path, kind, want):
    frag = re.search(r'C=\$D/data/analog/analog\.conf;.*?fi;', tc.TG_STATE).group(0)
    a = tmp_path / 'data' / 'analog'
    a.mkdir(parents=True)
    if kind == 'file':
        (a / 'analog.conf').write_text('mode=1\n')
    elif kind == 'dir':
        (a / 'analog.conf').mkdir()
    out = subprocess.run([SH, '-c', f'D={tmp_path.as_posix()}; ' + frag], capture_output=True, text=True,
                         timeout=30).stdout
    st = tc.parse_tg_state(out)
    assert st['t5d_rc'] == want and (st['t5d'].get('mode') == '1') == (kind == 'file')


@needs_sh
def test_rule_s_absent_conf_goes_on_unreadable_conf_refuses_b3(tmp_path):
    g = Goggles(tmp_path / 'a')
    (tmp_path / 'a' / 'data' / 'data' / 'analog' / 'analog.conf').unlink()
    assert tc.handover(g, c_state(), log=lambda *_: None, ask=yes, session={}) == {'rc': 0} and g.stopped() == ['stop']
    g2, ses = Goggles(tmp_path / 'b'), {}
    conf = tmp_path / 'b' / 'data' / 'data' / 'analog' / 'analog.conf'
    conf.unlink()
    conf.mkdir()                                            # exists, cannot be read as a file
    with pytest.raises(tc.TgRefused) as e:
        tc.handover(g2, c_state(), log=lambda *_: None, ask=yes, session=ses)
    assert e.value.code == 'B3' and g2.stopped() == [] and not g2.marker.exists() and ses['tg_paused'] is False


# -- SELinux: both readings, agreeing ---------------------------------------------------------------------------------
@pytest.mark.parametrize('sel,enf', [('Permissive', 'cat: Permission denied'), ('getenforce: not found', '0'),
                                     ('Enforcing', '')])
def test_one_selinux_reading_alone_is_doubt(sel, enf):
    st = tc.parse_tg_state(base(sel=sel, enf=enf))
    assert st['sel'] is None and 'selinux' in st['doubt'] and tc.decide(st, WD, ram=lambda: False) == 'B3'


# -- lock L: takeover by one rename, never an owner-less lock ---------------------------------------------------------
def test_takeover_never_deletes_a_lock_the_panel_took_at_the_same_moment(tmp_path):
    p = tmp_path / tc.LOCK_NAME
    p.mkdir()
    (p / 'owner').write_text('analog 0.5.1 panel, pid 4242, 2026-12-13 10:00:00\n', encoding='utf-8')
    live = 'analog 0.5.1 cli, pid 5151, 2026-12-13 10:00:01\n'

    def alive(pid):
        if pid == 4242:         # the panel's CLI takes the dead lock over between our read and our next step
            (p / 'owner').write_text(live, encoding='utf-8')
            return False
        return True
    lk = tc.AnalogLock(path=p, pid=111, alive=alive)
    with pytest.raises(tc.TgRefused) as e:
        lk.take('1.7.1')
    assert e.value.code == 'B6a' and not lk.held and (p / 'owner').read_text(encoding='utf-8') == live
    assert [x.name for x in tmp_path.iterdir()] == [tc.LOCK_NAME]      # no tombstone left


def test_takeover_of_a_dead_owner_leaves_no_tombstone(tmp_path):
    p = tmp_path / tc.LOCK_NAME
    p.mkdir()
    (p / 'owner').write_text('analog 0.5.1 panel, pid 4242, 2026-12-13 10:00:00\n', encoding='utf-8')
    lk = tc.AnalogLock(path=p, pid=111, alive=lambda pid: False)
    assert lk.take('1.7.1') is True and lk.held and lk._mine((p / 'owner').read_text(encoding='utf-8'))
    assert [x.name for x in tmp_path.iterdir()] == [tc.LOCK_NAME]


def test_owner_write_failure_leaves_no_ownerless_lock(tmp_path, monkeypatch):
    p = tmp_path / tc.LOCK_NAME

    class Full:                                 # the file is made, its line does not fit any more
        def __init__(self, f, *a, **k):
            self.f = open(f, *a, **k)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.f.close()

        def write(self, _text):
            raise OSError(28, 'No space left on device')
    monkeypatch.setattr(tc, 'open', Full, raising=False)
    lk = tc.AnalogLock(path=p, pid=111, alive=lambda pid: False)
    with pytest.raises(tc.TgRefused) as e:
        lk.take('1.7.1')
    assert e.value.code == 'B6t' and not p.exists() and not lk.held       # a full disk is no other program (B-124)


# -- texts ------------------------------------------------------------------------------------------------------------
def test_refusal_after_a_pause_ends_with_e1_and_never_says_nothing_changed():
    for code in tc.REFUSALS:
        t = tc.refusal(code, paused=True).text
        assert 'Nothing was changed' not in t and t.endswith(tc.TEXTS['E1']), code
    assert tc.refusal('B3').text == tc.TEXTS['B3']
    assert 'Another' not in tc.TEXTS['B6n'] and 'B6n' in tc.REFUSALS


# -- the per-run reset ------------------------------------------------------------------------------------------------
def test_new_run_resets_this_runs_flags_and_keeps_an_owed_restore():
    dg.SESSION.update(unrestorable=True, tg_paused=True, radio_not_back=True, tg_installed=True,
                      selinux_owner='tinkerglass', blocked=True, selinux_wrote=True)
    tc.RULE_R.update(asked=True, ram=True, key=('b00t-1', '500', ('500',)))
    dg.new_run()
    s = dg.SESSION
    assert not (s['unrestorable'] or s['tg_paused'] or s['radio_not_back'] or s['tg_installed'] or s['selinux_owner'])
    assert s['blocked'] and s['selinux_wrote'] and not tc.RULE_R['asked']


def test_sgl_main_starts_every_run_with_new_run_before_any_goggles_hook():
    src = inspect.getsource(sgl.main)
    assert 'new_run()' in src and src.index('new_run()') < src.index('deadman.install(')
