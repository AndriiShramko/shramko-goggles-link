"""Lane 187-small, items 6 and 11, N3 route: the encoder and the screen capture are tested on this PC before anything
goes to the goggles, and the settings that worked for other people's cards are the next steps when the usual command
cannot encode (nitinbngowda/OpenN3Display issues #13, #20 and #34).

A stand-in for ffmpeg answers the tests. No card, no screen capture, no goggles, no USB.
"""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'orchestrator'))

import n3_adb  # noqa: E402
import n3_video0  # noqa: E402
import shramko_goggles_link as launcher  # noqa: E402

NO_GRAB = b'[Parsed_ddagrab_0 @ 000001f0a1b2c3d9] Selected output not supported\n'
ERROR3 = b'[h264_amf @ 000001f0a1b2c3d4] encoder->Init() failed with error 3\n'
TEXTURE = b'[Parsed_vpp_qsv_2 @ 000001f0a1b2c3d4] Could not create the texture (80070057)\n'
NO_CUDA = b'[h264_nvenc @ 000001f0a1b2c3d4] Cannot load nvcuda.dll\n'
NO_AMF = b'[h264_amf @ 000001f0a1b2c3d4] DLL amfrt64.dll failed to open\n'
START = ['--experimental-n3-stream', '--n3-firmware=01.00.0900']


def after(cmd, name):
    return cmd[cmd.index(name) + 1] if name in cmd else None


class Pc:
    """ffmpeg on a PC: `refuses(encoder, usage, grabber, zero copy)` gives FFmpeg's error, None = pictures come."""

    def __init__(self, refuses):
        self.refuses, self.cmds, self.said = refuses, [], []

    def run(self, cmd, **kw):
        self.cmds.append(cmd)
        text = ' '.join(cmd)
        why = self.refuses(after(cmd, '-c:v'), after(cmd, '-usage'), 'gdigrab' if 'gdigrab' in cmd else 'ddagrab',
                           'hwdownload' not in text)
        if why == 'hangs':
            raise subprocess.TimeoutExpired(cmd, kw['timeout'])
        return subprocess.CompletedProcess(cmd, 1 if why else 0, b'', why or b'')

    def choose(self, encoder=None):
        return n3_video0.choose_encoder(encoder, ffmpeg='ffmpeg', log=self.said.append, run=self.run)


def nvidia_only(codec, usage, grabber, zero):
    return None if codec == 'h264_nvenc' else NO_AMF


# ---- a PC that works today is not changed ----------------------------------------------------------------------

@pytest.mark.parametrize('encoder', ['d3d11-nvenc', 'nvenc-cpu', 'qsv-zc', 'amf-d3d11'])
def test_a_first_step_that_works_is_the_command_of_1_8_6(encoder):
    pc = Pc(lambda *a: None)
    assert pc.choose(encoder) == (encoder, 'ddagrab') and len(pc.cmds) == 1
    assert Pc(lambda *a: None).choose() == ('d3d11-nvenc', 'ddagrab')
    stream = n3_video0.build_ffmpeg_cmd('ffmpeg', encoder)
    test = pc.cmds[0]                                    # the same command, a few pictures thrown away
    i = test.index('-frames:v')
    assert test[:i] == stream[:i] and stream[i:] == ['-f', 'h264', 'pipe:1'] and test[-3:] == ['-f', 'null', '-']


# ---- item 11: older AMD cards, a refused ddagrab ---------------------------------------------------------------

def test_an_rx_580_gets_the_lowlatency_step():
    pc = Pc(lambda codec, usage, grabber, zero: ERROR3 if usage == 'ultralowlatency' else None)
    assert pc.choose('amf-d3d11') == ('amf-lowlatency', 'ddagrab')
    cmd = n3_video0.build_ffmpeg_cmd('ffmpeg', 'amf-lowlatency')
    assert (after(cmd, '-c:v'), after(cmd, '-usage'), after(cmd, '-bf')) == ('h264_amf', 'lowlatency', '0')
    graph = after(cmd, '-i')
    assert 'ddagrab' in graph and 'hwdownload,format=bgra' in graph and graph.endswith('format=nv12')
    assert cmd.count('-usage') == 1 and after(cmd, '-aud') == '1' and cmd[-1] == 'pipe:1'
    assert any('failed with error 3' in s for s in pc.said)


def test_a_card_whose_ddagrab_is_refused_gets_gdigrab():
    pc = Pc(lambda codec, usage, grabber, zero: NO_GRAB if grabber == 'ddagrab' else None)
    assert pc.choose('amf-d3d11') == ('amf-d3d11', 'gdigrab')
    cmd = n3_video0.build_ffmpeg_cmd('ffmpeg', 'amf-d3d11', capture='gdigrab')
    assert (after(cmd, '-f'), after(cmd, '-i'), after(cmd, '-usage')) == ('gdigrab', 'desktop', 'ultralowlatency')
    assert after(cmd, '-pix_fmt') == 'nv12' and 'scale=1920:1080' in after(cmd, '-vf') and 'ddagrab' not in ' '.join(cmd)
    assert any('whole desktop' in s for s in pc.said)
    assert pc.choose('d3d11-nvenc') == ('nvenc-cpu', 'gdigrab')


# ---- item 6: Intel -----------------------------------------------------------------------------------------------

def test_intel_whose_zero_copy_chain_fails_copies_the_picture_first():
    pc = Pc(lambda codec, usage, grabber, zero: TEXTURE if zero else None)
    assert pc.choose('qsv-zc') == ('qsv-sys', 'ddagrab')
    cmd = n3_video0.build_ffmpeg_cmd('ffmpeg', 'qsv-sys')
    graph = after(cmd, '-filter_complex')
    assert graph.startswith('ddagrab=') and graph.endswith('hwdownload,format=bgra,scale=1920:1080:flags=fast_bilinear,'
                                                           'format=nv12[v]')
    assert after(cmd, '-c:v') == 'h264_qsv' and 'vpp_qsv' not in graph and 'hwmap' not in graph
    assert 'lavfi' not in cmd and '-i' not in cmd                     # one graph: no input queue that fills up
    zero = n3_video0.build_ffmpeg_cmd('ffmpeg', 'qsv-zc')             # the encoder itself is set as before
    assert cmd[cmd.index('-c:v'):] == zero[zero.index('-c:v'):]
    assert any('80070057' in s for s in pc.said)


def test_intel_whose_ddagrab_is_refused_gets_gdigrab():
    pc = Pc(lambda codec, usage, grabber, zero: NO_GRAB if grabber == 'ddagrab' else None)
    assert pc.choose('qsv-zc') == ('qsv-sys', 'gdigrab')
    assert after(n3_video0.build_ffmpeg_cmd('ffmpeg', 'qsv-sys', capture='gdigrab'), '-pix_fmt') == 'nv12'


def test_an_intel_only_pc_needs_no_choice():
    pc = Pc(lambda codec, usage, grabber, zero: (TEXTURE if zero else None) if codec == 'h264_qsv' else NO_CUDA)
    assert pc.choose() == ('qsv-sys', 'ddagrab')


def test_no_encoder_chosen_goes_on_to_the_other_cards():
    pc = Pc(lambda codec, usage, grabber, zero: None if codec == 'h264_amf' else NO_CUDA)
    assert pc.choose() == ('amf-d3d11', 'ddagrab')
    assert Pc(lambda codec, *a: None if codec == 'h264_amf' else NO_CUDA).choose('d3d11-nvenc') is None   # a choice is kept


def test_nothing_works_and_a_test_without_an_answer():
    pc = Pc(lambda *a: NO_GRAB)
    assert pc.choose('amf-d3d11') is None
    assert 'Nothing was sent to the goggles' in pc.said[-1] and 'Selected output not supported' in pc.said[-1]
    assert Pc(lambda *a: 'hangs').choose('amf-d3d11') == ('amf-d3d11', 'ddagrab')            # as 1.8.6 would start


# ---- the start: the PC first, then the goggles -----------------------------------------------------------------

@pytest.fixture
def start(monkeypatch):
    done = []
    monkeypatch.setattr(launcher, 'say', lambda *a: done.append(('say', a)))
    monkeypatch.setattr(launcher, 'n3_analog_kept', lambda shell: [])
    monkeypatch.setattr(n3_adb, 'run', lambda **k: done.append(('goggles', 'root channel')) or 0)
    monkeypatch.setattr(n3_adb, 'stop_and_revert', lambda **k: 0)
    import deadman
    monkeypatch.setattr(deadman, 'install', lambda *a, **k: None)

    def go(picked, *argv):
        monkeypatch.setattr(n3_video0, 'choose_encoder',
                            lambda encoder=None, **k: done.append(('pc', encoder)) or picked, raising=False)
        monkeypatch.setattr(n3_video0, 'run', lambda **k: done.append(('stream', {x: k[x] for x in k if x != 'log'})) or 0)
        code = launcher.n3_stream_mode(START + list(argv))
        return code, [d for d in done if d[0] != 'say']
    return go


@pytest.mark.skip(reason="n3_stream_mode is lane/187-n3-whole\u2019s n3_transport chain in 1.8.7; this pins the superseded n3_video0 launcher path")
def test_a_pc_without_an_encoder_touches_no_goggles(start):
    assert start(None) == (1, [('pc', None)])


@pytest.mark.skip(reason="n3_stream_mode is lane/187-n3-whole\u2019s n3_transport chain in 1.8.7; this pins the superseded n3_video0 launcher path")
def test_the_step_that_worked_is_the_one_that_streams(start):
    assert start(('amf-lowlatency', 'gdigrab'), '--n3-encoder=amf-d3d11') == (0, [
        ('pc', 'amf-d3d11'), ('goggles', 'root channel'),
        ('stream', dict(encoder='amf-lowlatency', capture='gdigrab'))])


@pytest.mark.skip(reason="n3_stream_mode is lane/187-n3-whole\u2019s n3_transport chain in 1.8.7; this pins the superseded n3_video0 launcher path")
def test_the_usual_start_calls_the_stream_as_before(start):
    assert start(('d3d11-nvenc', 'ddagrab'))[1][-1] == ('stream', dict(encoder='d3d11-nvenc'))
