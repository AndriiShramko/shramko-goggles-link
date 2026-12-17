"""171 coexist stage C2b (design docs/wip/train-plan/171-analog-coexist.md, section 7, C2 tests 1, 3, 5, 6, 7, 8 at the
deploy and launcher level): decision C goes to the handover inside deploy (P1 through `ask`, rule S once, the wait for
the goggles' own UI, then owner tinkerglass); B5 / P1_no with zero writes; B9 with inject.sh never; the unwind after
DONE_TG_PAUSED (E1, never "nothing was changed"); later rounds through our marker (no second `tgd stop`); the launcher
passes P1's answer (`--pause-analog`, the window's hook) and says the end lines. Against the fix-tmp-order goggles model
with tinkerglass (tests/test_tg_coexist_uninstall.TgGoggles). No device is touched."""
import inspect
import os
import re
import sys
import time as real_time
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import deploy_goggles3 as dg  # noqa: E402
import tg_coexist as tc  # noqa: E402
from test_fix_tmp_order import TG_HEAD, WRITES  # noqa: E402
from test_tg_coexist_detect import base  # noqa: E402
from test_tg_coexist_rule_e import OWNER  # noqa: E402
from test_tg_coexist_uninstall import TgGoggles, quiet  # noqa: E402,F401 - quiet: the autouse fixture

LIVE_C = base()                                          # a healthy Permanent boot session, Permissive: decision C
LIVE_MARKED = base(marker='b00t-1 mode=boot tgd=500')    # our marker for this boot_id and still a live boot session
STOCK = 'ui=700 tg=0 ours=0 start=97000\nuptime=1000.00\np_sdrs=running\nui_check=done\n'     # init's UI, 30 s old
TG_UI = 'ui=600 tg=1 ours=0 start=97000\nuptime=1000.00\np_sdrs=running\nui_check=done\n'     # tinkerglass' UI stays
FORBIDDEN = re.compile(r'tgd start|ctl\.start|setprop|dji\.tinkerglass\.ping|safe on')
INJECT = 'setsid sh /vendor/natartos/inject.sh'


class Clock:
    """tg_coexist's clock in after_stop: monotonic and sleep are fake, the rest is the real module."""

    def __init__(self):
        self.t = 0.0

    def monotonic(self):
        return self.t

    def sleep(self, s):
        self.t += s

    def __getattr__(self, name):
        return getattr(real_time, name)


class CGoggles(TgGoggles):
    """TgGoggles plus rule S (its answer; the goggles' TG_STATE turns to `after` once the stop ran) and UI_AFTER."""

    def __init__(self, tg, after=None, s_out='S_BEGIN\nS_END rc=0\n', ui=STOCK, clock=None, **kw):
        super().__init__(tg, permissive=True, closed=False, **kw)
        self.after, self.s_out, self.ui_after, self.clock, self.s_timeouts = after, s_out, ui, clock, []

    def shell(self, cmd, check=False, timeout=60):
        if cmd.startswith('echo S_BEGIN'):
            self.calls.append(cmd)
            self.s_timeouts.append(timeout)
            if self.after is not None:
                self.tg = self.after
            return self.s_out
        if cmd == tc.UI_AFTER:
            self.calls.append(cmd)
            return self.ui_after(self.clock.t) if callable(self.ui_after) else self.ui_after
        return super().shell(cmd, check, timeout)


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(tc, 'time', c)
    return c


def stops(adb):
    return [i for i, c in enumerate(adb.calls) if c.startswith('echo S_BEGIN')]


def where(adb, pred):
    return [i for i, c in enumerate(adb.calls) if pred(c)]


def run_deploy(adb, **kw):
    lines = []
    try:
        dg.deploy(adb, log=lines.append, **kw)
    except SystemExit:
        pass                    # the fake has no loader to come up after inject.sh; the order up to it is what counts
    return lines


def yes(asked):
    return lambda text: asked.append(text) or True


# (1), (3): P1 after the reads, rule S once before any write, the UI back before take_guard, remount and inject.sh
def test_c_with_yes_pauses_once_then_installs_after_the_ui_is_back(clock):
    asked = []
    adb = CGoggles(LIVE_C, after=OWNER, clock=clock)
    lines = run_deploy(adb, ask=yes(asked))
    assert asked == [tc.TEXTS['P1']]
    s = stops(adb)
    tg = where(adb, lambda c: c.startswith(TG_HEAD))
    assert len(s) == 1 and len(tg) == 1 and tg[0] < s[0] and adb.s_timeouts[0] >= 35
    assert '( ulimit -c 0; /vendor/tinkerglass/current/bin/tgd stop )' in adb.calls[s[0]]
    assert not any(WRITES.search(c) for c in adb.calls[:s[0]])
    ui = where(adb, lambda c: c == tc.UI_AFTER)
    later = [i for i in range(s[0] + 1, len(adb.calls)) if WRITES.search(adb.calls[i]) and adb.calls[i] != tc.UI_AFTER]
    assert ui and ui[0] > s[0] and later and min(later) > ui[-1]
    inject = where(adb, lambda c: INJECT in c)
    assert inject and inject[0] > ui[-1]
    assert not any(FORBIDDEN.search(c) for c in adb.calls)
    assert not any('devmem' in c for c in adb.calls) and not dg.SESSION['selinux_wrote']
    assert dg.SESSION['tg_paused'] and dg.SESSION['selinux_owner'] == 'tinkerglass'
    assert any(tc.TEXTS['LOG_MARKER'] in ln for ln in lines)
    assert tc.end_lines(dg.SESSION) == [tc.TEXTS['E1']]


# (5): `--cli` without `--pause-analog` (no ask) -> B5; P1 declined -> P1_no; both zero writes, the stop hook sends nothing
@pytest.mark.parametrize('kw,code', [({}, 'B5'), ({'ask': lambda text: False}, 'P1_no')])
def test_c_without_yes_refuses_with_zero_writes(clock, kw, code):
    adb = CGoggles(LIVE_C, clock=clock)
    with pytest.raises(tc.TgRefused) as e:
        dg.deploy(adb, log=lambda s: None, **kw)
    assert e.value.code == code
    tg = where(adb, lambda c: c.startswith(TG_HEAD))
    assert len(tg) == 1 and set(adb.calls[tg[0] + 1:]) <= {tc.TGD_STATUS}
    assert not any(WRITES.search(c) for c in adb.calls) and not stops(adb)
    assert dg.SESSION.get('tg_refused') and not dg.SESSION.get('tg_paused') and tc.end_lines(dg.SESSION) == []
    n = len(adb.calls)
    dg.stop_receiver(adb, log=lambda s: None)
    assert adb.calls[n:] == []


# (3): no UI of neither tree 20 s old within 60 s -> B9, E1; inject.sh, take_guard and the remount never run
def test_ui_not_back_in_60s_is_b9_and_nothing_of_ours_runs(clock):
    adb = CGoggles(LIVE_C, after=OWNER, ui=TG_UI, clock=clock)
    with pytest.raises(tc.TgRefused) as e:
        dg.deploy(adb, log=lambda s: None, ask=yes([]))
    assert e.value.code == 'B9' and 'Nothing was changed' not in str(e.value) and clock.t >= tc.UI_BOUND_S
    s = stops(adb)
    assert len(s) == 1 and not any(WRITES.search(c) for c in adb.calls[s[0] + 1:] if c != tc.UI_AFTER)
    assert dg.SESSION['tg_paused'] and dg.SESSION.get('tg_refused') and tc.end_lines(dg.SESSION) == [tc.TEXTS['E1']]
    n = len(adb.calls)
    dg.stop_receiver(adb, log=lambda s: None)           # no receiver of this run: no stop request, no start beside
    assert adb.calls[n:] == []


# (7): Ctrl+C after DONE_TG_PAUSED -> the unwind line names the pause, never "nothing was changed"; the end line is E1
def test_ctrl_c_after_the_pause_ends_with_e1(clock, monkeypatch):
    def ui(t):
        raise KeyboardInterrupt
    adb = CGoggles(LIVE_C, after=OWNER, ui=ui, clock=clock)
    lines = []
    with pytest.raises(KeyboardInterrupt):
        dg.deploy(adb, log=lines.append, ask=yes([]))
    stop = [ln for ln in lines if dg.STOPPED_BEFORE_SELINUX in ln]
    assert len(stop) == 1 and dg.NOTHING_CHANGED_TAIL not in stop[0] and dg.DONE_TG_PAUSED in stop[0]
    assert len(stops(adb)) == 1 and not any(WRITES.search(c) for c in adb.calls[stops(adb)[0] + 1:])
    import shramko_goggles_link as sl
    said = []
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: said.append(text))
    assert sl.tg_end_lines(dg, KeyboardInterrupt()) == [tc.TEXTS['E1']] and said == [tc.TEXTS['E1']]


def test_stop_line_follows_the_pause_flag(monkeypatch):
    monkeypatch.setattr(dg, '_STEP_DONE', [])
    assert dg.stopped_before_selinux_line(True).endswith(dg.NOTHING_CHANGED_TAIL)        # control: nothing begun
    dg._tg_on_pause(True)
    line = dg.stopped_before_selinux_line(True)
    assert dg.NOTHING_CHANGED_TAIL not in line and dg.TG_PAUSED_TAIL in line
    dg._tg_on_pause(False)                              # handover proved no stop was sent
    assert dg.stopped_before_selinux_line(True).endswith(dg.NOTHING_CHANGED_TAIL)


# (6): a later round of the same run reads our marker: owner tinkerglass and on, or B4 (still live) as a Fatal text with
# E1; P1 asked once and `tgd stop` sent once in the whole run
@pytest.mark.parametrize('round2,code', [(OWNER, None), (LIVE_MARKED, 'B4')])
def test_later_round_reads_the_marker_and_never_stops_twice(clock, round2, code):
    asked = []
    adb = CGoggles(LIVE_C, after=round2, clock=clock)
    run_deploy(adb, ask=yes(asked))
    if code is None:
        run_deploy(adb, ask=yes(asked))
        assert dg.SESSION['selinux_owner'] == 'tinkerglass' and len(where(adb, lambda c: INJECT in c)) == 2
    else:
        with pytest.raises(tc.TgRefused) as e:
            dg.deploy(adb, log=lambda s: None, ask=yes(asked))
        assert e.value.code == 'B4' and 'Nothing was changed' not in str(e.value) and tc.TEXTS['E1'] in str(e.value)
    assert len(stops(adb)) == 1 and asked == [tc.TEXTS['P1']] and dg.SESSION['tg_paused']
    assert dg.DONE_TG_PAUSED in dg._STEP_DONE and not any(FORBIDDEN.search(c) for c in adb.calls)


# the launcher: P1's answer reaches deploy (console flag, window hook), else the 1.3.0 call (B5 in deploy)
def rounds_with(monkeypatch, argv, hooks=None):
    import shramko_goggles_link as sl
    said, got = [], []
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: said.append(text))
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: None)
    monkeypatch.setattr(sl, 'remember_device', lambda name: None)
    monkeypatch.setattr(sl, 'reach_service_mode', lambda adb, first=False, **k: None)
    monkeypatch.setattr(sl.time, 'sleep', lambda s: None)

    def deploy_call(adb, log=None, warn=None, **k):
        got.append(k)
        if 'ask' in k:
            got.append(k['ask'](tc.TEXTS['P1']))
        raise dg.TgRefused('P1_no')
    deploy = types.SimpleNamespace(deploy=deploy_call, SelinuxWriteMismatch=dg.SelinuxWriteMismatch,
                                   TmpRefused=dg.TmpRefused, TgRefused=dg.TgRefused)
    adb = types.SimpleNamespace(find_goggles=lambda: False)
    ep = types.SimpleNamespace(run=lambda *a, **k: None, GogglesLost=OSError, PictureStopped=KeyError,
                               StreamError=LookupError)
    with pytest.raises(sl.Fatal):
        sl.stream_rounds(argv, adb, types.SimpleNamespace(), deploy, ep, hooks=hooks)
    return got, said


def test_launcher_passes_the_p1_answer(monkeypatch):
    import shramko_goggles_link as sl
    assert sl.PAUSE_ANALOG_FLAG in sl.FLAGS and sl.check_argv(['--cli', sl.PAUSE_ANALOG_FLAG]) is None
    assert sl.PAUSE_ANALOG_FLAG not in ' '.join(sl.stream_options([sl.PAUSE_ANALOG_FLAG]))   # never to the sender
    got, said = rounds_with(monkeypatch, [])
    assert got == [{}]                                   # the 1.3.0 call: deploy's own ask=None -> B5
    got, said = rounds_with(monkeypatch, ['--cli', sl.PAUSE_ANALOG_FLAG])
    assert callable(got[0]['ask']) and got[1] is True and tc.TEXTS['P1'] in said
    hooks = types.SimpleNamespace(park=lambda: None, ask_pause=lambda text: False)
    got, said = rounds_with(monkeypatch, [], hooks)
    assert got[0]['ask'] is hooks.ask_pause and got[1] is False


def test_window_answers_no_to_p1_until_its_dialog_exists():
    from gui import stream
    logs = []
    hooks = stream.WindowHooks(types.SimpleNamespace(_log=logs.append), None, types.SimpleNamespace(kind='stream'))
    assert hooks.ask_pause(tc.TEXTS['P1']) is False and len(logs) == 1


# (8), H8: the end lines after a pause (E1, R1), said once; the first-upload refusal text carries E1 itself
def test_end_lines_and_h8_text_after_a_pause(monkeypatch):
    import shramko_goggles_link as sl
    said = []
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: said.append(text))
    assert sl.tg_end_lines(dg, None) == [] and said == []          # control: no tinkerglass in this run
    assert tc.TEXTS['E1'] not in sl.tmp_refused_text(dg, dg.TmpRefused('facts'), 1)
    dg.SESSION['tg_paused'] = True
    text = sl.tmp_refused_text(dg, dg.TmpRefused('facts'), 1)
    assert text.endswith(tc.TEXTS['E1']) and 'Nothing was changed' not in text
    assert sl.tg_end_lines(dg, sl.Fatal(text)) == [] and said == []       # E1 is in the problem text already
    dg.SESSION['radio_not_back'] = True
    assert sl.tg_end_lines(dg, sl.Fatal(text)) == [tc.TEXTS['R1']]
    assert sl.tg_end_lines(dg, None) == [tc.TEXTS['E1'], tc.TEXTS['R1']]
    assert not tc.TG_RETURN_SESSION


def test_main_says_the_end_lines_after_the_stop_on_every_exit():
    import shramko_goggles_link as sl
    src = inspect.getsource(sl.main)
    fin = src[src.rindex('    finally:\n        stop_once()'):]
    assert fin.index('stop_once()') < fin.index('sampler_stop()') < fin.index('tg_end_lines(deploy, sys.exc_info()[1])')
