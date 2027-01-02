"""Session flows of the macOS backend, with fakes (no goggles needed)."""
import os
import unittest

import fakes
from fakes import FakeAdb, FakeGoggles, Recorder, make_deps

import gl_session
from gl_session import Fatal, StreamOptions


def wait(deps, rec):
    busy = deps.service_mode.BusyWait(rec.emitter.log, rec.emitter.state, deps.sleep)
    return gl_session.wait_for_goggles(deps, rec.emitter, busy)


SILENT = dict(model=None, firmware=None, device_id=None, handshake_ok=False)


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

        found = wait(deps, rec)

        self.assertIs(found, goggles)
        self.assertEqual(rec.states(), ['waiting_usb'])
        self.assertEqual(slept, [gl_session.USB_POLL_S] * 2)

    def test_reports_when_another_app_holds_the_goggles(self):
        deps, _, _ = make_deps(open_results=[fakes.UsbBusy(), FakeGoggles()])
        rec = Recorder()

        wait(deps, rec)

        self.assertEqual(rec.states(), ['usb_busy'])

    def test_another_dji_device_ends_the_session_without_waiting(self):
        deps, _, slept = make_deps(open_results=[fakes.NotGoggles3('DJI Avata')])

        with self.assertRaises(Fatal) as ctx:
            wait(deps, Recorder())

        self.assertEqual(ctx.exception.code, 'not_goggles3')
        self.assertEqual(slept, [])

    def test_an_n3_says_where_it_works_today(self):
        deps, _, slept = make_deps(open_results=[fakes.NotGoggles3('GogglesN3-1', 'zv300')])

        with self.assertRaises(Fatal) as ctx:
            wait(deps, Recorder())

        self.assertEqual((ctx.exception.code, str(ctx.exception)), ('n3_on_mac', 'N3: Windows today'))
        self.assertEqual(slept, [])

    def test_two_goggles_end_the_session(self):
        deps, _, _ = make_deps(open_results=[fakes.TwoGoggles('two')])

        with self.assertRaises(Fatal) as ctx:
            wait(deps, Recorder())

        self.assertEqual(ctx.exception.code, 'two_goggles')

    def test_missing_libusb_is_named(self):
        class NoBackendError(ValueError):
            pass
        deps, _, _ = make_deps(open_results=[NoBackendError('No backend available')])

        with self.assertRaises(Fatal) as ctx:
            wait(deps, Recorder())

        self.assertEqual(ctx.exception.code, 'libusb_missing')

    def test_unknown_usb_errors_are_not_swallowed(self):
        deps, _, _ = make_deps(open_results=[OSError('pipe error')])

        with self.assertRaises(OSError):
            wait(deps, Recorder())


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

    def test_tinkerglass_goggles_are_refused_before_any_query(self):
        goggles, adb = FakeGoggles(), FakeAdb()
        deps, _, _ = make_deps(open_results=[goggles], tinkerglass=True)

        with self.assertRaises(Fatal) as ctx:
            gl_session.reach_service_mode(deps, adb, Recorder().emitter)

        self.assertEqual(ctx.exception.code, 'tinkerglass')
        self.assertEqual((goggles.enabled, adb.online_calls), (0, 0))

    def test_silent_goggles_are_asked_again(self):
        goggles = FakeGoggles(answers=[SILENT, SILENT])
        deps, _, _ = make_deps(open_results=[goggles])
        rec = Recorder()

        gl_session.reach_service_mode(deps, FakeAdb(online_after=5), rec.emitter)

        self.assertEqual(goggles.enabled, 1)
        self.assertEqual(rec.states(), ['goggles_silent', 'enabling_service', 'waiting_adb'])
        self.assertEqual(len(rec.of('device')), 1)

    def test_goggles_that_stay_silent_end_the_session_unchanged(self):
        goggles = FakeGoggles(answers=[SILENT] * 200)
        deps, _, slept = make_deps(open_results=[goggles])

        with self.assertRaises(Fatal) as ctx:
            gl_session.reach_service_mode(deps, FakeAdb(online_after=10_000), Recorder().emitter)

        self.assertEqual(ctx.exception.code, 'goggles_silent')
        self.assertEqual(goggles.enabled, 0)
        self.assertEqual(sum(slept), deps.service_mode.SILENT_MAX_S)

    def test_goggles_held_by_another_program_are_waited_for(self):
        goggles = FakeGoggles(answers=[fakes.UsbBusy('claimed')])
        deps, _, _ = make_deps(open_results=[goggles])
        rec = Recorder()

        gl_session.reach_service_mode(deps, FakeAdb(online_after=5), rec.emitter)

        self.assertEqual(rec.states(), ['usb_busy', 'enabling_service', 'waiting_adb'])

    def test_goggles_that_stay_busy_end_the_session(self):
        deps, _, _ = make_deps(open_results=[FakeGoggles(answers=[fakes.UsbBusy('claimed')] * 500)])

        with self.assertRaises(Fatal) as ctx:
            gl_session.reach_service_mode(deps, FakeAdb(online_after=10_000), Recorder().emitter)

        self.assertEqual(ctx.exception.code, 'usb_busy')

    def test_another_model_is_refused_after_the_identity_request(self):
        goggles = FakeGoggles(answers=[dict(model='DJI Goggles 2', refused=True, why='not supported')])
        deps, _, _ = make_deps(open_results=[goggles])

        with self.assertRaises(Fatal) as ctx:
            gl_session.reach_service_mode(deps, FakeAdb(online_after=99), Recorder().emitter)

        self.assertEqual((ctx.exception.code, goggles.enabled), ('not_goggles3', 0))

    def test_mac_refusal_of_an_integra_says_the_experimental_path_is_windows_only(self):
        import device_profiles
        why = device_profiles.PROFILES['zv901'].why
        goggles = FakeGoggles(answers=[dict(model='DJI Goggles Integra', refused=True, why=why)])
        deps, _, _ = make_deps(open_results=[goggles])

        with self.assertRaises(Fatal) as ctx:
            gl_session.reach_service_mode(deps, FakeAdb(online_after=99), Recorder().emitter)

        self.assertIn('the Windows program has an experimental path', str(ctx.exception))
        self.assertEqual(str(ctx.exception).count('Goggles Integra'), 1)     # review 3 m2: the model name once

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
        self.assertEqual(len(slept), deps.service_mode.ADB_WAIT_S)


class RunStream(unittest.TestCase):
    def test_normal_run_deploys_streams_and_ends_in_stopped(self):
        deps, calls, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)], run_results=[{'sent': 5}])
        rec = Recorder()

        total = gl_session.run_stream(deps, FakeAdb(), StreamOptions(), rec.emitter)

        self.assertEqual(total, {'sent': 5})
        self.assertEqual(calls, ['parse_args', 'open', 'deploy', 'reset_stats_progress', 'run', 'shield'])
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

    @unittest.skipIf(os.name == 'nt', 'os.kill ends the process on Windows')
    def test_the_real_shield_makes_a_second_interrupt_harmless(self):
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

    def test_a_lost_connection_ends_the_session_with_the_checked_stop(self):
        session = {'receiver_started': True}
        deps, calls, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)], session=session,
                                   run_results=[fakes.GogglesLost('unplugged'), {'sent': 1}])
        rec = Recorder()

        with self.assertRaises(Fatal) as ctx:
            gl_session.run_stream(deps, FakeAdb(), StreamOptions(), rec.emitter)

        self.assertEqual(ctx.exception.code, 'goggles_lost')
        self.assertEqual([calls.count(c) for c in ('deploy', 'run', 'stop_receiver')], [1, 1, 1])
        self.assertEqual(rec.states()[-2:], ['stopping', 'stopped'])

    def test_a_picture_that_stops_is_not_called_an_encoder_failure(self):
        deps, _, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)],
                               run_results=[fakes.PictureStopped('the goggles stopped showing the picture')])

        with self.assertRaises(Fatal) as ctx:
            gl_session.run_stream(deps, FakeAdb(), StreamOptions(), Recorder().emitter)

        self.assertEqual(ctx.exception.code, 'picture_stopped')

    def test_a_refused_upload_is_never_retried(self):
        deps, calls, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)],
                                   deploy_results=[fakes.TmpRefused('refused')])

        with self.assertRaises(Fatal) as ctx:
            gl_session.run_stream(deps, FakeAdb(present=False), StreamOptions(), Recorder().emitter)

        self.assertEqual((ctx.exception.code, calls.count('deploy')), ('deploy_refused', 1))

    def test_selinux_mismatch_is_never_retried(self):
        deps, calls, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)],
                                   deploy_results=[fakes.SelinuxWriteMismatch('read-back differs')])

        with self.assertRaises(Fatal) as ctx:
            gl_session.run_stream(deps, FakeAdb(), StreamOptions(), Recorder().emitter)

        self.assertEqual(ctx.exception.code, 'deploy_safety_stop')
        self.assertEqual(calls.count('deploy'), 1)

    def test_goggles_that_go_away_during_setup_end_the_session(self):
        deps, calls, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)],
                                   deploy_results=[RuntimeError('adb shell failed'), None], run_results=[{}])

        with self.assertRaises(Fatal) as ctx:
            gl_session.run_stream(deps, FakeAdb(present=False), StreamOptions(), Recorder().emitter)

        self.assertEqual((ctx.exception.code, calls.count('deploy')), ('goggles_lost', 1))

    def test_setup_failure_with_goggles_present_ends_the_session(self):
        deps, calls, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)],
                                   deploy_results=[SystemExit('/vendor is a verified (dm) device')])

        with self.assertRaises(Fatal) as ctx:
            gl_session.run_stream(deps, FakeAdb(present=True), StreamOptions(), Recorder().emitter)

        self.assertEqual(ctx.exception.code, 'deploy_failed')
        self.assertIn('/vendor', str(ctx.exception))
        self.assertEqual(calls.count('deploy'), 1)

    def test_a_closed_window_ends_the_session_with_its_own_text(self):
        deps, calls, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)], session={'receiver_started': True})
        tries = []

        def run(args, log=print):
            for _ in range(3):
                tries.append(1)
                log('Screen capture stopped (gl-capture: the chosen window is not open any more). Starting it again...')

        deps.eyepiece_pc.run = run
        with self.assertRaises(Fatal) as ctx:
            gl_session.run_stream(deps, FakeAdb(), StreamOptions(), Recorder().emitter)

        self.assertEqual((ctx.exception.code, len(tries)), ('window_closed', 1))
        self.assertIn('closed', str(ctx.exception))
        self.assertEqual(calls.count('stop_receiver'), 1)

    def test_the_stop_reaches_goggles_that_got_another_adb_number(self):
        """The cable was replugged, or adb restarted: the transport id of the start reaches nothing any more."""
        session, reached = {'receiver_started': True}, []
        deps, _, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)], run_results=[fakes.GogglesLost('cable')],
                               session=session)
        adb = FakeAdb()
        adb.serial, adb.transport = 'goggles', '2'
        adb.product_of = lambda serial, transport=None: 'e3t_zv902' if transport == '4' else ''
        adb.online = lambda: setattr(adb, 'transport', '4') or True

        def stop_receiver(adb, log=print, warn=None):
            reached.append(adb.transport)
            session['receiver_started'] = False

        deps.deploy.stop_receiver = stop_receiver
        stop_once = gl_session.make_stop_once(deps, adb, Recorder().emitter)
        stop_once()
        stop_once()                         # the sender calls it, and run_stream once more: one Stop

        self.assertEqual(reached, ['4'])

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

    def test_a_picture_that_stands_still_does_not_keep_the_watchdog_quiet(self):
        deps, calls, _ = make_deps()
        args = deps.eyepiece_pc.parse_args([])
        gl_session._wire_callbacks(deps, FakeAdb(), args, Recorder().emitter, lambda: None)

        args.on_stats('the picture stands still')
        self.assertNotIn('progress', calls)

        args.on_stats('the picture moves')
        self.assertIn('progress', calls)

    def test_counters_lines_do_not_keep_a_frozen_picture_alive(self):
        # lane 182-b006 (adversary review): the sender's 3 s `picture flow 3 s:` line after each stats line made
        # the real deadman.stats_progress say "progress" while `shown` stood still, so the keep-alive never lapsed
        import deadman
        deps, calls, slept = make_deps()
        deps.deadman.stats_progress = deadman.stats_progress
        rec = Recorder()
        args = deps.eyepiece_pc.parse_args([])
        gl_session._wire_callbacks(deps, FakeAdb(), args, rec.emitter, lambda: None)
        stats = ('1 | shown 500 dropped 0 | send 70.0 fps | lat p50 9.0 p95 12.0 ms | shown 0.0 fps '
                 '| paused False')
        flow = ('picture flow 3 s: frame bytes avg 61000 max 707000 key 707000 budget 62500 | captured 0.0/100 fps '
                'sent 0.0 | dropped late 0 chain 0 over-cap 0 first-key 0 goggles 0 | encoder skips not counted')
        deadman.reset_stats_progress()
        try:
            args.on_stats(stats)
            self.assertEqual(calls.count('progress'), 1)       # the first count is a picture
            for _ in range(25):                                # `shown` stays at 500 for 75 s
                args.on_stats(stats)
                args.on_stats(flow)
                slept.append(3.0)
            self.assertEqual(calls.count('progress'), 1)
            args.on_stats(stats.replace('shown 500', 'shown 700'))
            self.assertEqual(calls.count('progress'), 2)
        finally:
            deadman.reset_stats_progress()
        logged = [e['text'] for e in rec.of('log')]
        self.assertEqual(sum(t.startswith('picture flow 3 s:') for t in logged), 2)     # t = 0 and 60 s of 75 s
        self.assertEqual(len(rec.of('stats')), 27)
        self.assertEqual(sum(t.startswith('1 | shown') for t in logged), 3)             # one stats line in 10
        self.assertEqual((gl_session.FLOW_PREFIX, gl_session.LOW_RATE_PREFIX), deadman.FLOW_LINES)

    def test_the_cause_line_is_logged_and_is_no_progress(self):
        deps, calls, _ = make_deps()
        args, rec = deps.eyepiece_pc.parse_args([]), Recorder()
        gl_session._wire_callbacks(deps, FakeAdb(), args, rec.emitter, lambda: None)
        low = 'Low picture rate: 61 of 100 pictures a second reach the goggles; measured cause: link (40 pictures lost).'
        args.on_stats(low)
        args.on_stats(low)
        self.assertNotIn('progress', calls)
        self.assertEqual([e['text'] for e in rec.of('log')], [low, low])
        self.assertEqual(rec.of('stats'), [])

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

    def test_a_removal_refused_or_broken_off_is_not_called_a_failed_setup(self):
        for problem in (SystemExit('/vendor is a verified (dm) device'), RuntimeError('push failed')):
            deps, _, _ = make_deps(open_results=[FakeGoggles(adb_mode=True)], uninstall_result=problem)
            with self.subTest(problem=problem), self.assertRaises(Fatal) as ctx:
                gl_session.run_uninstall(deps, FakeAdb(), Recorder().emitter)
            self.assertEqual((ctx.exception.code, str(ctx.exception)), ('uninstall_failed', str(problem)))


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

    def test_tinkerglass_goggles_get_no_packet(self):
        goggles = FakeGoggles()
        goggles.detect = lambda: self.fail('a packet was sent')
        deps, _, _ = make_deps(open_results=[goggles], tinkerglass=True)

        with self.assertRaises(Fatal) as ctx:
            gl_session.run_detect(deps, Recorder().emitter)

        self.assertEqual(ctx.exception.code, 'tinkerglass')

    def test_another_model_and_a_busy_link_are_named(self):
        for answer, code in ((dict(model='DJI Goggles 2', refused=True, why='not supported'), 'not_goggles3'),
                             (dict(model='DJI Goggles N3', device_id='zv300', refused=True, why='beta'), 'n3_on_mac'),
                             (fakes.UsbBusy('claimed'), 'usb_busy')):
            deps, _, _ = make_deps(open_results=[FakeGoggles(answers=[answer])])
            with self.subTest(code=code), self.assertRaises(Fatal) as ctx:
                gl_session.run_detect(deps, Recorder().emitter)
            self.assertEqual(ctx.exception.code, code)


if __name__ == '__main__':
    unittest.main()
