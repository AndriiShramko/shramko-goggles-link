"""Check the Goggles 2 / Integra path without goggles: a made-up pair of goggles on a made-up USB link.

What runs for real: the launcher's V1 model probe (bridge_goggles2.probe_identity), our transport
(LinkTransport) and goggles-bridge's engine - handshake, simulator mode, packetizing of video.
What is made up: the USB link (it answers like Goggles 2 firmware 01.14 does, per goggles-bridge's
PROTOCOL.md) and ffmpeg (it hands out a few tiny H.264 access units).

    python scripts/simulate_goggles2.py

Needs _upstream/goggles-bridge (scripts/fetch_upstreams.ps1). No pyusb, no ffmpeg, no goggles.
Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
from dataclasses import replace
from pathlib import Path
import queue
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))

import bridge_goggles2 as bridge  # noqa: E402

control, engine, session_mod, usb_transport = bridge.load()

AUD = b'\0\0\0\1\x09\xf0'
IDR = AUD + b'\0\0\0\1\x67\x64\x00\x2a' + b'\0\0\0\1\x68\xee' + b'\0\0\0\1\x65' + b'\x88' * 300


class FakeLink:
    """Goggles 2 control interface: answers heartbeat, identity, and simulator mode only in Virtual Flight."""
    iface, ep_out, label = 4, 0x04, 'fake MI_04'

    def __init__(self, identity=b'E3T ZV900 AC', virtual_flight=True):
        self.identity = identity
        self.virtual_flight = virtual_flight
        self.decoder = control.V1Stream()
        self.incoming = queue.Queue()
        self.video = 0
        self.sim_requests = 0
        self.opened = 0
        self.got_video = threading.Event()

    def open(self):
        self.opened += 1

    def close(self):
        pass

    def write(self, data, timeout_ms=500):
        for req in self.decoder.feed(data):
            cmd = req.command_set, req.command_id
            if cmd == (0x0B, 0x53):
                self.video += 1
                self.got_video.set()
                continue
            payload = b'\0'
            if cmd == (0x00, 0xFF):
                payload += self.identity
            if cmd == (0x0B, 0x1A):
                self.sim_requests += 1
                if not self.virtual_flight:
                    continue           # outside Virtual Flight: no reply at all (PROTOCOL.md)
            resp = replace(req, sender_type=req.receiver_type, sender_id=req.receiver_id,
                           receiver_type=req.sender_type, receiver_id=req.sender_id,
                           is_response=1, ack=2, payload=payload)
            self.incoming.put(resp.serialize())

    def read(self, length=4096, timeout_ms=100):
        try:
            return self.incoming.get(timeout=timeout_ms / 1000)
        except queue.Empty:
            return b''


class FakeGoggles:
    adb_mode = False

    def __init__(self, link):
        self.links = [link]


class FakeOut:
    def __init__(self, stopped):
        self.stopped, self.n = stopped, 0

    def read(self, _size):
        if self.n < 40 and not self.stopped.is_set():
            self.n += 1
            return IDR
        self.stopped.wait(0.05)
        return IDR if not self.stopped.is_set() else b''

    def close(self):
        pass


class FakeFfmpeg:
    pid = 4242

    def __init__(self, *_a, **_k):
        self.stopped = threading.Event()
        self.stdout = FakeOut(self.stopped)

    def poll(self):
        return 0 if self.stopped.is_set() else None

    def terminate(self):
        self.stopped.set()

    def kill(self):
        self.stopped.set()

    def wait(self, timeout=None):
        return 0


def check(name, cond):
    print('%s  %s' % ('PASS' if cond else 'FAIL', name))
    return cond


def main():
    ok = True
    # 1. model probe, read-only
    for ident, want in ((b'E3T ZV900 AC', 'DJI Goggles 2'), (b'E3T ZV901', 'DJI Goggles Integra'),
                        (b'E3T ZV902', None)):
        link = FakeLink(ident)
        got = bridge.probe_identity(FakeGoggles(link), seconds=3)
        ok &= check('probe %s -> %s' % (ident.decode(), bridge.model_for(got)),
                    bridge.model_for(got) == want and link.sim_requests == 0)

    # 2. stream: Virtual Flight closed at first, opened later
    link = FakeLink(virtual_flight=False)
    lines = []
    settings = engine.BridgeSettings(dll=Path(''), ffmpeg=Path('ffmpeg.exe'), encoder='nvenc',
                                     capture='gfxcapture', low_latency=False)

    def open_vf_later():
        threading.Event().wait(6)
        link.virtual_flight = True

    threading.Thread(target=open_vf_later, daemon=True).start()
    with tempfile.TemporaryDirectory() as tmp:
        bridge.run('DJI Goggles 2', 'ffmpeg.exe', tmp, lambda s='': lines.append(s), lambda s: None,
                   lambda s: None, seconds=12, settings=settings, process_factory=FakeFfmpeg,
                   transport_factory=lambda dll: bridge.LinkTransport(dll, write_size=16384,
                                                                       opener=lambda: FakeGoggles(link)))
    text = '\n'.join(lines)
    ok &= check('told to open Virtual Flight while it was closed', 'Virtual Flight is not open' in text)
    ok &= check('simulator mode acknowledged, then video packets sent (%d)' % link.video, link.video > 0)
    ok &= check('READY shown', 'READY' in text)
    print('simulate_goggles2: %s' % ('PASS' if ok else 'FAIL'))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
