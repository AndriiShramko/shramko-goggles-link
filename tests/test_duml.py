"""Unit tests for orchestrator/duml.py (issue #24): the pure DUML protocol helpers.

No goggles, no USB, no adb, nothing is sent to any device. The crc8 vectors were added
first (PR #258); this extends the file to the rest of the issue: crc16, frame/make_pkt,
reassemble, parse_version and model_name. Tests use plain asserts; pytest is the runner.
"""
import pytest

from orchestrator.duml import (
    HOST,
    WMS,
    CMDSET_WMS,
    crc8,
    crc16,
    frame,
    make_pkt,
    reassemble,
    parse_version,
    model_name,
)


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


# --- crc16 -------------------------------------------------------------------
# The DUML CRC-16 is a reflected CRC with polynomial 0x8408 and init 0x3692 (duml.py
# docstring); the DUML CRC is documented in public projects such as dji-firmware-tools
# (as issue #24 notes). The known ADB-enable packet 550e04662a1b112740076401349d — the
# vector duml.py itself pins — ends with the little-endian CRC-16 of everything before
# it: the trailer 34 9d is crc16 of the 12 bytes ahead of it, i.e. 0x9d34.


def test_crc16_known_enable_packet_trailer():
    frame_ahead_of_the_trailer = bytes([0x55, 0x0E, 0x04, 0x66, 0x2A, 0x1B,
                                        0x11, 0x27, 0x40, 0x07, 0x64, 0x01])
    assert crc16(frame_ahead_of_the_trailer) == 0x9D34


def test_crc16_empty_input_returns_the_init_value():
    assert crc16(b"") == 0x3692


def _crc16_bitwise(data):
    """The documented CRC-16 evaluated bit by bit — an independent check of the
    table-driven crc16 above (table construction and the shift/xor loop)."""
    crc = 0x3692
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if (crc & 1) else (crc >> 1)
    return crc & 0xFFFF


@pytest.mark.parametrize("data", [
    b"\x00",
    b"\x55",
    b"\x01\x02\x03",
    bytes(range(256)),
    b"\xff" * 64,
    bytes([0x55, 0x0E, 0x04, 0x66, 0x2A, 0x1B, 0x11, 0x27, 0x40, 0x07, 0x64, 0x01]),
])
def test_crc16_matches_the_bitwise_reference(data):
    assert crc16(data) == _crc16_bitwise(data)


# --- frame / make_pkt --------------------------------------------------------
# A DUML frame is 0x55 | length (the whole frame, body + 6, in 11 bits across bytes 1-2
# with a version/flags bit) | crc8 of the 3-byte header | body | crc16 little-endian.


@pytest.mark.parametrize("payload_len", [1, 8, 250])
def test_frame_header_length_and_crc_placement(payload_len):
    body = bytes([HOST, WMS, 0x11, 0x27, 0x40, 0x07, 0x64]) + bytes(payload_len)
    f = frame(body)
    assert f[0] == 0x55                                  # start byte
    assert (f[1] | ((f[2] & 0x03) << 8)) == len(body) + 6   # 11-bit length = whole frame
    assert f[2] & 0x04                                   # the version/flags bit is set
    assert f[3] == crc8(f[:3])                           # crc8 covers the 3-byte header
    assert len(f) == len(body) + 6                       # 4 header + body + 2 crc16
    assert f[4:-2] == body                               # body sits between crc8 and crc16
    assert f[-2:] == crc16(f[:-2]).to_bytes(2, "little")  # crc16 trailer, little-endian


def test_make_pkt_builds_the_known_enable_packet():
    # make_pkt(WMS, 0x07, 0x64, [0x01], ack=0x40, seq=0x2711) is the ADB-enable packet
    # duml.py pins; seq travels little-endian (0x2711 -> 11 27) in the body.
    assert make_pkt(WMS, CMDSET_WMS, 0x64, [0x01], 0x40, 0x2711) == bytes.fromhex(
        "550e04662a1b112740076401349d")


def test_make_pkt_roundtrips_through_reassemble():
    payload = [0x01, 0x02, 0x03]
    pkt = make_pkt(WMS, CMDSET_WMS, 0x64, payload, 0x40, 0x2711)
    body = reassemble(pkt)
    # reassemble strips the 0x55 header + crc8 + crc16 and returns the packet body:
    # sender, dst, seq (LE), ack, cmd_set, cmd_id, then the payload unchanged.
    assert body == bytes([HOST, WMS, 0x11, 0x27, 0x40, 0x07, 0x64]) + bytes(payload)
    assert body[7:] == bytes(payload)


# --- reassemble --------------------------------------------------------------


def test_reassemble_skips_junk_before_a_packet():
    pkt = make_pkt(WMS, CMDSET_WMS, 0x64, [0x01], 0x40, 0x2711)
    assert reassemble(b"\xde\xad\xbe\xef" + pkt) == pkt[4:-2]


def test_reassemble_packet_split_across_chunks():
    pkt = make_pkt(WMS, CMDSET_WMS, 0x64, [0x01], 0x40, 0x2711)
    # USB may deliver one frame across several reads; reassemble sees the joined bytes.
    chunks = [pkt[:3], pkt[3:10], pkt[10:]]
    assert b"".join(chunks) == pkt
    assert reassemble(b"".join(chunks)) == pkt[4:-2]
    # While only the first chunk has arrived the frame is incomplete: nothing yet.
    assert reassemble(chunks[0]) == b""


def test_reassemble_concatenates_several_frames():
    p1 = make_pkt(WMS, CMDSET_WMS, 0x64, [0x01], 0x40, 0x2711)
    p2 = make_pkt(WMS, CMDSET_WMS, 0x01, [0x02, 0x03], 0x40, 0x1234)
    assert reassemble(p1 + p2) == p1[4:-2] + p2[4:-2]


def test_reassemble_drops_an_incomplete_trailing_frame():
    pkt = make_pkt(WMS, CMDSET_WMS, 0x64, [0x01], 0x40, 0x2711)
    assert reassemble(pkt + b"\x55\x0e\x04") == pkt[4:-2]


# --- parse_version / model_name ----------------------------------------------
# Made-up </dji>-style blobs; parse_version returns the id string verbatim (resolving
# it to a name is model_name's job), so an unknown id comes back as-is.


def test_parse_version_reads_id_and_formal_from_a_reply():
    xml = b'<dji id="zv902" formal="01.00.1600"></dji>'
    pkt = make_pkt(WMS, CMDSET_WMS, 0x01, xml, 0x40, 0x2700)
    assert parse_version(pkt) == ("zv902", "01.00.1600")


def test_parse_version_falls_back_to_the_version_attribute():
    pkt = make_pkt(WMS, CMDSET_WMS, 0x01, b'id="zv901" version="1.2.3"', 0x40, 0x2700)
    assert parse_version(pkt) == ("zv901", "1.2.3")


def test_parse_version_returns_an_unknown_id_verbatim():
    pkt = make_pkt(WMS, CMDSET_WMS, 0x01, b'id="zv999" formal="9.9.9"', 0x40, 0x2700)
    assert parse_version(pkt) == ("zv999", "9.9.9")


def test_parse_version_without_a_version_reply_is_none_none():
    assert parse_version(b"no version here") == (None, None)
    assert parse_version(b"") == (None, None)


@pytest.mark.parametrize(
    ("device_id", "expected"),
    [
        ("e3t_zv902", "DJI Goggles 3"),
        ("E3T-ZV902", "DJI Goggles 3"),   # matched case-insensitively
        ("zv901", "DJI Goggles Integra"),
        ("zv900", "DJI Goggles 2"),
        ("zv300", "DJI Goggles N3"),
        ("some_unknown_device", None),     # an id in no profile
        ("", None),
        (None, None),
        ("zv902zv901", None),              # conflicting identities never resolve
    ],
)
def test_model_name(device_id, expected):
    assert model_name(device_id) == expected