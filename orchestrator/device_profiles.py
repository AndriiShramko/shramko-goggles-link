"""Device registry: which DJI goggles this program may touch and how.

The one place that defines model tables (contract 5 of the T1 plan). Pure data and
lookups: no USB, no ADB, no device I/O. Other modules (duml, goggles_usb, the launcher)
import from here and never keep their own model lists.

Rule (device-safety rule 2): service mode (DUML cmd 0x64) and the Goggles 3 handshake
are allowed only for a device identified as zv902 (DJI Goggles 3). Everything else is
refused for service mode; Goggles 2 / Integra are marked for the separate `bridge` path,
which is not supported in this release.

The idea of a conservative registry that refuses anything not explicitly identified as
Goggles 3 comes from Zethrus (branch explore-goggles-n3-video-port), rewritten here.

AGPL-3.0-or-later.
"""
import re
from collections import namedtuple

ISSUE_N3 = 'https://github.com/AndriiShramko/shramko-goggles-link/issues/7'
ROADMAP = 'https://github.com/AndriiShramko/shramko-goggles-link/discussions/18'

# path: 'receiver' = our receiver deployed via service mode (Goggles 3);
#       'bridge'   = goggles-bridge style path, no service mode (not supported yet);
#       'refused'  = nothing is sent beyond identification.
# why: one calm line for the person (where to follow the work); service mode is never used on
# any of these, whatever the text says. Readers print it after the model name (Mac: "... (DJI Goggles 2): <why>"),
# so the bridge models' line does not repeat the name.
# support: what the person is told, 'supported' | 'experimental' | 'no' (texts only; `supported` and `dispatch` above
# gate the code paths and are not derived from it).
Profile = namedtuple('Profile', 'code name path service_mode_allowed supported why support', defaults=('no',))

PROFILES = {
    'zv902': Profile('zv902', 'DJI Goggles 3', 'receiver', True, True, '', 'supported'),
    'zv901': Profile('zv901', 'DJI Goggles Integra', 'bridge', False, False,
                     'the Windows program has an experimental path for it; progress: ' + ROADMAP, 'supported'),
    'zv900': Profile('zv900', 'DJI Goggles 2', 'bridge', False, False,
                     'the Windows program has an experimental path for it; progress: ' + ROADMAP, 'experimental'),
    'zv300': Profile('zv300', 'DJI Goggles N3', 'refused', False, False,
                     'the PC screen is in beta on firmware 01.00.0900; progress: ' + ISSUE_N3, 'no'),
}

def names_with(support):
    """Marketing names of the profiles with this `support` value, in table order."""
    return [p.name for p in PROFILES.values() if p.support == support]


def supported_sentence(template, joiner=' and '):
    """`template` with {supported} and {experimental} filled from PROFILES (model names are not translated; the
    joiner is the language's "and"). Every other `{x}` stays as it is."""
    return (template.replace('{supported}', joiner.join(names_with('supported')))
            .replace('{experimental}', joiner.join(names_with('experimental'))))


# Console refusal text, kept as in 1.4.0 on purpose (n3-a review 22; tests/test_n3_report.py pins it for the N3). The window's
# first screen uses supported_sentence() instead; a bridge code (zv900/zv901) never gets this line, see refuse_service_mode.
SUPPORTED_TEXT = 'This version works with DJI Goggles 3 (zv902) only.'
# B-096: an N3 on a Mac (the N3 path uses Windows' USB driver). The Mac app has its own words for the code N3_MAC_CODE
N3_MAC_CODE = 'n3_on_mac'
N3_MAC_TEXT = ('DJI Goggles N3 get the picture from Windows today. The way from a Mac is still being worked on: follow it, or '
               'help with it, at %s\nNothing was changed on the goggles.' % ISSUE_N3)

# The experimental Goggles 2 / Integra path (orchestrator/bridge_goggles2.py). Only with this launcher flag
# does a 'bridge' profile get anything beyond the identity request; zv900 / zv901 stay supported=False and
# service_mode_allowed=False until the live gate of t4 passes.
BRIDGE_FLAG = '--experimental-bridge'


def bridge_codes():
    """Model codes whose path is 'bridge' (zv900, zv901)."""
    return {code for code, p in PROFILES.items() if p.path == 'bridge'}


def dispatch(code, verdict, experimental=False):
    """Which launcher path one DJI USB device takes, from classify_usb's (code, verdict), before any packet.

    'receiver': the Goggles 3 path of 1.3.1 (zv902 by name and layout; also a device PnP cannot classify
    at all, which that path asks for its identity and refuses unless it answers zv902).
    'bridge': only with `experimental` (BRIDGE_FLAG), for a device known by name as a bridge model
    (zv900 / zv901) or one whose USB layout is the Goggles 2 / Integra layout and whose name says no model
    (the bridge path reads the identity first and streams only to E3T ZV900 / ZV901; one whose name says no
    model and that answers E3T ZV902 is handed over to the Goggles 3 path, hand_over.py).
    'refused': everything else known not to be a Goggles 3 (zv300, other named models), and every bridge
    candidate without the flag: nothing is sent to it. Without the flag the result is exactly 1.3.1."""
    if verdict == 'zv902':
        return 'receiver'
    if verdict == 'unknown':
        return 'receiver'
    if experimental and (code is None or code in bridge_codes()):
        return 'bridge'
    return 'refused'


def _unknown(device_id):
    shown = device_id or 'no identity'
    return Profile(None, f'unknown device ({shown})', 'refused', False, False,
                   f'This program does not know device {shown}, so nothing is sent to it.')


def code_of(device_id):
    """Model code (e.g. 'zv902') found in a device id / product string, or None."""
    if not device_id:
        return None
    low = str(device_id).lower()
    hits = [code for code in PROFILES if code in low]
    # Conflicting identity strings never resolve in favour of any model.
    return hits[0] if len(hits) == 1 else None


def lookup(device_id):
    """Profile for a device id such as 'e3t_zv902' or a </dji> id attribute.

    Unknown, empty or ambiguous ids give a refused profile (code None)."""
    code = code_of(device_id)
    return PROFILES[code] if code else _unknown(device_id)


class TwoGoggles(RuntimeError):
    """More than one DJI Goggles 3 on USB and none chosen with --goggles <bus name>."""

    def __init__(self, names):
        self.names = list(names)
        super().__init__(f'two or more DJI Goggles 3 on USB: {", ".join(self.names)}')


# Interface tags (from Windows PnP or USB descriptors): 'rndis', 'storage', 'adb', 'serial', 'bulk'.
# Goggles 2 / Integra (ZV900/ZV901) show MI_00 RNDIS + MI_02 mass storage + bulk MI_03..07 and no ADB;
# Goggles 3 shows MI_00 serial + MI_02 ADB in service mode; in stock mode some firmware shows bulk
# MI_03..07 only and some (seen train-1-fix 16:07, bus name Goggles3-753XN9N702FSPF) the same RNDIS +
# storage + bulk layout as the Integra. So that layout alone does not say "not Goggles 3": the bus name
# decides, and adb is still guarded by model_gate (getprop e3t_zv902).
def _name_code(bus_name):
    """Model code read from the USB product / bus name, or None."""
    low = (bus_name or '').split('-')[0].lower().replace(' ', '').replace('_', '')
    if 'integra' in low:
        return 'zv901'
    if 'n3' in low:
        return 'zv300'
    if re.search(r'goggles3(?!\d)', low):
        return 'zv902'
    if re.search(r'goggles2(?!\d)', low):
        return 'zv900'
    return None


def classify_usb(bus_name, tags):
    """(code, verdict) of one DJI USB device before any packet is sent to it.

    tags: {interface number: tag}. verdict is 'zv902' (Goggles 3 by the name alone: the layout is
    not checked, because our own Goggles 3 shows the bridge layout in stock mode on Windows; lead
    decision 2026-12-04, t3-e-small.md), 'not_zv902' (layout or name of another model: nothing is
    sent to it) or 'unknown' (it may get the identity request 00/ff only)."""
    code = _name_code(bus_name)
    bridge_layout = tags.get(0) == 'rndis' or tags.get(2) == 'storage'
    if code == 'zv902':
        return code, 'zv902'
    if bridge_layout:
        return code, 'not_zv902'
    if code:
        return code, 'not_zv902'
    return None, 'unknown'


# 1.7.1 field finding (13.12.2026): a DJI Goggles 3 switched on by charging (tgd: "bootmode 1 is not a normal boot")
# showed on USB as e3t-<serial>, the Integra's name, with exactly the interfaces it has as Goggles3-<serial>:
# MI_00 RNDIS, MI_02 mass storage, MI_03..07 bulk on DJI's driver. Name and layout cannot tell it from the Integra.
E3T_NAME = 'e3t'
SHARED_LAYOUT = {0: 'rndis', 2: 'storage', 3: 'bulk', 4: 'bulk', 5: 'bulk', 6: 'bulk', 7: 'bulk'}
CONTROL_MI = 4                     # the DUML interface (goggles_usb.DUML_MI)


def named_e3t(dev):
    """True for a DJI device (a winpnp.dji_devices() entry) with the Goggles 2 / Integra USB layout whose USB name is
    e3t or e3t-<serial>: DJI goggles for certain, but the name says no model."""
    return (dev.get('code') is None and dev.get('verdict') == 'not_zv902'
            and (dev.get('bus_name') or '').split('-')[0].strip().lower() == E3T_NAME)


def asks_model(dev, devices):
    """True for the one DJI device on USB (`devices`: winpnp.dji_devices()) whose USB name says no model (e3t-<serial>)
    and whose interfaces are exactly SHARED_LAYOUT: a Goggles 3 and an Integra both show like this, so only the answer
    to the identity request (00/ff, device-safety rule 2) can say which it is. Nothing else may be sent before it."""
    ids = [d.get('instance_id') for d in devices or ()]
    return ids == [dev.get('instance_id')] and named_e3t(dev) and dict(dev.get('layout') or {}) == SHARED_LAYOUT


def driver_bound(nodes):
    """True when the control interface (MI_04) already has a driver the identity request can go through (DJI's
    libusb0 or WinUSB) and no Device Manager problem. On the Goggles 3 path a device whose model is not known never gets
    a driver set up; on the Goggles 2 / Integra path, chosen by the person, it does when it has none (B-009, the
    launcher's bridge_setup_driver)."""
    node = next((n for n in nodes or () if n.get('mi') == CONTROL_MI), None)
    service = ((node or {}).get('service') or '').lower()
    return node is not None and not node.get('problem') and (service == 'winusb' or service.startswith('libusb0'))


def model_names():
    """code -> marketing name, for display tables (duml.MODELS)."""
    return {code: p.name for code, p in PROFILES.items()}
