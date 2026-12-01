"""Tests for eyepiece-pc/flvdemux.py (taken from PR #12 by JF-Belanger).

Pure Python, no Mac and no ffmpeg needed: the records and FLV tags are built here byte by byte.
Run: python -X utf8 -m pytest tests/test_flvdemux.py   (or python -X utf8 tests/test_flvdemux.py)
"""
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'eyepiece-pc'))

import flvdemux  # noqa: E402
from flvdemux import AUD, MAX_TAG, START, FlvDemuxer, NativeDemuxer  # noqa: E402

SPS = b'\x67\x42\x00\x1f'
PPS = b'\x68\xce\x3c\x80'
IDR = b'\x65\x88\x84\x00\x11'
PSLICE = b'\x41\x9a\x00\x22'
AUD_NAL = b'\x09\xf0'


def sglf(au, key, t_us):
    return b'SGLF' + struct.pack('<IBQ', len(au), 1 if key else 0, t_us) + au


def flv_header():
    return b'FLV\x01\x01' + struct.pack('>I', 9) + b'\x00\x00\x00\x00'


def flv_tag(body, ttype=9):
    size = len(body)
    head = bytes([ttype]) + size.to_bytes(3, 'big') + b'\x00\x00\x00\x00' + b'\x00\x00\x00'
    return head + body + struct.pack('>I', 11 + size)


def avc_config():
    rec = bytes([1, 0x42, 0x00, 0x1f, 0xFF, 0xE1]) + struct.pack('>H', len(SPS)) + SPS
    rec += bytes([1]) + struct.pack('>H', len(PPS)) + PPS
    return flv_tag(bytes([0x17, 0, 0, 0, 0]) + rec)


def avcc(*nals):
    return b''.join(struct.pack('>I', len(n)) + n for n in nals)


def avc_picture(key, *nals):
    return flv_tag(bytes([0x17 if key else 0x27, 1, 0, 0, 0]) + avcc(*nals))


class NativeDemuxerTest(unittest.TestCase):
    def test_header_is_17_bytes_like_the_swift_writer(self):
        # sgl-capture.swift writes 4 + 4 + 1 + 8 bytes before the access unit.
        self.assertEqual(NativeDemuxer.HDR.size, 17)

    def test_records_split_at_any_byte(self):
        au1 = AUD + START + SPS + START + PPS + START + IDR
        au2 = AUD + START + PSLICE
        data = sglf(au1, True, 1000) + sglf(au2, False, 11000)
        d, out = NativeDemuxer(), []
        for i in range(len(data)):
            out += d.feed(data[i:i + 1])
        self.assertEqual(out, [(au1, True), (au2, False)])
        self.assertEqual(d.last_capture_us, 11000)
        self.assertEqual(len(d.buf), 0)

    def test_partial_record_waits(self):
        d = NativeDemuxer()
        rec = sglf(AUD + START + PSLICE, False, 5)
        self.assertEqual(d.feed(rec[:-1]), [])
        self.assertEqual(d.feed(rec[-1:]), [(AUD + START + PSLICE, False)])

    def test_bad_magic_raises(self):
        with self.assertRaises(ValueError):
            NativeDemuxer().feed(b'XXXX' + struct.pack('<IBQ', 1, 0, 0) + b'\x00')

    def test_oversized_length_raises(self):
        with self.assertRaises(ValueError):
            NativeDemuxer().feed(b'SGLF' + struct.pack('<IBQ', MAX_TAG + 1, 0, 0))


class FlvDemuxerTest(unittest.TestCase):
    def test_keyframe_gets_aud_and_parameter_sets(self):
        data = flv_header() + avc_config() + avc_picture(True, AUD_NAL, IDR) + avc_picture(False, PSLICE)
        d, out = FlvDemuxer(), []
        for i in range(0, len(data), 3):
            out += d.feed(data[i:i + 3])
        self.assertEqual(out, [
            (AUD + START + SPS + START + PPS + START + IDR, True),
            (AUD + START + PSLICE, False),
        ])

    def test_picture_released_without_waiting_for_the_next(self):
        d = FlvDemuxer()
        d.feed(flv_header() + avc_config())
        self.assertEqual(len(d.feed(avc_picture(False, PSLICE))), 1)

    def test_non_video_tags_are_skipped(self):
        d = FlvDemuxer()
        out = d.feed(flv_header() + flv_tag(b'\x02\x00\x0aonMetaData', ttype=18) + avc_picture(False, PSLICE))
        self.assertEqual(out, [(AUD + START + PSLICE, False)])

    def test_not_flv_raises(self):
        with self.assertRaises(ValueError):
            FlvDemuxer().feed(b'\x00\x00\x00\x01' * 4)

    def test_oversized_tag_raises(self):
        d = FlvDemuxer()
        d.feed(flv_header())
        with self.assertRaises(ValueError):
            d.feed(bytes([9]) + (MAX_TAG + 1).to_bytes(3, 'big') + b'\x00' * 7)

    def test_module_has_no_side_imports(self):
        # The demuxers must stay pure (no subprocess, no network) so the Windows sender can import them.
        self.assertEqual(sorted(n for n in vars(flvdemux) if not n.startswith('_')),
                         ['AUD', 'FlvDemuxer', 'MAX_TAG', 'NativeDemuxer', 'START', 'struct'])


if __name__ == '__main__':
    unittest.main()
