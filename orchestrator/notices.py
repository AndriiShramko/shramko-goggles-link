"""User-facing notices of Shramko Goggles Link (contract 1 of train 1).

Texts by lane t1-c (plain ASCII, <= 80 columns); lane t1-a only imports and
prints them. Importing this module must print nothing and have no side effects.
Not legal advice. {version} is filled by the caller with str.format(version=...).
"""

# One line: name, version placeholder ({version}), "NO WARRANTY", "Not affiliated with DJI".
BANNER = (
    'Shramko Goggles Link {version} - NO WARRANTY - '
    'Not affiliated with DJI'
)

# Risk text shown before the first write to the goggles; the user types "yes".
FIRST_RUN = """\
Shramko Goggles Link {version} - before you start

This free, unofficial tool (not made, endorsed or supported by DJI) will:
  - turn on USB debugging on your DJI Goggles 3 and run as root;
  - set SELinux to permissive and inject the dji_glasses service; both last
    until the goggles are powered off;
  - copy a small receiver to /vendor/natartos and /data/local/tmp on the
    goggles. These files stay until you run --uninstall. /system is never
    touched; /vendor is remounted read-only after each write;
  - on Windows, set up a WinUSB driver on one USB interface if no DJI driver
    is present (undo with --restore-usb) and ask you to close DJI Assistant 2.

Risks:
  - it may not work on your firmware; other goggles models are refused;
  - the goggles may misbehave or need recovery, and we cannot repair them;
  - DJI's warranty may not cover a modified device; whether a DJI update
    installs while our files are present is unknown;
  - long sessions heat the goggles and drain the battery. The Goggles 3
    firmware we tested does not report temperature or battery level, so
    there is NO heat or battery pause: take breaks, stop if they feel hot;
  - static images can wear the panels; anti-fog and the DJI menus may be
    unavailable while streaming; root ADB stays open on the USB link until
    power-off; connect the goggles only to a PC you trust;
  - take breaks; stop on eye strain, dizziness or nausea. Do not fly a real
    aircraft with this tool: it shows your PC screen, not a drone feed.

Quit with Ctrl+C. If the window is closed or the PC goes away, the goggles
return to their own screen by themselves (at once, or after 20 s without
the PC).
If anything goes wrong: power-cycle the goggles first, then run --uninstall.
Use it entirely at your own risk. Check the law where you live.

This program comes with ABSOLUTELY NO WARRANTY, to the extent permitted by
law. It is free software under the GNU AGPL v3 or later.

Type "yes" to continue, anything else to quit.
"""

# AGPL section 5(d) notice and source link.
ABOUT = """\
Shramko Goggles Link {version}
Copyright (c) 2026 Andrii Shramko and contributors.

Includes goggles-bridge (Ammaar-Alam, GPL-3.0), toolya and natartos
(grom-labs, AGPL-3.0) and Eyepiece (zuim, AGPL-3.0). The installer bundles
FFmpeg and adb from Android SDK Platform-Tools (Google); see THIRD_PARTY.md
and the licenses folder.

This program comes with ABSOLUTELY NO WARRANTY. It is free software: you can
redistribute it and/or modify it under the terms of the GNU Affero General
Public License as published by the Free Software Foundation, either version 3
of the License, or (at your option) any later version.

Source code of this exact version:
https://github.com/AndriiShramko/shramko-goggles-link/tree/v{version}

Unofficial. Not affiliated with or endorsed by DJI. DJI and DJI Goggles are
trademarks of their owner.
"""

# Printed after --uninstall finished.
UNINSTALL_DONE = """\
Uninstall finished: the receiver files were removed from the goggles.
SELinux was set back to enforcing if this program found it permissive;
if that could not be done safely, the recovery steps were printed above.
Debugging and root last until the goggles are powered off: power-cycle
them now to end the root session. A WinUSB driver set up on your PC stays
until --restore-usb.
If anything still looks wrong, see the recovery steps in docs/warnings.md.
"""

# Recovery order: power-cycle, --uninstall, DJI Assistant 2 reflash, DJI support.
RECOVERY = """\
Recovery, in this order:
  1. Power-cycle the goggles (hold the power button, switch off, switch on).
  2. Run the program with --uninstall to remove our files from the goggles.
  3. Reflash the goggles firmware with DJI Assistant 2.
  4. Contact DJI support. We cannot repair your goggles.
"""

__all__ = ['ABOUT', 'BANNER', 'FIRST_RUN', 'RECOVERY', 'UNINSTALL_DONE']
