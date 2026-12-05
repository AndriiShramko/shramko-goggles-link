"""tinkerglass mode: eyepiece-pc/tg_wire.py against the official protoc code of tinkerglass' schemas.

contract/tinkerglass/*.proto are pinned copies (contract/tinkerglass/README.md). Every message this program
writes is parsed by the generated code, and every message it reads is written by it, so a wrong field
number, wire type or proto3 default shows here and not on the goggles. Without grpcio-tools only the
self-contained checks run.
"""
import importlib
import os
import struct
import subprocess
import sys

import pytest

import tg_wire as tg

_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CONTRACT = os.path.join(_REPO, 'contract', 'tinkerglass')


@pytest.fixture(scope='module')
def pb(tmp_path_factory):
    pytest.importorskip('grpc_tools')
    pytest.importorskip('google.protobuf')
    out = tmp_path_factory.mktemp('pb')
    r = subprocess.run([sys.executable, '-m', 'grpc_tools.protoc', '-I', _CONTRACT, '--python_out', str(out),
                        'eyepiece-rpc.proto', 'tinkerglass-control.proto'], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    sys.path.insert(0, str(out))
    try:
        rpc = importlib.import_module('eyepiece_rpc_pb2')
        ctl = importlib.import_module('tinkerglass_control_pb2')
    finally:
        sys.path.remove(str(out))
    return rpc, ctl


def _unrecord(rec):
    n = struct.unpack('>I', rec[:4])[0]
    assert n == len(rec) - 4
    return rec[4:]


def _record(env):
    return struct.pack('>I', len(env)) + env


# ---- bridge protocol v4: PC -> goggles ------------------------------------------------------

def test_configure_parses_as_the_bridge_expects(pb):
    rpc, _ = pb
    e = rpc.Envelope.FromString(_unrecord(tg.configure_msg(1, tg.CODEC_H264)))
    assert e.WhichOneof('message') == 'configure'
    assert e.id == '1' and e.configure.codec == 0 and e.configure.layout == 0
    assert not e.configure.HasField('pane')        # no pane: the panel-wide VIDEO0 plane
    e = rpc.Envelope.FromString(_unrecord(tg.configure_msg(4294967295, tg.CODEC_HEVC, tg.LAYOUT_SBS)))
    assert e.id == '4294967295' and e.configure.codec == 1 and e.configure.layout == 1


def test_video_parses_with_every_field_and_a_1_mib_au(pb):
    rpc, _ = pb
    for au, key, pts in ((b'\x00\x00\x00\x01\x09\x10' + b'\x65' * 300, True, 123_456_789_012),
                         (bytes(range(256)) * 4096, False, (1 << 64) - 5)):        # 1 MiB, largest pts
        rec = tg.video_msg(au, pts, key, tg.CODEC_H264)
        e = rpc.Envelope.FromString(_unrecord(rec))
        assert e.WhichOneof('message') == 'video'
        assert e.video.pts_us == pts and e.video.codec == 0 and e.video.key == key
        assert e.video.access_unit == au
        # byte-identical to what protoc writes: the bridge's nanopb reads either
        assert _unrecord(rec) == rpc.Envelope(video=rpc.Video(pts_us=pts, codec=0, key=key,
                                                               access_unit=au)).SerializeToString()


def test_ping_control_gui_alpha(pb):
    rpc, _ = pb
    e = rpc.Envelope.FromString(_unrecord(tg.ping_msg(987654321)))
    assert e.WhichOneof('message') == 'ping' and e.ping.pc_us == 987654321
    for op, on in ((tg.OP_HEADTRACK, True), (tg.OP_HEADTRACK, False), (tg.OP_RECENTER, False), (tg.OP_QUIT, False)):
        e = rpc.Envelope.FromString(_unrecord(tg.control_msg(op, on)))
        assert e.WhichOneof('message') == 'control'
        assert e.control.operation == op and e.control.enabled == on
    e = rpc.Envelope.FromString(_unrecord(tg.gui_alpha_msg(7, 300)))
    assert e.WhichOneof('message') == 'gui_alpha' and e.id == '7' and e.gui_alpha.alpha == 255


# ---- bridge protocol v4: goggles -> PC ------------------------------------------------------

def _decode(rpc, **kw):
    return tg.decode(rpc.Envelope(**kw).SerializeToString())


def test_bridge_messages_decode_to_ep_protocol_keys(pb):
    rpc, _ = pb
    kind, d = _decode(rpc, info=rpc.Info(version=4, framebuffer_width=1920, framebuffer_height=1080, decoder=2,
                                         headtrack=1, flags=64 | 1))
    assert kind == 'info' and d == dict(version=4, fb_w=1920, fb_h=1080, decoder=2, headtrack=1, flags=65)
    kind, d = _decode(rpc, pose=rpc.Pose(yaw=-12.5, pitch=3.25, roll=0.5, device_us=1 << 40, active=True, source=3))
    assert kind == 'pose'
    assert d == dict(t_dev_us=1 << 40, yaw=-12.5, pitch=3.25, roll=0.5, active=1, source=3)
    kind, d = _decode(rpc, pong=rpc.Pong(pc_us=11, device_us=22))
    assert (kind, d) == ('pong', dict(t_pc_us=11, t_dev_us=22))
    kind, d = _decode(rpc, frame=rpc.Frame(pts_us=5, received_us=6, shown_us=7, decode_us=8, convert_us=9,
                                           queue_depth=2, dropped=3))
    assert (kind, d) == ('frame', dict(pts=5, t_recv=6, t_shown=7, decode_us=8, convert_us=9, queue_depth=2,
                                       dropped=3))
    assert _decode(rpc, log=rpc.Log(line='Back clicked → exiting')) == ('log', 'Back clicked → exiting')
    kind, d = tg.decode(rpc.Envelope(id='1', configure_ack=rpc.Acknowledgement(status=3)).SerializeToString())
    assert kind == 'configure_ack' and d['id'] == '1' and d['status'] == 3
    kind, d = tg.decode(rpc.Envelope(id='1', configure_ack=rpc.Acknowledgement(status=0)).SerializeToString())
    assert kind == 'configure_ack' and d['status'] == 0       # status 0: the empty message, still recognised
    kind, d = _decode(rpc, pose=rpc.Pose())                    # every field at its default
    assert kind == 'pose' and d['yaw'] == 0.0 and d['active'] == 0


def test_record_reader_cuts_a_stream_split_anywhere():
    recs = [tg.ping_msg(i) for i in range(1, 6)] + [tg.video_msg(b'\x01' * 70000, 9, True)]
    stream = b''.join(recs)
    for step in (1, 3, 4, 7, 4096, len(stream)):
        rr, got = tg.RecordReader(), []
        for i in range(0, len(stream), step):
            got += rr.feed(stream[i:i + step])
        assert got == [r[4:] for r in recs]
    with pytest.raises(tg.ProtoError):
        tg.RecordReader().feed(b'\x00\x00\x00\x00')                 # zero length
    with pytest.raises(tg.ProtoError):
        tg.RecordReader().feed(struct.pack('>I', tg.MAX_RECORD + 1))


def test_an_au_over_the_record_limit_is_refused_before_sending():
    with pytest.raises(ValueError):
        tg.video_msg(b'\x00' * (tg.MAX_RECORD + 1), 1, True)


# ---- control link ---------------------------------------------------------------------------

def _payload(frame):
    got = tg.FrameReader().feed(frame)
    assert len(got) == 1
    assert frame[:2] == b'T\x01' and struct.unpack('<H', frame[2:4])[0] == 0
    return got[0]


def test_hello_and_requests_parse_as_core_link_expects(pb):
    _, ctl = pb
    m = ctl.ClientMessage.FromString(_payload(tg.hello_frame('shramko-goggles-link 1.5.1')))
    assert m.WhichOneof('body') == 'hello'
    assert m.hello.role == ctl.ROLE_PC_APP and m.hello.protocol == 1
    assert m.hello.client == 'shramko-goggles-link 1.5.1'
    m = ctl.ClientMessage.FromString(_payload(tg.launch_frame(9, 'pcdisplay', ['-1'], True, 10000)))
    assert m.WhichOneof('body') == 'request' and m.request.id == 9
    assert m.request.WhichOneof('body') == 'launch'
    ln = m.request.launch
    assert (ln.entry, list(ln.args), ln.replace, ln.ready_timeout_ms) == ('pcdisplay', ['-1'], True, 10000)
    m = ctl.ClientMessage.FromString(_payload(tg.launch_frame(2, 'pcdisplay', [], False, 99999)))
    assert m.request.launch.ready_timeout_ms == tg.LAUNCH_READY_MAX_MS        # capped as the server caps it
    m = ctl.ClientMessage.FromString(_payload(tg.status_frame(3)))
    assert m.request.WhichOneof('body') == 'status' and m.request.id == 3
    m = ctl.ClientMessage.FromString(_payload(tg.read_file_frame(4, '/sys/class/thermal/thermal_zone0/temp')))
    rf = m.request.read_file
    assert m.request.WhichOneof('body') == 'read_file' and rf.path.endswith('zone0/temp') and rf.length == tg.FILE_CHUNK
    m = ctl.ClientMessage.FromString(_payload(tg.read_file_frame(5, '/x', -8192, 100)))
    assert m.request.read_file.offset == -8192                 # int64: two's complement varint


def test_launch_arguments_are_checked_like_core_link():
    with pytest.raises(ValueError):
        tg.launch_frame(1, 'pcdisplay', ['-1 -b'])
    with pytest.raises(ValueError):
        tg.launch_frame(1, 'pcdisplay', ['-x'] * 13)


def test_server_messages_decode(pb):
    _, ctl = pb
    w = ctl.ServerMessage(welcome=ctl.Welcome(protocol=1, version='0.9.0', interface=1,
                                              capabilities=[ctl.CAPABILITY_LAUNCH, ctl.CAPABILITY_STATUS,
                                                            ctl.CAPABILITY_FILES]))
    kind, d = tg.decode_server(w.SerializeToString())
    assert kind == 'welcome' and d['version'] == '0.9.0' and d['interface'] == 1
    assert d['capabilities'] == ['launch', 'status', 'files']
    r = ctl.ServerMessage(response=ctl.Response(id=9, code=ctl.CODE_OK, launch=ctl.Launched(pid=321, ready=True)))
    kind, d = tg.decode_server(r.SerializeToString())
    assert kind == 'response' and d['id'] == 9 and d['code_name'] == 'OK'
    assert d['body'] == ('launch', dict(pid=321, ready=True))
    r = ctl.ServerMessage(response=ctl.Response(id=10, code=ctl.CODE_NOT_INSTALLED, message='no app entry'))
    kind, d = tg.decode_server(r.SerializeToString())
    assert d['code_name'] == 'NOT_INSTALLED' and d['message'] == 'no app entry' and d['body'] is None
    st = ctl.Status(version='0.9.0', session='boot', healthy=True, tgd='{"battery":null}',
                    apps=[ctl.App(entry='pcdisplay', label='PC Display', pid=12, ready=True)])
    kind, d = tg.decode_server(ctl.ServerMessage(response=ctl.Response(id=11, status=st)).SerializeToString())
    assert d['body'][0] == 'status' and d['body'][1]['healthy'] and d['body'][1]['tgd'] == '{"battery":null}'
    assert d['body'][1]['apps'] == [dict(entry='pcdisplay', label='PC Display', pid=12, ready=True)]
    fd = ctl.FileData(exists=True, size=6, offset=0, data=b'41000\n')
    kind, d = tg.decode_server(ctl.ServerMessage(response=ctl.Response(id=12, file=fd)).SerializeToString())
    assert d['body'] == ('file', dict(exists=True, size=6, offset=0, data=b'41000\n'))
    kind, d = tg.decode_server(ctl.ServerMessage(event=ctl.Event(closing=ctl.Closing())).SerializeToString())
    assert (kind, d) == ('event', dict(topic='closing'))


def test_frame_reader_joins_pieces_and_drops_foreign_bytes():
    f1, f2 = tg.hello_frame('a'), tg.status_frame(1)
    fr = tg.FrameReader()
    got = []
    for b in f1 + f2:
        got += fr.feed(bytes([b]))
    assert got == [f1[8:], f2[8:]]
    assert tg.FrameReader().feed(b'X' + f1) == []                       # not a frame: dropped
    bad = bytearray(f1)
    bad[1] = 2                                                          # another frame version
    assert tg.FrameReader().feed(bytes(bad)) == []
