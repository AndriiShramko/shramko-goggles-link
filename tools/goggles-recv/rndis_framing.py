"""rndis_framing now lives in the program: gui/recv/rndis_framing.py (one copy).

Part of Shramko Goggles Link (AGPL-3.0-or-later). This file makes `import rndis_framing` next to the research tools give
that very module (the same object, private names and monkeypatches included).
"""
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from gui.recv import rndis_framing as _real  # noqa: E402

sys.modules[__name__] = _real
