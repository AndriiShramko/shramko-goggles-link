"""Session flows of the macOS backend, with fakes (no goggles needed)."""
import unittest

import fakes
from fakes import FakeAdb, FakeGoggles, Recorder, make_deps

import gl_session
from gl_session import Fatal, StreamOptions


class ParseStats(unittest.TestCase):
    def test_reads_the_numbers_of_a_sender_status_line(self):
        line = '12.3 Mbit/s | send 99.8 fps | lat p50 11.2 p95 14.9 ms | shown 98.7 fps | paused False'

        numbers = gl_session.parse_stats(line)

        self.assertEqual(numbers, dict(send_fps=99.8, lat_p50_ms=11.2, lat_p95_ms=14.9, shown_fps=98.7))

    def test_returns_none_for_other_lines(self):
        self.assertIsNone(gl_session.parse_stats('encoder stalled: no picture from ffmpeg'))
        self.assertIsNone(gl_session.parse_stats(None))


class SenderArgv(unittest.TestCase):
    def test_puts_the_fixed_options_first_and_keeps_the_extra_ones(self):
        argv = gl_session.sender_argv(StreamOptions(source='test', sender_args=('--zoom', '1.5')))

        self.assertEqual(argv, ['--source', 'test', '--keyframe-seconds', '1', '--headtrack', '--quiet',
                                '--zoom', '1.5'])

    def test_refuses_an_unknown_source(self):
        with self.assertRaises(Fatal) as ctx:
            gl_session.sender_argv(StreamOptions(source='webcam'))
        self.assertEqual(ctx.exception.code, 'bad_options')

    def test_wrong_sender_option_is_refused_before_any_goggles_contact(self):
        deps, calls, _ = make_deps()

        with self.assertRaises(Fatal) as ctx:
            gl_session.checked_sender_args(deps, StreamOptions(sender_args=('--bogus',)))

        self.assertEqual(ctx.exception.code, 'bad_options')
        self.assertNotIn('open', calls)


class WaitForGoggles(unittest.TestCase):
    def test_waits_until_the_goggles_appear_and_reports_the_state_once(self):
        goggles = FakeGoggles()
        deps, _, slept = make_deps(open_results=[fakes.NotConnected(), fakes.NotConnected(), goggles])
        rec = Recorder()

        found = gl_session.wait_for_goggles(deps, rec.emitter)

        self.assertIs(found, goggles)
        self.assertEqual(rec.states(), ['waiting_usb'])
        self.assertEqual(slept, [gl_session.USB_POLL_S] * 2)

    def test_reports_when_another_app_holds_the_goggles(self):
        deps, _, _ = make_deps(open_results=[fakes.UsbBusy(), FakeGoggles()])
        rec = Recorder()

        gl_session.wait_for_goggles(deps, rec.emitter)

        self.assertEqual(rec.states(), ['usb_busy'])

    def test_another_dji_device_ends_the_session_without_waiting(self):
        deps, _, slept = make_deps(open_results=[fakes.NotGoggles3('DJI Avata')])

        with self.assertRaises(Fatal) as ctx:
            gl_session.wait_for_goggles(deps, Recorder().emitter)

        self.assertEqual(ctx.exception.code, 'not_goggles3')
        self.assertEqual(slept, [])

    def test_two_goggles_end_the_session(self):
        deps, _, _ = make_deps(open_results=[fakes.TwoGoggles('two')])

        with self.assertRaises(Fatal) as ctx:
            gl_session.wait_for_goggles(deps, Recorder().emitter)

        self.assertEqual(ctx.exception.code, 'two_goggles')

    def test_missing_libusb_is_named(self):
        class NoBackendError(ValueError):
            pass
        deps, _, _ = make_deps(open_results=[NoBackendError('No backend available')])

        with self.assertRaises(Fatal) as ctx:
            gl_session.wait_for_goggles(deps, Recorder().emitter)

        self.assertEqual(ctx.exception.code, 'libusb_missing')

    def test_unknown_usb_errors_are_not_swallowed(self):
        deps, _, _ = make_deps(open_results=[OSError('pipe error')])

        with self.assertRaises(OSError):
            gl_session.wait_for_goggles(deps, Recorder().emitter)


class ReachServiceMode(unittest.TestCase):
    def test_goggles_already_in_service_mode_get_no_enable_packet(self):
        goggles = FakeGoggles(adb_mode=True)
        deps, _, _ = make_deps(open_results=[goggles])

        gl_session.reach_service_mode(deps, FakeAdb(), Recorder().emitter)

        self.assertEqual(goggles.enabled, 0)

    def test_enables_service_mode_and_waits_for_adb(self):
        goggles = FakeGoggles()
        deps, _, _ = make_deps(open_results=[goggles])
        rec = Recorder()

        info = gl_session.reach_service_mode(deps, FakeAdb(online_after=3), rec.emitter)

        self.assertEqual(goggles.enabled, 1)
        self.assertEqual(info['firmware'], '01.00.1400')
        self.assertEqual(rec.states(), ['enabling_service', 'waiting_adb'])
        self.assertEqual(rec.of('device')[0]['firmware'], '01.00.1400')

    def test_goggles_that_refuse_service_mode_end_the_session(self):
        deps, _, _ = make_deps(open_results=[FakeGoggles(enable_ok=False)])

        with self.assertRaises(Fatal) as ctx:
            gl_session.reach_service_mode(deps, FakeAdb(online_after=99), Recorder().emitter)

        self.assertEqual(ctx.exception.code, 'service_mode_failed')

    def test_adb_that_never_sees_the_goggles_ends_the_session(self):
        deps, _, slept = make_deps(open_results=[FakeGoggles()])

        with self.assertRaises(Fatal) as ctx:
            gl_session.reach_service_mode(deps, FakeAdb(online_after=10_000), Recorder().emitter)

        self.assertEqual(ctx.exception.code, 'adb_never_online')
        self.assertEqual(len(slept), gl_session.ADB_WAIT_S)


class RunStream(unittest.TestCase):
    def test_normal_run_deploys_streams_and_ends_in_stopped(self):
        deps, calls, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)], run_results=[{'sent': 5}])
        rec = Recorder()

        total = gl_session.run_stream(deps, FakeAdb(), StreamOptions(), rec.emitter)

        self.assertEqual(total, {'sent': 5})
        self.assertEqual(calls, ['parse_args', 'open', 'deploy', 'run', 'shield'])
        self.assertEqual(rec.states(), ['deploying', 'starting_stream', 'stopped'])

    def test_checked_stop_runs_when_the_session_wrote_to_the_goggles(self):
        session = {'selinux_wrote': True, 'receiver_started': True}
        deps, calls, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)], run_results=[{}],
                                   session=session)
        rec = Recorder()

        gl_session.run_stream(deps, FakeAdb(), StreamOptions(), rec.emitter)

        self.assertEqual(calls.count('stop_receiver'), 1)
        self.assertEqual(rec.states()[-2:], ['stopping', 'stopped'])

    def test_checked_stop_runs_on_ctrl_c_too(self):
        session = {'receiver_started': True}
        deps, calls, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)],
                                   run_results=[KeyboardInterrupt()], session=session)

        with self.assertRaises(KeyboardInterrupt):
            gl_session.run_stream(deps, FakeAdb(), StreamOptions(), Recorder().emitter)

        self.assertIn('stop_receiver', calls)

    def test_interrupts_are_shielded_before_the_goggles_are_set_back(self):
        session = {'receiver_started': True}
        deps, calls, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)],
                                   run_results=[KeyboardInterrupt()], session=session)

        with self.assertRaises(KeyboardInterrupt):
            gl_session.run_stream(deps, FakeAdb(), StreamOptions(), Recorder().emitter)

        self.assertLess(calls.index('shield'), calls.index('stop_receiver'))

    def test_the_stop_still_runs_when_the_app_is_gone_and_its_pipe_is_closed(self):
        session = {'receiver_started': True, 'selinux_wrote': True}
        deps, calls, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)],
                                   run_results=[KeyboardInterrupt()], session=session)
        rec = Recorder()
        rec.buffer.close()                  # every write now raises ValueError, as a dead pipe raises OSError

        with self.assertRaises(KeyboardInterrupt):
            gl_session.run_stream(deps, FakeAdb(), StreamOptions(), rec.emitter)

        self.assertIn('stop_receiver', calls)
        self.assertFalse(session['selinux_wrote'])
        self.assertTrue(rec.emitter.listener_gone)

    def test_the_real_shield_makes_a_second_interrupt_harmless(self):
        import os
        import signal
        before = signal.getsignal(signal.SIGINT)
        try:
            gl_session.ignore_interrupts()

            os.kill(os.getpid(), signal.SIGINT)     # would raise KeyboardInterrupt without the shield

            self.assertEqual(signal.getsignal(signal.SIGINT), signal.SIG_IGN)
        finally:
            signal.signal(signal.SIGINT, before)

    def test_no_stop_is_sent_when_nothing_of_ours_runs(self):
        deps, calls, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)], run_results=[{}])

        gl_session.run_stream(deps, FakeAdb(), StreamOptions(), Recorder().emitter)

        self.assertNotIn('stop_receiver', calls)

    def test_lost_goggles_are_set_up_again_when_they_come_back(self):
        deps, calls, slept = make_deps(open_results=[FakeGoggles(adb_mode=True)],
                                       run_results=[fakes.GogglesLost('unplugged'), {'sent': 1}])
        rec = Recorder()

        gl_session.run_stream(deps, FakeAdb(), StreamOptions(), rec.emitter)

        self.assertEqual(calls.count('deploy'), 2)
        self.assertEqual(calls.count('run'), 2)
        self.assertIn('reconnecting', rec.states())
        self.assertIn(gl_session.RECONNECT_PAUSE_S, slept)

    def test_once_ends_instead_of_waiting_for_the_goggles(self):
        deps, calls, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)],
                                   run_results=[fakes.GogglesLost('unplugged')])

        gl_session.run_stream(deps, FakeAdb(), StreamOptions(once=True), Recorder().emitter)

        self.assertEqual(calls.count('run'), 1)

    def test_selinux_mismatch_is_never_retried(self):
        deps, calls, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)],
                                   deploy_results=[fakes.SelinuxWriteMismatch('read-back differs')])

        with self.assertRaises(Fatal) as ctx:
            gl_session.run_stream(deps, FakeAdb(), StreamOptions(), Recorder().emitter)

        self.assertEqual(ctx.exception.code, 'deploy_safety_stop')
        self.assertEqual(calls.count('deploy'), 1)

    def test_setup_starts_over_when_the_goggles_went_away_during_it(self):
        deps, calls, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)],
                                   deploy_results=[RuntimeError('adb shell failed'), None],
                                   run_results=[{}])
        adb = FakeAdb(present=False)

        gl_session.run_stream(deps, adb, StreamOptions(), Recorder().emitter)

        self.assertEqual(calls.count('deploy'), 2)

    def test_setup_failure_with_goggles_present_ends_the_session(self):
        deps, calls, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)],
                                   deploy_results=[SystemExit('/vendor is a verified (dm) device')])

        with self.assertRaises(Fatal) as ctx:
            gl_session.run_stream(deps, FakeAdb(present=True), StreamOptions(), Recorder().emitter)

        self.assertEqual(ctx.exception.code, 'deploy_failed')
        self.assertIn('/vendor', str(ctx.exception))
        self.assertEqual(calls.count('deploy'), 1)

    def test_setup_gives_up_after_the_round_limit(self):
        deps, calls, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)],
                                   deploy_results=[RuntimeError('gone')])

        with self.assertRaises(Fatal):
            gl_session.run_stream(deps, FakeAdb(present=False), StreamOptions(), Recorder().emitter)

        self.assertEqual(calls.count('deploy'), gl_session.MAX_SETUP_ROUNDS)

    def test_encoder_failure_is_reported_as_such(self):
        deps, _, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)],
                               run_results=[fakes.StreamError('no encoder worked')])

        with self.assertRaises(Fatal) as ctx:
            gl_session.run_stream(deps, FakeAdb(), StreamOptions(), Recorder().emitter)

        self.assertEqual(ctx.exception.code, 'encode_failed')


class Callbacks(unittest.TestCase):
    def wired(self):
        deps, _, _ = make_deps()
        rec = Recorder()
        args = deps.eyepiece_pc.parse_args([])
        gl_session._wire_callbacks(deps, FakeAdb(), args, rec.emitter, lambda: None)
        return args, rec

    def test_status_lines_become_stats_events(self):
        args, rec = self.wired()

        args.on_stats('1 | send 100.0 fps | lat p50 9.0 p95 12.0 ms | shown 99.0 fps | paused False')

        self.assertEqual(rec.of('stats')[0]['shown_fps'], 99.0)

    def test_other_sender_lines_reach_the_log(self):
        args, rec = self.wired()

        args.on_stats('encoder stalled: no picture from ffmpeg for 5 s')

        self.assertEqual(rec.of('stats'), [])
        self.assertIn('encoder stalled', rec.of('log')[0]['text'])

    def test_the_first_picture_switches_to_streaming(self):
        args, rec = self.wired()

        args.on_picture('avfoundation', 'h264_videotoolbox', 100, {'shown': 42})

        self.assertEqual(rec.states(), ['streaming'])
        self.assertEqual(rec.of('picture')[0], dict(v=1, event='picture', capture='avfoundation',
                                                    encoder='h264_videotoolbox', fps=100, shown=42))


class Uninstall(unittest.TestCase):
    def test_uninstall_ends_in_done(self):
        deps, calls, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)])
        rec = Recorder()

        gl_session.run_uninstall(deps, FakeAdb(), rec.emitter)

        self.assertLess(calls.index('shield'), calls.index('uninstall'))
        self.assertEqual(rec.states(), ['uninstalling', 'done'])

    def test_failed_uninstall_is_reported(self):
        deps, _, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)],
                               uninstall_result=fakes.UninstallFailed('files are still on the goggles'))

        with self.assertRaises(Fatal) as ctx:
            gl_session.run_uninstall(deps, FakeAdb(), Recorder().emitter)

        self.assertEqual(ctx.exception.code, 'uninstall_failed')
        self.assertIn('still on the goggles', str(ctx.exception))


class Detect(unittest.TestCase):
    def test_reports_no_goggles(self):
        deps, _, _ = make_deps(open_results=[fakes.NotConnected()])
        rec = Recorder()

        gl_session.run_detect(deps, rec.emitter)

        self.assertFalse(rec.of('device')[0]['connected'])

    def test_reports_model_and_firmware(self):
        deps, _, _ = make_deps(open_results=[FakeGoggles(firmware='01.00.1600')])
        rec = Recorder()

        gl_session.run_detect(deps, rec.emitter)

        self.assertEqual(rec.of('device')[0]['firmware'], '01.00.1600')
        self.assertFalse(rec.of('device')[0]['service_mode'])


if __name__ == '__main__':
    unittest.main()
