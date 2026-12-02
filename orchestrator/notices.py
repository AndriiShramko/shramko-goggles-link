"""User-facing notices of Shramko Goggles Link (contract 1 of train 1).

Texts by lane t1-c, rewritten by lane t1-f in the calm voice of the tone brief (R40): plain ASCII,
one short notice on view, everything else on the details page. Lane t1-a only imports and prints
them. Importing this module must print nothing and have no side effects. Not legal advice.
{version} is filled by the caller; START also has {url} (the details page).
"""

# Printed on every start, before any packet or write to the goggles. Asks nothing (no typed
# answer, no pause): using the program means accepting the terms in line 3. At most 4 lines,
# each fits a 120-column Windows console. The launcher logs its SHA-256 with the version.
START = """\
Shramko Goggles Link {version}. Goggles 3; experimental Goggles 2 / Integra video.
Goggles 3 uses temporary service mode. Goggles 2 / Integra uses the DJI Virtual Flight screen.
Free and open source (AGPL-3.0), not affiliated with DJI, provided as is; you use it at your own risk.
How it works and what to know: {url}"""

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
Debugging and root last until the goggles are powered off: switch them
off and on now to end that session. A WinUSB driver set up on your PC stays
until --restore-usb.
If anything still looks wrong, the recovery steps are on the details page:
https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/safety/
"""

# Recovery order: power-cycle, --uninstall, DJI Assistant 2 reflash, DJI support.
RECOVERY = """\
To bring the goggles back, in this order:
  1. Power-cycle the goggles (hold the power button, switch off, switch on).
  2. Run the program with --uninstall to remove our files from the goggles.
  3. Reflash the goggles firmware with DJI Assistant 2.
  4. Contact DJI support.
"""

__all__ = ['ABOUT', 'RECOVERY', 'START', 'UNINSTALL_DONE']
