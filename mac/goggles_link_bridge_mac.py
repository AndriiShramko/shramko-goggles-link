#!/usr/bin/env python3
"""Stream this Mac's screen into DJI Goggles 2 / Integra over USB (their own "DJI Virtual Flight"
mode), combining Shramko Goggles Link 1.6.8's protocol/safety layer with a macOS capture+encode
pipeline. Default (--capture screencapturekit): the vendored, unmodified
goggles_bridge/mac_capture.swift from Ammaar-Alam/goggles-bridge (GPL-3.0; pinned commit f153064,
see THIRD_PARTY.md) -- a native ScreenCaptureKit + VideoToolbox helper, documented in that
project's docs/PROTOCOL.md as the path that actually displayed video on a real stock Goggles 2
(firmware 01.11/01.12/01.14). Fallback (--capture avfoundation): ffmpeg avfoundation capture +
H.264 encode (VideoToolbox or libx264), adapted from eyepiece-pc, kept for older macOS/comparison.

What this reuses, unmodified in behaviour:
  - orchestrator/bridge_goggles2.py: TEMPLATES, STAGE_TEMPLATES, GuardedTransport, probe_identity.
    GuardedTransport is the actual safety mechanism: check_outgoing() refuses, by raising
    ForbiddenPacket, any packet this script does not build from the 'identity', 'heartbeat',
    'simulator mode' or 'video' templates -- there is no way around it from here. Stage 1 (before
    the goggles answer the identity probe) allows only 'identity'; stage 2 (after they answer as
    Goggles 2 / Integra) adds 'heartbeat', 'simulator mode' and 'video'. The frame-size guard
    (MAX_FRAME_BYTES) drops any oversize video frame instead of sending it, which is what protects
    against the black-screen-until-power-cycle failure the project's own docs describe.
  - orchestrator/goggles_usb.py: the macOS/Linux PyUSB (libusb-1.0) link, already proven against
    this exact hardware by identify_goggles.py / bridge_probe_mac.py.
  - eyepiece-pc/annexb.py: AccessUnitSplitter, to cut ffmpeg's H.264 Annex-B output into access
    units (pictures).

What is new here (not vendored anywhere in the Shramko repo, which only has a Windows engine for
this path): the macOS ffmpeg command (avfoundation + h264_videotoolbox, adapted from
eyepiece_pc.py's own Mac branch, which exists but targets the different Goggles-3 "Eyepiece" wire
format) and the DUML video-fragment packetizer. The 32-byte video-fragment header this packetizer
builds is the documented PC-route format recovered and published by Ammaar-Alam/goggles-bridge
(GPL-3.0; THIRD_PARTY.md pins commit f153064) -- see that project's goggles_bridge/duml.py
(video_fragments) and goggles_bridge/pc_video.py (PcVideoPacketizer) for the original. Nothing
from that package is imported or vendored here; this module only reimplements its published
32-byte header layout in a few lines, the same way bridge_goggles2.py's own VIDEO_HEADER /
VIDEO_LAST constants already describe it.

Safety: this script can only ever put four kinds of packet on the wire, and only through
GuardedTransport, which checks every one of them before it reaches USB:
  1. one identity request (probe_identity) before anything else,
  2. one simulator-mode packet, once, after the goggles answer as Goggles 2 / Integra,
  3. a heartbeat roughly once a second,
  4. the encoded video, chunked to the goggles' packet and frame-size limits.
It never calls Goggles.enable() or anything from goggles_usb's service-mode path, never touches
ADB, and never does anything but read-and-discard on the USB IN endpoint.

Requirements: the goggles must show More > DJI Virtual Flight before video will appear (the
identity probe works regardless; video packets before that screen is open are simply not shown).
ffmpeg needs Screen Recording permission for the terminal running this (System Settings > Privacy
& Security > Screen Recording).

Usage:
    python3 goggles_link_bridge_mac.py --orchestrator sgl_src/orchestrator --eyepiece sgl_src/eyepiece-pc
    python3 goggles_link_bridge_mac.py --list-displays        # see avfoundation device indices
"""
import argparse
import hashlib
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

WIDTH, HEIGHT = 1920, 1080
GOP_SECONDS = 1.0


def swift_helper_path(source_path):
    """Compiled-binary path, keyed by the source's hash so an edited .swift triggers a rebuild --
    same scheme as goggles_bridge.mac_capture.helper_path() in the upstream repo."""
    digest = hashlib.sha256(source_path.read_bytes()).hexdigest()[:12]
    return source_path.parent / ('mac-capture-%s' % digest)


def build_swift_helper(source_path):
    """Compile goggles_bridge/mac_capture.swift (vendored alongside this script, unmodified --
    see THIRD_PARTY.md) with Apple's Swift compiler unless this exact source is already built.
    This is the upstream project's *proven* macOS 12.3+ capture+encode path (ScreenCaptureKit ->
    VideoToolbox with EnableLowLatencyRateControl): PROTOCOL.md documents it as the one that
    actually displayed video on a real Goggles 2, and avfoundation/ffmpeg as the fallback for
    older macOS only. ffmpeg's h264_videotoolbox wrapper does not expose that low-latency rate-
    control mode (no equivalent of '-flags +low_delay' was in our command), which is the likely
    reason its keyframes were not reliably bounded regardless of bitrate."""
    path = swift_helper_path(source_path)
    if path.is_file():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix('.partial')
    result = subprocess.run(['xcrun', 'swiftc', '-O', '-o', str(partial), str(source_path)],
                             capture_output=True, text=True)
    if result.returncode != 0:
        partial.unlink(missing_ok=True)
        raise RuntimeError('No se pudo compilar goggles_bridge/mac_capture.swift (xcrun swiftc):\n' +
                            result.stderr.strip())
    partial.replace(path)
    path.chmod(0o755)
    return path


def swift_capture_command(helper, display, fps, capture_fps, mbit, keyframe_seconds, profile, show_cursor,
                          fmt='h264'):
    """ScreenCaptureKit capture + VideoToolbox encode, writing raw Annex-B H.264 with one AUD per
    picture (--format h264) -- the same framing our existing annexb.AccessUnitSplitter already
    expects from ffmpeg, so nothing downstream of the subprocess changes."""
    bitrate = int(mbit * 1_000_000)
    cmd = [str(helper), '--display', str(display), '--fps', str(fps), '--capture-fps', str(capture_fps),
           '--bitrate', str(bitrate), '--keyframe-seconds', str(keyframe_seconds),
           '--profile', profile, '--format', fmt]
    if not show_cursor:
        cmd.append('--hide-cursor')
    return cmd


class LinkAdapter:
    """Adapts a goggles_usb Libusb1Link (write(data, timeout_ms), read(length, timeout_ms)) to the
    read(timeout_ms)/write(data) interface GuardedTransport and probe_identity expect."""

    def __init__(self, link):
        self.link = link

    def write(self, data):
        self.link.write(data)

    def read(self, timeout_ms=100):
        return self.link.read(65536, timeout_ms)


def find_modules(orchestrator, eyepiece):
    sys.path.insert(0, str(orchestrator))
    sys.path.insert(0, str(eyepiece))
    import goggles_usb            # noqa: E402
    import bridge_goggles2        # noqa: E402
    import duml                   # noqa: E402
    import annexb                 # noqa: E402
    return goggles_usb, bridge_goggles2, duml, annexb


def video_fragments(bridge_goggles2, frame, chunk_id):
    """Split one H.264 Annex-B access unit into (32-byte header + chunk) payloads, the published
    PC-route layout (Ammaar-Alam/goggles-bridge duml.video_fragments, pinned commit f153064):
    struct '<BBBBIqIIB7x' = reserved(0), multi-fragment flag, last-fragment flag, reserved(0),
    running chunk index, millisecond timestamp (32-bit signed, sign-extended), header size (32,
    constant), this fragment's payload length, first-fragment flag, 7 padding bytes. Byte 2 is
    exactly bridge_goggles2.VIDEO_LAST; chunk_size is bridge_goggles2.V1_CHUNK so each fragment
    plus its header plus the 13-byte DUML/V1 framing fits the 1023-byte USB packet exactly."""
    chunk_size = bridge_goggles2.V1_CHUNK
    n = len(frame)
    payloads = []
    offset = 0
    while offset < n:
        chunk = frame[offset:offset + chunk_size]
        is_last = offset + len(chunk) == n
        ms = time.time_ns() // 1_000_000
        ts = ((ms + (1 << 31)) % (1 << 32)) - (1 << 31)
        header = struct.pack('<BBBBIqIIB7x', 0, int(n > chunk_size), int(is_last), 0,
                             chunk_id & 0xFFFFFFFF, ts, bridge_goggles2.VIDEO_HEADER, len(chunk),
                             int(offset == 0))
        payloads.append(header + chunk)
        chunk_id += 1
        offset += len(chunk)
    return payloads, chunk_id


def build_video_packet(bridge_goggles2, duml, seq, payload):
    """One DUML V1 video packet (PC -> GOGGLES_1, cmd 0b/53, flags 0 -- never a response, never
    control-ack), built the same way bridge_goggles2.build_packet() builds a control template."""
    body = (bytes([bridge_goggles2.HOST_ADDR, bridge_goggles2.GOGGLES_1, seq & 0xFF, (seq >> 8) & 0xFF,
                   bridge_goggles2.FLAGS_VIDEO, bridge_goggles2.VIDEO[0], bridge_goggles2.VIDEO[1]])
            + payload)
    return duml.frame(body)


FRAME_CAP_BYTES = 50_000  # safety margin under bridge_goggles2.MAX_FRAME_BYTES (56_000)


def ffmpeg_command(ffmpeg, display, fps, mbit, encoder):
    """avfoundation screen capture -> fit to 1920x1080 -> H.264, Annex-B with an access-unit delimiter
    before every picture, one reference frame, no B-frames, periodic real IDRs, one slice per frame.

    encoder='h264_videotoolbox' (Apple hardware) is what eyepiece_pc.py's Mac branch asks for, but its
    "constant bitrate" mode does not reliably bound keyframe size: -b:v/-bufsize are honoured as a
    rolling average, not a hard per-frame cap, so a busy/text-heavy screen can still produce a keyframe
    well over the goggles' MAX_FRAME_BYTES regardless of the configured bitrate (confirmed: identical
    oversize keyframe at both 16 and 8 Mbps).

    encoder='libx264' (software, default here) mirrors eyepiece_pc.py's own proven libx264 recipe
    (_encoder_args, encoder_words) as closely as this project's different wire format allows, since
    that is the one eyepiece_pc.py itself falls back to when the goggles "stay blind" with
    h264_videotoolbox: preset ultrafast/tune zerolatency (its encoder_words default), yuv420p (libx264
    does not take nv12), profile high/level 5.1, and -x264-params aud=1:scenecut=0:ref=1:bframes=0:
    repeat-headers=1:threads=1:8x8dct=1 -- its own comment explains each one: "the goggles' decoder
    wants one slice per frame" (threads=1, since -tune zerolatency otherwise slices per thread),
    repeat-headers so every IDR carries its own SPS/PPS, and 8x8dct=1 because ultrafast turns it off,
    which would drop the stream to Constrained Baseline instead of the High profile the goggles expect.
    nal-hrd=cbr:force-cfr=1 on top of that (not in eyepiece_pc.py, needed for this project's much
    smaller MAX_FRAME_BYTES) hard-caps every picture, keyframes included, to -bufsize."""
    bitrate = int(mbit * 1_000_000)
    gop = max(1, round(fps * GOP_SECONDS))
    pix_fmt = 'yuv420p' if encoder == 'libx264' else 'nv12'
    fit = ('scale=%d:%d:force_original_aspect_ratio=decrease:flags=bicubic,'
           'pad=%d:%d:(ow-iw)/2:(oh-ih)/2,format=%s' % (WIDTH, HEIGHT, WIDTH, HEIGHT, pix_fmt))
    base = [
        ffmpeg, '-hide_banner', '-nostdin', '-loglevel', 'error',
        '-f', 'avfoundation', '-capture_cursor', '1', '-framerate', str(fps),
        # Let avfoundation hand back its own native pixel format (forcing '-pixel_format nv12' on
        # the INPUT, as eyepiece_pc.py's Mac branch does for h264_videotoolbox -- which takes nv12
        # directly with no conversion needed -- has a known bad interaction with libx264's separate
        # yuv420p conversion downstream, producing a blank/white picture even though ffplay reports
        # a structurally valid stream). The '-vf ...,format=...' filter does the real conversion.
        '-i', 'Capture screen %d:none' % display,
        '-vf', fit, '-fps_mode', 'vfr', '-an',
    ]
    if encoder == 'libx264':
        vbv = min(bitrate // 4, FRAME_CAP_BYTES * 8)
        x264 = ('aud=1:keyint=%d:min-keyint=%d:scenecut=0:ref=1:bframes=0:nal-hrd=cbr:force-cfr=1:'
                'repeat-headers=1:threads=1:8x8dct=1' % (gop, gop))
        codec = [
            '-c:v', 'libx264', '-preset', 'ultrafast', '-tune', 'zerolatency',
            '-profile:v', 'high', '-level:v', '5.1',
            '-b:v', str(bitrate), '-maxrate', str(bitrate), '-bufsize', str(vbv),
            '-x264-params', x264,
        ]
    else:
        vbv = bitrate // 4  # kept for parity with eyepiece_pc.py; does not hard-cap keyframe size
        codec = [
            '-c:v', 'h264_videotoolbox', '-realtime', '1', '-prio_speed', '1', '-allow_sw', '0',
            '-constant_bit_rate', '1', '-profile:v', 'high', '-level:v', '5.1',
            '-b:v', str(bitrate), '-maxrate', str(bitrate), '-bufsize', str(vbv),
            '-g', str(gop), '-force_key_frames', 'expr:not(mod(n,%d))' % gop,
            '-bf', '0', '-max_ref_frames', '1',
        ]
    tail = ['-flush_packets', '1', '-f', 'h264', 'pipe:1']
    if encoder != 'libx264':
        # libx264 already inserts one AUD per picture via x264-params aud=1; adding this bsf on top
        # would double them. h264_videotoolbox has no aud option, so it needs the bsf instead.
        tail = ['-bsf:v', 'h264_metadata=aud=insert'] + tail
    return base + codec + tail


def rawpipe_x264_command(ffmpeg, fps, mbit, keyframe_seconds=3, intra_refresh=False, threads=1):
    """libx264 fed with raw NV12 frames on stdin (from the Swift ScreenCaptureKit helper, --format raw).
    Same recipe as ffmpeg_command()'s libx264 branch: nal-hrd=cbr + -bufsize capped at FRAME_CAP_BYTES
    hard-caps every picture, keyframes included -- VideoToolbox could not (real keyframes were ~110-160 KB)."""
    bitrate = int(mbit * 1_000_000)
    gop = max(1, round(fps * keyframe_seconds))
    vbv = min(bitrate // 4, FRAME_CAP_BYTES * 8)
    x264 = ('aud=1:keyint=%d:min-keyint=%d:scenecut=0:ref=1:bframes=0:nal-hrd=cbr:force-cfr=1:'
            'repeat-headers=1:threads=%d:8x8dct=1' % (gop, gop, threads))
    if threads > 1:
        x264 += ':sliced-threads=1'
    if intra_refresh:
        x264 += ':intra-refresh=1'
    return [
        ffmpeg, '-hide_banner', '-nostdin', '-loglevel', 'error',
        '-f', 'rawvideo', '-pix_fmt', 'nv12', '-s', '%dx%d' % (WIDTH, HEIGHT), '-framerate', str(fps),
        '-i', 'pipe:0', '-vf', 'format=yuv420p', '-an',
        '-c:v', 'libx264', '-preset', 'ultrafast', '-tune', 'zerolatency',
        '-profile:v', 'high', '-level:v', '5.1',
        '-b:v', str(bitrate), '-maxrate', str(bitrate), '-bufsize', str(vbv),
        # extra early keyframes so the goggles lock on quickly even with a long GOP afterwards
        '-force_key_frames', '0.4,1,2,4',
        '-x264-params', x264,
        '-flush_packets', '1', '-f', 'h264', 'pipe:1',
    ]


def testsrc_command(ffmpeg, fps, mbit):
    """Synthetic libavfilter test pattern (moving bars/circles) instead of screen capture, with the
    same proven libx264 recipe as ffmpeg_command()'s libx264 branch. This reproduces, as closely as
    this project's wire format allows, the exact kind of content Ammaar-Alam/goggles-bridge's own
    EXPERIMENTS.md reports as the one that displayed moving video on a real Goggles 2 ("Complete
    1080p60 frames adapted to V1 0b/53 | Moving generated bars/circles visible") -- useful to tell
    apart an oversized/complex-content keyframe problem from anything deeper (firmware/model)."""
    bitrate = int(mbit * 1_000_000)
    gop = max(1, round(fps * GOP_SECONDS))
    vbv = min(bitrate // 4, FRAME_CAP_BYTES * 8)
    x264 = ('aud=1:keyint=%d:min-keyint=%d:scenecut=0:ref=1:bframes=0:nal-hrd=cbr:force-cfr=1:'
            'repeat-headers=1:threads=1:8x8dct=1' % (gop, gop))
    return [
        ffmpeg, '-hide_banner', '-nostdin', '-loglevel', 'error',
        '-f', 'lavfi', '-i', 'testsrc2=size=%dx%d:rate=%d' % (WIDTH, HEIGHT, fps),
        '-pix_fmt', 'yuv420p', '-an',
        '-c:v', 'libx264', '-preset', 'ultrafast', '-tune', 'zerolatency',
        '-profile:v', 'high', '-level:v', '5.1',
        '-b:v', str(bitrate), '-maxrate', str(bitrate), '-bufsize', str(vbv),
        '-x264-params', x264,
        '-flush_packets', '1', '-f', 'h264', 'pipe:1',
    ]


def list_displays(ffmpeg):
    subprocess.run([ffmpeg, '-hide_banner', '-f', 'avfoundation', '-list_devices', 'true', '-i', ''])


class SeqCounter:
    """One running DUML sequence number shared by every packet of the session (control and video
    alike), as the protocol's own PC packetizer does (pc_video.PcVideoPacketizer takes a shared
    next_sequence() allocator)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._n = 0

    def next(self):
        with self._lock:
            self._n = (self._n + 1) & 0xFFFF
            return self._n


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--orchestrator', help='path to sgl_src/orchestrator')
    ap.add_argument('--eyepiece', help='path to sgl_src/eyepiece-pc (for annexb.py)')
    ap.add_argument('--ffmpeg', default='ffmpeg')
    ap.add_argument('--display', type=int, default=0, help='screen index (0 = main; see --list-displays '
                     'for the avfoundation numbering, which --capture screencapturekit also follows)')
    ap.add_argument('--fps', type=int, default=100, choices=(50, 60, 100))
    ap.add_argument('--capture-fps', type=int, default=None,
                     help='screencapturekit only: capture callback ceiling (default 240, upstream default)')
    ap.add_argument('--bitrate-mbps', type=float, default=12.0)
    ap.add_argument('--keyframe-seconds', type=int, default=60, choices=(1, 3, 5, 10, 20, 60),
                     help='3 (default) matches the upstream-tested value; PROTOCOL.md notes a brief '
                          'brightness pulse at each keyframe')
    ap.add_argument('--capture', choices=('screencapturekit', 'sck-x264', 'avfoundation', 'testsrc'),
                     default='sck-x264',
                     help='screencapturekit (default): the native Swift/ScreenCaptureKit+VideoToolbox '
                          'helper vendored from Ammaar-Alam/goggles-bridge, documented as the path that '
                          'actually displayed video on a real Goggles 2 (needs macOS 12.3+ and Xcode '
                          'command line tools for xcrun swiftc). avfoundation: the ffmpeg fallback used '
                          'for older macOS -- kept here for comparison/debugging. testsrc: a synthetic '
                          'moving test pattern (libx264, no screen capture at all) -- isolates an '
                          'oversized/complex-content keyframe problem from a deeper protocol/firmware one.')
    ap.add_argument('--swift-source', help='path to mac_capture.swift (default: alongside this script)')
    ap.add_argument('--h264-profile', choices=('high', 'baseline'), default='high')
    ap.add_argument('--hide-cursor', action='store_true')
    ap.add_argument('--x264-threads', type=int, default=1, choices=(1, 2, 4),
                     help='sck-x264 only: >1 uses sliced threads (still zero-latency) to sustain higher fps')
    ap.add_argument('--intra-refresh', action='store_true',
                     help='sck-x264 only: x264 periodic intra refresh instead of big keyframes (smoother, no pulse)')
    ap.add_argument('--encoder', choices=('libx264', 'h264_videotoolbox'), default='libx264',
                     help='avfoundation fallback only. libx264 hard-caps frame size via nal-hrd=cbr; '
                          'h264_videotoolbox (hardware) is faster but its keyframes can exceed the '
                          'goggles frame guard regardless of bitrate')
    ap.add_argument('--seconds', type=float, default=0, help='0 = run until Ctrl+C')
    ap.add_argument('--list-displays', action='store_true', help='print avfoundation device indices and exit')
    args = ap.parse_args()

    if args.list_displays:
        list_displays(args.ffmpeg)
        return

    here = Path(__file__).resolve().parent
    orchestrator = Path(args.orchestrator) if args.orchestrator else next(
        (c for c in (here / 'orchestrator', here / 'sgl_src' / 'orchestrator') if (c / 'goggles_usb.py').exists()),
        None)
    eyepiece = Path(args.eyepiece) if args.eyepiece else next(
        (c for c in (here / 'eyepiece-pc', here / 'sgl_src' / 'eyepiece-pc') if (c / 'annexb.py').exists()), None)
    if not orchestrator or not eyepiece:
        print('Pass --orchestrator and --eyepiece (paths into the cloned shramko-goggles-link repo).',
              file=sys.stderr)
        sys.exit(2)

    goggles_usb, bridge_goggles2, duml, annexb = find_modules(orchestrator, eyepiece)

    print('Abriendo el dispositivo DJI (VID 0x2CA3 / PID 0x0020)...')
    try:
        g = goggles_usb.Goggles.open()
    except goggles_usb.NotConnected as e:
        print('No conectado: %s' % e)
        sys.exit(1)
    if not g.links:
        print('Dispositivo DJI encontrado pero sin enlace USB que coincida con los puertos DUML esperados.')
        sys.exit(1)
    link = g.links[0]
    link.open()
    seq = SeqCounter()
    stop = threading.Event()

    def on_event(event, **fields):
        print('[%s] %s' % (event, fields))

    try:
        inner = LinkAdapter(link)
        guarded = bridge_goggles2.GuardedTransport(inner, on_event=on_event)
        print('Pidiendo identidad (unico paquete DUML "identity", stage 1)...')
        identity = bridge_goggles2.probe_identity(guarded, bridge_goggles2.PROBE_SEQ)
        if identity is None or identity.code not in bridge_goggles2.MODELS:
            print('Sin respuesta valida de Goggles 2 / Integra: %s' %
                  (identity.text if identity else 'silencio'))
            print('Abre en las gafas: More > DJI Virtual Flight, y reintenta.')
            sys.exit(1)
        print('Identidad: "%s" -> %s' % (identity.text, bridge_goggles2.MODELS[identity.code]))
        guarded.open_stage2()

        print('Enviando "simulator mode" (una vez)...')
        guarded.write(bridge_goggles2.build_packet('simulator mode', seq.next()))

        def heartbeat_loop():
            while not stop.is_set():
                try:
                    guarded.write(bridge_goggles2.build_packet('heartbeat', seq.next()))
                except Exception as e:  # noqa: BLE001 - a dead link ends the loop, main() reports it
                    print('heartbeat: %s' % e)
                    return
                stop.wait(1.0)

        hb = threading.Thread(target=heartbeat_loop, daemon=True)
        hb.start()

        def reader_loop():
            """Read-only: drains the USB IN endpoint for the rest of the run and prints whatever the goggles
            send back (parsed as DUML packets when possible), so we can see any rejection/error/status frame
            the goggles emit in response to the video stream -- currently nothing else in this script looks at
            this traffic at all once stage 2 opens."""
            while not stop.is_set():
                try:
                    data = inner.read(timeout_ms=200)
                except Exception as e:  # noqa: BLE001 - a dead link ends the loop, main() reports it elsewhere
                    print('[reader] %s' % e)
                    return
                if not data:
                    continue
                try:
                    pkts = bridge_goggles2.parse_packets(data)
                except Exception as e:  # noqa: BLE001 - still show the raw bytes if parsing itself fails
                    print('[reader] %d bytes, no se pudieron parsear como DUML (%s): %s' %
                          (len(data), e, data[:64].hex()))
                    continue
                if not pkts:
                    print('[reader] %d bytes sin paquetes DUML reconocidos: %s' % (len(data), data[:64].hex()))
                    continue
                for p in pkts:
                    print('[reader] cmd=%s sender=%s receiver=%s flags=0x%02x payload=%d bytes: %s' %
                          (getattr(p, 'cmd', '?'), getattr(p, 'sender', '?'), getattr(p, 'receiver', '?'),
                           getattr(p, 'flags', 0), len(getattr(p, 'payload', b'')),
                           getattr(p, 'payload', b'')[:48].hex()))

        rd = threading.Thread(target=reader_loop, daemon=True)
        rd.start()

        print('Abre en las gafas: More > DJI Virtual Flight, si no lo has hecho ya.')
        feeder = None
        if args.capture in ('screencapturekit', 'sck-x264'):
            source = Path(args.swift_source) if args.swift_source else next(
                (c for c in (here / 'mac_capture.swift', here / 'sgl_src' / 'mac_capture.swift') if c.exists()),
                None)
            if not source:
                print('No encuentro mac_capture.swift (pasa --swift-source o ponlo junto al script).',
                      file=sys.stderr)
                sys.exit(2)
            print('Compilando (si hace falta) el helper Swift/ScreenCaptureKit...')
            try:
                helper = build_swift_helper(source)
            except RuntimeError as e:
                print(str(e), file=sys.stderr)
                sys.exit(1)
            if args.capture == 'sck-x264':
                print('Lanzando captura ScreenCaptureKit (NV12 crudo) -> ffmpeg libx264 (VBV duro)...')
                feeder = subprocess.Popen(
                    swift_capture_command(helper, args.display, args.fps, args.capture_fps or 240,
                                          args.bitrate_mbps, args.keyframe_seconds, args.h264_profile,
                                          not args.hide_cursor, fmt='raw'),
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                cmd = rawpipe_x264_command(args.ffmpeg, args.fps, args.bitrate_mbps,
                                           args.keyframe_seconds, args.intra_refresh, args.x264_threads)
            else:
                print('Lanzando el helper nativo (ScreenCaptureKit + VideoToolbox)...')
                cmd = swift_capture_command(helper, args.display, args.fps, args.capture_fps or 240,
                                             args.bitrate_mbps, args.keyframe_seconds, args.h264_profile,
                                             not args.hide_cursor)
        elif args.capture == 'testsrc':
            print('Lanzando ffmpeg (patron sintetico libavfilter, sin captura de pantalla)...')
            cmd = testsrc_command(args.ffmpeg, args.fps, args.bitrate_mbps)
        else:
            print('Lanzando ffmpeg (avfoundation + %s)...' % args.encoder)
            cmd = ffmpeg_command(args.ffmpeg, args.display, args.fps, args.bitrate_mbps, args.encoder)
        if feeder is not None:
            proc = subprocess.Popen(cmd, stdin=feeder.stdout, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            feeder.stdout.close()
        else:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

        splitter = annexb.AccessUnitSplitter()
        chunk_id = 0
        t0 = time.monotonic()
        frames_sent = 0
        try:
            while True:
                if args.seconds and time.monotonic() - t0 >= args.seconds:
                    print('Parado tras %.1f s (--seconds).' % args.seconds)
                    break
                data = proc.stdout.read(65536)
                if not data:
                    err = proc.stderr.read().decode('utf-8', 'replace')
                    print('ffmpeg termino. stderr:\n%s' % err)
                    break
                for au in splitter.feed(data):
                    frags, chunk_id = video_fragments(bridge_goggles2, au, chunk_id)
                    packets = b''.join(build_video_packet(bridge_goggles2, duml, seq.next(), p) for p in frags)
                    try:
                        guarded.write(packets)
                        frames_sent += 1
                    except bridge_goggles2.FrameTooLarge as e:
                        print('El guard de tamano de frame paro el envio: %s' % e)
                        raise SystemExit(1)
        except KeyboardInterrupt:
            print('\nCtrl+C. Parando.')
        finally:
            stop.set()
            if feeder is not None:
                feeder.terminate()
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
            print('Frames enviados: %d' % frames_sent)
    finally:
        stop.set()
        link.close()


if __name__ == '__main__':
    main()
