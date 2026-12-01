"""User-facing notices of Shramko Goggles Link (contract 1 of train 1).

Skeleton committed by the lead on the train base. Lane t1-c fills the texts
(plain ASCII, <= 80 columns); lane t1-a only imports and prints them.
Importing this module must print nothing and have no side effects.
"""

# One line: name, version placeholder ({version}), "NO WARRANTY", "Not affiliated with DJI".
BANNER = ''

# Risk text shown before the first write to the goggles; the user types "yes".
FIRST_RUN = ''

# AGPL section 5(d) notice and source link.
ABOUT = ''

# Printed after --uninstall finished.
UNINSTALL_DONE = ''

# Recovery order: power-cycle, --uninstall, DJI Assistant 2 reflash, DJI support.
RECOVERY = ''

__all__ = ['BANNER', 'FIRST_RUN', 'ABOUT', 'UNINSTALL_DONE', 'RECOVERY']
