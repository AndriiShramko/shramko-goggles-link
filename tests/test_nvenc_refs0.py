"""Issue #300 (GTX 1650 laptop, 1.6.8): NVENC refused '-refs 1' with "Multiple reference frames are not supported by
the device" and the sender fell back to the processor. Now, on exactly that error, the same encoder test runs once
more with '-refs 0 -dpb_size 1'; it is kept only inside what the goggles already decode every day (one active
reference in every PPS and slice, every SPS max_num_ref_frames at most 2), else the fallback is as before. One run-log
line says which and names both numbers.

Fakes only (a fake subprocess.run for ffmpeg and for its trace_headers dump). No GPU, no goggles. The traces are the
lines measured 12.12.2026 on an RTX 4090 (driver 616.92, bundled gyan 9.1, 'p1 ull', read with the code's _TRACE_CMD):
'-refs 1', the stream the goggles decode, has max_num_ref_frames 2 and 1 active reference; '-refs 0' has 3 and 3.
#320: on an RTX 2060 SUPER (driver 621.47, gyan 9.1, the sender's NVENC flags, 1080p100, 300 pictures) '-refs 0' alone
gave 3 and 3 too, and '-refs 0 -dpb_size 1' gave max_num_ref_frames 1 and 1 active reference in every PPS and slice.
"""
import subprocess
from pathlib import Path

import pytest

import eyepiece_pc as ep_pc
from h264_test_stream import WITH_AUD

FF = 'ffmpeg-test.exe'
# the words of the issue, as FFmpeg prints them when the encoder does not open
REFS_ERROR = ('[h264_nvenc @ 0000020f] Multiple reference frames are not supported by the device\n'
              '[vost#0:0/h264_nvenc @ 0000020f] Error while opening encoder - maybe incorrect parameters such as '
              'bit_rate, rate, width or height.\n')
OLD_DRIVER = ('[h264_nvenc @ 0000020f] Driver does not support the required nvenc API version. Required: 13.1 '
              'Found: 13.0\n')
# PR #304 (@flaviomartil): two more NVENC failures that must not be retried with -refs 0
UNSUPPORTED_DEVICE = '[h264_nvenc @ 0] OpenEncodeSessionEx failed: unsupported device (2)\n'
ONE_REF = ('[trace_headers @ 01] 48          max_num_ref_frames                                        010 = 1\n'
           '[trace_headers @ 01] 120         num_ref_idx_l0_default_active_minus1                        1 = 0\n')
# measured (logger address shortened): the RTX 4090 '-refs 1' stream, what the goggles decode every day
RTX4090_REFS1 = ('[trace_headers @ 01] 48          max_num_ref_frames                                        011 = 2\n'
                 '[trace_headers @ 01] 13          num_ref_idx_l0_default_active_minus1                        1 = 0\n')
# measured: the '-refs 0' stream of the RTX 4090 (PPS 3 active, a few slices override to 1 and 2)
RTX4090_REFS0 = ('[trace_headers @ 01] 48          max_num_ref_frames                                      00100 = 3\n'
                 '[trace_headers @ 01] 13          num_ref_idx_l0_default_active_minus1                      011 = 2\n'
                 '[trace_headers @ 01] 20          num_ref_idx_l0_active_minus1                                1 = 0\n'
                 '[trace_headers @ 01] 20          num_ref_idx_l0_active_minus1                              010 = 1\n')
MAX2_ACTIVE2 = RTX4090_REFS1.replace('1 = 0', '010 = 1')
MAX3_ACTIVE1 = RTX4090_REFS1.replace('011 = 2', '00100 = 3')
# review l2b: a slice that overrides the PPS to 2 active references, and a second SPS with a larger value
SLICE_OVERRIDE2 = RTX4090_REFS1 + ('[trace_headers @ 01] 20          num_ref_idx_l0_active_minus1'
                                   '                              010 = 1\n')
SECOND_SPS3 = ONE_REF + ('[trace_headers @ 01] 48          max_num_ref_frames'
                         '                                      00100 = 3\n')
# #320, measured on the RTX 2060 SUPER: '-refs 0' alone gives the RTX 4090's lines, '-refs 0 -dpb_size 1' one reference
RTX2060S_REFS0 = RTX4090_REFS0
RTX2060S_REFS0_DPB1 = ONE_REF


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setattr(ep_pc, 'NVENC_REFS0', {}, raising=False)
    monkeypatch.setattr(ep_pc, '_NVENC_REFS_SAID', [], raising=False)
    monkeypatch.setattr(ep_pc, 'NVENC_DRIVER', {})


def _fake(monkeypatch, refs1_err=REFS_ERROR, refs0_rc=0, trace=ONE_REF, refs1_rc=None):
    """`trace`: the trace_headers lines of the -refs 0 test stream, or a function of that test's command."""
    calls = []

    def run(cmd, **kw):
        calls.append(list(cmd))
        if 'trace_headers' in cmd:
            assert kw.get('input') == WITH_AUD, 'the trace reads the -refs 0 test stream'
            lines = trace(calls[-2]) if callable(trace) else trace
            return subprocess.CompletedProcess(cmd, 0, b'', lines.encode())
        refs = cmd[cmd.index('-refs') + 1]
        if refs == '1':
            rc = (1 if refs1_err else 0) if refs1_rc is None else refs1_rc
            return subprocess.CompletedProcess(cmd, rc, b'' if rc else WITH_AUD, (refs1_err or '').encode())
        assert cmd[-3:] == ['-f', 'h264', 'pipe:1'], 'the -refs 0 test writes its stream to the pipe'
        return subprocess.CompletedProcess(cmd, refs0_rc, WITH_AUD, b'' if refs0_rc == 0 else REFS_ERROR.encode())
    monkeypatch.setattr(ep_pc.subprocess, 'run', run)
    return calls


def _probe():
    return ep_pc.probe(FF, 'test', 'ddagrab', 'h264_nvenc', 100, 0)


def _session_cmd(preset=''):
    return ep_pc.encoder_command(FF, 'test', 100, 30, 0, 1, encoder='h264_nvenc', capture='ddagrab',
                                 encoder_preset=preset)


def _refs(cmd):
    return cmd[cmd.index('-refs') + 1]


def _refs0_args(cmd):
    at = cmd.index('-refs')
    return cmd[at:at + 4] == ['-refs', '0', '-dpb_size', '1'] and cmd.count('-dpb_size') == 1


def _said():
    lines = []
    getattr(ep_pc, 'say_nvenc_refs', lambda log: None)(lines.append)   # absent on 1.6.9 (NEG control)
    return lines


@pytest.mark.parametrize('trace, sps', [(ONE_REF, 1), (RTX4090_REFS1, 2)], ids=['max1-active1', 'max2-active1'])
def test_gtx1650_refs_error_retries_with_refs0_and_keeps_one_reference_frame(monkeypatch, trace, sps):
    calls = _fake(monkeypatch, trace=trace)
    ok, err = _probe()
    assert ok and err == ''
    assert len(calls) == 3 and [_refs(c) for c in calls[:2]] == ['1', '0']
    assert '-dpb_size' not in calls[0] and _refs0_args(calls[1]), 'the retry is -refs 0 -dpb_size 1 (#320)'
    assert ep_pc.NVENC_REFS0[FF] == 'p1 ull'
    # the session runs with -refs 0 and the words that were checked, not the plan's other preset
    cmd = _session_cmd('p4')
    assert _refs(cmd) == '0' and cmd[cmd.index('-preset') + 1] == 'p1' and cmd[cmd.index('-tune') + 1] == 'ull'
    assert _refs0_args(cmd), 'the session sends the arguments of the stream that was checked'
    lines = _said()
    assert len(lines) == 1 and 'with -refs 0 -dpb_size 1' in lines[0] and '1 reference frame' in lines[0], lines
    assert '(max_num_ref_frames %d)' % sps in lines[0], lines
    assert _said() == [], 'said once'


@pytest.mark.parametrize('trace, sps, active', [(RTX4090_REFS0, 3, 3), (MAX2_ACTIVE2, 2, 2), (MAX3_ACTIVE1, 3, 1),
                                                 (SLICE_OVERRIDE2, 2, 2), (SECOND_SPS3, 3, 1)],
                         ids=['max3-active3', 'max2-active2', 'max3-active1', 'slice-override2', 'second-sps3'])
def test_refs0_stream_outside_what_the_goggles_decode_is_refused(monkeypatch, trace, sps, active):
    calls = _fake(monkeypatch, trace=trace)
    ok, err = _probe()
    assert not ok and 'Error while opening encoder' in err, 'the first test\'s own error, as before'
    assert ep_pc.NVENC_REFS0[FF] == ''
    assert _refs(_session_cmd()) == '1'
    lines = _said()
    named = 'not used (its test stream has max_num_ref_frames %d and %d active reference' % (sps, active)
    assert len(lines) == 1 and named in lines[0] and 'at most 2 and 1' in lines[0], lines
    calls.clear()
    assert _probe()[0] is False
    assert len(calls) == 1, 'a refused ffmpeg is not tried with -refs 0 again'
    assert _said() == []


def test_dpb_size_1_keeps_a_card_whose_driver_picks_three_references(monkeypatch):
    # #320: the RTX 2060 SUPER's measured streams. With '-refs 0' alone the check refuses (3 and 3) and the card would
    # stay on the processor; with '-dpb_size 1' the same card's stream has one reference frame and is kept.
    calls = _fake(monkeypatch, trace=lambda retry: RTX2060S_REFS0_DPB1 if _refs0_args(retry) else RTX2060S_REFS0)
    assert _probe() == (True, '')
    assert len(calls) == 3 and _refs0_args(calls[1]) and ep_pc.NVENC_REFS0[FF] == 'p1 ull'
    assert '(max_num_ref_frames 1)' in _said()[0]
    assert _refs0_args(_session_cmd())


def test_refs0_stream_with_three_active_references_is_refused(monkeypatch):
    trace = ONE_REF.replace('1 = 0', '011 = 2')
    _fake(monkeypatch, trace=trace)
    assert _probe()[0] is False
    assert 'max_num_ref_frames 1 and 3 active references' in _said()[0]


def test_unreadable_test_stream_is_refused(monkeypatch):
    _fake(monkeypatch, trace='')
    assert _probe()[0] is False
    assert 'could not be read' in _said()[0]


def test_refs0_that_fails_too_keeps_the_fallback(monkeypatch):
    calls = _fake(monkeypatch, refs0_rc=1)
    assert _probe()[0] is False
    assert len(calls) == 2 and not any('trace_headers' in c for c in calls)
    assert 'it failed too' in _said()[0]


@pytest.mark.parametrize('error', [OLD_DRIVER, UNSUPPORTED_DEVICE, ''], ids=['old-driver', 'unsupported-device',
                                                                            'empty-stderr'])
def test_other_errors_are_not_retried(monkeypatch, error):
    calls = _fake(monkeypatch, refs1_err=error, refs1_rc=1)
    assert _probe()[0] is False
    assert len(calls) == 1 and ep_pc.NVENC_REFS0 == {} and _said() == []
    if error == OLD_DRIVER:
        assert ep_pc.NVENC_DRIVER.get('needs') == '610'


def test_a_card_that_opens_refs1_keeps_it(monkeypatch):
    calls = _fake(monkeypatch, refs1_err='')
    assert _probe() == (True, '')
    assert len(calls) == 1 and ep_pc.NVENC_REFS0 == {} and _said() == []
    assert '-dpb_size' not in calls[0]
    cmd = _session_cmd()
    assert _refs(cmd) == '1' and '-dpb_size' not in cmd


def test_other_encoders_keep_refs1_after_nvenc_took_refs0(monkeypatch):
    _fake(monkeypatch)
    assert _probe()[0]
    for encoder in ('h264_amf', 'h264_qsv'):
        cmd = ep_pc.encoder_command(FF, 'test', 100, 30, 0, 1, encoder=encoder, capture='ddagrab')
        assert _refs(cmd) == '1' and '-dpb_size' not in cmd, encoder


def test_the_answer_is_kept_per_ffmpeg_path(monkeypatch):
    # PR #304: -refs 0 belongs to the ffmpeg whose test took it; another ffmpeg keeps -refs 1 and its own words
    _fake(monkeypatch)
    assert _probe()[0] and ep_pc.NVENC_REFS0 == {FF: 'p1 ull'}
    other = ep_pc.encoder_command('other-ffmpeg.exe', 'test', 100, 30, 0, 1, encoder='h264_nvenc', capture='ddagrab',
                                  encoder_preset='p4')
    assert _refs(other) == '1' and '-dpb_size' not in other and other[other.index('-preset') + 1] == 'p4'
    assert _refs(_session_cmd('p4')) == '0'


def _stream(monkeypatch, encoder, ffmpeg=FF):
    """Ported from PR #304: one _stream_one start whose first session ends at once; the run-log lines."""
    lines = []
    args = type('A', (), dict(fps=0, gpu_paths=None, recorder=None))()

    def session(*a):
        raise ep_pc.GogglesLost('end of the test')
    monkeypatch.setattr(ep_pc, 'session', session)
    monkeypatch.setattr(ep_pc, 'park_if_stopping', lambda: None)
    with pytest.raises(ep_pc.GogglesLost):
        ep_pc._stream_one(args, ffmpeg, 'ddagrab', encoder, dict(sent=0, shown=0, sessions=0), [], lines.append)
    return lines


def test_every_nvenc_session_start_says_it_runs_with_refs0(monkeypatch):
    ep_pc.NVENC_REFS0[FF] = 'p1 ull'
    line = getattr(ep_pc, 'NVENC_REFS0_SESSION_LINE', 'absent before PR #304 %s') % 'p1 ull'
    assert line in _stream(monkeypatch, 'h264_nvenc')
    assert line in _stream(monkeypatch, 'h264_nvenc'), 'at every start, not once per run'
    assert not any('-refs 0' in ln for ln in _stream(monkeypatch, 'libx264'))


@pytest.mark.parametrize('refs0', [{}, {FF: ''}], ids=['never-retried', 'refs0-refused'])
def test_no_session_line_when_nvenc_keeps_refs1(monkeypatch, refs0):
    monkeypatch.setattr(ep_pc, 'NVENC_REFS0', refs0)
    lines = _stream(monkeypatch, 'h264_nvenc')
    assert lines and not any('-refs 0' in ln for ln in lines), lines


def test_gpu_path_test_retries_too(monkeypatch):
    calls = _fake(monkeypatch)
    cmd = ep_pc.encoder_command(FF, 'test', 100, 20, 0, 1, frames=6, encoder='h264_nvenc', capture='ddagrab',
                                out='null')
    assert ep_pc._probe_gpu_cmd(cmd) == (True, '')
    assert len(calls) == 3 and _refs0_args(calls[1]) and ep_pc.NVENC_REFS0[FF] == 'p1 ull'


def test_architecture_states_the_measured_stream():
    # docs/ARCHITECTURE.md said "1 reference frame" and "frame_num 4 bits"; the measured -refs 1 stream (the envelope
    # constant) has max_num_ref_frames 2, 1 active reference and an 8-bit frame_num
    text = (Path(__file__).resolve().parents[1] / 'docs' / 'ARCHITECTURE.md').read_text(encoding='utf-8')
    assert 'the SPS says `max_num_ref_frames` %d' % getattr(ep_pc, 'NVENC_REFS0_MAX_REF_FRAMES', 1) in text
    assert 'every PPS and slice has 1 active reference' in text
    assert '`frame_num` is 8 bits (`log2_max_frame_num_minus4` 4' in text and '4 bits (0–15)' not in text
