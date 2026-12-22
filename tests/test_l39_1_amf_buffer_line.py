"""L39-1 (laptop task, lane 182-b006): the AMF/VideoToolbox buffer line names its real source.

`plan_encoder_numbers` gives a VBV_LEGACY_ENCODERS encoder the preset's pictures (M2 of review 34) though the user
chose none, so the run log said "(1 pictures chosen in the settings)" on every AMD PC (docs/wip/182-b006.md, Task 3).
The sender now passes the plan's `vbv_frames_set` as `chosen`; the buffer itself is unchanged.
"""
import inspect
from types import SimpleNamespace

import pytest

import eyepiece_pc
from eyepiece_pc import encoder_buffer_line, plan_encoder_numbers, vbv_size


@pytest.mark.parametrize('enc', ['h264_amf', 'h264_videotoolbox'])
@pytest.mark.parametrize('frames', [1, 2])
def test_legacy_preset_pictures_are_not_called_a_user_choice(enc, frames):
    plan = SimpleNamespace(encoder_preset={}, vbv_frames=frames, vbv_frames_set=False)   # a preset's pictures
    _, vf = plan_encoder_numbers(plan, enc)
    line = encoder_buffer_line(50, 100, enc, vf, 0, 0, chosen=plan.vbv_frames_set is True)
    assert 'chosen in the settings' not in line
    assert '(%d pictures, 1.6.3)' % frames in line
    assert vbv_size(50, 100, vf, 0, enc)[0] == 50_000_000 * frames // 100          # the buffer is unchanged


@pytest.mark.parametrize('enc', ['h264_amf', 'h264_nvenc', 'h264_qsv', 'libx264'])
def test_a_real_user_choice_still_says_so(enc):
    plan = SimpleNamespace(encoder_preset={}, vbv_frames=3, vbv_frames_set=True)
    _, vf = plan_encoder_numbers(plan, enc)
    assert '(3 pictures chosen in the settings)' in encoder_buffer_line(30, 100, enc, vf, 0, 0, chosen=True)


def test_measured_encoders_unchanged_without_the_flag():
    assert encoder_buffer_line(50, 100, 'h264_qsv') == encoder_buffer_line(50, 100, 'h264_qsv', chosen=False)
    assert '(default, cut to' in encoder_buffer_line(50, 100, 'h264_qsv', chosen=False)


def test_the_sender_passes_the_plans_flag():
    src = inspect.getsource(eyepiece_pc)
    call = src[src.index('said = None if is_native else encoder_buffer_line('):]
    call = call[:call.index('\n        if said')]
    assert "chosen=getattr(getattr(args, 'plan', None), 'vbv_frames_set', False) is True" in call
