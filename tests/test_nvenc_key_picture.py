"""h264_nvenc with a one-picture VBV: a key picture may take more bytes than an ordinary picture (-ldkfs).

Without it NVENC's ultra-low-latency tuning gives a key picture the bytes of one ordinary picture and every key
picture looks coarser than the pictures before it on a still screen (a twitch in the goggles once per key picture).
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'eyepiece-pc'))
import eyepiece_pc as ep  # noqa: E402


def _value(args, name):
    return args[args.index(name) + 1]


@pytest.mark.parametrize('fps, mbit, scale', [
    (50, 30, 6),        # 75 KB a picture -> 450 KB
    (50, 22.5, 8),      # after the bitrate step x0.75
    (100, 30, 6),       # 37.5 KB a picture -> 225 KB: half the period, half the budget
    (100, 22.5, 8),
    (50, 50, 4),
])
def test_scale_follows_the_budget(fps, mbit, scale):
    assert ep.nvenc_key_scale(fps, int(mbit * 1_000_000)) == scale


def test_scale_is_never_above_what_the_driver_takes_nor_below_one():
    assert ep.nvenc_key_scale(50, 5_000_000) == ep.NVENC_KEY_SCALE_MAX == 15
    assert ep.nvenc_key_scale(50, 400_000_000) == 1


def test_key_picture_budget_is_half_at_twice_the_rate():
    at50 = ep.nvenc_key_scale(50, 30_000_000) * 30_000_000 / 8 / 50
    at100 = ep.nvenc_key_scale(100, 30_000_000) * 30_000_000 / 8 / 100
    assert at50 == ep.KEY_PICTURE_BYTES_AT_50
    assert at100 == ep.KEY_PICTURE_BYTES_AT_50 / 2


def test_one_picture_vbv_gets_the_scale():
    args = ep._encoder_args('h264_nvenc', 50, 30, 1, preset='p1 ull', vbv_frames=1)
    assert _value(args, '-ldkfs') == '6'
    assert _value(args, '-bufsize') == '600000'            # still one picture: only the key picture may be larger
    assert _value(args, '-rc') == 'cbr'                    # the scale works with CBR


@pytest.mark.parametrize('vbv_frames', [0, 2, 4])
def test_a_larger_vbv_keeps_the_arguments_it_had(vbv_frames):
    args = ep._encoder_args('h264_nvenc', 50, 50, 1, preset='p4', vbv_frames=vbv_frames)
    assert '-ldkfs' not in args


@pytest.mark.parametrize('encoder', [e for e in ep.ALL_ENCODERS if e != 'h264_nvenc'])
def test_other_encoders_are_unchanged(encoder):
    assert '-ldkfs' not in ep._encoder_args(encoder, 50, 30, 1, vbv_frames=1)


def test_the_desktop_command_of_the_latency_plan_carries_it():
    cmd = ep.encoder_command('ffmpeg', 'desktop', 100, 30, 0, 1, encoder='h264_nvenc', capture='ddagrab',
                             encoder_preset='p1 ull', vbv_frames=1)
    assert _value(cmd, '-ldkfs') == '6'
    assert cmd.index('-ldkfs') > cmd.index('-c:v')         # an encoder option, after the encoder's name
