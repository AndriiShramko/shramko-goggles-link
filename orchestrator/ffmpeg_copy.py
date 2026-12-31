"""Which FFmpeg a command starts, which colour matrix it gives, and our own copy of FFmpeg for Goggles 3 (B-142, issue #199).

The installer carries FFmpeg 9.1 as published (`ffmpeg.exe`), and everything uses it. On one chain it gives wrong colours: a
1920x1080 screen on an NVIDIA card goes to the encoder without a copy, NVIDIA's driver converts the RGB with the matrix the
stream names, and FFmpeg names BT.601 for every RGB picture (libavcodec/nvenc.c, n9.1, line 1170). Goggles 3 show BT.709: green
came out dark. So the program makes a copy of ffmpeg.exe on the person's PC with that one constant changed, one byte
(packaging/ffmpeg_bt709.patch is the same change in the source), and starts it for this chain only (eyepiece_pc.encoder_command).

prepare() makes it once per run, after the encoder has taken this chain in its test and before the picture starts. So other
goggles and other cards never make it. The Goggles 2 / Integra path hands RGB to NVENC too (gfxcapture, integra_native): which
matrix those goggles need is not known, so it keeps the published file and its colours.
The copy lies in the unpack folder of the program and goes away with it; from source it is installer-out/ffmpeg-bt709/ffmpeg.exe
and stays. Whatever goes wrong, the published file runs the same chain with the colours of 1.10.3, and the log line says why.
SHRAMKO_BT709=0 switches the copy off (to compare in the goggles).

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import contextlib
import hashlib
import os
import re
import shutil
import subprocess
import threading
import time

import _paths

SIZE = 110590976                                 # bytes of ffmpeg.exe, gyan.dev 9.1 essentials
STOCK_SHA256 = 'ed8f66cb877087a96f5bbb40a2944f0e764f2ad8870d5cb647360d912e62bc07'     # also in ffmpeg-SOURCE.txt
OURS_SHA256 = '94a4a0af4d85a9c92d4c853e08ecde0b4d66b2c18dabb57d9ba6f4e60e6be497'
OFFSET = 0x54e56b8                               # in nvenc_setup_h264_config: h264VUIParameters.colourMatrix = ...
PUBLISHED = bytes.fromhex('c7863012000005000000')    # ... 5, BT.470BG (BT.601)
CHANGED = bytes.fromhex('c7863012000001000000')      # ... 1, BT.709
STOCK, OURS, OTHER = 'stock', 'bt709', 'other'
NAMES = {STOCK: '9.1 as published (gyan.dev essentials)', OURS: '9.1, our copy that converts RGB with BT.709',
         OTHER: 'another build'}
SWITCH_ENV = 'SHRAMKO_BT709'
IN_BUNDLE = 'bt709/ffmpeg.exe'                   # beside ffmpeg.exe in the unpack folder
FROM_SOURCE = 'installer-out/ffmpeg-bt709/ffmpeg.exe'
WAIT_S = 3.0                                     # longer than this the start does not wait for the copy
COPIES = {}                                      # ffmpeg -> its copy in this run; '' = there is none, WHY says why
WHY = {}
_LOCK = threading.Lock()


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


def switched_off():
    return os.environ.get(SWITCH_ENV, '').strip() == '0'


def _sha256(f):
    f.seek(0)
    h = hashlib.sha256()
    for chunk in iter(lambda: f.read(1 << 20), b''):
        h.update(chunk)
    return h.hexdigest()


def _write(ffmpeg, target):
    """Our copy of `ffmpeg` at `target`, written under a name of its own and then renamed. True when this call put it there,
    False when another window was faster: a file that lies there is never replaced."""
    data = bytearray(SIZE)
    with open(ffmpeg, 'rb') as f:
        f.readinto(data)
    if hashlib.sha256(data).hexdigest() != STOCK_SHA256:
        raise ValueError('ffmpeg.exe is not the published file')
    data[OFFSET:OFFSET + len(CHANGED)] = CHANGED
    os.makedirs(os.path.dirname(target), exist_ok=True)
    if shutil.disk_usage(os.path.dirname(target)).free < 2 * SIZE:
        raise OSError('there is no room for it on the disk')
    part = '%s.%d-%d.part' % (target, os.getpid(), time.time_ns())
    try:
        with open(part, 'x+b') as f:
            f.write(data)
            f.flush()
            if _sha256(f) != OURS_SHA256:        # read back here: a scanner looks at a file each time it is opened (0.7 s)
                raise ValueError('it was not written right')
        os.rename(part, target)                  # Windows refuses when `target` exists
        return True
    except FileExistsError:
        return False
    finally:
        with contextlib.suppress(OSError):       # renamed already, or a scanner took it
            os.remove(part)


def _start(path):
    """Start the copy once: Windows or a virus scanner may refuse it, and the scanner's first look belongs in this wait."""
    r = subprocess.run([path, '-hide_banner', '-version'], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, timeout=60, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if r.returncode or not r.stdout.startswith(b'ffmpeg version'):
        raise OSError('it did not start (code %d)' % r.returncode)


def _make(ffmpeg, name):
    target = _paths.resource_path(name)
    if os.path.exists(target) or not _write(ffmpeg, target):
        with open(target, 'rb') as f:
            if _sha256(f) != OURS_SHA256:
                raise ValueError('another file lies in its place, %s' % name)
    _start(target)
    return target


def _reason(why):
    """`why` for the log, without a folder of this PC: the text of a time limit or of a refused file names the whole path, and
    "Report a problem" does not take a short Windows name (C:\\Users\\ANNPYL~1) out of such a text."""
    if isinstance(why, subprocess.TimeoutExpired):
        return 'it did not answer in %g s' % why.timeout
    return getattr(why, 'strerror', None) or str(why)


def prepare(ffmpeg):
    """Make our copy of `ffmpeg` before the picture starts, once per run. Never raises, and waits WAIT_S at most: a slow PC starts
    with the published file, and the copy, ready a little later, serves the next start."""
    if switched_off() or kind(ffmpeg) != STOCK:
        return
    with _LOCK:
        if ffmpeg in COPIES:
            return
        COPIES[ffmpeg], WHY[ffmpeg] = '', 'it was not ready in %g s' % WAIT_S

        def work():
            try:
                COPIES[ffmpeg] = _make(ffmpeg, IN_BUNDLE if _paths.frozen() else FROM_SOURCE)
                WHY[ffmpeg] = 'it is no longer there'      # said only when it goes away
            except Exception as e:  # noqa: BLE001 - no room, no right, a scanner: the picture starts without the copy
                WHY[ffmpeg] = _reason(e)
        t = threading.Thread(target=work, name='ffmpeg-bt709', daemon=True)
        t.start()
        t.join(WAIT_S)


def with_bt709(ffmpeg):
    """The copy that stands in for `ffmpeg` where NVENC converts RGB; None when this run has none (prepare)."""
    if switched_off():
        return None
    mine = kind(ffmpeg)
    if mine == OURS:
        return ffmpeg
    copy = COPIES.get(ffmpeg) if mine == STOCK else ''
    return copy if copy and kind(copy) == OURS else None


def made_from(path):
    """The ffmpeg that the copy at `path` stands in for; `path` itself when it is not our copy."""
    return next((ffmpeg for ffmpeg, copy in COPIES.items() if copy and copy == path), path)


def refuse(path, why):
    """The copy at `path` did not work: the published file from now on. Returns that file, '' when `path` is not our copy."""
    ffmpeg = made_from(path)
    if ffmpeg == path:
        return ''
    COPIES[ffmpeg], WHY[ffmpeg] = '', _reason(why)
    return ffmpeg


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
    mine = kind(ffmpeg)
    if mine == OTHER:
        return ''
    return 'ffmpeg: %s; Goggles 3, screen 1920x1080, NVIDIA: %s' % (
        NAMES[mine], 'BT.709, this file' if mine == OURS else 'BT.601, our copy is switched off' if switched_off()
        else 'BT.709, with our copy that is made at the start')


def log_line(cmd, goggles3=False):
    """`colours: <matrix>; FFmpeg: <which file>` of a command. `goggles3`: with BT.601 on the no-copy chain, what that means
    and why our copy is not used."""
    line = 'colours: %s; FFmpeg: %s' % (matrix(cmd), NAMES[kind(cmd[0])])
    if goggles3 and rgb_to_nvenc(cmd) and kind(cmd[0]) == STOCK:
        if switched_off():
            line += '. Our copy with BT.709 is switched off (%s=0)' % SWITCH_ENV
        else:
            line += '. Green looks darker in Goggles 3 like this: our copy of FFmpeg with BT.709 is not used'
            line += ' (%s)' % WHY[cmd[0]] if WHY.get(cmd[0]) else ''
    return line
