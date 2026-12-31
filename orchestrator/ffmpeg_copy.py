"""Which FFmpeg file this is, and which colour matrix a command gives the picture (B-142, issue #199).

The installer carries FFmpeg 9.1 twice. `ffmpeg.exe` is the published build, and everything uses it. `bt709/ffmpeg.exe` is our
copy of it with one constant changed (packaging/ffmpeg_bt709.py, packaging/ffmpeg_bt709.patch): NVIDIA's driver converts RGB
with the matrix the stream names, FFmpeg names BT.601 for every RGB picture, and the copy names BT.709, which is what Goggles 3
show. Only the Goggles 3 chain that hands the captured picture to NVENC without a copy starts it (eyepiece_pc.encoder_command).
The Goggles 2 / Integra path also hands RGB to NVENC (gfxcapture, integra_native): which matrix those goggles need is not
known, so it stays with the published build and its colours stay as they are.

From source the copy is made by `python packaging/ffmpeg_bt709.py`; without it the published build runs, as before.
SHRAMKO_BT709=0 switches the copy off (to compare in the goggles).

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import hashlib
import os
import re

import _paths

SIZE = 110590976                                 # bytes of ffmpeg.exe, gyan.dev 9.1 essentials
OFFSET = 0x54e56b8                               # in nvenc_setup_h264_config: h264VUIParameters.colourMatrix = ...
PUBLISHED = bytes.fromhex('c7863012000005000000')    # ... 5, BT.470BG (BT.601)
CHANGED = bytes.fromhex('c7863012000001000000')      # ... 1, BT.709
STOCK, OURS, OTHER = 'stock', 'bt709', 'other'
NAMES = {STOCK: '9.1 as published (gyan.dev essentials)', OURS: '9.1, our copy that converts RGB with BT.709',
         OTHER: 'another build'}
SWITCH_ENV = 'SHRAMKO_BT709'
IN_BUNDLE = 'bt709/ffmpeg.exe'
FROM_SOURCE = 'installer-out/ffmpeg-bt709/ffmpeg.exe'
PIN_FILE = 'packaging/licenses/ffmpeg-SOURCE.txt'
PIN = re.compile(r'^SHA-256 of bt709/ffmpeg\.exe:[ \t]*([0-9A-Fa-f]{64})[ \t]*$', re.M)
REFUSED = set()                                  # copies that did not start on this PC
MADE_FROM = {}                                   # path of the copy -> the ffmpeg it stands in for
_HASH_OK = {}                                    # (path, size, mtime) -> the SHA-256 is the pinned one


def kind(ffmpeg):
    """STOCK, OURS or OTHER, by the file's size and the constant's ten bytes; no process is started."""
    try:
        if os.path.getsize(ffmpeg) != SIZE:
            return OTHER
        with open(ffmpeg, 'rb') as f:
            f.seek(OFFSET)
            got = f.read(len(PUBLISHED))
    except (OSError, TypeError, ValueError):
        return OTHER
    return {PUBLISHED: STOCK, CHANGED: OURS}.get(got, OTHER)


def _pinned(path):
    """From source: the file is byte for byte the copy the installer carries (checked once per file and process)."""
    try:
        st = os.stat(path)
        key = (path, st.st_size, st.st_mtime_ns)
        if key not in _HASH_OK:
            with open(_paths.resource_path(PIN_FILE), encoding='utf-8') as f:
                want = PIN.findall(f.read())
            h = hashlib.sha256()
            with open(path, 'rb') as f:
                for chunk in iter(lambda: f.read(1 << 20), b''):
                    h.update(chunk)
            _HASH_OK[key] = [h.hexdigest()] == [w.lower() for w in want]
        return _HASH_OK[key]
    except OSError:
        return False


def with_bt709(ffmpeg):
    """The copy that stands in for `ffmpeg` where NVENC converts RGB; None when there is none, when `ffmpeg` is another build
    than the one it was made from (one's own FFmpeg stays in use), or with SHRAMKO_BT709=0."""
    if os.environ.get(SWITCH_ENV, '').strip() == '0':
        return None
    mine = kind(ffmpeg)
    if mine == OURS:
        return ffmpeg
    if mine != STOCK:
        return None
    path = _paths.resource_path(IN_BUNDLE if _paths.frozen() else FROM_SOURCE)
    if kind(path) != OURS or not (_paths.frozen() or _pinned(path)):
        return None
    if path in REFUSED:
        return None
    MADE_FROM[path] = ffmpeg
    return path


def refuse(path):
    """The copy at `path` did not start: with_bt709 gives the published file from now on. True when `path` is the copy."""
    if path not in MADE_FROM:
        return False
    REFUSED.add(path)
    return True


def rgb_to_nvenc(cmd):
    """True when this command hands the captured RGB to NVENC, so that the graphics card converts it."""
    cmd = [str(c) for c in cmd]
    return ('h264_nvenc' in cmd and '-pix_fmt' not in cmd and any('ddagrab=' in c or 'gfxcapture=' in c for c in cmd)
            and not any(w in c for c in cmd for w in ('hwdownload', 'scale', 'vpp_', 'format=nv12')))


def matrix(cmd):
    """The matrix this ffmpeg command converts the picture with, in words for the run log."""
    asked = re.search(r'out_color_matrix=(\w+)', ' '.join(str(c) for c in cmd))
    if asked:
        return {'bt709': 'BT.709', 'bt601': 'BT.601'}.get(asked.group(1), asked.group(1))
    words = ' '.join(str(c) for c in cmd)
    if re.search(r'(^|[ ,])(scale|scale_cuda)=', words) and 'scale_d3d11' not in words:
        return 'BT.601 (what FFmpeg takes when the program names none)'     # measured with 9.1 on both filters
    if rgb_to_nvenc(cmd):
        return {OURS: 'BT.709 (the graphics card converts)', STOCK: 'BT.601 (the graphics card converts)'}.get(
            kind(cmd[0]), 'BT.601 (the graphics card converts; not checked with this FFmpeg)')
    return 'not named by the program'


def check_line(ffmpeg):
    """For --selfcheck: which FFmpeg this is and what Goggles 3 get from the no-copy chain on NVIDIA; '' for an unknown one."""
    if kind(ffmpeg) == OTHER:
        return ''
    ours = with_bt709(ffmpeg)
    return 'ffmpeg: %s; Goggles 3, screen 1920x1080, NVIDIA: %s' % (
        NAMES[kind(ffmpeg)], 'BT.709, %s' % ('this file' if ours == ffmpeg else 'our copy with BT.709 is there') if ours
        else 'BT.601, green looks darker (our copy with BT.709 is not there)')


def log_line(cmd, goggles3=False):
    """`colours: <matrix>; FFmpeg: <which file>` of a command. `goggles3`: with BT.601 on the no-copy chain, what that means
    and how to get the copy."""
    line = 'colours: %s; FFmpeg: %s' % (matrix(cmd), NAMES[kind(cmd[0])])
    if goggles3 and rgb_to_nvenc(cmd) and kind(cmd[0]) == STOCK:
        if os.environ.get(SWITCH_ENV, '').strip() == '0':
            line += '. Our copy with BT.709 is switched off (%s=0)' % SWITCH_ENV
        else:
            line += ('. Green looks darker in Goggles 3 like this: our copy of FFmpeg with BT.709 is not used%s'
                     % ('' if _paths.frozen() else '; it is made by: python packaging/ffmpeg_bt709.py'))
    return line
