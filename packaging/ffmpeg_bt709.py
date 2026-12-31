"""Make our copy of the pinned FFmpeg that converts RGB with BT.709 on NVIDIA (B-142, issue #199).

On a 1920x1080 screen the program hands ddagrab's RGB texture straight to h264_nvenc, and the card itself converts it to
4:2:0. NVIDIA's driver takes the matrix of that conversion from the stream's colour description (measured with driver
616.92: matrix 1 gives BT.709, 5 or 6 BT.601, no description BT.709). FFmpeg writes 5 there for every packed RGB input
(libavcodec/nvenc.c, n9.1, line 1170) and has no option for it. Goggles 3 show every stream as BT.709, so greens came out
dark and strong red clipped.

The copy is the pinned ffmpeg.exe with that one constant 1 (BT.709) for H.264: one byte. packaging/ffmpeg_bt709.patch is the
same change in FFmpeg's source. Which commands start the copy: orchestrator/ffmpeg_copy.py.

    python packaging/ffmpeg_bt709.py                       # from SHRAMKO_FFMPEG or the default path of ffmpeg_pin.py
    python packaging/ffmpeg_bt709.py <pinned ffmpeg.exe>

It writes installer-out/ffmpeg-bt709/ffmpeg.exe, new each time. packaging/ShramkoGogglesLink-Setup.spec calls build_copy()
at every build, so the installer never carries a copy that lay around. It stops, and writes nothing, unless the source and
the result have the two SHA-256 of packaging/licenses/ffmpeg-SOURCE.txt.

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import hashlib
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _load(name, *where):
    """A module by its file: the spec runs this without these folders on sys.path."""
    spec = importlib.util.spec_from_file_location(name, os.path.join(*where))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ffmpeg_pin = _load('ffmpeg_pin', HERE, 'ffmpeg_pin.py')
if os.path.join(ROOT, 'orchestrator') not in sys.path:
    sys.path.append(os.path.join(ROOT, 'orchestrator'))      # ffmpeg_copy imports _paths
ffmpeg_copy = _load('ffmpeg_copy', ROOT, 'orchestrator', 'ffmpeg_copy.py')
OFFSET, OLD, NEW = ffmpeg_copy.OFFSET, ffmpeg_copy.PUBLISHED, ffmpeg_copy.CHANGED


def changed(data, offset=OFFSET):
    """`data` with the matrix constant at `offset` changed from BT.470BG to BT.709. SystemExit when it is not there."""
    if data[offset:offset + len(OLD)] != OLD or data.count(OLD) != 1:
        raise SystemExit('ffmpeg bt709: the matrix constant is not at 0x%x of this file; nothing was written' % offset)
    return data[:offset] + NEW + data[offset + len(NEW):]


def build_copy(source, root=ROOT, source_txt=None, offset=OFFSET):
    """Write the changed copy of the pinned `source` to its one place under `root` and return that path."""
    want = ffmpeg_pin.expected_bt709_sha256(source_txt)
    pinned = ffmpeg_pin.require_pinned(source, source_txt)
    with open(source, 'rb') as f:
        data = f.read()
    if hashlib.sha256(data).hexdigest() != pinned:
        raise SystemExit('ffmpeg bt709: %s changed while it was read; nothing was written' % source)
    data = changed(data, offset)
    got = hashlib.sha256(data).hexdigest()
    if got != want:
        raise SystemExit('ffmpeg bt709: the result has SHA-256 %s, expected %s (%s line of ffmpeg-SOURCE.txt); '
                         'nothing was written' % (got, want, ffmpeg_pin.BT709_PREFIX))
    target = os.path.join(root, *ffmpeg_copy.FROM_SOURCE.split('/'))
    os.makedirs(os.path.dirname(target), exist_ok=True)
    part = target + '.part'
    with open(part, 'wb') as f:
        f.write(data)
    os.replace(part, target)
    if ffmpeg_pin.sha256_of(target) != want:       # what lies on the disk is what goes into the installer
        raise SystemExit('ffmpeg bt709: %s is not what was written; do not build with it' % target)
    return target


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    try:
        target = build_copy(os.path.abspath(args[0]) if args else ffmpeg_pin.ffmpeg_to_bundle())
    except (OSError, SystemExit) as e:
        print(e.code if isinstance(e, SystemExit) else 'ffmpeg bt709: %s' % e, file=sys.stderr)
        return 2
    print('ffmpeg bt709: wrote %s (SHA-256 %s)' % (target, ffmpeg_pin.expected_bt709_sha256()))
    return 0


if __name__ == '__main__':
    sys.exit(main())
