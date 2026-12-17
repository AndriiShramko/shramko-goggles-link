"""Lane 172-n3: what each DJI Goggles N3 firmware does with the experimental picture path, as data.

Pure data and lookups: no USB, no ADB, no device I/O. The window (consent text, the readiness report)
and `docs/n3-firmware.md` read the same map so the program and the page never drift apart.

Every row is a community report, not a promise. The N3 is **not** officially supported; any DJI update can
change a row. There is no N3 on the maintainer's PC: these are testers' notes (sources below), read-only.

verdict:
  'picture' - a tester got the live PC picture into the goggles on this firmware with an N3 test build.
  'wall'    - the goggles answer DUML but the activation / ADB step is refused or does not start, so the
              picture path cannot get through on this firmware (DJI closed the way in). Nothing we send helps.
  'unknown' - no finished test report for this firmware yet.
  'partial' - the goggles answered but the test did not finish for a reason on the tester's side (e.g. a
              missing PC driver), so it is neither a confirmed picture nor a confirmed wall.

AGPL-3.0-or-later.
"""

REPO = 'https://github.com/AndriiShramko/shramko-goggles-link'


def _issue(n):
    return f'{REPO}/issues/{n}'      # an f-string: the %-format form reads as a device tmp name to test_analog_package


# firmware string (DJI's 01.00.xxxx, N3 series) -> (verdict, one-line note, source url)
# The strings are DJI's N3 firmware numbers; the regular DJI Goggles 3 use the same style of number for a
# different model (see docs/n3-firmware.md) and are NOT in this table.
FIRMWARE = {
    '01.00.0400': ('picture',
                   'One community report: ADB activation and the PC picture work with the N3 test build '
                   '(~47-49 fps on the 50 fps path).',
                   _issue(293)),
    '01.00.0500': ('wall',
                   'The command channel the activation needs does not start on this and older builds.',
                   _issue(7)),
    '01.00.0600': ('partial',
                   'The goggles answered, but the test did not finish because a driver was missing on the '
                   "tester's PC.",
                   _issue(112)),
    '01.00.0900': ('picture',
                   'The firmware the experimental N3 work is built and tested on; testers got furthest on it.',
                   _issue(7)),
    '01.00.1100': ('wall',
                   'The goggles usually refuse the first activation step with a "busy" answer, so the test '
                   'does not get further.',
                   _issue(112)),
    '01.00.1300': ('wall',
                   'DUML works, but ADB activation is refused (ack=c0 body=d6): the picture path cannot get '
                   'through on this firmware.',
                   _issue(309)),
}

# Firmware older than this N3 series number does not start the activation command channel at all.
OLDEST_WORKING = '01.00.0600'

VERDICTS = ('picture', 'wall', 'partial', 'unknown')


def _norm(fw):
    """A firmware string reduced to its digits+dots core, so '01.00.0400', 'v01.00.0400', '01.00.04.00'
    and ' 01.00.0400 ' all compare equal. DJI writes the N3 build both as 01.00.0400 and 01.00.04.00."""
    if not fw:
        return ''
    keep = ''.join(c for c in str(fw) if c.isdigit() or c == '.')
    return keep.replace('.', '').lstrip('0') or '0'


_BY_NORM = {_norm(k): k for k in FIRMWARE}


def canonical(fw):
    """The table key matching `fw` (any common spelling), or None if the firmware is not in the table."""
    return _BY_NORM.get(_norm(fw))


def verdict(fw):
    """'picture' / 'wall' / 'partial' for a known firmware, else 'unknown' (includes an empty/None value)."""
    key = canonical(fw)
    return FIRMWARE[key][0] if key else 'unknown'


def note(fw):
    """The one-line community note for a firmware, or '' when the firmware is unknown."""
    key = canonical(fw)
    return FIRMWARE[key][1] if key else ''


def source(fw):
    """The issue url a firmware's note comes from, or '' when the firmware is unknown."""
    key = canonical(fw)
    return FIRMWARE[key][2] if key else ''


def picture_firmwares():
    """The firmware strings with a confirmed-picture report, sorted (e.g. ['01.00.0400', '01.00.0900'])."""
    return sorted(k for k, v in FIRMWARE.items() if v[0] == 'picture')


def summary():
    """[(firmware, verdict, note, source)] sorted by firmware, for display tables and tests."""
    return [(k, FIRMWARE[k][0], FIRMWARE[k][1], FIRMWARE[k][2]) for k in sorted(FIRMWARE)]
