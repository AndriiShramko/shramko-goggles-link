"""The Windows copy chains convert the grabbed RGB with BT.709 and tag the stream with it (issue #199).

Goggles 3 convert every stream with BT.709, whatever its tag says. swscale's default for RGB is BT.601, and the
goggles showed such pictures with green at 0.845 times and red at 1.086 times (red above 235 clipped).

Part 1 needs nothing: which commands carry the matrix and the tags, and which do not.
Part 2 runs ffmpeg and is skipped without one: the chain's own filter text converts pure colours, and the bytes of
the picture are the BT.709 numbers (pure green: Y 173, Cb 42, Cr 26).
"""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'eyepiece-pc'))
import eyepiece_pc as ep_pc  # noqa: E402

MATRIX = ':out_color_matrix=bt709:out_range=limited'
TAGS = ['-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709']
FIT = ('scale=1920:1080:force_original_aspect_ratio=decrease:flags=bicubic' + MATRIX +
       ',pad=1920:1080:(ow-iw)/2:(oh-ih)/2,format=nv12,setparams=color_primaries=bt709:color_trc=bt709')
OLD_FIT = FIT.replace(MATRIX, '').replace(',setparams=color_primaries=bt709:color_trc=bt709', '')


def _cmd(**kw):
    args = dict(encoder='h264_nvenc', capture='ddagrab')
    args.update(kw)
    return ep_pc.encoder_command('ffmpeg', 'desktop', 100, 40, 0, 1, **args)


def _has(cmd, part):
    return any(cmd[i:i + len(part)] == part for i in range(len(cmd)))


# ---- part 1: the commands -------------------------------------------------------------------------------------

def test_the_names_are_what_ffmpeg_takes():
    assert ep_pc.SWS_BT709 == MATRIX and ep_pc.BT709_TAGS == TAGS


@pytest.mark.parametrize('encoder', ['h264_nvenc', 'h264_amf', 'h264_qsv', 'libx264'])
def test_the_ddagrab_copy_chain_converts_with_bt709_and_says_so(encoder):
    cmd = _cmd(encoder=encoder)
    graph = cmd[cmd.index('-filter_complex') + 1]
    assert graph.endswith(',hwdownload,format=bgra,' + FIT + '[v]'), graph
    assert _has(cmd, TAGS) and cmd.count('-colorspace') == 1
    # after the encoder's own arguments, before -flush_packets (and before -low_power, when QSV has it)
    assert cmd.index('-colorspace') > cmd.index('-c:v')
    assert cmd.index('-colorspace') + len(TAGS) <= cmd.index('-flush_packets')


def test_the_tags_come_before_qsv_low_power():
    cmd = _cmd(encoder='h264_qsv', qsv_low_power=True)
    assert cmd.index('-colorspace') + len(TAGS) == cmd.index('-low_power')


def test_zoom_keeps_the_matrix():
    graph = _cmd(zoom=2.0)[_cmd(zoom=2.0).index('-filter_complex') + 1]
    assert graph.endswith(',hwdownload,format=bgra,crop=iw/2:ih/2,' + FIT + '[v]'), graph


def test_gdigrab_converts_with_bt709_and_says_so():
    cmd = _cmd(capture='gdigrab', encoder='libx264')
    assert cmd[cmd.index('-vf') + 1] == FIT
    assert _has(cmd, TAGS)


@pytest.mark.parametrize('kw', [
    dict(gpu_path=True, native=True),                       # the D3D11 frame goes to NVENC as it is
    dict(gpu_path=True),                                    # scale_d3d11 on the screen's GPU
    dict(gpu_path=True, encoder='h264_qsv'),                # vpp_qsv
    dict(owner_scale='nvidia', encoder='libx264'),          # the owner scales, nv12 is downloaded
    dict(capture='x11grab', encoder='libx264'),             # Linux: not changed here
    dict(capture='avfoundation', encoder='h264_videotoolbox'),   # macOS hands over nv12: the OS converted
    dict(source='test'),
], ids=['no-resize', 'scale_d3d11', 'vpp_qsv', 'owner-scale', 'x11grab', 'avfoundation', 'test-source'])
def test_every_other_chain_is_as_it_was(kw):
    kw = dict(kw)
    source = kw.pop('source', 'desktop')
    args = dict(encoder='h264_nvenc', capture='ddagrab')
    args.update(kw)
    cmd = ep_pc.encoder_command('ffmpeg', source, 100, 40, 0, 1, **args)
    text = ' '.join(cmd)
    assert 'out_color_matrix' not in text and 'out_range' not in text and 'setparams' not in text, cmd
    assert not set(TAGS[::2]) & set(cmd), cmd


# ---- part 2: the picture --------------------------------------------------------------------------------------

def _ffmpeg():
    try:
        return ep_pc.find_ffmpeg()
    except SystemExit:
        pytest.skip('ffmpeg not found (no SHRAMKO_FFMPEG, not on PATH)')


def _nv12_of(ffmpeg, rgb, fit):
    """(Y, Cb, Cr) of a 1920x1080 picture of one colour, converted from BGRA by the chain's filter text."""
    src = 'color=c=0x%02X%02X%02X:s=320x180:r=1,format=bgra' % rgb
    r = subprocess.run([ffmpeg, '-hide_banner', '-nostdin', '-loglevel', 'error', '-f', 'lavfi', '-i', src,
                        '-vf', fit, '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'nv12', '-'],
                       capture_output=True, timeout=60)
    assert r.returncode == 0, r.stderr[-400:]
    out = r.stdout
    assert len(out) == 1920 * 1080 * 3 // 2, len(out)
    mid = 540 * 1920 + 960                                  # away from any edge
    uv = 1920 * 1080 + 270 * 1920 + 960
    return out[mid], out[uv], out[uv + 1]


def _bt709(rgb):
    r, g, b = (v / 255.0 for v in rgb)
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return (round(16 + 219 * y), round(128 + 224 * (b - y) / 1.8556), round(128 + 224 * (r - y) / 1.5748))


COLOURS = {'green': (0, 255, 0), 'red': (255, 0, 0), 'blue': (0, 0, 255), 'white': (255, 255, 255),
           'black': (0, 0, 0), 'grey': (128, 128, 128), 'orange': (255, 128, 0)}


def test_the_bt709_numbers_of_this_file_are_the_known_ones():
    assert _bt709(COLOURS['green']) == (173, 42, 26)
    assert _bt709(COLOURS['red']) == (63, 102, 240)
    assert _bt709(COLOURS['white']) == (235, 128, 128) and _bt709(COLOURS['black']) == (16, 128, 128)


@pytest.mark.parametrize('name', sorted(COLOURS))
def test_the_chain_gives_bt709_pictures(name):
    ffmpeg = _ffmpeg()
    cmd = _cmd()
    graph = cmd[cmd.index('-filter_complex') + 1]
    fit = graph[graph.index('format=bgra,') + len('format=bgra,'):-len('[v]')]
    assert fit == FIT
    got = _nv12_of(ffmpeg, COLOURS[name], fit)
    want = _bt709(COLOURS[name])
    assert all(abs(a - b) <= 1 for a, b in zip(got, want)), (name, got, want)


def test_without_the_option_swscale_gives_bt601():
    """The control: the same filter text as before this change puts pure green at the BT.601 numbers, which
    the goggles show too dark. If a later swscale changes its default, this says so."""
    got = _nv12_of(_ffmpeg(), COLOURS['green'], OLD_FIT)
    assert all(abs(a - b) <= 1 for a, b in zip(got, (145, 54, 34))), got
    assert abs(got[0] - 173) > 20
