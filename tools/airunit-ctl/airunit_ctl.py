# SPDX-License-Identifier: AGPL-3.0-or-later
"""Air unit camera control + telemetry over DUML — synthetic prototype (BACKLOG item 21).

Read-first: reading a camera value is the set command + 1 with an empty payload; the answer
starts with a status byte (00 = ok) then the value. A write is only built when the caller
passes allow_write explicitly (device-safety rule — nothing touches the air unit unasked).

The DUML framing is ggl's own verified one (orchestrator/duml.py: frame/make_pkt/iter_frames,
checked against the real enable packet); this module reuses it and adds the camera command
table and the telemetry parsers. The tables are from metastreamer's docs/protocol.md (observed
on DJI Goggles 2 + O3 Air Unit; sources YStreamer, N3Live, OpenSquirrel) — see
docs/goggles-to-device/AIRUNIT-CAMERA-CONTROL.md.

The air unit camera is DUML address 0x01, command set 0x02; the goggles are 0x3C.
Caveat (metastreamer): resolution/fps do not "stick" on the O3 air unit yet — start with
reading and with exposure/ISO/shutter.
"""
import os
import struct
import sys

_ORCH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                     'orchestrator')
if _ORCH not in sys.path:
    sys.path.insert(0, _ORCH)
import duml  # noqa: E402  — ggl's verified DUML framing (frame/make_pkt/iter_frames)

# duml.iter_frames landed after this branch's base; use duml's on current main and fall back to
# a local copy of the same parser on an older base, so the tool runs on both.
_iter_frames = getattr(duml, 'iter_frames', None)
if _iter_frames is None:
    def _iter_frames(blob):
        """Yield (ack, cmd_set, cmd_id, payload) for each well-formed DUML frame in blob."""
        i = 0
        while i + 4 <= len(blob):
            if blob[i] != 0x55:
                i += 1
                continue
            length = blob[i + 1] | ((blob[i + 2] & 0x03) << 8)
            if length < 6:
                i += 1
                continue
            if i + length > len(blob):
                break
            body = blob[i + 4:i + length - 2]
            if len(body) >= 7:
                yield (body[4], body[5], body[6], bytes(body[7:]))
            i += length

AIRUNIT = 0x01            # air unit camera
GOGGLES = 0x3C            # goggles: registration, heartbeat, clock, battery
CMDSET_CAMERA = 0x02      # camera settings command set

# name -> cmd_id. A read is cmd_id + 1 with an empty payload (metastreamer's rule).
CAMERA_SETTINGS = {
    'format':          24,   # payload: resolution code, frame rate code, 00
    'exposure_mode':   30,   # 01 auto, 04 manual; 00
    'shutter':         40,   # 01, u16 32768+speed (1/speed s), 00; speed 0 = auto
    'iso':             42,   # index into 25, 50, ... 25600 (+1); 00 = auto
    'white_balance':   44,   # auto: 00 00; manual: 06, u16 kelvin/100, ff ff
    'ev':              46,   # index into -3.0 ... +3.0 in thirds, + 7
    'sharpness':       56,   # -3 ... 3 (signed byte)
    'colour':          66,   # 00 normal, 06 D-Cinelike, 3d D-Log
    'noise_reduction': 68,   # -2 ... 1 (signed byte)
    'anti_flicker':    70,   # 00 auto, 01 60 Hz, 02 50 Hz, 03 off
}

# resolution code by (name, aspect); frame rate code by fps
RESOLUTION_CODES = {('1080p', '16:9'): 10, ('1080p', '4:3'): 98,
                    ('2.7K', '16:9'): 45, ('2.7K', '4:3'): 95,
                    ('4K', '16:9'): 16, ('4K', '4:3'): 103}
FRAME_RATE_CODES = {30: 3, 48: 15, 50: 5, 60: 6, 100: 10, 120: 7}

# telemetry name -> (cmd_set, cmd_id), from the metastreamer telemetry table
TELEMETRY = {
    'battery':      (0x06, 0x1E),   # goggles battery: payload byte 4 = %
    'link_quality': (0x09, 0x08),   # from 0x0E: byte 0 & 0x7F = %
    'recorder':     (0x02, 0x80),   # air unit recorder
    'camera_state': (0x02, 0x81),   # camera state push
}


def read_pkt(name, seq=0, ack=0x40):
    """DUML read packet for one camera setting: cmd_id+1, empty payload, to the air unit."""
    if name not in CAMERA_SETTINGS:
        raise ValueError('unknown camera setting %r (known: %s)'
                         % (name, ', '.join(sorted(CAMERA_SETTINGS))))
    return duml.make_pkt(AIRUNIT, CMDSET_CAMERA, CAMERA_SETTINGS[name] + 1, [], ack, seq)


def write_pkt(name, payload, seq=0, ack=0x40, allow_write=False):
    """DUML write packet for one camera setting.

    Refuses with PermissionError unless allow_write is True — the read-first rule: a write
    to the air unit is only sent when the caller asked for it explicitly.
    """
    if not allow_write:
        raise PermissionError('write refused: pass allow_write/--write explicitly (read-first rule)')
    if name not in CAMERA_SETTINGS:
        raise ValueError('unknown camera setting %r' % name)
    return duml.make_pkt(AIRUNIT, CMDSET_CAMERA, CAMERA_SETTINGS[name], bytes(payload), ack, seq)


def parse_setting_reply(payload):
    """(status_ok, value) from a camera read answer: the first byte is the status (00 = ok)."""
    if not payload:
        return False, b''
    return payload[0] == 0x00, bytes(payload[1:])


def parse_battery(payload):
    """goggles battery % (06:1E, payload byte 4), or None when too short."""
    return payload[4] if len(payload) > 4 else None


def parse_link_quality(payload):
    """video link quality % (09:08 from 0x0E, byte 0 & 0x7F), or None."""
    return (payload[0] & 0x7F) if payload else None


def parse_recorder(payload):
    """air unit recorder (02:80): recording bit, total MB, free MB, seconds left, rec time."""
    if len(payload) < 31:
        return None
    return {'recording': bool(payload[0] & 0x80),
            'total_mb': struct.unpack_from('<I', payload, 5)[0],
            'free_mb': struct.unpack_from('<I', payload, 9)[0],
            'seconds_left': struct.unpack_from('<I', payload, 17)[0],
            'rec_time_s': struct.unpack_from('<H', payload, 29)[0]}


def parse_camera_state(payload):
    """camera state push (02:81): shutter u16 @2, ISO index @5, EV index @6, resolution @13,
    frame rate code @14, exposure mode @20, WB u16 @23."""
    if len(payload) < 25:
        return None
    return {'shutter': struct.unpack_from('<H', payload, 2)[0],
            'iso_index': payload[5], 'ev_index': payload[6],
            'resolution': payload[13], 'fps_code': payload[14],
            'exposure_mode': payload[20],
            'wb': struct.unpack_from('<H', payload, 23)[0]}


_PARSERS = {'battery': parse_battery, 'link_quality': parse_link_quality,
            'recorder': parse_recorder, 'camera_state': parse_camera_state}


def telemetry_from_frames(blob):
    """Parse the known telemetry frames out of raw DUML data (several frames may be back to back)."""
    out = {}
    for _ack, cmd_set, cmd_id, payload in _iter_frames(blob):
        for name, (cs, ci) in TELEMETRY.items():
            if (cmd_set, cmd_id) == (cs, ci) and name in _PARSERS:
                out[name] = _PARSERS[name](payload)
    return out


if __name__ == '__main__':
    p = read_pkt('iso', seq=1)
    body = p[4:-2]
    assert p[0] == 0x55 and body[1] == AIRUNIT and body[5] == CMDSET_CAMERA
    assert body[6] == CAMERA_SETTINGS['iso'] + 1 and body[7:] == b''
    try:
        write_pkt('iso', [0x01, 0x00])
        raise SystemExit('write must be refused without allow_write')
    except PermissionError:
        pass
    w = write_pkt('iso', [0x01, 0x00], allow_write=True)
    assert w[4:-2][6] == CAMERA_SETTINGS['iso'] and w[4:-2][7:] == bytes([0x01, 0x00])
    assert parse_setting_reply(bytes([0x00, 0x05])) == (True, bytes([0x05]))
    assert parse_battery(bytes([0, 0, 0, 0, 87])) == 87
    assert parse_link_quality(bytes([0xDA])) == 0x5A
    print('airunit-ctl self-check OK; read iso =', p.hex())