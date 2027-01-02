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
  'partial' - the goggles answered, or developer access came on, but nobody has reached the picture yet (e.g. a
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
    '01.00.0500': ('partial',      # up to 1.10.3 this row said that nothing starts here; #7, 10.12.2026, Timon-sys
                   'One owner switched developer access on with a test build (driver libusb0). Nobody has tried the '
                   'picture yet.',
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


# --- the firmware gate (bug B-063) -------------------------------------------
# The experimental N3 picture path is allowed only on the firmware where an independent
# user actually got the picture: 01.00.0900 (#7) and 01.00.0400 (#293) -- the 'picture'
# verdicts above. On EVERY other N3 firmware, unknown included, the path is refused BEFORE
# any USB activity (no libusb open, no RNDIS traffic, no adb): it blue-screened Windows for
# a user on 01.00.1100 (bug B-063), and nobody has confirmed it is safe on the firmware in
# hand. The N3 cannot report its firmware over USB until the root channel is up, so the user
# tells us the number (console --n3-firmware=, or the window's firmware pick) and the gate
# runs on that before anything is sent.
GATE_DOC = 'docs/n3-firmware.md'
# What the refusal adds for 01.00.0500, here and in the window (gui/goggles.py): the gate stays shut, the record is right
ACCESS_ONLY_FIRMWARE = '01.00.0500'
ACCESS_ONLY_TEXT = ('On 01.00.0500 one owner has switched developer access on; nobody has tried the picture there '
                    'yet.')


def allowed_firmwares():
    """The N3 firmware the experimental picture path may run on, sorted. Same as the 'picture'
    rows, so the gate and the evidence table never drift apart: ['01.00.0400', '01.00.0900']."""
    return picture_firmwares()


def is_allowed(fw):
    """True only for a firmware with a confirmed-picture report (01.00.0900 / 01.00.0400)."""
    key = canonical(fw)
    return bool(key) and FIRMWARE[key][0] == 'picture'


def gate_refusal(fw):
    """None when the experimental N3 path may touch USB on this firmware; otherwise a plain-text,
    ASCII reason the caller prints and stops on, before any libusb open / RNDIS traffic / adb.

    `fw` is the number the user gave; an empty/None value is itself a refusal, because without a
    confirmed-safe firmware we do not open the device at all."""
    allowed = ', '.join(allowed_firmwares())
    if not fw:
        return ('The experimental N3 picture needs your firmware number first, so it is not tried on '
                'a firmware where it crashed Windows for a user. Find it in the goggles (Settings > '
                'About) or in DJI Assistant 2, then run again with that number '
                '(console: --n3-firmware=01.00.0900). It runs only on %s. See %s' % (allowed, GATE_DOC))
    if is_allowed(fw):
        return None
    text = ('The experimental N3 picture is refused on firmware %s: it blue-screened Windows for a '
            'user on 01.00.1100 (bug B-063) and nobody has confirmed it is safe on this firmware. It '
            'runs only on %s, where a user got the picture. How to check or roll back your firmware: %s'
            % (fw, allowed, GATE_DOC))
    if canonical(fw) == ACCESS_ONLY_FIRMWARE:
        text += '\n' + ACCESS_ONLY_TEXT
    return text + (' ' + DOWNGRADE_TEXT if needs_downgrade(fw) else '')


# --- the one-button N3 analog preflight (lane 181-n3-onebutton) ------------------------------
# The one-button N3 analog Try chains the root command channel (n3_adb, E420Z's exploit) to the
# analog package's `try`. The analog package's N3 module runs only on 01.00.0900 (build 29024), and
# DJI closed the exploit's way in on 01.00.1000 and newer. So the one button runs on 01.00.0900 only.
# On 1000 and newer the only way is a one-time downgrade to 01.00.0900 in DJI Assistant 2: the
# user's own step, never done or started by this program (firmware and bootloader are never touched).
ANALOG_FIRMWARE = '01.00.0900'
ANALOG_INCREMENTAL = '29024'      # ro.build.version.incremental of 01.00.0900 (analog channel serial 6)
DOWNGRADE_FROM = 1000             # the N3 series build number from which DJI closed the way in

# What is known about that way back (lane 187-small): LAP87's OpenDJI (MIT, cd3c3d1), findings/firmware/
# zv300-firmware-matrix.md, section 3: the update files up to 01.00.1300 carry antirollback="0" and enforce="0", and DJI
# Assistant 2 is named as the way to 01.00.0900. A reading of the files, not a report of a person who did it, so the
# text gives it as information with that limit: no promise and no advice to do it.
DOWNGRADE_TEXT = ('On 01.00.1000 and newer DJI closed the way in. A one-time downgrade to 01.00.0900 in '
                  'DJI Assistant 2 is your own step: this program never changes the goggles\' firmware '
                  'and does not start that downgrade. Nothing was changed on the goggles. '
                  'That DJI Assistant 2 can put 01.00.0900 back is known only from an analysis of the firmware '
                  '(OpenDJI); we know of nobody who has reported doing it.')


def build_number(fw):
    """The N3 series build of a firmware string as an int (01.00.1300 -> 1300, 01.00.13.00 -> 1300),
    or None when it is not of DJI's 01.00.xxxx form."""
    digits = ''.join(c for c in str(fw or '') if c.isdigit())
    if len(digits) != 8 or not digits.startswith('0100'):
        return None
    return int(digits[4:])


def needs_downgrade(fw):
    """True for an N3 firmware 01.00.1000 or newer (DJI closed the exploit's way in there)."""
    n = build_number(fw)
    return n is not None and n >= DOWNGRADE_FROM


def onebutton_refusal(fw):
    """None when the one-button N3 analog Try may start on this firmware (01.00.0900 only); otherwise a
    plain ASCII reason, given before any USB activity. 1000 and newer: the downgrade text (the user's
    own step in DJI Assistant 2). Nothing is changed on the goggles in either case."""
    if canonical(fw) == ANALOG_FIRMWARE:
        return None
    if not fw:
        return ('The one-button N3 analog needs your firmware number first. Find it in the goggles '
                '(Settings > About) or in DJI Assistant 2. It runs only on %s. Nothing was changed on '
                'the goggles. See %s' % (ANALOG_FIRMWARE, GATE_DOC))
    if needs_downgrade(fw):
        return ('The one-button N3 analog runs only on %s; these goggles are on %s. %s See %s'
                % (ANALOG_FIRMWARE, fw, DOWNGRADE_TEXT, GATE_DOC))
    return ('The one-button N3 analog runs only on %s (the analog package for the N3 is built and '
            'checked there); these goggles are on %s. Nothing was changed on the goggles. See %s'
            % (ANALOG_FIRMWARE, fw, GATE_DOC))


def summary():
    """[(firmware, verdict, note, source)] sorted by firmware, for display tables and tests."""
    return [(k, FIRMWARE[k][0], FIRMWARE[k][1], FIRMWARE[k][2]) for k in sorted(FIRMWARE)]
