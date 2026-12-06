"""Tests for macos-native/validate.py (stream validator from PR #11 by jonkers71).

Pure Python, no Mac and no ffmpeg: FFmpeg trace_headers lines are built here as text.
Run: python -X utf8 -m pytest tests/test_validate_stream.py   (or python -X utf8 tests/test_validate_stream.py)
"""
import contextlib
import io
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'macos-native'))

import validate  # noqa: E402


def field(name, value, width):
    return f'[trace_headers @ 0x1] 0          {name:<40} {value:0{width}b} = {value}'


def nal(kind, ref=3):
    return [field('nal_ref_idc', ref, 2), field('nal_unit_type', kind, 5)]


def stream(pictures, frame_bits=4, poc_bits=5, aud=True, poc_step=1, refs=None, gop=None, poc_type=None):
    """Trace of `pictures` access units, IDR at 0 (and every `gop`), P slices after it.

    poc_type: write pic_order_cnt_type into the SPS (2: the slices carry no pic_order_cnt_lsb).
    """
    lines = []
    since = ref_count = 0
    for i in range(pictures):
        idr = i == 0 or (gop and i % gop == 0)
        if idr:
            since = ref_count = 0
        if aud:
            lines += nal(9, 0)
        if idr:
            lines += nal(7) + [field('seq_parameter_set_id', 0, 1),
                               field('log2_max_frame_num_minus4', frame_bits - 4, 3)]
            if poc_type is not None:
                lines += [field('pic_order_cnt_type', poc_type, 3)]
            lines += [field('max_num_ref_frames', 1, 3),
                               field('frame_mbs_only_flag', 1, 1)]
            lines += nal(8) + [field('pic_parameter_set_id', 0, 1), field('seq_parameter_set_id', 0, 1),
                               field('num_ref_idx_l0_default_active_minus1', 0, 1)]
        ref = 3 if refs is None or refs[i] else 0
        lines += nal(5 if idr else 1, ref)
        lines += [field('first_mb_in_slice', 0, 1), field('slice_type', 7 if idr else 5, 4),
                  field('pic_parameter_set_id', 0, 1),
                  field('frame_num', ref_count % (1 << frame_bits), frame_bits)]
        if poc_type != 2:
            lines += [field('pic_order_cnt_lsb', (since * poc_step) % (1 << poc_bits), poc_bits)]
        if ref:
            ref_count += 1
        since += 1
    return lines


def run(check, lines, frames):
    with contextlib.redirect_stdout(io.StringIO()):
        check(lines, frames)


class DefaultPath(unittest.TestCase):
    """The stream as VideoToolbox emits it, with no SPS/slice rewrite (the default path)."""

    def test_unrewritten_stream_passes(self):
        # 8-bit frame_num, no AUDs, POC step 2 that wraps inside the IDR period.
        lines = stream(300, frame_bits=8, poc_bits=8, aud=False, poc_step=2, gop=200)
        run(validate.validate_trace_default, lines, 300)

    def test_non_reference_pictures_do_not_advance_frame_num(self):
        refs = [i % 2 == 0 for i in range(20)]
        run(validate.validate_trace_default, stream(20, frame_bits=6, refs=refs), 20)

    def test_one_non_reference_picture_between_references_passes_with_poc_type_2(self):
        refs = [i % 2 == 0 for i in range(20)]
        run(validate.validate_trace_default, stream(20, frame_bits=8, refs=refs, poc_type=2), 20)

    def test_two_non_reference_pictures_in_a_row_fail_with_poc_type_2(self):
        # NVENC writes pic_order_cnt_type 2: the order count comes from frame_num, so two
        # non-reference pictures in a row share it (H.264 7.4.2.1.1)
        refs = [i % 4 == 0 for i in range(20)]
        with self.assertRaisesRegex(SystemExit, r'pictures 1 and 2: two non-reference pictures in a row'):
            run(validate.validate_trace_default, stream(20, frame_bits=8, refs=refs, poc_type=2), 20)
        run(validate.validate_trace_default, stream(20, frame_bits=8, refs=refs, poc_type=0), 20)

    def test_missing_idr_parameter_sets_fail(self):
        lines = [line for line in stream(5, aud=False) if 'nal_unit_type' not in line or '= 8' not in line]
        with self.assertRaises(SystemExit):
            run(validate.validate_trace_default, lines, 5)

    def test_wrong_frame_num_fails(self):
        lines = stream(5, frame_bits=5)
        bad = field('frame_num', 1, 5)
        lines[[i for i, line in enumerate(lines) if 'frame_num ' in line][2]] = bad
        with self.assertRaises(SystemExit):
            run(validate.validate_trace_default, lines, 5)

    def test_stuck_poc_fails(self):
        with self.assertRaises(SystemExit):
            run(validate.validate_trace_default, stream(5, poc_step=0), 5)

    def test_frame_count_mismatch_fails(self):
        with self.assertRaises(SystemExit):
            run(validate.validate_trace_default, stream(5), 6)


class RewrittenPath(unittest.TestCase):
    """The author's strict check stays as he wrote it, behind --rewritten."""

    def test_rewritten_stream_passes(self):
        run(validate.validate_trace, stream(40, frame_bits=4, poc_bits=5), 40)

    def test_strict_check_rejects_unrewritten_stream(self):
        with self.assertRaises(SystemExit):
            run(validate.validate_trace, stream(40, frame_bits=8, aud=False), 40)


class AdjacentIdr(unittest.TestCase):
    """Two IDR pictures in a row fail on both trace paths unless allow_adjacent_idr (PR #82)."""
    def test_default_path_refuses_two_idrs(self):
        with self.assertRaisesRegex(SystemExit, r'pictures 0 and 1'):
            run(validate.validate_trace_default, stream(4, frame_bits=8, aud=False, gop=1), 4)

    def test_rewritten_path_refuses_two_idrs(self):
        with self.assertRaisesRegex(SystemExit, r'pictures 0 and 1'):
            run(validate.validate_trace, stream(4, gop=1), 4)

    def test_flag_allows_two_idrs(self):
        with contextlib.redirect_stdout(io.StringIO()):
            validate.validate_trace_default(stream(4, frame_bits=8, aud=False, gop=1), 4, True)
            validate.validate_trace(stream(4, gop=1), 4, True)

    def test_late_adjacent_pair_reports_picture_indices(self):
        for check in (validate.validate_trace_default, validate.validate_trace):
            with self.subTest(path=check.__name__), self.assertRaisesRegex(SystemExit, r'pictures 2 and 3'):
                run(check, stream(3, gop=2) + stream(1), 4)


START = b'\0\0\0\1'
AUD = START + b'\x09\xf0'
KEY_AU = AUD + START + b'\x67\x42' + START + b'\x68\xce' + START + b'\x65\x88'
P_AU = AUD + START + b'\x41\x9a'
N_AU = AUD + START + b'\x01\x9a'                     # nal_ref_idc 0: a non-reference P picture


def sglf(au, flags, t_us=0, magic=b'SGLF'):
    return validate.SGLF.pack(magic, len(au), flags, t_us) + au


def sglv(t_us, values=(10.0, -2.5, 44.0, 44.0)):
    return validate.SGLF.pack(b'SGLV', validate.SGLV.size, 0, t_us) + validate.SGLV.pack(*values)


def check(data, allow=False, win=False):
    with contextlib.redirect_stdout(io.StringIO()):
        records, _ = validate.read_sglf(data)
        validate.check_sglf(records, allow, win)
        validate.report_sglf_times(records)
    return records


class SglfRecords(unittest.TestCase):
    """--sglf: the record layout of macos-native/sgl-capture, checked before FFmpeg (PR #82)."""
    def test_layout_matches_the_sender(self):
        import struct
        self.assertEqual(validate.SGLF.format, '<4sIBQ')
        self.assertEqual(validate.SGLF.size, struct.calcsize('<4sIBQ'))

    def test_good_records_pass(self):
        data = sglf(KEY_AU, 1, 1000) + sglf(P_AU, 0, 11000) + sglf(P_AU, 0, 21000)
        records = check(data)
        self.assertEqual([r[1] for r in records], [1, 0, 0])
        self.assertEqual(records[1][3], P_AU)

    def test_broken_records_fail_with_offset(self):
        good = sglf(KEY_AU, 1)
        cases = {
            'bad magic': good + sglf(P_AU, 0, magic=b'SGLX'),
            'truncated header': good + sglf(P_AU, 0)[:10],
            'truncated access unit': good + sglf(P_AU, 0)[:-1],
            'unknown flag bits': good + sglf(P_AU, 4),
            'non-reference flag True but the slice says False': good + sglf(P_AU, 2),
            'keyframe flag is not set': good + sglf(KEY_AU, 0),
            'no IDR slice': good + sglf(P_AU, 1),
            'two keyframes in a row': good + sglf(KEY_AU, 1),
        }
        for message, data in cases.items():
            with self.subTest(message), self.assertRaisesRegex(SystemExit, f'record 1 at byte {len(good)}.*{message}'):
                check(data)

    def test_unflagged_non_reference_picture_fails_only_for_the_windows_helper(self):
        # PR #160 intake m4: macos-native/sgl-capture never sets bit1, so its stream keeps the old rule
        good = sglf(KEY_AU, 1)
        data = good + sglf(N_AU, 0)
        self.assertEqual(len(check(data)), 2)
        with self.assertRaisesRegex(SystemExit, f'record 1 at byte {len(good)}.*'
                                    'non-reference flag False but the slice says True'):
            check(data, win=True)

    def test_non_reference_flag_and_view_records_pass(self):
        # windows-native/sgl-capture-win: bit1 marks a non-reference picture; in pan mode an SGLV
        # record with the same time comes just before its picture
        data = (sglv(1000) + sglf(KEY_AU, 1, 1000) + sglv(11000) + sglf(N_AU, 2, 11000)
                + sglf(P_AU, 0, 21000))
        records = check(data)
        self.assertEqual([r[1] for r in records], [1, 2, 0])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(validate.read_sglf(data)[1], 2)

    def test_broken_view_records_fail(self):
        good = sglf(KEY_AU, 1, 1000)
        cases = {
            'must be 16 bytes': good + validate.SGLF.pack(b'SGLV', 12, 0, 2000) + bytes(12) + sglf(P_AU, 0, 2000),
            'two SGLV records': good + sglv(2000) + sglv(2000) + sglf(P_AU, 0, 2000),
            'another time': good + sglv(2000) + sglf(P_AU, 0, 3000),
            'not finite': good + sglv(2000, (float('nan'), 0.0, 44.0, 44.0)) + sglf(P_AU, 0, 2000),
            'ends with an SGLV record': good + sglv(2000),
        }
        for message, data in cases.items():
            with self.subTest(message), self.assertRaisesRegex(SystemExit, message):
                check(data)

    def test_access_unit_layout_fails(self):
        for au in (P_AU[len(AUD):],                    # no AUD first
                   AUD + P_AU,                         # two AUDs
                   AUD,                                # no slice
                   AUD + START + b'\x65\x88'):         # keyframe without SPS and PPS
            with self.subTest(au=au), self.assertRaises(SystemExit):
                check(sglf(au, 1 if b'\x65' in au else 0))

    def test_length_limits(self):
        with self.assertRaisesRegex(SystemExit, 'length 0'):
            check(validate.SGLF.pack(b'SGLF', 0, 0, 0))
        with self.assertRaisesRegex(SystemExit, 'outside'):
            check(validate.SGLF.pack(b'SGLF', validate.SGLF_MAX + 1, 0, 0))

    def test_adjacent_keyframes_allowed_with_flag(self):
        self.assertEqual(len(check(sglf(KEY_AU, 1) + sglf(KEY_AU, 1), allow=True)), 2)

    def test_empty_nal_and_misplaced_parameter_sets_fail(self):
        prefix = sglf(KEY_AU, 1) + sglf(P_AU, 0)
        _, aud, sps, pps, idr = KEY_AU.split(START)
        misplaced = START + START.join((aud, idr, sps, pps))
        for message, record in (
            ('empty NAL unit', sglf(P_AU + START, 0)),
            ('keyframe must start with AUD, SPS, PPS', sglf(misplaced, 1)),
        ):
            with self.subTest(message), self.assertRaisesRegex(SystemExit, f'record 2 at byte {len(prefix)}.*{message}'):
                check(prefix + record)


class SglfCommandLine(unittest.TestCase):
    """Exercise --sglf through argument parsing, with the downstream checks stubbed."""

    def run_sglf(self, data, frames, *options):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'input.sglf'
            path.write_bytes(data)
            with patch.object(sys, 'argv', ['validate.py', str(path), str(frames), '--sglf', *options]):
                validate.main()

    def test_adjacent_idr_opt_out_reaches_downstream(self):
        data = sglf(KEY_AU, 1) + sglf(KEY_AU, 1)
        with contextlib.redirect_stdout(io.StringIO()), patch.object(validate, 'validate_stream') as downstream:
            with self.assertRaisesRegex(SystemExit, r'two keyframes in a row'):
                self.run_sglf(data, 2)
            downstream.assert_not_called()
            self.run_sglf(data, 2, '--allow-adjacent-idr')
        downstream.assert_called_once()
        self.assertTrue(downstream.call_args.args[0].allow_adjacent_idr)

    def test_win_helper_option_reaches_the_record_check(self):
        data = sglf(KEY_AU, 1) + sglf(N_AU, 0)
        with contextlib.redirect_stdout(io.StringIO()), patch.object(validate, 'validate_stream') as downstream:
            self.run_sglf(data, 2)
            with self.assertRaisesRegex(SystemExit, r'non-reference flag False but the slice says True'):
                self.run_sglf(data, 2, '--win-helper')
        downstream.assert_called_once()

    def test_record_count_mismatch_stops_before_stream_validation(self):
        data = sglf(KEY_AU, 1) + sglf(P_AU, 0)
        for expected in (1, 3):
            with (
                self.subTest(expected=expected),
                contextlib.redirect_stdout(io.StringIO()),
                patch.object(validate, 'validate_stream') as downstream,
            ):
                with self.assertRaisesRegex(SystemExit, f'2 SGLF records, expected {expected}'):
                    self.run_sglf(data, expected)
                downstream.assert_not_called()

    def test_equal_and_backward_times_reach_stream_validation(self):
        data = sglf(KEY_AU, 1, 1000) + sglf(P_AU, 0, 11000) + sglf(KEY_AU, 1, 11000) + sglf(P_AU, 0, 6000)
        output = io.StringIO()

        def check_unwrapped_stream(args, stream):
            self.assertEqual(Path(stream).read_bytes(), (KEY_AU + P_AU) * 2)

        with (
            contextlib.redirect_stdout(output),
            patch.object(validate, 'validate_stream', side_effect=check_unwrapped_stream) as downstream,
        ):
            self.run_sglf(data, 4)
        downstream.assert_called_once()
        self.assertIn('1 equal and 1 backward steps', output.getvalue())
        self.assertIn('first backward step at record 3', output.getvalue())


class SoftwareDecode(unittest.TestCase):
    def setUp(self):
        path = Path(self.enterContext(TemporaryDirectory())) / 'input.h264'
        path.write_bytes(KEY_AU + P_AU)
        self.path = path
        self.args = SimpleNamespace(ffmpeg='ffmpeg', frames=2, size='1920x1080',
                                    rewritten=False, allow_adjacent_idr=False)
        self.output = self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        trace = self.enterContext(patch.object(validate.subprocess, 'Popen')).return_value.__enter__.return_value
        trace.stderr = stream(2)
        trace.wait.return_value = 0
        self.decode = self.enterContext(patch.object(validate.subprocess, 'check_output'))

    def test_decoder_rejection_leaves_ffmpeg_stderr_visible(self):
        self.decode.side_effect = subprocess.CalledProcessError(7, ['ffmpeg'])
        with self.assertRaises(SystemExit) as raised:
            validate.validate_stream(self.args, self.path)
        self.assertEqual(raised.exception.code,
                         'software decoder rejected the stream (FFmpeg exit status 7; its messages are above)')
        self.assertIsNone(self.decode.call_args.kwargs.get('stderr'))
        self.assertNotIn('"decoded"', self.output.getvalue())

    def test_signal_termination_is_reported_separately(self):
        self.decode.side_effect = subprocess.CalledProcessError(-9, ['ffmpeg'])
        with self.assertRaises(SystemExit) as raised:
            validate.validate_stream(self.args, self.path)
        self.assertEqual(raised.exception.code, 'FFmpeg was stopped by signal 9 during the software decode')
        self.assertNotIn('"decoded"', self.output.getvalue())

    def test_success_still_reports_decoded_and_distinct_frames(self):
        self.decode.return_value = '#dimensions 0: 1920x1080\n0, hash-a\n1, hash-b\n'
        validate.validate_stream(self.args, self.path)
        self.assertEqual(self.output.getvalue().splitlines()[-1], '{"decoded": 2, "distinct": 2}')
        self.assertIsNone(self.decode.call_args.kwargs.get('stderr'))


if __name__ == '__main__':
    unittest.main()
