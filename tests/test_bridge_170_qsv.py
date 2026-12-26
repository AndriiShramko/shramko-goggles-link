"""Train 1.7.0 I8, message part (A-20261205-0014, A-20261209-0020): goggles that answered the identity request as
DJI Goggles 2 (ZV900) or Integra (ZV901), on a PC whose only video card is Intel, hear which goggles and which card,
and no longer the hint that "the Goggles 3 path also works with Intel" (they are not Goggles 3). The hint stays when
the goggles did not answer. The Intel encoder (QSV) on this path is NOT in 1.7.0: it needs live runs on a ZV900 and
a ZV901 with an Intel-only PC; nothing here changes what is sent to the goggles.

Fakes only (tests/test_bridge_identity_first.py's Rig: simulated goggles on the DUML level, fake engine, fake cards).
No USB device, no PnP query, no ffmpeg, no goggles.
"""
import pytest
from test_bridge_identity_first import INTEL, ONE, Rig, bridge

NONE = dict(nvenc=False, amf=False)
LEFT_OVER = dict(nvenc=True, amf=False)          # an NVIDIA driver left after the card was changed
G3_HINT = 'the Goggles 3 path also works with Intel'


@pytest.fixture
def rig(monkeypatch, tmp_path):
    pc = {'adapters': [{'index': 0, 'name': 'Intel Arc B580', 'vendor': 'intel', 'vendor_id': 0x8086,
                        'driver': '32.0.101.6979', 'software': False}]}
    real_line = getattr(bridge, 'video_cards_line', None)   # getattr: the negative control runs on the old code
    if real_line is not None:                     # the cards of the PC that runs the tests never reach the log
        monkeypatch.setattr(bridge, 'video_cards_line', lambda: real_line(lambda: pc))
    return Rig(monkeypatch, tmp_path)


@pytest.mark.parametrize('real', [False, True], ids=['simulated', 'as the launcher calls it'])
@pytest.mark.parametrize('identity, name', [('E3T ZV900 AC SIM', 'DJI Goggles 2 (ZV900)'),
                                            ('E3T ZV901 AC SIM', 'DJI Goggles Integra (ZV901)')])
def test_identified_goggles_on_an_intel_only_pc_hear_the_model_and_the_card(rig, identity, name, real):
    rig.cards, rig.dlls, rig.tests_pass = INTEL, NONE, False       # lane 186: the processor failed too
    with pytest.raises(bridge.BridgeError) as e:
        rig.run(identity, real=real)
    text = str(e.value)
    assert name in text and 'Intel Arc B580' in text and 'no NVIDIA or AMD video card' in text, text
    assert G3_HINT not in text and 'Goggles 3' not in text
    assert text.endswith(bridge.ONLY_IDENTITY_SENT)
    assert rig.goggles.got == ONE and rig.order == ['open', 'encoder test']    # the identity request only


def test_a_failed_encoder_test_with_a_left_over_nvidia_driver_names_the_model_too(rig):
    rig.cards, rig.dlls, rig.tests_pass = INTEL, LEFT_OVER, False
    with pytest.raises(bridge.BridgeError) as e:
        rig.run('E3T ZV901 AC SIM')
    assert 'DJI Goggles Integra (ZV901)' in str(e.value) and G3_HINT not in str(e.value), str(e.value)
    assert rig.order == ['open', 'encoder test'] and rig.goggles.got == ONE


def test_goggles_that_did_not_answer_keep_the_goggles_3_hint():
    cards = [('Intel Arc B580', 'intel')]
    text = bridge.card_problem(cards, NONE)
    assert G3_HINT in text and 'answered as' not in text
    assert bridge.card_problem(cards, NONE, model=None) == text
    assert bridge.card_problem(cards, NONE, model='ZV902') == text                # not a model of this path


def test_the_run_log_names_the_cards_with_their_drivers(rig):
    rig.cards, rig.dlls, rig.tests_pass = INTEL, NONE, False       # lane 186: the processor failed too
    with pytest.raises(bridge.BridgeError):
        rig.run('E3T ZV901 AC SIM')
    assert 'bridge path: video cards: Intel Arc B580 (driver 32.0.101.6979)' in rig.logged, rig.logged
    assert rig.said == []                                              # the run log only, nothing new in the window
