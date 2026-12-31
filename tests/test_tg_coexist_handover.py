# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stage C2 of the coexist design (docs/wip/train-plan/171-analog-coexist.md, section 7), module part: rule S (the
handover through `tgd stop`), the UI wait with its 60 s bound (B9), rule P (R1), the end texts, the Return policy.
Rule S's shell text runs in a POSIX shell on a stand-in /data/tinkerglass, /proc and marker. No adb, no goggles."""
import re
import subprocess

import pytest

import tg_coexist as tc
from test_tg_coexist_detect import base, flock, posix_sh

SH = posix_sh()
SES = 'mode=boot tgd=500 ui=600 started=123 healthy=1 dir=v1'      # the session line of base()
BANNED = ('safe on', 'tgd start', 'ctl.start', 'dji.tinkerglass.ping', 'setprop')
STOP = 'ulimit -c 0; /vendor/tinkerglass/current/bin/tgd stop'
needs_sh = pytest.mark.skipif(SH is None, reason='no POSIX shell here')


@pytest.fixture(autouse=True)
def _fresh_rule_r():
    tc.RULE_R.update(asked=False, ram=None)
    yield
    tc.RULE_R.update(asked=False, ram=None)


def c_state(**over):
    st = tc.parse_tg_state(base(**over))
    assert tc.decide(st, 'a' * 64, ram=lambda: False) == 'C'
    return st


def ino(path):
    return int(subprocess.run([SH, '-c', f'stat -c %i "{path.as_posix()}"'], capture_output=True,
                              text=True).stdout.strip())


class Goggles:
    """A stand-in for the goggles' files; `shell` runs rule S's text in a POSIX shell on it (as adb would), with
    `tgd` and `pidof` as shell functions. Every other command is answered from `answers` (prefix -> text)."""

    def __init__(self, tmp, session=SES, status='state=idle', conf='mode=0\nlocked=0\nfreq=\n', boot='b00t-1',
                 maps='7f00 r-xp /vendor/tinkerglass/current/lib/libtg.so', svc_held=False, marker=None,
                 analog_view='', rc=0):
        self.tmp, self.rc, self.av, self.calls, self.answers = tmp, rc, analog_view, [], {}
        d = tmp / 'data'
        (d / 'run').mkdir(parents=True)
        (d / 'data' / 'analog').mkdir(parents=True)
        (d / 'run' / 'session').write_text(session + '\n')
        (d / 'data' / 'analog' / 'analog.status').write_text(status + '\n')
        (d / 'data' / 'analog' / 'analog.conf').write_text(conf)
        svc = d / 'data' / 'analog' / 'service.lock'
        svc.write_text('')
        p = tmp / 'proc'
        (p / '500').mkdir(parents=True)
        (p / '600').mkdir()
        (p / 'sys' / 'kernel' / 'random').mkdir(parents=True)
        (p / '500' / 'cmdline').write_bytes(b'/vendor/tinkerglass/current/bin/tgd\x00boot\x00')
        (p / '600' / 'maps').write_text(maps + '\n')
        (p / 'sys' / 'kernel' / 'random' / 'boot_id').write_text(boot + '\n')
        (p / 'locks').write_text((flock(ino(svc)) + '\n' if svc_held else '') + flock(777) + '\n')
        self.marker, self.log = tmp / 'marker', tmp / 'tgd.log'
        if marker is not None:
            self.marker.write_text(marker + '\n')

    def stopped(self):
        return self.log.read_text().split() if self.log.exists() else []

    def shell(self, cmd, timeout=60):
        self.calls.append((cmd, timeout))
        if cmd.startswith('echo S_BEGIN'):
            local = (cmd.replace(tc.MARKER, self.marker.as_posix()).replace(tc.TGD, 'tgd')
                     .replace(tc.TG_DATA, (self.tmp / 'data').as_posix()).replace('/proc', (self.tmp / 'proc').as_posix()))
            pre = (f'tgd() {{ echo "$@" >> "{self.log.as_posix()}"; return {self.rc}; }}; '
                   f'pidof() {{ echo {self.av}; }}; ')
            return subprocess.run([SH, '-c', pre + local], capture_output=True, text=True, timeout=60).stdout
        for k, v in self.answers.items():
            if cmd.startswith(k):
                if isinstance(v, BaseException):
                    raise v
                return v
        return ''


class Scripted:
    """Answers the stop command and the re-read from a script; records every command."""

    def __init__(self, stop, reread=None):
        self.stop, self.reread, self.calls = stop, reread, []

    def shell(self, cmd, timeout=60):
        self.calls.append((cmd, timeout))
        v = self.stop if cmd.startswith('echo S_BEGIN') else self.reread if cmd == tc.TG_STATE else ''
        if isinstance(v, BaseException):
            raise v
        return v or ''


def yes(text):
    assert text == tc.TEXTS['P1']
    return True


def commands(adb):
    return [c for c, _ in adb.calls]


def stops(adb):
    return sum(1 for c in commands(adb) if 'tgd stop' in c)


# (1) rule S: the stop text, S marks, timeout >= 35 s, nothing ever starts a session again
def test_stop_text_and_marks():
    cmd = tc.tg_stop_cmd(c_state())
    assert cmd.startswith('echo S_BEGIN;') and cmd.count(STOP) == 1 and 'S_END rc=$?' in cmd
    assert cmd.index('natartos_tg_paused; then') < cmd.index(STOP)            # the marker before the stop
    assert 'remount' not in cmd and tc.STOP_TIMEOUT >= 35 and tc.TG_RETURN_SESSION is False
    for text in (cmd, tc.TG_STATE, tc.UI_AFTER, tc.TGD_STATUS, tc.VENDOR_RW):
        assert not any(b in text for b in BANNED)


def test_stop_cmd_takes_only_plain_ids():
    assert tc.tg_stop_cmd(c_state(boot_id='b00t;reboot')) is None
    assert tc.tg_stop_cmd(tc.parse_tg_state(base(session='mode=boot tgd=5$(x) ui=600 healthy=1'))) is None


@needs_sh
def test_handover_runs_stop_once_and_marks(tmp_path):
    g, ses, seen = Goggles(tmp_path), {}, []
    assert tc.handover(g, c_state(), log=lambda *_: None, ask=yes, session=ses, on_pause=seen.append) == {'rc': 0}
    assert g.stopped() == ['stop'] and g.marker.read_text().strip() == 'b00t-1 ' + SES
    assert len(g.calls) == 1 and g.calls[0][1] >= 35 and ses['tg_paused'] is True and seen == [False, True]
    assert not any(b in c for c in commands(g) for b in BANNED)


# (2) TOCTOU: the goggles change between the reads and rule S -> a refusal, no marker, no stop
@needs_sh
@pytest.mark.parametrize('over,code', [
    (dict(status='state=viewing ch=3', svc_held=True), 'B1'),
    (dict(status='state=viewing ch=3', analog_view='901'), 'B1'),
    (dict(status='state=searching', svc_held=True), 'B1_on'),
    (dict(conf='mode=1\nlocked=1\nfreq=5800\n'), 'B1_o4'),
    (dict(session=SES.replace('healthy=1', 'healthy=0')), 'B2'),
    (dict(session=SES.replace('tgd=500', 'tgd=501')), 'B3'),
    (dict(session=SES.replace('ui=600', 'ui=601')), 'B3'),
    (dict(session=SES.replace('mode=boot', 'mode=start')), 'B3'),
    (dict(session=''), 'B3'),
    (dict(boot='b00t-2'), 'B3'),
    (dict(maps='7f00 r-xp /system/lib/libc.so'), 'B3'),
    (dict(marker='b00t-1 ' + SES), 'B4'),
])
def test_toctou_refused_nothing_written(tmp_path, over, code):
    g, ses = Goggles(tmp_path, **over), {}
    had = g.marker.read_text() if g.marker.exists() else None
    with pytest.raises(tc.TgRefused) as e:
        tc.handover(g, c_state(), log=lambda *_: None, ask=yes, session=ses)
    assert e.value.code == code and g.stopped() == [] and ses['tg_paused'] is False
    assert (g.marker.read_text() if g.marker.exists() else None) == had and len(g.calls) == 1


@needs_sh
def test_marker_of_an_older_boot_does_not_block(tmp_path):
    g = Goggles(tmp_path, marker='0ld-b00t ' + SES)
    tc.handover(g, c_state(), log=lambda *_: None, ask=yes, session={})
    assert g.stopped() == ['stop'] and g.marker.read_text().startswith('b00t-1 ')


# (3) the S marks: no S_BEGIN = round lost; timeout, rc != 0 or no S_END -> re-read -> B4 or go on
def gone_state(marker='b00t-1 ' + SES):
    return base(marker=marker, tgd=[], lock=[], ui=['700 tg=0 ours=0 start=1000'])


def test_no_s_begin_is_a_lost_round_then_p1_again():
    adb, ses, asked = Scripted(''), {}, []

    def ask(text):
        asked.append(text)
        return True
    with pytest.raises(RuntimeError) as e:
        tc.handover(adb, c_state(), log=lambda *_: None, ask=ask, session=ses)
    assert not isinstance(e.value, tc.TgRefused) and ses['tg_paused'] is True and len(adb.calls) == 1
    st = c_state()          # next round: no marker, same session -> C again, P1 again, the flag cleared first
    seen = []
    adb2 = Scripted('S_BEGIN\nS_END rc=0\n')
    tc.handover(adb2, st, log=lambda *_: None, ask=ask, session=ses, on_pause=seen.append)
    assert len(asked) == 2 and seen == [False, True] and stops(adb) + stops(adb2) == 2


@pytest.mark.parametrize('stop', [TimeoutError('adb timeout'), 'S_BEGIN\n', 'S_BEGIN\nS_END rc=1\n', 'S_BEGIN\nS_END rc=3\n'])
def test_unclear_stop_and_still_live_is_b4(stop):
    adb, ses = Scripted(stop, reread=base(marker='b00t-1 ' + SES)), {}
    with pytest.raises(tc.TgRefused) as e:
        tc.handover(adb, c_state(), log=lambda *_: None, ask=yes, session=ses)
    assert e.value.code == 'B4' and stops(adb) == 1 and ses['tg_paused'] is True
    assert 'Nothing' not in tc.TEXTS['B4'] and 'put on' not in tc.TEXTS['B4']


@pytest.mark.parametrize('stop', [TimeoutError('adb timeout'), 'S_BEGIN\n', 'S_BEGIN\nS_END rc=1\n', 'S_BEGIN\nS_END rc=3\n'])
def test_unclear_stop_session_ended_goes_on(stop):
    adb, ses = Scripted(stop, reread=gone_state()), {}
    assert tc.handover(adb, c_state(), log=lambda *_: None, ask=yes, session=ses)['rc'] in (None, 1, 3)
    assert stops(adb) == 1 and ses['tg_paused'] is True


def test_unclear_stop_without_marker():
    adb, ses = Scripted(TimeoutError('t'), reread=base()), {}
    with pytest.raises(RuntimeError) as e:          # live, no marker: the stop was never sent; round lost
        tc.handover(adb, c_state(), log=lambda *_: None, ask=yes, session=ses)
    assert not isinstance(e.value, tc.TgRefused) and ses['tg_paused'] is False
    adb = Scripted(TimeoutError('t'), reread=gone_state(marker=''))
    with pytest.raises(tc.TgRefused) as e:          # the session ended, not by us
        tc.handover(adb, c_state(), log=lambda *_: None, ask=yes, session={})
    assert e.value.code == 'B3'
    adb = Scripted(TimeoutError('t'), reread=TimeoutError('gone'))
    with pytest.raises(RuntimeError) as e:          # no answer at all: the next round's reads decide
        tc.handover(adb, c_state(), log=lambda *_: None, ask=yes, session={})
    assert not isinstance(e.value, tc.TgRefused)


class Clock:
    def __init__(self):
        self.t = 0.0

    def monotonic(self):
        return self.t

    def sleep(self, s):
        self.t += s


class UiAdb:
    """Answers UI_AFTER from the fake clock: `ui(t)` gives the UI lines, `sdrs(t)` the radio's service."""

    def __init__(self, clock, ui, sdrs=lambda t: 'running'):
        self.clock, self.ui, self.sdrs, self.calls = clock, ui, sdrs, []

    def shell(self, cmd, timeout=60):
        self.calls.append(cmd)
        assert cmd == tc.UI_AFTER
        t = self.clock.t
        return ''.join(f'ui={u}\n' for u in self.ui(t)) + f'uptime={1000 + t:.2f}\np_sdrs={self.sdrs(t)}\nui_check=done\n'


def stock_from(t0, pid=700, tg=0, ours=0):
    return lambda t: [f'{pid} tg={tg} ours={ours} start={int((1000 + t0) * 100)}'] if t >= t0 else []


# step 5: one UI of neither tree, >= 20 s old, at most 60 s
def test_waits_for_a_stock_ui_20s_old():
    clk = Clock()
    ses = {'tg_paused': True}
    adb = UiAdb(clk, stock_from(3), sdrs=lambda t: 'running' if t >= 4 else 'stopped')
    assert tc.after_stop(adb, log=lambda *_: None, clock=clk, session=ses) == '700'
    assert clk.t >= 23 and 'radio_not_back' not in ses and tc.end_lines(ses) == [tc.TEXTS['E1']]


@pytest.mark.parametrize('ui', [stock_from(3, tg=1), stock_from(3, ours=1), lambda t: [], stock_from(45)])
def test_no_stock_ui_in_60s_is_b9_then_e1(ui):
    clk, ses = Clock(), {'tg_paused': True}
    adb = UiAdb(clk, ui)
    with pytest.raises(tc.TgRefused) as e:
        tc.after_stop(adb, log=lambda *_: None, clock=clk, session=ses)
    assert e.value.code == 'B9' and 60 <= clk.t <= 62 and tc.end_lines(ses) == [tc.TEXTS['E1']]
    assert not any('inject' in c for c in adb.calls)


def test_no_answer_counts_toward_the_bound():
    clk = Clock()

    class Gone:
        def shell(self, cmd, timeout=60):
            raise TimeoutError('gone')
    with pytest.raises(tc.TgRefused) as e:
        tc.after_stop(Gone(), log=lambda *_: None, clock=clk, session={})
    assert e.value.code == 'B9'


# (4) rule P
def test_rule_p_radio_not_back_adds_r1_and_goes_on():
    clk, ses, logs = Clock(), {'tg_paused': True}, []
    adb = UiAdb(clk, stock_from(1), sdrs=lambda t: 'stopped')
    assert tc.after_stop(adb, log=logs.append, clock=clk, session=ses) == '700'
    assert ses['radio_not_back'] is True and tc.end_lines(ses) == [tc.TEXTS['E1'], tc.TEXTS['R1']]
    assert any('dji_sdrs_agent' in m for m in logs) and not any('setprop' in c for c in adb.calls)


def test_rule_p_late_radio_still_r1():
    clk, ses = Clock(), {}
    tc.after_stop(UiAdb(clk, stock_from(1), sdrs=lambda t: 'running' if t > 12 else 'stopped'),
                  log=lambda *_: None, clock=clk, session=ses)
    assert ses['radio_not_back'] is True


# (5) B5 on --cli without --pause-analog; P1 declined: zero writes
def test_b5_and_declined_zero_commands():
    adb, ses = Scripted('S_BEGIN\nS_END rc=0\n'), {}
    with pytest.raises(tc.TgRefused) as e:
        tc.handover(adb, c_state(), log=lambda *_: None, ask=None, session=ses)
    assert e.value.code == 'B5' and '--pause-analog' in str(e.value) and adb.calls == []
    with pytest.raises(tc.TgRefused) as e:
        tc.handover(adb, c_state(), log=lambda *_: None, ask=lambda _t: False, session=ses)
    assert e.value.code == 'P1_no' and adb.calls == [] and ses['tg_paused'] is False
    assert 'Nothing was changed' in str(e.value)


# (6) a later round in the same power-on: our marker and a live boot session -> B4, `tgd stop` once in the run
@needs_sh
def test_later_round_never_a_second_stop(tmp_path):
    g = Goggles(tmp_path)
    tc.handover(g, c_state(), log=lambda *_: None, ask=yes, session={})
    st = tc.parse_tg_state(base(marker=g.marker.read_text().strip()))
    assert tc.decide(st, 'a' * 64, ram=lambda: False) == 'B4' and g.stopped() == ['stop']
    st = tc.parse_tg_state(base(marker=g.marker.read_text().strip(), tgd=[], lock=[]))
    assert tc.decide(st, 'a' * 64, ram=lambda: False) == 'owner_tg'
    with pytest.raises(tc.TgRefused) as e:      # a stale C decision cannot stop twice: the shell reads the marker
        tc.handover(g, c_state(), log=lambda *_: None, ask=yes, session={})
    assert e.value.code == 'B4' and g.stopped() == ['stop']


# (7), (8) the end texts after a pause: E1, never "nothing was changed"; no session started again
def test_end_lines():
    assert tc.end_lines({'tg_paused': True, 'tg_installed': True, 'selinux_wrote': True}) == [tc.TEXTS['E1']]
    assert tc.end_lines({'tg_installed': True, 'selinux_wrote': True}) == [tc.TEXTS['E2']]
    assert tc.end_lines({'tg_installed': False, 'selinux_wrote': True}) == [] and tc.end_lines({}) == []
    for code in ('E1', 'R1', 'B9', 'B4'):
        assert not re.search(r'[Nn]othing', tc.TEXTS[code])
    assert all(c in tc.REFUSALS and c in tc.TEXTS for c in ('B5', 'B9', 'P1_no'))


# (9) a RAM session never reaches the handover
def test_ram_session_is_b7():
    st = tc.parse_tg_state(base())
    assert tc.decide(st, 'a' * 64, ram=lambda: True) == 'B7'
