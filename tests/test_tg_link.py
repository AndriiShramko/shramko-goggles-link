"""tinkerglass mode: goggles_link (handshake, reader, control link) and session() against a fake PC Display bridge.

The fake (tests/fake_tg_bridge.py) answers like pcdisplay_bridge protocol v4 on loopback TCP
(TG_PIPE_TCP), the control link is an in-memory pipe, the encoder is tests/fake_ffmpeg_d1.py. No device.
"""
import socket
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import eyepiece_pc as ep_pc
import ep_protocol as ep
import goggles_link as gl
import tg_wire as tg
from fake_tg_bridge import FakeControlPipe, FakeTgBridge

FAKE_FFMPEG = str(Path(__file__).resolve().parent / 'fake_ffmpeg_d1.py')


@pytest.fixture
def bridge(monkeypatch):
    made = []

    def make(**kw):
        b = FakeTgBridge(**kw)
        b.start()
        made.append(b)
        monkeypatch.setenv('TG_PIPE_TCP', '127.0.0.1:%d' % b.port)
        return b
    yield make
    for b in made:
        b.close()


def _wait(cond, s=3.0):
    end = time.monotonic() + s
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return cond()


# ---- handshake --------------------------------------------------------------------------------

def test_handshake_pings_waits_for_info_and_the_configure_ack(bridge):
    b = bridge()
    lines = []
    link = gl.open_tinkerglass(log=lines.append)
    try:
        assert link.info['version'] == 4 and link.info['fb_w'] == 1920 and link.info['decoder'] == 2
        kinds = b.kinds()
        assert kinds[0] == 'ping'                         # the first record opens the bridge's USB session
        assert ('configure', (0, 0, '1')) in b.seen       # H.264, mono, canonical id "1"
        assert 'video' not in kinds
        assert any('bridge protocol v4' in ln for ln in lines)
        assert gl.bridge_info()['version'] == 4
    finally:
        link.close()
    assert _wait(lambda: ('control', (tg.OP_QUIT, False)) in b.seen)    # close() asks the -1 bridge to exit


def test_another_protocol_version_is_refused_for_good(bridge):
    bridge(version=3)
    with pytest.raises(gl.TinkerglassError) as e:
        gl.open_tinkerglass(log=lambda s: None)
    assert e.value.permanent and 'protocol 3' in str(e.value) and 'update tinkerglass' in str(e.value)


def test_a_refused_configure_names_the_reason(bridge):
    bridge(configure_status=tg.CONFIGURE_UNSUPPORTED)
    with pytest.raises(gl.TinkerglassError) as e:
        gl.open_tinkerglass(log=lambda s: None)
    assert e.value.permanent and 'already showing another stream' in str(e.value)


def test_a_silent_bridge_times_out(bridge, monkeypatch):
    monkeypatch.setattr(gl, 'HANDSHAKE_S', 0.6)
    bridge(silent=True)
    with pytest.raises(gl.TinkerglassError) as e:
        gl.open_tinkerglass(log=lambda s: None)
    assert not e.value.permanent and 'did not answer' in str(e.value)


# ---- the reader hands reader_loop EP-shaped events -------------------------------------------

def test_reader_loop_reads_a_v4_bridge_like_a_v1_one(bridge):
    bridge()
    link = gl.open_tinkerglass(log=lambda s: None)
    stats = dict(window=ep_pc.FrameWindow(), shown=0, dropped=0, decode_us=0, pose=None, info=None,
                 goggles_log=[], latency=None, lat_lock=threading.Lock())
    poses = []
    stop = threading.Event()
    t = threading.Thread(target=ep_pc.reader_loop,
                         args=(link, stats, SimpleNamespace(send=poses.append), stop, None), daemon=True)
    t.start()
    try:
        link.sendall(gl.TgProto.ctrl_msg(gl.TgProto.EP_OP_HEADTRACK, 1))
        for i in range(5):
            link.sendall(gl.TgProto.video_msg(b'\x00\x00\x00\x01\x65' + b'\x88' * 50, 1000 + i, i == 0))
        assert _wait(lambda: stats['shown'] >= 5 and len(poses) >= 3)
        assert stats['decode_us'] == 2500
        pose = stats['pose']
        assert (pose['yaw'], pose['pitch'], pose['roll'], pose['source']) == (12.5, -3.0, 1.25, 3)
        assert poses[-1]['yaw'] == 12.5                    # what opentrack gets
        assert gl.TgProto.stream_msg(1920, 1080, 100) == b''   # configured in the handshake already
    finally:
        stop.set()
        link.close()
        t.join(2)


def test_send_video_logs_and_writes_a_v4_record():
    """send_video (the frame log of #64) with the tinkerglass message functions: one record, sizes as written."""
    sent, lines = [], []
    sock = SimpleNamespace(sendall=sent.append)
    au = b'\x00\x00\x00\x01\x65' + b'\x88' * 300
    ep_pc.send_video(sock, au, 1234, True, lines.append, proto=gl.TgProto)
    assert len(sent) == 1 and tg.RecordReader().feed(sent[0])
    kind, _ = tg.decode(sent[0][4:])
    assert kind == 'unknown'                                     # PC -> goggles: a Video, not a bridge event
    assert tg.fields(sent[0][4:]).get(tg.T_VIDEO)
    assert 'au_bytes=%d payload_bytes=%d wire_bytes=%d' % (len(au), len(sent[0]) - 4, len(sent[0])) in lines[0]
    ep_pc.send_video(sock, au, 1234, True)                       # default: EP v1, as before
    assert sent[1] == ep.video_msg(au, 1234, True)


def test_back_on_the_goggles_is_recognised(bridge):
    bridge(back_after_frames=2)
    link = gl.open_tinkerglass(log=lambda s: None)
    stats = dict(window=ep_pc.FrameWindow(), shown=0, dropped=0, decode_us=0, pose=None, info=None,
                 goggles_log=[], latency=None, lat_lock=threading.Lock(), lost=False)
    stop = threading.Event()
    t = threading.Thread(target=ep_pc.reader_loop, args=(link, stats, SimpleNamespace(send=lambda p: None),
                                                         stop, None), daemon=True)
    t.start()
    for i in range(3):
        link.sendall(gl.TgProto.video_msg(b'\x00\x00\x00\x01\x65\x88', i + 1, i == 0))
    t.join(3)
    link.close()
    assert stats['lost'] and gl.back_pressed()
    assert any('Back clicked' in ln for ln in stats['goggles_log'])


# ---- control link -----------------------------------------------------------------------------

def test_control_hello_launch_status_and_files():
    pipe = FakeControlPipe(junk_first=True, files={'/sys/class/thermal/thermal_zone0/temp': b'41000\n'})
    c = gl.ControlClient('shramko-goggles-link test', opener=lambda: pipe)
    r = c.launch('pcdisplay', ['-1'], replace=True, ready_timeout_ms=10000)
    assert r == dict(pid=4242, ready=True, code='OK')
    assert pipe.requests[0] == ('hello', tg.ROLE_PC_APP, 'shramko-goggles-link test')
    assert pipe.requests[1] == ('launch', 'pcdisplay', ['-1'], True, 10000)
    assert c.welcome['capabilities'] == ['launch', 'status', 'files']
    st = c.status()
    assert st['healthy'] and gl.battery(st) == dict(soc=64, charging=False, temp_c10=310)
    assert c.read_file('/sys/class/thermal/thermal_zone0/temp')['data'] == b'41000\n'
    assert c.read_file('/sys/class/thermal/thermal_zone9/temp') is None
    assert [r[0] for r in pipe.requests].count('hello') == 1       # one Hello per connection


def test_launch_of_a_missing_mod_is_a_permanent_refusal():
    c = gl.ControlClient(opener=lambda: FakeControlPipe(launch_code=3))
    with pytest.raises(gl.TinkerglassError) as e:
        c.launch('pcdisplay', ['-1'])
    assert e.value.permanent and 'not installed' in str(e.value)
    c = gl.ControlClient(opener=lambda: FakeControlPipe(launch_code=4))
    with pytest.raises(gl.TinkerglassError) as e:
        c.launch('pcdisplay', ['-1'])
    assert not e.value.permanent and 'not running' in str(e.value)


# ---- session(): the product's stream loop over the tinkerglass link ---------------------------

def _session_args(**kw):
    lines = []
    a = SimpleNamespace(source='desktop', mbit=40, display=0, keyframe_seconds=1, frames=0,
                        host='127.0.0.1', port=1, transport='tinkerglass', headtrack=True, opentrack_port=0,
                        blind_seconds=1e9, on_stats=lines.append, on_goggles_log=lambda s: None,
                        on_picture=lambda *a: lines.append('PICTURE'), on_link_log=lines.append, quiet=True)
    a.__dict__.update(kw)
    return a, lines


def test_session_streams_to_a_v4_bridge(bridge, monkeypatch):
    monkeypatch.setattr(ep_pc, 'encoder_command', lambda *a, **k: [sys.executable, FAKE_FFMPEG, 'gop'])
    monkeypatch.setattr(ep_pc, 'PING_S', 0.02)                  # enough PONGs for the clock fit in 2.5 s
    b = bridge(shown_delay_us=9000)
    args, lines = _session_args(latprobe=2.5, latprobe_deadline=None)
    r = ep_pc.session(args, 'ffmpeg', 'ddagrab', 'h264_nvenc', 100)
    assert r['reason'] == 'probe done', (r, lines[-5:])
    assert r['sent'] >= 150 and r['shown'] >= 150, r
    assert 'PICTURE' in lines                                   # 30 frames shown: the READY line
    vids = [d for k, d in b.seen if k == 'video']
    assert vids[0][1] is True                                    # the first picture is a keyframe
    assert ('control', (tg.OP_HEADTRACK, True)) in b.seen
    assert _wait(lambda: ('control', (tg.OP_QUIT, False)) in b.seen)   # the end lets the bridge go
    assert b.dropped_for is None, b.dropped_for                  # never a Video before the acknowledgement
    assert r.get('lat_c_p95_ms') is not None and 8.0 <= r['lat_c_p95_ms'] <= 10.5, r


def test_session_maps_a_missing_mod_to_receiver_refused(monkeypatch):
    monkeypatch.delenv('TG_PIPE_TCP', raising=False)

    def refuse(log=print, codec=0):
        raise gl.TinkerglassError('the PC Display mod is not installed on the goggles', permanent=True)
    monkeypatch.setattr(gl, 'open_tinkerglass', refuse)
    args, _ = _session_args()
    with pytest.raises(ep_pc.ReceiverRefused):
        ep_pc.session(args, 'ffmpeg', 'ddagrab', 'h264_nvenc', 100)


def test_session_maps_goggles_out_of_the_usb_mode_to_goggles_lost(monkeypatch):
    import tg_usb

    def gone(log=print, codec=0):
        raise tg_usb.NotInTinkerglassMode("the goggles' tinkerglass control 1 is not on USB")
    monkeypatch.setattr(gl, 'open_tinkerglass', gone)
    args, _ = _session_args()
    with pytest.raises(ep_pc.GogglesLost):
        ep_pc.session(args, 'ffmpeg', 'ddagrab', 'h264_nvenc', 100)


def test_the_eyepiece_transport_still_speaks_ep_v1(monkeypatch):
    """--transport eyepiece (the default): the old TCP connection and ep_protocol bytes, unchanged."""
    monkeypatch.setattr(ep_pc, 'encoder_command', lambda *a, **k: [sys.executable, FAKE_FFMPEG, 'gop'])
    srv = socket.socket()
    srv.bind(('127.0.0.1', 0))
    srv.listen(1)
    got = bytearray()

    def serve():
        c, _ = srv.accept()
        c.settimeout(3)
        with c:
            try:
                while len(got) < 2000:
                    d = c.recv(1 << 16)
                    if not d:
                        break
                    got.extend(d)
            except OSError:
                pass
    t = threading.Thread(target=serve, daemon=True)
    t.start()
    args, _ = _session_args(transport='eyepiece', port=srv.getsockname()[1], frames=0, latprobe=0.6,
                            latprobe_deadline=None)
    try:
        ep_pc.session(args, 'ffmpeg', 'ddagrab', 'h264_nvenc', 100)
    finally:
        t.join(3)
        srv.close()
    msgs = ep.Reader().feed(bytes(got))       # direction PC -> goggles parses with the same framing
    assert msgs[0][0] == ep.EP_STREAM and msgs[1][0] == ep.EP_CTRL
