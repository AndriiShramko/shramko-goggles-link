"""#287 step 3: the stream-level encoder gate (StreamGate) on real libx264 streams, no goggles.

test_phone_source.py covers the per-picture layer (check_access_unit) with synthetic NALs. This
file covers the layer above it: StreamGate reads the SPS, the PPS and the stream as a whole and
refuses a phone stream that breaks an encoder requirement the per-picture check never sees -
the wrong resolution, more than one reference picture per frame, B-frames, a rate over the 100
fps the goggles decode, or a keyframe interval longer than a second. The streams are real
libx264 output (the same approach as test_x264_stream.py), one synthetic source per control, so
each refusal is the gate's, not a parsing accident. Skips when ffmpeg is not found.

These tests fail without the step 3 change: StreamGate is what refuses the streams below, and
without it the import fails and nothing is refused.
"""
import subprocess

import pytest

import eyepiece_pc
from annexb import AccessUnitSplitter
from phone_source import PhoneStreamError, StreamGate


def _ffmpeg():
    try:
        return eyepiece_pc.find_ffmpeg()
    except SystemExit:
        pytest.skip('ffmpeg not found (no SHRAMKO_FFMPEG, not on PATH)')


def _encode(tmp_path, name, x264, frames, rate=30, size='1920x1080'):
    """One synthetic libx264 stream: the lavfi test source, the given x264 knobs, `frames` pictures."""
    ff = _ffmpeg()
    out = str(tmp_path / name)
    params = 'aud=1:scenecut=0:threads=1:' + x264
    cmd = [ff, '-y', '-f', 'lavfi', '-i', 'testsrc=size=%s:rate=%d' % (size, rate),
           '-frames:v', str(frames), '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
           '-profile:v', 'high', '-preset', 'veryfast', '-x264-params', params,
           '-an', '-f', 'h264', out]
    r = subprocess.run(cmd, capture_output=True, timeout=90)
    assert r.returncode == 0, r.stderr.decode('utf-8', 'replace')[-500:]
    return open(out, 'rb').read()


def _run_gate(data, expected_fps=30):
    """Feed a whole stream through the gate; returns the gate when every picture passed."""
    splitter = AccessUnitSplitter()
    gate = StreamGate(expected_fps=expected_fps)
    for au in splitter.feed(data) + splitter.flush():
        gate.check(au)
    return gate


def test_a_good_stream_passes_and_its_rate_is_read(tmp_path):
    data = _encode(tmp_path, 'good.h264', 'ref=1:bframes=0:keyint=30', 6)
    gate = _run_gate(data)
    assert gate.fps == pytest.approx(30.0, abs=0.5)   # the SPS VUI timing was read


def test_wrong_resolution_is_refused(tmp_path):
    data = _encode(tmp_path, 'res.h264', 'ref=1:bframes=0:keyint=30', 2, size='1280x720')
    with pytest.raises(PhoneStreamError) as exc:
        _run_gate(data)
    assert '1280x720' in str(exc.value) and '1920x1080' in str(exc.value)


def test_more_than_one_reference_picture_is_refused(tmp_path):
    data = _encode(tmp_path, 'ref2.h264', 'ref=2:bframes=0:keyint=30', 2)
    with pytest.raises(PhoneStreamError) as exc:
        _run_gate(data)
    assert 'reference' in str(exc.value)


def test_a_bframe_is_refused(tmp_path):
    data = _encode(tmp_path, 'bf.h264', 'ref=1:bframes=1:keyint=30', 16)
    with pytest.raises(PhoneStreamError) as exc:
        _run_gate(data)
    assert 'B-frame' in str(exc.value)


def test_a_rate_over_100_fps_is_refused(tmp_path):
    data = _encode(tmp_path, 'fps.h264', 'ref=1:bframes=0:keyint=30', 2, rate=120)
    with pytest.raises(PhoneStreamError) as exc:
        _run_gate(data)
    assert '100 fps' in str(exc.value)


def test_a_keyframe_interval_longer_than_a_second_is_refused(tmp_path):
    # 10 fps with a keyframe only every 90 pictures: the gate wants one about every second,
    # i.e. every 10 pictures at this rate, and refuses the sparse stream.
    data = _encode(tmp_path, 'g90.h264', 'ref=1:bframes=0:keyint=90', 13, rate=10)
    with pytest.raises(PhoneStreamError) as exc:
        _run_gate(data)
    assert 'keyframe' in str(exc.value)