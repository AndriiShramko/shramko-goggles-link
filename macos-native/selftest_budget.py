#!/usr/bin/env python3
"""Hardware encoder -> frame budget -> stock USB packetization -> strict ffmpeg decode.

Synthetic source only: no screen capture, USB device or goggles. Needs the
native helper built by build.sh and ffmpeg. No images or videos are saved.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'eyepiece-pc'), str(ROOT / 'orchestrator')]

from annexb import AccessUnitSplitter  # noqa: E402
from bridge_goggles2 import FrameGuard, MAX_FRAME_BYTES  # noqa: E402
from stock_bridge.control import V1Stream  # noqa: E402
from stock_bridge.pc_video import PcVideoPacketizer  # noqa: E402
from stock_bridge.session import ControlSession  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--helper', default=str(Path(__file__).with_name('sgl-capture')))
    parser.add_argument('--frames', type=int, default=400)
    parser.add_argument('--ffmpeg', default='ffmpeg')
    args = parser.parse_args()
    if args.frames < 200:
        parser.error('at least 200 frames are needed to exercise scene changes and IDRs')
    result = subprocess.run([args.helper, '--annexb', '--test-pattern', '--fps', '100',
                             '--bitrate', '40000000', '--max-frame-bytes', str(MAX_FRAME_BYTES),
                             '--frames', str(args.frames)], capture_output=True, timeout=60)
    if result.returncode:
        raise SystemExit(result.stderr.decode(errors='replace'))
    splitter = AccessUnitSplitter()
    units = splitter.feed(result.stdout) + splitter.flush()
    assert len(units) == args.frames, (len(units), args.frames)
    assert max(map(len, units)) <= MAX_FRAME_BYTES
    guard, allocator, packetizer, decoder = FrameGuard(), ControlSession(), PcVideoPacketizer(), V1Stream()
    rebuilt = bytearray()
    for unit in units:
        frame = guard.accept(unit)
        assert frame is not None, 'encoder emitted an oversize or broken reference chain'
        wire = b''.join(packetizer.packetize(frame, allocator.reserve_sequence))
        for offset in range(0, len(wire), 16_384):
            for packet in decoder.feed(wire[offset:offset + 16_384]):
                rebuilt.extend(packet.payload[32:])
    decoded = subprocess.run([args.ffmpeg, '-hide_banner', '-loglevel', 'error', '-xerror',
                              '-err_detect', 'explode', '-f', 'h264', '-i', 'pipe:0',
                              '-f', 'framehash', '-'], input=rebuilt, capture_output=True, timeout=30)
    assert decoded.returncode == 0, decoded.stderr.decode(errors='replace')
    count = sum(bool(line) and not line.startswith(b'#') for line in decoded.stdout.splitlines())
    assert count == args.frames, (count, args.frames)
    reports = [line for line in result.stderr.decode(errors='replace').splitlines()
               if line.startswith('FRAME_BUDGET ')]
    assert reports, 'no frame-budget telemetry'
    metrics = dict(re.findall(r'(\w+)=(\S+)', reports[-1]))
    assert int(metrics['unchanged']) > 0 and int(metrics['recompressed']) > 0
    assert int(metrics['unchanged']) + int(metrics['recompressed']) == args.frames
    print('PASS: all frames fit, stock packets reassemble, every frame decodes without concealment')
    print(json.dumps({'decoded': count, **metrics}, ensure_ascii=False))


if __name__ == '__main__':
    main()
