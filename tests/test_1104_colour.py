"""B-142 (#199): right colours on the no-resize NVENC chain without a copy (lane 1104-colour).

NVIDIA's driver converts RGB with the matrix the stream names; FFmpeg always names BT.601 for RGB. packaging/
ffmpeg_bt709.py makes a copy of the pinned FFmpeg that names BT.709, tools/colour-tests/round_trip.py proves the colours.

The parts with real FFmpeg and NVENC run only where SHRAMKO_BT709_FFMPEG names the changed copy (a PC with an NVIDIA card).
"""
import hashlib
import importlib.util
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'eyepiece-pc'))
sys.path.insert(0, str(ROOT / 'packaging'))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bt709 = _load('ffmpeg_bt709_under_test', ROOT / 'packaging' / 'ffmpeg_bt709.py')
rt = _load('round_trip_under_test', ROOT / 'tools' / 'colour-tests' / 'round_trip.py')
import ffmpeg_pin  # noqa: E402

BODY = b'MZ' + bytes(range(256)) * 4 + bt709.OLD + bytes(reversed(range(256))) * 4
AT = BODY.index(bt709.OLD)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _planes(matrix):
    """The chart as a yuv420p picture converted with `matrix`: what NVENC hands to the goggles."""
    y, cb, cr = [], [], []

    def rows(colours, n):                              # `colours`: one per pixel pair of a row
        yuv = [[min(255, max(0, round(v))) for v in rt.to_yuv(c, matrix)] for c in colours]
        y.append(b''.join(bytes((v[0], v[0])) for v in yuv) * n)
        cb.append(bytes(v[1] for v in yuv) * (n // 2))
        cr.append(bytes(v[2] for v in yuv) * (n // 2))
    patches = list(rt.PATCHES.values())
    for r in range(rt.ROWS):
        rows([c for c in patches[r * 8:r * 8 + 8] for _ in range(rt.PW // 2)], rt.PH)
    if rt.RH % 2:                                      # 135 rows a ramp: two ramps share a colour row, so build by hand
        for i, on in enumerate(rt.RAMPS.values()):
            rows([tuple(rt.level(x) * c for c in on) for x in range(0, rt.W, 2)], rt.RH + (1 if i % 2 == 0 else -1))
    return b''.join(y) + b''.join(cb) + b''.join(cr)


# ---- the changed copy of the pinned FFmpeg ----------------------------------------------------------------------------

def test_the_copy_differs_in_one_byte_and_that_byte_is_the_matrix():
    out = bt709.changed(BODY, AT)
    assert len(out) == len(BODY)
    assert [(i, BODY[i], out[i]) for i in range(len(BODY)) if BODY[i] != out[i]] == [(AT + 6, 5, 1)]


@pytest.mark.parametrize('data, at', [
    (BODY, AT + 1),                                    # another place
    (BODY.replace(bt709.OLD, bt709.NEW), AT),          # changed already
    (BODY + bt709.OLD, AT),                            # twice: which one it is, is not known
], ids=['elsewhere', 'changed-already', 'twice'])
def test_a_file_without_that_constant_there_is_refused(data, at):
    with pytest.raises(SystemExit, match='nothing was written'):
        bt709.changed(data, at)


def test_only_the_pinned_file_is_taken_and_only_the_known_result_is_written(tmp_path):
    src, dst = tmp_path / 'ffmpeg.exe', tmp_path / 'out.exe'
    src.write_bytes(BODY)
    good = _sha(bt709.changed(BODY, AT))
    with pytest.raises(SystemExit, match='not the pinned build'):
        bt709.make(str(src), str(dst))
    with pytest.raises(SystemExit, match='nothing was written'):
        bt709.make(str(src), str(dst), pinned=_sha(BODY), result='0' * 64, offset=AT)
    assert not dst.exists()
    assert bt709.make(str(src), str(dst), pinned=_sha(BODY), result=good, offset=AT) == good
    assert _sha(dst.read_bytes()) == good and _sha(src.read_bytes()) == _sha(BODY)
    with pytest.raises(FileExistsError):
        bt709.make(str(src), str(dst), pinned=_sha(BODY), result=good, offset=AT)


def test_it_starts_from_the_build_the_installer_ships_and_the_installer_still_ships_that_one():
    assert bt709.PINNED_SHA256 == ffmpeg_pin.expected_sha256()


# ---- the round trip ---------------------------------------------------------------------------------------------------

def test_the_judge_passes_bt709_and_sees_bt601_as_the_goggles_show_it():
    right, wrong = rt.judge(_planes(rt.BT709)), rt.judge(_planes(rt.BT601))
    assert max(right['patches'].values()) <= 2 and max(m for m, _ in right['ramps'].values()) <= 3
    assert wrong['patches']['green'] > 35 and wrong['patches']['red'] > 20      # green too dark, red with green in it
    assert all(wrong['patches'][k] <= 1 for k in ('black', 'white', 'grey 64', 'grey 128', 'grey 192'))


def test_the_round_trip_runs_the_programs_own_chain_with_the_picture_in_place_of_the_screen():
    import eyepiece_pc
    real = eyepiece_pc.encoder_command('ff', 'desktop', 60, 40, 0, 1, frames=20, encoder='h264_nvenc', capture='ddagrab',
                                       out='o', gpu_path=True, native=True)
    cmd = rt.command('ff', 'native', 'p.bgra', 'o')
    assert cmd[cmd.index('-filter_complex') + 1] == '[0:v]format=bgra,hwupload,null[v]'
    assert cmd[cmd.index('-map'):] == real[real.index('-map'):]
    copy = rt.command('ff', 'copy', 'p.bgra', 'o')
    assert ',hwdownload,format=bgra,scale=1920:1080:' in copy[copy.index('-filter_complex') + 1]


@pytest.mark.skipif(not os.environ.get('SHRAMKO_BT709_FFMPEG'), reason='SHRAMKO_BT709_FFMPEG does not name the changed copy')
def test_with_the_changed_copy_the_no_copy_chain_has_the_right_colours(tmp_path):
    row = rt.run(os.environ['SHRAMKO_BT709_FFMPEG'], 'native', str(tmp_path))
    assert row.get('patch max', 999) <= 3 and row['matrix named'] == 1, row
