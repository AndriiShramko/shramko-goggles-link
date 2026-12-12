"""Train 1.7.0 I14 (A-20261205-0006, AMD RX 7600 XT): 'encoder stalled' restarted the same pipeline again and again and
said nothing a person can act on. Now: the 2nd stall in a row logs one hint per run, worded by what was measured
(no cause is claimed); a session with pictures for 30 s starts the count again; the stall line keeps its
'encoder stalled:' prefix (eyepiece-pc/timeline.py reads it) and ends with the screen mode now and the pictures this
ffmpeg gave; a killed ffmpeg that has not exited after 3 s is one run-log line.

Fakes only: a fake session (the loop), and for the line itself the fake ffmpeg and fake receiver of
tests/test_sender_stall.py. No goggles, no adb, no USB.
"""
import subprocess
from types import SimpleNamespace

import eyepiece_pc as ep_pc

STALL = {'reason': 'restart', 'err': 'encoder stalled', 'shown': 40, 'sent': 40, 'seconds': 7.0}
GOOD_THEN_STALL = dict(STALL, seconds=120.0, shown=6000, sent=6000)
MODE = {'reason': 'restart', 'err': 'display mode changed', 'shown': 40, 'sent': 40, 'seconds': 7.0}
RESTART = 'Restarting the screen capture (encoder stalled).'


def _run(monkeypatch, ends, total=None):
    queue = [dict(e) for e in ends] + [{'reason': 'probe done', 'err': '', 'shown': 0, 'sent': 0}]
    lines = []
    monkeypatch.setattr(ep_pc, 'session', lambda *a, **k: queue.pop(0))
    monkeypatch.setattr(ep_pc.time, 'sleep', lambda s: None)
    monkeypatch.setattr(ep_pc, 'park_if_stopping', lambda: None)
    args = SimpleNamespace(fps=50, gpu_paths=None, frames=0, recorder=None)
    total = total if total is not None else {'sent': 0, 'shown': 0, 'sessions': 0}
    assert ep_pc._stream_one(args, 'ffmpeg', 'ddagrab', 'h264_amf', total, [], lines.append) is False
    assert not queue
    return lines


def _hints(lines):
    return [ln for ln in lines if ln.startswith('The encoder gave no picture for 5 s twice in a row')]


def test_the_second_stall_in_a_row_says_what_to_do_once(monkeypatch):
    lines = _run(monkeypatch, [STALL] * 4)
    assert sum(ln == RESTART for ln in lines) == 4, lines
    hints = _hints(lines)
    assert len(hints) == 1 and 'cap its frame rate' in hints[0] and 'Report a problem' in hints[0], lines
    assert lines.index(hints[0]) > lines.index(RESTART)                # not before the first stall


def test_the_hint_claims_no_cause_and_is_no_restart_event():
    import timeline
    hint = ep_pc.STALL_HINT
    assert not any(w in hint.lower() for w in ('because', 'caused', 'driver', 'fullscreen', 'exclusive', ' ms'))
    assert timeline._event_kind(hint) is None                          # not counted as one more restart
    assert timeline._event_kind(ep_pc.FFMPEG_NOT_EXITED % (1, 3)) is None
    assert timeline._event_kind('encoder stalled: x, restarting the pipeline' + ep_pc.stall_details(0, 3)) == 'restart'


def test_one_stall_says_nothing_more(monkeypatch):
    assert not _hints(_run(monkeypatch, [STALL])), 'one stall is not a pattern'


def test_a_long_session_with_pictures_starts_the_count_again(monkeypatch):
    assert not _hints(_run(monkeypatch, [STALL, GOOD_THEN_STALL, GOOD_THEN_STALL]))


def test_another_end_between_two_stalls_breaks_the_row(monkeypatch):
    assert not _hints(_run(monkeypatch, [STALL, MODE, STALL]))


def test_the_hint_is_once_per_run(monkeypatch):
    total = {'sent': 0, 'shown': 0, 'sessions': 0}
    assert len(_hints(_run(monkeypatch, [STALL] * 2, total=total))) == 1
    assert not _hints(_run(monkeypatch, [STALL] * 2, total=total))


def test_the_stall_line_keeps_its_prefix_and_says_the_screen_mode(monkeypatch):
    import test_sender_stall as ss
    monkeypatch.setattr(ep_pc, 'STALL_S', 1.0)
    monkeypatch.setattr(ep_pc, 'display_mode', lambda display: (1920, 1080, 144))
    r, lines, took, rx = ss.run_session(monkeypatch, 'stall', 8.0)
    stalled = [ln for ln in lines if ln.startswith('encoder stalled: no picture from ffmpeg')]
    assert len(stalled) == 1 and r['err'] == 'encoder stalled', (r, lines)
    assert 'restarting the pipeline; screen now 1920x1080 at 144 Hz; pictures from this ffmpeg: ' in stalled[0]
    assert '.exe' not in stalled[0].split('restarting the pipeline')[1]  # never the program in front (foreground.py)


def test_a_killed_ffmpeg_still_there_after_3_s_is_one_log_line(monkeypatch):
    import test_sender_stall as ss
    real_wait = subprocess.Popen.wait
    waited = getattr(ep_pc, 'FFMPEG_EXIT_S', 3)

    def slow_wait(self, timeout=None):
        if timeout == waited:
            real_wait(self)                      # the fake ffmpeg is gone; this run is told that it was not
            raise subprocess.TimeoutExpired(self.args, timeout)
        return real_wait(self, timeout)
    monkeypatch.setattr(subprocess.Popen, 'wait', slow_wait)
    monkeypatch.setattr(ep_pc, 'STALL_S', 1.0)
    r, lines, took, rx = ss.run_session(monkeypatch, 'stall', 8.0)
    said = [ln for ln in lines if ln.startswith('the stopped ffmpeg (pid ')]
    assert len(said) == 1 and 'had not exited 3 s after it was stopped' in said[0], lines


def test_stall_details_without_a_known_mode_never_raise(monkeypatch):
    assert ep_pc.stall_details(0, 12) == '; screen now not read; pictures from this ffmpeg: 12'
    monkeypatch.setattr(ep_pc, 'display_mode', lambda display: 1 / 0)
    assert ep_pc.stall_details(0, object()) == '; screen now not read; pictures from this ffmpeg: not counted'
