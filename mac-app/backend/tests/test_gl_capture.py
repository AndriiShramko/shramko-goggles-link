"""The app's own capture helper replaces ffmpeg for screen grabs."""
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import gl_capture  # noqa: E402
import gl_picture  # noqa: E402

HELPER = '/Applications/Goggles Link.app/Contents/MacOS/gl-capture'
UPSTREAM = Path(__file__).resolve().parents[3] / 'eyepiece-pc'     # the core: this repository


def fake_sender() -> types.SimpleNamespace:
    """A sender whose encoder_command has the upstream parameter names."""
    def encoder_command(ffmpeg, source, fps, mbit, display, keyframe_s, frames=0, encoder='h264_nvenc',
                        capture='ddagrab', out='pipe:1', zoom=1.0, framing='annexb', pipe_input=()):
        grab = 'testsrc2' if source == 'test' else capture
        return [ffmpeg, '-f', grab, '-vf', 'scale=1920:1080:force_original_aspect_ratio=decrease:'
                'flags=bicubic,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,format=nv12', '-c:v', encoder, out]
    return types.SimpleNamespace(encoder_command=encoder_command)


def installed(capture: gl_capture.Capture) -> types.SimpleNamespace:
    sender = fake_sender()
    gl_capture.install(sender, capture, lambda line: None)
    return sender


def value_after(command: list, option: str) -> str:
    return command[command.index(option) + 1]


class CaptureValues(unittest.TestCase):
    def test_a_helper_path_is_required(self):
        with self.assertRaises(ValueError):
            gl_capture.Capture(helper='')

    def test_a_window_id_must_be_positive(self):
        for bad in (0, -3):
            with self.assertRaises(ValueError):
                gl_capture.Capture(helper=HELPER, window=bad)

    def test_window_id_parses_text_and_refuses_zero(self):
        self.assertEqual(gl_capture.window_id('4711'), 4711)
        with self.assertRaises(ValueError):
            gl_capture.window_id('0')
        with self.assertRaises(ValueError):
            gl_capture.window_id('abc')

    def test_a_helper_is_usable_only_as_an_executable_file(self):
        yes, no = (lambda path: True), (lambda path: False)

        self.assertTrue(gl_capture.is_usable(HELPER, is_file=yes, can_run=yes))
        self.assertFalse(gl_capture.is_usable(HELPER, is_file=no, can_run=yes))
        self.assertFalse(gl_capture.is_usable(HELPER, is_file=yes, can_run=no))
        self.assertFalse(gl_capture.is_usable('', is_file=yes, can_run=yes))


class HelperCommand(unittest.TestCase):
    def test_a_screen_grab_with_the_apple_encoder_starts_the_helper(self):
        sender = installed(gl_capture.Capture(helper=HELPER))

        command = sender.encoder_command('ffmpeg', 'desktop', 100, 40, 1, 1, encoder='h264_videotoolbox',
                                         capture='avfoundation')

        self.assertEqual(command[:2], [HELPER, 'stream'])
        self.assertEqual(value_after(command, '--display'), '1')
        self.assertEqual(value_after(command, '--fps'), '100')
        self.assertEqual(value_after(command, '--mbit'), '40')
        self.assertEqual(value_after(command, '--keyframe-seconds'), '1')
        self.assertNotIn('--frames', command)
        self.assertNotIn('--discard', command)

    def test_the_probe_asks_for_a_few_frames_and_no_output(self):
        sender = installed(gl_capture.Capture(helper=HELPER))

        command = sender.encoder_command('ffmpeg', 'desktop', 50, 20, 0, 1, frames=6, out='null',
                                         encoder='h264_videotoolbox', capture='avfoundation')

        self.assertEqual(value_after(command, '--frames'), '6')
        self.assertIn('--discard', command)

    def test_a_window_replaces_the_display(self):
        sender = installed(gl_capture.Capture(helper=HELPER, window=4711))

        command = sender.encoder_command('ffmpeg', 'desktop', 50, 40, 0, 1, encoder='h264_videotoolbox',
                                         capture='avfoundation')

        self.assertEqual(value_after(command, '--window'), '4711')
        self.assertNotIn('--display', command)

    def test_framing_and_zoom_reach_the_helper(self):
        picture = gl_picture.Picture(mode='fill', pan_x=0.25, pan_y=1.0)
        sender = installed(gl_capture.Capture(helper=HELPER, picture=picture))

        command = sender.encoder_command('ffmpeg', 'desktop', 50, 40, 0, 1, zoom=1.5,
                                         encoder='h264_videotoolbox', capture='avfoundation')

        self.assertEqual(value_after(command, '--picture'), 'fill')
        self.assertEqual(value_after(command, '--zoom'), '1.5')
        self.assertEqual(value_after(command, '--pan-x'), '0.25')
        self.assertEqual(value_after(command, '--pan-y'), '1')


class FrameRateInThePicture(unittest.TestCase):
    def test_the_stream_gets_the_frame_rate_stamp(self):
        sender = installed(gl_capture.Capture(helper=HELPER, show_fps=True))

        command = sender.encoder_command('ffmpeg', 'desktop', 50, 40, 0, 1, encoder='h264_videotoolbox',
                                         capture='avfoundation')

        self.assertIn('--show-fps', command)

    def test_a_probe_gets_no_stamp(self):
        sender = installed(gl_capture.Capture(helper=HELPER, show_fps=True))

        command = sender.encoder_command('ffmpeg', 'desktop', 50, 20, 0, 1, frames=6, out='null',
                                         encoder='h264_videotoolbox', capture='avfoundation')

        self.assertNotIn('--show-fps', command)

    def test_without_the_wish_there_is_no_stamp(self):
        sender = installed(gl_capture.Capture(helper=HELPER))

        command = sender.encoder_command('ffmpeg', 'desktop', 50, 40, 0, 1, encoder='h264_videotoolbox',
                                         capture='avfoundation')

        self.assertNotIn('--show-fps', command)


class FfmpegStays(unittest.TestCase):
    def test_the_test_picture_stays_with_ffmpeg(self):
        sender = installed(gl_capture.Capture(helper=HELPER))

        command = sender.encoder_command('ffmpeg', 'test', 50, 40, 0, 1, encoder='h264_videotoolbox',
                                         capture='avfoundation')

        self.assertEqual(command[0], 'ffmpeg')

    def test_x264_stays_with_ffmpeg_and_keeps_the_framing(self):
        picture = gl_picture.Picture(mode='fill')
        sender = installed(gl_capture.Capture(helper=HELPER, picture=picture))

        command = sender.encoder_command('ffmpeg', 'desktop', 50, 40, 0, 1, encoder='libx264',
                                         capture='avfoundation')

        self.assertEqual(command[0], 'ffmpeg')
        self.assertIn('crop=', value_after(command, '-vf'))

    def test_one_window_never_becomes_the_whole_screen(self):
        sender = installed(gl_capture.Capture(helper=HELPER, window=4711))

        for encoder, capture in (('libx264', 'avfoundation'), ('h264_videotoolbox', 'avfoundation'),
                                 ('libx264', 'x11grab')):
            command = sender.encoder_command('ffmpeg', 'desktop', 50, 40, 0, 1, encoder=encoder, capture=capture)

            self.assertEqual(command[:4], [HELPER, 'stream', '--window', '4711'])
        with self.assertRaises(ValueError):
            sender.encoder_command('ffmpeg', 'desktop', 50, 40, 0, 1, encoder='h264_videotoolbox',
                                   capture='avfoundation', framing='flv')

    def test_flv_framing_stays_with_ffmpeg(self):
        sender = installed(gl_capture.Capture(helper=HELPER))

        command = sender.encoder_command('ffmpeg', 'desktop', 50, 40, 0, 1, encoder='h264_videotoolbox',
                                         capture='avfoundation', framing='flv')

        self.assertEqual(command[0], 'ffmpeg')

    def test_installing_says_what_is_captured(self):
        lines = []

        gl_capture.install(fake_sender(), gl_capture.Capture(helper=HELPER, window=7), lines.append)

        self.assertEqual(len(lines), 1)
        self.assertIn('window 7', lines[0])


class BackendChoice(unittest.TestCase):
    """gl_backend decides between the helper and ffmpeg."""

    def setUp(self):
        import gl_backend
        import gl_session
        self.backend, self.session = gl_backend, gl_session
        self.lines = []

    def choose(self, argv: list, usable: bool) -> list:
        sender = fake_sender()
        self.backend.install_capture(self.backend.parse_cli(argv), sender, self.lines.append,
                                     is_usable=lambda path: usable)
        return sender.encoder_command('ffmpeg', 'desktop', 50, 40, 0, 1, encoder='h264_videotoolbox',
                                      capture='avfoundation')

    def test_a_usable_helper_takes_the_screen_grab(self):
        command = self.choose(['run', '--capture-helper', HELPER, '--window', '12'], usable=True)

        self.assertEqual(command[:2], [HELPER, 'stream'])
        self.assertEqual(value_after(command, '--window'), '12')

    def test_without_a_helper_ffmpeg_grabs_the_screen(self):
        command = self.choose(['run'], usable=False)

        self.assertEqual(command[0], 'ffmpeg')
        self.assertEqual(self.lines, [])

    def test_a_missing_helper_is_logged_and_ffmpeg_takes_over(self):
        command = self.choose(['run', '--capture-helper', HELPER], usable=False)

        self.assertEqual(command[0], 'ffmpeg')
        self.assertIn('not found', self.lines[0])

    def test_the_frame_rate_wish_reaches_the_helper(self):
        command = self.choose(['run', '--capture-helper', HELPER, '--show-fps'], usable=True)

        self.assertIn('--show-fps', command)

    def test_the_frame_rate_wish_without_the_helper_is_explained(self):
        command = self.choose(['run', '--show-fps'], usable=False)

        self.assertEqual(command[0], 'ffmpeg')
        self.assertIn('not shown', self.lines[0])

    def test_a_window_without_the_helper_is_an_error(self):
        with self.assertRaises(self.session.Fatal) as raised:
            self.choose(['run', '--capture-helper', HELPER, '--window', '12'], usable=False)

        self.assertEqual(raised.exception.code, 'bad_options')


@unittest.skipUnless((UPSTREAM / 'eyepiece_pc.py').is_file(), 'upstream sender not present')
class RealUpstream(unittest.TestCase):
    """The wrapper depends on upstream's parameter names: this fails when an update renames them."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(UPSTREAM))
        import eyepiece_pc
        cls.sender = types.SimpleNamespace(encoder_command=eyepiece_pc.encoder_command)
        gl_capture.install(cls.sender, gl_capture.Capture(helper=HELPER), lambda line: None)

    def test_the_stream_command_of_the_real_sender_becomes_the_helper(self):
        command = self.sender.encoder_command('ffmpeg', 'desktop', 100, 40, 0, 1, encoder='h264_videotoolbox',
                                              capture='avfoundation', zoom=2.0)

        self.assertEqual(command[:2], [HELPER, 'stream'])
        self.assertEqual(value_after(command, '--zoom'), '2')

    def test_the_probe_command_of_the_real_sender_becomes_the_helper(self):
        command = self.sender.encoder_command('ffmpeg', 'desktop', 50, 20, 0, 1, frames=6, out='null',
                                              encoder='h264_videotoolbox', capture='avfoundation')

        self.assertEqual(value_after(command, '--frames'), '6')
        self.assertIn('--discard', command)

    def test_the_real_test_picture_is_still_ffmpeg(self):
        command = self.sender.encoder_command('ffmpeg', 'test', 50, 40, 0, 1, encoder='h264_videotoolbox',
                                              capture='avfoundation')

        self.assertEqual(command[0], 'ffmpeg')
        self.assertIn('testsrc2=size=1920x1080:rate=50', command)


if __name__ == '__main__':
    unittest.main()
