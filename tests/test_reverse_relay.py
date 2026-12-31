"""Unit tests for eyepiece-pc/reverse_relay.py — the TCP dual-listener relay of the N3 one-command video path.

The relay is koderkolyok's (ported in 6c7600be, given its start_relay() API in 9a505e54; documented as the PC side
of the 0002 live-video bridge in goggles-mods/patches-n3/README.md). On an N3 under Enforcing SELinux the inbound
`adb forward` / RNDIS path can time out, so `eyepiece_bridge -R` connects OUT over `adb reverse tcp:19000` to
127.0.0.1:19000 on the PC, and the relay pipes that to the sender `eyepiece_pc.py` on 127.0.0.1:19001.

No goggles, no adb, no real screen: both ends are local sockets in this process.
Run: python -X utf8 -m pytest tests/test_reverse_relay.py
"""
import os
import socket
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'eyepiece-pc'))

import reverse_relay  # noqa: E402


def _free_port():
    """An ephemeral port that is free right now (the relay binds the ports it is given)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_relay_pipes_a_picture_both_ways_and_ends_cleanly():
    """The whole point of the relay: bytes sent by the goggles side arrive at the sender and back, and when both
    ends close the relay finishes on its own (RELAY_DONE) and its serve thread is not left running."""
    dev_port, pc_port = _free_port(), _free_port()
    logs = []
    serve, s_dev, s_pc = reverse_relay.start_relay(dev_port, pc_port, log_fn=logs.append)
    dev = pc = None
    try:
        dev = socket.create_connection(('127.0.0.1', dev_port), timeout=5)   # what `eyepiece_bridge -R` reaches
        pc = socket.create_connection(('127.0.0.1', pc_port), timeout=5)     # what `eyepiece_pc.py` reaches
        time.sleep(0.1)                        # let the serve thread reach its pipe threads
        dev.sendall(b'picture-bytes-dev')
        assert pc.recv(65536) == b'picture-bytes-dev', 'goggles side -> sender failed'
        pc.sendall(b'ack-bytes-pc')
        assert dev.recv(65536) == b'ack-bytes-pc', 'sender -> goggles side failed'
    finally:
        if dev is not None:
            dev.close()
        if pc is not None:
            pc.close()
        serve.join(timeout=5)
        for s in (s_dev, s_pc):
            s.close()
    assert not serve.is_alive(), 'the serve thread outlived the test'
    assert any('RELAY_DONE' in line for line in logs), logs


def test_ready_file_appears_when_the_bridge_connects(tmp_path):
    """The N3 one-command path waits on the ready file to know the bridge has connected out (start_relay writes it
    after the first, dev-side accept and before it waits for the sender)."""
    dev_port, pc_port = _free_port(), _free_port()
    ready = tmp_path / 'relay-ready'
    serve, s_dev, s_pc = reverse_relay.start_relay(dev_port, pc_port, log_fn=lambda _m: None, ready_file=ready)
    dev = None
    try:
        assert not ready.exists()
        dev = socket.create_connection(('127.0.0.1', dev_port), timeout=5)
        for _ in range(100):
            if ready.exists():
                break
            time.sleep(0.02)
        assert ready.exists(), 'the ready file was not written when the bridge connected'
        assert ready.read_text(encoding='utf-8') == '1'
    finally:
        if dev is not None:
            dev.close()
        for s in (s_dev, s_pc):
            s.close()
        serve.join(timeout=5)


def test_start_relay_binds_both_listeners_before_it_returns():
    """start_relay() binds dev and pc up front (it raises OSError if either is taken) and only then serves, so the
    caller never races the bind: right after it returns, both ports already accept a connection."""
    dev_port, pc_port = _free_port(), _free_port()
    serve, s_dev, s_pc = reverse_relay.start_relay(dev_port, pc_port, log_fn=lambda _m: None)
    try:
        for port in (dev_port, pc_port):
            s = socket.create_connection(('127.0.0.1', port), timeout=5)   # must not raise: both are listening
            s.close()
    finally:
        for s in (s_dev, s_pc):
            s.close()
        serve.join(timeout=5)