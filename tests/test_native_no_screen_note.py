"""Offer 1 of #160 (yes, 2026-12-06): with the native helper the session log says when the screen gives no new
desktop frame for a while. Desktop Duplication gives none while the display is off or asleep (the helper then
repeats its last picture 10 times a second, `screen 0` in its STAT lines), nor while nothing on the screen
changes; the sender cannot tell the two apart, so the line names both, once for a quiet stretch.
"""
from pathlib import Path

import native_sender as native
from test_native_sender_win import run_session

README = (Path(__file__).resolve().parent.parent / 'windows-native' / 'README.md').read_text(encoding='utf-8')


def _w(screen_fps, seconds=3.0):
    return {'busy': 0.01, 'out_fps': 10.0, 'screen_fps': screen_fps, 'repeat_fps': 10.0, 'skipped': 0,
            'seconds': seconds}


def test_no_line_without_a_stat_window_or_while_frames_come():
    watch = native.ScreenWatch()
    assert watch.window(None, 0.0) is None               # no STAT line came: nothing to judge
    for t in range(0, 60, 3):
        assert watch.window(_w(0.4), float(t)) is None   # a slow screen is not a quiet one


def test_one_line_after_ten_quiet_seconds_and_none_more_in_that_stretch():
    watch = native.ScreenWatch()
    said = [watch.window(_w(0), float(t)) for t in range(3, 61, 3)]
    lines = [s for s in said if s]
    assert len(lines) == 1 and said.index(lines[0]) == 3          # 4 windows of 3 s: 12 s >= 10 s
    assert lines[0].startswith('native capture: no new desktop frame for 12 s.')
    assert 'nothing on this screen changed' in lines[0] and 'display is off or asleep' in lines[0]


def test_a_new_quiet_stretch_says_it_again_only_after_the_gap():
    watch = native.ScreenWatch()
    t = 0.0

    def quiet(seconds):
        nonlocal t
        out = []
        for _ in range(int(seconds // 3)):
            t += 3.0
            out.append(watch.window(_w(0), t))
        return [s for s in out if s]
    assert len(quiet(15)) == 1
    t += 3.0
    watch.window(_w(30), t)                                       # frames again: a new stretch may follow
    assert quiet(15) == []                                        # within NO_SCREEN_NOTE_GAP_S of the line
    t += native.NO_SCREEN_NOTE_GAP_S
    watch.window(_w(30), t)
    assert len(quiet(15)) == 1


def test_a_session_with_a_quiet_screen_says_it_once(monkeypatch, tmp_path):
    monkeypatch.setattr(native, 'NO_SCREEN_NOTE_S', 2.0)
    r, g, helper, seen, lines = run_session(monkeypatch, tmp_path, life_s=7.0, helper_args=['--screen-quiet'])
    notes = [ln for ln in lines if ln.startswith('native capture: no new desktop frame')]
    assert len(notes) == 1, lines


def test_a_session_with_new_frames_says_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr(native, 'NO_SCREEN_NOTE_S', 2.0)
    r, g, helper, seen, lines = run_session(monkeypatch, tmp_path, life_s=4.5)
    assert not any(ln.startswith('native capture: no new desktop frame') for ln in lines), lines


def test_the_readme_says_it():
    assert 'After 10 s without a new desktop frame the sender says so in the log' in README
    assert native.NO_SCREEN_NOTE_S == 10.0 and native.NO_SCREEN_NOTE_GAP_S == 600.0
