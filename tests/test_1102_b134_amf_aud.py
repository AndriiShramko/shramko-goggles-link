"""B-134 (report on 1.10.0, Goggles 3, Radeon Vega 10, driver 26.20.14054.1001 of 2019): `ddagrab + h264_amf: ok` in the
encoder test, then three times "Capture ended after 0 frames (no AUD found; is -aud 1 set?)" and the processor. The test
threw its stream away; now it is cut by the session's splitter, and an AMF stream without an access unit delimiter is
tried once more with FFmpeg's h264_metadata filter.

Not checked on an AMD card: this PC has none. The card is imitated by libx264 with aud=0 (small pictures, on the
processor) behind the filter of the real command; the other tests use a stand-in for ffmpeg. No capture, no goggles.
"""
import subprocess
import sys

import pytest

import eyepiece_pc as ep
from annexb import AccessUnitSplitter, nal_types, vcl_count
from h264_test_stream import AUD, KEY, PICTURE, SC, WITH_AUD, WITHOUT_AUD

FF = 'ffmpeg-test.exe'
FILTER = 'h264_metadata=aud=remove,h264_metadata=aud=insert'
SECOND_SLICE = SC + b'\x41\x4a\x24'                    # first_mb_in_slice is not 0: the same picture goes on


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    """Every test starts like a new process (raising=False: the negative control runs on the old code)."""
    monkeypatch.setattr(ep, 'AMF_AUD_FILTER', {}, raising=False)
    monkeypatch.setattr(ep, 'AMF_USAGE', ['ultralowlatency'])
    monkeypatch.setattr(ep, 'QSV_LOW_POWER', {})
    monkeypatch.setattr(ep, '_NVENC_REFS_SAID', [])


def fake(monkeypatch, answer):
    """subprocess.run -> exit code 0 and the bytes `answer(cmd)`; the commands it got."""
    cmds = []

    def run(cmd, **kw):
        cmds.append(list(cmd))
        out = answer(cmd)
        if isinstance(out, Exception):
            raise out
        return subprocess.CompletedProcess(cmd, 0, out, b'Opened dxgi output 0 with dimensions 2560x1440\n'
                                           if 'verbose' in cmd else b'')
    monkeypatch.setattr(ep.subprocess, 'run', run)
    return cmds


def session(encoder='h264_amf', ffmpeg=FF, **kw):
    return ep.encoder_command(ffmpeg, 'desktop', 100, 40, 0, 1, encoder=encoder, capture='ddagrab', **kw)


TESTS = {'copy': lambda e: ep.probe(FF, 'desktop', 'ddagrab', e, 100, 0),
         'gdigrab': lambda e: ep.probe(FF, 'desktop', 'gdigrab', e, 100, 0),
         'no-copy': lambda e: ep.probe_gpu_path(FF, e, 100, 0),
         'owner': lambda e: ep.probe_owner_scale(FF, e, 'intel', 100, 0)}


@pytest.mark.parametrize('path, encoder', [
    ('copy', 'h264_nvenc'), ('copy', 'h264_qsv'), ('copy', 'libx264'), ('copy', 'h264_amf'), ('gdigrab', 'h264_amf'),
    ('no-copy', 'h264_qsv'), ('owner', 'h264_amf'), ('owner', 'libx264')])
@pytest.mark.parametrize('stream, why', [
    (WITHOUT_AUD, 'no access unit delimiter (AUD)'),
    (AUD + KEY + PICTURE * 5, 'before only 1 of 6 pictures'),
    (b'', 'no picture')], ids=['none', 'first-only', 'empty'])
def test_an_encoder_whose_stream_the_session_cannot_cut_is_no_with_the_reason(monkeypatch, path, encoder, stream, why):
    fake(monkeypatch, lambda cmd: stream)
    ok, err = TESTS[path](encoder)
    assert not ok and why in err[:160], (ok, err)                       # the run log shows 160 characters
    assert FILTER not in session()
    # the same path takes a stream with an AUD before each picture, also when a picture has several slices
    for good in (WITH_AUD, WITH_AUD.replace(PICTURE, PICTURE + SECOND_SLICE)):
        fake(monkeypatch, lambda cmd, good=good: good)
        assert TESTS[path](encoder) == (True, '')


@pytest.mark.parametrize('path', ['copy', 'gdigrab', 'owner'])
def test_amf_without_an_aud_is_tried_with_the_filter_and_the_session_keeps_it(monkeypatch, path):
    others = {e: session(e) for e in ('h264_nvenc', 'h264_qsv', 'libx264')}
    before = session()
    cmds = fake(monkeypatch, lambda cmd: WITH_AUD if FILTER in cmd else WITHOUT_AUD)
    assert TESTS[path]('h264_amf') == (True, '')
    assert [FILTER in c for c in cmds] == [False, True] and ep.AMF_USAGE == ['ultralowlatency']
    cmd = session()
    at = cmd.index('-bsf:v')
    assert cmd[at - 2:at + 2] == ['-aud', '1', '-bsf:v', FILTER] and cmd[:at] + cmd[at + 2:] == before
    assert {e: session(e) for e in others} == others                    # NVIDIA, Intel, x264: byte for byte as before
    assert FILTER not in session(ffmpeg='other-ffmpeg.exe')             # the answer belongs to the ffmpeg that gave it
    lines = []
    ep.say_nvenc_refs(lines.append)
    assert len(lines) == 1 and 'no access unit delimiter' in lines[0]
    cmds.clear()
    assert TESTS[path]('h264_amf') == (True, '') and len(cmds) == 1     # the next test starts with the filter


def test_amf_with_an_aud_keeps_its_command_and_its_one_test(monkeypatch):
    before = session()
    cmds = fake(monkeypatch, lambda cmd: WITH_AUD)
    assert TESTS['copy']('h264_amf') == (True, '')
    assert len(cmds) == 1 and cmds[0][-3:] == ['-f', 'h264', 'pipe:1']  # its stream is read, not thrown away
    assert session() == before and '-bsf:v' not in before


@pytest.mark.skipif(sys.platform != 'win32', reason='the ddagrab ladder exists on Windows only')
@pytest.mark.parametrize('filtered', [WITHOUT_AUD, subprocess.TimeoutExpired('ffmpeg', 25)], ids=['no-help', 'hangs'])
def test_when_the_filter_does_not_help_the_next_encoder_is_taken_at_once(monkeypatch, filtered):
    monkeypatch.setattr(ep, '_adapter_names', lambda: ['AMD Radeon(TM) RX Vega 10 Graphics'])
    monkeypatch.setattr(ep, '_WEB360_RUN', [False])
    fake(monkeypatch, lambda cmd: WITH_AUD if 'h264_amf' not in cmd else filtered if FILTER in cmd else WITHOUT_AUD)
    lines = []
    assert next(ep.working_pipelines(FF, 'desktop', 0, log=lines.append, failed={})) == ('ddagrab', 'libx264')
    said = [ln for ln in lines if 'h264_amf' in ln]
    assert len(said) == 1 and 'no (its test stream has no access unit delimiter (AUD)' in said[0], lines
    assert FILTER not in session()


# ---- the filter itself, with the real ffmpeg -----------------------------------------------------------------------

def as_x264(cmd, frames, aud):
    """An h264_amf command as libx264 on a small test picture: `-aud 1` ignored (aud=0) or obeyed; filter and output kept."""
    at = cmd.index('-bsf:v') if '-bsf:v' in cmd else None
    return ([cmd[0], '-hide_banner', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=640x360:rate=30',
             '-frames:v', str(frames), '-c:v', 'libx264', '-preset', 'ultrafast', '-tune', 'zerolatency', '-x264-params',
             'aud=%d:keyint=15:min-keyint=15:scenecut=0:threads=1:repeat-headers=1' % aud]
            + (cmd[at:at + 2] if at else []) + cmd[-3:])


def test_a_real_stream_without_an_aud_is_cut_into_pictures_after_the_filter(monkeypatch):
    try:
        ffmpeg = ep.find_ffmpeg()
    except SystemExit:
        pytest.skip('ffmpeg not found (no SHRAMKO_FFMPEG, not on PATH)')
    real = subprocess.run
    monkeypatch.setattr(ep.subprocess, 'run', lambda cmd, **kw: real(as_x264(cmd, 6, 0), **kw))
    ok, err = ep.probe(ffmpeg, 'desktop', 'ddagrab', 'h264_amf', 100, 0)
    assert ok, err

    def pictures(cmd, aud):
        r = real(as_x264(cmd, 60, aud), capture_output=True, timeout=30)
        assert r.returncode == 0, r.stderr
        splitter, units = AccessUnitSplitter(), []
        for i in range(0, len(r.stdout), 5000):                          # in pieces, as the session reads the pipe
            units += splitter.feed(r.stdout[i:i + 5000])
        return units + splitter.flush()
    units = pictures(session(ffmpeg=ffmpeg), 0)
    assert len(units) == 60 and all(vcl_count(u) == 1 and nal_types(u).count(9) == 1 for u in units)
    assert [i for i, u in enumerate(units) if 7 in nal_types(u) and 5 in nal_types(u)] == [0, 15, 30, 45]
    # a stream that has its AUD already (another card of this PC) does not get a second one, and nothing but the
    # delimiter is added: the same bytes as x264 with its own AUD and no filter
    assert pictures(session(ffmpeg=ffmpeg), 1) == units
    ep.AMF_AUD_FILTER.clear()
    assert pictures(session(ffmpeg=ffmpeg), 1) == units
