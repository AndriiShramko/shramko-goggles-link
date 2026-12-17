"""Adversary tests of lane 171-multi-bridge (review of b4197d3..4febb14). They FAIL on 4febb14 on purpose.

MAJOR A1 (device-safety rule "ambiguity of any kind: refuse, nothing sent"): by_bus_name() takes the one control
interface that reports the chosen bus name even when another DJI control interface on the same backend list could not
say its name (timeout, no string answer). The unread node may be a second device carrying the same name: a Goggles 3
in its charger boot calls itself e3t-<serial>, and on the bench the Goggles 3 and the Integra share the serial, so its
charger boot name is the Integra's name. Windows re-assigning the shared USB id leaves the PnP list (checked first)
showing the Goggles 3 by its own name, so the PnP check passes. Then:
- the Integra answers, the Goggles 3 is mute: the run goes on although it cannot know the mute one is another name;
- the Goggles 3 in charger boot answers "e3t-<SN>", the chosen Integra is mute: the Goggles 3 is claimed and gets
  the DUML identity request although the user chose the Integra (PnP: the e3t device at the Integra's port).
The lane report says "If it does not answer, the run refuses ("could not be read"), it never guesses": true only when
no node answers the name. Expected: with several DJI devices, any unread control interface refuses before a claim.

Same rig as tests/test_bridge_chosen_device.py (real upstream ControlUsb + select_control_device at the pin, fake
libusb0 nodes). No USB device, no PnP query, no process list.
"""
import pytest

import test_bridge_chosen_device as base
from test_bridge_chosen_device import rig  # noqa: F401 - the fixture

bridge = base.bridge
E3T, G3, BOTH, TOUCH = base.E3T, base.G3, base.BOTH, base.TOUCH


@base.needs_upstream
@pytest.mark.parametrize('integra_first', [True, False])
def test_a1_name_hit_beside_an_unread_control_interface_refuses(rig, integra_first):  # noqa: F811
    integra = base.Phys(E3T)
    g3 = base.Phys(G3, answer=b'E3T ZV902', mute=True)      # stock mode, Integra layout, no string answer in time
    rig.backend = integra.nodes + g3.nodes if integra_first else g3.nodes + integra.nodes
    with pytest.raises(bridge.DeviceRefused) as e:
        base.factory_for(rig, BOTH, E3T)('x.dll')
    assert 'Nothing was sent' in str(e.value)
    assert not integra.kinds() & TOUCH and not g3.kinds() & TOUCH
    assert integra.only_descriptor_reads() and g3.only_descriptor_reads()


@base.needs_upstream
@pytest.mark.parametrize('g3_first', [True, False])
def test_a1_charger_boot_goggles3_with_the_chosen_name_gets_no_claim_while_the_integra_is_mute(rig, g3_first):  # noqa: F811
    integra = base.Phys(E3T, mute=True)                     # the chosen Integra: its name could not be read
    charger_boot = base.Phys(E3T, answer=b'E3T ZV902')      # Goggles 3 in its charger boot: e3t-<shared serial>
    rig.backend = charger_boot.nodes + integra.nodes if g3_first else integra.nodes + charger_boot.nodes
    with pytest.raises(bridge.Refused):
        base.factory_for(rig, BOTH, E3T)('x.dll')            # PnP still shows the Goggles 3 by its own name
    assert charger_boot.writes() == [], 'DUML went to the Goggles 3 the user did not choose'
    assert not charger_boot.kinds() & TOUCH and charger_boot.only_descriptor_reads()
    assert not integra.kinds() & TOUCH
