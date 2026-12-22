#!/usr/bin/env python3
"""Make the three derived H.264 fixture vectors of the playback and recorder tests from `a_idr_start.h264`.

`b_mid_gop_no_idr`, `e_missing_params` and `g_missing_reference` are splices of `a` (see Fixtures/README.md):
NAL units of `a` removed, nothing added. They are not tracked as binary files; this script writes them before
`swift test` (CI job `swift` in .github/workflows/macos.yml runs it). Deterministic: the bytes depend only on `a`,
and every vector is checked against the SHA-256 of the file jonkers71 supplied in PR #357; a mismatch writes nothing
and exits 1. Plain stdlib; it never touches a device.

  python3 mac-app/player-recorder/scripts/make_fixtures.py               # write b, e, g next to a
  python3 mac-app/player-recorder/scripts/make_fixtures.py --check DIR   # compare with the files in DIR, byte for byte
"""
from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent.parent / 'Tests' / 'GogglesLinkPlaybackTests' / 'Fixtures'
SOURCE = 'a_idr_start.h264'
NAL_IDR, NAL_P, NAL_SPS, NAL_PPS = 5, 1, 7, 8
MISSING_P = 23  # g: the 24th P slice of a (0-based 23, NAL unit 27 of 51) is deleted

# SHA-256 of the files as supplied in PR #357 (Fixtures/README.md, "Fixture identities").
SHA256 = {
    'a_idr_start.h264': '7e7dc5409df0b98be141e3c2b909057c599ffe00a32064b24424c0bbc89da82b',
    'b_mid_gop_no_idr.h264': '5f778e49d11ff88940df77ce6a6b5d818eeb6c6484a0c383092a269c6573b63f',
    'e_missing_params.h264': 'f3bcc68a722d231c4e7ed56119ed27943d561417ddd929902962e8eda5633166',
    'g_missing_reference.h264': '5ac7c497e8f2c7b874103a78dbd5b450a9c6e0b4f193da8d9ee3c96922016930',
}


def split_annexb(data: bytes) -> list[bytes]:
    """NAL units with their own start code (a zero byte right before 00 00 01 belongs to the start code)."""
    starts = [m.start() - 1 if m.start() and data[m.start() - 1] == 0 else m.start()
              for m in re.finditer(b'\x00\x00\x01', data)]
    if not starts or starts[0] != 0:
        raise ValueError('not an Annex B stream: it does not begin with a start code')
    return [data[s:e] for s, e in zip(starts, starts[1:] + [len(data)])]


def nal_type(unit: bytes) -> int:
    return unit[unit.index(b'\x00\x00\x01') + 3] & 0x1F


def derive(a: bytes) -> dict[str, bytes]:
    units = split_annexb(a)
    p_slices = [i for i, u in enumerate(units) if nal_type(u) == NAL_P]
    gone = p_slices[MISSING_P]
    return {
        'b_mid_gop_no_idr.h264': b''.join(u for u in units if nal_type(u) != NAL_IDR),
        'e_missing_params.h264': b''.join(u for u in units if nal_type(u) not in (NAL_SPS, NAL_PPS)),
        'g_missing_reference.h264': b''.join(u for i, u in enumerate(units) if i != gone),
    }


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--fixtures', type=Path, default=FIXTURES, help='folder that holds a_idr_start.h264')
    ap.add_argument('--check', type=Path, metavar='DIR', help='compare with the files in DIR; write nothing')
    args = ap.parse_args(argv)
    a = (args.fixtures / SOURCE).read_bytes()
    if sha(a) != SHA256[SOURCE]:
        print(f'FAIL {SOURCE}: sha256 {sha(a)} is not the supplied file')
        return 1
    made = derive(a)
    bad = 0
    for name, data in made.items():
        ok = sha(data) == SHA256[name]
        line = f'{"OK  " if ok else "FAIL"} {name}: {len(data)} bytes sha256 {sha(data)[:16]}'
        if args.check is not None:
            other = (args.check / name).read_bytes()
            same = other == data
            ok = ok and same
            line += f'; {"equal to" if same else "DIFFERS from"} {args.check / name} ({len(other)} bytes)'
        bad += not ok
        print(line)
    if bad:
        print(f'{bad} vector(s) wrong; nothing written')
        return 1
    if args.check is None:
        for name, data in made.items():
            (args.fixtures / name).write_bytes(data)
        print(f'wrote {len(made)} vectors to {args.fixtures}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
