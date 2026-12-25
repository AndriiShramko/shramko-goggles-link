"""Goggles 3's colour offset (#199) in the ffmpeg copy chains (eyepiece-pc/eyepiece_pc.py, sws_chroma_shift).

Goggles 3 draw the colour of a 4:2:0 picture 2.25 px left of and 0.5 px above its brightness. The native helper
takes each colour sample from where it will be drawn (--chroma-shift, #200); the copy chains, where swscale
converts the grabbed RGB, now do the same. A blind A/B on the owner's Goggles 3 (firmware 01.00.1400, 2026-12-15,
the same test picture, the order drawn before): without the shift a light stripe on the right edge of a green field
on black, with it "looks good".

The last tests run the real ffmpeg (on PATH) on ramps and measure where each colour sample was taken from.
"""
import shutil
import subprocess
from pathlib import Path

import pytest

import eyepiece_pc as e
import native_sender as native

ROOT = Path(__file__).resolve().parent.parent
FFMPEG = shutil.which('ffmpeg')
GOGGLES3 = '%g,%g' % native.GOGGLES3_CHROMA_SHIFT


def _graph(cmd):
    for flag in ('-filter_complex', '-vf'):
        if flag in cmd:
            return cmd[cmd.index(flag) + 1]
    raise AssertionError(cmd)


# ---------------------------------------------------------------- the options
def test_no_shift_no_options():
    assert e.sws_chroma_shift('') == ('', '')


@pytest.mark.parametrize('shift, sws, post', [
    ('2.25,0.5', ':out_h_chr_pos=-64:out_v_chr_pos=0', ',chromashift=cbh=1:cbv=0:crh=1:crv=0:edge=smear,format=nv12'),
    ('1,0.5', ':out_h_chr_pos=-256:out_v_chr_pos=0', ''),          # within swscale's own range: no chromashift
    ('0.5,0', ':out_h_chr_pos=-128:out_v_chr_pos=128', ''),
    ('-1.5,2.5', ':out_h_chr_pos=-128:out_v_chr_pos=0', ',chromashift=cbh=-1:cbv=1:crh=-1:crv=1:edge=smear,'
                                                            'format=nv12'),
])
def test_the_options_of_a_shift(shift, sws, post):
    assert e.sws_chroma_shift(shift) == (sws, post)


@pytest.mark.parametrize('x', [-8.0, -5.3, -2.25, -0.1, 0.0, 0.7, 2.25, 4.75, 8.0])
@pytest.mark.parametrize('y', [-8.0, -1.0, 0.0, 0.5, 2.5, 8.0])
def test_swscale_gets_only_positions_it_takes(x, y):
    sws, post = e.sws_chroma_shift('%g,%g' % (x, y))
    h, v = (int(part.split('=')[1]) for part in sws.strip(':').split(':'))
    assert -512 <= h <= 512 and -512 <= v <= 512          # -513 is swscale's "not set"
    steps = {}
    if post:
        for part in post.split(',')[1].split('=', 1)[1].split(':'):
            name, _, value = part.partition('=')
            steps[name] = value
    # what the two give together is the shift asked for: swscale in 1/256 px, chromashift in 2 px steps
    assert h / 256.0 - 2 * int(steps.get('cbh', 0)) == pytest.approx(-x, abs=1 / 256)
    assert (v - 128) / 256.0 - 2 * int(steps.get('cbv', 0)) == pytest.approx(-y, abs=1 / 256)


# ---------------------------------------------------------------- the chains
def _cmd(capture, **kw):
    return e.encoder_command('ffmpeg', 'desktop', 60, 30, 0, 1, encoder='h264_nvenc', capture=capture, **kw)


@pytest.mark.parametrize('capture', ['gdigrab', 'ddagrab'])
def test_the_copy_chains_take_the_shift(capture):
    plain = _graph(_cmd(capture))
    shifted = _graph(_cmd(capture, chroma_shift=GOGGLES3))
    sws, post = e.sws_chroma_shift(GOGGLES3)
    assert sws not in plain and 'chromashift' not in plain
    assert e.SWS_BT709 + sws in shifted
    assert 'format=nv12' + post + e.FRAME_BT709 in shifted
    # nothing else changes
    assert shifted.replace(sws, '').replace(post, '') == plain


def test_the_gpu_chains_stay_as_they_are():
    # no CPU conversion there: the GPU or the encoder makes the 4:2:0 picture, and nothing here can move its colour
    for kw in (dict(gpu_path=True, native=True), dict(gpu_path=True), dict(owner_scale='nvidia')):
        assert _cmd('ddagrab', chroma_shift=GOGGLES3, **kw) == _cmd('ddagrab', **kw), kw


def test_the_session_passes_the_shift_of_its_goggles():
    src = (ROOT / 'eyepiece-pc' / 'eyepiece_pc.py').read_text(encoding='utf-8')
    assert "ffmpeg, native_sender.chroma_shift(getattr(args, 'goggles_model', None) or ''), args.on_stats)" in src
    assert "shift = '' if gpu_path or is_native else runnable_chroma_shift(" in src
    assert 'native_opts=native_opts(), chroma_shift=shift)' in src
    launcher = (ROOT / 'shramko_goggles_link.py').read_text(encoding='utf-8')
    at = launcher.index('    args = eyepiece_pc.parse_args(stream_args)\n')
    assert launcher[at:at + 200].count("args.goggles_model = 'goggles3'") == 1
    # only Goggles 3 has numbers; the N3 stream (which starts the sender without the launcher's model) gets none
    assert native.chroma_shift('goggles3', {}) == GOGGLES3
    assert native.chroma_shift('', {}) == ''
    assert native.chroma_shift('', {native.CHROMA_SHIFT_ENV: 'off'}) == ''
    assert native.chroma_shift('goggles3', {native.CHROMA_SHIFT_ENV: 'off'}) == ''     # the tester's switch


# ---------------------------------------------------------------- an ffmpeg that cannot do it
class _Ran:
    def __init__(self, returncode, stderr=b''):
        self.returncode, self.stderr, self.stdout = returncode, stderr, b''


@pytest.fixture
def asked(monkeypatch):
    """subprocess.run of the sender, recorded; the answer is set by the test. No answer is kept between tests."""
    calls = []
    monkeypatch.setattr(e, '_CHROMA_SHIFT_WHY_NOT', {})

    def answer(result):
        def run(cmd, **kw):
            calls.append(cmd)
            if isinstance(result, Exception):
                raise result
            return result
        monkeypatch.setattr(e.subprocess, 'run', run)
        return calls
    return answer


def test_an_ffmpeg_that_runs_the_filters_is_asked_once(asked):
    calls, said = asked(_Ran(0)), []
    assert [e.runnable_chroma_shift('ff', GOGGLES3, said.append) for _ in range(3)] == [GOGGLES3] * 3
    assert len(calls) == 1 and said == []
    sws, post = e.sws_chroma_shift(GOGGLES3)
    assert sws in _graph(calls[0]) and post in _graph(calls[0])
    assert e.runnable_chroma_shift('ff', '', said.append) == '' and len(calls) == 1      # nothing to move: not asked


@pytest.mark.parametrize('result, why', [
    (_Ran(1, b"[AVFilterGraph @ 0] No such filter: 'chromashift'\n"), "No such filter: 'chromashift'"),
    (_Ran(1), 'exit code 1'),
    (subprocess.TimeoutExpired('ff', 15), 'TimeoutExpired'),
    (FileNotFoundError('ff'), 'FileNotFoundError'),
], ids=['no filter', 'silent', 'hangs', 'missing'])
def test_an_ffmpeg_that_cannot_sends_the_picture_as_before(asked, result, why):
    calls, said = asked(result), []
    assert [e.runnable_chroma_shift('old', GOGGLES3, said.append) for _ in range(3)] == [''] * 3
    assert len(calls) == 1 and len(said) == 1 and why in said[0], said
    assert _cmd('gdigrab', chroma_shift='') == _cmd('gdigrab')


# ---------------------------------------------------------------- measured with the real ffmpeg
W = H = 64


def _ramp(axis):
    px = bytearray()
    for yy in range(H):
        for xx in range(W):
            value = 4 * (xx if axis == 'x' else yy)
            px += bytes([0, 0, value, 255]) if axis == 'x' else bytes([value, 0, 0, 255])   # BGRA: red / blue
    return bytes(px)


def _colour(axis, sws, post):
    vf = 'scale=%d:%d:flags=bicubic%s%s,format=nv12%s' % (W, H, e.SWS_BT709, sws, post)
    r = subprocess.run([FFMPEG, '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'bgra', '-s', '%dx%d' % (W, H), '-i', '-',
                        '-vf', vf, '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'nv12', '-'],
                       input=_ramp(axis), capture_output=True, timeout=60)
    assert r.returncode == 0, r.stderr.decode('utf-8', 'replace')[-300:]
    uv = r.stdout[W * H:]
    if axis == 'x':      # Cr along a colour row, the mean of all rows
        return [sum(uv[row * W + 2 * c + 1] for row in range(H // 2)) / (H // 2) for c in range(W // 2)]
    return [sum(uv[row * W + 2 * c] for c in range(W // 2)) / (W // 2) for row in range(H // 2)]   # Cb down a column


def _sampled_at(shift):
    """(x, y) in luma px where the colour samples of the shifted conversion come from, relative to H.264's place."""
    sws, post = e.sws_chroma_shift(shift)
    out = []
    for axis, part in (('x', 0), ('y', 1)):
        ref = _colour(axis, ':out_h_chr_pos=0:out_v_chr_pos=128', '')
        got = _colour(axis, sws, post)
        n = len(ref)
        inner = range(n // 4, 3 * n // 4)                  # away from the edges the shift smears
        per_px = (ref[3 * n // 4] - ref[n // 4]) / (n // 2) / 2.0
        out.append(sum(got[i] - ref[i] for i in inner) / len(inner) / per_px)
    return tuple(out)


@pytest.mark.skipif(not FFMPEG, reason='needs ffmpeg on PATH')
@pytest.mark.parametrize('shift', [GOGGLES3, '1,0.5', '-1.5,2.5', '4.75,-1'])
def test_ffmpeg_takes_each_colour_sample_from_where_the_display_draws_it(shift):
    x, y = (float(v) for v in shift.split(','))
    got_x, got_y = _sampled_at(shift)
    assert got_x == pytest.approx(-x, abs=0.15) and got_y == pytest.approx(-y, abs=0.15), (got_x, got_y)


@pytest.mark.skipif(not FFMPEG, reason='needs ffmpeg on PATH')
def test_the_check_passes_on_the_real_ffmpeg_and_catches_a_bad_option(monkeypatch):
    said = []
    monkeypatch.setattr(e, '_CHROMA_SHIFT_WHY_NOT', {})
    assert e.runnable_chroma_shift(FFMPEG, GOGGLES3, said.append) == GOGGLES3 and said == []
    monkeypatch.setattr(e, '_CHROMA_SHIFT_WHY_NOT', {})
    monkeypatch.setattr(e, 'sws_chroma_shift', lambda shift: (':no_such_option=1', ''))
    assert e.runnable_chroma_shift(FFMPEG, GOGGLES3, said.append) == '' and len(said) == 1


@pytest.mark.skipif(not FFMPEG, reason='needs ffmpeg on PATH')
def test_the_copy_chain_graph_runs_in_ffmpeg(tmp_path):
    # the chain as encoder_command writes it after the grabber, on a 1920x1080 test picture, into nv12
    graph = _graph(_cmd('gdigrab', chroma_shift=GOGGLES3))
    r = subprocess.run([FFMPEG, '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=1920x1080:rate=30',
                        '-frames:v', '3', '-vf', 'format=bgra,' + graph, '-f', 'null', '-'],
                       capture_output=True, timeout=60)
    assert r.returncode == 0, r.stderr.decode('utf-8', 'replace')[-300:]
