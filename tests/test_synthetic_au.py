"""Check the simulator's H.264 framing without a device or a socket."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "goggles-mods" / "sim"))
from sim_client import synthetic_au  # noqa: E402


@pytest.mark.parametrize("key, ref, headers", [
    (True, True, [0x09, 0x67, 0x68, 0x65]),
    (False, True, [0x09, 0x41]),
    (False, False, [0x09, 0x01]),
])
def test_synthetic_au(key, ref, headers):
    au = synthetic_au(key, ref, 30000)
    assert len(au) == 30000
    prefix, *units = au.split(b"\x00\x00\x01")
    assert prefix == b"\x00"
    assert [unit[0] for unit in units] == headers
    assert units[-1][2:] == b"\x55" * (len(units[-1]) - 2)
