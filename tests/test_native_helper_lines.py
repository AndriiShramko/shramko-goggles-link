"""What the native helper says on stderr, and what the sender does with it (PR #160, after the first live run).

The live run showed a native session at 10 pictures a second with nothing in the log to say why, and the step
policy took that rate for load. So:
- the session logs the helper's start line once for each start, and its RESULT line when it stops (the helper is
  told to quit before the kill, so it writes one); a helper that wrote none leaves its last counters;
- the helper's STAT lines (`--stats-ms`) give the share of each window it spent making pictures
  (`stats['helper_busy']`), which the step policy needs to tell a quiet screen from a PC that cannot keep up
  (the policy itself: tests/test_step_policy.py).

No GPU and no helper build: tests/fake_native_helper.py and the fake goggles of tests/test_native_sender_win.py.
The two tests at the end run the built helper (windows-native/sgl-capture-win.exe or $SHRAMKO_NATIVE_HELPER) and
skip without it; the second also needs a desktop and a hardware encoder.
"""
import io
import re
import subprocess
import sys
import time

import pytest

import autotune
import eyepiece_pc as ep_pc
import native_sender as native
from capture_base import Pipeline
from test_native_sender_win import FAKE, run_session

START = b'sgl-capture-win: capture output 0 of NVIDIA GeForce RTX 4090, 3840x2160 -> 1920x1080, nvenc, 100 fps cap, ' \
        b'30.0 Mbit/s, keyint 100, ref every 1\r\n'
RESULT = b'RESULT out 10.2 fps | screen 0.3 fps | repeats 9.9 fps | compose+encode 7.05 ms | capture->out 7.59 ms ' \
         b'(max 40.12) | 29 KB/frame | skipped for credit 0 | busy 7 % | encoder nvenc\r\n'


def stat(t_s, out, busy_s, screen=0, repeats=0, skipped=0):
    return b'STAT t=%d out=%d screen=%d repeats=%d skipped=%d busy=%d\r\n' % (
        int(t_s * 1e6), out, screen, repeats, skipped, int(busy_s * 1e6))


# ------------------------------------------------------------------------------------------ the lines
def test_stat_and_result_lines_are_taken_and_every_other_line_is_left_for_the_tail():
    h = native.HelperLines()
    assert h.line(START) is False                      # logged by the session, and still in the tail
    assert h.line(b'sgl-capture-win: stream: H.264 profile 100 level 5.1\r\n') is False
    assert h.line(stat(1.0, 10, 0.07)) is True
    assert h.line(RESULT) is True and h.got_result.is_set()
    for other in (b'STAT\r\n', b'STAT t=x\r\n', b'STAT t=1 busy\r\n', b'STATUS t=1\r\n', b' STAT t=1 x=y\r\n',
                  b'sgl-capture-win: STAT t=1\r\n', b'\xff\xfe\r\n', b''):
        assert h.line(other) is False, other
    assert h.stat == {'t': 1000000, 'out': 10, 'screen': 0, 'repeats': 0, 'skipped': 0, 'busy': 70000}


def test_the_start_line_is_handed_over_once_for_each_start():
    h = native.HelperLines()
    assert h.take_start() is None
    h.line(START)
    assert h.take_start() == START.decode().strip()
    assert h.take_start() is None


def test_window_is_what_happened_since_the_previous_call():
    h = native.HelperLines()
    assert h.window() is None                          # no STAT line yet
    h.line(stat(1.0, 10, 0.07, screen=1, repeats=9))
    w = h.window()                                     # the first window counts from the helper's start
    assert w['seconds'] == 1.0 and abs(w['busy'] - 0.07) < 1e-9
    assert (w['out_fps'], w['screen_fps'], w['repeat_fps'], w['skipped']) == (10.0, 1.0, 9.0, 0)
    assert h.window() is None                          # nothing new since
    h.line(stat(2.0, 110, 0.97, screen=101, repeats=9, skipped=3))
    h.line(stat(4.0, 310, 2.77, screen=301, repeats=9, skipped=4))
    w = h.window()                                     # 3 s: 300 pictures, 2.7 s of them busy
    assert w['seconds'] == 3.0 and abs(w['busy'] - 0.9) < 1e-9
    assert (w['out_fps'], w['screen_fps'], w['repeat_fps'], w['skipped']) == (100.0, 100.0, 0.0, 4)


def test_window_never_reports_more_than_all_of_the_time_or_a_negative_count():
    h = native.HelperLines()
    h.line(stat(1.0, 10, 1.5))                         # a counter that ran ahead of the clock
    assert h.window()['busy'] == 1.0
    h.line(stat(2.0, 5, 1.2))                          # counters that went back
    w = h.window()
    assert w['busy'] == 0.0 and w['out_fps'] == 0.0


def test_stop_line_is_the_result_line_or_the_last_counters():
    h = native.HelperLines()
    assert h.stop_line() is None
    h.line(stat(12.0, 123, 0.84, screen=4, repeats=119))
    assert h.stop_line() == ('no RESULT line; last counters, 12.0 s after the start: out 10.2 fps | screen 0.3 fps | '
                             'repeats 9.9 fps | skipped for credit 0 | busy 7 %')
    h.line(RESULT)
    assert h.stop_line() == RESULT.decode().strip()


def test_the_stderr_tail_keeps_stat_and_result_lines_out_of_the_error_text():
    h = native.HelperLines()
    err = START + stat(1.0, 10, 0.07) + b'sgl-capture-win: nvenc produced no picture: the next one is an IDR\n' \
        + stat(2.0, 20, 0.14) + RESULT
    tail = ep_pc.StderrTail(io.BytesIO(err), watch=h)
    tail.start()
    tail.join(5)
    assert tail.last() == 'sgl-capture-win: nvenc produced no picture: the next one is an IDR'
    assert 'STAT' not in tail.text() and 'RESULT' not in tail.text() and 'capture output 0' in tail.text()
    assert tail.count == 2 and h.stat['t'] == 2000000 and h.result.startswith('RESULT out 10.2 fps')
    # without a watcher nothing changes: every line is kept
    plain = ep_pc.StderrTail(io.BytesIO(err))
    plain.start()
    plain.join(5)
    assert plain.count == 5 and plain.last().startswith('RESULT')


def test_the_sender_asks_for_stat_lines_only_in_a_session():
    assert '--stats-ms' not in native.native_command('h.exe', 0, 100, 40, 1, probe=True)
    cmd = native.native_command('h.exe', 0, 100, 40, 1, control=True, stats_ms=native.STATS_MS)
    assert cmd[cmd.index('--stats-ms') + 1] == '1000'


def test_control_quit():
    pipe = io.BytesIO()
    assert native.NativeControl(pipe).quit() and pipe.getvalue() == b'quit\n'


# ------------------------------------------------------------------------------- quit before the kill
def start_fake(tmp_path, *extra):
    p = subprocess.Popen([sys.executable, FAKE, str(tmp_path / 'helper.log'), '--control', '--stats-ms', '100', *extra],
                         stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, bufsize=0)
    h = native.HelperLines()
    tail = ep_pc.StderrTail(p.stderr, watch=h)
    tail.start()
    end = time.monotonic() + 10
    while h.stat is None and time.monotonic() < end:   # it runs: a first STAT line came
        time.sleep(0.01)
    assert h.stat is not None
    return p, native.NativeControl(p.stdin), h, tail


def end_fake(p, control, tail):
    p.kill()
    control.close()
    p.wait(5)
    tail.join(5)


def test_a_helper_told_to_quit_writes_its_result_line_before_the_kill(tmp_path):
    p, control, h, tail = start_fake(tmp_path)
    t0 = time.monotonic()
    assert native.quit_helper(p, control, h, timeout=10) is True
    assert time.monotonic() - t0 < 5                   # it does not wait out the limit
    end_fake(p, control, tail)
    assert h.stop_line().startswith('RESULT out ')


def test_a_helper_that_does_not_obey_quit_is_waited_for_no_longer_than_the_limit(tmp_path):
    # --no-result too: under a venv's python.exe launcher the kill ends the launcher only, and the fake
    # would still write its RESULT line when its stdin closes
    p, control, h, tail = start_fake(tmp_path, '--ignore-quit', '--no-result')
    t0 = time.monotonic()
    assert native.quit_helper(p, control, h, timeout=0.3) is False
    assert 0.25 <= time.monotonic() - t0 < 3
    assert p.poll() is None                            # still running: the caller kills it
    end_fake(p, control, tail)
    assert h.stop_line().startswith('no RESULT line; last counters, ')


def test_a_helper_that_exits_without_a_result_line_ends_the_wait_early(tmp_path):
    p, control, h, tail = start_fake(tmp_path, '--no-result')
    t0 = time.monotonic()
    assert native.quit_helper(p, control, h, timeout=30) is False
    assert time.monotonic() - t0 < 10
    end_fake(p, control, tail)


def test_nothing_is_asked_of_a_helper_that_has_already_exited_or_of_another_pipeline(tmp_path):
    p, control, h, tail = start_fake(tmp_path)
    end_fake(p, control, tail)
    t0 = time.monotonic()
    assert native.quit_helper(p, native.NativeControl(io.BytesIO()), h, timeout=30) is False
    assert native.quit_helper(p, None, None, timeout=30) is False      # an ffmpeg pipeline: no control, no lines
    assert time.monotonic() - t0 < 1


# ------------------------------------------------------------------ one session against fake goggles
def test_session_logs_the_helper_start_line_and_its_result_line(monkeypatch, tmp_path):
    r, g, helper, seen, lines = run_session(monkeypatch, tmp_path, life_s=2.0)
    assert seen['native_opts']['stats_ms'] == native.STATS_MS
    starts = [ln for ln in lines if 'capture output 0 of Fake Adapter' in ln]
    assert len(starts) == 1 and starts[0].startswith('sgl-capture-win: capture output 0 of Fake Adapter, '), lines
    results = [ln for ln in lines if 'RESULT' in ln]
    assert len(results) == 1 and re.fullmatch(r'sgl-capture-win: RESULT out \d+ pictures', results[0]), lines
    assert lines.index(starts[0]) < lines.index(results[0])
    assert any(ln.split()[1:] == ['quit'] for ln in helper), helper       # asked to quit, then killed
    assert not any(ln.startswith('STAT') for ln in lines)
    assert 'STAT' not in r['err'] and 'RESULT' not in r['err'], r['err']   # the error text stays what it was


def test_session_logs_the_last_counters_of_a_helper_that_wrote_no_result_line(monkeypatch, tmp_path):
    monkeypatch.setattr(native, 'QUIT_WAIT_S', 0.3)
    r, g, helper, seen, lines = run_session(monkeypatch, tmp_path, life_s=2.6,
                                            helper_args=['--ignore-quit', '--no-result'])
    last = [ln for ln in lines if 'no RESULT line' in ln]
    assert len(last) == 1, lines
    assert re.fullmatch(r'sgl-capture-win: no RESULT line; last counters, [12]\.\d s after the start: '
                        r'out \d+\.\d fps \| screen \d+\.\d fps \| repeats 0\.0 fps \| skipped for credit 0 \| '
                        r'busy 5 %', last[0]), last[0]


class AskedPlan:
    """A plan that never steps and keeps what the session's stats said at each new window."""

    def __init__(self):
        self.windows = []
        self.seen = None

    def step_down(self, stats):
        if stats.get('sent_prev') is not None and stats.get('sent_prev') != self.seen:
            self.seen = stats['sent_prev']
            self.windows.append({k: stats.get(k) for k in ('capture_on_change', 'helper_busy', 'helper_window',
                                                           'send_fps')})
        return None

    def step_up(self, stats):
        return None


def test_session_gives_the_step_policy_the_helper_busy_share_of_each_window(monkeypatch, tmp_path):
    plan = AskedPlan()
    run_session(monkeypatch, tmp_path, life_s=4.3, plan=plan, helper_args=['--busy', '0.9'])
    assert plan.windows, 'no stats window in 4.3 s'
    w = plan.windows[0]
    assert w['capture_on_change'] is True
    assert abs(w['helper_busy'] - 0.9) < 0.01, w
    assert 1.5 <= w['helper_window']['seconds'] <= 3.5 and w['helper_window']['out_fps'] > 50, w


def real_plan(fps=100, mbit=40):
    plan = autotune.Plan(preset='quality', pipelines=[Pipeline('ddagrab', encoder='h264_nvenc')], fps=fps,
                         mbit=mbit, vbv_frames=2, keyframe_s=1)
    plan.policy = autotune.StepPolicy(fps, mbit, encoder='h264_nvenc', temps=lambda: {})
    # 1.6.4 (u164-smooth S1) judges no window before the goggles confirm the picture and 15 s have passed;
    # the stand-in goggles of these tests report no shown pictures, and these tests are about the rule for
    # the helper, so the session events are left out (the stage 6 rule, as for a caller without them)
    plan.session_start = lambda *a, **k: None
    plan.picture_confirmed = lambda *a, **k: None
    return plan


def test_session_on_a_quiet_screen_makes_no_step(monkeypatch, tmp_path):
    # the live run: the helper sent 10 pictures a second against a target of 100, and two windows of that
    # stepped 100 -> 50 fps. The helper was busy 5 % of the time, so this is not load.
    r, g, helper, seen, lines = run_session(monkeypatch, tmp_path, life_s=8.0, plan=real_plan(), helper_fps=10)
    sends = [float(m.group(1)) for m in (re.search(r'\| send +([\d.]+) fps \|', ln) for ln in lines) if m]
    assert len(sends) >= 2 and all(8 <= s <= 12 for s in sends), lines
    assert not any('step-down' in ln for ln in lines), lines
    assert len([ln for ln in lines if 'capture output 0 of' in ln]) == 1          # the helper was not restarted


def test_session_with_a_busy_helper_steps_down(monkeypatch, tmp_path):
    # the same rate, with the helper making pictures 95 % of the time: the PC cannot keep up
    plan = real_plan()
    r, g, helper, seen, lines = run_session(monkeypatch, tmp_path, life_s=8.5, plan=plan, helper_fps=10,
                                            helper_args=['--busy', '0.95'])
    steps = [ln for ln in lines if 'autotune step-down' in ln]
    assert len(steps) == 1 and '100 fps 40 Mbit/s -> 50 fps 40.0 Mbit/s' in steps[0], lines
    assert plan.policy.level == 1 and plan.policy.on_change       # one step, taken by the rule for the helper
    # the step restarts the helper: the old one's RESULT line, then the new one's start line
    marks = [ln for ln in lines if 'capture output 0 of' in ln or 'RESULT' in ln]
    assert ['RESULT' in ln for ln in marks[:3]] == [False, True, False], marks


# --------------------------------------------------------------------------------- the built helper
def _helper():
    return native.helper_path()


@pytest.mark.skipif(not _helper(), reason='needs the built sgl-capture-win.exe')
def test_built_helper_checks_stats_ms():
    for value, code in (('0', 0), ('100', 0), ('60000', 0), ('99', 2), ('60001', 2), ('-1', 2)):
        r = subprocess.run([_helper(), '--check-options', '--stats-ms', value], capture_output=True, timeout=30)
        assert r.returncode == code, (value, r.stderr)


@pytest.mark.skipif(not _helper(), reason='needs the built sgl-capture-win.exe')
def test_built_helper_writes_stat_lines_that_the_sender_reads():
    r = subprocess.run([_helper(), '--fps', '100', '--bitrate', '20000000', '--keyint', '100', '--seconds', '2.5',
                        '--stats-ms', '500'], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=60)
    err = r.stderr.decode('utf-8', 'replace')
    if r.returncode and ('no hardware H.264 encoder' in err or 'desktop duplication' in err.lower()
                         or 'DuplicateOutput' in err or 'no such --' in err):
        pytest.skip('no desktop to capture or no hardware H.264 encoder here: %s' % err.strip()[-160:])
    assert r.returncode == 0, err
    h = native.HelperLines()
    kept = [raw for raw in r.stderr.splitlines(keepends=True) if not h.line(raw)]
    stats = [ln for ln in err.splitlines() if ln.startswith('STAT ')]
    assert 3 <= len(stats) <= 6, err
    assert not any(raw.startswith((b'STAT', b'RESULT')) for raw in kept), kept
    assert h.take_start() and h.result and re.search(r'\| busy \d+ % \| encoder (nvenc|mf)$', h.result), h.result
    assert set(h.stat) == {'t', 'out', 'screen', 'repeats', 'skipped', 'busy'}
    assert 1900000 <= h.stat['t'] <= 2600000 and 0 < h.stat['busy'] <= h.stat['t'] and h.stat['out'] > 0, h.stat
    w = h.window()
    assert 0 < w['busy'] <= 1 and w['out_fps'] > 0
