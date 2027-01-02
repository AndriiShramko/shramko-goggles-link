# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which encoder of this PC gives a picture for a DJI Goggles N3, in the order of OpenN3Display v0.6.3.

OpenN3Display (nitinbngowda, GPL-3.0-or-later) tries its own sender first and FFmpeg after it (gpu_probe.py
detect_best_encoder). Up to 1.10.0 this program had only the FFmpeg half. FFmpeg 9.1 asks an NVIDIA driver for NVENC API
13.1 (driver 610 or newer); GTX 900 and GTX 10 cards get no driver after 582, so their owners read "No video encoder
found" while the picture worked for them in OpenN3Display (B-127).

The order:
  1. OpenN3Display's sender n3_dxgi_nvenc.exe: any NVENC API from 12.2 to 13.1, laptops with two graphics cards.
  2. OpenN3Display's FFmpeg modes: NVIDIA, Intel, AMD.
  3. Steps for cards that refuse those commands (OpenN3Display issues #13, #20 and #34; lane 187-small): an RX 580 wants
     another -usage, some Intel chips cannot hand the picture over without a copy, some PCs refuse ddagrab.
  4. The processor (libx264), so that a PC whose graphics card cannot encode still shows its screen.
A mode name with '/gdi' takes the screen with gdigrab instead of ddagrab.
"""
import hashlib
import os
import re
import subprocess

import ffmpeg_copy
import n3_screen

SENDER_REL = 'windows-native/openn3display/n3_dxgi_nvenc.exe'
SENDER_SHA256 = '2a63493bdcc1c478f575384c3fd25f294331207472933cd1f59b7dc3960f8b96'   # windows-native/openn3display/SHA256SUMS.txt
SENDER_PROBE_S = 8                    # theirs 5 s; the first start of a new program waits for the virus scanner
PROBE_S = 12
SENDER = n3_screen.SENDER
X264 = 'x264'
FFMPEG_STEPS = (
    'd3d11-nvenc', 'qsv-zc', 'amf-d3d11',
    'nvenc-cpu', 'nvenc-cpu/gdi',
    'qsv-sys', 'qsv-sys/gdi',
    'amf-lowlatency', 'amf-d3d11/gdi', 'amf-lowlatency/gdi',
    'x264', 'x264/gdi',
)
CARD = {                              # the encoder alone, on a small black picture (gpu_probe.py probe_ffmpeg_encoder)
    'd3d11-nvenc': ('h264_nvenc', '-preset', 'p1', '-tune', 'ull', '-zerolatency', '1'),
    'nvenc-cpu': ('h264_nvenc', '-preset', 'p1', '-tune', 'ull', '-zerolatency', '1'),
    'qsv-zc': ('h264_qsv', '-preset', 'veryfast', '-async_depth', '1'),
    'qsv-sys': ('h264_qsv', '-preset', 'veryfast', '-async_depth', '1'),
    'amf-d3d11': ('h264_amf', '-usage', 'ultralowlatency', '-quality', 'speed'),
    'amf-lowlatency': ('h264_amf', '-usage', 'lowlatency', '-quality', 'speed'),
    'x264': ('libx264', '-preset', 'ultrafast', '-tune', 'zerolatency'),
}


def sender_path():
    """The bundled n3_dxgi_nvenc.exe with our build's SHA-256. RuntimeError with the reason when it is not there or is
    another file: then it is not started."""
    from _paths import resource_path
    path = resource_path(SENDER_REL)
    try:
        with open(path, 'rb') as f:
            got = hashlib.sha256(f.read()).hexdigest()
    except OSError as exc:            # a virus scanner may have taken it away
        raise RuntimeError('the sender could not be read (%s)' % type(exc).__name__) from None
    if got != SENDER_SHA256:
        raise RuntimeError('the sender is not our build (%s), it is not started' % got[:12])
    return path


def last_line(*texts):
    for text in texts:
        if isinstance(text, bytes):
            text = text.decode('utf-8', 'replace')
        lines = [ln.strip() for ln in (text or '').splitlines() if ln.strip()]
        if lines:
            return lines[-1][:300]
    return ''


def _run(cmd, timeout):
    """(works, the program's last line)."""
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except subprocess.TimeoutExpired:
        return False, 'no answer within %d s' % timeout
    except OSError as exc:
        return False, 'did not start: %s' % (exc.strerror or type(exc).__name__)
    if r.returncode == 0:
        return True, last_line(r.stdout)
    return False, last_line(r.stderr, r.stdout) or 'ended with code %s' % r.returncode


def probe_sender(output_idx=0):
    """The sender takes that screen and opens the card's encoder, then ends."""
    try:
        exe = sender_path()
    except RuntimeError as exc:
        return False, str(exc)
    return _run([exe, '--probe', '--output', str(output_idx)], SENDER_PROBE_S)


def probe_card(ffmpeg, mode):
    return _run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-f', 'lavfi', '-i',
                 'color=c=black:s=256x256:r=60:d=0.05', '-frames:v', '1', '-pix_fmt', 'nv12',
                 '-c:v', *CARD[mode.split('/')[0]], '-f', 'null', '-'], PROBE_S)


def probe_screen(ffmpeg, mode, output_idx=0, device_args=()):
    """Three pictures of the screen through the command of the stream itself, thrown away."""
    real = n3_screen.build_ffmpeg_cmd(ffmpeg, mode, output_idx=output_idx, dda_device_args=device_args)
    assert real[-3:] == ['-f', 'h264', 'pipe:1']
    return _run(real[:-3] + ['-frames:v', '3', '-abort_on', 'empty_output', '-f', 'null', '-'], PROBE_S)


def detect(find_ffmpeg, only='', first=True, skip=(), log=lambda _t: None, monitor=(0, 0), device_args=()):
    """([modes that work, best first], {mode: why it does not}). `only`: the mode the person chose. `skip`: modes that
    already failed in this run. `monitor`: its number for the sender, and for FFmpeg. `device_args`: ffmpeg args to
    pick the monitor's graphics card when it is on a second card (so the probe tests the card the stream will use)."""
    got, why = [], {}

    def failed(mode, reason):
        why[mode] = reason
        log('[n3] encoder test: %s does not work here: %s' % (mode, reason))

    if only in ('', SENDER) and SENDER not in skip:
        ok, said = probe_sender(monitor[0])
        if ok:
            log('[n3] encoder test: %s works (%s)' % (SENDER, said))
            got.append(SENDER)
            if first:
                return got, why
        else:
            failed(SENDER, said)
    if only == SENDER:
        return got, why
    ffmpeg = find_ffmpeg()
    cards = {}
    for mode in FFMPEG_STEPS:
        if mode in skip or (only and mode != only):
            continue
        base = CARD[mode.split('/')[0]]
        if base not in cards:
            cards[base] = probe_card(ffmpeg, mode)
            if not cards[base][0]:
                failed(mode, cards[base][1])
        if not cards[base][0]:
            continue
        ok, said = probe_screen(ffmpeg, mode, monitor[1], device_args=device_args)
        if ok:
            log('[n3] encoder test: %s works' % mode)
            log('[n3] %s' % ffmpeg_copy.log_line(n3_screen.build_ffmpeg_cmd(ffmpeg, mode)))
            got.append(mode)
            if first:
                break
        else:
            failed(mode, said)
    # An encoder that encodes a synthetic frame but cannot take the desktop sends 0 frames to the goggles
    # (HD Graphics 620, qsv-zc, 1.10.0): never start with one.
    return got, why


def processor_fps(ffmpeg, wanted):
    """The rate the processor keeps up with (bridge_goggles2.x264_rate: 60, 45 or 30), measured with our settings."""
    import bridge_goggles2 as b2
    cmd = n3_screen.build_ffmpeg_cmd(ffmpeg, X264)
    args = cmd[cmd.index('-c:v'):cmd.index('-an')]
    ms = b2.x264_speed(ffmpeg, args=args)
    fps = b2.x264_rate(ms, cap=wanted)
    return fps, ms


# --- the sender's own lines -----------------------------------------------------------------------------------------

STATS_LINE = re.compile(r'^STATS frames=(\d+) idr=(\d+) fps=([\d.]+) mbps=([\d.]+) send_ms=([\d.]+)(?: au=(\d+))?'
                        r'(?: reconnects=(\d+))?')
LINK_LINE = re.compile(r'^LINK (?:state=(\w+)|backchannel=\d+)')
SENDER_PROBE_ENV = 'SHRAMKO_N3_NVENC_API'     # developer switch: 13.0 = speak to the driver as on a GTX 10 card


def sender_cmd(exe, cfg):
    """OpenN3Display v0.6.3 streamer.build_native_sender_cmd with our values."""
    cmd = [exe, '--host', cfg.effective_host(), '--port', str(cfg.port), '--fps', str(cfg.fps), '--max-fps', str(cfg.fps),
           '--width', str(cfg.width), '--height', str(cfg.height), '--bitrate', str(bits(cfg.bitrate)),
           '--gop', str(cfg.gop), '--reconnect-sec', '%g' % cfg.reconnect_s, '--output', str(cfg.output_idx)]
    api = os.environ.get(SENDER_PROBE_ENV, '')
    return cmd + (['--nvenc-api', api] if re.fullmatch(r'\d\d\.\d', api) else [])


def bits(rate):
    """'12M' -> 12000000."""
    m = re.fullmatch(r'(\d+(?:\.\d+)?)([kKmM]?)', str(rate))
    if not m:
        raise ValueError('bad bitrate %r' % (rate,))
    return int(float(m.group(1)) * {'': 1, 'k': 1000, 'm': 1000000}[m.group(2).lower()])
