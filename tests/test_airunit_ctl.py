# SPDX-License-Identifier: AGPL-3.0-or-later
"""Synthetic tests for the air unit camera-control prototype (BACKLOG item 21).

No goggles and no air unit: every packet is built and parsed in memory. The framing is
ggl's own (orchestrator/duml.py); the command table and telemetry offsets are from
metastreamer's docs/protocol.md — see docs/goggles-to-device/AIRUNIT-CAMERA-CONTROL.md.
"""
import os
import struct
import sys

import pytest

_TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools', 'airunit-ctl')
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)
import airunit_ctl  # noqa: E402  (this also puts orchestrator/ on sys.path for duml)
import duml  # noqa: E402


def _body(pkt):
    """The DUML body of a framed packet: sender, dst, seq u16, ack, cmd_set, cmd_id, payload."""
    return pkt[4:-2]


def test_read_pkt_is_set_command_plus_one_empty_to_airunit():
    p = airunit_ctl.read_pkt('exposure_mode', seq=7)
    b = _body(p)
    assert p[0] == 0x55
    assert b[1] == airunit_ctl.AIRUNIT                       # dst = the air unit camera
    assert b[5] == airunit_ctl.CMDSET_CAMERA                 # cmd_set 0x02
    assert b[6] == airunit_ctl.CAMERA_SETTINGS['exposure_mode'] + 1   # read = set + 1
    assert b[7:] == b''                                      # empty payload


def test_read_pkt_covers_every_documented_setting():
    for name, cmd_id in airunit_ctl.CAMERA_SETTINGS.items():
        b = _body(airunit_ctl.read_pkt(name))
        assert b[6] == cmd_id + 1 and b[7:] == b''


def test_read_pkt_unknown_setting_raises():
    with pytest.raises(ValueError):
        airunit_ctl.read_pkt('no_such_setting')


def test_write_pkt_refuses_without_the_explicit_flag():
    with pytest.raises(PermissionError):
        airunit_ctl.write_pkt('iso', [0x01, 0x00])


def test_write_pkt_builds_the_set_command_with_payload_when_allowed():
    p = airunit_ctl.write_pkt('iso', [0x02, 0x00], seq=3, allow_write=True)
    b = _body(p)
    assert b[6] == airunit_ctl.CAMERA_SETTINGS['iso']        # write = the set command, no +1
    assert b[7:] == bytes([0x02, 0x00])


def test_parse_setting_reply_reads_the_status_byte():
    assert airunit_ctl.parse_setting_reply(bytes([0x00, 0x05])) == (True, bytes([0x05]))
    assert airunit_ctl.parse_setting_reply(bytes([0x01])) == (False, b'')
    assert airunit_ctl.parse_setting_reply(b'') == (False, b'')


def test_parse_battery_and_link_quality():
    assert airunit_ctl.parse_battery(bytes([0, 0, 0, 0, 87])) == 87
    assert airunit_ctl.parse_battery(bytes([0, 0, 0])) is None
    assert airunit_ctl.parse_link_quality(bytes([0xDA])) == 0x5A   # byte 0 & 0x7F


def test_parse_recorder_offsets():
    payload = bytearray(31)
    payload[0] = 0x80
    struct.pack_into('<I', payload, 5, 128000)     # total MB
    struct.pack_into('<I', payload, 9, 64000)      # free MB
    struct.pack_into('<I', payload, 17, 3600)      # seconds left
    struct.pack_into('<H', payload, 29, 120)       # recording time
    r = airunit_ctl.parse_recorder(bytes(payload))
    assert r['recording'] is True
    assert r['total_mb'] == 128000 and r['free_mb'] == 64000
    assert r['seconds_left'] == 3600 and r['rec_time_s'] == 120
    assert airunit_ctl.parse_recorder(bytes(10)) is None


def test_parse_camera_state_offsets():
    payload = bytearray(25)
    struct.pack_into('<H', payload, 2, 1000)       # shutter
    payload[5] = 3                                 # ISO index
    payload[6] = 7                                 # EV index
    payload[13] = 10                               # resolution 1080p 16:9
    payload[14] = 6                                # fps 60
    payload[20] = 1                                # exposure mode auto
    struct.pack_into('<H', payload, 23, 5600)      # WB kelvin/100
    s = airunit_ctl.parse_camera_state(bytes(payload))
    assert s['shutter'] == 1000 and s['iso_index'] == 3 and s['ev_index'] == 7
    assert s['resolution'] == 10 and s['fps_code'] == 6
    assert s['exposure_mode'] == 1 and s['wb'] == 5600
    assert airunit_ctl.parse_camera_state(bytes(10)) is None


def test_telemetry_from_frames_parses_pushed_frames():
    bat = duml.make_pkt(airunit_ctl.GOGGLES, 0x06, 0x1E, [0, 0, 0, 0, 91], 0x00, 1)
    cam = bytearray(25)
    cam[13] = 16                                   # 4K 16:9
    cam[14] = 10                                   # 100 fps
    state = duml.make_pkt(airunit_ctl.AIRUNIT, 0x02, 0x81, bytes(cam), 0x00, 2)
    got = airunit_ctl.telemetry_from_frames(bat + state)
    assert got['battery'] == 91
    assert got['camera_state']['resolution'] == 16 and got['camera_state']['fps_code'] == 10


def test_resolution_and_frame_rate_code_tables():
    assert airunit_ctl.RESOLUTION_CODES[('4K', '16:9')] == 16
    assert airunit_ctl.RESOLUTION_CODES[('1080p', '4:3')] == 98
    assert airunit_ctl.FRAME_RATE_CODES[60] == 6 and airunit_ctl.FRAME_RATE_CODES[120] == 7