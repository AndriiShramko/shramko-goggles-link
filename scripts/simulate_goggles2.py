"""Check the Goggles 2 / Integra path without goggles: made-up goggles on a made-up USB link.

What runs for real: orchestrator/bridge_goggles2.py (frame guard, messages) and goggles-bridge's engine
(handshake, simulator mode, packetizing of video). What is made up: the USB link (it answers like
Goggles 2 firmware 01.14 does, per goggles-bridge docs/PROTOCOL.md) and the encoder process.

    python scripts/simulate_goggles2.py

Needs _upstream/goggles-bridge at the pinned commit. No pyusb, no ffmpeg, no goggles.
Adapted from devilcg/shramko-goggles-link. Part of Shramko Goggles Link (AGPL-3.0-or-later).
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

AUD = b'\0\0\0\1\x09\xf0'
HEAD = AUD + b'\0\0\0\1\x67\x64\x00\x2a' + b'\0\0\0\1\x68\xee' + b'\0\0\0\1\x65'
SMALL_IDR = HEAD + b'\x88' * 300
BIG_IDR = HEAD + b'\x88' * 60_000          # over the 56 000-byte guard, under goggles-bridge's chunking


class FakeGoggles:
    """Goggles control interface: heartbeat, identity, simulator mode (answered only in Virtual Flight)."""

    def __init__(self, identity=b'E3T ZV900 AC', virtual_flight=True):
        control = bridge.load()[0]
        self.identity = identity
        self.virtual_flight = virtual_flight
        self.decoder = control.V1Stream()
        self.incoming = queue.Queue()
        self.video_packets = 0
        self.sim_requests = 0
        self.connects = 0
        self.got_video = threading.Event()

    def transport(self, _dll):
        """A transport object as goggles-bridge's ControlUsb would give it."""
        self.connects += 1
        return _FakeUsb(self)

    def handle(self, data):
        for req in self.decoder.feed(data):
            cmd = req.command_set, req.command_id
            if cmd == (0x0B, 0x53):
                self.video_packets += 1
                self.got_video.set()
                continue
            payload = b'\0'
            if cmd == (0x00, 0xFF):
                payload += self.identity
            if cmd == (0x0B, 0x1A):
                self.sim_requests += 1
                if not self.virtual_flight:
                    continue           # outside Virtual Flight: no reply at all
            resp = replace(req, sender_type=req.receiver_type, sender_id=req.receiver_id,
                           receiver_type=req.sender_type, receiver_id=req.sender_id,
                           is_response=1, ack=2, payload=payload)
            self.incoming.put(resp.serialize())


class _FakeUsb:
    def __init__(self, g):
        self.g = g

    def read(self, timeout_ms=100):
        try:
            return self.g.incoming.get(timeout=timeout_ms / 1000)
        except queue.Empty:
            return b''

    def write(self, data):
        self.g.handle(bytes(data))

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def fake_encoder(frames):
    """A Popen stand-in whose stdout hands out `frames` (a list of access units, last one repeats)."""

    class Out:
        def __init__(self, stopped):
            self.stopped, self.n = stopped, 0

        def read(self, _size):
            if self.stopped.is_set():
                return b''
            frame = frames[min(self.n, len(frames) - 1)]
            self.n += 1
            if self.n > 40:
                self.stopped.wait(0.05)
            return frame if not self.stopped.is_set() else b''

        def close(self):
            pass

    class Proc:
        pid = 4242

        def __init__(self, *_a, **_k):
            self.stopped = threading.Event()
            self.stdout = Out(self.stopped)

        def poll(self):
            return 0 if self.stopped.is_set() else None

        def terminate(self):
            self.stopped.set()

        def kill(self):
            self.stopped.set()

        def wait(self, timeout=None):
            return 0

    return Proc


def windows_settings():
    engine = bridge.load()[1]
    return engine.BridgeSettings(dll=Path(''), ffmpeg=Path('ffmpeg.exe'), encoder='nvenc',
                                 capture='gfxcapture', low_latency=False)


def mac_settings():
    engine = bridge.load()[1]
    return engine.BridgeSettings(dll=Path(''), ffmpeg=Path('ffmpeg'), capture='avfoundation',
                                 low_latency=False)


def simulate(goggles, frames, settings, seconds, open_vf_after=None):
    """Run bridge.run against the fakes. Returns (said lines, exception or None)."""
    lines = []
    if open_vf_after is not None:
        def later():
            threading.Event().wait(open_vf_after)
            goggles.virtual_flight = True
        threading.Thread(target=later, daemon=True).start()
    error = None
    with tempfile.TemporaryDirectory() as tmp:
        try:
            bridge.run(settings, tmp, lambda s='': lines.append(s), lambda s: None, lambda s: None,
                       seconds=seconds, transport_factory=goggles.transport,
                       process_factory=fake_encoder(frames), stop=threading.Event())
        except RuntimeError as e:
            error = e
    return '\n'.join(lines), error


def check(name, cond):
    print('%s  %s' % ('PASS' if cond else 'FAIL', name))
    return cond


def main():
    ok = True
    g = FakeGoggles(virtual_flight=False)
    text, err = simulate(g, [SMALL_IDR], windows_settings(), 12, open_vf_after=6)
    ok &= check('told to open Virtual Flight while it was closed', 'Virtual Flight is not open' in text)
    ok &= check('video packets sent after simulator mode (%d)' % g.video_packets, g.video_packets > 0)
    ok &= check('READY shown, no error', 'READY' in text and err is None)

    g = FakeGoggles(b'E3T ZV902')
    text, err = simulate(g, [SMALL_IDR], windows_settings(), 6)
    ok &= check('Goggles 3 identity refused before simulator mode', g.sim_requests == 0 and g.video_packets == 0
                and err is not None and 'Unsupported goggles' in str(err))

    g = FakeGoggles()
    text, err = simulate(g, [BIG_IDR], mac_settings(), 20)
    ok &= check('oversize frames never sent on macOS settings', g.video_packets == 0)
    ok &= check('stopped with a bitrate hint after repeated oversize frames, no simulator re-entry',
                err is not None and 'lower' in str(err) and 'not sent' in text and g.sim_requests == 1)
    print('simulate_goggles2: %s' % ('PASS' if ok else 'FAIL'))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
