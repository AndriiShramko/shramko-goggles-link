"""B-020 (1.8.4): the N3 refusal of a normal start names the N3 beta of this release and how to turn it on.

1.8.3 still printed only the 1.4.0 text ("This version works with DJI Goggles 3 (zv902) only.") for an N3, though the
same release has the N3 picture behind --experimental-n3-stream and the window's experimental N3 picture card. The
refusal stays (nothing is sent to an N3 on a normal start); one line follows it, in the words of the flag help.
"""
import pytest

import device_profiles
import shramko_goggles_link as sl


def test_the_line_uses_the_flag_help_words():
    help_text = ' '.join(sl.usage().split())              # the --help text, its wrapping undone
    line = ' '.join(sl.N3_BETA_LINE.split())
    assert sl.N3_STREAM_FLAG in line and '--n3-firmware=NUMBER' in line and '01.00.0900 / 01.00.0400' in line
    assert 'put the PC screen on the goggles over the stock USB link' in line
    assert 'put the PC screen on the goggles over the stock USB link' in help_text
    assert '--n3-firmware=NUMBER' in help_text and '01.00.0900 / 01.00.0400' in help_text
    assert sl.N3_CODE == device_profiles.lookup('zv300').code


def test_both_n3_refusals_keep_the_refusal_and_add_the_line():
    pnp = sl.not_goggles3_text('GogglesN3-FAKE01', 'zv300')
    assert pnp.startswith('DJI Goggles N3 found on USB. It is not a DJI Goggles 3, so this program leaves it as it is.')
    assert device_profiles.SUPPORTED_TEXT in pnp and pnp.endswith(sl.N3_BETA_LINE)
    with pytest.raises(sl.Fatal) as e:
        sl.refuse_service_mode({'refused': True, 'device_id': 'e3t_zv300'})
    assert 'It has a start of its own (below)' in str(e.value) and 'not supported' not in str(e.value) and str(e.value).endswith(sl.N3_BETA_LINE)


@pytest.mark.parametrize('code', ['zv900', 'zv901', 'zv902', None, 'wm170'])
def test_no_other_model_gets_the_n3_line(code):
    assert 'N3 beta' not in sl.not_goggles3_text('SomeDevice-1', code)
