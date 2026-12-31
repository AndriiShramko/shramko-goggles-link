"""Make the pinned FFmpeg let NVENC convert RGB with BT.709 (B-142, issue #199). NOT part of the build yet.

On a 1920x1080 screen the program hands ddagrab's RGB texture straight to h264_nvenc, and the card itself converts it to
4:2:0. NVIDIA's driver takes the matrix of that conversion from the stream's colour description (measured with driver
616.92: matrix 1 gives BT.709, 5 or 6 BT.601, no description BT.709). FFmpeg writes 5 there for every packed RGB input
(libavcodec/nvenc.c, n9.1, line 1170, `vui->colourMatrix = to_nv_color_matrix(AVCOL_SPC_BT470BG)`) and has no option for
it. Goggles 3 show every stream as BT.709, so greens came out dark and strong red clipped.

This writes a copy of the pinned ffmpeg.exe in which that one constant is 1 (BT.709) for H.264: one byte. It is the same
as changing AVCOL_SPC_BT470BG to AVCOL_SPC_BT709 in that line. The program's command line and its delay stay the same.

    python packaging/ffmpeg_bt709.py <pinned ffmpeg.exe> <new ffmpeg.exe>

Refused: any other source file than the pinned one, other bytes at that place, a result with another SHA-256 than
RESULT_SHA256, a target that exists. To ship the copy, the lead changes the pin and the licence notice
(docs/wip/1104-colour.md, "To ship it").

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ffmpeg_pin  # noqa: E402

PINNED_SHA256 = 'ed8f66cb877087a96f5bbb40a2944f0e764f2ad8870d5cb647360d912e62bc07'    # gyan.dev 9.1 essentials
RESULT_SHA256 = '94a4a0af4d85a9c92d4c853e08ecde0b4d66b2c18dabb57d9ba6f4e60e6be497'
OFFSET = 0x54e56b8
OLD = bytes.fromhex('c7863012000005000000')      # mov dword [rsi+0x1230], 5  (NV_ENC h264VUIParameters.colourMatrix)
NEW = bytes.fromhex('c7863012000001000000')      # mov dword [rsi+0x1230], 1


def changed(data, offset=OFFSET):
    """`data` with the matrix constant at `offset` changed from BT.470BG to BT.709. SystemExit when it is not there."""
    if data[offset:offset + len(OLD)] != OLD or data.count(OLD) != 1:
        raise SystemExit('ffmpeg bt709: the matrix constant is not at 0x%x of this file; nothing was written' % offset)
    return data[:offset] + NEW + data[offset + len(NEW):]


def make(source, target, pinned=PINNED_SHA256, result=RESULT_SHA256, offset=OFFSET):
    """Write the changed copy of `source` to `target`; returns its SHA-256."""
    got = ffmpeg_pin.sha256_of(source)
    if got != pinned:
        raise SystemExit('ffmpeg bt709: %s is not the pinned build\n  found    SHA-256 %s\n  expected SHA-256 %s'
                         % (source, got, pinned))
    with open(source, 'rb') as f:
        data = changed(f.read(), offset)
    digest = hashlib.sha256(data).hexdigest()
    if digest != result:
        raise SystemExit('ffmpeg bt709: the result has SHA-256 %s, expected %s; nothing was written' % (digest, result))
    with open(target, 'xb') as f:
        f.write(data)
    return digest


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print(__doc__.split('\n\n')[3].strip(), file=sys.stderr)
        return 2
    try:
        digest = make(*args)
    except FileExistsError:
        print('ffmpeg bt709: %s exists; nothing was written' % args[1], file=sys.stderr)
        return 2
    except (OSError, SystemExit) as e:
        print(e.code if isinstance(e, SystemExit) else 'ffmpeg bt709: %s' % e, file=sys.stderr)
        return 2
    print('ffmpeg bt709: wrote %s (SHA-256 %s)' % (args[1], digest))
    return 0


if __name__ == '__main__':
    sys.exit(main())
