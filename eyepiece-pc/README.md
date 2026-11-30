# eyepiece-pc

The sender: capture the Mac's screen, encode H.264 1080p, send it with the Eyepiece protocol over TCP (forwarded into the goggles by adb). Head pose from the goggles goes to opentrack (UDP 4242).

- `eyepiece_pc.py` - pipelines (native helper, ffmpeg + VideoToolbox, ffmpeg + x264), the sender loop, head tracking.
- `flvdemux.py` - turns the encoder's packet-framed output into one access unit per picture, forwarded at once.
- `ep_protocol.py` - the Eyepiece wire protocol (from natartos PR #5 `proto.h`).
- `annexb.py` - small H.264 helpers (NAL types, IDR detection) used by the tests.
- `selftest.py` - loopback test without goggles: real sender, fake receiver, decode with ffmpeg.

```
python3 selftest.py
```
