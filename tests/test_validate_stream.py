"""Tests for macos-native/validate.py (stream validator from PR #11 by jonkers71).

Pure Python, no Mac and no ffmpeg: FFmpeg trace_headers lines are built here as text.
Run: python -X utf8 -m pytest tests/test_validate_stream.py   (or python -X utf8 tests/test_validate_stream.py)
"""
import contextlib
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'macos-native'))

import validate  # noqa: E402


def field(name, value, width):
    return f'[trace_headers @ 0x1] 0          {name:<40} {value:0{width}b} = {value}'


def nal(kind, ref=3):
    return [field('nal_ref_idc', ref, 2), field('nal_unit_type', kind, 5)]


def stream(pictures, frame_bits=4, poc_bits=5, aud=True, poc_step=1, refs=None, gop=None):
    """Trace of `pictures` access units, IDR at 0 (and every `gop`), P slices after it."""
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
                               field('log2_max_frame_num_minus4', frame_bits - 4, 3),
                               field('max_num_ref_frames', 1, 3),
                               field('frame_mbs_only_flag', 1, 1)]
            lines += nal(8) + [field('pic_parameter_set_id', 0, 1), field('seq_parameter_set_id', 0, 1),
                               field('num_ref_idx_l0_default_active_minus1', 0, 1)]
        ref = 3 if refs is None or refs[i] else 0
        lines += nal(5 if idr else 1, ref)
        lines += [field('first_mb_in_slice', 0, 1), field('slice_type', 7 if idr else 5, 4),
                  field('pic_parameter_set_id', 0, 1),
                  field('frame_num', ref_count % (1 << frame_bits), frame_bits),
                  field('pic_order_cnt_lsb', (since * poc_step) % (1 << poc_bits), poc_bits)]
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


if __name__ == '__main__':
    unittest.main()
