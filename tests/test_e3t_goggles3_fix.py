"""Fixes after the review of 94a2625 (e3t Goggles 3, console path), docs/wip/171-first-screen.md "e3t Goggles 3".

- M1: an e3t device that answered a strict ZV902 and then gave no usable answer to the Goggles 3 handshake is refused
  with a text that says both were sent (the identity request and the handshake); the log says it answered ZV902.
- m1: the refusal of the e3t device whose model could not be read names both models in its first line, never
  "identified as Goggles 2 / Integra", and with the bridge flag never "did not show up as Goggles 2 / Integra".
- m2: --selfcheck shows that device as "model unknown (identity request only)", not as a refused model.
- adversary: if the hand-over cannot be kept after ZV902, the run stops before service mode.
No USB, no adb, no goggles: the rig of test_e3t_goggles3 and the in-process selfcheck of test_selfcheck_refused_model.
"""
import os

import pytest

import goggles_usb  # noqa: F401  (path set up by test_e3t_goggles3)
from test_e3t_goggles3 import CAREFUL, E3T, console, field_nodes, ho, rig, sl  # noqa: F401  (rig is a fixture)
import hand_over  # noqa: E402

UNREAD = 'its USB name and layout do not say whether it is a Goggles 3 or a Goggles Integra'


def test_zv902_then_a_silent_handshake_says_both_were_sent(rig):  # noqa: F811
    rig.device = ho.Device(ho.G3)

    def handshake(g, link, plan):
        rig.handshakes.append(link.model_code)
        return b''
    rig.mp.setattr(goggles_usb.Goggles, '_handshake', handshake)
    text = console(rig)
    assert 'answered the identity request as a DJI Goggles 3 (ZV902)' in text, text
    assert 'The Goggles 3 handshake was sent next' in text and 'nothing else was sent' in text
    assert rig.handshakes == ['zv902'] and rig.setups == [] and not hand_over.active()
    assert any('answered ZV902' in str(ln) for ln in rig.logged)
    assert not any('gave no Goggles 3 answer' in str(ln) for ln in rig.logged)


def test_no_answer_at_all_keeps_the_identity_only_text(rig):  # noqa: F811
    rig.device = ho.Device(None)
    text = console(rig)
    assert 'Only the identity request was sent' in text and 'handshake' not in text
    assert rig.handshakes == []


@pytest.mark.parametrize('bridge_run', [False, True])
@pytest.mark.parametrize('unread', ['no driver', 'no answer'])
def test_the_unread_text_does_not_name_one_model(unread, bridge_run):
    text = sl.not_goggles3_text(E3T, None, bridge_run, unread)
    first = text.splitlines()[0]
    assert UNREAD in first and 'identified as' not in text, text
    assert 'did not show up as Goggles 2 / Integra' not in text and CAREFUL in text
    assert ('Nothing was sent to them' in text) == (unread == 'no driver')


def test_hand_over_that_cannot_be_kept_stops_before_service_mode(rig):  # noqa: F811
    rig.mp.setattr(goggles_usb.Goggles, 'detect', lambda g: dict(model='DJI Goggles 3', device_id='zv902',
                                                                  firmware='01.00.1600', adb=False, handshake_ok=True,
                                                                  handshake_sent=True))
    enabled = []
    rig.mp.setattr(goggles_usb.Goggles, 'enable', lambda g, log=print: enabled.append(1))
    rig.mp.setattr(hand_over, 'accept', lambda dev: False)
    text = console(rig)
    assert 'could not keep it' in text and 'service mode was not switched on' in text, text
    assert enabled == [] and rig.setups == []


@pytest.mark.skipif(os.name != 'nt', reason='the USB part of --selfcheck runs on Windows only')
def test_selfcheck_shows_the_e3t_as_model_unknown(monkeypatch, capsys, tmp_path):
    from test_selfcheck_refused_model import _selfcheck
    rc, lines, opened = _selfcheck(monkeypatch, capsys, tmp_path, field_nodes())
    assert any('-> model unknown (identity request only)' in ln for ln in lines), lines
    assert not any(ln.startswith('FOUND') for ln in lines)
    assert 'selfcheck: UNSUPPORTED MODEL' not in lines and not any('-> not Goggles 3' in ln for ln in lines)
