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
from collections import namedtuple

ISSUE_N3 = 'https://github.com/AndriiShramko/shramko-goggles-link/issues/7'

# path: 'receiver' = our receiver deployed via service mode (Goggles 3);
#       'bridge'   = goggles-bridge style path, no service mode (not supported yet);
#       'refused'  = nothing is sent beyond identification.
Profile = namedtuple('Profile', 'code name path service_mode_allowed supported why')

PROFILES = {
    'zv902': Profile('zv902', 'DJI Goggles 3', 'receiver', True, True, ''),
    'zv901': Profile('zv901', 'DJI Goggles Integra', 'bridge', False, False,
                     'Goggles Integra is not supported yet; service mode is never used on it.'),
    'zv900': Profile('zv900', 'DJI Goggles 2', 'bridge', False, False,
                     'Goggles 2 is not supported yet; service mode is never used on it.'),
    'zv300': Profile('zv300', 'DJI Goggles N3', 'refused', False, False,
                     'Goggles N3 is not supported; see ' + ISSUE_N3),
}

SUPPORTED_TEXT = 'Supported: DJI Goggles 3 (zv902) only.'


def _unknown(device_id):
    shown = device_id or 'no identity'
    return Profile(None, f'unknown device ({shown})', 'refused', False, False,
                   f'Unknown device {shown}; nothing is sent to it. {SUPPORTED_TEXT}')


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


def model_names():
    """code -> marketing name, for display tables (duml.MODELS)."""
    return {code: p.name for code, p in PROFILES.items()}
