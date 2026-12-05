"""Lane u161-f1, review 28 round 2 fixes (R3-R6, D1): the reviewer's adversary tests
(`C:/dev/ggl-wt/review-28/test_u161-f1_adversary_r2.py`) adapted, plus the cases each fix adds. Fakes only: the
real gui/stream.Session with a fake core; run_bridge / choose_settings with a fake prewarm runner and the pinned
goggles-bridge's real check_encoder. No launcher, no goggles, no adb, no USB, no ffmpeg run."""
import sys
import time
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'orchestrator')]

import bridge_goggles2 as bridge  # noqa: E402
from gui import stream  # noqa: E402

PLAN = ('Goggles 2 / Integra (by USB layout): picture at 100 fps, 32 Mbps, ddagrab + nvenc. Reads the identity '
        'first; only ZV900 / ZV901 get the picture.')
READY_ROW = "[bridge] {'event': 'ready', 'model': 'DJI Goggles Integra', 'identity': 'E3T ZV901 AC SIM'}"
USB_WAIT = ('Waiting for the goggles on USB. Switch them on and connect the USB data cable (not a charge-only one). '
            'Close DJI Assistant 2.')
# FFmpeg (N-113238) with the bridge's -filter_complex form and a capture filter it does not have
NO_DDAGRAB = ("[AVFilterGraph @ 000001c2696f7700] No such filter: 'ddagrab'\n"
              "Failed to set value 'ddagrab=output_idx=0:framerate=100:draw_mouse=1,hwdownload,format=bgra[v]' for "
              "option 'filter_complex': Filter not found\nError parsing global options: Filter not found\n")
# the NVENC session refusal seen live 03.12 with gfxcapture on a hybrid Intel + NVIDIA laptop (bridge.NVENC_REFUSED)
NVENC_REFUSED = ('[h264_nvenc @ 0000020a] OpenEncodeSessionEx failed: no encode device (1): (no details)\n'
                 '[h264_nvenc @ 0000020a] No capable devices found\n'
                 'Error while opening encoder - maybe incorrect parameters such as bit_rate, rate, width or height\n')


@pytest.fixture(autouse=True)
def _no_switches(monkeypatch):
    for name in (bridge.ENC_ENV, bridge.F1_ENV, bridge.PREWARM_ENV):
        monkeypatch.delenv(name, raising=False)


# -- R3: the window's steps around the encoder test ------------------------------------------------------------------
class Core:
    """A bridge session as the launcher runs it in the window: the instance guard first (checks_passed), then
    bridge_path() -> run_bridge's lines."""

    def __init__(self, lines):
        self.lines = lines

    def run(self, options, events):
        events.checks_passed()
        for line in self.lines:
            events.line(line)
        return 0, ''

    def begin_stop(self):
        pass

    def request_stop(self):
        return 'sent'

    def interrupt(self, th):
        pass

    def stop_once(self):
        pass

    def web360_stop(self):
        pass


def _steps_of(lines, monkeypatch):
    monkeypatch.setattr(stream.Events, 'timer', lambda s, fn: types.SimpleNamespace(daemon=False, start=lambda: None))
    seen = []
    session = stream.Session(Core(lines), emit=lambda n, p: seen.append((n, dict(p))), join_s=2.0)
    session.run_session('bridge', [])
    deadline = time.monotonic() + 5
    while session._thread is not None and time.monotonic() < deadline:
        time.sleep(0.01)
    return [p for n, p in seen if n == 'status' and p.get('step_id')]


def _before_answer(statuses):
    out = []
    for p in statuses:
        if p['step_id'] == 'answered':
            break
        out.append((p['step_id'], p['step_n']))
    return out


def test_r3_encoder_test_comes_before_the_virtual_flight_wait(monkeypatch):
    """Adversary b1: instance guard -> PREWARM_TEXT -> plan -> Virtual Flight hint -> answer. The window shows the
    encoder test as step 0 and only then the wait for Virtual Flight (with its hint); the number never goes back."""
    st = _steps_of([bridge.PREWARM_TEXT, PLAN, bridge.VIRTUAL_FLIGHT_HINT.splitlines()[0], READY_ROW,
                    bridge.READY_TEXT], monkeypatch)
    before = _before_answer(st)
    assert before == [('starting', 0), ('encoder_test', 0), ('looking', 1)], before
    test = next(p for p in st if p['step_id'] == 'encoder_test')
    assert test['state'] == 'starting' and test['step'] == 'Testing the video encoder on this PC'
    looking = next(p for p in st if p['step_id'] == 'looking')
    assert looking['hint'] == stream.BRIDGE_WAIT_HINT and looking['usual_s'] == 1
    assert [p['step_id'] for p in st][-1] == 'sending'


def test_r3_encoder_test_after_the_usb_wait_keeps_the_step_number(monkeypatch):
    """The goggles were not on USB at Start: the launcher's wait_for_device says its line (step 1) before run_bridge
    tests the encoder. The test then shows as part of that wait (step 1), never as step 0 again."""
    st = _steps_of([USB_WAIT, bridge.PREWARM_TEXT, PLAN, READY_ROW, bridge.READY_TEXT], monkeypatch)
    before = _before_answer(st)
    assert before == [('starting', 0), ('usb', 1), ('encoder_test', 1), ('looking', 1)], before


def test_r3_prewarm_off_waits_after_the_plan_line(monkeypatch):
    """SHRAMKO_BRIDGE_PREWARM=off (A/B only): no encoder test line; the plan line begins the wait."""
    st = _steps_of([PLAN, READY_ROW, bridge.READY_TEXT], monkeypatch)
    assert [(p['step_id'], p['step_n']) for p in st] == [('starting', 0), ('looking', 1), ('answered', 2),
                                                         ('sending', 3)]
