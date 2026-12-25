"""Lane 187-small, item 9: the three ScreenCaptureKit helpers ask the system for an interval shorter than 1/fps
(tinkerglass-org/eyepiece-pc issue #11: with exactly 1/fps a 100 Hz screen gives 86-90 pictures a second), and a limit
keeps the rate that was asked for on a faster screen.

No Mac here: the Swift text is read and its two formulas are run as Python. The same rule is tested in Swift by
mac-app/app/Tests/GogglesLinkCoreTests/CapturePaceTests.swift (macOS CI).
"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'mac-app' / 'app' / 'Sources'
CORE, SOURCE = APP / 'GogglesLinkCore' / 'CapturePace.swift', APP / 'gl-capture' / 'ScreenSource.swift'
NATIVE, BRIDGE = ROOT / 'macos-native' / 'sgl-capture.swift', ROOT / 'mac' / 'mac_capture.swift'


def text(path):
    return path.read_text(encoding='utf-8') if path.is_file() else ''


def interval(path, fps, capture_fps=240):
    """Seconds of minimumFrameInterval that `path` sets at `fps` pictures a second."""
    value = re.search(r'minimumFrameInterval = (.+)', text(path)).group(1).strip()
    if value.startswith('CapturePace.captureInterval('):
        body = re.search(r'static func captureInterval\([^)]*\) -> CMTime \{\s*(.+)', text(CORE if path == SOURCE else path))
        value = body.group(1).strip()
    m = re.fullmatch(r'CMTime\(value: (\d+), timescale: CMTimeScale\((.+)\)\)', value)
    names = {'fps': fps, 'framesPerSecond': fps, 'captureFps': capture_fps, 'max': max}
    expr = re.sub(r'\b(?:options|opts)\.', '', m.group(2)).replace(' / ', ' // ')
    return int(m.group(1)) / eval(expr, {'__builtins__': {}}, names)


@pytest.mark.parametrize('path', [SOURCE, NATIVE, BRIDGE], ids=lambda p: p.name)
@pytest.mark.parametrize('fps', [30, 60, 90, 100])
def test_the_interval_is_a_little_shorter_than_one_picture(path, fps):
    got = interval(path, fps, capture_fps=fps)          # --capture-fps = --fps: the case that lost pictures
    assert got == pytest.approx(1 / (1.2 * fps)), (path.name, got * fps)
    assert interval(BRIDGE, fps) == pytest.approx(1 / 240)          # its usual ceiling stays


class Pace:
    """CapturePace of `path`, run from its own Swift lines."""

    def __init__(self, path, fps):
        body = re.search(r'mutating func takes\(at now: Double\) -> Bool \{(.+?)\n    \}', text(path), re.S).group(1)
        lines = [ln.strip() for ln in body.strip().splitlines()]
        assert lines[0] == 'guard now >= due else { return false }' and lines[2] == 'return true' and len(lines) == 3
        assert lines[1].startswith('due = ')
        self.rule, self.period, self.due = lines[1][len('due = '):], 1 / fps, float('-inf')

    def takes(self, now):
        if not now >= self.due:
            return False
        self.due = eval(self.rule, {'__builtins__': {}}, {'max': max, 'due': self.due, 'period': self.period, 'now': now})
        return True


@pytest.mark.parametrize('path', [CORE, NATIVE], ids=lambda p: p.name)
@pytest.mark.parametrize('fps, screen, jitter, low, high', [
    (100, 100, 0.001, 999, 1000),       # the screen's own rate: an early picture is not lost
    (100, 120, 0.0, 999, 1001),         # a 120 Hz Mac: the asked 100, not 120
    (60, 72, 0.0005, 599, 601), (60, 60, 0.002, 599, 600)])
def test_the_limit_keeps_the_asked_rate(path, fps, screen, jitter, low, high):
    pace = Pace(path, fps)
    sent = sum(pace.takes(i / screen - (jitter if i % 2 else 0)) for i in range(10 * screen))
    assert low <= sent <= high, sent


def test_a_pause_saves_up_no_burst():
    pace = Pace(CORE, 100)
    assert [pace.takes(t) for t in (0, 5, 5.001, 5.002, 5.009, 5.0101)] == [True, True, True, False, False, True]


@pytest.mark.parametrize('path', [SOURCE, NATIVE], ids=lambda p: p.name)
def test_a_picture_over_the_rate_is_kept_for_the_still_screen(path):
    """The last picture before the screen goes still may be one over the rate: the repeat timer must have it."""
    body = re.search(r'didOutputSampleBuffer.+?\n    \}', text(path), re.S).group(0)
    kept = max(body.find('latest = picture'), body.find('lastBuffer = pixelBuffer'))
    assert 0 < kept < body.index('guard pace.takes(at:') < max(body.find('send(picture'), body.find('encoder.encode('))
