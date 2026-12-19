"""181-n3-onebutton (lead 18.12): under /data/local/tmp a model (N3 / Goggles 2) may write exactly the analog
package's own N3 folder `odji/`, nothing else there. Each refusal is checked next to the allowed odji path, so every
test fails on the old rule (odji refused) and on a rule that is too wide (the neighbour allowed)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import shramko_goggles_link  # noqa: E402,F401 - puts orchestrator/ on the path
from gui import analog_channel as ch  # noqa: E402

TMP = ch.GGL_TMP
ODJI = TMP + '/odji'
N3 = 'e3t_zv300'


def allowed(path):
    return ch.model_write_allowed(path, N3)


def test_the_analog_packages_own_n3_folder_is_allowed():
    for p in (ODJI + '/', ODJI + '/s2_sdr_daemon', ODJI + '/mods/', ODJI + '/mods/n3.so', ODJI + '/menu-inject-on'):
        assert allowed(p), p
    assert ch.model_writes_ok([ODJI + '/s2_sdr_daemon', ODJI + '/mods/n3.so'], N3)


def test_our_receiver_folder_stays_refused():
    assert allowed(ODJI + '/x')
    for p in (TMP + '/shramko-n3', TMP + '/shramko-n3/', TMP + '/shramko-n3/n3_video0_rx'):
        assert not allowed(p), p


@pytest.mark.parametrize('escape', [
    ODJI + '/../shramko-n3/n3_video0_rx', ODJI + '/../../../system/bin/sh', ODJI + '/./x', ODJI + '//x',
    TMP + '/./odji/x', TMP + '//odji/x', ODJI + '\\..\\shramko-n3', ODJI + '/mods/../../eyepiece_bridge',
])
def test_dot_dot_and_symlink_style_escapes_out_of_odji_are_refused(escape):
    assert allowed(ODJI + '/x')
    assert not allowed(escape), escape


@pytest.mark.parametrize('neighbour', [TMP + '/odji2/x', TMP + '/odji2/', TMP + '/odjix', TMP + '/ODJI/x',
                                       TMP + '/odji.bak/x', TMP + '/x/odji/y'])
def test_a_sibling_or_lookalike_of_odji_is_refused(neighbour):
    assert allowed(ODJI + '/x')
    assert not allowed(neighbour), neighbour


def test_the_rest_of_tmp_and_the_folders_holding_odji_stay_refused():
    assert allowed(ODJI + '/x')
    for p in (TMP, TMP + '/', TMP + '/eyepiece_bridge', TMP + '/natartos_tg_paused', '/data/local', '/data/local/'):
        assert not allowed(p), p
