# SPDX-License-Identifier: AGPL-3.0-or-later
"""tinkerglass wire formats, PC side (no protobuf runtime needed).

Two protocols, both from the tinkerglass project (https://github.com/tinkerglass-org/tinkerglass,
AGPL-3.0-or-later, by Zuim); this file is a new implementation from their schemas:

1. The PC Display bridge protocol, version 4 (`mods/pcdisplay/eyepiece-rpc.proto`, defined by
   eyepiece-pc's `contract/eyepiece-rpc.proto`): one protobuf `Envelope` behind a 4-byte
   big-endian length, on the goggles' USB video interface (class ff/54/03). It replaces the
   natartos Eyepiece protocol v1 of ep_protocol.py; the messages map one to one (STREAM became
   Configure, which the bridge acknowledges).

2. The control link (`contract/tinkerglass-control.proto`): `'T' | version 1 | u16le flags |
   u32le length | protobuf`, one message per bulk transfer, on control interface 1 (ff/54/02, the
   PC app's by convention). Only what this program needs: Hello, Launch (start the bridge as a tap
   in the goggles' menu does), Status and ReadFile (the heat/battery pause).

Field numbers are permanent in both schemas. tests/test_tg_wire.py checks every message here
against the official protoc-generated code when grpcio-tools is installed.
"""
import struct

# ---------------------------------------------------------------------------------------------
# protobuf primitives
# ---------------------------------------------------------------------------------------------

_U64 = 0xFFFFFFFFFFFFFFFF


def varint(v):
    """Encode an unsigned (or two's-complement int64) varint."""
    v &= _U64
    out = bytearray()
    while v >= 0x80:
        out.append((v & 0x7F) | 0x80)
        v >>= 7
    out.append(v)
    return bytes(out)


def _key(field, wire):
    return varint((field << 3) | wire)


class Msg:
    """Builder for one protobuf message; proto3 rule: zero/empty/False scalars are omitted."""

    __slots__ = ('parts',)

    def __init__(self):
        self.parts = []

    def uint(self, field, v):
        if v:
            self.parts.append(_key(field, 0) + varint(int(v)))
        return self

    def sint64_raw(self, field, v):
        """int64 (not sint64): negative values are 10-byte two's-complement varints."""
        if v:
            self.parts.append(_key(field, 0) + varint(int(v)))
        return self

    def boolean(self, field, v):
        if v:
            self.parts.append(_key(field, 0) + b'\x01')
        return self

    def raw(self, field, data):
        """A length-delimited field, written even when empty (used for messages and present bytes)."""
        self.parts.append(_key(field, 2) + varint(len(data)))
        self.parts.append(bytes(data))
        return self

    def bytes_(self, field, data):
        return self.raw(field, data) if data else self

    def string(self, field, s):
        return self.bytes_(field, s.encode('utf-8')) if s else self

    def strings(self, field, values):
        for s in values:                         # repeated string: one entry each, empty ones kept
            self.raw(field, s.encode('utf-8'))
        return self

    def message(self, field, m):
        return self.raw(field, m.finish())

    def finish(self):
        return b''.join(self.parts)


class ProtoError(ValueError):
    """A truncated or malformed protobuf message."""


def _read_varint(b, i):
    v = shift = 0
    while True:
        if i >= len(b):
            raise ProtoError('truncated varint')
        byte = b[i]
        i += 1
        v |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return v, i
        shift += 7
        if shift > 63:
            raise ProtoError('varint too long')


def fields(b, floats=()):
    """{field: [values]} of one message. Varints as int, fixed32 as float for `floats` (else int),
    fixed64 as int, length-delimited as bytes. Packed repeated varints stay bytes: see packed()."""
    out = {}
    i, n = 0, len(b)
    while i < n:
        key, i = _read_varint(b, i)
        field, wire = key >> 3, key & 7
        if wire == 0:
            v, i = _read_varint(b, i)
        elif wire == 2:
            ln, i = _read_varint(b, i)
            if i + ln > n:
                raise ProtoError('truncated field %d' % field)
            v = bytes(b[i:i + ln])
            i += ln
        elif wire == 5:
            if i + 4 > n:
                raise ProtoError('truncated fixed32')
            v = struct.unpack_from('<f' if field in floats else '<I', b, i)[0]
            i += 4
        elif wire == 1:
            if i + 8 > n:
                raise ProtoError('truncated fixed64')
            v = struct.unpack_from('<Q', b, i)[0]
            i += 8
        else:
            raise ProtoError('unsupported wire type %d' % wire)
        out.setdefault(field, []).append(v)
    return out


def last(m, field, default=0):
    v = m.get(field)
    return v[-1] if v else default


def text(m, field):
    v = last(m, field, b'')
    return v.decode('utf-8', 'replace') if isinstance(v, (bytes, bytearray)) else ''


def packed(m, field):
    """A repeated varint field, packed (proto3's default) or not."""
    out = []
    for v in m.get(field, []):
        if isinstance(v, (bytes, bytearray)):
            i = 0
            while i < len(v):
                x, i = _read_varint(v, i)
                out.append(x)
        else:
            out.append(v)
    return out


def int64(v):
    """Two's-complement view of a decoded int64 varint."""
    return v - (1 << 64) if v & (1 << 63) else v


# ---------------------------------------------------------------------------------------------
# PC Display bridge protocol, version 4
# ---------------------------------------------------------------------------------------------

EP_VERSION = 4
MAX_RECORD = 4 << 20             # the bridge's largest Envelope
AU_MAX = 1 << 20                 # the decoder's stream buffer (hwdec.c): an AU above it is refused

# Envelope fields (eyepiece-rpc.proto)
T_ID = 1
T_LOG, T_POSE = 32, 33
T_VIDEO, T_PING, T_CONTROL = 50, 51, 52
T_GUI_ALPHA, T_PONG, T_FRAME, T_INFO, T_KEY_REQUEST = 56, 57, 58, 59, 60
T_GUI_ALPHA_ACK, T_PANE_ALPHA, T_PANE_ALPHA_ACK, T_CONFIGURE, T_CONFIGURE_ACK = 62, 63, 64, 65, 66

CODEC_H264, CODEC_HEVC = 0, 1
LAYOUT_MONO, LAYOUT_SBS = 0, 1
OP_RECENTER, OP_QUIT, OP_HEADTRACK = 1, 2, 3

CAP_STEREO = 1
CAP_PANE_BGRA = 4
CAP_PANE_OPAQUE_BGRA = 8
CAP_RECONFIG = 32
CAP_GUI_ALPHA = 64
CAP_PANE_ALPHA = 256

CONFIGURE_READY, CONFIGURE_INVALID, CONFIGURE_FAILED, CONFIGURE_UNSUPPORTED = 0, 1, 2, 3
CONFIGURE_TEXT = {
    CONFIGURE_INVALID: 'the bridge found the stream description invalid',
    CONFIGURE_FAILED: 'the bridge could not open its decoder for the stream',
    CONFIGURE_UNSUPPORTED: ('the bridge is already showing another stream: close PC Display on the goggles '
                            '(Back) and start again'),
}

_LEN = struct.Struct('>I')


def record(envelope):
    """One record: the 4-byte big-endian length, then the Envelope."""
    if not envelope or len(envelope) > MAX_RECORD:
        raise ValueError('bridge record of %d bytes' % len(envelope))
    return _LEN.pack(len(envelope)) + envelope


def _envelope(tag, body, req_id=None):
    e = Msg()
    if req_id is not None:
        e.string(T_ID, str(int(req_id)))    # the bridge wants a canonical uint32 decimal
    return e.raw(tag, body).finish()


def configure_msg(req_id, codec=CODEC_H264, layout=LAYOUT_MONO):
    """The one message that describes the stream (it replaces EP v1's STREAM). The frame size is
    derived on the goggles: the panel size (1920x1080) for a mono full-panel stream."""
    return record(_envelope(T_CONFIGURE, Msg().uint(1, codec).uint(2, layout).finish(), req_id))


def video_msg(access_unit, pts_us, key, codec=CODEC_H264):
    """One Annex-B access unit. Built with a single copy of the AU (it can be ~1 MiB at 100 fps)."""
    au = bytes(access_unit)
    head = Msg().uint(1, pts_us & _U64).uint(2, codec).boolean(3, key).finish()
    body_len = len(head) + len(_key(4, 2)) + len(varint(len(au))) + len(au)
    env_head = _key(T_VIDEO, 2) + varint(body_len)
    env_len = len(env_head) + body_len
    if env_len > MAX_RECORD:
        raise ValueError('access unit of %d bytes is over the bridge record limit' % len(au))
    return b''.join((_LEN.pack(env_len), env_head, head, _key(4, 2), varint(len(au)), au))


def ping_msg(pc_us):
    return record(_envelope(T_PING, Msg().uint(1, pc_us & _U64).finish()))


def control_msg(op, enabled=False):
    return record(_envelope(T_CONTROL, Msg().uint(1, op).boolean(2, enabled).finish()))


def gui_alpha_msg(req_id, alpha):
    """Opacity 0..255 of the goggles' own UI over the picture (needs CAP_GUI_ALPHA)."""
    return record(_envelope(T_GUI_ALPHA, Msg().uint(2, max(0, min(255, int(alpha)))).finish(), req_id))


class RecordReader:
    """Cuts the goggles -> PC byte stream into Envelopes (without the length prefix)."""

    def __init__(self):
        self.buf = bytearray()

    def feed(self, data):
        self.buf.extend(data)
        out = []
        while len(self.buf) >= 4:
            n = _LEN.unpack_from(self.buf, 0)[0]
            if not n or n > MAX_RECORD:
                raise ProtoError('bad bridge record length %d (not a protocol v4 bridge?)' % n)
            if len(self.buf) < 4 + n:
                break
            out.append(bytes(self.buf[4:4 + n]))
            del self.buf[:4 + n]
        return out


def decode(envelope):
    """(kind, data) of one bridge Envelope. The dicts use ep_protocol.py's keys, so the sender's
    stats code reads a v4 bridge exactly as it reads a v1 one."""
    e = fields(envelope)
    req_id = text(e, T_ID)
    for tag, values in e.items():
        if tag == T_ID or not values or not isinstance(values[-1], bytes):
            continue
        v = values[-1]
        if tag == T_POSE:
            m = fields(v, floats=(1, 2, 3))
            return 'pose', dict(t_dev_us=last(m, 4), yaw=float(last(m, 1, 0.0)), pitch=float(last(m, 2, 0.0)),
                                roll=float(last(m, 3, 0.0)), active=int(bool(last(m, 5))), source=last(m, 6))
        if tag == T_PONG:
            m = fields(v)
            return 'pong', dict(t_pc_us=last(m, 1), t_dev_us=last(m, 2))
        if tag == T_FRAME:
            m = fields(v)
            return 'frame', dict(pts=last(m, 1), t_recv=last(m, 2), t_shown=last(m, 3), decode_us=last(m, 4),
                                 convert_us=last(m, 5), queue_depth=last(m, 6), dropped=last(m, 7))
        if tag == T_INFO:
            m = fields(v)
            return 'info', dict(version=last(m, 1), fb_w=last(m, 2), fb_h=last(m, 3), decoder=last(m, 4),
                                headtrack=last(m, 5), flags=last(m, 6))
        if tag == T_LOG:
            return 'log', text(fields(v), 1)
        if tag in (T_CONFIGURE_ACK, T_GUI_ALPHA_ACK, T_PANE_ALPHA_ACK):
            kind = 'configure_ack' if tag == T_CONFIGURE_ACK else 'ack'
            return kind, dict(id=req_id, status=last(fields(v), 2), tag=tag)
        if tag == T_KEY_REQUEST:
            return 'key_request', dict(reason=last(fields(v), 1))
        return 'unknown', dict(tag=tag)
    return 'unknown', dict(tag=0)


# ---------------------------------------------------------------------------------------------
# Control link (tinkerglass-control.proto, protocol 1)
# ---------------------------------------------------------------------------------------------

FRAME_MAGIC = 0x54               # 'T'
FRAME_VERSION = 1
PAYLOAD_MAX = 16 * 1024          # contract/device.json limits.link_payload_max
FILE_CHUNK = 12 * 1024           # ReadFile/WriteFile piece limit
LAUNCH_READY_MAX_MS = 15000      # limits.link_ready_max_ms
_FRAME = struct.Struct('<BBHI')

PROTOCOL_V1 = 1
ROLE_WEB_APP, ROLE_PC_APP, ROLE_CLI = 1, 2, 3

CAPABILITY = {1: 'launch', 2: 'status', 3: 'config', 4: 'files', 5: 'events', 6: 'reload', 7: 'schema'}
CODE = {0: 'OK', 1: 'UNKNOWN_REQUEST', 2: 'INVALID', 3: 'NOT_INSTALLED', 4: 'NO_UI', 5: 'ALREADY_RUNNING',
        6: 'FAILED', 7: 'TIMEOUT', 8: 'DENIED', 9: 'NOT_FOUND', 10: 'IO'}
CODE_OK, CODE_ALREADY_RUNNING = 0, 5


def control_frame(payload):
    if len(payload) > PAYLOAD_MAX:
        raise ValueError('control message of %d bytes is too large' % len(payload))
    return _FRAME.pack(FRAME_MAGIC, FRAME_VERSION, 0, len(payload)) + payload


def hello_frame(client, role=ROLE_PC_APP):
    hello = Msg().uint(1, role).uint(2, PROTOCOL_V1).string(3, client)
    return control_frame(Msg().message(1, hello).finish())


def _request(req_id, field, body):
    req = Msg().uint(1, req_id).raw(field, body.finish())
    return control_frame(Msg().message(2, req).finish())


def launch_frame(req_id, entry, args=(), replace=False, ready_timeout_ms=0):
    for a in args:
        if not a or any(c.isspace() for c in a):
            raise ValueError('launch argument %r: no whitespace inside an argument' % a)
    if len(args) > 12:
        raise ValueError('at most 12 launch arguments')
    body = (Msg().string(1, entry).strings(2, list(args)).boolean(3, replace)
            .uint(4, min(int(ready_timeout_ms), LAUNCH_READY_MAX_MS)))
    return _request(req_id, 2, body)


def status_frame(req_id):
    return _request(req_id, 3, Msg())


def read_file_frame(req_id, path, offset=0, length=FILE_CHUNK):
    body = Msg().string(1, path).sint64_raw(2, offset).uint(3, min(int(length), FILE_CHUNK))
    return _request(req_id, 6, body)


class FrameReader:
    """Joins bulk transfers into control frames; drops what is not one (as host/core's FrameReader)."""

    def __init__(self):
        self.buf = bytearray()

    def feed(self, data):
        self.buf.extend(data)
        out = []
        while True:
            if self.buf and self.buf[0] != FRAME_MAGIC:
                self.buf.clear()
                break
            if len(self.buf) < _FRAME.size:
                break
            _magic, version, flags, n = _FRAME.unpack_from(self.buf, 0)
            if version != FRAME_VERSION or flags or n > PAYLOAD_MAX:
                self.buf.clear()
                break
            if len(self.buf) < _FRAME.size + n:
                break
            out.append(bytes(self.buf[_FRAME.size:_FRAME.size + n]))
            del self.buf[:_FRAME.size + n]
        return out


def _app(b):
    m = fields(b)
    return dict(entry=text(m, 1), label=text(m, 2), pid=last(m, 3), ready=bool(last(m, 4)))


def _sub(m, field):
    """A sub-message field's bytes, or None (absent, or not length-delimited: a malformed message)."""
    v = last(m, field, None)
    return v if isinstance(v, (bytes, bytearray)) else None


def decode_server(payload):
    """(kind, data) of one ServerMessage: 'welcome', 'response' or 'event'; 'unknown' for anything else,
    a malformed message included (a reader never fails on what the other side sent)."""
    try:
        m = fields(payload)
        if _sub(m, 1) is not None:
            w = fields(_sub(m, 1))
            return 'welcome', dict(protocol=last(w, 1), version=text(w, 2), interface=last(w, 3),
                                   capabilities=[CAPABILITY.get(c, c) for c in packed(w, 4)])
        if _sub(m, 2) is not None:
            r = fields(_sub(m, 2))
            res = dict(id=last(r, 1), code=last(r, 2), message=text(r, 3), body=None)
            res['code_name'] = CODE.get(res['code'], str(res['code']))
            if _sub(r, 4) is not None:
                b = fields(_sub(r, 4))
                res['body'] = ('launch', dict(pid=last(b, 1), ready=bool(last(b, 2))))
            elif _sub(r, 5) is not None:
                b = fields(_sub(r, 5))
                res['body'] = ('status', dict(version=text(b, 1), session=text(b, 2), healthy=bool(last(b, 3)),
                                              apps=[_app(a) for a in b.get(4, [])], tgd=text(b, 5)))
            elif _sub(r, 8) is not None:
                b = fields(_sub(r, 8))
                res['body'] = ('file', dict(exists=bool(last(b, 1)), size=last(b, 2), offset=last(b, 3),
                                            data=last(b, 4, b'')))
            return 'response', res
        if _sub(m, 3) is not None:
            ev = fields(_sub(m, 3))
            name = {1: 'status', 2: 'config', 3: 'closing'}.get(next(iter(ev), 0), 'unknown')
            return 'event', dict(topic=name)
    except ProtoError:
        pass
    return 'unknown', {}
