"""Picture framing: which part of the Mac's screen fills the goggles."""
import re
import shutil
import subprocess
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import gl_picture  # noqa: E402

UPSTREAM_FIT = ('scale=1920:1080:force_original_aspect_ratio=decrease:flags=bicubic,'
                'pad=1920:1080:(ow-iw)/2:(oh-ih)/2,format=nv12')
UPSTREAM_ZOOMED = 'crop=iw/1.5:ih/1.5,' + UPSTREAM_FIT


def screen_command(video_filter: str) -> list:
    return ['ffmpeg', '-f', 'avfoundation', '-i', 'Capture screen 0:none', '-vf', video_filter,
            '-c:v', 'h264_videotoolbox', 'pipe:1']


def filter_of(command: list) -> str:
    return command[command.index('-vf') + 1]


class PictureValues(unittest.TestCase):
    def test_the_default_is_the_whole_screen_in_the_centre(self):
        picture = gl_picture.Picture()

        self.assertTrue(picture.is_default)
        self.assertEqual((picture.mode, picture.pan_x, picture.pan_y), ('fit', 0.5, 0.5))

    def test_an_unknown_mode_is_refused(self):
        with self.assertRaises(ValueError):
            gl_picture.Picture(mode='stretch')

    def test_a_position_outside_the_screen_is_refused(self):
        for bad in (-0.1, 1.1, float('nan')):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                gl_picture.Picture(pan_x=bad)

    def test_the_command_line_text_becomes_a_position(self):
        self.assertEqual(gl_picture.unit_interval('0.25'), 0.25)

    def test_a_wrong_command_line_text_is_refused(self):
        for bad in ('left', '2', '-1', 'nan'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                gl_picture.unit_interval(bad)


class Rewrite(unittest.TestCase):
    def test_fill_crops_a_16_to_9_part_and_scales_it_without_bars(self):
        command = screen_command(UPSTREAM_FIT)

        result = gl_picture.rewrite(command, gl_picture.Picture(mode='fill'))

        self.assertEqual(filter_of(result),
                         'crop=min(iw\\,ih*1920/1080)/1:min(ih\\,iw*1080/1920)/1:(iw-ow)*0.5:(ih-oh)*0.5,'
                         'scale=1920:1080:flags=bicubic,format=nv12')

    def test_fill_keeps_the_zoom_the_sender_chose(self):
        result = gl_picture.rewrite(screen_command(UPSTREAM_ZOOMED),
                                    gl_picture.Picture(mode='fill', pan_x=0.0, pan_y=1.0))

        self.assertIn('/1.5:min(ih\\,iw*1080/1920)/1.5:(iw-ow)*0:(ih-oh)*1,', filter_of(result))

    def test_fit_with_zoom_moves_the_zoomed_part(self):
        result = gl_picture.rewrite(screen_command(UPSTREAM_ZOOMED), gl_picture.Picture(pan_x=1.0))

        self.assertEqual(filter_of(result), 'crop=iw/1.5:ih/1.5:(iw-ow)*1:(ih-oh)*0.5,' + UPSTREAM_FIT)

    def test_the_default_picture_changes_nothing(self):
        command = screen_command(UPSTREAM_ZOOMED)

        self.assertEqual(gl_picture.rewrite(command, gl_picture.Picture()), command)

    def test_the_given_command_is_never_changed_in_place(self):
        command = screen_command(UPSTREAM_FIT)
        before = list(command)

        result = gl_picture.rewrite(command, gl_picture.Picture(mode='fill'))

        self.assertEqual(command, before)
        self.assertIsNot(result, command)

    def test_filters_around_the_fit_stay(self):
        command = screen_command('setpts=(RTCTIME-17000000)/(TB*1000000),' + UPSTREAM_FIT + ',hwupload')

        video_filter = filter_of(gl_picture.rewrite(command, gl_picture.Picture(mode='fill')))

        self.assertTrue(video_filter.startswith('setpts=(RTCTIME-17000000)/(TB*1000000),crop='))
        self.assertTrue(video_filter.endswith(',format=nv12,hwupload'))

    def test_a_command_without_the_known_fit_is_left_alone(self):
        for command in (['ffmpeg', '-f', 'lavfi', '-i', 'testsrc2', '-vf', 'format=nv12'],
                        ['ffmpeg', '-i', 'pipe:0'], ['ffmpeg', '-vf']):
            with self.subTest(command=command):
                self.assertEqual(gl_picture.rewrite(command, gl_picture.Picture(mode='fill')), command)


class Install(unittest.TestCase):
    def sender(self, video_filter: str = UPSTREAM_FIT):
        return types.SimpleNamespace(
            encoder_command=lambda *_a, **_k: screen_command(video_filter))

    def test_the_sender_builds_its_command_through_the_picture(self):
        sender, lines = self.sender(), []

        gl_picture.install(sender, gl_picture.Picture(mode='fill'), lines.append)

        self.assertIn('crop=min(', filter_of(sender.encoder_command('ffmpeg', 'desktop')))
        self.assertEqual(len(lines), 1)

    def test_the_default_picture_leaves_the_sender_untouched(self):
        sender = self.sender()
        original = sender.encoder_command

        gl_picture.install(sender, gl_picture.Picture(), lambda _line: None)

        self.assertIs(sender.encoder_command, original)

    def test_an_unknown_upstream_filter_is_reported_once_and_streams_unchanged(self):
        sender, lines = self.sender('scale=1280:720,format=nv12'), []
        gl_picture.install(sender, gl_picture.Picture(mode='fill'), lines.append)

        first = sender.encoder_command()
        sender.encoder_command()

        self.assertEqual(filter_of(first), 'scale=1280:720,format=nv12')
        self.assertEqual(len([line for line in lines if 'not applied' in line]), 1)


UPSTREAM_SENDER = Path(__file__).resolve().parents[3] / 'eyepiece-pc'     # the core: this repository


@unittest.skipUnless((UPSTREAM_SENDER / 'eyepiece_pc.py').is_file(), 'upstream sources are not here')
class RealUpstream(unittest.TestCase):
    """The filter the shipped upstream sender builds for a Mac screen is the one we know."""

    def mac_command(self, zoom: float) -> list:
        sys.path.insert(0, str(UPSTREAM_SENDER))
        self.addCleanup(sys.path.remove, str(UPSTREAM_SENDER))
        import eyepiece_pc
        return eyepiece_pc.encoder_command('ffmpeg', 'desktop', 50, 40, 0, 1, encoder='h264_videotoolbox',
                                           capture='avfoundation', zoom=zoom)

    def test_fill_reaches_the_real_command(self):
        for zoom in (1.0, 1.75):
            with self.subTest(zoom=zoom):
                result = gl_picture.rewrite(self.mac_command(zoom), gl_picture.Picture(mode='fill'))

                self.assertIn('crop=min(iw\\,ih*1920/1080)/%g:' % zoom, filter_of(result))
                self.assertNotIn('pad=', filter_of(result))


@unittest.skipUnless(shutil.which('ffmpeg'), 'ffmpeg is not installed')
class RealFfmpeg(unittest.TestCase):
    """ffmpeg itself accepts the filters and delivers 1920x1080 from an ultrawide picture."""

    def output_size(self, picture, upstream_filter: str) -> str:
        """Size of the picture ffmpeg makes from a 3440x1440 screen, as 'WxH'."""
        video_filter = filter_of(gl_picture.rewrite(screen_command(upstream_filter), picture))
        done = subprocess.run(
            ['ffmpeg', '-hide_banner', '-loglevel', 'info', '-f', 'lavfi', '-i',
             'testsrc2=size=3440x1440:rate=1', '-frames:v', '1', '-vf',
             video_filter + ',showinfo', '-f', 'null', '-'],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        found = re.search(r'Parsed_showinfo.* s:(\d+x\d+)', done.stderr)
        self.assertIsNotNone(found, done.stderr)
        return found.group(1)

    def test_every_combination_delivers_the_goggles_size(self):
        for mode in gl_picture.MODES:
            for upstream in (UPSTREAM_FIT, UPSTREAM_ZOOMED):
                for pan in (0.0, 0.3, 1.0):
                    with self.subTest(mode=mode, upstream=upstream[:12], pan=pan):
                        size = self.output_size(gl_picture.Picture(mode=mode, pan_x=pan, pan_y=pan),
                                                upstream)

                        self.assertEqual(size, '1920x1080')


if __name__ == '__main__':
    unittest.main()
