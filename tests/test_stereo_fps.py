"""--experimental-3d (local): DJI's 3D timing runs both screens at 59.9 Hz, so the 3D stream keeps 60 pictures per
second; outside 3D the rule stays as it was (50 or 100 for the ~100 Hz panel). And the 3D source: the whole screen
is stretched into a 2560x720 stream, and the screen asked for is 2560x1440 (16:9, 1280 columns per eye)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eyepiece_pc  # noqa: E402


def test_60_is_lowered_to_50_outside_3d():
    assert eyepiece_pc.STEREO['on'] is False
    fps, note = eyepiece_pc.normalize_fps(60)
    assert fps == 50 and 'using 50 instead' in note


def test_60_stays_in_3d_and_the_rule_comes_back_after():
    eyepiece_pc.set_stereo(True)
    try:
        assert eyepiece_pc.normalize_fps(60) == (60, None)
        assert eyepiece_pc.normalize_fps(50) == (50, None)
        assert eyepiece_pc.normalize_fps(30)[0] == 50          # other odd rates still go to an allowed one
        assert (eyepiece_pc.WIDTH, eyepiece_pc.HEIGHT) == eyepiece_pc.STEREO_SIZE
    finally:
        eyepiece_pc.set_stereo(False)
    assert eyepiece_pc.normalize_fps(60)[0] == 50
    assert (eyepiece_pc.WIDTH, eyepiece_pc.HEIGHT) == (1920, 1080)


def test_3d_asks_for_a_2560x1440_screen_and_gives_the_rule_back():
    from web360 import display
    assert display.TARGET == (1920, 1080)
    eyepiece_pc.set_stereo(True)
    try:
        assert display.TARGET == (2560, 1440) == eyepiece_pc.STEREO_DESKTOP
        assert eyepiece_pc.STEREO_DESKTOP[0] == eyepiece_pc.STEREO_SIZE[0]          # no sideways scaling
        assert eyepiece_pc.STEREO_DESKTOP[0] * 9 == eyepiece_pc.STEREO_DESKTOP[1] * 16
        assert eyepiece_pc.KEEP_ASPECT == ''                                         # stretched, no black bars
        uhd = display.Mode(3840, 2160, 60, 32)
        modes = [display.Mode(3840, 2160, 60, 32), display.Mode(2560, 1440, 60, 32), display.Mode(2560, 1440, 30, 32),
                 display.Mode(1920, 1080, 60, 32)]
        assert display.choose_match(uhd, modes) == (display.Mode(2560, 1440, 60, 32), '')
        assert display.choose_match(uhd, [m for m in modes if m.width != 2560]) == (None, 'none')   # the mode stays
        assert display.choose_match(display.Mode(2560, 1440, 60, 32), modes) == (None, 'same')
        assert display.match_wanted(display.Mode(1920, 1080, 60, 32)) is False       # a smaller screen stays too
    finally:
        eyepiece_pc.set_stereo(False)
    assert display.TARGET == (1920, 1080)
    assert eyepiece_pc.KEEP_ASPECT == ':force_original_aspect_ratio=decrease'
