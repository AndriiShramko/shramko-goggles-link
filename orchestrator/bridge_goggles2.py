"""Goggles 2 / Integra path ("path A" in docs/ARCHITECTURE.md): the PC screen into stock DJI Goggles 2
(zv900) or DJI Goggles Integra (zv901) while they show More > DJI Virtual Flight, through goggles-bridge
(Ammaar-Alam, GPL-3.0). The goggles keep their firmware; nothing is written to them.

Experimental. The launcher reaches this module only with --experimental-bridge (device_profiles.BRIDGE_FLAG).
Without the flag it behaves as 1.3.1: these models are refused and nothing is sent to them.

What this path sends, and nothing else: whole packets of TEMPLATES (heartbeat 00/00, identity 00/ff,
simulator mode 0b/1a, video 0b/53, each with its fixed route, flags and payload). GuardedTransport reads every
outgoing USB write and refuses anything else; on a new open only the identity request goes out (stage 1),
the rest only after the goggles named themselves (stage 2). So no service mode (cmd 0x64), no ADB, no
command scan, no file ever reaches a device on this path. The device is
chosen by its USB bus name / port from PnP data, never "the first DJI device" (two DJI devices share 2ca3:0020).
The PC's driver is never changed here: the DJI driver 5.0.0.7 (libusb0_device, from DJI Assistant 2
Consumer Drones Series) is required and WinUSB is not bound for these models.

Frame guard: a frame of about 65 KB or more can leave the goggles' screen black until they are power-cycled.
goggles-bridge caps the encoder buffer at MAX_FRAME_BYTES (56 000 bytes) and skips larger frames on Windows;
GuardedTransport measures every frame across writes on every OS: a larger frame of which nothing went out is
dropped whole and sending goes on from the next keyframe in the same session; three such drops within 10 s,
no keyframe within 3 s of a drop, or a frame that grows past the limit after part of it was written, stop the
stream. These limits are never raised.

goggles-bridge is a dependency: scripts/fetch_upstreams.ps1 (Linux, macOS: fetch_upstreams.sh) puts it in
_upstream/goggles-bridge at the commit in scripts/upstreams.txt. It is not copied into this tree and its files
keep their licence. The installer carries the files the manifest lists, unmodified, under BUNDLE_DIR
(packaging/ShramkoGogglesLink-Setup.spec calls bundle_datas, which refuses the build on any difference); the
frozen program checks them again before import.

No head tracking on this path: Virtual Flight sends no pose to the PC.

The ffmpeg command (train 1.6.1): goggles-bridge builds it; bridge_command() is the one place that edits it (ddagrab
in one -filter_complex graph; NVENC keyframes: three IDRs in the first 0.3 s, one more at 0.5 s and at 1.5 s, a 1 s
intra-refresh wave, a safety IDR every 30 s) and check_settings() checks the edited list. Before the goggles are contacted the encoder is warmed with
that exact command (prewarm_encoder: upstream's check_encoder, one frame); a failure falls back to 60 fps, then to
60 fps at 16 Mbps, then to another capture or the other card's encoder, then to the processor (libx264, lane
186-bridge-x264) or, where it is not slower than the processor, to Intel Quick Sync (bridge_intel, lane 187-small), and with none passing the run ends before any packet (stage C). Test switches for the live A/B
(not user options): SHRAMKO_BRIDGE_ENC=new|160|new60, SHRAMKO_BRIDGE_F1=off|restart and
SHRAMKO_BRIDGE_PREWARM=on|off. A Goggles 2 (ZV900) gets the picture
only with the window's risk-box consent (contract C1, --goggles2-consent); the Integra (ZV901) never needs it.

Part of Shramko Goggles Link, AGPL-3.0-or-later.
"""
import collections
import errno
import hashlib
import importlib.abc
import importlib.machinery
import importlib.util
import os
import re
import struct
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import _paths
import device_profiles
import duml
import bridge_intel
import ffmpeg_copy
import integra_native
import screen_region

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
FLAG = device_profiles.BRIDGE_FLAG
UPSTREAM_ENV = 'SHRAMKO_GOGGLES_BRIDGE'           # another checkout of goggles-bridge (source runs only; D8)
UPSTREAM_DIR = REPO / '_upstream' / 'goggles-bridge'
UPSTREAM_PACKAGE = 'goggles_bridge'
PINNED_COMMIT = 'f15306426c0ba063daec9acf4dfdcf4538f5be69'      # as in scripts/upstreams.txt: goggles-bridge 0.3.2
MANIFEST_NAME = 'goggles_bridge.sha256'
MANIFEST = HERE / MANIFEST_NAME                   # SHA-256 of every file of goggles_bridge/ at PINNED_COMMIT (D13)
BUNDLE_DIR = 'goggles-bridge'                     # in the frozen bundle: <bundle>/goggles-bridge/goggles_bridge/...
UPSTREAM_GUI = UPSTREAM_PACKAGE + '/app/'         # upstream's window program: bundled as data, never imported here
FETCH_HINT = ('powershell -ExecutionPolicy Bypass -File scripts\\fetch_upstreams.ps1' if os.name == 'nt'
              else 'bash scripts/fetch_upstreams.sh')                # source runs only
BUNDLE_HINT = 'Download the installer again from the project page.'                      # frozen build
DJI_ASSISTANT = 'https://www.dji.com/downloads/softwares/dji-assistant-2-consumer-drones-series'
DRIVER_SERVICE = 'libusb0_device'                 # DJI driver 5.0.0.7 on the control interface MI_04

MAX_FRAME_BYTES = 56_000                          # = goggles_bridge.engine.MAX_FRAME_BYTES; never raised
MAX_VBV_BITS = MAX_FRAME_BYTES * 8
# DUML V1 on the wire: 1023-byte packets, 13 bytes framing + 32 bytes video metadata, 978 encoded bytes each
V1_PACKET, V1_FRAMING, V1_CHUNK = 1023, 45, 978
V1_HEADER = 13
VIDEO_HEADER, VIDEO_LAST = 32, 2                  # video payload: 32-byte header, byte 2 = 1 on a frame's last packet

HEARTBEAT, IDENTITY, SIM_MODE, VIDEO = (0x00, 0x00), (0x00, 0xFF), (0x0B, 0x1A), (0x0B, 0x53)
# Addresses: type in the low 5 bits, index in the high 3. Flags byte: response bit 0x80, ack type in bits 5-6,
# encryption in bits 0-2; control packets go out with ack 2 (0x40), video with 0, never a response or encrypted.
HOST_ADDR = 10 | (1 << 5)                         # the PC, 10/1
GOGGLES_0, GOGGLES_1 = 28, 28 | (1 << 5)          # the goggles, 28/0 and 28/1
FLAGS_CONTROL, FLAGS_VIDEO = 0x40, 0x00
Template = collections.namedtuple('Template', 'cmd receiver flags payload')     # payload None: video, checked by size
# The whole packets this path ever sends (sender 10/1, version 1, both CRCs valid), by name.
TEMPLATES = {
    'heartbeat': Template(HEARTBEAT, GOGGLES_0, FLAGS_CONTROL, bytes.fromhex('000020000000')),
    'identity': Template(IDENTITY, GOGGLES_1, FLAGS_CONTROL, b'\x00'),
    'simulator mode': Template(SIM_MODE, GOGGLES_0, FLAGS_CONTROL, bytes.fromhex('01010000')),
    'video': Template(VIDEO, GOGGLES_1, FLAGS_VIDEO, None),
}
# Stage 1: a new open, the goggles have not named themselves. Stage 2: exact Goggles 2 / Integra identity.
# (A lead amendment N1 would add 'heartbeat' to stage 1 for the probe only: see the lane plan, S7.)
STAGE_TEMPLATES = {1: ('identity',), 2: ('heartbeat', 'identity', 'simulator mode', 'video')}
ALLOWED = {t.cmd: name for name, t in TEMPLATES.items()}       # (cmd_set, cmd_id) -> name, for counting and logs
MODELS = {'ZV900': 'DJI Goggles 2', 'ZV901': 'DJI Goggles Integra'}      # identity codes this path streams to

FPS_CHOICES = (60, 100)                           # only what ran live on Goggles 2 (t4-c r1 m1)
STOP_TEXT = '\nStopped. Nothing more is sent to the goggles.'      # Ctrl+C: what the program did, nothing more
BITRATE_CHOICES = (8, 10, 12, 16, 20, 24, 30, 32, 40)
ENCODERS = {'nvenc': 'nvenc', 'h264_nvenc': 'nvenc', 'amf': 'amf', 'h264_amf': 'amf', 'qsv': 'qsv', 'h264_qsv': 'qsv',
            'libx264': 'libx264', 'x264': 'libx264'}      # lane 187-small (finding 1): --encoder=libx264 forces the processor
CAPTURES = ('gfxcapture', 'ddagrab')
# t4-c r2 R2: the bridge path's default capture. goggles-bridge f153064 defaults NVENC to gfxcapture, whose pacing
# filter (select + setpts=N/...) sends no picture while the screen is still; its engine then restarts the capture
# after SILENT_SECONDS = 5 (engine.py, "FFmpeg 9.0 sends no pictures on a still screen"). ddagrab sends at the asked
# rate on a still screen (live: Integra 01.09 on RTX 4070, 3,122 frames in 60 s, no restart; Integra 03.12 on a
# hybrid laptop, 1,246.9 s), and it is the capture that works where gfxcapture + NVENC cannot open the encoder.
DEFAULT_CAPTURE = 'ddagrab'
# Lane 181-g2: a Goggles 2 (ZV900) runs goggles-bridge f153064 as that project's own users run it on Goggles 2
# (its issues #27 + #32, #52, #53): its default capture (gfxcapture with NVENC, ddagrab with AMF) and its encoder
# command unchanged (mode '160': a keyframe every 3 s, every 0.1 s in the first 3 s). The ddagrab default (R2) and
# the 1.6.1 keyframe policy were tuned and checked on Integra only and never ran on a Goggles 2; goggles-bridge #32
# found that Goggles 2 that miss the opening keyframe stay black, the risk our 1.6.1 note names for its 30-s IDR.
UPSTREAM_AS_IS_MODELS = ('ZV900',)
UPSTREAM_AS_IS_LOG = ("bridge path: Goggles 2 (ZV900): goggles-bridge's own capture default and encoder command "
                      "(lane 181-g2), encoder command %s")
STILL_SCREEN_TEXT = ('The screen is still: gfxcapture sends no picture then, so the capture restarts about every '
                     '5 s; the goggles keep the last picture.\n  For a steady picture start with --capture=ddagrab '
                     '(the default).')
SECONDS_STOP_TEXT = '\nStopped after %d s (--bridge-seconds). Nothing more is sent to the goggles.'
VALUE_OPTIONS = ('--fps', '--encoder', '--capture', '--bridge-bitrate-mbps', '--bridge-seconds')
PROBE_FLAG = '--bridge-probe'                     # diagnostic (D16): one identity request, print the reply, exit
BRIDGE_FLAGS = (PROBE_FLAG,)                      # bare flags of this path, accepted only with FLAG
# Identity probe (D12): one identity write per attempt, replies read for up to 1.5 s in 500 ms reads; at most
# 3 attempts without a valid reply per run, counted across reconnects and never reset.
PROBE_ATTEMPTS, PROBE_WINDOW_S, PROBE_READ_MS, PROBE_MAX_READS = 3, 1.5, 500, 30
PROBE_SEQ = 0x2700                                # sequence of attempt k is PROBE_SEQ + k
RESPONSE_BIT = 0x80
IDENTITY_TEXT = re.compile(rb'E3T (ZV90[01])(?= |\x00|\Z)')     # D11: byte-exact, case-sensitive, at the start
GOGGLES3_TEXT = re.compile(r'E3T ZV902(?= |\Z)')    # 1.6.7 F3: on Identity.text (it ends at the first NUL)
HINT_AFTER_S, REMIND_EVERY_S = 12.0, 25.0

EXPERIMENTAL_NOTICE = ('Experimental: DJI Goggles 2 / Goggles Integra path (--experimental-bridge). The goggles keep '
                       'their firmware;\n  this program sends them only the Virtual Flight handshake and the picture. '
                       'No head tracking on this path.')
VIRTUAL_FLIGHT_HINT = ('On the goggles, open More > DJI Virtual Flight and leave that screen showing.\n'
                       '  The goggles answer, but outside that screen they do not take the picture. '
                       'This window keeps waiting.')
READY_TEXT = 'READY: the first frame was sent to the goggles (no head tracking on this path).'
READY_STOP = 'Put the goggles on. Leave this window open; close it or press Ctrl+C to stop.'
LOST_TEXT = 'The goggles left USB (cable pulled or switched off). Waiting for them to come back...'
BACK_TEXT = 'The goggles are back on USB.'


class BridgeError(RuntimeError):
    """The bridge path cannot run or had to stop; the message is for the window."""


class ForbiddenPacket(BridgeError):
    """A write held a DUML command this path never sends (device-safety rule 2)."""


class FrameTooLarge(BridgeError):
    """A frame over MAX_FRAME_BYTES could not be dropped whole, or such frames kept coming (hard safety rule 2)."""


class Refused(BridgeError):
    """The run stops, nothing more is sent, and the factory refuses every later open (not retried)."""


class IdentityRefused(Refused):
    """The device named another model, or gave no valid identity reply PROBE_ATTEMPTS times."""


class Goggles3Answered(IdentityRefused):
    """The device answered "E3T ZV902" (1.6.7 F3): not for this path, which ends as for any other model. The launcher
    may hand it over to the Goggles 3 path (hand_over.py), which asks it again; anyone else sees the refusal."""


class DeviceRefused(Refused):
    """More than one DJI device on USB, or the one device is not the launcher's pick (D5): refused before any
    write, checked at every open."""


class ConsentRefused(Refused):
    """Contract C1: the identity says DJI Goggles 2 and the session carries no risk-box consent. Nothing but the
    identity request was sent. `code` lets the window open the risk box."""
    code = 'goggles2_needs_consent'


GOGGLES2_CONSENT_FLAG = '--goggles2-consent'      # the launcher passes it only after the window's risk box
GOGGLES2_CONSENT_CODE = ConsentRefused.code
GOGGLES2_CONSENT_TEXT = ('These are DJI Goggles 2 (experimental): open the Goggles screen and confirm the risk box '
                         'first.')


class BusyClaim(Refused):
    """Another program (most likely DJI Assistant 2) holds interface 4: the run stops with BUSY_TEXT (D17), no
    waiting loop, no attempt counted, nothing written."""


class AssistantRefused(Refused):
    """DJI Assistant 2 runs (it may be updating these goggles' firmware): checked before every open, a reconnect
    included; nothing is opened and the run ends (the launcher says its ASSISTANT_OPEN_TEXT)."""


class AssistantUnknownRefused(AssistantRefused):
    """Lead decision A1: the check for DJI Assistant 2 failed (the process list could not be read): handled as if it
    ran, nothing is opened and the run ends (the launcher says its ASSISTANT_UNKNOWN_TEXT)."""


ASSISTANT_RUNS_TEXT = 'DJI Assistant 2 is running: nothing more is sent to the goggles.'
ASSISTANT_UNKNOWN_RUNS_TEXT = 'Could not check whether DJI Assistant 2 is running: nothing more is sent to the goggles.'
BUSY_TEXT = ("Another program holds the goggles' USB link, most likely DJI Assistant 2. Close DJI Assistant 2, "
             'then start again.\n  Nothing was sent to the goggles.')
LIBUSB_ERROR_BUSY = -6                            # libusb1 code
LIBUSB0_ERROR_BUSY = -errno.EBUSY                 # libusb0 returns -errno (PyUSB: backend_error_code)
ERROR_BUSY = 170                                  # Windows: "The requested resource is in use."
LIBUSB0_CLAIM = 'could not claim interface'      # libusb0's own English prefix, then "win error: <Windows text>"


def windows_message(code):
    """The text Windows gives for `code` in the language of this Windows (FormatMessage); '' elsewhere."""
    try:
        import ctypes
        return ctypes.FormatError(code).strip().rstrip('.').strip()
    except Exception:  # noqa: BLE001 - no Windows, no text
        return ''


def ansi_encoding():
    """The code page libusb0 writes its messages in (the ANSI code page of this Windows)."""
    return 'mbcs' if os.name == 'nt' else 'latin-1'


def error_texts(exc):
    """str(exc) and every text argument; bytes (libusb0's message through PyUSB) decoded from the ANSI code page."""
    texts = [str(exc)]
    for a in getattr(exc, 'args', ()):
        if isinstance(a, (bytes, bytearray)):
            texts.append(bytes(a).decode(ansi_encoding(), errors='replace'))
        elif isinstance(a, str):
            texts.append(a)
    return [t.lower() for t in texts]


def is_busy_claim(exc):
    """True when `exc` (or an exception it was raised from) is a busy claim of the USB interface. By code first:
    errno EBUSY, the libusb1 / libusb0 busy codes, Windows ERROR_BUSY (winerror 170), or libusb0's claim message
    carrying the Windows text of ERROR_BUSY in this Windows' own language (FormatMessage, so a French or German
    Windows matches too). English words ("busy", "in use") only as the last fallback. libusb0 itself maps
    ERROR_BUSY to a general code (not checked against its source here), so its text is the code it gives."""
    busy_text = windows_message(ERROR_BUSY).lower()
    seen = 0
    while exc is not None and seen < 8:
        if (getattr(exc, 'errno', None) == errno.EBUSY or getattr(exc, 'winerror', None) == ERROR_BUSY
                or getattr(exc, 'backend_error_code', None) in (LIBUSB_ERROR_BUSY, LIBUSB0_ERROR_BUSY)):
            return True
        texts = error_texts(exc)
        if busy_text and any(LIBUSB0_CLAIM in t and busy_text in t for t in texts):
            return True
        if any('busy' in t or 'in use' in t for t in texts):
            return True
        exc, seen = exc.__cause__ or exc.__context__, seen + 1
    return False


# ---------------------------------------------------------------------------------------------
# The guard: what may go out, and how large a frame may be
# ---------------------------------------------------------------------------------------------

Packet = collections.namedtuple('Packet', 'sender receiver seq flags cmd payload')


def parse_packets(data):
    """Every DUML V1 packet of one USB write, in order, as Packet.

    Checks the 0x55 start, the 10-bit length, version 1, the header CRC-8 and the packet CRC-16; anything
    else raises ForbiddenPacket, so bytes that are not whole, valid V1 packets never go out either."""
    data = bytes(data)
    k, out = 0, []
    while k < len(data):
        if len(data) - k < V1_HEADER or data[k] != 0x55:
            raise ForbiddenPacket('not a DUML V1 packet at byte %d of the write' % k)
        word = struct.unpack_from('<H', data, k + 1)[0]
        size, version = word & 0x3FF, word >> 10
        if size < V1_HEADER or k + size > len(data):
            raise ForbiddenPacket('bad DUML V1 length at byte %d of the write' % k)
        if version != 1:
            raise ForbiddenPacket('DUML version %d at byte %d of the write: this path sends only V1' % (version, k))
        pkt = data[k:k + size]
        if duml.crc8(pkt[:3]) != pkt[3] or duml.crc16(pkt[:-2]) != struct.unpack_from('<H', pkt, size - 2)[0]:
            raise ForbiddenPacket('bad DUML V1 checksum at byte %d of the write' % k)
        out.append(Packet(pkt[4], pkt[5], struct.unpack_from('<H', pkt, 6)[0], pkt[8], (pkt[9], pkt[10]),
                          pkt[11:-2]))
        k += size
    return out


def packets_in(data):
    """(cmd_set, cmd_id) of every DUML V1 packet in one USB write, in order (see parse_packets)."""
    return [p.cmd for p in parse_packets(data)]


def template_of(pkt):
    """The name of the TEMPLATES entry this packet matches as a whole, or None."""
    for name, t in TEMPLATES.items():
        if (pkt.sender, pkt.receiver, pkt.flags, pkt.cmd) != (HOST_ADDR, t.receiver, t.flags, t.cmd):
            continue
        if t.payload is not None:
            return name if pkt.payload == t.payload else None
        size = len(pkt.payload) - VIDEO_HEADER                 # video: 32-byte header + 1 to 978 encoded bytes
        return name if 1 <= size <= V1_CHUNK else None
    return None


def build_packet(name, seq):
    """The bytes of a control template (heartbeat, identity, simulator mode) with sequence `seq`."""
    t = TEMPLATES[name]
    if t.payload is None:
        raise ValueError('%s has no fixed payload' % name)
    body = bytes([HOST_ADDR, t.receiver, seq & 0xFF, (seq >> 8) & 0xFF, t.flags, t.cmd[0], t.cmd[1]]) + t.payload
    return duml.frame(body)


def packet_spans(data):
    """(start, end) of every DUML V1 packet of a write already checked by check_outgoing, in order."""
    data = bytes(data)
    k, spans = 0, []
    while k < len(data):
        size = struct.unpack_from('<H', data, k + 1)[0] & 0x3FF
        spans.append((k, k + size))
        k += size
    return spans


def starts_keyframe(payload):
    """True when the first video packet of a frame carries an SPS (7) or IDR slice (5): a picture the
    decoder can start from. The NAL headers follow Annex-B start codes in the encoded bytes."""
    body = bytes(payload[VIDEO_HEADER:])
    k = body.find(b'\0\0\1')
    while k != -1 and k + 3 < len(body):
        if body[k + 3] & 0x1F in (5, 7):
            return True
        k = body.find(b'\0\0\1', k + 3)
    return False


def check_outgoing(data, stage=1):
    """The packets of one write; ForbiddenPacket unless every packet is a whole template of `stage`
    (STAGE_TEMPLATES) and video is not mixed with control packets in the same write."""
    if stage not in STAGE_TEMPLATES:
        raise ForbiddenPacket('unknown guard stage %r' % (stage,))
    allowed = STAGE_TEMPLATES[stage]
    pkts = parse_packets(data)
    for p in pkts:
        name = template_of(p)
        if name is None:
            raise ForbiddenPacket('refused to send DUML %02x/%02x from %02x to %02x, flags %02x, %d payload bytes: '
                                  'not one of the packets this path sends (%s)'
                                  % (p.cmd[0], p.cmd[1], p.sender, p.receiver, p.flags, len(p.payload),
                                     ', '.join(TEMPLATES)))
        if name not in allowed:
            raise ForbiddenPacket('refused to send %s (DUML %02x/%02x) in guard stage %d: before the goggles named '
                                  'themselves only %s goes out' % (name, p.cmd[0], p.cmd[1], stage, ', '.join(allowed)))
    kinds = {p.cmd == VIDEO for p in pkts}
    if len(kinds) > 1:
        raise ForbiddenPacket('refused a write that mixes video with control packets')
    return pkts


def wire_limit(frame_bytes=MAX_FRAME_BYTES):
    """Bytes one video frame of `frame_bytes` takes on the wire once packetized (978 encoded bytes a packet)."""
    full, rest = divmod(frame_bytes, V1_CHUNK)
    return full * V1_PACKET + (rest + V1_FRAMING if rest else 0)


class GuardedTransport:
    """The upstream USB transport behind the whole-packet guard and the frame guard.

    Stage 1 (every new transport): only the identity template goes out. open_stage2() is called by the
    wrapper's identity probe after an exact Goggles 2 / Integra reply on this open; then the four templates
    of STAGE_TEMPLATES[2] go out. A reconnect builds a new transport, so it starts in stage 1 again.

    write(): every packet must be a whole template of the current stage; a write never mixes video with
    control packets. The frame guard adds the encoded bytes of the video packets across writes until the
    packet with the last-fragment flag. A frame over MAX_FRAME_BYTES of which nothing has gone out yet is
    dropped whole (its packets are not written; the 'frame_dropped' event reports it), and the frames after it
    are dropped until one that starts with a keyframe (later frames reference the dropped one); the session
    is kept (live, Goggles 2 rejected simulator mode with d6 after a reconnect). DROP_LIMIT drops within
    DROP_WINDOW_S, or a frame that grows past the limit after part of it was written (bytes that went out
    cannot be taken back), raise FrameTooLarge, and every later write is refused.
    The wait for that keyframe is bounded: a frame that starts RESYNC_LIMIT_S or more after the drop while no
    keyframe has gone out stops the stream exactly as the first oversize frame did before resync existed (same
    message, same 'frame_guard' event), so the picture never stays frozen with the session open.
    On Windows goggles-bridge skips such frames before they get here; on other systems this is the only guard."""

    DROP_LIMIT, DROP_WINDOW_S = 3, 10.0
    # Keyframes come every 1 s on this path (goggles-bridge's AVFoundation settings and the libx264 candidates
    # in docs/research/goggles2: 6 keyframes in a 6 s clip), so a healthy stream offers one within about 1 s;
    # 3 s is three GOPs, fps-independent (60 and 100 fps), and well inside DROP_WINDOW_S.
    RESYNC_LIMIT_S = 3.0

    def __init__(self, inner, on_event=None, limit=MAX_FRAME_BYTES, stage=1, clock=time.monotonic, on_frame=None):
        if stage not in STAGE_TEMPLATES:
            raise ValueError('unknown guard stage %r' % (stage,))
        self.inner = inner
        self.on_event = on_event or (lambda event, **fields: None)
        self.on_frame = on_frame          # stage C log: on_frame(frame_bytes, keyframe, sent) once a frame is complete
        self.frame_key = False            # the frame in progress started with a keyframe
        self.limit = limit
        self.stage = stage
        self.frame_bytes = 0              # encoded bytes of the video frame in progress
        self.frame_written = False        # part of the frame in progress already went out in an earlier write
        self.frame_dropping = False       # the frame in progress is being dropped
        self.resync = False               # drop frames until one starts with a keyframe
        self.resync_since = None          # clock time of the drop that started the resync
        self.resync_frame = (0, 0)        # (wire bytes, frame bytes) of that dropped frame, for the stop event
        self.drops = []                   # clock times of dropped oversize frames
        self.clock = clock
        self.stopped = None               # the FrameTooLarge message once the guard stopped the stream
        self.sent = {}                    # (cmd_set, cmd_id) -> packets written

    def open_stage2(self):
        """The goggles named themselves as Goggles 2 / Integra on this open: heartbeat, simulator mode and
        video may go out from now on. Only the identity probe calls this."""
        self.stage = 2

    def write(self, data):
        data = bytes(data)
        if self.stopped:
            raise FrameTooLarge(self.stopped)
        pkts = check_outgoing(data, self.stage)
        if not pkts or pkts[0].cmd != VIDEO:              # control write (never mixed with video)
            self.inner.write(data)
            for p in pkts:
                self.sent[p.cmd] = self.sent.get(p.cmd, 0) + 1
            return
        spans = packet_spans(data)
        keep = []                                         # indexes of the packets that go out
        frame, written, dropping = self.frame_bytes, self.frame_written, self.frame_dropping
        start = len(keep)                                 # first kept packet of the frame in progress
        done = []                                         # (frame bytes, keyframe, sent) of frames completed here
        for i, p in enumerate(pkts):
            if frame == 0 and not dropping:               # a new frame starts with this packet
                start = len(keep)
                written = False
                self.frame_key = starts_keyframe(p.payload)
                if self.resync:
                    self._resync_bound()
                    if not starts_keyframe(p.payload):
                        dropping = True
            frame += len(p.payload) - VIDEO_HEADER
            if not dropping and frame > self.limit:
                if written:
                    self._stop(len(data), frame, 'A frame grew past %d bytes after part of it was written'
                               % self.limit)
                del keep[start:]                          # nothing of this frame goes out
                dropping, self.resync = True, True
                self._dropped(len(data), frame)
            if not dropping:
                keep.append(i)
            if p.payload[VIDEO_LAST] == 1:
                if not dropping and self.resync:
                    self.resync = False                  # this frame started with a keyframe and was sent whole
                    self.resync_since = None
                done.append((frame, self.frame_key, not dropping))
                frame, written, dropping = 0, False, False
        if keep:
            self.inner.write(b''.join(data[spans[i][0]:spans[i][1]] for i in keep))
            for i in keep:
                self.sent[pkts[i].cmd] = self.sent.get(pkts[i].cmd, 0) + 1
        self.frame_bytes, self.frame_dropping = frame, dropping
        self.frame_written = bool(frame) and not dropping and (written or bool(keep[start:]))
        if self.on_frame is not None:
            for frame_bytes, key, sent in done:
                try:
                    self.on_frame(frame_bytes, key, sent)
                except Exception:  # noqa: BLE001 - a log hook never stops the stream
                    pass

    def _resync_bound(self):
        """A frame starts while resyncing: stop if no keyframe went out within RESYNC_LIMIT_S of the drop, with
        the message and event of the stop at the first oversize frame (main before resync)."""
        if self.resync_since is None or self.clock() - self.resync_since < self.RESYNC_LIMIT_S:
            return
        wire_bytes, frame_bytes = self.resync_frame
        self.stopped = ('A frame larger than the goggles accept (over %d bytes) reached the guard; it was '
                        'not sent. The stream stopped; lower the bitrate (--bridge-bitrate-mbps=16)' % self.limit)
        self.on_event('frame_guard', wire_bytes=wire_bytes, frame_bytes=frame_bytes, limit=self.limit, dropped=1)
        raise FrameTooLarge(self.stopped)

    def _dropped(self, wire_bytes, frame_bytes):
        now = self.clock()
        if self.resync_since is None:
            self.resync_since, self.resync_frame = now, (wire_bytes, frame_bytes)
        self.drops = [t for t in self.drops if now - t < self.DROP_WINDOW_S] + [now]
        self.on_event('frame_dropped', wire_bytes=wire_bytes, frame_bytes=frame_bytes, limit=self.limit,
                      dropped=len(self.drops))
        if len(self.drops) >= self.DROP_LIMIT:
            self._stop(wire_bytes, frame_bytes, '%d frames over %d bytes within %d s'
                       % (len(self.drops), self.limit, self.DROP_WINDOW_S))

    def _stop(self, wire_bytes, frame_bytes, why):
        self.stopped = ('%s; they were not sent. The stream stopped; lower the bitrate (--bridge-bitrate-mbps=16)'
                        % why)
        self.on_event('frame_guard', wire_bytes=wire_bytes, frame_bytes=frame_bytes, limit=self.limit,
                      dropped=max(1, len(self.drops)))
        raise FrameTooLarge(self.stopped)

    def read(self, timeout_ms=100):
        return self.inner.read(timeout_ms)

    def close(self):
        close = getattr(self.inner, 'close', None)
        if close is not None:
            close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        exit_ = getattr(self.inner, '__exit__', None)
        if exit_ is not None:
            return exit_(*exc)
        self.close()
        return False


# ---------------------------------------------------------------------------------------------
# The identity probe: stage 1 of every open (D3, D11, D12)
# ---------------------------------------------------------------------------------------------

Identity = collections.namedtuple('Identity', 'code text')      # code 'ZV900' / 'ZV901', or None: another model


def incoming_packets(data):
    """Every CRC-valid DUML V1 packet found in bytes read from the device, as Packet; anything else is skipped."""
    data = bytes(data)
    k, out = 0, []
    while k <= len(data) - V1_HEADER:
        if data[k] != 0x55:
            k += 1
            continue
        word = struct.unpack_from('<H', data, k + 1)[0]
        size, version = word & 0x3FF, word >> 10
        pkt = data[k:k + size]
        if (version != 1 or size < V1_HEADER or len(pkt) < size or duml.crc8(pkt[:3]) != pkt[3]
                or duml.crc16(pkt[:-2]) != struct.unpack_from('<H', pkt, size - 2)[0]):
            k += 1
            continue
        out.append(Packet(pkt[4], pkt[5], struct.unpack_from('<H', pkt, 6)[0], pkt[8], (pkt[9], pkt[10]),
                          pkt[11:-2]))
        k += size
    return out


def reply_text(body):
    """The identity text of a reply body (after the status byte) for the window: up to the first NUL, printable."""
    raw = bytes(body).split(b'\x00', 1)[0][:80]
    return ''.join(chr(c) if 32 <= c < 127 else '?' for c in raw)


def match_identity(reply, seq):
    """Identity of the goggles' reply to our identity request `seq` found in `reply` (bytes read), or None.

    A reply counts only as a CRC-valid V1 packet with the response bit, command 00/ff, sender 28/1, receiver
    10/1, sequence `seq` and status 00. Its code is 'ZV900' or 'ZV901' only when the text starts byte-exact
    and case-sensitive with 'E3T ZV900' / 'E3T ZV901' followed by a space, NUL or the end (D11); any other
    text gives code None (another model: the caller stops)."""
    for p in incoming_packets(reply):
        if (p.cmd != IDENTITY or not p.flags & RESPONSE_BIT or p.sender != GOGGLES_1 or p.receiver != HOST_ADDR
                or p.seq != seq & 0xFFFF or not p.payload or p.payload[0] != 0):
            continue
        body = p.payload[1:]
        m = IDENTITY_TEXT.match(body)
        return Identity(m.group(1).decode('ascii') if m else None, reply_text(body))
    return None


def probe_identity(inner, seq, *, clock=time.monotonic):
    """Stage 1 of one open: write the identity template with sequence `seq` once through `inner` (the stage-1
    GuardedTransport), then read for up to PROBE_WINDOW_S in PROBE_READ_MS reads. Returns the Identity of the
    reply (see match_identity) or None when no valid reply came. Writes exactly one packet; never opens stage 2."""
    inner.write(build_packet('identity', seq))
    buf, deadline = b'', clock() + PROBE_WINDOW_S
    for _ in range(PROBE_MAX_READS):
        buf = (buf + bytes(inner.read(PROBE_READ_MS) or b''))[-8192:]
        found = match_identity(buf, seq)
        if found is not None or clock() >= deadline:
            return found
    return None


def ask_model_first(dev, pnp, open_inner, dll, log_only, *, clock=time.monotonic, choice=''):
    """1.6.7 F3: one identity request before the encoder test, so that the run knows which goggles it has even on a PC
    whose video card cannot encode for this path. The same request in the same form as at every later open
    (transport_factory): the one-device rule first, then open, the stage-1 guard, probe_identity, close.

    ZV900, ZV901, silence, no device or a failed open: the run goes on as it always did, with all of the engine's
    PROBE_ATTEMPTS (review of F3: goggles still starting up at this request keep their three tries after the encoder
    test). Refused when there is another DJI device or a busy claim; IdentityRefused for any other model
    (Goggles3Answered for ZV902). `choice`: as for transport_factory (several DJI devices, lane 171-multi)."""
    if check_pick(pnp, dev.get('bus_name') or '', dev.get('port') or '', choice, open_inner) is False:
        return                            # gone from USB: the engine waits for it, as before
    try:
        inner = open_inner(dll)
    except BridgeError:
        raise
    except Exception as e:                # before any write: the engine tries again
        log_only('bridge path: identity request before the encoder test: not opened (%s)' % e)
        return
    guarded = GuardedTransport(inner)
    try:
        found = probe_identity(guarded, PROBE_SEQ, clock=clock)
    except BridgeError:
        raise
    except Exception as e:
        log_only('bridge path: identity request before the encoder test failed (%s)' % e)
        return
    finally:
        try:
            guarded.close()
        except Exception as e:  # noqa: BLE001 - e.g. unplugged right now: the engine's own open finds that out
            log_only('bridge path: identity request before the encoder test: the link did not close (%s)' % e)
    if found is None:
        log_only('bridge path: identity request before the encoder test: no valid reply')
        return
    log_only('bridge path: identity before the encoder test: "%s"' % found.text)
    if found.code not in MODELS:
        raise (Goggles3Answered if is_goggles3(found) else IdentityRefused)(refused_text(found))
    return found                          # lead 38: read only by integra_native.start (its FLAG); None above


def is_goggles3(identity):
    """True for an answer that starts exactly with "E3T ZV902" and names no other model."""
    return bool(GOGGLES3_TEXT.match(identity.text)) and device_profiles.code_of(identity.text) == 'zv902'


def refused_text(identity):
    return ('The device answered the identity request as "%s", not as DJI Goggles 2 (E3T ZV900) or Goggles '
            'Integra (E3T ZV901).\n  This path does not stream to it. Only the identity request was sent to it.' % identity.text)


def no_reply_text(attempts):
    return ('The goggles did not answer the identity request (%d tries). Only the identity request was sent to them.\n'
            '  Switch them off and on, plug the cable in again and start again.' % attempts)


# ---------------------------------------------------------------------------------------------
# goggles-bridge, the dependency
# ---------------------------------------------------------------------------------------------

def upstream_root():
    """The goggles-bridge checkout: UPSTREAM_ENV in a source run, else UPSTREAM_DIR. A frozen build ignores the
    environment (D8) and uses the copy in its bundle (BUNDLE_DIR)."""
    if _paths.frozen():
        return Path(_paths.resource_path(BUNDLE_DIR))
    return Path(os.environ.get(UPSTREAM_ENV) or UPSTREAM_DIR)


def manifest_path():
    """The manifest the loader checks against: MANIFEST in a source run, the copy in the bundle when frozen."""
    if _paths.frozen():
        return Path(_paths.resource_path(BUNDLE_DIR + '/' + MANIFEST_NAME))
    return MANIFEST


def _hint():
    return BUNDLE_HINT if _paths.frozen() else 'Fetch it again: ' + FETCH_HINT


def read_manifest(path=None):
    """{'goggles_bridge/<file>': sha256 hex} from a sha256sum-style manifest ('#' lines are comments)."""
    out = {}
    for line in Path(path or manifest_path()).read_text(encoding='ascii').splitlines():
        line = line.strip()
        if line and not line.startswith('#'):
            digest, name = line.split(None, 1)
            out[name.strip().lstrip('*')] = digest.lower()
    return out


def verified_sources(root, manifest=None):
    """Bytes of every file under root/goggles_bridge, checked against the manifest before anything is imported.

    CRLF is read as LF (a Windows checkout); `__pycache__` folders are skipped (the loader never reads bytecode).
    BridgeError when a file is changed, missing or extra. Returns {'goggles_bridge/<file>': bytes}."""
    expected = read_manifest(manifest)
    pkg = Path(root) / UPSTREAM_PACKAGE
    found = {}
    for p in sorted(pkg.rglob('*')):
        if '__pycache__' in p.relative_to(pkg).parts or p.is_dir():
            continue
        found[p.relative_to(root).as_posix()] = p.read_bytes().replace(b'\r\n', b'\n')
    changed = sorted(n for n in expected if n in found and hashlib.sha256(found[n]).hexdigest() != expected[n])
    missing = sorted(set(expected) - set(found))
    extra = sorted(set(found) - set(expected))
    if changed or missing or extra:
        what = ['%s: %s' % (k, ', '.join(v[:3]) + (' ...' if len(v) > 3 else ''))
                for k, v in (('changed', changed), ('missing', missing), ('extra', extra)) if v]
        raise BridgeError('goggles-bridge at %s is not the pinned commit %s (%s). Nothing was imported or sent.\n'
                          '  %s' % (root, PINNED_COMMIT[:7], '; '.join(what), _hint()))
    return found


def upstream_imports(sources):
    """Absolute module names the checked goggles-bridge files import (read with ast, nothing run). PyInstaller
    does not look inside data files, so the build lists them as hidden imports. `from m import n` gives m and
    m.n (n may be a submodule); relative imports and goggles_bridge itself are left out. Files of upstream's
    own window program (UPSTREAM_GUI: pywebview, winreg, update download) are left out too: this program never
    imports them, and a GUI package found in the build Python would enter every run of the installer with its
    PyInstaller hooks, also a run without --experimental-bridge (review r22 M1)."""
    import ast
    names = set()
    for name, data in sources.items():
        if not name.endswith('.py') or name.startswith(UPSTREAM_GUI):
            continue
        for node in ast.walk(ast.parse(data, name)):
            if isinstance(node, ast.Import):
                names.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                names.add(node.module)
                names.update(node.module + '.' + a.name for a in node.names if a.name != '*')
    return sorted(n for n in names if n.split('.')[0] != UPSTREAM_PACKAGE)


def bundle_datas(root=None, manifest=None):
    """For the installer build (packaging/ShramkoGogglesLink-Setup.spec): the PyInstaller `datas` entries of
    goggles-bridge and the modules it imports. Every file is checked with verified_sources first (the same check
    the frozen loader does), so a changed, missing or extra file stops the build with BridgeError. Only the files
    the manifest lists go in, plus the manifest itself, all under BUNDLE_DIR. Reads files only."""
    root = Path(root or upstream_root())
    manifest = Path(manifest or manifest_path())
    if not (root / UPSTREAM_PACKAGE / 'engine.py').is_file():
        raise BridgeError('goggles-bridge is not fetched (%s).\n  Run: %s' % (root, FETCH_HINT))
    sources = verified_sources(root, manifest)
    datas = [(str(root / name), str(Path(BUNDLE_DIR, name).parent)) for name in sorted(read_manifest(manifest))]
    datas.append((str(manifest), BUNDLE_DIR))
    return datas, upstream_imports(sources)


def bundle_line():
    """--selfcheck of the frozen program: one line, whether the bundled goggles-bridge matches its manifest.
    None in a source run (the per-device line there names the fetched checkout). Reads files only."""
    if not _paths.frozen():
        return None
    try:
        n = len(verified_sources(upstream_root(), manifest_path()))
    except (BridgeError, OSError, ValueError) as e:
        return 'FAIL  goggles-bridge in this build does not match its manifest: %s' % str(e).splitlines()[0]
    return 'PASS  goggles-bridge in this build: %d files match the manifest of %s' % (n, PINNED_COMMIT[:7])


class _VerifiedLoader(importlib.abc.Loader):
    """Runs the checked bytes, never the file read again and never bytecode."""

    def __init__(self, path, source):
        self.path, self.source = path, source

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        exec(compile(self.source, self.path, 'exec', dont_inherit=True), module.__dict__)


class _VerifiedFinder(importlib.abc.MetaPathFinder):
    """Finds goggles_bridge and its submodules among the checked sources only; nothing goes on sys.path."""

    def __init__(self, root, sources):
        self.root, self.sources = Path(root), sources

    def find_spec(self, name, path=None, target=None):
        if name != UPSTREAM_PACKAGE and not name.startswith(UPSTREAM_PACKAGE + '.'):
            return None
        rel = name.replace('.', '/')
        for key, is_pkg in ((rel + '/__init__.py', True), (rel + '.py', False)):
            if key in self.sources:
                origin = str(self.root / key)
                spec = importlib.machinery.ModuleSpec(name, _VerifiedLoader(origin, self.sources[key]),
                                                      origin=origin, is_package=is_pkg)
                spec.has_location = True        # __file__ = origin; __path__ stays [] so no other finder looks
                return spec
        raise ModuleNotFoundError('%s is not in the checked goggles-bridge files' % name, name=name)


def _inside(path, root):
    if not path:
        return False
    try:
        return Path(path).resolve().is_relative_to(Path(root).resolve())
    except (OSError, TypeError, ValueError):
        return True


def load_pyusb(root):
    """PyUSB (usb.core, usb.util, usb.backend.libusb0) from the Python install, never from the upstream folder."""
    if 'usb' not in sys.modules:
        try:
            spec = importlib.util.find_spec('usb')
        except (ImportError, ValueError):
            spec = None
        if spec is None:
            raise BridgeError('PyUSB is missing: python -m pip install pyusb. Nothing was sent.')
        if _inside(spec.origin or '', root) or any(_inside(p, root) for p in spec.submodule_search_locations or ()):
            raise BridgeError('A "usb" package inside %s would replace PyUSB; refused before import.' % root)
    import usb.backend.libusb0
    import usb.core
    import usb.util  # noqa: F401 - imported first, before goggles-bridge (D13)
    if _inside(getattr(usb, '__file__', None) or '', root):
        raise BridgeError('PyUSB was loaded from inside %s (%s); refused.' % (root, usb.__file__))
    return usb


def load_upstream(root=None, *, manifest=None):
    """Import goggles-bridge from its fetched checkout (frozen: from the bundle), every file checked against the
    manifest first (D13). No folder is put on sys.path: the package is served by a meta path finder from the
    checked bytes. BridgeError when it is not there, differs from the pin, PyUSB is missing or shadowed, or its
    frame limit differs; nothing is imported or sent then."""
    root = Path(root or upstream_root())
    manifest = manifest or manifest_path()
    if not (root / UPSTREAM_PACKAGE / 'engine.py').is_file():
        if _paths.frozen():
            raise BridgeError('goggles-bridge is missing from this build (%s). Nothing was imported or sent.\n'
                              '  %s' % (root, BUNDLE_HINT))
        raise BridgeError('goggles-bridge is not fetched (%s).\n  Run: %s' % (root, FETCH_HINT))
    sources = verified_sources(root, manifest)
    load_pyusb(root)
    for name in [n for n in sys.modules if n == UPSTREAM_PACKAGE or n.startswith(UPSTREAM_PACKAGE + '.')]:
        del sys.modules[name]
    sys.meta_path[:] = [f for f in sys.meta_path if not isinstance(f, _VerifiedFinder)]
    sys.meta_path.insert(0, _VerifiedFinder(root, sources))
    import goggles_bridge.engine as engine
    import goggles_bridge.session as session
    import goggles_bridge.usb_transport as usb
    if engine.MAX_FRAME_BYTES != MAX_FRAME_BYTES:
        raise BridgeError('goggles-bridge at %s limits frames at %d bytes; this program expects %d. %s'
                          % (root, engine.MAX_FRAME_BYTES, MAX_FRAME_BYTES, _hint()))
    return types.SimpleNamespace(engine=engine, session=session, usb=usb, root=root)


def upstream_commit(root=None):
    """The checked-out goggles-bridge commit (short), from its .git, or '' when unknown or frozen. Reads files
    only."""
    if _paths.frozen():
        return ''
    root = Path(root or upstream_root())
    try:
        head = (root / '.git' / 'HEAD').read_text(encoding='ascii').strip()
        if head.startswith('ref: '):
            head = (root / '.git' / head[5:]).read_text(encoding='ascii').strip()
        return head[:7]
    except OSError:
        return ''


GOGGLES_FFMPEG_ENV = 'GOGGLES_FFMPEG'   # goggles-bridge 0.3.1 (#54): a Goggles 2 user's own FFmpeg (8.1 on GTX 10, #52)
GOGGLES_FFMPEG_IGNORED_LOG = 'bridge path: %s=%s ignored (%s)'      # the run log only
FFMPEG_USED_LOG = 'bridge path: FFmpeg %s'                          # the run log only, every model


def goggles_ffmpeg_problem(path, model):
    """Why GOGGLES_FFMPEG=`path` is not used for `model` (an identity code), or '' when it is: lane 181-g2 reads it
    for a Goggles 2 (E3T ZV900) only, and only as an absolute path to an existing file (a relative one would be
    looked up from whatever folder the program was started in)."""
    if model not in UPSTREAM_AS_IS_MODELS:
        return 'it is read for a Goggles 2 (E3T ZV900) only; this device is %s' % (model or 'not identified')
    if not Path(path).is_absolute():
        return 'not an absolute path'
    if not Path(path).is_file():
        return 'no such file'
    return ''


def ffmpeg_full_path(ffmpeg):
    """The FFmpeg of a run as the run log names it: the absolute path when it names a file, else as given."""
    return os.path.abspath(ffmpeg) if ffmpeg and Path(ffmpeg).is_file() else str(ffmpeg)


def find_ffmpeg(model=None, log=None):
    """FFmpeg for this path. A Goggles 2 (`model` 'ZV900') first takes GOGGLES_FFMPEG when it is an absolute path
    to an existing file (goggles-bridge 0.3.1, #54); for any other model, a relative path or a missing file the
    variable is ignored and `log` gets one line why. Then, frozen: the ffmpeg.exe in the bundle (it has
    h264_nvenc and ddagrab). Else, and when the bundle has none: SHRAMKO_FFMPEG, the absolute folders of PATH in
    order, or winget's links folder; else None. No shutil.which: on Windows it looks in the current folder first
    (m5), and a relative PATH entry ('.', '') is skipped for the same reason."""
    own = os.environ.get(GOGGLES_FFMPEG_ENV, '')
    if own:
        why = goggles_ffmpeg_problem(own, model)
        if not why:
            return str(Path(own))
        if log:
            log(GOGGLES_FFMPEG_IGNORED_LOG % (GOGGLES_FFMPEG_ENV, own, why))
    bundled = _paths.bundled_exe('ffmpeg.exe')
    if bundled and Path(bundled).is_file():
        return str(Path(bundled))
    p = os.environ.get('SHRAMKO_FFMPEG', '')
    if p and Path(p).is_file():
        return str(Path(p))
    folders = os.environ.get('PATH', '').split(os.pathsep)
    folders.append(str(Path(os.environ.get('LOCALAPPDATA', ''), 'Microsoft', 'WinGet', 'Links')))
    name = 'ffmpeg.exe' if os.name == 'nt' else 'ffmpeg'
    for folder in folders:
        folder = folder.strip().strip('"')
        if not folder or not os.path.isabs(folder):
            continue
        p = Path(folder) / name
        if p.is_file():
            return str(p)
    return None


def parse_options(argv):
    """Stream options from the launcher's argv (--name=value), checked here so a typo never starts a run."""
    opts = dict(fps=None, bitrate_mbps=None, seconds=0, capture=None, encoder=None, once='--once' in argv,
                probe=PROBE_FLAG in argv)
    for a in argv:
        if '=' not in a or not a.startswith(VALUE_OPTIONS):
            continue
        name, value = a.split('=', 1)
        if name == '--fps':
            if not value.isdigit() or int(value) not in FPS_CHOICES:
                raise BridgeError('--fps on this path: %s' % ', '.join(map(str, FPS_CHOICES)))
            opts['fps'] = int(value)
        elif name == '--bridge-bitrate-mbps':
            if not value.isdigit() or int(value) not in BITRATE_CHOICES:
                raise BridgeError('--bridge-bitrate-mbps: %s' % ', '.join(map(str, BITRATE_CHOICES)))
            opts['bitrate_mbps'] = int(value)
        elif name == '--bridge-seconds':
            if not value.isdigit() or not 0 <= int(value) <= 3600:
                raise BridgeError('--bridge-seconds: 0 (no limit) to 3600')
            opts['seconds'] = int(value)
        elif name == '--encoder':
            if value.lower() not in ENCODERS:
                raise BridgeError('--encoder on this path: nvenc (NVIDIA), amf (AMD), qsv (Intel) or libx264 (the '
                                  'processor). Without it the program tests the graphics card and uses the processor '
                                  'when the card cannot encode')
            opts['encoder'] = ENCODERS[value.lower()]
        elif name == '--capture':
            if value.lower() not in CAPTURES:
                raise BridgeError('--capture on this path: %s' % ' or '.join(CAPTURES))
            opts['capture'] = value.lower()
    return opts


def make_settings(up, opts, dll, ffmpeg):
    if opts.get('encoder') == bridge_intel.WORD:  # lane 187-small: --encoder=qsv; goggles-bridge f153064 has no such encoder
        return intel_settings(up, opts, dll, ffmpeg, opts.get('capture') or DEFAULT_CAPTURE)
    if opts.get('encoder') == X264:               # lane 187-small (finding 1): --encoder=libx264; the processor by hand
        return x264_settings(up, opts, dll, ffmpeg, opts.get('capture') or DEFAULT_CAPTURE)
    kw = {k: v for k, v in opts.items() if k in ('fps', 'bitrate_mbps', 'capture', 'encoder') and v is not None}
    if not opts.get('upstream_capture'):          # lane 181-g2: a Goggles 2 keeps goggles-bridge's own default
        kw.setdefault('capture', DEFAULT_CAPTURE)     # R2: not upstream's gfxcapture (restarts on a still screen)
    try:
        settings = up.engine.BridgeSettings(Path(dll), Path(ffmpeg), **kw)
    except ValueError as e:
        raise BridgeError(str(e)) from None
    if opts.get('region') is not None:            # #41: bridge_command reads it (a frozen dataclass)
        object.__setattr__(settings, 'region', opts['region'])
    return settings


# ---------------------------------------------------------------------------------------------
# The ffmpeg command and the test switches of train 1.6.1 (lane u161-f1 stage B; evidence: review-27/f1/stage-a.md
# sections 2-4, review-27/perf/stage-a.md fix 1)
# ---------------------------------------------------------------------------------------------
ENC_ENV = 'SHRAMKO_BRIDGE_ENC'                    # test switch for the owner's live A/B, not a user option
ENC_MODES = ('new', '160', 'new60')               # new (default) | 160: the 1.6.0 command unchanged | new60: new at 60 fps
F1_ENV = 'SHRAMKO_BRIDGE_F1'                      # test switch: off (default) | restart (stage C removed settle)
F1_MODES = ('restart',)
F1_RESTART_S = 3.0                                # restart: the first streaming session ends once after this
F1_RESTART_TEXT = 'Test switch %s=restart: the first session restarts once' % F1_ENV
KEYFRAME_START_IDRS = 3                           # IDRs in the first 0.3 s of every encoder start (every fps/10 frames)
# Lane 187-small: one more IDR this long after the encoder started, which is right after the session came up. The goggles
# can ignore the key pictures sent at that moment, and the next one was KEYFRAME_SAFETY_S away. The rule and its two times
# are of jakub-nev/dji-goggles2-usb-stream (GPL-3.0, 3054ab3, crates/goggles-stream/src/stream.rs idr_due: "The goggles
# ignore the first one ... so it is repeated 0.5 s and 1.5 s later", seen on Goggles 2); no code of it is here.
KEYFRAME_REPEAT_S = (0.5, 1.5)
KEYFRAME_SAFETY_S = 30                            # then one IDR every 30 s; the intra-refresh wave (-g) is 1 s
BRIDGE_VBV_BITS = {60: 384_000, 100: 400_000}     # NVENC buffer measured under the cap (largest 52.5 / 44.3 KB)


# Lane 186-bridge-x264 (B-003, B-008): the processor encodes when no graphics card encoder of this PC can. GTX 900/10 cards
# never get the NVIDIA driver our FFmpeg's NVENC needs, and a PC with Intel graphics only has neither NVENC nor AMF.
# Settings: those of the Goggles 3 route's processor encoder (the sender's _encoder_args: ultrafast, zerolatency, one
# thread, 8x8dct=1 so that the stream stays High) with regular IDRs as in the live libx264 runs on Goggles 2
# (docs/research/goggles2), 60 fps, 16 Mbps and the NVENC path's buffer. One thread = one slice in every frame:
# NVENC sends one in its keyframes, which Integra plays; zerolatency gives one slice per thread. Measured 22.12 with
# scripts/bridge_x264_bench.py (docs/wip/186-bridge-x264.md): superfast with one thread fell behind on noise at 60 fps,
# ultrafast kept up (p95 14.7 ms, largest frame 45,898 bytes).
X264 = 'libx264'
X264_PRESET, X264_THREADS = 'ultrafast', 1        # one slice per frame
X264_MORE = '8x8dct=1'                            # ultrafast turns it off and the stream drops to Constrained Baseline
X264_FPS, X264_MBPS = 60, 16                      # a lower --bridge-bitrate-mbps of the person is kept
X264_BASE = 'amf'                                 # goggles-bridge's AMF command copies the picture off the card, as x264 needs
# Lead 22.12: when x264 needs longer than the picture period, FFmpeg's fixed queues between the capture and the encoder
# fill (about four pictures; no command-line option sizes them) and the delay grows to 120-260 ms. So the processor's
# rate is the highest of X264_RATES at which a picture of the timing test takes at most X264_RESERVE of the period:
# pictures it has no time for are then never captured. The bitrate follows the rate (a frame keeps its 60 fps size).
X264_RATES = (60, 45, 30)
X264_RESERVE = 0.64                               # measured 22.12: noise at 64 % of the period held 60 fps, at 83 % it did not
X264_TEST_SOURCE = 'testsrc2=s=1920x1080:r=60,noise=alls=40:allf=t,loop=loop=-1:size=20,format=nv12'   # 20 made once
X264_TEST_FRAMES, X264_TEST_TIMEOUT_S = 60, 10
X264_RATE_LOG = ('bridge path: a picture of the processor\'s timing test took %s ms: it encodes at %d fps, %d Mbps (at most '
                 '%.1f ms a picture for %d fps)')
X264_ENV = 'SHRAMKO_BRIDGE_X264'                  # developer switch for the live run: 60 | 45 | 30 = the processor at once

# Lane 187-small (finding 1): an Intel (Quick Sync) session that passed every test but then failed in the session (the
# goggles never showed its picture, or its frames went over the limit) must not be picked again. Doing so was an error
# loop: the run ended with an error and the next Start took Intel again, where 1.8.6 would have streamed with the
# processor. The log directory of such a run is kept here for the rest of this program's life, so the next Start on the
# same PC goes straight to the processor. The ladder for a PC where Intel works is unchanged; a fresh launch tries Intel
# once more (this is in-memory, not a file). --encoder=libx264 is the way back by hand.
_INTEL_FELL_BACK = set()


def intel_fell_back(log_dir):
    """True once an Intel session failed for `log_dir` in this program run; then the next Start uses the processor."""
    return str(log_dir) in _INTEL_FELL_BACK


def note_intel_fell_back(log_dir):
    _INTEL_FELL_BACK.add(str(log_dir))

# Reviews of lane 186: why a test on a graphics card failed (card_failure). 'cannot' only where the encoder's words prove
# that the card cannot encode with this FFmpeg (CARD_CANNOT, the old-driver line, or no video card of that maker: a
# left-over DLL): the processor, and no further test of the card. 'fix': a missing capture or encoder, or NVENC refusing
# the capture the person chose: the error names the fix as before lane 186, no processor. Everything else proves
# nothing ('busy': NVENC_BUSY, 'capture': no picture came and the encoder never spoke, 'unknown': any other words or
# none, a crash): the processor may start the session once its test passed, but the card is tested again first (after
# BUSY_WAIT_S when busy; up to CARD_RETESTS times, CAPTURE_WAIT_S apart, while no picture comes), and the next Start
# begins with the card again.
CARD_CANNOT = ('no cuda capable device', 'no cuda-capable device', 'cuda_error_no_device', 'does not support nvenc',
               "doesn't support required nvenc features", 'not supported', 'unsupported device (2)',
               'unsupported param (12)', 'invalid version (15)', 'unimplemented (22)', 'cannot load nvcuda.dll',
               'cannot load nvencodeapi64.dll', 'driver does not support the required nvenc api version',
               'minimum required nvidia driver', 'amfrt64.dll failed to open')
# real on an RTX 4090, driver 616.92, all 12 sessions in use: "OpenEncodeSessionEx failed: incompatible client key (21)"
NVENC_BUSY = ('incompatible client key (21)', 'out of memory (10)', 'encoder busy (18)', 'lock busy (13)',
              'cuda_error_out_of_memory')
ENCODER_LINE = re.compile(r'\[(?:h264_nvenc|h264_amf) @')
BUSY_WAIT_S, CAPTURE_WAIT_S, CARD_RETESTS = 2.0, 1.0, 3
X264_PROBLEM_WORDS = (('Check the AMD AMF driver and --display index.', 'The encoder was the processor (libx264).'),
                      ('no AMD AMF encoder', 'no libx264 encoder'))


def card_failure(t, absent=frozenset()):
    """'cannot' | 'busy' | 'fix' | 'capture' | 'unknown' for a failed test on a graphics card (see CARD_CANNOT), None
    otherwise. `absent`: the encoders ('nvenc', 'amf') whose maker has no video card on this PC (absent_encoders)."""
    if t['ok'] or t.get('x264'):
        return None
    said = '\n'.join(ln for ln in t.get('lines') or () if ENCODER_LINE.search(ln)).lower()
    if t.get('driver') or t.get('card') in absent or any(w in said for w in CARD_CANNOT):
        return 'cannot'
    if any(w in said for w in NVENC_BUSY):          # before the hint: the session limit shares its words
        return 'busy'
    if t.get('hint'):
        return 'fix'
    if t.get('grab') or t.get('timed_out'):
        return 'capture'
    return 'unknown'


def absent_encoders(cards):
    """The encoders whose maker has no video card in `cards` (video_cards()); none when the list is empty or unsure."""
    vendors = {vendor for _, vendor in cards}
    if not vendors or 'unknown' in vendors:
        return frozenset()
    return frozenset(e for e, v in (('nvenc', 'nvidia'), ('amf', 'amd')) if v not in vendors)


def pause(seconds):
    time.sleep(seconds)


def x264_keyframe_expr(fps):
    """IDRs: KEYFRAME_START_IDRS every fps/10 frames at the start as with NVENC, then one a second (no intra refresh)."""
    step = fps // 10
    return 'expr:lt(n,%d)*not(mod(n,%d))+not(mod(n,%d))' % (KEYFRAME_START_IDRS * step, step, fps)


def x264_encoder_args(fps=X264_FPS, mbps=X264_MBPS, *, preset=X264_PRESET, threads=X264_THREADS):
    """The encoder part of the ffmpeg command, instead of goggles-bridge's `-c:v h264_amf ...`: no B-frames, one
    reference, an access unit delimiter before every frame (goggles-bridge's readers need it), SPS/PPS at every IDR,
    a buffer under the goggles' frame limit."""
    bitrate = str(mbps * 1_000_000)
    return ['-c:v', X264, '-preset', preset, '-tune', 'zerolatency', '-profile:v', 'high',
            '-level:v', '4.2' if fps <= 60 else '5.1', '-b:v', bitrate, '-maxrate', bitrate,
            '-bufsize', str(BRIDGE_VBV_BITS.get(fps, BRIDGE_VBV_BITS[X264_FPS])), '-bf', '0', '-refs', '1', '-g', str(fps),
            '-force_key_frames', x264_keyframe_expr(fps), '-forced-idr', '1',
            '-x264-params', 'aud=1:repeat-headers=1:scenecut=0:threads=%d:%s' % (threads, X264_MORE), '-flush_packets', '1']


def x264_speed(ffmpeg, mbps=X264_MBPS, *, run=subprocess.run, timeout_s=X264_TEST_TIMEOUT_S, args=None):
    """Milliseconds libx264 takes for a picture of moving, noisy 1080p (X264_TEST_SOURCE: about as hard as noise from a
    file, 9.9 against 10.6 ms here) in the session's settings, from ffmpeg's -benchmark; None when it could not be timed.
    `args`: another encoder's (intel_args)."""
    cmd = ([str(ffmpeg), '-hide_banner', '-nostdin', '-benchmark', '-f', 'lavfi', '-i', X264_TEST_SOURCE,
            '-frames:v', str(X264_TEST_FRAMES)] + (args or x264_encoder_args(X264_FPS, mbps)) + ['-f', 'null', '-'])
    try:
        out = run(cmd, capture_output=True, text=True, timeout=timeout_s,
                  creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r'rtime=([\d.]+)s', '%s\n%s' % (_text(getattr(out, 'stderr', '')), _text(getattr(out, 'stdout', ''))))
    if getattr(out, 'returncode', 1) != 0 or not m:
        return None
    return round(float(m.group(1)) * 1000 / X264_TEST_FRAMES, 1)


def x264_rate(ms, cap=None):
    """The highest of X264_RATES, not above `cap` (a rate the person set: never raised), whose picture period leaves the
    reserve at `ms` a picture of the timing test; the lowest when none does or the time is unknown."""
    rates = [r for r in X264_RATES if cap is None or r <= cap] or [min(X264_RATES)]
    return next((r for r in rates if ms is not None and ms <= X264_RESERVE * 1000 / r), rates[-1])


def x264_stream(settings):
    """(fps, Mbps) of the processor's stream: the rate its timing test chose (x264_fps), else the settings' own."""
    fps = getattr(settings, 'x264_fps', None) or int(settings.fps)
    return fps, max(1, int(settings.bitrate_mbps) * fps // int(settings.fps))


def stream_rate(settings):
    """(fps, Mbps) that go to the goggles: the processor's chosen rate, else the settings' own (review Delta 3 E4). With
    Intel's held pictures (is_held) the average: x264_stream() is its peak there."""
    if not (is_x264(settings) or is_intel(settings)):
        return int(settings.fps), int(settings.bitrate_mbps)
    fps, mbps = x264_stream(settings)
    return fps, bridge_intel.average_mbps(mbps) if is_held(settings) else mbps


def x264_forced(environ=None):
    """X264_ENV (developer switch, not in the window): the processor at once at that rate, no card test, no timing."""
    value = ((os.environ if environ is None else environ).get(X264_ENV) or '').strip()
    if value and (not value.isdigit() or int(value) not in X264_RATES):
        raise BridgeError('%s (test switch): %s' % (X264_ENV, ', '.join(map(str, X264_RATES))))
    return int(value) if value else None


def x264_capture_rate(cmd, old, new):
    """goggles-bridge's capture at `new` pictures a second instead of `old`: ddagrab's framerate, gfxcapture's pacing
    and -r. A picture the encoder has no time for is never taken (lead 22.12: dropped before encoding, not queued)."""
    out = list(cmd)
    for i, c in enumerate(out):
        if i and out[i - 1] == '-r' and c == str(old):
            out[i] = str(new)
        elif c.startswith(('ddagrab=', 'gfxcapture=', 'select=', 'hwdownload,')) or 'setpts=N/(' in c:
            out[i] = (c.replace(':framerate=%d' % old, ':framerate=%d' % new).replace('+1/%d,' % old, '+1/%d,' % new)
                      .replace('N/(%d*TB)' % old, 'N/(%d*TB)' % new))
    return out


def enc_mode(environ=None):
    value = ((os.environ if environ is None else environ).get(ENC_ENV) or 'new').strip().lower()
    if value not in ENC_MODES:
        raise BridgeError('%s (test switch): %s' % (ENC_ENV, ', '.join(ENC_MODES)))
    return value


def model_mode(mode, model, environ=None):
    """Lane 181-g2: '160' (goggles-bridge's own encoder command, unchanged) for a model of UPSTREAM_AS_IS_MODELS,
    unless the owner's test switch ENC_ENV is set; `mode` otherwise."""
    env = os.environ if environ is None else environ
    if model in UPSTREAM_AS_IS_MODELS and not (env.get(ENC_ENV) or '').strip():
        return '160'
    return mode


def f1_modes(environ=None):
    value = ((os.environ if environ is None else environ).get(F1_ENV) or 'off').strip().lower()
    if value == 'off':
        return frozenset()
    modes = frozenset(p.strip() for p in value.replace('+', ',').split(','))
    if not modes <= set(F1_MODES):
        raise BridgeError('%s (test switch): off or restart' % F1_ENV)
    return modes


# ---------------------------------------------------------------------------------------------
# Stage C: warm the encoder with the session's exact command before the goggles are contacted (owner 05.12: find
# the cause, no crutches; cause analysis review-27/f1/stage-a.md "По журналам Андрея (lead 28)": the first FFmpeg of
# a window process started cold AFTER the goggles had acked simulator mode). RULE: the goggles get simulator mode
# only after an encode on this PC has succeeded with the exact settings of the session.
# ---------------------------------------------------------------------------------------------
PREWARM_ENV = 'SHRAMKO_BRIDGE_PREWARM'            # test switch for the owner's live A/B: on (default) | off
PREWARM_TIMEOUT_S = 20                            # one test encode (upstream's own check: 30 s); duration logged
PREWARM_FALLBACK_FPS = 60                         # P-20 (Goggles 2, GTX 970): the person's run worked with
PREWARM_FALLBACK_MBPS = 16                        # --fps=60 --bridge-bitrate-mbps=16
PREWARM_TAIL_LINES = 6                            # encoder log lines in the error text
PREWARM_HEAD_LINES = 12                           # B-003: FFmpeg names the cause first; the run log keeps both ends
PREWARM_TEXT = 'Testing the video encoder on this PC; no picture is sent to the goggles yet.'
PREWARM_FALLBACK_TEXT = 'The encoder could not run at %d fps, %d Mbps on this PC; using %d fps, %d Mbps.'
PREWARM_SLOW_TEXT = 'The encoder test at %d fps, %d Mbps did not finish in time on this PC; using %d fps, %d Mbps.'
# 1.6.7 F4: what is tried once when the session's own settings failed (prewarm_spares); never a default
SPARE_CAPTURE = 'gfxcapture'                      # R2: it restarts on a still screen, so only where ddagrab cannot grab
SPARE_CAPTURE_TEXT = 'The usual screen capture did not work on this PC; using another one (%s).'
SPARE_ENCODER_TEXT = 'The %s encoder did not work on this PC; using %s.'
# Lane 186: gui/stream.py BRIDGE_PROCESSOR_LINE reads this line with its advice; the window says it in its own language
X264_TEXT = ('The graphics card could not encode the picture, so the processor does it now (%d fps, %d Mbps). The picture '
             'may be slower and the game may lose frames.')
# Lane 187-small: said instead of X264_TEXT, with the same advice after it
INTEL_TEXT = 'The Intel graphics of this PC encode the picture (%d fps, %d Mbps).'
# only where it is true (x264_advice): GTX 900/10 cards get no newer driver
X264_DRIVER_ADVICE = ' With NVIDIA driver %s or newer (nvidia.com/drivers) the graphics card can do it again.'
X264_AMD_ADVICE = ' With the current AMD driver (AMD Software, amd.com/support) the graphics card can do it.'
X264_FAILED_TEXT = 'The processor could not encode it either: %s'
X264_BUSY_ADVICE = (" The graphics card's encoder was busy (another program may be using it); the next Start tries the "
                    'graphics card again.')
X264_AGAIN_ADVICE = ' The graphics card did not pass its test this time; the next Start tries the graphics card again.'
X264_CHOSEN_TEXT = ('The encoder was chosen by hand (--encoder=%s). Start again without --encoder: the program then picks the '
                    'encoder itself.')
X264_SIZE_TEXT = ('%s. The processor\'s frames should stay under that limit at every bitrate; please tell us with "Report a '
                  'problem".')
X264_ONLY_LOG = 'bridge path: no graphics card encoder can load on this PC: the processor (libx264) is tested instead'
# 1.6.7 F3: the identity request goes out before the encoder test, so these texts no longer say "nothing"
ONLY_IDENTITY_SENT = 'Nothing but the identity request was sent to the goggles.'
PREWARM_STOPPED_TEXT = 'Stopped during the encoder test. ' + ONLY_IDENTITY_SENT
FIRST_FRAMES_N = 20                               # the 'first_frames' row: the first frames of every session
_PROCESS = dict(t0=time.monotonic(), spawns=0, runs=0)   # per process: ffmpeg spawns and bridge runs (A/B fields)


def prewarm_on(environ=None):
    value = ((os.environ if environ is None else environ).get(PREWARM_ENV) or 'on').strip().lower()
    if value not in ('on', 'off'):
        raise BridgeError('%s (test switch): on or off' % PREWARM_ENV)
    return value == 'on'


def next_spawn():
    """The index of an ffmpeg start in this process (prewarm encodes and session encoders alike), from 1."""
    _PROCESS['spawns'] += 1
    return _PROCESS['spawns']


def file_age_s(path):
    """Seconds since the file was created (Windows; last change elsewhere): a fresh _MEI copy is seconds old."""
    try:
        st = os.stat(str(path))
    except OSError:
        return None
    return round(time.time() - (st.st_ctime if os.name == 'nt' else st.st_mtime), 1)


def _text(value):
    if value is None:
        return ''
    return value.decode('utf-8', 'replace') if isinstance(value, bytes) else str(value)


class _PrewarmTimeout(Exception):
    pass


class PrewarmProcs:
    """subprocess.run for the encoder tests that keeps each test ffmpeg's process handle while it runs (review 28
    D1): kill(), called by the console close handler, ends a running test through its handle and refuses new ones."""

    def __init__(self, popen=subprocess.Popen):
        self.popen, self.live, self.killed, self.lock = popen, [], False, threading.Lock()

    def __call__(self, cmd, *, timeout=None, capture_output=False, input=None, **kw):
        if capture_output:
            kw['stdout'] = kw['stderr'] = subprocess.PIPE
        if input is not None:             # the tokens of the paced capture's test (capture_pace.works)
            kw['stdin'] = subprocess.PIPE
        with self.lock:
            if self.killed:
                raise OSError('the run is stopping')
        with self.popen(cmd, **kw) as p:
            import capture_pace           # lane 187 blocker 1: a hard exit of this process (crash, taskkill) partway through
            capture_pace.kill_on_exit(p)  # a test encode would otherwise orphan its ffmpeg; the job takes it down with us
            with self.lock:
                self.live.append(p)
                if self.killed:           # kill() came between the check and the start
                    p.kill()
            try:
                out, err = p.communicate(input, timeout=timeout)
            except subprocess.TimeoutExpired:
                p.kill()
                out, err = p.communicate()
                raise subprocess.TimeoutExpired(p.args, timeout, output=out, stderr=err) from None
            except BaseException:         # e.g. the window's Stop (KeyboardInterrupt): as subprocess.run does
                p.kill()
                raise
            finally:
                with self.lock:
                    self.live.remove(p)
        return subprocess.CompletedProcess(p.args, p.returncode, out, err)

    def kill(self):
        with self.lock:
            self.killed = True
            live = list(self.live)
        for p in live:
            try:
                p.kill()
            except OSError:
                pass


def prewarm_encoder(up, settings, mode, *, run=subprocess.run, timeout_s=PREWARM_TIMEOUT_S, log_file=None,
                    clock=time.perf_counter, native=False):
    """One test encode on this PC before any packet: upstream's check_encoder(settings, run=...) with the command
    this session runs (bridge_command of encoder_command(settings, frames=1): same ffmpeg, capture, encoder and
    options; one frame to null). Bounded by `timeout_s`; the encoder's stderr goes to `log_file`. Returns
    dict(ok, ms, fps, bitrate_mbps, spawn, problem, tail, lines, ...); `refused`: NVENC did not take the frames of
    gfxcapture (a hybrid laptop); `driver`: the NVIDIA driver version that NVENC asked for, else None."""
    seen = {}

    def runner(cmd, **kw):
        cmd = bridge_command(cmd, settings, mode, native)
        kw['timeout'] = timeout_s
        seen['spawn'] = next_spawn()
        try:
            result = run(cmd, **kw)
        except subprocess.TimeoutExpired as e:
            seen['stderr'] = _text(e.stderr)
            raise _PrewarmTimeout() from None
        seen['stderr'] = _text(getattr(result, 'stderr', ''))
        return result
    t0 = clock()
    try:
        problem = up.engine.check_encoder(settings, run=runner)
    except _PrewarmTimeout:
        problem = 'No frame was encoded within %d s' % timeout_s
        seen['timed_out'] = True
    except OSError as e:                  # the exe did not start (missing, blocked)
        problem = 'FFmpeg did not start: %s' % e
    if problem and (is_x264(settings) or is_intel(settings)):     # goggles-bridge names the encoder of its own command
        for theirs, ours in X264_PROBLEM_WORDS:                   # (X264_BASE)
            problem = problem.replace(theirs, ours if is_x264(settings) else
                                      ours.replace('the processor (libx264)', bridge_intel.NAME).replace('libx264', bridge_intel.NAME), 1)
    ms = round((clock() - t0) * 1000)
    stderr = seen.get('stderr') or ''
    written = None                        # R5: the log is named only once it exists
    if log_file is not None and stderr:
        try:
            Path(log_file).parent.mkdir(parents=True, exist_ok=True)
            Path(log_file).write_text(stderr, encoding='utf-8')
            written = str(log_file)
        except OSError:
            pass
    capture = getattr(settings, 'capture', None)
    lines = [ln.rstrip() for ln in stderr.splitlines() if ln.strip()]
    driver = None if problem is None else nvenc_driver_needed(stderr, problem)
    return dict(ok=problem is None, ms=ms, fps=settings.fps, bitrate_mbps=settings.bitrate_mbps,
                spawn=seen.get('spawn'), problem=problem, tail=stderr.strip().splitlines()[-PREWARM_TAIL_LINES:],
                capture=capture, log=written, lines=lines, driver=driver,
                refused=bool(problem and capture == 'gfxcapture' and not driver
                             and any(m in stderr.lower() for m in NVENC_REFUSED)),
                hint='' if problem is None else encoder_log_hint(stderr, capture) or nvenc_old_driver_text('', problem),
                timed_out=bool(seen.get('timed_out')), grab=grab_failed(stderr) and not seen.get('timed_out'))


def grab_failed(stderr):
    """F4: a test encode that failed before any encoder spoke: FFmpeg printed errors, none of them from the codec
    itself ("[h264_nvenc @ ..."; "[vost#0:0/h264_nvenc ... Could not open encoder before EOF" only says that no picture
    came). Seen on two hybrid laptops and an AMD PC as "Generic error in an external library"."""
    return bool(stderr.strip()) and not any('[%s @' % c in stderr for c in ('h264_nvenc', 'h264_amf', X264))


_ADDRESS = re.compile(r'@ [0-9A-Fa-fx]+\]')


def log_ends(rows, head=PREWARM_HEAD_LINES, tail=PREWARM_TAIL_LINES):
    """B-003: the first and the last of `rows` with ENCODER_GAP_TEXT between them; all of them when they are few. Whole
    lines only: the report masks each line and cuts it after that (feedback.sanitise, then LINE_MAX)."""
    if len(rows) <= head + tail + 1:
        return list(rows)
    return rows[:head] + [ENCODER_GAP_TEXT % (len(rows) - head - tail)] + rows[-tail:]


def log_test_output(t, k, seen, log_only):
    """The run log gets both ends of what FFmpeg said in the failed test `k`, once for tests that failed the same way
    (`seen`: {output without its addresses: test number})."""
    key = _ADDRESS.sub('', '\n'.join(t['lines']))
    if key and key in seen:
        log_only(ENCODER_TAIL_LINE % ('the same as in test %d' % seen[key]))
        return
    seen[key] = k
    for ln in log_ends(t['lines']):
        log_only(ENCODER_TAIL_LINE % ln)


def prewarm_spares(up, opts, dll, ffmpeg, own, grab, other_encoder=None):
    """F4: [settings] tried once after the session's own failed twice: another way to grab the screen (`grab`: the
    grab itself failed), then the other encoder (`other_encoder(own.encoder)` -> 'nvenc'/'amf' when that card is in
    this PC, else None). A choice the person made (--capture, --encoder) is never replaced."""
    kinds = []
    # lane 181-g2: a Goggles 2 starts on goggles-bridge's gfxcapture, so its spare is ddagrab
    spare_capture = 'ddagrab' if getattr(own, 'capture', None) == 'gfxcapture' else SPARE_CAPTURE
    if grab and getattr(own, 'capture', None) != spare_capture and not opts.get('capture'):
        kinds.append(dict(capture=spare_capture))
    if other_encoder is not None and not opts.get('encoder'):
        other = other_encoder(getattr(own, 'encoder', None))
        if other:
            kinds.append(dict(encoder=other))
    out = []
    for kw in kinds:
        try:
            out.append(make_settings(up, dict(opts, **kw), dll, ffmpeg))
        except BridgeError:
            pass
    return out


def second_encoder(encoder, cards, dlls):
    """F4: the other encoder of this path when its card and its driver's DLL are in this PC, else None."""
    other, vendor = {'nvenc': ('amf', 'amd'), 'amf': ('nvenc', 'nvidia')}.get(encoder, (None, None))
    return other if other and dlls.get(other) and any(v == vendor for _, v in cards) else None


def prewarm_candidates(up, opts, dll, ffmpeg):
    """The session's settings, then the same encoder at PREWARM_FALLBACK_FPS (its default bitrate if the chosen one
    is too high there), then at PREWARM_FALLBACK_MBPS if that is lower; repeats are skipped."""
    out = [make_settings(up, opts, dll, ffmpeg)]

    def add(**kw):
        try:
            s = make_settings(up, dict(opts, **kw), dll, ffmpeg)
        except BridgeError:
            return False
        if all((s.fps, s.bitrate_mbps) != (o.fps, o.bitrate_mbps) for o in out):
            out.append(s)
        return True
    if out[0].fps != PREWARM_FALLBACK_FPS and not add(fps=PREWARM_FALLBACK_FPS):
        add(fps=PREWARM_FALLBACK_FPS, bitrate_mbps=None)
    if PREWARM_FALLBACK_MBPS < min(s.bitrate_mbps for s in out):
        add(fps=PREWARM_FALLBACK_FPS, bitrate_mbps=PREWARM_FALLBACK_MBPS)
    return out


def x264_settings(up, opts, dll, ffmpeg, capture):
    """Lane 186: goggles-bridge's settings for `capture` at X264_FPS, marked so that bridge_command() puts libx264 into
    their command (goggles-bridge knows no such encoder; nothing of it is edited)."""
    s = make_settings(up, dict(opts, fps=X264_FPS, bitrate_mbps=min(opts.get('bitrate_mbps') or X264_MBPS, X264_MBPS),
                               capture=capture, encoder=X264_BASE), dll, ffmpeg)
    object.__setattr__(s, 'x264', True)   # the dataclass is frozen; not one of its fields
    return s


def is_x264(settings):
    return getattr(settings, 'x264', False) is True


def intel_settings(up, opts, dll, ffmpeg, capture):
    """Lane 187-small: x264_settings() with Intel Quick Sync in the place of libx264."""
    s = x264_settings(up, opts, dll, ffmpeg, capture)
    object.__setattr__(s, 'x264', False)
    object.__setattr__(s, 'intel', True)
    return s


def is_intel(settings):
    return getattr(settings, 'intel', False) is True


def is_held(settings):
    """Lane 1103-intel-size: True for Intel settings whose pictures are held down (the second try). The mark is on the
    settings, so every ffmpeg of the run (start, capture restart, reconnect) gets it from the one bridge_command()."""
    return is_intel(settings) and getattr(settings, 'held', False) is True


def intel_args(fps=X264_FPS, mbps=X264_MBPS, held=False):
    return bridge_intel.encoder_args(fps, mbps, BRIDGE_VBV_BITS[X264_FPS], x264_keyframe_expr(fps), held)


INTEL_AGAIN_LOG = ('bridge path: %s is refused by that test: %s. One more test with its pictures held down: %d fps, %d Mbps on '
                   'average and %d at most, %s bytes asked for as the largest picture')
INTEL_HELD_LOG = 'bridge path: %s passed with its pictures held down: the session uses these settings'
INTEL_PICTURES_LOG = 'bridge path: pictures of that test, counted from 0 (the first %d start the encoder, no delay counted): %s'


def intel_instead(up, opts, dll, ffmpeg, s, cards, mode, run, log_only, log_path, stopped=None):
    """(settings, its test) of Intel Quick Sync instead of the processor's `s`, or None: only with an Intel card, when it
    encodes this screen, and when it is not slower than the processor in rate and in delay (bridge_intel.better). Refused
    for the size of a picture (bridge_intel.second_try), it gets one more delay test with held
    pictures (B-139); better() and its limits are the same, and the session runs the arguments that passed."""
    if not any(vendor == 'intel' for _, vendor in cards):
        return None
    stopped = stopped or (lambda: False)

    def no(why):
        log_only('bridge path: %s is not used: %s' % (bridge_intel.NAME, why))
    q = intel_settings(up, opts, dll, ffmpeg, s.capture)

    def one_picture(log_name):            # the session's own command once: (its test, '' or why not)
        try:
            check_settings(up, q, mode)
        except BridgeError as e:
            return None, e
        t = prewarm_encoder(up, q, mode, run=run, log_file=Path(log_path).with_name(
            '%s.%s.log' % (Path(log_path).stem, log_name)))
        if not t['ok']:
            log_test_output(t, 0, {}, log_only)
        return t, '' if t['ok'] else 'its test failed'

    def measure():                        # the arguments it measures are kept: check_settings() asks the command for them
        args = intel_args(*x264_stream(q), held=is_held(q))
        object.__setattr__(q, 'tested', tuple(args))
        return bridge_intel.delay(ffmpeg, args, mine['fps'], made, stopped=stopped)

    def numbers(delay):
        return '%s at %d fps %s' % (bridge_intel.NAME, mine['fps'], bridge_intel.words(delay))
    t, why = one_picture('prewarm-intel')
    if why:
        return no(why)
    fps, mbps = x264_stream(s)
    ms = x264_speed(ffmpeg, q.bitrate_mbps, args=intel_args(X264_FPS, q.bitrate_mbps))
    object.__setattr__(q, 'x264_fps', x264_rate(ms, opts.get('fps')))
    mine, theirs = dict(fps=x264_stream(q)[0], delay=None), dict(fps=fps, delay=None)
    if mine['fps'] >= fps:                # the delay is measured only where the rate leaves a choice
        made = bridge_intel.made_pictures(ffmpeg, X264_TEST_SOURCE)
        theirs['delay'] = bridge_intel.delay(ffmpeg, x264_encoder_args(fps, mbps), fps, made, stopped=stopped)
        mine['delay'] = measure()
        log_only('bridge path: from picture to encoded picture: %s; the processor at %d fps %s'
                 % (numbers(mine['delay']), fps, bridge_intel.words(theirs['delay'])))
        log_only(INTEL_PICTURES_LOG % (bridge_intel.SKIP, '%s %s; the processor %s' % (
            bridge_intel.NAME, bridge_intel.picture_words(mine['delay']), bridge_intel.picture_words(theirs['delay']))))
    if stopped():
        raise BridgeError(PREWARM_STOPPED_TEXT)
    why = bridge_intel.better(mine, theirs, MAX_FRAME_BYTES)
    if bridge_intel.second_try(mine, theirs, MAX_FRAME_BYTES):
        object.__setattr__(q, 'held', True)
        args = intel_args(*x264_stream(q), held=True)
        log_only(INTEL_AGAIN_LOG % ((bridge_intel.NAME, why) + stream_rate(q)
                                    + (x264_stream(q)[1], args[args.index('-max_frame_size') + 1])))
        mine['delay'] = measure()
        log_only('bridge path: from picture to encoded picture, held down: %s' % numbers(mine['delay']))
        log_only(INTEL_PICTURES_LOG % (bridge_intel.SKIP, '%s %s' % (
            bridge_intel.NAME, bridge_intel.picture_words(mine['delay']))))
        if stopped():
            raise BridgeError(PREWARM_STOPPED_TEXT)
        why = bridge_intel.better(mine, theirs, MAX_FRAME_BYTES)
        if not why:                       # stage C: nothing goes to the goggles before their own command encoded here
            t, why = one_picture('prewarm-intel-held')
            if stopped():
                raise BridgeError(PREWARM_STOPPED_TEXT)
    if why:
        return no(why)
    try:
        check_settings(up, q, mode)       # again: only now the command has its rate and its tested arguments
    except BridgeError as e:
        return no(e)
    if is_held(q):
        log_only(INTEL_HELD_LOG % bridge_intel.NAME)
    t['encoder'] = encoder_name(q)
    return q, t


def x264_candidates(up, opts, dll, ffmpeg, tries=()):
    """Lane 186: the last step of the ladder, when no graphics card encoder worked: the processor with ddagrab, then
    with gfxcapture (it sends nothing on a still screen); one whose last test in `tries` gave no picture comes last. The
    person's --capture is kept; with their --encoder there is no such step."""
    if opts.get('encoder'):
        return []
    dead = {t['capture']: bool(t['grab'] or t['timed_out']) for t in tries}
    captures = [opts['capture']] if opts.get('capture') else sorted(('ddagrab', 'gfxcapture'),
                                                                    key=lambda c: dead.get(c, False))
    return [x264_settings(up, opts, dll, ffmpeg, c) for c in captures]


def x264_advice(tries, cards, dlls):
    """What gives the graphics card this work back, said after X264_TEXT: a newer NVIDIA driver, unless the card is one
    that never gets it (old_nvidia_card: GTX 900/10), or the AMD driver of a PC without it. '' otherwise."""
    vendors = {vendor for _, vendor in cards}
    needs = next((t['driver'] for t in tries if t.get('driver')), None)
    if needs:
        return X264_DRIVER_ADVICE % needs if 'nvidia' in vendors and not old_nvidia_card() else ''
    if 'amd' in vendors and not dlls.get('amf') and not vendors & {'nvidia', 'unknown'}:
        return X264_AMD_ADVICE
    return ''


def encoder_word(settings):
    """The encoder's short name in the plan line and the engine's 'starting' row."""
    return X264 if is_x264(settings) else bridge_intel.WORD if is_intel(settings) else settings.encoder


def settings_words(settings):
    """`settings` for the run log. The processor and Intel run in goggles-bridge's AMF command (X264_BASE), so its own
    text says amf at 60 fps for them: here the encoder and the rate that really run (B-139)."""
    text = str(settings)
    if is_x264(settings) or is_intel(settings):
        fps, mbps = stream_rate(settings)
        for name, value in (('encoder', encoder_word(settings)), ('fps', fps), ('bitrate_mbps', mbps)):
            text = re.sub(r'\b%s=[^,)]*' % name, '%s=%r' % (name, value), text, count=1)
    return text


def encoder_name(settings):
    if is_x264(settings):
        return 'processor, libx264'
    if is_intel(settings):
        return bridge_intel.NAME
    return 'AMD AMF' if getattr(settings, 'encoder', None) == 'amf' else 'NVIDIA NVENC'


def spare_words(settings, own):
    """F4: how `settings` differs from the session's own capture and encoder, for the log and the error; '' = it does not."""
    if is_x264(settings):
        return ' with the processor and %s' % settings.capture
    if getattr(settings, 'encoder', None) != getattr(own, 'encoder', None):
        return ' with %s' % encoder_name(settings)
    if getattr(settings, 'capture', None) != getattr(own, 'capture', None):
        return ' with %s' % settings.capture
    return ''


class EncoderTestFailed(BridgeError):
    """No encoder of this PC passed. `x264`: the same error about the processor's tests alone ('' when there were none),
    for a PC whose card cannot encode at all."""
    x264 = ''


def prewarm_failed_text(tries, log_file):
    own = [t for t in tries if not t.get('spare')] or tries
    last = own[-1]                        # F4: the reason is that of the session's own capture and encoder
    tried = ', '.join(dict.fromkeys('%d fps %d Mbps%s' % (t['fps'], t['bitrate_mbps'], t.get('spare') or '')
                                    for t in tries))
    # R4: the bridge's own action for this failure (as in the session); upstream's line never names the capture
    # that just failed as the one to try
    first = (last['problem'] or '').splitlines()[0] if last['problem'] else ''
    first = first.replace(', or try --capture %s' % last.get('capture'), '')
    lines = ['The video encoder (%s) could not encode on this PC (tried %s). %s'
             % (last['encoder'], tried, ONLY_IDENTITY_SENT), last.get('hint') or first]
    x264 = [t for t in tries if t.get('x264')]
    if x264 and not last.get('x264'):     # lane 186: its first line is the cause that is left on this PC
        lines.append(X264_FAILED_TEXT % (x264[0]['hint'] or (x264[0]['lines'] or [x264[0]['problem'] or ''])[0]))
    if last['tail']:
        lines.append('Encoder log, last lines:')
        lines.extend(last['tail'])
    logs = [t['log'] for t in [last] + tries[::-1] if t.get('log') and Path(t['log']).is_file()]   # R5: that exist
    if logs:
        lines.append('Encoder log: %s' % logs[0])     # of the test whose last lines are above
    return '\n  '.join(line for line in lines if line)


def choose_settings(up, opts, dll, ffmpeg, mode, say, log_only, log_path, run=subprocess.run,
                    timeout_s=PREWARM_TIMEOUT_S, stopped=None, other_encoder=None, native=False, hardware=True,
                    advice=None, no_card=None, intel=None):
    """The settings of the session: the first of prewarm_candidates() whose test encode passes on this PC (each
    checked by check_settings first), with prewarm_spares() between and after them (F4), and x264_candidates() when
    none of them passed (lane 186; `hardware` False: at once, no graphics card encoder can load). When NVENC refuses
    the frames of gfxcapture, the same card is tried with ddagrab before that. Returns (settings, the 'prewarm' row);
    none passing raises EncoderTestFailed naming the encoder with the tail of its log. The processor follows only when a
    card test failed (card_failure): never for a failure whose error names the fix; unless a failure proved that the card
    cannot, the card is tested again once the processor's test passed. Runs before the engine exists:
    nothing has gone to the goggles. `stopped()` true (the console close handler) raises
    BridgeError(PREWARM_STOPPED_TEXT) before the next try. `advice(tries)`: words after X264_TEXT. `no_card()`: the
    encoders without a video card of their maker (absent_encoders), asked only once a card test failed. `intel(s)`: Intel
    Quick Sync instead of the processor's `s` (intel_instead), asked only once the processor is what the session would use."""
    say(PREWARM_TEXT)
    tries, log_file, outputs = [], None, {}
    candidates = prewarm_candidates(up, opts, dll, ffmpeg)
    own = candidates[0]                   # R6: the session's own settings twice (the first ffmpeg of a process can
    queue, k, spares = [own] + candidates, 0, None  # start cold) before any fallback
    x264, moved = None, False             # lane 186: the last step once it is reached; gfxcapture -> ddagrab done
    retest, again, absent = None, 0, []   # the processor's (settings, test) while the card is tested again; how often
    told = []                             # card_failure of each of those tests
    forced = x264_forced()                # the live run's switch: the processor at once
    if not hardware or forced:
        queue, spares = [], []

    def kind(t):
        if not absent:
            absent.append(no_card() if no_card is not None and not t['ok'] else frozenset())
        return card_failure(t, absent[0])

    def unproved():
        """The cards whose failed tests prove nothing (review N1: proof about one card says nothing of the other)."""
        by = {}
        for x in tries:
            if kind(x) is not None:
                by.setdefault(x['card'], set()).add(kind(x))
        return [e for e, ks in by.items() if 'cannot' not in ks]

    def card_again(encoders):
        out, cap = [], retest[0].capture
        for enc in sorted(encoders, key=lambda e: e != own.encoder):
            try:
                out.append(prewarm_candidates(up, dict(opts, capture=cap), dll, ffmpeg)[0] if enc == own.encoder else
                           make_settings(up, dict(opts, capture=cap, encoder=enc), dll, ffmpeg))
            except BridgeError:
                pass
        return out

    def settle(s, t, words=None, again=False):
        if again:
            log_only('bridge path: the graphics card passed its test this time: it encodes, not the processor')
        elif is_x264(s):
            ms = None if forced else x264_speed(ffmpeg, s.bitrate_mbps)
            object.__setattr__(s, 'x264_fps', forced or x264_rate(ms, opts.get('fps')))
            took = '%.1f' % ms if ms is not None else 'not measured (%s)' % X264_ENV if forced else 'unknown'
            log_only(X264_RATE_LOG % ((took,) + x264_stream(s)
                                      + (X264_RESERVE * 1000 / s.x264_fps, s.x264_fps)))
            words = words if words is not None else advice(tries) if advice is not None else ''
            # lane 187-small (finding 1): the person's --encoder=libx264 keeps the processor, never Intel
            faster = None if forced or intel is None or opts.get('encoder') else intel(s)
            if faster is not None:        # lane 187-small: Intel graphics, not slower than the processor on this PC
                s, t = faster
                tries.append(t)
            say((X264_TEXT if faster is None else INTEL_TEXT) % stream_rate(s) + words)
        elif is_intel(s):                 # the person's --encoder=qsv
            object.__setattr__(s, 'x264_fps', x264_rate(x264_speed(ffmpeg, s.bitrate_mbps, args=intel_args(
                X264_FPS, s.bitrate_mbps)), opts.get('fps')))
            if spare_words(s, own):
                say(SPARE_CAPTURE_TEXT % s.capture)
        elif spare_words(s, own):
            say(SPARE_CAPTURE_TEXT % s.capture if s.encoder == own.encoder else
                SPARE_ENCODER_TEXT % (encoder_name(own), encoder_name(s)))
        elif s is not own:                # "could not run" only when both tries at its own settings failed, not slow
            text = PREWARM_SLOW_TEXT if any(x['timed_out'] for x in tries[:2]) else PREWARM_FALLBACK_TEXT
            say(text % (own.fps, own.bitrate_mbps, s.fps, s.bitrate_mbps))
        fps, mbps = stream_rate(s)
        row = dict(result='ok' if s is own or again else 'fallback', ms=sum(x['ms'] for x in tries), fps=fps,
                   bitrate_mbps=mbps, encoder=t['encoder'],
                   tries=[dict(fps=x['fps'], bitrate_mbps=x['bitrate_mbps'], ms=x['ms'], ok=x['ok'],
                               spawn=x['spawn']) for x in tries])
        return s, row
    while True:
        if not queue and retest is not None:              # the card's next test could not even be built
            return settle(*retest, words=X264_AGAIN_ADVICE)
        if not queue and x264 is None:
            # a refusal of gfxcapture whose remedy, ddagrab, was tried already names no fix any more
            kinds = {kind(t) for t in tries if not (moved and t['refused'])} - {None}
            x264 = x264_candidates(up, opts, dll, ffmpeg, tries) if 'cannot' in kinds or 'fix' not in kinds else []
            queue = list(x264)
        if not queue:
            break
        s, k = queue.pop(0), k + 1
        spare = spare_words(s, own)
        if stopped is not None and stopped():
            raise BridgeError(PREWARM_STOPPED_TEXT)
        if k == 2 and s is own:
            log_only('bridge path: encoder test again at the same settings (a first start can be cold)')
        try:
            check_settings(up, s, mode, native)
        except BridgeError as e:
            if not spare:
                raise
            log_only('bridge path: not tried%s: %s' % (spare, e))
            continue
        log_file = Path(log_path).with_name('%s.prewarm-%d.log' % (Path(log_path).stem, k))
        t = prewarm_encoder(up, s, mode, run=run, timeout_s=timeout_s, log_file=log_file, native=native)
        t['encoder'], t['spare'], t['x264'], t['card'] = encoder_name(s), spare, is_x264(s), s.encoder
        tries.append(t)
        log_only('bridge path: encoder test %d %s in %d ms at %d fps, %d Mbps%s (%s, ffmpeg start %s of this process)%s'
                 % (k, 'passed' if t['ok'] else 'FAILED', t['ms'], s.fps, s.bitrate_mbps, spare, t['encoder'], t['spawn'],
                    '' if t['ok'] else ': %s' % ((t['problem'] or '').splitlines() or [''])[0]))
        if not t['ok']:
            log_test_output(t, k, outputs, log_only)
        if retest is not None:            # the card's next test decides
            if t['ok']:
                return settle(s, t, again=True)
            why = kind(t)
            told.append(why)
            if why == 'capture' and again < CARD_RETESTS:              # a screen lost again: no verdict either
                again += 1
                queue = queue + card_again([t['card']])
                log_only('bridge path: no picture came in that test: the graphics card is tested again in %.0f s (%d of '
                         '%d)' % (CAPTURE_WAIT_S, again, CARD_RETESTS))
                pause(CAPTURE_WAIT_S)
                continue
            if queue:                     # the other card's test is still to come
                continue
            return settle(*retest, words=X264_BUSY_ADVICE if 'busy' in told else
                          None if set(told) == {'cannot'} else X264_AGAIN_ADVICE)
        kinds = {kind(x) for x in tries} - {None}
        if t['ok'] and is_x264(s) and unproved():
            # nothing proved that the card cannot: it is tested again with the capture the processor just proved
            retest, again = (s, t), 1
            queue = card_again(unproved())
            if any(kind(x) == 'busy' and x['card'] in unproved() for x in tries):
                log_only('bridge path: NVENC was busy: the graphics card is tested again in %.0f s' % BUSY_WAIT_S)
                pause(BUSY_WAIT_S)
            else:
                log_only('bridge path: nothing proved that the graphics card cannot encode: it is tested again')
            continue
        if not t['ok'] and t['hint'] and not spare:
            # R4: a missing capture / encoder or a driver refusal: fps cannot change it
            queue = [x for x in queue if spare_words(x, own)]
        if t['refused'] and not opts.get('capture') and all(x['capture'] != 'ddagrab' for x in tries):
            # a hybrid laptop (live 03.12): NVENC takes the frames of ddagrab, which come through system memory
            queue, moved = prewarm_candidates(up, dict(opts, capture='ddagrab'), dll, ffmpeg) + queue, True
        if not t['ok'] and spares is None and (k == 2 or not queue):     # F4: the own settings failed (twice)
            spares = prewarm_spares(up, opts, dll, ffmpeg, own, t['grab'] and not t['hint'] and not moved, other_encoder)
            # a screen that cannot be grabbed: another grab first; fewer pictures cannot help there
            queue = ([x for x in spares if x.encoder == own.encoder] + queue
                     + [x for x in spares if x.encoder != own.encoder])
        if t['ok']:
            return settle(s, t)
    text = prewarm_failed_text(tries, log_file)
    failed = EncoderTestFailed('%s\n  %s' % (text, X264_CHOSEN_TEXT % opts['encoder']) if opts.get('encoder') else text)
    x264 = [t for t in tries if t['x264']]
    failed.x264 = prewarm_failed_text(x264, log_file) if x264 else ''
    raise failed


def keyframe_expr(fps):
    """NVENC IDRs: KEYFRAME_START_IDRS every fps/10 frames at the start, one more at each of KEYFRAME_REPEAT_S, then one
    every KEYFRAME_SAFETY_S."""
    step = fps // 10
    return ('expr:lt(n,%d)*not(mod(n,%d))' % (KEYFRAME_START_IDRS * step, step)
            + ''.join('+eq(n,%d)' % round(s * fps) for s in KEYFRAME_REPEAT_S)
            + '+not(mod(n,%d))' % (KEYFRAME_SAFETY_S * fps))


def _option(cmd, name):
    try:
        return cmd[cmd.index(name) + 1]
    except (ValueError, IndexError):
        return None


def bridge_command(cmd, settings, mode='new', native=False):
    """The one place that edits goggles-bridge's ffmpeg command (engine.encoder_command). Mode '160' returns it
    unchanged. Otherwise (a) ddagrab becomes the source of one -filter_complex graph with the same filters (the form
    of the Goggles 3 sender; offline 17 -> 2 lost video frames, perf stage-a B0 -> B2), and (b) with NVENC: -g = fps
    (a 1 s intra-refresh wave), keyframe_expr(fps), buffer at most BRIDGE_VBV_BITS[fps]. AMF keeps its periodic IDRs
    (no intra refresh there). On Windows goggles-bridge restarts the encoder at an oversize frame, so the frame after
    it is an IDR of the new encoder and the guard's resync bound is never waited for.
    x264_settings() (lane 186): in every mode the encoder's part becomes x264_encoder_args(); capture, filters and
    output stay goggles-bridge's. intel_settings() (lane 187-small): the same with intel_args(), and in every mode the
    capture and the download are one graph, gfxcapture's pictures downloaded only after its pacing.
    `native` (lead 38, integra_native.FLAG, experimental; only when the monitor is at 1920x1080): with ddagrab and
    NVENC the graph is the Goggles 3 no-resize chain, ddagrab straight into the encoder; anything else unchanged."""
    out = screen_region.grab([str(c) for c in cmd], getattr(settings, 'region', None))    # #41: in every mode
    intel = is_intel(settings)
    if (intel or is_x264(settings)) and '-c:v' in out:
        i = out.index('-c:v')             # the encoder's own part ends where the stream's output begins
        end = min(out.index(o, i) for o in ('-bsf:v', '-thread_queue_size', '-frames:v', '-f') if o in out[i:])
        fps, mbps = x264_stream(settings)
        out[i:end] = intel_args(fps, mbps, held=is_held(settings)) if intel else x264_encoder_args(fps, mbps)
        if fps != int(settings.fps):
            out = x264_capture_rate(out, int(settings.fps), fps)
    if intel:
        for i in range(len(out) - 5):
            if out[i:i + 3] == ['-f', 'lavfi', '-i'] and out[i + 3].startswith('gfxcapture=') and out[i + 4] == '-vf':
                download, vf = 'hwdownload,format=bgra,format=nv12', out[i + 5]
                if vf.startswith(download + ','):
                    vf = '%s,%s' % (vf[len(download) + 1:], download)
                out[i:i + 6] = ['-filter_complex', '%s,%s[v]' % (out[i + 3], vf), '-map', '[v]']
                break
    if mode == '160' and not intel:
        return out
    for i in range(len(out) - 5):
        if (out[i:i + 3] == ['-f', 'lavfi', '-i'] and out[i + 3].startswith('ddagrab=') and out[i + 4] == '-vf'):
            if native and 'h264_nvenc' in out:    # review 38 M1: the grab pinned to the stream's size
                graph = '%s:%s,%s[v]' % (out[i + 3], integra_native.NATIVE_SIZE, integra_native.NATIVE_FILTER)
            else:
                graph = '%s,%s[v]' % (out[i + 3], out[i + 5])
            out[i:i + 6] = ['-filter_complex', graph, '-map', '[v]']
            break
    if 'h264_nvenc' in out and '-force_key_frames' in out:
        fps = int(settings.fps)
        out[out.index('-g') + 1] = str(fps)
        out[out.index('-force_key_frames') + 1] = keyframe_expr(fps)
        bufsize = _option(out, '-bufsize')
        if fps in BRIDGE_VBV_BITS and bufsize and bufsize.isdigit():
            out[out.index('-bufsize') + 1] = str(min(int(bufsize), BRIDGE_VBV_BITS[fps]))
    return out


class F1Switch:
    """SHRAMKO_BRIDGE_F1 (default off until the owner's live session decides): candidates for the first session the
    goggles ignore after Virtual Flight opens (stage-a section 4). restart: the first session that itself streams for
    F1_RESTART_S ends once, at a write of that same session, and the engine opens a new one (the owner's Stop + Start,
    automated; only with reconnect). A session lost earlier takes its clock with it (review 28 R2). Test only, default
    off; it goes away if the owner's live A/B shows the encoder prewarm (stage C) is enough. Stage C removed 'settle'
    (a sleep after the goggles' answer: under the leading cause it could only make the miss worse)."""

    def __init__(self, modes, retry_error, log_only, *, reconnect=True, clock=time.monotonic):
        self.modes, self.retry_error, self.log_only = frozenset(modes), retry_error, log_only
        self.restart = 'restart' in self.modes and reconnect
        self.clock = clock
        self.first_stream = None          # clock time of the CURRENT session's first frame (review 28 R2)
        self.session = None               # the wrapped transport of the current session: the clock belongs to it
        self.restarted = False

    def on_event(self, row):
        event = row.get('event')
        if event == 'streaming' and self.first_stream is None:
            self.first_stream = self.clock()
        elif event == 'session_ended':
            self.first_stream = None      # a session lost before F1_RESTART_S takes its clock with it

    def restart_due(self, session=None):
        """True once: at a write of the session that itself streamed F1_RESTART_S (`session` = its wrapper)."""
        if not self.restart or self.restarted or self.first_stream is None:
            return False
        if session is not None and session is not self.session:
            return False
        if self.clock() - self.first_stream < F1_RESTART_S:
            return False
        self.restarted = True
        self.log_only('bridge path: %s=restart: ending the first session %.1f s after its first frame'
                      % (F1_ENV, F1_RESTART_S))
        return True

    def transport(self, inner):
        self.first_stream = None          # a new session: its clock starts at its own first frame, not before
        if not self.restart or self.restarted:
            return inner
        self.session = _RestartOnce(inner, self)
        return self.session


class _RestartOnce:
    """The engine's transport; the first write once F1Switch.restart_due() raises the engine's retried USB error
    before anything of it goes out (the engine ends the session, stops ffmpeg and opens a new one)."""

    def __init__(self, inner, f1):
        self.inner, self.f1 = inner, f1

    def write(self, data):
        if self.f1.restart_due(self):
            raise self.f1.retry_error(F1_RESTART_TEXT)
        return self.inner.write(data)

    def read(self, timeout_ms=100):
        return self.inner.read(timeout_ms)

    def close(self):
        return self.inner.close()

    def __enter__(self):
        enter = getattr(self.inner, '__enter__', None)
        if enter is not None:
            enter()
        return self

    def __exit__(self, *exc):
        exit_ = getattr(self.inner, '__exit__', None)
        return exit_(*exc) if exit_ is not None else self.inner.close()

    def __getattr__(self, name):
        return getattr(self.inner, name)


def try_even_capture(up, settings, mode, native, run, log):
    """Lane 187: does this PC take the capture paced by this program (capture_pace)? Tried with the session's own command
    before anything goes to the goggles; start_encoder only reads the answer. Never fails the run."""
    import capture_pace                   # the sender's module, as gpu_probe above
    try:
        cmd = bridge_command(up.engine.encoder_command(settings), settings, mode, native)
        return capture_pace.session_command(cmd, run=run, log=lambda line: log('bridge path: %s' % line),
                                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))[1]
    except (OSError, ValueError, AttributeError) as e:
        log('bridge path: even capture not tried (%s)' % e)
        return 0


def native_applies(up, settings, mode='new'):
    """Review 38 M2: True when the session command of `settings` carries integra_native's no-resize graph (ddagrab +
    NVENC outside mode '160'); the one truth for the run log's line of the flag."""
    raw = [str(c) for c in up.engine.encoder_command(settings)]
    return bridge_command(raw, settings, mode, True) != bridge_command(raw, settings, mode, False)


def check_settings(up, settings, mode='new', native=False):
    """The encoder contract (hard safety rule 2) read from the command this path runs (bridge_command of
    goggles-bridge's own): NVENC, AMF or x264_encoder_args(), no B-frames, rate-control buffer at most MAX_VBV_BITS; outside mode '160'
    the NVENC keyframes of keyframe_expr. Returns the command."""
    if not settings.windows:
        raise BridgeError('this path streams with NVENC (NVIDIA) or AMF (AMD) through gfxcapture or ddagrab')
    raw = [str(c) for c in up.engine.encoder_command(settings)]
    cmd = bridge_command(raw, settings, mode, native)
    upstream_buf = _option(raw, '-bufsize')     # a changed goggles-bridge is refused even where the edit would fit
    if upstream_buf is None or not upstream_buf.isdigit() or int(upstream_buf) > MAX_VBV_BITS:
        raise BridgeError('goggles-bridge encoder settings refused: encoder buffer %s bits > %d'
                          % (upstream_buf, MAX_VBV_BITS))

    def option(name):
        try:
            return cmd[cmd.index(name) + 1]
        except (ValueError, IndexError):
            return None

    problems = []
    if is_x264(settings):
        if option('-c:v') != X264 or option('-force_key_frames') != x264_keyframe_expr(x264_stream(settings)[0]):
            problems.append('not the libx264 command of this path')
    elif is_intel(settings):
        if option('-c:v') != bridge_intel.QSV or option('-force_key_frames') != x264_keyframe_expr(x264_stream(settings)[0]):
            problems.append('not the Intel command of this path')
        tested = list(getattr(settings, 'tested', None) or ())      # the delay test of intel_instead(); none with --encoder=qsv
        if tested and (option('-c:v') is None or cmd[cmd.index('-c:v'):][:len(tested)] != tested):
            problems.append('not the Intel arguments that were tested')
        if '-filter_complex' not in cmd or option('-async_depth') != '1':
            problems.append('pictures can wait in front of the encoder')
    elif not any(c in ('h264_nvenc', 'h264_amf') for c in cmd):
        problems.append('no NVENC or AMF encoder')
    if option('-bf') != '0':
        problems.append('B-frames not disabled')
    bufsize = option('-bufsize')
    if bufsize is None or not bufsize.isdigit() or int(bufsize) > MAX_VBV_BITS:
        problems.append('encoder buffer %s bits > %d' % (bufsize, MAX_VBV_BITS))
    if mode != '160' and 'h264_nvenc' in cmd and '-force_key_frames' in cmd:
        if option('-force_key_frames') != keyframe_expr(int(settings.fps)) or option('-g') != str(settings.fps):
            problems.append('keyframes not the 1.6.1 policy')
    if problems:
        raise BridgeError('goggles-bridge encoder settings refused: %s' % '; '.join(problems))
    return cmd


# ---------------------------------------------------------------------------------------------
# Which device, and is the PC ready for it (PnP data and files only: nothing is opened or sent)
# ---------------------------------------------------------------------------------------------

def control_node(dev):
    """The PnP node of the control interface MI_04 of one winpnp.dji_devices() entry, or None."""
    return next((n for n in dev.get('nodes') or [] if n.get('mi') == 4), None)


# The one-button law (docs: one-button.md): the picture must work whatever driver MI_04 has, and the
# program sets up Microsoft's WinUSB itself when there is none, exactly as the Goggles 3 path does. It
# never asks for DJI Assistant 2 and never replaces a driver the person put there.
#   'dji5'   DJI Assistant 2's 5.0.0.7 driver (libusb0_device): used as it is, byte for byte, through
#            goggles-bridge's own ControlUsb.
#   'libusb' DJI's older 4.x (libusb0_dji) or a stock libusb0 the person set up: used through our own
#            goggles_usb link, the same code the Goggles 3 path uses; never replaced.
#   'winusb' Microsoft's in-box WinUSB (bound by this program on a PC with no DJI software, or by the
#            person): used through goggles_usb.WinUsbLink.
#   'none'   no driver yet: the launcher binds WinUSB (one Windows permission prompt) before the run, also for goggles
#            that Windows calls e3t (B-009, bridge_setup_driver).
#   'other'  some third-party driver the person chose for these goggles: left as it is, never replaced.
NO_MI04_TEXT = ("The goggles are on USB, but Windows has not attached their control connection yet.\n"
                '  Unplug the USB cable, plug it in again and start again.')
# B-009: the interface is there and has no driver at all. Plugging in again never changes that; the next Start does (the
# launcher's bridge_setup_driver). The window has its own copies with their translations: gui/texts.py.
NO_USB_DRIVER_TEXT = ("Windows has no USB driver for the goggles' control connection yet, so this program cannot talk to "
                      'them.\n  Press Start again and click Yes when Windows asks for permission: the program sets the '
                      'driver up by itself.')
NOTHING_CHANGED_TEXT = 'No driver was changed on this PC and nothing was sent to the goggles.'     # may follow it
USB_BACK_LATE_TEXT = ('The USB driver for the goggles is set up, but their control connection has not come back yet.\n'
                      '  Unplug the USB cable, plug it in again and press Start again.')
FOREIGN_DRIVER_TEXT = ('The goggles\' control connection is on the driver "%s", which you set up yourself, so this '
                       'program leaves it as it is and does not use it.\n  To let the program set up its own USB '
                       'connection: remove that driver for the goggles in Device Manager, unplug and plug the cable '
                       'in again, and start again.')


def driver_state(node):
    """'dji5' | 'libusb' | 'winusb' | 'none' | 'other' for the MI_04 PnP node
    (winpnp.dji_devices()[i]['nodes'][k]). Reads PnP data only; opens nothing and sends nothing."""
    service = ((node or {}).get('service') or '').strip().lower()
    if service == 'winusb':
        return 'winusb'
    if service == DRIVER_SERVICE:              # DJI 5.0.0.7 (libusb0_device): the byte-for-byte path
        return 'dji5'
    if service.startswith('libusb0'):          # DJI 4.x (libusb0_dji) or stock libusb0: our own link
        return 'libusb'
    if node is None or not service or (node or {}).get('problem'):
        return 'none'
    return 'other'


def no_driver(node):
    """True when Windows says that the MI_04 PnP node has no driver at all, so there is nothing to replace. A driver with a
    Device Manager problem is a driver ('none' in driver_state, which only says what can be opened); a node whose driver
    was not read (no 'service', which winpnp.usb_nodes always gives) is not one without a driver."""
    return bool(node) and 'service' in node and not (node['service'] or '').strip()


def driver_problem(dev, dll=None):
    """Why the bridge cannot open MI_04 of `dev` right now, or None. Never changes a driver and never asks
    to install anything (one-button law). 'none' returns None: the launcher binds WinUSB before the run, so
    the run never reaches here without a driver; a direct console run with no driver is bound the same way.
    A driver the person set up themselves ('other') is named but never replaced."""
    node = control_node(dev)
    if node is None:
        return NO_MI04_TEXT
    if driver_state(node) == 'other':
        return FOREIGN_DRIVER_TEXT % (node.get('service') or 'unknown')
    return None


def selfcheck_lines(dev):
    """--selfcheck lines for one DJI device that would take this path. Reads PnP data and files only."""
    code, verdict = dev.get('code'), dev.get('verdict')
    if device_profiles.dispatch(code, verdict, experimental=True) != 'bridge':
        return []
    name = device_profiles.lookup(code).name if code else 'DJI Goggles 2 / Integra by USB layout (identity decides)'
    lines = ['INFO  Goggles 2 / Integra path (experimental, %s): %s' % (FLAG, name)]
    if no_driver(control_node(dev)):       # B-009: not "DJI driver present"
        return lines + ['INFO  ' + NO_USB_DRIVER_TEXT.splitlines()[0]]
    if _paths.frozen():                    # the launcher prints bundle_line() once for the bundled copy
        problem = driver_problem(dev)
        return lines + ['INFO  ' + problem.splitlines()[0] if problem
                        else 'PASS  DJI driver 5.0.0.7 on MI_04 and libusb0_device.dll present']
    commit = upstream_commit()
    lines.append('%s  goggles-bridge: %s' % (('PASS', 'at ' + (commit or 'unknown commit') + ' in ' + str(upstream_root()))
                                          if (upstream_root() / 'goggles_bridge' / 'engine.py').is_file()
                                          else ('INFO', 'not fetched - run ' + FETCH_HINT)))
    problem = driver_problem(dev)
    lines.append('INFO  ' + problem.splitlines()[0] if problem else 'PASS  DJI driver 5.0.0.7 on MI_04 and libusb0_device.dll present')
    return lines


def wait_for_device(winpnp, say, log_only, *, sleep=time.sleep, clock=time.monotonic):
    """The DJI device the launcher would use, from PnP data, waiting until one is there. Sends nothing."""
    since, hinted, last = clock(), False, 0.0
    while True:
        try:
            dev = winpnp.pick_device()
        except device_profiles.TwoGoggles as e:
            raise BridgeError('Two or more DJI Goggles 3 are connected: %s.\n  Run again with --goggles <name>'
                              % ', '.join(e.names)) from None
        if dev is not None:
            return dev
        waited = clock() - since
        if not hinted and waited >= HINT_AFTER_S:
            hinted, last = True, clock()
            say('Waiting for the goggles on USB. Switch them on and connect the USB data cable '
                '(a USB-A to USB-C cable if the PC does not see them).')
        elif hinted and clock() - last >= REMIND_EVERY_S:
            last = clock()
            say('Still waiting for the goggles on USB (%d s).' % waited)
        sleep(1.0)


# ---------------------------------------------------------------------------------------------
# The run
# ---------------------------------------------------------------------------------------------

class Reporter:
    """Turns goggles-bridge events into window lines, the status line and the log; keeps the summary."""

    def __init__(self, say, log_only, status=None, remember_device=None, clock=time.monotonic):
        self.say, self.log_only, self.status = say, log_only, status or (lambda line: None)
        self.remember_device = remember_device or (lambda name: None)
        self.clock = clock
        self.summary = dict(model=None, identity=None, frames=0, bytes=0, largest_frame=0, oversize_frames=0,
                            guard_dropped=0, sessions=0, lost=0, capture_restarts=0, errors=[])
        self.waiting = None               # ('virtual_flight' | 'usb' | 'other', since)
        self.stats_seen = 0
        self.ready_said = False
        self.capture_restarting = False   # R2: the next 'streaming' follows a capture restart, not a lost picture
        self.spare_capture = False        # 1.6.7 F4: gfxcapture runs because ddagrab failed on this PC
        self.capture_ended = False        # B-082: the next capture restart follows a capture that ended by itself
        self.held_said = False            # B-082: SESSION_HELD_TEXT is said once per run

    def __call__(self, row):
        """on_event of BridgeEngine: `row` is the logged dict (event + fields)."""
        event = row.get('event')
        handler = getattr(self, 'on_' + str(event), None)
        if handler is not None:
            handler(row)
        if event not in ('stats', 'control_send', 'control_receive'):
            self.log_only('[bridge] %s' % {k: v for k, v in row.items() if k != 'seconds'})

    def on_connected(self, row):
        self.summary['sessions'] += 1
        if self.waiting and self.waiting[0] in ('usb', 'other'):
            self.say(BACK_TEXT)
            self.waiting = None
        # a 'virtual_flight' wait stays: the engine reopens the link for every handshake retry and repeats
        # its waiting event only when the reason changes, so the reminders keep their clock here

    def on_waiting(self, row):
        message = str(row.get('message', ''))
        low = message.lower()
        if message.startswith(F1_RESTART_TEXT):
            self.waiting = ('f1', self.clock())   # a test switch, not a lost link: nothing counted
            self.say(F1_RESTART_TEXT + '.')
            return
        if message == SESSION_HELD_TEXT:
            self.waiting = ('held', self.clock())   # B-082: the goggles are there and answer: not a lost link
            if not self.held_said:
                self.held_said = True
                self.say(message)
            return
        if message == CAPTURE_AGAIN_TEXT:
            self.waiting = ('capture', self.clock())   # B-082: a new ffmpeg ended, not the link: nothing counted
            self.capture_restarting = False            # the picture left the goggles: its return is said
            self.say(message)
            return
        if 'waiting for powered goggles' in low or 'not attached' in low or 'no such device' in low:
            kind = 'usb'                  # upstream DeviceNotFoundError: the goggles are not on USB
        elif 'simulator' in low or 'virtual flight' in low:
            kind = 'virtual_flight'       # upstream SIMULATOR_SILENT: they answer, Virtual Flight is closed
        else:
            kind = 'other'                # the USB link failed (cable pulled during the picture)
        if self.waiting and self.waiting[0] == kind:
            return
        self.waiting = (kind, self.clock())
        if kind == 'virtual_flight':
            self.say(VIRTUAL_FLIGHT_HINT)
        elif kind == 'usb':
            self.summary['lost'] += 1
            self.say(LOST_TEXT if self.summary['sessions'] else
                     'Waiting for the goggles on USB (switched on, data cable, DJI Assistant 2 closed)...')
        else:
            self.summary['lost'] += 1 if self.summary['sessions'] else 0
            self.say('The USB link ended (%s). Waiting for the goggles...' % message)

    def remind(self):
        """Called about once a second from the run: a calm reminder while Virtual Flight stays closed."""
        if self.waiting and self.waiting[0] == 'virtual_flight' and self.clock() - self.waiting[1] >= REMIND_EVERY_S:
            self.waiting = ('virtual_flight', self.clock())
            self.say('Still waiting for More > DJI Virtual Flight on the goggles.')

    def on_ready(self, row):
        self.waiting = None
        self.summary['model'], self.summary['identity'] = row.get('model'), row.get('identity')
        self.say('%s answered (%s). Starting the picture...' % (row.get('model'), row.get('identity')))
        self.remember_device(row.get('model'))

    def on_streaming(self, row):
        if not self.ready_said:
            self.ready_said = True
            self.say('')
            self.say(READY_TEXT)
            self.say(READY_STOP)
            self.say('')
        elif self.capture_restarting:
            self.capture_restarting = False   # the picture never left the goggles: nothing to say
        else:
            self.say('The picture is back.')
        self.capture_ended = False

    def on_capture_restart(self, row):
        """goggles-bridge restarted a capture that sent nothing for 5 s (gfxcapture on a still screen): said once."""
        if self.capture_ended:            # B-082: not a still screen, CAPTURE_RESTART_TEXT was said when it ended
            return
        self.summary['capture_restarts'] += 1
        self.capture_restarting = True
        if self.summary['capture_restarts'] == 1:
            # F4: never the advice to go back to the capture that has just failed
            self.say(STILL_SCREEN_TEXT.split('\n')[0] if self.spare_capture else STILL_SCREEN_TEXT)

    def on_stats(self, row):
        self.stats_seen += 1
        s = self.summary
        s['largest_frame'] = max(s['largest_frame'], int(row.get('frame_bytes_max', 0) or 0))
        s['oversize_frames'] = max(s['oversize_frames'], int(row.get('oversize_frames', 0) or 0))
        line = ('sent %.1f fps | largest frame %d KB | oversize %d | guard %d | usb send p95 %s ms'
                % (row.get('fps', 0), (row.get('frame_bytes_max', 0) or 0) // 1000, row.get('oversize_frames', 0),
                   s['guard_dropped'], row.get('send_ms_p95', 0)))
        self.status(line)
        if self.stats_seen % 6 == 1:
            self.log_only('[bridge] ' + line)

    def on_oversize_frame(self, row):
        self.say('A frame was larger than the goggles accept (%s bytes, limit %s): not sent, encoder restarted.'
                 % (row.get('bytes'), row.get('limit')))

    def on_frame_dropped(self, row):
        self.summary['guard_dropped'] = int(row.get('dropped', 0) or 0)
        self.say('A frame of %s bytes was over the %s-byte limit. It was not sent; sending goes on from the next '
                 'keyframe.' % (row.get('frame_bytes') or row.get('wire_bytes'), row.get('limit')))

    def on_frame_guard(self, row):
        self.summary['guard_dropped'] = int(row.get('dropped', 0) or 0)
        self.say('Stopped: a frame of %s bytes was over the %s-byte limit. It was not sent, and nothing more was '
                 'written to the goggles.' % (row.get('frame_bytes') or row.get('wire_bytes'), row.get('limit')))

    def on_session_ended(self, row):
        self.summary['frames'] += int(row.get('frames', 0) or 0)   # all sessions of the run, not the last one
        self.summary['bytes'] += int(row.get('bytes', 0) or 0)

    def on_error(self, row):
        self.summary['errors'].append(str(row.get('message')))


CAPTURE_ENDED = 'Capture ended. See '            # upstream engine: RuntimeError(f'Capture ended. See {encoder_path}')
# ffmpeg h264_nvenc could not open its session (NV_ENC_ERR_NO_ENCODE_DEVICE); seen live 03.12 with gfxcapture on a
# hybrid Intel + NVIDIA laptop, where ddagrab worked
NVENC_REFUSED = ('openencodesessionex failed', 'no encode device')
HYBRID_GPU_TEXT = ('The graphics card encoder did not accept the frames of this capture method (%s). This can '
                   'happen on laptops with two graphics cards.\n  Start the program again with --capture=ddagrab.')


# One-button law: the installed program ships its own FFmpeg with these, so a person never sees an install
# request. These lines only reach a source run that points at an FFmpeg lacking the capture / encoder; the
# automatic fallback (another capture, the other card, or the processor) still runs the picture.
NO_CAPTURE_TEXT = 'This FFmpeg has no %s capture. Start the program again with --capture=%s.'
NO_ENCODER_TEXT = ('This FFmpeg has no %s encoder for this graphics card. Start with --encoder=%s if the PC has '
                   'that card; otherwise the program encodes on the processor.')


# 1.6.7 F2: the bundled FFmpeg's NVENC needs a newer NVIDIA driver than this PC has (autotune.nvenc_old_driver reads
# FFmpeg's own words). Said instead of goggles-bridge's "try FFmpeg 8.1": nobody can do that with a one-file program.
NVENC_OLD_DRIVER_TEXT = ('The NVIDIA driver on this PC is older than this program needs. Update the NVIDIA driver to %s or '
                         'newer (nvidia.com/drivers) and start again.\n  If your card (GTX 900 or 10 series) does not get '
                         'that driver, this version cannot encode on it for Goggles 2 / Integra; please tell us with '
                         '"Report a problem".')
UPSTREAM_OLD_DRIVER = 'Update your NVIDIA driver.'    # goggles-bridge check_encoder's line for the same failure
# Train 1.7.0 I3 (A-20261205-0009): the same failure on a card whose NVIDIA drivers end before that version (GTX 900/10
# series, TITAN X/Xp/V, Quadro M/P: gpu_probe.old_nvidia_card). "Update the driver" cannot help there; say what is true.
NVENC_OLD_CARD_TEXT = ("This program's FFmpeg needs NVIDIA driver %s or newer for NVENC, and NVIDIA's drivers for the %s "
                       "end before that version%s, so a driver update does not help. This version cannot encode on this "
                       'card for Goggles 2 / Integra; please tell us with "Report a problem".')
VIDEO_CARDS_LOG = 'bridge path: video cards: %s'      # the run log only (1.7.0 I3: the driver versions)


def old_nvidia_card(analyze=None):
    """gpu_probe.old_nvidia_card of this PC: (name, NVIDIA driver number or '') when every NVIDIA card in it is of a
    generation whose drivers end before the one our FFmpeg needs; None otherwise or when it cannot be read."""
    try:
        import gpu_probe
        return gpu_probe.old_nvidia_card((analyze or gpu_probe.analyze)())
    except Exception:  # noqa: BLE001 - only the wording depends on it
        return None


def video_cards_line(analyze=None):
    """gpu_probe.graphics_line of this PC (names and driver versions); '' off Windows or when it cannot be read."""
    try:
        if analyze is None:
            if os.name != 'nt':
                return ''
            import gpu_probe
            analyze = gpu_probe.analyze
        import gpu_probe
        return gpu_probe.graphics_line(analyze())
    except Exception:  # noqa: BLE001 - a log line only
        return ''


def nvenc_driver_needed(log_text, problem=''):
    """The NVIDIA driver version NVENC asked for when it (or goggles-bridge's line) says this PC's is too old, else None."""
    try:
        import autotune                   # the sender's module, as gpu_probe above: only the wording depends on it
        needs = autotune.nvenc_old_driver(log_text)
        if needs is None and (problem or '').startswith(UPSTREAM_OLD_DRIVER):
            needs = autotune.NVENC_NEEDS_DRIVER
    except Exception:  # noqa: BLE001
        return None
    return needs or None


def nvenc_old_driver_text(log_text, problem=''):
    """NVENC_OLD_DRIVER_TEXT when the encoder log (or goggles-bridge's line) says the NVIDIA driver is too old, else ''.
    NVENC_OLD_CARD_TEXT instead when this PC's NVIDIA card never gets that driver (old_nvidia_card)."""
    needs = nvenc_driver_needed(log_text, problem)
    if not needs:
        return ''
    old = old_nvidia_card()
    if old:
        return NVENC_OLD_CARD_TEXT % (needs, old[0], ' (installed: %s)' % old[1] if old[1] else '')
    return NVENC_OLD_DRIVER_TEXT % needs


def capture_ended_hint(message, capture, read_bytes=65536, *, mid_stream=False, restarted=False, was_on=True,
                       start=0):
    """The extra window line for upstream's 'Capture ended. See <encoder log>', read from byte `start` of that log,
    where the ffmpeg that ended began (the ffmpegs of one session share the log, log_end):
    a missing capture filter (review r22 m: ddagrab is the default now, an old FFmpeg has none) or encoder gives
    NO_CAPTURE_TEXT / NO_ENCODER_TEXT; an NVENC session refusal with a capture other than ddagrab gives
    HYBRID_GPU_TEXT; '' otherwise (also when unreadable).
    B-082: a capture that ended after the picture was on (`mid_stream`, also after the one automatic restart:
    `restarted`) never gets '': mid_stream_end_text() when none of the above applies, ddagrab included."""
    if message.startswith(CAPTURE_ENDED):
        path = message[len(CAPTURE_ENDED):]
    elif restarted and message.startswith(NO_VIDEO):   # review L2: the restart answered, then no first picture
        path = message[len(NO_VIDEO):]
    else:
        return ''
    try:
        with open(path.strip(), 'rb') as f:
            f.seek(start)
            head = f.read(read_bytes).decode('utf-8', 'replace')
    except (OSError, ValueError):
        head = None
    hint = '' if head is None else encoder_log_hint(head, capture)
    if hint or not (mid_stream or restarted):
        return hint
    return mid_stream_end_text(capture, restarted, was_on)


def mid_stream_end_text(capture, restarted, was_on=True):
    """MID_STREAM_END_TEXT; `was_on` False: the ffmpeg that ended never brought the picture back."""
    return MID_STREAM_END_TEXT % (capture or 'screen', MID_STREAM_ON if was_on else MID_STREAM_NOT_BACK,
                                  MID_STREAM_RESTARTED if restarted else '')


def log_end(f):
    """The size of the open encoder log `f`: where the ffmpeg that starts now begins to write. 0 when unknown."""
    try:
        return os.fstat(f.fileno()).st_size
    except (AttributeError, OSError, ValueError):
        return 0


# B-082 (A-20261220-0007: Integra, ddagrab, --fps=100; READY, ~40 s of picture, then 'Capture ended'): a capture that
# ends after the picture was on is started once more per run (run_bridge, HeldEncoder); a second end, or a restart that
# does not bring the picture back, ends the run with this text. The causes are the likely ones, not read from the PC.
MID_STREAM_END_TEXT = ('The screen capture (%s) %s%s. Windows can end a capture when the '
                       'screen mode changes (a game going to exclusive full screen, a resolution or refresh-rate '
                       'change), on a UAC prompt or when the PC locks.\n  Start again; if it happens again, run the '
                       'game in a borderless window and send "Report a problem": the report carries the end of the '
                       'encoder log.')
MID_STREAM_ON = 'stopped while the picture was on'
MID_STREAM_NOT_BACK = 'did not bring the picture back'     # after a lost link: this ffmpeg never had a picture
MID_STREAM_RESTARTED = '; one automatic restart of the capture did not help'
NO_VIDEO = 'No video from display. See '        # upstream engine: no first picture within its silent limit
RESTART_MIN_LEFT_S = 6.0      # --bridge-seconds with less than this left: no restart (the engine starts it after 5 s)
CAPTURE_END_GRACE_S = 0.2     # an ffmpeg that the engine itself is stopping lets go of its output within this
CAPTURE_RESTART_TEXT = 'The screen capture stopped while the picture was on; starting it once more...'
CAPTURE_RESTART_LOG = ('bridge path: B-082 capture ended after the picture was on (%s); one capture restart in the same '
                       'session')
# The same restart for a new ffmpeg (after a lost link, or the engine's still-screen restart) that ended before its
# first picture. The engine starts no capture again without a first picture, so this one gets a new session.
CAPTURE_AGAIN_TEXT = 'The screen capture stopped before the picture came back; starting it once more...'
CAPTURE_AGAIN_LOG = 'bridge path: B-082 capture ended before the picture came back (%s); one capture restart in a new session'
# Live on Integra (21.12, build-0bec30a, 2 of 2): a new session 0.2 s after the old one gets d6 to simulator mode. The
# goggles are never told that a session is over, so they seem to hold it for a while; saved Integra runs were accepted
# about 3 s after the old session (3 of 3, 11.12) and 37 s after a refusal. The waits are silent (nothing is opened: a
# try sends heartbeats and may keep the old session alive), and the last one alone is longer than the measured 37 s.
SESSION_HELD_WAITS_S = (5.0, 10.0, 45.0)
SESSION_HELD_REPLY = b'\xd6'
# The window shows the same words as the hint of its step 'held' (gui/stream.py BRIDGE_HELD_HINT).
SESSION_HELD_TEXT = ('The goggles do not accept a new picture connection yet. The program waits and tries again by '
                     'itself, for about a minute; leave the goggles connected.')
SESSION_HELD_LOG = 'bridge path: B-082 the goggles refused the new session (0b/1a: d6); %s'
# Train 1.8.6: the link was lost without a capture end and every try was refused (1.8.5: the raw "0b/1a: d6" at once)
SESSION_HELD_END_TEXT = ('The USB connection to the goggles was lost, and the goggles did not accept a new picture '
                         'connection for about a minute.\n  Wait a minute and press Start again. If that does not help, '
                         'switch the goggles off and on first.')
ENCODER_TAIL_LOG = 'bridge path: encoder log tail (%d of its last lines, %s):'
ENCODER_TAIL_LINE = 'bridge path: encoder log | %s'
ENCODER_TAIL_LINES = 25
ENCODER_TAIL_BYTES = 16384
ENCODER_HEAD_LINES = 25                           # B-003: the start of the ffmpeg that failed, where it names the cause
ENCODER_HEAD_LOG = 'bridge path: encoder log start (%d of its first lines, %s):'
ENCODER_GAP_TEXT = '... %d more lines ...'
_SEE_LOG = re.compile(r'\bSee (.+?\.log)\s*$')


def encoder_log_tail(path, lines=ENCODER_TAIL_LINES, read_bytes=ENCODER_TAIL_BYTES):
    """The last lines of an encoder log (ffmpeg's stderr), its runs of 'frame=' progress lines kept as the last one of
    each run; [] when it cannot be read. Never cut here (review L1: a cut inside a user folder with a space left part
    of the name to the sanitiser); the report cuts each line at feedback.LINE_MAX after masking, and read_bytes
    bounds the whole tail."""
    try:
        with open(path, 'rb') as f:
            size = f.seek(0, 2)
            f.seek(max(0, size - read_bytes))
            data = f.read()
    except (OSError, ValueError, TypeError):
        return []
    rows = [ln.rstrip() for ln in data.decode('utf-8', 'replace').splitlines() if ln.strip()]
    if size > read_bytes:
        rows = rows[1:]                   # the first one may start in the middle
    out = []
    for ln in rows:
        if out and ln.lstrip().startswith('frame=') and out[-1].lstrip().startswith('frame='):
            out[-1] = ln
        else:
            out.append(ln)
    return out[-lines:]


def encoder_log_head(path, tail, start=0, lines=ENCODER_HEAD_LINES, read_bytes=ENCODER_TAIL_BYTES):
    """B-003: the first lines of the encoder log from byte `start`, where the last ffmpeg began, without its 'frame='
    lines and without those `tail` (encoder_log_tail) already has; [] when it cannot be read. Whole lines, as there."""
    try:
        with open(path, 'rb') as f:
            f.seek(start)
            data = f.read(read_bytes)
            more = bool(f.read(1))
    except (OSError, ValueError, TypeError):
        return []
    rows = [ln.rstrip() for ln in data.decode('utf-8', 'replace').splitlines() if ln.strip()]
    if more:
        rows = rows[:-1]                  # the last one may end in the middle
    rows = [ln for ln in rows if not ln.lstrip().startswith('frame=')]
    if not more:                          # the tail has the last lines of the same text
        rows = rows[:max(0, len(rows) - sum(not ln.lstrip().startswith('frame=') for ln in tail))]
    return rows[:lines]


def log_encoder_tail(message, log_only, start=0):
    """B-082: the run log (and so 'Report a problem', through feedback.sanitise) gets the end of the encoder log that an
    engine error names ('Capture ended. See <log>', 'No video from display. See <log>'). Only on that error path.
    B-003: before it the start of what the last ffmpeg wrote (`start`: log_end at its start), when the end lacks it."""
    m = _SEE_LOG.search(str(message))
    if not m:
        return
    tail = encoder_log_tail(m.group(1))
    head = encoder_log_head(m.group(1), tail, start)
    if head:
        log_only(ENCODER_HEAD_LOG % (len(head), Path(m.group(1)).name))
        for ln in head:
            log_only(ENCODER_TAIL_LINE % ln)
    log_only(ENCODER_TAIL_LOG % (len(tail), Path(m.group(1)).name))
    for ln in tail:
        log_only(ENCODER_TAIL_LINE % ln)


class HeldEncoder:
    """The ffmpeg process as the engine sees it (start_encoder in run_bridge), everything passed through unchanged.

    B-082: when ffmpeg's output ends by itself and `hold(let_go)` says so, the engine's reader waits instead of getting
    the end. The engine then sees a capture that sends nothing and starts it again after its SILENT_SECONDS inside the
    same USB session, heartbeats going on: no new session, so no d6. The engine always lets go: it stops the process
    or closes its output before a restart and at the end of a session. An error that `hold` raises reaches the engine as
    the reader's."""

    def __init__(self, proc, hold):
        self.proc, self.hold = proc, hold
        self.let_go = threading.Event()
        self.stdout = _HeldOutput(self, proc.stdout)

    def terminate(self):
        self.let_go.set()
        return self.proc.terminate()

    def kill(self):
        self.let_go.set()
        return self.proc.kill()

    def __getattr__(self, name):
        return getattr(self.proc, name)


class _HeldOutput:
    def __init__(self, encoder, out):
        self.encoder, self.out = encoder, out

    def read(self, size=-1):
        data = self.out.read(size)
        if not data and not self.encoder.let_go.is_set() and self.encoder.hold(self.encoder.let_go):
            self.encoder.let_go.wait()
        return data

    def close(self):
        self.encoder.let_go.set()
        return self.out.close()

    def __getattr__(self, name):
        return getattr(self.out, name)


class SessionHeld:
    """B-082: the USB session was lost once the picture had been on and the goggles refuse the new one (d6 to simulator
    mode): after a capture end or, since 1.8.6, any other loss of the link.

    While `armed()`, a session is opened through _HeldSession: its read turns that one reply into the engine's retried
    USB error, and check() keeps the next open back until the wait is over (SESSION_HELD_WAITS_S). The engine's own
    reconnect loop does the rest: it asks about once a second, ends at once on Stop, a window close and
    --bridge-seconds, and reports an unchanged reason once. After the last wait the reply goes through and the engine
    ends the run as before (`gave_up`). Nothing new is sent: a try is the engine's normal handshake. `row(event, **fields)`
    writes each refusal that is tried again to the jsonl: the engine logs a reply only after the read that raises here."""

    def __init__(self, armed, retry_error, log_only, *, waits=None, clock=time.monotonic, row=lambda event, **fields: None):
        self.armed, self.retry_error, self.log_only, self.clock, self.row = armed, retry_error, log_only, clock, row
        self.waits = SESSION_HELD_WAITS_S if waits is None else waits
        self.tries = 0                    # refused sessions so far
        self.not_before = None            # clock time of the next open
        self.gave_up = False              # the last try was refused too

    def accepted(self):
        """The picture is on (again): the next lost link has all its tries."""
        self.tries, self.not_before = 0, None

    def check(self):
        """Before a session is opened: raises the retried error while the wait goes on."""
        if self.not_before is not None and self.clock() < self.not_before:
            raise self.retry_error(SESSION_HELD_TEXT)

    def transport(self, inner):
        return _HeldSession(inner, self) if self.armed() else inner

    def refused(self):
        """The goggles refused a session: True = wait and try again, False = that was the last try."""
        if self.tries >= len(self.waits):
            self.log_only(SESSION_HELD_LOG % ('no more tries after %d' % self.tries))
            self.gave_up = True
            return False
        wait = self.waits[self.tries]
        self.tries += 1
        self.not_before = self.clock() + wait
        self.log_only(SESSION_HELD_LOG % ('try %d of %d in %g s' % (self.tries, len(self.waits), wait)))
        self.row('session_refused', reply=SESSION_HELD_REPLY.hex(), attempt=self.tries, tries=len(self.waits), wait_s=wait)
        return True


class _HeldSession(_RestartOnce):
    """One session of the engine while SessionHeld is armed: only the reply to simulator mode is looked at."""

    def __init__(self, inner, held):
        super().__init__(inner, None)
        self.held = held                  # None once the goggles answered: one answer per session

    def write(self, data):
        return self.inner.write(data)

    def read(self, timeout_ms=100):
        data = self.inner.read(timeout_ms)
        if data and self.held is not None:
            for p in incoming_packets(data):
                if p.cmd == SIM_MODE and p.flags & RESPONSE_BIT:
                    held, self.held = self.held, None
                    if bytes(p.payload) == SESSION_HELD_REPLY and held.refused():
                        raise held.retry_error(SESSION_HELD_TEXT)
                    break
        return data


def encoder_log_hint(log_text, capture):
    """capture_ended_hint's reading of an encoder log's text (the session's log, or the prewarm's stderr: review 28
    R4, the same failure gives the same action wherever it is found). '' when none applies."""
    head = (log_text or '').lower()
    if capture in CAPTURES and "no such filter: '%s'" % capture in head:
        return NO_CAPTURE_TEXT % (capture, 'gfxcapture' if capture == 'ddagrab' else 'ddagrab')
    for codec, name, other in (('h264_nvenc', 'NVIDIA NVENC', 'amf'), ('h264_amf', 'AMD AMF', 'nvenc')):
        if "unknown encoder '%s'" % codec in head:
            return NO_ENCODER_TEXT % (name, other)
    old_driver = nvenc_old_driver_text(log_text)
    if old_driver:
        return old_driver
    if capture == 'ddagrab':
        return ''
    return HYBRID_GPU_TEXT % capture if any(m in head for m in NVENC_REFUSED) else ''


# 1.6.3 F4 (report A-20261205-0014: Intel Arc B580 only; 1.6.0 picked ddagrab + nvenc and ended with "Capture ended",
# 0 pictures). This path encodes only with NVENC or AMF; ffmpeg loads them from these DLLs by name (upstream's
# default_windows_encoder looks for the same files, and picks nvenc when neither is there).
ENCODER_DLLS = {'nvenc': 'nvEncodeAPI64.dll', 'amf': 'amfrt64.dll'}
ENCODER_VENDORS = ('nvidia', 'amd')
# Lane 186: the processor encodes on such a PC, so this is said only when that failed too or --encoder was chosen by hand
NO_NVIDIA_AMD_TEXT = ('This PC has no NVIDIA or AMD video card that can encode (video cards found: %s); the Goggles 3 path '
                      'also works with Intel.%s')
# Train 1.7.0 I8 (A-20261205-0014, A-20261209-0020): the goggles answered the identity request before this refusal,
# so the text names them and the cards; it keeps "no NVIDIA or AMD video card" and drops the Goggles 3 hint.
NO_NVIDIA_AMD_MODEL_TEXT = ('These goggles answered as %s (%s). This PC has no NVIDIA or AMD video card that can encode '
                            '(video cards found: %s).%s')


def encoder_dlls(system_root=None):
    """{'nvenc': bool, 'amf': bool}: is the encoder's DLL installed in System32."""
    sys32 = Path(system_root or os.environ.get('SystemRoot', r'C:\Windows'), 'System32')
    return {enc: (sys32 / name).is_file() for enc, name in ENCODER_DLLS.items()}


def video_cards(analyze=None, names=None):
    """[(name, vendor)] of this PC's graphics adapters. DXGI first (gpu_probe: the render-only NVIDIA card of a laptop
    is listed too), without software adapters; else the display adapters' names with vendor 'unknown'; [] when
    neither answers."""
    try:
        if analyze is None:
            import gpu_probe
            analyze = gpu_probe.analyze
        cards = [(a.get('name') or '?', a.get('vendor') or 'unknown') for a in analyze().get('adapters') or []
                 if not a.get('software') and a.get('vendor_id', 1)]
        if cards:
            return list(dict.fromkeys(cards))
    except Exception:  # noqa: BLE001 - only the wording of a failure depends on it
        pass
    try:
        if names is None:
            import winpnp
            names = winpnp.display_adapters
        return list(dict.fromkeys((n, 'unknown') for n in names() if n))
    except Exception:  # noqa: BLE001
        return []


def no_nvidia_amd(cards, dlls, tried=False):
    """True when neither NVENC nor AMF can open on this PC: no NVIDIA or AMD card among `cards`, and either neither
    encoder DLL is installed (ffmpeg cannot load them), or (`tried`: an encode on this PC already failed) every card's
    vendor is known (a left-over NVIDIA driver after a card change keeps its DLL)."""
    if any(vendor in ENCODER_VENDORS for _, vendor in cards):
        return False
    if not any(dlls.values()):
        return True
    return tried and bool(cards) and all(vendor != 'unknown' for _, vendor in cards)


# 1.6.7 F4 (A-20261209-0018): an AMD card without its driver's encoder file. goggles-bridge picks NVENC when it finds
# neither file, so the error blamed an NVIDIA driver that PC never had.
AMD_DRIVER_TEXT = ('The AMD video card of this PC (%s) has no AMD driver with a video encoder installed. Install the current '
                   'AMD driver (AMD Software, amd.com/support) and start again.%s')


def card_problem(cards, dlls, tried=False, sent=False, model=None):
    """The text for a PC whose video cards cannot encode on this path (no NVIDIA or AMD card; an AMD card without
    its driver), None when they may. `model`: the identity code the goggles answered (ZV900 / ZV901), or None."""
    if no_nvidia_amd(cards, dlls, tried=tried):
        return no_nvidia_amd_text(cards, sent=sent, model=model)
    amd = [name for name, vendor in cards if vendor == 'amd']
    if amd and not dlls.get('amf') and not any(v in ('nvidia', 'unknown') for _, v in cards) \
            and (tried or not dlls.get('nvenc')):
        return AMD_DRIVER_TEXT % (', '.join(amd), '' if sent else ' ' + ONLY_IDENTITY_SENT)
    return None


def no_nvidia_amd_text(cards, sent=False, model=None):
    """NO_NVIDIA_AMD_TEXT; NO_NVIDIA_AMD_MODEL_TEXT (the model and the cards, no Goggles 3 hint) when the goggles
    answered as ZV900 / ZV901 (1.7.0 I8: these goggles are not Goggles 3, so that hint does not apply to them)."""
    found = ', '.join(name for name, _ in cards) or 'none'
    tail = '' if sent else ' ' + ONLY_IDENTITY_SENT
    if model in MODELS:
        return NO_NVIDIA_AMD_MODEL_TEXT % (MODELS[model], model, found, tail)
    return NO_NVIDIA_AMD_TEXT % (found, tail)


DJI_USB_ID = (0x2CA3, 0x0020)                     # the VID:PID upstream's backend enumerates
CONTROL_INTERFACE = (4, 0xFF, 0x43, 0x01)         # MI_04: number, class, subclass, protocol


def is_control_node(node):
    """True when one node of upstream's backend list is a 2ca3:0020 control interface MI_04 (ff/43/01).

    Reads the descriptors PyUSB already holds; no string descriptor, no transfer. A 2ca3:0020 node whose
    descriptors cannot be read counts as a control node (doubt refuses, D5)."""
    if (getattr(node, 'idVendor', None), getattr(node, 'idProduct', None)) != DJI_USB_ID:
        return False
    try:
        return any((i.bInterfaceNumber, i.bInterfaceClass, i.bInterfaceSubClass, i.bInterfaceProtocol)
                   == CONTROL_INTERFACE for cfg in node for i in cfg)
    except Exception:  # noqa: BLE001 - unreadable descriptor: counted
        return True


def device_selector(up, bus_name=''):
    """select_control_device for upstream's ControlUsb. Nothing is opened, claimed or written here.

    Without `bus_name` (one DJI device on USB, D5): refused (DeviceRefused) when upstream's backend list holds more
    than one 2ca3:0020 MI_04 node; with one, the list goes to upstream's own selector unchanged.
    With `bus_name` (several DJI devices on USB and this one chosen, lane 171-multi): only the MI_04 node whose
    device reports that bus name goes to upstream's selector (by_bus_name); no other node is opened by upstream."""
    base = up.usb.select_control_device

    def select(devices):
        devices = list(devices)
        if bus_name:
            picked = by_bus_name([d for d in devices if is_control_node(d)], bus_name)
            try:
                return base(picked)
            except BaseException:         # LinkSpeedError, RuntimeError: the name request's handle is let go (R2)
                for node in picked:
                    let_go(node)
                raise
        n = sum(1 for d in devices if is_control_node(d))
        if n > 1:
            raise DeviceRefused(two_devices_text('%d control interfaces of DJI devices on the DJI driver' % n))
        return base(devices)
    return select


def let_go(node):
    """Close whatever PyUSB holds open on one backend node (a string request opens a handle); never a claim."""
    try:
        import usb.util
        usb.util.dispose_resources(node)
    except Exception:  # noqa: BLE001 - nothing was claimed on it: nothing to undo
        pass


def by_bus_name(nodes, bus_name):
    """[the one MI_04 node of `nodes` whose device reports `bus_name` in full], or [] when every node answered with
    another name (the chosen device has no control link now: upstream's selector then says it waits).

    The name test is goggles_usb's libusb0 matcher (_node_bus_name): standard GET_DESCRIPTOR string requests only (no
    DUML, no bulk transfer, no claim), bounded by goggles_usb.SCAN_S for all nodes; every node not taken is let go
    at once. Two nodes reporting the name, or any node whose name could not be read (even beside one that reports
    it: the mute one may carry the same name, as a Goggles 3 in its charger boot calls itself e3t-<serial> and the
    Goggles 3 and the Integra can share the serial): DeviceRefused, every node let go, nothing was claimed."""
    import goggles_usb
    deadline = goggles_usb._clock() + goggles_usb.SCAN_S
    hits, unread = [], 0
    for node in nodes:
        try:
            hit = goggles_usb._node_bus_name(node, bus_name, deadline)
        except Exception:  # noqa: BLE001 - a node that cannot be asked is a doubt
            hit = None
        if hit is True:
            hits.append(node)
            continue
        unread += hit is None
        let_go(node)
    if len(hits) > 1 or unread:           # ambiguity of any kind (A1): refused before upstream claims a node
        for node in hits:
            let_go(node)
        if len(hits) > 1:
            raise DeviceRefused(same_name_text(bus_name, '%d control interfaces on the DJI driver' % len(hits)))
        raise DeviceRefused(unread_name_text(bus_name))
    return hits


class ControlOpener:
    """dll -> upstream ControlUsb (the default open_inner); nothing is written by opening; a busy claim of interface 4
    raises BusyClaim (D17). `bus_name` is the launcher's pick. `by_name` is set by check_pick() before every open:
    False with one DJI device on USB (device_selector without a name, D5: more than one DJI control interface in the
    backend refuses), True with several and this one chosen (only the control interface that reports `bus_name`)."""

    def __init__(self, up, write_size=16384, bus_name=''):
        self.up, self.write_size, self.bus_name, self.by_name = up, write_size, bus_name or '', False

    def __call__(self, dll):
        usb_api = self.up.usb
        real = usb_api.select_control_device
        if self.by_name:
            if not self.bus_name.strip():
                raise DeviceRefused(no_pick_text(self.bus_name))
            usb_api.select_control_device = device_selector(self.up, self.bus_name)
        else:
            usb_api.select_control_device = device_selector(self.up)
        try:
            return usb_api.ControlUsb(dll, write_size=self.write_size)
        except Refused:
            raise
        except Exception as e:
            if is_busy_claim(e):
                raise BusyClaim(BUSY_TEXT) from e
            raise
        finally:
            usb_api.select_control_device = real


def control_opener(up, write_size=16384, bus_name=''):
    return ControlOpener(up, write_size, bus_name)


class LinkTransport:
    """A goggles_usb link (WinUsbLink, or a libusb0 link for DJI's 4.x / stock driver) presented as the
    inner transport the engine expects: write(data), read(timeout_ms), close, context manager. Used for
    the bridge path when MI_04 is on Microsoft's WinUSB (bound by this program or the person) or on a
    libusb0 driver other than DJI 5.0.0.7. A link that goes away mid-transfer raises the engine's own
    retry error (up.usb.UsbTransportError), so a pulled cable reconnects exactly as on the DJI 5.x path;
    a read timeout returns no bytes, not an error. The short-write guard lives in the link's write
    (screen safety)."""

    def __init__(self, link, retry_error):
        self.link = link
        self.retry_error = retry_error

    def write(self, data):
        import goggles_usb
        try:
            self.link.write(data)
        except goggles_usb.UsbGone as e:
            raise self.retry_error(str(e)) from e

    def read(self, timeout_ms=100):
        import goggles_usb
        try:
            return self.link.read(65536, timeout_ms)
        except goggles_usb.UsbGone as e:
            raise self.retry_error(str(e)) from e

    def close(self):
        try:
            self.link.close()
        except Exception:  # noqa: BLE001 - nothing is held if it never opened
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


class BridgeOpener:
    """The bridge inner opener that works with whatever driver MI_04 has (one-button law). At every open
    it looks up the chosen device in `pnp` (the same PnP list the one-device rule uses: winpnp.dji_devices
    by default, faked in tests), reads only its MI_04 driver, and routes (opens nothing, sends nothing
    before the open):
      'dji5'   (libusb0_device, DJI 5.0.0.7) -> control_opener, goggles-bridge's own ControlUsb, byte
               for byte as before;
      'libusb' (DJI's 4.x libusb0_dji, or a stock libusb0 the person set up) and 'winusb' (Microsoft's
               in-box WinUSB) -> goggles_usb link behind LinkTransport;
      'none'/'other' -> Refused (the launcher binds WinUSB before the run; this stays as defence, and for goggles
               plugged into another port during the run, where Windows has no driver for them yet).
    `by_name` is set by check_pick before every open (several DJI devices, this one chosen): forwarded to
    ControlOpener on the 5.x path, and the node-match flag on the link path. Reading the device fresh each
    open takes the driver as it is now, after a re-plug or a composition change."""

    def __init__(self, up, dev, write_size=16384, bus_name='', pnp=None):
        self.up = up
        self.dev = dev
        self.write_size = write_size
        self.bus_name = bus_name or dev.get('bus_name') or ''
        self.port = dev.get('port') or ''
        self.pnp = pnp
        self.by_name = False

    def _fresh(self):
        """The chosen device's current PnP entry from `pnp`, or the one passed at build time."""
        if self.pnp is None:
            return self.dev
        want_bus = (self.bus_name or '').strip().lower()
        want_port = (self.port or '').strip().lower()
        for d in self.pnp() or []:
            bus = (d.get('bus_name') or '').strip().lower()
            if want_bus and want_bus not in (bus, bus.split('-')[0]):
                continue
            if want_port and want_port != (d.get('port') or '').strip().lower():
                continue
            return d
        return self.dev

    def __call__(self, dll):
        dev = self._fresh()
        node = control_node(dev)
        state = driver_state(node)
        if state == 'dji5':
            delegate = control_opener(self.up, self.write_size, self.bus_name)
            if hasattr(delegate, 'by_name'):
                delegate.by_name = self.by_name
            return delegate(dll)              # upstream ControlUsb, unchanged
        if state in ('libusb', 'winusb'):
            return self._open_link(dev)
        if no_driver(node) and (dev.get('code') or device_profiles.named_e3t(dev)):   # the next Start sets it up
            raise DeviceRefused(NO_USB_DRIVER_TEXT)
        raise DeviceRefused(driver_problem(dev, dll) or NO_MI04_TEXT)

    def _open_link(self, dev):
        import goggles_usb
        ep_out, ep_in = goggles_usb.EP_OUT, goggles_usb.EP_IN
        wanted = {(ep_out, ep_in)}
        pick = self.bus_name if self.by_name else ''   # a name only to tell several DJI devices apart
        try:
            g = goggles_usb.Goggles._open_windows(dev.get('nodes') or [], wanted, pick, self.by_name)
        except goggles_usb.NoDriver as e:
            raise DeviceRefused(driver_problem(dev) or str(e)) from None
        link = next((l for l in g.links if getattr(l, 'ep_out', None) == ep_out
                     and getattr(l, 'ep_in', None) == ep_in), None)
        if link is None:
            raise DeviceRefused(NO_MI04_TEXT)
        try:
            link.open()
        except goggles_usb.UsbBusy as e:
            raise BusyClaim(BUSY_TEXT) from e
        retry = getattr(getattr(self.up, 'usb', None), 'UsbTransportError', BridgeError)
        return LinkTransport(link, retry)


def bridge_opener(up, dev, write_size=16384, bus_name='', pnp=None):
    return BridgeOpener(up, dev, write_size, bus_name, pnp)


def two_devices_text(what):
    return ('More than one DJI device is on USB (%s). Unplug the other DJI device (or switch it off) and run '
            'again.\n  Nothing was sent to them.' % what)


def choose_text(what):
    """Several DJI devices and no choice: the launcher's choose words (the window says "choose them on the Goggles
    screen" instead, gui/texts.py)."""
    return ('More than one DJI device is on USB (%s): choose one with --goggles <name>, or unplug the other DJI '
            'device (or switch it off) and run again.\n  Nothing was sent to them.' % what)


def same_name_text(name, what):
    return ('More than one DJI device on USB answers to the name "%s" (%s), so this program cannot tell which one '
            'you chose. Unplug the other DJI device (or switch it off) and run again.\n  Nothing was sent to them.'
            % (name, what))


def unread_name_text(name):
    return ('Several DJI devices are on USB and the USB name of one of them could not be read, so this program '
            'cannot tell which one is "%s". Unplug the other DJI device (or switch it off) and run again.\n'
            '  Nothing was sent to them.' % name)


def no_pick_text(name):
    return ('Several DJI devices are on USB and this run cannot open "%s" by its USB name. Unplug the other DJI '
            'device (or switch it off) and run again.\n  Nothing was sent to them.' % name)


CHOSEN = 'chosen'                                 # check_one_device: several DJI devices, the pick is the chosen one


def goggles_choice(argv):
    """The user's choice of DJI device, as winpnp.pick_device reads it: --goggles <name> in `argv` (the window passes
    the selected row's bus name), else winpnp.SELECT, else SHRAMKO_GOGGLES (main() sets it from --goggles); ''."""
    args = [str(a) for a in (argv or [])]
    if '--goggles' in args[:-1]:
        return args[args.index('--goggles') + 1].strip()
    winpnp = sys.modules.get('winpnp')
    picked = (getattr(winpnp, 'SELECT', None) or {}).get('bus_name') if winpnp is not None else None
    return str(picked or os.environ.get('SHRAMKO_GOGGLES') or '').strip()


def check_one_device(pnp, bus_name, port, choice=''):
    """The device rule from PnP data before every open: `pnp()` lists the DJI devices (winpnp.dji_devices). Sends
    nothing. None there: False (gone, no attempt).

    One device (D5): None when it is the launcher's pick (same bus name and port), else DeviceRefused.
    Several (lane 171-multi): without `choice` (--goggles, the window's selected row) DeviceRefused with choose_text.
    With it, exactly one of them must answer to the choice (its full bus name or the part before '-', as
    winpnp.pick_device) and be the pick: then CHOSEN (the opener takes only that device, by its bus name). None
    answers: False (the chosen one is gone: no attempt). Two or more: DeviceRefused (Goggles 3 and Integra share a
    serial, and a Goggles 3 in its charger boot calls itself e3t-<serial> too)."""
    devices = list(pnp() or [])
    if not devices:
        return False

    def norm(text):
        return (text or '').strip().lower()
    seen = None
    if len(devices) > 1:
        names = ', '.join(str(d.get('bus_name') or d.get('instance_id') or '?') for d in devices)
        want = norm(choice)
        if not want:
            raise DeviceRefused(choose_text(names))
        named = [d for d in devices if want in (norm(d.get('bus_name')), norm(d.get('bus_name')).split('-')[0])]
        if not named:
            return False
        if len(named) > 1:
            raise DeviceRefused(same_name_text(choice.strip(), ', '.join(
                '%s at %s' % (d.get('bus_name') or '?', d.get('port') or '?') for d in named)))
        devices, seen = named, CHOSEN
    got = devices[0]
    if (norm(got.get('bus_name')), norm(got.get('port'))) != (norm(bus_name), norm(port)):
        raise DeviceRefused('Another DJI device is on USB now ("%s" at %s, not "%s" at %s). Run again with the '
                            'goggles only.\n  Nothing was sent to it.'
                            % (got.get('bus_name') or '', got.get('port') or '', bus_name or '', port or ''))
    return seen


def check_pick(pnp, bus_name, port, choice, open_inner):
    """check_one_device, then tell the opener how to open: False (no device: no attempt), else None. With several
    DJI devices (CHOSEN) an opener that cannot pick by bus name (no `by_name`) is refused: fail closed."""
    seen = check_one_device(pnp, bus_name, port, choice)
    if seen is False:
        return False
    if seen == CHOSEN and not hasattr(open_inner, 'by_name'):
        raise DeviceRefused(no_pick_text(bus_name))
    if hasattr(open_inner, 'by_name'):
        open_inner.by_name = seen == CHOSEN
    return None


def transport_factory(up, bus_name, port, on_event, write_size=16384, *, pnp, open_inner=None,
                      clock=time.monotonic, goggles2_consent=False, on_frame=None, assistant=None, choice=''):
    """BridgeEngine transport_factory: the chosen device only, behind GuardedTransport, after the identity probe.

    Every call first checks the one-device rule from PnP data (`pnp`, winpnp.dji_devices): more than one DJI
    device, or one that is not the launcher's pick (`bus_name`, `port`), raises DeviceRefused before anything
    is opened; none raises the upstream UsbTransportError (no attempt counted). Then it opens the device
    (`open_inner(dll)`, default control_opener: upstream ControlUsb, refused with more than one DJI control
    interface in the backend list), wraps it in a stage-1 GuardedTransport and probes the identity. Only an
    exact ZV900 / ZV901 reply opens stage 2 and returns the transport to the engine. A reply naming another
    model raises IdentityRefused at once; no valid reply raises the upstream UsbTransportError (the engine
    retries after its delay) until PROBE_ATTEMPTS failed probes, then IdentityRefused. The inner transport is
    closed on every failed probe. Failed probes are counted in this closure across reconnects and never
    reset; an open that fails before the write does not count; once refused, every later call raises the same
    Refused type without opening anything. Contract C1: a ZV900 (DJI Goggles 2) reply without `goggles2_consent`
    closes the link and raises ConsentRefused (GOGGLES2_CONSENT_TEXT; event 'refused' with code
    GOGGLES2_CONSENT_CODE); a ZV901 (Integra) never needs it.
    factory.state: failed (int), refused (message or None), refused_as (the Refused type), identity (the last
    accepted Identity). Lane 171-multi: with several DJI devices on USB the `choice` (goggles_choice) must name
    exactly the pick, and the default opener then takes only the control interface that reports `bus_name`
    (check_pick, by_bus_name); the identity reply still decides as above."""
    open_inner = open_inner or control_opener(up, write_size, bus_name)
    if assistant is None:                 # [(pid, name, path)] of running DJI Assistant 2 programs
        import winpnp
        assistant = winpnp.dji_assistant_processes
    retry = getattr(getattr(up, 'usb', None), 'UsbTransportError', BridgeError)
    state = dict(failed=0, refused=None, refused_as=IdentityRefused, identity=None)

    def refuse(message, kind=IdentityRefused):
        state['refused'], state['refused_as'] = message, kind
        raise kind(message)

    def factory(dll):
        if state['refused']:
            raise state['refused_as'](state['refused'])
        try:
            running = assistant()
        except Exception:  # noqa: BLE001 - winpnp.AssistantUnknown, or any failure of the check: fail closed (A1)
            refuse(ASSISTANT_UNKNOWN_RUNS_TEXT, AssistantUnknownRefused)
        if running:                       # opened after the start (to update these goggles?): nothing is opened
            refuse(ASSISTANT_RUNS_TEXT, AssistantRefused)
        try:
            if check_pick(pnp, bus_name, port, choice, open_inner) is False:
                raise retry('DJI device "%s" not on USB' % bus_name)   # gone: no attempt, the engine retries
            inner = open_inner(dll)
        except Refused as e:              # DeviceRefused, BusyClaim: before any write, no attempt counted
            refuse(str(e), type(e))
        guarded = GuardedTransport(inner, on_event, on_frame=on_frame)
        try:
            found = probe_identity(guarded, PROBE_SEQ + state['failed'], clock=clock)
        except BaseException as e:
            guarded.close()
            if not isinstance(e, Exception):
                raise                     # Ctrl+C: closed, not counted
            state['failed'] += 1          # the write may have gone out: counted
            if state['failed'] >= PROBE_ATTEMPTS:
                refuse(no_reply_text(state['failed']))
            raise
        if found is not None and found.code == 'ZV900' and not goggles2_consent:
            guarded.close()
            (on_event or (lambda event, **fields: None))('refused', code=GOGGLES2_CONSENT_CODE, identity=found.text)
            refuse(GOGGLES2_CONSENT_TEXT, ConsentRefused)
        if found is not None and found.code in MODELS:
            state['identity'] = found
            guarded.open_stage2()
            return guarded
        guarded.close()
        if found is not None:             # F3: never a hand-over after this run already streamed to a Goggles 2 / Integra
            refuse(refused_text(found),
                   Goggles3Answered if is_goggles3(found) and state['identity'] is None else IdentityRefused)
        state['failed'] += 1
        if state['failed'] >= PROBE_ATTEMPTS:
            refuse(no_reply_text(state['failed']))
        raise retry('no valid identity reply within %.1f s (try %d of %d)'
                    % (PROBE_WINDOW_S, state['failed'], PROBE_ATTEMPTS))
    factory.state = state
    return factory


def run_probe(open_inner, dll, say, *, clock=time.monotonic):
    """--bridge-probe (D16): open, one identity request, print the reply and the verdict, close. Never builds the
    engine; nothing but the identity template is sent. Returns dict(identity, verdict)."""
    try:
        inner = open_inner(dll)
    except BridgeError:
        raise
    except Exception as e:            # t4-c r1 m1: an open error is raised before any write
        raise BridgeError('Identity probe: the goggles could not be opened (%s).\n  Nothing was sent.' % e) from None
    guarded = GuardedTransport(inner)
    try:
        found = probe_identity(guarded, PROBE_SEQ, clock=clock)
    except BridgeError:
        raise
    except Exception as e:
        raise BridgeError('Identity probe: sending the identity request or reading its reply failed (%s).\n  Only the identity request was sent.'
                          % e) from None
    finally:
        guarded.close()
    if found is None:
        verdict = 'no valid reply within %.1f s' % PROBE_WINDOW_S
    elif found.code in MODELS:
        verdict = '%s: this path would stream to it' % MODELS[found.code]
    elif is_goggles3(found):
        verdict = 'DJI Goggles 3: this path would hand it over to the Goggles 3 path'
    else:
        verdict = 'another model: this path would refuse it'
    say('Identity probe: reply %s' % ('"%s"' % found.text if found else 'none'))
    say('Identity probe: %s. Only the identity request was sent.' % verdict)
    return dict(identity=found.text if found else None, verdict=verdict)


CLOSE_EVENTS = {1: 'Ctrl+Break', 2: 'the window was closed', 5: 'Windows log-off', 6: 'Windows shutdown'}
CLOSE_WAIT_S = 3.0                                # Windows ends the process about 5 s after a close event
_KEEP = []                                        # installed ctypes callbacks stay referenced


def install_console_close(on_close, log_only=lambda text: None):
    """Windows: call on_close(event name) on window close, log-off, shutdown or Ctrl+Break (Ctrl+C is left to
    KeyboardInterrupt). Returns remove(). Elsewhere, or when it cannot be installed, a no-op remove."""
    if os.name != 'nt':
        return lambda: None
    try:
        import ctypes
        from ctypes import wintypes
        proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)

        def handler(event):
            if event not in CLOSE_EVENTS:
                return False
            on_close(CLOSE_EVENTS[event])
            return True
        cb = proto(handler)
        if not ctypes.windll.kernel32.SetConsoleCtrlHandler(cb, True):
            return lambda: None
        _KEEP.append(cb)
    except Exception as e:  # noqa: BLE001
        log_only('bridge path: console close handler not installed (%s)' % e)
        return lambda: None

    def remove():
        try:
            ctypes.windll.kernel32.SetConsoleCtrlHandler(cb, False)
        finally:
            if cb in _KEEP:
                _KEEP.remove(cb)
    return remove


def run_bridge(dev, argv, say, log_only, *, status=None, ffmpeg=None, log_dir=None, pnp=None,
               remember_device=None, transport=None, process_factory=None, dll=None, up=None, console_close=None,
               goggles2_consent=None, prewarm_run=None, hardware_check=None, identity_first=None):
    """Stream to one PnP-chosen device on the bridge path until Ctrl+C, --bridge-seconds or a fatal error.

    `dev` is a winpnp.dji_devices() entry already dispatched to 'bridge'. With `transport` (dll -> a fake inner
    device link) and `process_factory` the run is simulated and the PC prerequisites are not checked; the fake
    link still goes through GuardedTransport and the identity probe. With PROBE_FLAG only the probe runs
    (run_probe) and the engine is never built. Returns the Reporter summary (the probe result with PROBE_FLAG).
    `pnp` lists the DJI devices from PnP data (default winpnp.dji_devices; simulated: `dev` alone); the
    one-device rule is checked with it before every open (D5).
    Raises BridgeError (the window text) when the run cannot start or had to stop; IdentityRefused when the
    device did not name itself as Goggles 2 / Integra; DeviceRefused when more than one DJI device is on USB or
    the one there is not `dev`; ConsentRefused for a Goggles 2 without `goggles2_consent` (default: the
    GOGGLES2_CONSENT_FLAG in argv). The test switches ENC_ENV / F1_ENV / PREWARM_ENV are read here; a wrong value
    stops the run before anything is opened.
    1.6.7 F3: ask_model_first() sends the one identity request before the video card is looked at and before the
    encoder test (`identity_first`: default on, off in a simulated run).
    Stage C: before the engine is built (so before anything but that request reaches the goggles) choose_settings() warms the encoder
    with the session's exact command and falls back to 60 fps, then 60 fps at 16 Mbps, then the processor (lane 186:
    libx264; at once on a PC whose video cards have no encoder for this path); none passing raises
    BridgeError. `prewarm_run` is its subprocess.run (default PrewarmProcs(), whose kill() the console close handler
    calls: the handler is installed before the first test, review 28 D1; a simulated run without it skips the
    prewarm). Rows for the live A/B go to the jsonl and the run log: session_in_process and prewarm after 'starting',
    encoder_spawn at every encoder start, first_frames per session.
    B-082: a capture that ends by itself while the picture is on is started once more per run inside the same USB
    session (HeldEncoder). A session lost once the picture was on whose successor the goggles refuse (d6) is tried
    again after silent waits (SessionHeld). A new ffmpeg that ends before its first picture, after
    the picture was on in this run, uses the same one restart, in a new session. No picture then: mid_stream_end_text()."""
    opts = parse_options(argv)
    try:                                  # #41: checked again here, the monitor can change while the goggles are awaited
        opts['region'] = screen_region.from_argv(argv)
    except screen_region.RegionError as e:
        raise BridgeError('%s. Nothing was sent to the goggles.' % e) from None
    if opts['region'] is not None:
        say(screen_region.text(opts['region']))
        if opts['region'].monitors > 1:
            opts['capture'] = 'ddagrab'   # gfxcapture may take another monitor (screen_region.from_argv)
    consent = GOGGLES2_CONSENT_FLAG in argv if goggles2_consent is None else bool(goggles2_consent)
    mode, f1_set, prewarm = enc_mode(), f1_modes(), prewarm_on()
    if mode == 'new60' and opts['fps'] is None:
        opts['fps'] = 60
    up = up or load_upstream()
    simulated = transport is not None
    if pnp is None:
        if simulated:
            pnp = lambda: [dev]  # noqa: E731 - the simulated device alone
        else:
            import winpnp
            pnp = winpnp.dji_devices
    if not simulated:
        problem = driver_problem(dev, dll)
        if problem:
            raise BridgeError(problem)
        dll = dll or up.usb.find_dll()
    bus_name, port = dev.get('bus_name') or '', dev.get('port') or ''
    choice = goggles_choice(argv)          # lane 171-multi: several DJI devices on USB need it (check_one_device)
    # One-button law: BridgeOpener opens through DJI's 5.x driver when it is there (byte for byte) and
    # through WinUSB / our own libusb link when it is not. A simulated run keeps its fake `transport`.
    open_inner = transport or bridge_opener(up, dev, bus_name=bus_name, pnp=pnp)
    if opts['probe']:
        if check_pick(pnp, bus_name, port, choice, open_inner) is False:
            raise BridgeError('The DJI device "%s" is not on USB any more. Nothing was sent.' % bus_name)
        return run_probe(open_inner, dll or 'simulated.dll', say)
    # F3: which goggles these are, before this PC's video card is judged
    identity = None
    if not simulated if identity_first is None else identity_first:
        identity = ask_model_first(dev, pnp, open_inner, dll or 'simulated.dll', log_only, choice=choice)
    model = identity.code if identity is not None else None       # 1.7.0 I8: the refusals name the goggles
    if not simulated:
        if _paths.frozen() or not ffmpeg:  # frozen: the bundled ffmpeg.exe first (h264_nvenc + ddagrab), not the
            ffmpeg = find_ffmpeg(model, log_only) or ffmpeg   # caller's; a Goggles 2's GOGGLES_FFMPEG before both
        if not ffmpeg:
            raise BridgeError('FFmpeg not found. The installed program comes with its own FFmpeg; set SHRAMKO_FFMPEG '
                              'only to point at a different one (an NVENC or AMF build).')
        log_only(FFMPEG_USED_LOG % ffmpeg_full_path(ffmpeg))   # lane 181-g2: the FFmpeg this run starts, every model
    hardware_check = not simulated if hardware_check is None else hardware_check   # F4: simulated runs skip it
    dlls = encoder_dlls() if hardware_check else {}
    opts['upstream_capture'] = model in UPSTREAM_AS_IS_MODELS
    mode = model_mode(mode, model)                # lane 181-g2: Goggles 2 as goggles-bridge's own users run it
    if opts['upstream_capture']:
        log_only(UPSTREAM_AS_IS_LOG % mode)
    if hardware_check:
        log_only(VIDEO_CARDS_LOG % (video_cards_line() or 'not read'))
    hardware = True                       # lane 186: False = no graphics card encoder can load, libx264 at once
    if hardware_check and not any(dlls.values()) and opts['encoder'] not in (bridge_intel.WORD, X264):
        cards = video_cards()
        problem = card_problem(cards, dlls, model=model)
        if problem:
            log_only('bridge path: no nvEncodeAPI64.dll or amfrt64.dll; video cards %s' % (cards,))
            if opts['encoder']:           # the person's own choice is not replaced: no ffmpeg run is needed
                raise BridgeError('%s\n  %s' % (problem, X264_CHOSEN_TEXT % opts['encoder']))
            hardware = False
            log_only(X264_ONLY_LOG)
    settings = make_settings(up, opts, dll or 'simulated.dll', ffmpeg or 'ffmpeg.exe')
    check_settings(up, settings, mode)
    reporter = Reporter(say, log_only, status, remember_device)
    f1 = F1Switch(f1_set, getattr(getattr(up, 'usb', None), 'UsbTransportError', BridgeError), log_only,
                  reconnect=not opts['once'])
    stop = threading.Event()
    log_dir = Path(log_dir or Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'ShramkoGogglesLink' / 'logs')
    log_path = log_dir / time.strftime('bridge-%Y%m%d-%H%M%S.jsonl')
    k = 0
    while log_path.exists():
        k += 1
        log_path = log_dir / (time.strftime('bridge-%Y%m%d-%H%M%S') + '-%d.jsonl' % k)
    log_only('bridge path: encoder command %s (%s), F1 switch %s (%s), encoder prewarm %s (%s), Goggles 2 consent %s'
             % (mode, ENC_ENV, ','.join(sorted(f1_set)) or 'off', F1_ENV, 'on' if prewarm else 'off', PREWARM_ENV,
                'given' if consent else 'not given'))
    _PROCESS['runs'] += 1
    run_n = _PROCESS['runs']
    holder, ab = {}, dict(ready=None, frames=None)

    def jlog(event, **fields):            # the A/B rows: the engine's jsonl (once it runs) and the run log
        try:
            log = getattr(holder.get('engine'), 'log', None)
            reporter(log(event, **fields) if callable(log) else dict(event=event, **fields))
        except Exception:  # noqa: BLE001 - a log row never stops the stream
            pass

    def since_ready_ms():
        return None if ab['ready'] is None else round((time.perf_counter() - ab['ready']) * 1000, 1)

    def first_frames_row(partial):
        if ab['frames'] is not None:
            frames, ab['frames'] = ab['frames'], None
            jlog('first_frames', n=len(frames), partial=partial, frames=frames)   # [bytes, key, sent, ms since ready]

    def on_frame(frame_bytes, key, sent):
        if ab['frames'] is not None:
            ab['frames'].append([frame_bytes, int(bool(key)), int(bool(sent)), since_ready_ms()])
            if len(ab['frames']) >= FIRST_FRAMES_N:
                first_frames_row(False)

    def on_engine_event(row):
        event = row.get('event')
        if event == 'starting' and (is_x264(settings) or is_intel(settings)):     # the engine names the encoder of its own command
            row = dict(row, encoder=encoder_word(settings))
        if event == 'streaming':          # B-082: the picture was on in this run / from the ffmpeg that runs now
            holder['streamed'] = holder['encoder_on'] = True
            restart['recovering'] = False
            held.accepted()
        if event == 'ready':
            first_frames_row(True)
            ab['ready'], ab['frames'] = time.perf_counter(), []
        reporter(row)
        f1.on_event(row)
        if event == 'starting':
            jlog('session_in_process', n=run_n, process_s=round(time.monotonic() - _PROCESS['t0'], 1))
            jlog('prewarm', **prewarm_row)
        elif event in ('session_ended', 'error', 'stopped'):
            first_frames_row(True)
            ab['ready'] = None
    popen = process_factory or subprocess.Popen
    # B-082: one automatic capture restart per run; picture not back yet; the capture that ended had its picture on
    restart = dict(done=False, recovering=False, was_on=False)

    def hold_capture(let_go, log_file):
        """ffmpeg's output ended (engine's reader thread), by itself after the picture was on in this run, never after
        a Stop or a window close, once per run. True: HeldEncoder waits and the engine starts the capture again. An
        ffmpeg without a first picture of its own raises the engine's retried USB error: a new session, once."""
        left = opts['seconds'] - (time.monotonic() - engine_t0) if opts['seconds'] else None
        if (restart['done'] or not holder.get('streamed') or (left is not None and left < RESTART_MIN_LEFT_S)
                or let_go.wait(CAPTURE_END_GRACE_S) or stop.is_set() or closed):
            return False
        was_on = bool(holder.get('encoder_on'))
        if not was_on and opts['once']:
            return False                  # --once: the engine ends the run at a retried error
        restart.update(done=True, recovering=True, was_on=was_on)
        message = CAPTURE_ENDED + str(log_file)
        log_only((CAPTURE_RESTART_LOG if was_on else CAPTURE_AGAIN_LOG) % message)
        log_encoder_tail(message, log_only, holder.get('log_start', 0))
        if not was_on:
            raise f1.retry_error(CAPTURE_AGAIN_TEXT)      # the Reporter says it
        reporter.capture_ended = True
        say(CAPTURE_RESTART_TEXT)
        return True
    native = None                         # lead 38: integra_native.start() below; None without its FLAG

    def start_encoder(cmd, *a, **kw):     # the engine starts every ffmpeg through this: the edited command runs
        cmd = bridge_command(cmd, settings, mode, bool(native and native.ok))
        if not simulated:                 # B-142: which FFmpeg and which matrix, for the person's report
            log_only('bridge path: %s' % ffmpeg_copy.log_line(cmd))
        import capture_pace               # lane 187: only a chain that try_even_capture tried is paced
        cmd, pace = capture_pace.session_command(cmd, probe=False)
        if pace:
            kw['stdin'] = subprocess.PIPE
        holder['encoder_on'], holder['log_start'] = False, log_end(kw.get('stderr'))
        spawn, t0 = next_spawn(), time.perf_counter()
        try:
            proc = popen(cmd, *a, **kw)
            if pace:
                capture_pace.kill_on_exit(proc)                   # lane 187 blocker 1: a hard exit takes this ffmpeg with it
                capture_pace.Pacer(proc.stdin, capture_pace.panel_safe(pace)).start()   # ends with this ffmpeg; blocker 2 cap
            if getattr(proc, 'stdout', None) is None:
                return proc
            log_file = getattr(kw.get('stderr'), 'name', '')     # the engine's encoder log
            return HeldEncoder(proc, lambda let_go: hold_capture(let_go, log_file))
        finally:
            jlog('encoder_spawn', popen_ms=round((time.perf_counter() - t0) * 1000, 1), spawn_in_process=spawn,
                 ffmpeg=cmd[0], ffmpeg_age_s=file_age_s(cmd[0]), since_ready_ms=since_ready_ms())
    factory = transport_factory(up, bus_name, port, lambda event, **fields: reporter(dict(event=event, **fields)),
                                pnp=pnp, open_inner=open_inner, goggles2_consent=consent, on_frame=on_frame,
                                choice=choice)

    held = SessionHeld(lambda: holder.get('streamed'), f1.retry_error, log_only, row=jlog)

    def engine_factory(dll):
        held.check()                      # B-082: a refused session waits here before anything is opened
        try:
            return f1.transport(held.transport(factory(dll)))
        except Refused:
            stop.set()                    # also if the engine caught it: its loop ends, nothing more is opened
            raise
    kw = dict(on_event=on_engine_event, stop_event=stop, duration=opts['seconds'], reconnect=not opts['once'],
              transport_factory=engine_factory, process_factory=start_encoder)
    ended = threading.Event()
    closed = []
    runner = prewarm_run or PrewarmProcs()

    def on_close(event):                  # m4: the engine stops (and ends its ffmpeg) before Windows ends us
        log_only('bridge path: %s: stopping the engine' % event)
        closed.append(event)
        stop.set()
        getattr(runner, 'kill', lambda: None)()   # D1: an encoder test still running ends through its handle
        ended.wait(CLOSE_WAIT_S)
    if console_close is None:
        console_close = (lambda on_close: (lambda: None)) if simulated else install_console_close
    remove_close = console_close(on_close)   # review 28 D1: before the first ffmpeg of the run (the encoder test)
    try:
        # lead 38 (experimental, off by default): the monitor switch comes before the encoder test, which then
        # tests the exact no-resize command; without the FLAG nothing runs here and the run is the one before
        native = integra_native.start(argv, dev, identity, settings, log_only)
        if native is not None:
            log_only('bridge path: %s' % native.text())
            if native.ok:
                check_settings(up, settings, mode, True)
        if prewarm and (prewarm_run is not None or not simulated):   # before the engine, after the identity request
            try:
                settings, prewarm_row = choose_settings(up, opts, dll or 'simulated.dll', ffmpeg or 'ffmpeg.exe',
                                                        mode, say, log_only, log_path, runner, stopped=stop.is_set,
                                                        other_encoder=(lambda enc: second_encoder(enc, video_cards(),
                                                                                                  dlls))
                                                        if hardware_check else None, hardware=hardware,
                                                        advice=(lambda tries: x264_advice(tries, video_cards(), dlls))
                                                        if hardware_check else None,
                                                        no_card=(lambda: absent_encoders(video_cards()))
                                                        if hardware_check else None,
                                                        intel=(lambda s: intel_instead(
                                                            up, opts, dll or 'simulated.dll', ffmpeg or 'ffmpeg.exe', s,
                                                            video_cards(), mode, runner, log_only, log_path, stop.is_set))
                                                        if hardware_check and not intel_fell_back(log_dir) else None,
                                                        **({'native': True} if native and native.ok else {}))
                reporter.spare_capture = settings.capture == SPARE_CAPTURE and not opts.get('capture')
                if prewarm_run is None and not stop.is_set():
                    try_even_capture(up, settings, mode, bool(native and native.ok), runner, log_only)
            except BridgeError as e:      # F4: the encoder test failed on a PC with no NVIDIA or AMD card
                cards = (video_cards() if hardware_check and str(e) != PREWARM_STOPPED_TEXT
                         and opts['encoder'] != bridge_intel.WORD else None)
                x264 = getattr(e, 'x264', '')      # lane 186: the card, then why the processor failed too
                problem = None if cards is None else card_problem(cards, dlls, tried=True, sent=bool(x264), model=model)
                if problem:
                    log_only('bridge path: encoder test failed, video cards %s: %s' % (cards, e))
                    why = x264 or (X264_CHOSEN_TEXT % opts['encoder'] if opts['encoder'] else '')
                    raise BridgeError('%s\n  %s' % (problem, why) if why else problem) from None
                raise
        else:
            prewarm_row = dict(result='off' if not prewarm else 'skipped (simulated run)')
            if not prewarm:
                log_only('bridge path: %s=off (test switch): no encoder test before the goggles' % PREWARM_ENV)
            if not hardware:
                settings = x264_candidates(up, opts, dll or 'simulated.dll', ffmpeg or 'ffmpeg.exe')[0]
                check_settings(up, settings, mode)
                say(X264_TEXT % x264_stream(settings))
        if native is not None and native.ok and not native_applies(up, settings, mode):
            # review 38 M2: the encoder test settled on settings without the no-resize graph (the spare capture,
            # the other encoder): the run log's last line of the flag says so (the harness judges B by it)
            native.not_used('the session runs %s + %s%s, not ddagrab + NVENC' % (
                settings.capture, encoder_name(settings), ' in mode 160' if mode == '160' else ''))
            log_only('bridge path: %s' % native.text())
        say('%s: %s at %d fps, %d Mbps, %s + %s. %s'
            % (device_profiles.lookup(dev.get('code')).name if dev.get('code') else
               'Goggles 2 / Integra (by USB layout)', 'picture' if not opts['seconds'] else
               '%d s picture' % opts['seconds'], *stream_rate(settings), settings.capture,
               encoder_word(settings), 'Reads the identity first; only ZV900 / ZV901 get the picture.'))
        log_only('bridge path: device %s (%s) port %s; goggles-bridge %s at %s; encoder %s, settings %s; log %s'
                 % (dev.get('bus_name'), dev.get('instance_id'), dev.get('port'), upstream_commit(up.root), up.root,
                    encoder_word(settings), settings_words(settings), log_path))
        engine = holder['engine'] = up.engine.BridgeEngine(settings, log_path, **kw)
    except BaseException:                 # the encoder test failed or was stopped: the handler goes with the run
        stop.set()
        ended.set()
        remove_close()
        if native is not None:
            native.end()
        raise

    def reminders():
        while not stop.is_set():
            reporter.remind()
            stop.wait(1.0)
    threading.Thread(target=reminders, daemon=True).start()
    stopped = False                       # the person pressed Ctrl+C / Stop
    engine_t0 = time.monotonic()          # B-082: what is left of --bridge-seconds (hold_capture)
    try:
        engine.run()
        if opts['seconds'] and not closed and not factory.state['refused']:
            say(SECONDS_STOP_TEXT % opts['seconds'])   # the run ended by --bridge-seconds: say so, as Ctrl+C does
    except KeyboardInterrupt:
        stop.set()
        stopped = True
        say(STOP_TEXT)
    except Goggles3Answered as e:
        if closed:                        # the window is being closed: refused, never the start of another path
            raise IdentityRefused(str(e)) from None
        raise
    except Refused:
        raise
    except FrameTooLarge as e:
        if is_intel(settings):            # lane 187-small (finding 1): the next Start uses the processor, not Intel again
            note_intel_fell_back(log_dir)
        raise BridgeError(str(e)) from None
    except up.session.SessionError as e:
        if is_intel(settings) and not (stop.is_set() or closed):   # lane 187-small (finding 1): fall back to the processor
            note_intel_fell_back(log_dir)
        if restart['recovering'] and not (stop.is_set() or closed):   # B-082: the engine's words stay in the log
            raise BridgeError(mid_stream_end_text(getattr(settings, 'capture', None), True,
                                                  restart['was_on'])) from None
        if held.gave_up and not (stop.is_set() or closed):
            raise BridgeError(SESSION_HELD_END_TEXT) from None
        raise BridgeError('%s\n  Nothing else was sent to them.' % e) from None
    except RuntimeError as e:
        if 'exceed the size limit' in str(e):
            if is_x264(settings):         # review L2: its buffer is the same at every bitrate
                raise BridgeError(X264_SIZE_TEXT % e) from None
            if is_intel(settings):
                note_intel_fell_back(log_dir)   # lane 187-small (finding 1): the next Start uses the processor
                raise BridgeError(X264_SIZE_TEXT.replace("The processor's", "The Intel encoder's") % e) from None
            raise BridgeError('%s (--bridge-bitrate-mbps=16).' % e) from None
        cards = video_cards() if (hardware_check and str(e).startswith(CAPTURE_ENDED)
                                  and not is_x264(settings) and not is_intel(settings)) else None     # lane 186: the card was not the encoder
        problem = None if cards is None else card_problem(cards, dlls, tried=True, sent=True, model=model)
        if problem:                       # F4: no test encode ran (switch off)
            log_only('bridge path: %s; video cards %s' % (e, cards))
            raise BridgeError(problem) from None
        log_encoder_tail(str(e), log_only, holder.get('log_start', 0))    # B-082: the report carries it (sanitised there)
        ran = not (stop.is_set() or closed)   # review L3: a Stop or a window close ends as a stop, no capture advice
        if is_intel(settings) and ran:        # lane 187-small (finding 1): the next Start uses the processor, not Intel
            note_intel_fell_back(log_dir)
        hint = capture_ended_hint(str(e), getattr(settings, 'capture', None),
                                  mid_stream=ran and bool(holder.get('streamed')), restarted=ran and restart['done'],
                                  was_on=restart['was_on'] if restart['recovering'] else holder.get('encoder_on'),
                                  start=holder.get('log_start', 0))
        raise BridgeError('%s\n  %s' % (e, hint) if hint else str(e)) from None
    finally:
        stop.set()
        ended.set()
        remove_close()
        if native is not None:
            native.end()                  # the monitor's mode back before the run returns (also at exit, console)
    if factory.state['refused']:          # the engine swallowed the refusal: the run still ends with it
        kind = factory.state['refused_as']
        if kind is Goggles3Answered and (stopped or closed):   # F3: a stop is a stop, no hand-over after it
            kind = IdentityRefused
        raise kind(factory.state['refused'])
    return reporter.summary
