"""Entry point and event channel of the macOS backend (no goggles needed)."""
import io
import json
import unittest
from unittest import mock

from fakes import Recorder

import gl_backend
import gl_events
import gl_session


class Events(unittest.TestCase):
    def test_every_event_is_one_json_line_with_the_protocol_version(self):
        out = io.StringIO()

        gl_events.Emitter(out).emit('stats', shown_fps=99.5)

        self.assertEqual(json.loads(out.getvalue()), {'v': 1, 'event': 'stats', 'shown_fps': 99.5})
        self.assertTrue(out.getvalue().endswith('\n'))

    def test_a_multi_line_text_becomes_one_log_event_per_line(self):
        rec = Recorder()

        rec.emitter.log('first\nsecond')

        self.assertEqual([e['text'] for e in rec.of('log')], ['first', 'second'])

    def test_unknown_states_and_error_codes_are_refused(self):
        rec = Recorder()

        with self.assertRaises(ValueError):
            rec.emitter.state('flying')
        with self.assertRaises(ValueError):
            rec.emitter.error('whatever', 'text')

    def test_a_closed_listener_never_raises_and_is_written_to_only_once(self):
        class DeadPipe:
            def __init__(self):
                self.writes = 0

            def write(self, _text):
                self.writes += 1
                raise BrokenPipeError

            def flush(self):
                pass
        pipe = DeadPipe()
        emitter = gl_events.Emitter(pipe)

        emitter.log('one')
        emitter.state('stopping')

        self.assertTrue(emitter.listener_gone)
        self.assertEqual(pipe.writes, 1)

    def test_logging_from_a_signal_handler_cannot_deadlock(self):
        out = io.StringIO()
        emitter = gl_events.Emitter(out)

        with emitter._lock:                 # the main thread is inside emit() when the signal lands
            emitter.log('from the handler')

        self.assertIn('from the handler', out.getvalue())

    def test_non_ascii_text_stays_readable(self):
        rec = Recorder()

        rec.emitter.log('Brille – bereit')

        self.assertIn('Brille – bereit', rec.buffer.getvalue())


class Cli(unittest.TestCase):
    def test_run_takes_sender_options_after_the_separator(self):
        args = gl_backend.parse_cli(['run', '--source', 'test', '--', '--zoom', '1.5', '--fps', '100'])

        self.assertEqual((args.command, args.source, args.sender_args),
                         ('run', 'test', ['--zoom', '1.5', '--fps', '100']))

    def test_run_defaults_to_the_desktop(self):
        args = gl_backend.parse_cli(['run'])

        self.assertEqual((args.source, args.once, args.sender_args), ('desktop', False, []))

    def test_run_shows_the_whole_screen_centred_unless_told_otherwise(self):
        args = gl_backend.parse_cli(['run'])

        self.assertEqual((args.picture, args.pan_x, args.pan_y), ('fit', 0.5, 0.5))

    def test_run_takes_the_picture_before_the_separator(self):
        args = gl_backend.parse_cli(['run', '--picture', 'fill', '--pan-x', '0', '--pan-y', '0.75',
                                     '--', '--zoom', '2'])

        self.assertEqual((args.picture, args.pan_x, args.pan_y, args.sender_args),
                         ('fill', 0.0, 0.75, ['--zoom', '2']))

    def test_a_position_outside_the_screen_is_refused(self):
        with self.assertRaises(SystemExit), mock.patch('sys.stderr', io.StringIO()):
            gl_backend.parse_cli(['run', '--pan-x', '1.5'])

    def test_a_command_is_required(self):
        with self.assertRaises(SystemExit), mock.patch('sys.stderr', io.StringIO()):
            gl_backend.parse_cli([])


class LibusbPath(unittest.TestCase):
    def test_the_environment_wins(self):
        path = gl_backend.libusb_path(env={'GL_LIBUSB': '/app/libusb.dylib'}, exists=lambda p: True)

        self.assertEqual(path, '/app/libusb.dylib')

    def test_a_missing_environment_file_falls_back_to_homebrew(self):
        homebrew = gl_backend.LIBUSB_CANDIDATES[0]

        path = gl_backend.libusb_path(env={'GL_LIBUSB': '/gone'}, exists=lambda p: p == homebrew)

        self.assertEqual(path, homebrew)

    def test_none_when_nothing_is_there(self):
        self.assertIsNone(gl_backend.libusb_path(env={}, exists=lambda p: False))


class Main(unittest.TestCase):
    def run_main(self, argv, dispatch):
        rec = Recorder()
        with mock.patch.object(gl_backend, 'dispatch', dispatch):
            code = gl_backend.main(argv, events=rec.emitter)
        return code, rec

    def test_a_clean_run_exits_zero_and_says_so(self):
        code, rec = self.run_main(['run'], lambda args, events: None)

        self.assertEqual(code, 0)
        self.assertEqual(rec.states(), ['starting'])
        self.assertEqual(rec.events[-1], {'v': 1, 'event': 'exit', 'code': 0})

    def test_a_fatal_problem_becomes_an_error_event_and_exit_one(self):
        def dispatch(args, events):
            raise gl_session.Fatal('adb_missing', 'adb not found')

        code, rec = self.run_main(['run'], dispatch)

        self.assertEqual(code, 1)
        self.assertEqual(rec.errors(), ['adb_missing'])

    def test_a_second_copy_exits_three(self):
        def dispatch(args, events):
            raise gl_session.Fatal('second_copy', 'already running')

        code, _ = self.run_main(['run'], dispatch)

        self.assertEqual(code, gl_backend.EXIT_SECOND_COPY)

    def test_ctrl_c_is_a_normal_end(self):
        def dispatch(args, events):
            raise KeyboardInterrupt

        code, rec = self.run_main(['run'], dispatch)

        self.assertEqual(code, 0)
        self.assertEqual(rec.errors(), [])

    def test_an_upstream_refusal_text_reaches_the_app(self):
        def dispatch(args, events):
            raise SystemExit('receiver file hook_menu.so does not match SHA256SUMS.txt; nothing was pushed')

        code, rec = self.run_main(['run'], dispatch)

        self.assertEqual(code, 1)
        self.assertIn('SHA256SUMS', rec.of('error')[0]['text'])

    def test_an_unexpected_exception_never_dies_silently(self):
        def dispatch(args, events):
            raise ZeroDivisionError('boom')

        code, rec = self.run_main(['run'], dispatch)

        self.assertEqual(code, 1)
        self.assertEqual(rec.errors(), ['internal'])
        self.assertIn('ZeroDivisionError', rec.of('error')[0]['text'])
        self.assertEqual(rec.events[-1]['event'], 'exit')


class ParentWatch(unittest.TestCase):
    def test_the_stop_starts_when_the_app_is_gone(self):
        gone = []

        thread = gl_backend.watch_parent(io.BytesIO(b''), lambda: gone.append(True))
        thread.join(timeout=5)

        self.assertEqual(gone, [True])

    def test_a_closed_stdin_counts_as_gone_too(self):
        gone = []
        stream = io.BytesIO(b'')
        stream.close()

        thread = gl_backend.watch_parent(stream, lambda: gone.append(True))
        thread.join(timeout=5)

        self.assertEqual(gone, [True])

    def run_with_open_stdin(self, stream_expression):
        """A real child process whose stdin pipe stays open (as the app keeps it) while it exits."""
        import subprocess
        import sys
        from pathlib import Path
        backend = str(Path(gl_backend.__file__).resolve().parent)
        code = ('import sys, time; sys.path.insert(0, %r); import gl_backend; '
                'gl_backend.watch_parent(%s, lambda: None); time.sleep(0.3)' % (backend, stream_expression))
        child = subprocess.Popen([sys.executable, '-c', code], stdin=subprocess.PIPE,
                                 stderr=subprocess.PIPE)
        try:
            return child.wait(timeout=30), child.stderr.read().decode()
        finally:
            child.stdin.close()
            child.stderr.close()

    def test_the_backend_exits_cleanly_while_the_app_still_holds_the_pipe(self):
        code, stderr = self.run_with_open_stdin('gl_backend.parent_pipe()')

        self.assertEqual((code, stderr), (0, ''))

    def test_the_flag_is_off_by_default(self):
        self.assertFalse(gl_backend.parse_cli(['detect']).watch_parent)
        self.assertTrue(gl_backend.parse_cli(['--watch-parent', 'run']).watch_parent)


class PyDeps(unittest.TestCase):
    def test_the_bundled_package_folder_is_put_on_the_path(self):
        import sys
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            try:
                gl_backend.add_pydeps_to_path(env={'GL_PYDEPS': folder})

                self.assertEqual(sys.path[0], folder)
            finally:
                sys.path.remove(folder)

    def test_a_missing_folder_is_ignored(self):
        import sys
        before = list(sys.path)

        gl_backend.add_pydeps_to_path(env={'GL_PYDEPS': '/nonexistent-pydeps'})

        self.assertEqual(sys.path, before)


class GuardAndTools(unittest.TestCase):
    def test_missing_adb_is_named(self):
        deps = mock.Mock()
        deps.deploy.find_adb.side_effect = SystemExit('adb not found; set SHRAMKO_ADB')

        with self.assertRaises(gl_session.Fatal) as ctx:
            gl_backend.open_adb(deps)

        self.assertEqual(ctx.exception.code, 'adb_missing')

    def test_missing_ffmpeg_is_named(self):
        deps = mock.Mock()
        deps.eyepiece_pc.find_ffmpeg.side_effect = SystemExit('ffmpeg not found; set SHRAMKO_FFMPEG')

        with self.assertRaises(gl_session.Fatal) as ctx:
            gl_backend.check_ffmpeg(deps)

        self.assertEqual(ctx.exception.code, 'ffmpeg_missing')

    def test_missing_upstream_sources_are_named(self):
        import pathlib
        with self.assertRaises(gl_session.Fatal) as ctx:
            gl_backend.add_upstream_to_path(pathlib.Path('/nonexistent-upstream'))

        self.assertEqual(ctx.exception.code, 'internal')


if __name__ == '__main__':
    unittest.main()
