"""The BT.709 of the Windows copy chain reaches the H.264 stream itself (intake of PR #202, issue #199).

test_copy_chain_bt709.py checks the filter text and the converted picture. This file encodes the copy chain's own
command (only the grabber is swapped for a picture of pure green) and reads the encoded stream back:
- the SPS carries the colour description (BT.709 primaries, transfer and matrix, limited range), so a decoder that
  reads the tag and one that ignores it (Goggles 3) both get BT.709;
- the decoded picture has the BT.709 numbers of pure green (Y 173, Cb 42, Cr 26), so the encoder did not convert
  the picture a second time;
- a hardware encoder that opens here without the tags also opens with them (a probe that failed only on the tags
  would drop the user to another encoder).
Skipped without ffmpeg; a hardware encoder is skipped where this PC does not have it.
"""
import os
import re
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'eyepiece-pc'))
import eyepiece_pc as ep_pc  # noqa: E402

GREEN_709 = (173, 42, 26)
TAG_WORDS = ('-colorspace', '-color_primaries', '-color_trc')
VUI_FIELDS = ('colour_description_present_flag', 'colour_primaries', 'transfer_characteristics',
              'matrix_coefficients', 'video_full_range_flag')


def _ffmpeg():
    try:
        return ep_pc.find_ffmpeg()
    except SystemExit:
        pytest.skip('ffmpeg not found (no SHRAMKO_FFMPEG, not on PATH)')


def _green_copy_chain(ffmpeg, encoder, path, keep_tags=True):
    """The ddagrab copy chain's command for `encoder`, with ddagrab + hwdownload replaced by a green BGRA source."""
    cmd = ep_pc.encoder_command(ffmpeg, 'desktop', 30, 20, 0, 1, frames=3, encoder=encoder, capture='ddagrab',
                                out=path)
    i = cmd.index('-filter_complex') + 1
    graph = cmd[i]
    head = graph.index('format=bgra,') + len('format=bgra,')
    assert graph.startswith('ddagrab=') and ',hwdownload,' in graph[:head], graph
    cmd[i] = 'color=c=0x00FF00:s=1920x1080:r=30,format=bgra,' + graph[head:]
    if not keep_tags:
        for word in TAG_WORDS:
            while word in cmd:
                k = cmd.index(word)
                del cmd[k:k + 2]
    return cmd


def _run(cmd):
    return subprocess.run(cmd, capture_output=True, timeout=120)


def _vui(ffmpeg, path):
    r = _run([ffmpeg, '-hide_banner', '-nostdin', '-loglevel', 'info', '-i', path, '-c', 'copy',
              '-bsf:v', 'trace_headers', '-frames:v', '1', '-f', 'null', '-'])
    assert r.returncode == 0, r.stderr[-400:]
    text = r.stderr.decode('utf-8', 'replace')
    found = {}
    for name in VUI_FIELDS:
        m = re.search(r'\b%s\s+[01]+\s*=\s*(\d+)' % name, text)
        found[name] = int(m.group(1)) if m else None
    return found


def _green_of(ffmpeg, path):
    r = _run([ffmpeg, '-hide_banner', '-nostdin', '-loglevel', 'error', '-i', path, '-frames:v', '1',
              '-f', 'rawvideo', '-pix_fmt', 'nv12', '-'])
    assert r.returncode == 0, r.stderr[-400:]
    out = r.stdout
    assert len(out) == 1920 * 1080 * 3 // 2, len(out)
    uv = 1920 * 1080 + 270 * 1920 + 960
    return out[540 * 1920 + 960], out[uv], out[uv + 1]


@pytest.mark.parametrize('encoder', ['libx264', 'h264_nvenc', 'h264_amf', 'h264_qsv'])
def test_the_copy_chain_stream_says_and_carries_bt709(encoder, tmp_path):
    ffmpeg = _ffmpeg()
    path = str(tmp_path / ('green-%s.h264' % encoder))
    r = _run(_green_copy_chain(ffmpeg, encoder, path))
    if r.returncode != 0:
        if encoder == 'libx264':
            pytest.fail(r.stderr[-400:])
        bare = _run(_green_copy_chain(ffmpeg, encoder, str(tmp_path / 'bare.h264'), keep_tags=False))
        # the encoder does not open on this PC at all: nothing to say; it opens only without the tags: a finding
        assert bare.returncode != 0, ('opens without the tags, fails with them', r.stderr[-400:])
        pytest.skip('%s does not open on this PC' % encoder)
    vui = _vui(ffmpeg, path)
    assert vui == {'colour_description_present_flag': 1, 'colour_primaries': 1, 'transfer_characteristics': 1,
                   'matrix_coefficients': 1, 'video_full_range_flag': 0}, vui
    got = _green_of(ffmpeg, path)
    assert all(abs(a - b) <= 2 for a, b in zip(got, GREEN_709)), (got, GREEN_709)
