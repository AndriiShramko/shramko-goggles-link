"""The goggles' LiveView UDP session layer now lives in the program: gui/recv/live_protocol.py (one copy).

Part of Shramko Goggles Link (AGPL-3.0-or-later). The session layer is a port of goggle-3-liveview's
LiveProtocol.cs (knpuma, MIT; notice in goggle-3-liveview-LICENSE.txt). This file only re-exports it, so
`from live_protocol import LiveProtocol` keeps working next to recv.py.
"""
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from gui.recv.live_protocol import LiveProtocol, PacketResult  # noqa: E402,F401
