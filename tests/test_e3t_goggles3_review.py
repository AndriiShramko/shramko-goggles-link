"""Review of 94a2625 (e3t Goggles 3, console path): a failing test for the lane.

The e3t device with the shared layout answers "E3T ZV902", so detect() sends it the Goggles 3 handshake; when that
handshake brings no usable reply, reach_service_mode() refuses with not_goggles3_text(..., 'no answer'), which says
"Only the identity request was sent to them". That is not what happened: the handshake went out too. A refusal text
must say truly what was sent (device-safety texts). No USB, no adb, no goggles: the rig of test_e3t_goggles3.
"""
import goggles_usb  # noqa: F401  (path set up by test_e3t_goggles3)
from test_e3t_goggles3 import console, ho, rig  # noqa: F401  (rig is a pytest fixture)


def test_a_zv902_answer_whose_handshake_fails_is_not_reported_as_identity_only(rig):  # noqa: F811
    rig.device = ho.Device(ho.G3)

    def handshake(g, link, plan):            # the handshake goes out, the goggles answer nothing usable
        rig.handshakes.append(link.model_code)
        return b''
    rig.mp.setattr(goggles_usb.Goggles, '_handshake', handshake)
    text = console(rig)
    assert rig.handshakes == ['zv902']       # the Goggles 3 handshake was sent after the ZV902 answer
    assert 'Only the identity request was sent' not in text and 'Nothing was sent' not in text, text
