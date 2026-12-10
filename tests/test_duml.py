import pytest

from orchestrator.duml import crc8


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (b"", 0x77),
        (bytes([0x00]), 0x7B),
        (bytes([0x55]), 0x9F),
        (bytes([0x55, 0x06, 0x04]), 0x10),
        (bytes([0x01, 0x02, 0x03]), 0x4D),
        (bytes(range(256)), 0xC0),
    ],
)
def test_crc8(data, expected):
    assert crc8(data) == expected