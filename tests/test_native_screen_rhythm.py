"""The native helper's timing after the live runs on DJI Goggles 3 (2026-12-06): the --fps cap on a fixed grid, at
most one picture per refresh of the screen, the sender's freshness limit on the same rate, and how that meets the
step rule of 1.6.7 (a low rate is load only while the helper is busy).

No GPU and no helper build here: the sender's side, and facts of the helper's source that CI cannot ask a build
for. The rates themselves were measured with the real helper (windows-native/README.md, The picture rate).
"""
from pathlib import Path

import pytest

import eyepiece_pc as e
import native_sender as native
from test_native_sender_win import run_session
from test_step_policy import run

ROOT = Path(__file__).resolve().parent.parent
CPP = (ROOT / 'windows-native' / 'sgl-capture-win.cpp').read_text(encoding='utf-8')
README = (ROOT / 'windows-native' / 'README.md').read_text(encoding='utf-8')
MAIN = CPP[CPP.index('    // ---- loop: capture (newest wins)'):]


# ---------------------------------------------------------------- the sender's freshness limit
@pytest.mark.parametrize('fps, mode, want', [
    (100, (1920, 1080, 60), 60),        # a 60 Hz screen in a 100 fps stream: pictures are 16.7 ms apart
    (100, (1920, 1080, 59), 59),
    (100, (3840, 2160, 30), 30),        # a 4K TV at 30 Hz
    (50, (1920, 1080, 60), 50),         # the stream is the slower one
    (100, (1920, 1080, 100), 100),
    (100, (1920, 1080, 144), 100),
    (100, (1920, 1080, 0), 100),        # "hardware default": not known
    (100, (1920, 1080, 1), 100),        # Windows' "default rate" marker
    (100, (1920, 1080, 5), 100),        # nonsense is not taken
    (100, None, 100),                   # no monitor name: not known
])
def test_freshness_counts_with_the_screens_rate_when_it_is_the_slower_one(fps, mode, want):
    assert native.fresh_fps(fps, mode) == want


def test_a_native_session_counts_late_with_the_screens_rate(monkeypatch, tmp_path):
    made = []

    class Recorded(e.FreshQueue):
        def __init__(self, fps, *a, **k):
            super().__init__(fps, *a, **k)
            made.append(fps)
    monkeypatch.setattr(e, 'FreshQueue', Recorded)
    monkeypatch.setattr(e, 'display_mode', lambda display: (1920, 1080, 60))
    run_session(monkeypatch, tmp_path / 'a', life_s=1.0)
    assert made and set(made) == {60}                       # the session's stream is 100 fps
    made.clear()
    monkeypatch.setattr(e, 'display_mode', lambda display: None)
    run_session(monkeypatch, tmp_path / 'b', life_s=1.0)
    assert made and set(made) == {100}


def test_a_native_pan_session_counts_late_with_the_streams_rate(monkeypatch, tmp_path):
    # the helper's screen rule and rc_fps are off in pan mode (its pictures follow the head, up to --fps on any
    # screen): counted with the screen's 60 Hz, late would be 33 ms instead of 20 ms in the head-tracked mode
    made = []

    class Recorded(e.FreshQueue):
        def __init__(self, fps, *a, **k):
            super().__init__(fps, *a, **k)
            made.append(fps)
    monkeypatch.setattr(e, 'FreshQueue', Recorded)
    monkeypatch.setattr(e, 'display_mode', lambda display: (1920, 1080, 60))
    run_session(monkeypatch, tmp_path, life_s=1.0, pan=True, margin=(2304, 1296))
    assert made and set(made) == {100}


def test_late_on_a_60_hz_screen_is_two_of_its_periods():
    q = e.FreshQueue(native.fresh_fps(100, (1920, 1080, 60)), 1, clock=lambda: 0.0)
    q.put('P1', False, t=0.0)
    assert q.pick(0.030) == ('P1', False)                   # 30 ms: late in 10 ms periods, not in 16.7 ms ones
    q.put('P2', False, t=0.040)
    assert q.pick(0.075) is None                            # 35 ms: late here too


# ---------------------------------------------------------------- the helper
def test_the_fps_cap_is_a_fixed_grid():
    assert 'uint64_t next = (due_at ? due_at : last_emit + interval) - std::min<uint64_t>(interval / 20, 500);' in MAIN
    # after a picture the grid moves on by one interval; after a pause longer than one it starts again
    assert 'due_at = (due_at && t0 < due_at + interval) ? due_at + interval : t0 + interval;' in MAIN
    assert MAIN.index('bool ok = enc->encode(target, idr, ref, outs);') < MAIN.index('due_at = (due_at && t0 <')


def _pictures(changes, fps, late_us, grid):
    """Picture times of the helper's --fps cap for screen changes at `changes` (us), each wake-up `late_us` late:
    a picture goes when a change is waiting and the cap allows it. `grid` False = the cap of before (from the last
    picture's own start)."""
    interval = 1e6 / fps
    slack = min(interval / 20, 500)
    due_at, last, out, i = 0, -interval, [], 0
    while i < len(changes):
        nxt = ((due_at if (grid and due_at) else last + interval)) - slack
        t0 = max(changes[i], nxt) + late_us
        out.append(t0)
        last = t0
        if grid:
            due_at = due_at + interval if (due_at and t0 < due_at + interval) else t0 + interval
        while i < len(changes) and changes[i] <= t0:          # newest wins: the changes so far are in this picture
            i += 1
    return out


def _rate(ts):
    return (len(ts) - 1) / ((ts[-1] - ts[0]) / 1e6)


def test_late_wake_ups_do_not_slow_the_grid_down():
    # a 60 Hz screen under a 50 fps cap, the helper waking up 1.5 ms late each time
    changes = [i * 1e6 / 60 for i in range(1200)]
    assert _rate(_pictures(changes, 50, 1500, grid=False)) < 48.5      # 48.2-49.6 measured before
    on_grid = _pictures(changes, 50, 1500, grid=True)
    assert abs(_rate(on_grid) - 50) < 0.1                              # 50.00 measured
    assert min(b - a for a, b in zip(on_grid, on_grid[1:])) >= 1e6 / 60 - 1   # never two inside one refresh


def test_one_picture_per_screen_refresh():
    rule = MAIN[MAIN.index('bool screen_rule = '):]
    rule = rule[:rule.index('bool credit = ')]
    assert 'bool screen_rule = screen_hz && screen_hz < fps && !pan;' in rule      # not in pan mode
    assert 'uint64_t gap_min = period * 9 / 10;' in rule
    assert 'bool late_change = dirty && t_change >= last_emit + gap_min;' in rule
    assert 'next = last_emit + ((late_change || want_idr) ? gap_min : period - std::min<uint64_t>(period / 20, 500));' \
        in rule
    # every change notes its time: a new desktop, a pointer move, a new pointer shape
    assert MAIN.count('t_change = now_us();') == 3
    # the wait is not counted as busy: busy runs from the compose's start
    assert MAIN.index('bool screen_rule = ') < MAIN.index('uint64_t t0 = now_us();')


def test_the_screens_rate_is_read_at_the_start_and_not_for_a_synthetic_run():
    assert 'int screen_rate = 1;' in CPP
    assert 'else if (a == "--no-screen-rate") o.screen_rate = 0;' in CPP
    # a synthetic run has no screen: the switch is refused there, not ignored
    assert 'if (o.synthetic && !o.screen_rate) { logf("--synthetic takes no --no-screen-rate (it has no screen)");' in CPP
    assert 'if (o.screen_rate && out0.p && SUCCEEDED(out0->GetDesc(&od)) &&' in CPP   # --synthetic has no screen
    assert 'EnumDisplaySettingsW(od.DeviceName, ENUM_CURRENT_SETTINGS, &dm)' in CPP
    assert 'dm.dmDisplayFrequency >= 20 && dm.dmDisplayFrequency <= 1000' in CPP
    assert 'int screen_hz = read_screen_hz();' in CPP
    assert '#pragma comment(lib, "user32.lib")' in CPP


def test_a_mode_change_during_the_stream_reads_the_rate_again():
    # A game can change the refresh rate during a stream (1.6.9 live: twice in 300 s). The helper does not restart
    # then: Desktop Duplication is lost and duplicated again. The rule and the rate control follow the new rate.
    lost = CPP[CPP.index('if (hr == DXGI_ERROR_ACCESS_LOST || hr == DXGI_ERROR_INVALID_CALL) {'):]
    lost = lost[:lost.index('continue;\n        }')]
    assert lost.index('if (!duplicate()) break;') < lost.index('int hz = read_screen_hz();')
    assert 'if (hz != screen_hz) {' in lost
    assert 'logf("screen now %d Hz (was %d Hz)", hz, screen_hz);' in lost
    assert lost.index('screen_hz = hz;') < lost.index('enc->reconfigure(rc_fps(fps), bitrate);')


def test_the_rate_control_counts_with_the_screens_rate():
    # not in pan mode: there the pictures follow the head at up to --fps, the screen's rate would give them too many bytes
    assert ('auto rc_fps = [&](int want) { return (screen_hz && screen_hz < want && !(o.pan_ppd > 0)) ? screen_hz '
            ': want; };') in CPP
    assert 'open_encoder(o, dev, adapter, pic_w, pic_h, rc_fps(o.fps))' in CPP
    assert 'open_encoder(o, dev, adapter, synth::W, synth::H, o.fps)' in CPP       # --synthetic: its own clock
    assert CPP.count('enc->reconfigure(rc_fps(fps), bitrate)') == 3    # the fps and bitrate commands, a new rate
    assert 'enc->reconfigure(fps, bitrate)' not in CPP


def test_the_start_line_names_the_screens_rate():
    assert 'ref every %d, "\n         "screen %d Hz%s",' in CPP
    line = ('sgl-capture-win: capture output 0 of NVIDIA GeForce RTX 2060 SUPER, 3840x2160 -> 1920x1080, nvenc, '
            '100 fps cap, 30.0 Mbit/s, keyint 100, ref every 1, screen 60 Hz, colour shift 2.25,0.5')
    assert native._START_LINE.search(line)                  # the sender still logs it as the start line


def test_usage_and_readme_name_the_rule():
    assert CPP.count('[--no-screen-rate]') == 2              # the header comment and usage()
    assert '| `--no-screen-rate` |' in README
    assert 'native_sender.fresh_fps' in README
    assert 'screen 60 Hz`' in README


# ---------------------------------------------------------------- and the step rule of 1.6.7
def test_a_screen_slower_than_the_stream_is_not_load():
    # 100 fps asked, a 60 Hz screen: about 60 pictures a second with the helper waiting for the screen
    # (busy 24 % on the PC). Under the 95 % bar, but the helper is not busy: no step to 50.
    assert run(300, lambda t, f: 59.5, busy_of=lambda t, f: 0.24)[0] == []
    # a 30 Hz screen (the 4K TV of the maintainers' laptop): the same
    assert run(300, lambda t, f: 30.0, busy_of=lambda t, f: 0.12)[0] == []
    # a helper that is busy all the time is still load, whatever the screen
    assert run(60, lambda t, f: 59.5, busy_of=lambda t, f: 0.95)[0][0] == (6, 50, 50)
