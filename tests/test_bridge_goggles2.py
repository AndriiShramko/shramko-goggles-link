"""Experimental Goggles 2 / Integra path (orchestrator/bridge_goggles2.py). No USB, no goggles.

Tests that need goggles-bridge skip when _upstream/goggles-bridge is not fetched (CI does not fetch it).
"""
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import bridge_goggles2 as bridge

ROOT = Path(__file__).resolve().parents[1]
HAVE_BRIDGE = (bridge.UPSTREAM_DIR / 'goggles_bridge').is_dir()
needs_bridge = pytest.mark.skipif(not HAVE_BRIDGE, reason='_upstream/goggles-bridge not fetched')


def _sim():
    spec = importlib.util.spec_from_file_location('simulate_goggles2', ROOT / 'scripts' / 'simulate_goggles2.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_model_for_only_goggles2_and_integra():
    assert bridge.model_for('E3T ZV900 AC') == 'DJI Goggles 2'
    assert bridge.model_for('e3t zv901') == 'DJI Goggles Integra'
    assert bridge.model_for('E3T ZV902') is None
    assert bridge.model_for('E3T ZV300') is None
    assert bridge.model_for(None) is None


def test_two_dji_devices_refused_before_anything_is_sent():
    bridge.check_one_device([object()])
    bridge.check_one_device([])
    with pytest.raises(bridge.Refused) as e:
        bridge.check_one_device([object(), object()])
    assert 'Nothing was sent' in str(e.value)


def test_dji_devices_asks_only_for_2ca3_0020():
    seen = {}

    def finder(**kw):
        seen.update(kw)
        return iter(['dev'])
    assert bridge.dji_devices(finder) == ['dev']
    assert seen == dict(find_all=True, idVendor=0x2CA3, idProduct=0x0020)


def test_wrong_goggles_bridge_commit_refused(monkeypatch, tmp_path):
    (tmp_path / 'goggles_bridge').mkdir()
    monkeypatch.setattr(bridge, 'upstream_commit', lambda root: '0' * 40)
    with pytest.raises(bridge.BridgeMissing) as e:
        bridge.load(tmp_path)
    assert bridge.PINNED_COMMIT[:7] in str(e.value)
    assert str(tmp_path) not in sys.path


def test_frame_limit_matches_goggles_bridge():
    if not HAVE_BRIDGE:
        pytest.skip('_upstream/goggles-bridge not fetched')
    engine = bridge.load()[1]
    assert bridge.MAX_FRAME_BYTES == engine.MAX_FRAME_BYTES


@needs_bridge
def test_guard_counts_video_bytes_and_ignores_control():
    control = bridge.load()[0]
    from goggles_bridge.pc_video import PcVideoPacketizer
    seq = iter(range(1, 10_000))
    wire = b''.join(PcVideoPacketizer().packetize(b'\x00' * 5000, lambda: next(seq)))
    assert bridge.video_frame_bytes(wire, control) == 5000
    assert bridge.video_frame_bytes(control.heartbeat(1).serialize(), control) is None


@needs_bridge
def test_guard_drops_big_frame_resyncs_on_keyframe_and_stops_after_three():
    control, _e, _s, usb_transport = bridge.load()
    from goggles_bridge.pc_video import PcVideoPacketizer
    seq = iter(range(1, 100_000))

    def wire(frame):
        return b''.join(PcVideoPacketizer().packetize(frame, lambda: next(seq)))
    idr = b'\0\0\0\1\x65'
    p_frame = b'\0\0\0\1\x41'
    big = wire(idr + b'\x88' * 60_000)
    small_p = wire(p_frame + b'\x88' * 1000)
    small_idr = wire(idr + b'\x88' * 1000)

    class Inner:
        written = []

        def write(self, data):
            self.written.append(data)

    inner = Inner()
    bridge.GuardedTransport.history = []
    t = bridge.GuardedTransport(inner, control, usb_transport, clock=lambda: 100.0)
    t.write(small_p)
    t.write(big)                    # dropped, session kept (no exception)
    t.write(small_p)                # dropped: references the missing frame
    t.write(small_idr)              # sent: a keyframe that fits
    t.write(small_p)
    hb = control.heartbeat(1).serialize()
    t.write(hb)                     # control packets always pass
    assert inner.written == [small_p, small_idr, small_p, hb]
    t.write(big)
    with pytest.raises(RuntimeError) as e:
        t.write(big)
    assert not isinstance(e.value, usb_transport.UsbTransportError)
    off = bridge.GuardedTransport(inner, control, usb_transport, limit=None)
    off.write(big)
    assert inner.written[-1] == big


def test_frame_guard_on_by_default_on_every_os():
    assert bridge.parse_args([]).frame_guard is True
    assert bridge.parse_args(['--frame-guard']).frame_guard is True
    assert bridge.parse_args(['--no-frame-guard']).frame_guard is False


@needs_bridge
def test_simulated_goggles2_streams_and_goggles3_is_refused():
    sim = _sim()
    assert sim.mac_settings().windows is False      # goggles-bridge itself would not guard these frames
    if os.environ.get('SHRAMKO_FAST_TESTS'):
        pytest.skip('slow simulation skipped')
    assert sim.main() == 0


@needs_bridge
def test_mac_x264_command_caps_every_frame_at_56kb():
    bridge.load()
    from goggles_bridge import engine
    bridge.use_mac_x264(engine)
    s = bridge._settings(engine, ffmpeg=Path('/x/ffmpeg'), fps=100, capture='avfoundation',
                         bitrate_mbps=bridge.MAC_X264_BITRATE)
    cmd = engine.encoder_command(s)
    assert cmd[cmd.index('-c:v') + 1] == 'libx264' and 'h264_videotoolbox' not in cmd
    assert cmd[cmd.index('-preset') + 1] == 'superfast' and cmd[cmd.index('-b:v') + 1] == '20000000'
    assert cmd[cmd.index('-bufsize') + 1] == str(bridge.MAX_FRAME_BYTES * 8)
    assert cmd[cmd.index('-bf') + 1] == '0' and 'ref=1' in cmd[cmd.index('-x264-params') + 1]
    assert 'h264_metadata=aud=insert' in cmd and cmd[-3:] == ['-f', 'avi', 'pipe:1']
    one = engine.encoder_command(s, frames=1)
    assert one[-5:] == ['-frames:v', '1', '-f', 'null', '-']
    sck = bridge._settings(engine, ffmpeg=Path('/x/ffmpeg'), fps=100, capture='screencapturekit')
    assert 'libx264' not in engine.encoder_command(sck)          # other captures keep goggles-bridge's command


@needs_bridge
def test_mac_guard_needs_ffmpeg_and_refuses_screencapturekit(monkeypatch):
    bridge.load()
    from goggles_bridge import engine
    with pytest.raises(bridge.NoPipeline, match='imageio-ffmpeg'):
        bridge._pick_mac(engine, None, None, 100, None, lambda s: None, frame_guard=True)
    with pytest.raises(bridge.NoPipeline, match='no-frame-guard'):
        bridge._pick_mac(engine, '/x/ffmpeg', 'screencapturekit', 100, None, lambda s: None, frame_guard=True)
    monkeypatch.setattr(engine, 'check_encoder', lambda s: None)
    s = bridge._pick_mac(engine, '/x/ffmpeg', None, 100, None, lambda s: None, frame_guard=True)
    assert s.capture == 'avfoundation' and s.bitrate_mbps == bridge.MAC_X264_BITRATE
