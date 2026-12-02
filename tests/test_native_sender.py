"""Native sender regression tests. No screen capture, network or goggles access."""
from pathlib import Path
import io
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'eyepiece-pc'))
import eyepiece_pc as sender
from flvdemux import AUD, START


KEY = AUD + START + b'\x67sps' + START + b'\x68pps' + START + b'\x65slice'
PFRAME = AUD + START + b'\x41slice'


def record(au, key=False):
    return struct.pack('<4sIBQ', b'SGLF', len(au), key, 123) + au


class NativeCommands(unittest.TestCase):
    def test_native_arguments_and_explicit_helper_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            helper = Path(tmp) / 'capture helper'
            helper.write_text('unused')
            helper.chmod(0o700)
            with mock.patch.object(sender, 'IS_MAC', True), \
                 mock.patch.dict(sender.os.environ, {'SHRAMKO_SCK': str(helper)}):
                for fps in (50, 100):
                    self.assertEqual(sender.native_command(fps, 20, 1, 2, frames=6),
                                     [str(helper), '--fps', str(fps), '--bitrate', '20000000', '--display', '1',
                                      '--keyint', str(fps * 2), '--frames', '6'])

    def test_unsupported_platform_zoom_and_encoder_refused(self):
        for mac, options in ((False, {}), (True, {'zoom': 1.5}), (True, {'encoder': 'libx264'})):
            with self.subTest(mac=mac, options=options), mock.patch.object(sender, 'IS_MAC', mac):
                with self.assertRaises(sender.StreamError):
                    sender.native_command(60, 20, 0, 1, **options)

    def test_test_pattern_probe_still_uses_ffmpeg(self):
        with mock.patch.object(sender, 'native_probe') as native, \
             mock.patch.object(sender.subprocess, 'run',
                               return_value=subprocess.CompletedProcess([], 0, b'', b'')) as run:
            self.assertEqual(sender.probe('ffmpeg', 'test', 'sck', 'libx264', 60, 0), (True, ''))
        native.assert_not_called()
        self.assertEqual(run.call_args.args[0][0], 'ffmpeg')
        self.assertIn('lavfi', run.call_args.args[0])

    def test_sck_cli_and_environment_are_mac_only(self):
        for mac in (False, True):
            for via_env in (False, True):
                with self.subTest(mac=mac, via_env=via_env), \
                     mock.patch.object(sender, 'IS_MAC', mac), \
                     mock.patch.dict(sender.os.environ, {'SHRAMKO_CAPTURE': 'sck' if via_env else '',
                                                         'SHRAMKO_ENCODER': ''}), \
                     mock.patch('sys.stderr', new_callable=io.StringIO):
                    flags = [] if via_env else ['--capture', 'sck']
                    if mac:
                        self.assertEqual(sender.parse_args(flags).capture, 'sck')
                    else:
                        with self.assertRaises(SystemExit) as error:
                            sender.parse_args(flags)
                        self.assertEqual(error.exception.code, 2)

    def test_sck_pipeline_only_probes_videotoolbox(self):
        with mock.patch.object(sender, 'IS_MAC', True), \
             mock.patch.object(sender, 'ENCODERS', ['h264_nvenc', 'libx264']), \
             mock.patch.object(sender, '_adapter_names', return_value=[]), \
             mock.patch.object(sender, 'probe', return_value=(True, '')) as probe:
            self.assertEqual(list(sender.working_pipelines('ffmpeg', 'desktop', 0,
                                                          want_capture='sck', log=lambda _: None)),
                             [('sck', 'h264_videotoolbox')])
        probe.assert_called_once_with('ffmpeg', 'desktop', 'sck', 'h264_videotoolbox', 100, 0)

    def test_unsupported_sck_pipeline_refuses_before_any_probe(self):
        for mac, encoder in ((False, None), (True, 'libx264'), (True, 'h264_nvenc')):
            with self.subTest(mac=mac, encoder=encoder), \
                 mock.patch.object(sender, 'IS_MAC', mac), mock.patch.object(sender, 'probe') as probe:
                with self.assertRaisesRegex(sender.StreamError, 'requires'):
                    list(sender.working_pipelines('ffmpeg', 'desktop', 0,
                                                  want_capture='sck', want_encoder=encoder))
            probe.assert_not_called()


class NativeProbe(unittest.TestCase):
    def results(self, refs=1, pictures=6):
        capture = record(KEY, True) + record(PFRAME) * 5
        trace = ('max_num_ref_frames 010 = %d\nlog2_max_frame_num_minus4 010 = 1\n'
                 'slice_type 00111 = 7\nslice_type 00101 = 5\n' % refs).encode()
        hashes = ('#dimensions 0: 1920x1080\n' + '0, 1, 1, 1, 1, hash\n' * pictures).encode()
        return [subprocess.CompletedProcess([], 0, capture, b''),
                subprocess.CompletedProcess([], 0, b'', trace),
                subprocess.CompletedProcess([], 0, hashes, b'')]

    def test_valid_five_bit_probe_is_decoded_before_acceptance(self):
        with mock.patch.object(sender, 'native_command', return_value=['helper']), \
             mock.patch.object(sender.subprocess, 'run', side_effect=self.results()) as run:
            self.assertEqual(sender.probe('ffmpeg', 'desktop', 'sck', 'h264_videotoolbox', 60, 0),
                             (True, ''))
        self.assertEqual([call.kwargs['timeout'] for call in run.call_args_list], [12, 10, 10])
        self.assertIn('trace_headers', run.call_args_list[1].args[0])
        self.assertIn('framehash', run.call_args_list[2].args[0])

    def test_reference_mismatch_or_incomplete_decode_rejected(self):
        for refs, pictures in ((2, 6), (1, 5)):
            with self.subTest(refs=refs, pictures=pictures), \
                 mock.patch.object(sender, 'native_command', return_value=['helper']), \
                 mock.patch.object(sender.subprocess, 'run', side_effect=self.results(refs, pictures)):
                ok, error = sender.probe('ffmpeg', 'desktop', 'sck', 'h264_videotoolbox', 60, 0)
                self.assertFalse(ok)
                self.assertTrue(error)

    def test_capture_timeout_is_reported(self):
        with mock.patch.object(sender, 'native_command', return_value=['helper']), \
             mock.patch.object(sender.subprocess, 'run', side_effect=subprocess.TimeoutExpired('helper', 12)):
            self.assertFalse(sender.probe('ffmpeg', 'desktop', 'sck',
                                          'h264_videotoolbox', 60, 0)[0])


class NativeReader(unittest.TestCase):
    def read(self, data, fq=None, on_key=None, clock=lambda: 1):
        fq = fq or sender.FreshQueue(100, 1, clock=clock)
        stats = {'filler_bytes': 0}
        sender.encoder_reader(io.BytesIO(data), fq, sender.PileUpGuard(), stats,
                              sender.PtsClock(), clock=clock, on_key=on_key, native=True)
        return fq, stats

    def test_complete_record_is_queued_before_next_read_and_key_callback_runs(self):
        fq = sender.FreshQueue(100, 1, clock=lambda: 1)
        on_key = mock.Mock()
        stats = {'filler_bytes': 0}
        reads = iter([record(KEY, True), b''])

        def read(_size):
            data = next(reads)
            if not data:
                self.assertEqual(len(fq.items), 1)  # release did not wait for EOF / next picture
            return data

        stream = mock.Mock()
        stream.read.side_effect = read
        sender.encoder_reader(stream, fq, sender.PileUpGuard(), stats, sender.PtsClock(),
                              clock=lambda: 1, on_key=on_key, native=True)
        (au, _pts), key = fq.get()
        self.assertEqual(au, KEY)
        self.assertTrue(key)
        on_key.assert_called_once_with(KEY)
        self.assertIs(fq.get(), sender.FreshQueue.END)

    def test_truncated_and_invalid_records_report_error_and_close_queue(self):
        for data in (record(KEY, True)[:-1], record(KEY, False), record(PFRAME, True), b'X' * 20):
            with self.subTest(data=data):
                fq, stats = self.read(data)
                self.assertIn('reader_err', stats)
                self.assertIs(fq.get(), sender.FreshQueue.END)

    def test_filler_accounting_and_latest_frame_idr_recovery_remain_active(self):
        # Three queued pictures at 100 fps exceed the two-period freshness budget.
        filler = START + b'\x0c\xff\x80'
        fq, stats = self.read(record(KEY + filler, True) + record(PFRAME) * 3 + record(KEY, True))
        self.assertEqual(stats['filler_bytes'], len(filler))
        (au, _pts), key = fq.get()
        self.assertEqual(au, KEY)
        self.assertTrue(key)
        self.assertEqual(fq.dropped, 4)
        self.assertFalse(fq.need_idr)
        self.assertIs(fq.get(), sender.FreshQueue.END)

    def test_native_frames_still_feed_pileup_guard(self):
        fq = sender.FreshQueue(100, 1, clock=lambda: 1)
        stats = {'filler_bytes': 0}
        guard = mock.Mock()
        guard.count.return_value = True
        sender.encoder_reader(io.BytesIO(record(KEY, True)), fq, guard, stats, sender.PtsClock(),
                              clock=lambda: 1, native=True)
        self.assertTrue(fq.pileup)
        guard.count.assert_called_once_with(1)


class NativeSession(unittest.TestCase):
    def test_selected_50_and_100_fps_reach_native_session_without_remapping(self):
        for fps in (50, 100):
            with self.subTest(fps=fps), mock.patch.object(sender, 'IS_MAC', True), \
                 mock.patch.dict(sender.os.environ, {'SHRAMKO_CAPTURE': '', 'SHRAMKO_ENCODER': ''}):
                args = sender.parse_args(['--capture', 'sck', '--fps', str(fps)])
                with mock.patch.object(sender, 'native_command', return_value=['helper']) as command, \
                     mock.patch.object(sender.socket, 'create_connection', side_effect=OSError('offline')):
                    with self.assertRaises(sender.GogglesLost):
                        sender._stream_one(args, 'ffmpeg', 'sck', 'h264_videotoolbox',
                                           {}, [], lambda _: None)
                self.assertEqual(command.call_args.args[0], fps)

    def test_native_session_uses_existing_stall_guard_and_bounded_cleanup(self):
        with mock.patch.object(sender, 'IS_MAC', True):
            args = sender.parse_args(['--capture', 'sck', '--encoder', 'h264_videotoolbox',
                                      '--opentrack-port', '0'])
        args.on_stats = mock.Mock()
        proc, sock, fq, tail = mock.Mock(), mock.Mock(), mock.Mock(), mock.Mock()
        fq.get.return_value = None
        fq.pileup = False
        fq.stalled.return_value = True
        tail.last.return_value = ''
        tail.text.return_value = ''
        with mock.patch.object(sender, 'native_command', return_value=['helper']) as command, \
             mock.patch.object(sender.socket, 'create_connection', return_value=sock), \
             mock.patch.object(sender.threading, 'Thread') as thread, \
             mock.patch.object(sender.subprocess, 'Popen', return_value=proc), \
             mock.patch.object(sender, 'FreshQueue', return_value=fq), \
             mock.patch.object(sender, 'StderrTail', return_value=tail):
            result = sender.session(args, 'ffmpeg', 'sck', 'h264_videotoolbox', 100)
        self.assertEqual((result['reason'], result['err']), ('restart', 'encoder stalled'))
        command.assert_called_once_with(100, 40, 0, 1, frames=0, encoder='h264_videotoolbox', zoom=1.0)
        feeder_call = [c for c in thread.call_args_list if c.kwargs['target'] is sender.encoder_reader][0]
        self.assertTrue(feeder_call.kwargs['kwargs']['native'])
        tail.start.assert_called_once()
        proc.kill.assert_called_once()
        proc.wait.assert_called_once_with(timeout=3)
        tail.join.assert_called_once_with(1.0)
        sock.close.assert_called_once()

    def test_ffmpeg_session_keeps_upstream_x264_threads(self):
        with mock.patch.dict(sender.os.environ, {'SHRAMKO_CAPTURE': '', 'SHRAMKO_ENCODER': ''}):
            args = sender.parse_args(['--source', 'test', '--encoder', 'libx264', '--x264-threads', '4'])
        # Stop at the socket boundary: command construction must carry the CPU setting first.
        with mock.patch.object(sender, 'encoder_command', wraps=sender.encoder_command) as command, \
             mock.patch.object(sender.socket, 'create_connection', side_effect=OSError('offline')):
            with self.assertRaises(sender.GogglesLost):
                sender.session(args, 'ffmpeg', 'test', 'libx264', 50)
        self.assertEqual(command.call_args.kwargs['x264_threads'], 4)


if __name__ == '__main__':
    unittest.main()
