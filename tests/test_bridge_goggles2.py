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
def test_guard_refuses_big_frame_and_stops_after_three(monkeypatch):
    control, _e, _s, usb_transport = bridge.load()
    from goggles_bridge.pc_video import PcVideoPacketizer
    seq = iter(range(1, 100_000))
    big = b''.join(PcVideoPacketizer().packetize(b'\x00' * 60_000, lambda: next(seq)))
    small = b''.join(PcVideoPacketizer().packetize(b'\x00' * 1000, lambda: next(seq)))

    class Inner:
        written = []

        def write(self, data):
            self.written.append(data)

    inner = Inner()
    bridge.GuardedTransport.history = []
    t = bridge.GuardedTransport(inner, control, usb_transport, clock=lambda: 100.0)
    t.write(small)
    for _ in range(2):
        with pytest.raises(usb_transport.UsbTransportError):
            t.write(big)
    with pytest.raises(RuntimeError) as e:
        t.write(big)
    assert not isinstance(e.value, usb_transport.UsbTransportError)
    assert inner.written == [small]
    off = bridge.GuardedTransport(inner, control, usb_transport, limit=None)
    off.write(big)
    assert inner.written == [small, big]


@needs_bridge
def test_simulated_goggles2_streams_and_goggles3_is_refused():
    sim = _sim()
    assert sim.mac_settings().windows is False      # goggles-bridge itself would not guard these frames
    if os.environ.get('SHRAMKO_FAST_TESTS'):
        pytest.skip('slow simulation skipped')
    assert sim.main() == 0
