"""Lane 1103: the PC log answers "did the PC stall before the disconnect".

The 3 s counters line says when it was written (one monotonic clock for the whole run, over reconnects), and a time of
more than LOOP_GAP_S between two turns of the send loop gets a line with its seconds, which reaches the report. A fake
encoder and a fake receiver on this PC only; no goggles, no adb.
"""
import re
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import deadman
import eyepiece_pc as ep
import feedback
import shramko_goggles_link as launcher
from gui import stream
from test_idr_wait_slow_capture import FAKE
from test_resume_after_pause import DARK, Receiver
from test_step_down import FakePlan, run_with

SAYS = 'the PC did not answer for '
STOOD = 'the send loop stood still for '
AT = re.compile(re.escape(ep.FLOW_PREFIX) + r' at (\d+\.\d) s \| frame bytes avg ')
EITHER = ', in a write to the goggles or in other work: the PC or the goggles can be the cause.'


def _stalls(lines):
    return [ln for ln in lines if SAYS in ln or STOOD in ln]


# -- the times, on a clock of the test ---------------------------------------------------------------------------------
def _turns(t0=100.0):
    clock = [t0]
    return clock, ep.LoopTurns(t0, clock=lambda: clock[0])


def _turn(clock, turns, wait, work=0.0):
    """One turn of the loop: `wait` s in FreshQueue.get, after `work` s of the turn before."""
    clock[0] += work
    turns.wait()
    clock[0] += wait
    return turns.turn()


def test_a_wait_over_two_seconds_is_the_pc_and_the_line_says_from_when_to_when():
    clock, turns = _turns()
    assert _turn(clock, turns, 0.5) is None and _turn(clock, turns, 2.0) is None       # 2.0 s is not over it
    line = _turn(clock, turns, 5.3)
    assert line == 'Low picture rate: the PC did not answer for 5.3 s, from 2.5 s to 7.8 s.'
    assert _turn(clock, turns, 0.5) is None                                            # one line for one gap


def test_only_the_wait_counts_as_the_silence_of_the_pc():
    clock, turns = _turns()
    _turn(clock, turns, 0.5)
    assert 'did not answer for 2.5 s, from 2.0 s to 4.5 s' in _turn(clock, turns, 2.5, work=1.5)
    line = _turn(clock, turns, 2.1, work=4.0)           # a long write before it: nobody knows which side it was
    assert line == 'Low picture rate: ' + STOOD + '6.1 s, from 4.5 s to 10.6 s' + EITHER


def test_a_gap_in_the_loops_own_work_names_no_side():
    clock, turns = _turns()
    _turn(clock, turns, 0.5)
    line = _turn(clock, turns, 0.4, work=3.0)
    assert line == 'Low picture rate: ' + STOOD + '3.4 s, from 0.5 s to 3.9 s' + EITHER
    assert 'did not answer' not in line             # who reads or searches the log takes the first words


def test_a_gap_that_ends_the_loop_is_told_and_an_encoder_restart_is_none():
    clock, turns = _turns()
    _turn(clock, turns, 0.5)
    clock[0] += 9.0
    turns.skip()                                    # the encoder was restarted: that has its own lines
    assert turns.end() is None
    clock[0] += 4.0
    assert STOOD + '4.0 s, from 9.5 s to 13.5 s' + EITHER in turns.end()


# -- who reads the two lines -------------------------------------------------------------------------------------------
def _flow_line(at):
    fc = ep.FlowCounters()
    fc.add(1000, True)
    return ep.FlowWatch().window(dict(flow_counters=fc, sent=1, dropped=0), None, 3.0, 100, 30, at=at)[0]


def test_the_counters_line_keeps_its_prefix_and_its_readers():
    line = _flow_line(183.25)
    assert AT.match(line).group(1) == '183.2' and _flow_line(None).startswith(ep.FLOW_PREFIX + ' frame bytes avg ')
    assert line.startswith(launcher.FLOW_PREFIX) and line.startswith(deadman.FLOW_LINES)
    assert not deadman.ShownProgress()(line) and not launcher.plain_stats_line(line)


@pytest.mark.parametrize('wait, work', [(6.0, 0.0), (0.1, 6.0)])
def test_the_stall_line_is_always_logged_never_progress_and_new_nowhere_in_the_window(wait, work):
    clock, turns = _turns()
    line = _turn(clock, turns, wait, work)
    logged, state = [], {'n': 0, 'flow': 4}         # 4: a counters line at this place would not reach the log
    assert launcher.flow_stats_line(line, state, lambda ln, mark=True: logged.append((ln, mark)))
    assert logged == [(line, False)] and state['n'] == 0
    assert not deadman.ShownProgress()(line) and not stream.LOW_RATE_LINE.search(line)


def test_both_lines_are_in_the_report_a_person_sends(tmp_path):
    clock, turns = _turns()
    lines = [_flow_line(30.0), _turn(clock, turns, 6.0)]
    log = tmp_path / 'run-20261229-120000.log'
    log.write_text('Shramko Goggles Link\n' + '\n'.join(lines) + '\nThe goggles were disconnected.\n', encoding='utf-8')
    text = feedback.Report(feedback.collect(log, 'user', release='1.10.2')).render().decode('utf-8')
    assert SAYS + '6.0 s, from 0.0 s to 6.0 s.' in text and 'picture flow 3 s: at 30.0 s | frame bytes avg' in text


# -- the real session() ------------------------------------------------------------------------------------------------
def _args(monkeypatch, life_s, lines, **more):
    monkeypatch.setattr(ep, 'encoder_command', lambda *a, **k: [sys.executable, FAKE, '60', '30'])
    return SimpleNamespace(source='desktop', mbit=40, display=0, keyframe_seconds=1, frames=0, host='127.0.0.1',
                           port=Receiver(life_s).port, headtrack=False, opentrack_port=0, blind_seconds=1e9,
                           on_stats=lines.append, on_goggles_log=lambda s: None, on_picture=lambda *a: None,
                           pause_frame=DARK, **more)


def _run(args):
    return ep.session(args, 'ffmpeg', 'ddagrab', 'h264_nvenc', 60)


def test_a_session_tells_its_stall_and_its_times_go_on_after_a_reconnect(monkeypatch):
    lines, real, n = [], ep.FreshQueue.get, {'k': 0}

    def get(self, timeout=0.5):
        n['k'] += 1
        if n['k'] == 30:
            time.sleep(2.3)                         # this PC stands still inside the wait
        return real(self, timeout)
    monkeypatch.setattr(ep.FreshQueue, 'get', get)
    args = _args(monkeypatch, 7.0, lines)
    _run(args)
    stalls = _stalls(lines)
    assert len(stalls) == 1 and stalls[0].startswith(ep.LOW_RATE_PREFIX) and SAYS in stalls[0], stalls
    assert 2.3 <= float(re.search(SAYS + r'(\d+\.\d) s', stalls[0]).group(1)) < 4.0
    first = [float(m.group(1)) for m in map(AT.match, lines) if m]
    assert first and first == sorted(first) and first[0] >= 3.0
    t0, more = args.loop_t0, []
    again = _args(monkeypatch, 4.5, more, loop_t0=t0)          # the same run connects again
    _run(again)
    second = [float(m.group(1)) for m in map(AT.match, more) if m]
    assert again.loop_t0 == t0 and second and second[0] > first[-1] + 3.0


@pytest.mark.parametrize('held_s, told', [(2.4, True), (0.2, False)])
def test_a_write_that_held_the_loop_and_then_failed_is_told_before_the_disconnect(monkeypatch, held_s, told):
    lines, real, n = [], ep.goggles_send, {'k': 0}

    def send(sock, data):
        n['k'] += 1
        if n['k'] == 40:
            time.sleep(held_s)
            raise ConnectionResetError(10054, 'connection reset')
        return real(sock, data)
    monkeypatch.setattr(ep, 'goggles_send', send)
    r = _run(_args(monkeypatch, 15.0, lines))
    assert r['reason'] == 'lost'
    stalls = _stalls(lines)
    assert len(stalls) == (1 if told else 0) and all(STOOD in ln and ln.endswith(EITHER) for ln in stalls), stalls


def test_a_log_that_fails_on_the_last_stall_line_leaves_no_encoder(monkeypatch):
    lines, real, n, procs = [], ep.goggles_send, {'k': 0}, []

    class Popen(subprocess.Popen):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            procs.append(self)

    def send(sock, data):
        n['k'] += 1
        if n['k'] == 40:
            time.sleep(2.4)
            raise ConnectionResetError(10054, 'connection reset')
        return real(sock, data)

    def on_stats(line):
        if _stalls([line]):
            raise BrokenPipeError(32, 'nobody reads the log')
        lines.append(line)
    monkeypatch.setattr(ep.subprocess, 'Popen', Popen)
    monkeypatch.setattr(ep, 'goggles_send', send)
    args = _args(monkeypatch, 15.0, lines)
    args.on_stats = on_stats
    try:
        with pytest.raises(BrokenPipeError):
            _run(args)
        assert procs and all(p.poll() is not None for p in procs)
    finally:
        for p in procs:
            if p.poll() is None:
                p.kill()


def test_a_slow_restart_of_the_encoder_in_a_step_down_is_no_stall(monkeypatch):
    real, slept = ep.native_sender.quit_helper, []

    def quit_helper(*a):
        if not slept:
            slept.append(1)
            time.sleep(2.4)                         # the old encoder takes its time to end
        return real(*a)
    monkeypatch.setattr(ep.native_sender, 'quit_helper', quit_helper)
    _t, _rx, _a, lines, _log, _s, _took = run_with(monkeypatch, FakePlan(100, 30, after_s=0.5), [('ddagrab', 'h264_nvenc')])
    assert slept and any('autotune step-down' in ln for ln in lines), lines
    assert _stalls(lines) == []


def test_no_thread_and_two_clock_reads_a_turn():
    src = Path(ep.__file__).read_text(encoding='utf-8')
    body = src[src.index('class LoopTurns:'):src.index('class FlowWatch:')]
    assert 'Thread' not in body and 'sleep' not in body
    reads = []
    turns = ep.LoopTurns(0.0, clock=lambda: reads.append(1) or 0.0)
    reads.clear()
    turns.wait()
    turns.turn()
    assert len(reads) == 2
