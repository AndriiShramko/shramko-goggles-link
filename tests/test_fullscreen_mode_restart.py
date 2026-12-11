"""Train 1.6.9 C1: a game in exclusive fullscreen changes the display mode and ddagrab ends.

Reports A-20261211-0007 (10 restarts), A-20261210-0014 (12), A-20261209-0019, A-20261207-0009, A-20261205-0006;
issues #77 and #76. The stand-in for ffmpeg is the session result: the capture ended by itself after N shown
frames with the stderr of the report. Expected: after that ddagrab error with >= 30 shown frames the restart waits
0.2 s (1.0 s before) and the run prints the hint once; every other end keeps 1.0 s and prints no hint.
"""
from types import SimpleNamespace

import eyepiece_pc as ep_pc

# the last stderr line of the report logs ("Screen capture stopped (...)" in A-20261211-0007)
MODE_ERR = ('[out#0/h264 @ 000002a74a2c1a40] video:81234KiB audio:0KiB\n'
            '[fc#0 @ 000002a74a38b680] Terminating thread with error: Generic error in an external library')
OTHER_ERR = 'Error while filtering: Invalid argument\nConversion failed!'


def _run(monkeypatch, ends, capture='ddagrab', total=None):
    """ends: [(err, shown)] sessions that ended by themselves, then one that ends the run."""
    queue = [{'reason': 'ended', 'err': err, 'shown': shown, 'sent': shown, 'seconds': 5.0} for err, shown in ends]
    queue.append({'reason': 'probe done', 'err': '', 'shown': 0, 'sent': 0})
    sleeps, lines = [], []

    def session(args, ffmpeg, cap, encoder, fps):
        return queue.pop(0)
    monkeypatch.setattr(ep_pc, 'session', session)
    monkeypatch.setattr(ep_pc.time, 'sleep', sleeps.append)
    args = SimpleNamespace(fps=100, gpu_paths=None, frames=0, recorder=None)
    total = total if total is not None else {'sent': 0, 'shown': 0, 'sessions': 0}
    assert ep_pc._stream_one(args, 'ffmpeg', capture, 'h264_nvenc', total, [], lines.append) is False
    assert not queue
    return sleeps, lines, total


def _hints(lines):
    return [ln for ln in lines if ln == ep_pc.MODE_CHANGE_HINT]


def test_mode_change_restarts_after_0_2_s_and_says_it_once(monkeypatch):
    sleeps, lines, _ = _run(monkeypatch, [(MODE_ERR, 100)] * 3)
    assert sleeps == [0.2, 0.2, 0.2], sleeps
    assert len(_hints(lines)) == 1, lines
    stopped = [i for i, ln in enumerate(lines) if ln.startswith('Screen capture stopped (')]
    assert len(stopped) == 3 and stopped[0] < lines.index(ep_pc.MODE_CHANGE_HINT) < stopped[1], lines
    assert 'Generic error in an external library' in lines[stopped[0]]
    assert ep_pc.MODE_CHANGE_HINT == ('A game in exclusive fullscreen changed the screen mode, so the picture '
                                      'restarted. Set the game to borderless (windowed) fullscreen, or to 1920x1080.')


def test_the_hint_is_once_per_run_across_captures(monkeypatch):
    total = {'sent': 0, 'shown': 0, 'sessions': 0}
    _run(monkeypatch, [(MODE_ERR, 100)], total=total)
    sleeps, lines, _ = _run(monkeypatch, [(MODE_ERR, 100)], total=total)
    assert sleeps == [0.2] and not _hints(lines), lines


def test_other_errors_keep_1_s_and_no_hint(monkeypatch):
    sleeps, lines, _ = _run(monkeypatch, [(OTHER_ERR, 100), ('', 100)])
    assert sleeps == [1.0, 1.0] and not _hints(lines), (sleeps, lines)


def test_the_mode_error_before_30_shown_frames_keeps_the_quick_fail_path(monkeypatch):
    sleeps, lines, _ = _run(monkeypatch, [(MODE_ERR, 5), (MODE_ERR, 29)])
    assert sleeps == [1.0, 1.0] and not _hints(lines), (sleeps, lines)
    assert sum(ln.startswith('Capture ended after') for ln in lines) == 2


def test_another_grabber_with_the_same_text_keeps_1_s(monkeypatch):
    sleeps, lines, _ = _run(monkeypatch, [(MODE_ERR, 100)], capture='gdigrab')
    assert sleeps == [1.0] and not _hints(lines), (sleeps, lines)


def test_mixed_ends_keep_their_own_wait(monkeypatch):
    sleeps, lines, _ = _run(monkeypatch, [(OTHER_ERR, 100), (MODE_ERR, 100), (OTHER_ERR, 100)])
    assert sleeps == [1.0, 0.2, 1.0] and len(_hints(lines)) == 1, (sleeps, lines)


# ---- review fixa M1: the window shows the hint (gui/stream.py line() -> ONE 'notice' -> Home home.mode_change)

class _Sink:
    def __init__(self):
        self.got = []

    def _emit(self, name, payload):
        self.got.append((name, payload))


def _notices(sink):
    return [p for n, p in sink.got if n == 'notice']


def test_the_window_gets_one_mode_change_notice_per_session():
    from gui import stream
    sink = _Sink()
    ev = stream.Events(sink, 'receiver')
    ev.line('Screen capture stopped (Generic error in an external library); starting it again.')
    ev.line('  ' + ep_pc.MODE_CHANGE_HINT)
    ev.line(ep_pc.MODE_CHANGE_HINT)
    assert _notices(sink) == [{'kind': 'receiver', 'id': 'mode_change', 'n': 0, 'gpu': None,
                               'text': ep_pc.MODE_CHANGE_HINT}], sink.got
    again = _Sink()                      # a new session says it again, once
    ev2 = stream.Events(again, 'receiver')
    ev2.line(ep_pc.MODE_CHANGE_HINT)
    ev2.line(ep_pc.MODE_CHANGE_HINT)
    assert [p['id'] for p in _notices(again)] == ['mode_change'], again.got
    assert ep_pc.MODE_CHANGE_HINT.startswith(stream.MODE_CHANGE_LINE)


def test_home_shows_the_mode_change_words_in_every_language():
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    home = (root / 'gui' / 'ui' / 'screens' / 'home.html').read_text(encoding='utf-8')
    assert "p.id === 'mode_change'" in home and "ggl.t('home.mode_change')" in home
    files = sorted((root / 'gui' / 'ui' / 'i18n').glob('*.json'))
    assert len(files) >= 2
    for p in files:
        words = json.loads(p.read_text(encoding='utf-8'))
        assert words.get('home.mode_change', '').strip(), p.name
        if p.stem == 'en':
            assert words['home.mode_change'] == ep_pc.MODE_CHANGE_HINT
