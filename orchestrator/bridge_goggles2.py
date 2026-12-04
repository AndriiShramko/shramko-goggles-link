"""Experimental: PC or Mac screen into DJI Goggles 2 / Goggles Integra (stock firmware, Virtual Flight mode).

Standalone runner, separate from the Goggles 3 launcher (shramko_goggles_link.py is not changed):

    python orchestrator/bridge_goggles2.py              # stream the main display until Ctrl+C
    python orchestrator/bridge_goggles2.py --selfcheck  # what is on USB and which encoder works; sends nothing
    python orchestrator/bridge_goggles2.py --help

On the goggles: More > DJI Virtual Flight. Nothing is installed on the goggles, service mode (ADB)
is never turned on, nothing is written to them; the goggles take H.264 over their vendor USB
interface (MI_04, 2ca3:0020) in their own Virtual Flight mode.

The protocol, session and encoder settings are goggles-bridge (Ammaar-Alam, GPL-3.0), used as a
dependency at the commit pinned in THIRD_PARTY.md, not copied. This module adds:

  - one DJI 2ca3:0020 device on USB at a time (Goggles 3 uses the same VID:PID: never a guess);
  - goggles-bridge's session refuses any identity that is not ZV900 / ZV901 before the
    simulator-mode command, so a Goggles 3 gets heartbeat + identity request and nothing else;
  - a 56 000-byte frame guard on every OS (goggles-bridge applies it to Windows captures only;
    keyframes of about 65 KB left Goggles 2 black until a power cycle);
  - the pinned goggles-bridge commit is checked before anything is sent;
  - plain-language messages and a log file.

No head tracking on this path: Virtual Flight sends no head pose to the PC.
Seen live: Goggles 2 firmware 01.11 on an Intel MacBook Pro, macOS 26.5.2 (docs/research/goggles2/).

Adapted from devilcg/shramko-goggles-link (branch goggles2-virtual-flight).
Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import argparse
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM_DIR = ROOT / '_upstream' / 'goggles-bridge'
PINNED_COMMIT = 'b307f4d08f3c361a5b823094d487328dd7d08738'
FETCH_HINT = ('goggles-bridge is missing. From the repository root run:\n'
              '  macOS / Linux: bash scripts/fetch_goggles_bridge.sh\n'
              '  Windows:       powershell -ExecutionPolicy Bypass -File scripts\\fetch_upstreams.ps1')

VENDOR_ID, PRODUCT_ID = 0x2CA3, 0x0020
MODELS = {'ZV900': 'DJI Goggles 2', 'ZV901': 'DJI Goggles Integra'}
VIRTUAL_FLIGHT = 'More > DJI Virtual Flight'
MAX_FRAME_BYTES = 56_000            # same limit as goggles-bridge engine.MAX_FRAME_BYTES
OVERSIZE_LIMIT = 3                  # oversize frames within OVERSIZE_WINDOW_S before we stop
OVERSIZE_WINDOW_S = 10.0
VIDEO_CMD = (0x0B, 0x53)
VIDEO_HEADER_SIZE = 32

MAC = sys.platform == 'darwin'
MAC_CAPTURES = ('screencapturekit', 'avfoundation')
ENCODER_ALIASES = {'h264_nvenc': 'nvenc', 'nvenc': 'nvenc', 'h264_amf': 'amf', 'amf': 'amf'}


class BridgeMissing(RuntimeError):
    """goggles-bridge is not available, or not at the pinned commit."""


class NoPipeline(RuntimeError):
    """No capture + encoder combination works on this computer."""


class Refused(RuntimeError):
    """A USB situation this path does not act on (several DJI devices, ...). Nothing was sent."""


# ---------------------------------------------------------------------------------------------
# goggles-bridge
# ---------------------------------------------------------------------------------------------

def upstream_commit(root=UPSTREAM_DIR):
    """Commit of the goggles-bridge checkout, or None when it is not a git checkout."""
    try:
        out = subprocess.run(['git', '-C', str(root), 'rev-parse', 'HEAD'], capture_output=True,
                             text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def load(root=UPSTREAM_DIR, check_pin=True):
    """Import goggles-bridge from _upstream/goggles-bridge (pinned) or an installed copy."""
    if (root / 'goggles_bridge').is_dir():
        if check_pin:
            got = upstream_commit(root)
            if got is not None and got != PINNED_COMMIT:
                raise BridgeMissing('_upstream/goggles-bridge is at %s, this path is checked with %s.\n%s'
                                    % (got[:7], PINNED_COMMIT[:7], FETCH_HINT))
        if str(root) not in sys.path:
            sys.path.append(str(root))      # appended: never shadows pyusb or the standard library
    try:
        from goggles_bridge import control, engine, session, usb_transport
    except ImportError as e:
        raise BridgeMissing('%s\n  (%s)' % (FETCH_HINT, e)) from None
    return control, engine, session, usb_transport


def model_for(identity):
    """'DJI Goggles 2' / 'DJI Goggles Integra' for an identity such as 'E3T ZV900 AC', else None."""
    up = (identity or '').upper()
    return next((name for code, name in MODELS.items() if up.startswith('E3T ' + code)), None)


# ---------------------------------------------------------------------------------------------
# USB: one device, frame guard
# ---------------------------------------------------------------------------------------------

def prepare_usb_backend():
    """Load libusb-1.0 on macOS / Linux: system copy first, else the libusb-package wheel.

    pyusb keeps the first libusb it loads, so goggles-bridge's ControlUsb uses the same one later.
    Windows keeps goggles-bridge's own verified DJI driver backend (returns None).
    """
    if sys.platform == 'win32':
        return None
    import usb.backend.libusb1 as libusb1
    backend = libusb1.get_backend()
    if backend is None:
        try:
            import libusb_package
        except ImportError:
            libusb_package = None
        if libusb_package is not None:
            backend = libusb1.get_backend(find_library=libusb_package.find_library)
    if backend is None:
        raise Refused('libusb is missing. Install it with one of:\n'
                      '  python -m pip install libusb-package\n'
                      '  brew install libusb')
    return backend


def dji_devices(finder=None, backend=None):
    """DJI 2ca3:0020 devices on USB (pyusb objects). Reads descriptors only; nothing is sent."""
    if finder is None:
        import usb.core
        finder = usb.core.find
    kw = dict(find_all=True, idVendor=VENDOR_ID, idProduct=PRODUCT_ID)
    if backend is not None:
        kw['backend'] = backend
    return list(finder(**kw) or [])


def check_one_device(devices):
    """Refuse unless exactly one DJI 2ca3:0020 device is on USB (Goggles 3 shares that VID:PID)."""
    if len(devices) > 1:
        raise Refused('%d DJI devices with USB id 2ca3:0020 are connected. DJI Goggles 3 uses the same id,\n'
                      '  so this path does not guess which one is the Goggles 2 / Integra.\n'
                      '  Unplug the other DJI device and start again. Nothing was sent.' % len(devices))


def video_frame(data, control):
    """The H.264 access unit in one write when it carries only video packets (0b/53), else None."""
    packets = control.V1Stream().feed(data)
    if not packets or any(p.command != VIDEO_CMD for p in packets):
        return None
    return b''.join(p.payload[VIDEO_HEADER_SIZE:] for p in packets)


def video_frame_bytes(data, control):
    """H.264 bytes in one write when it carries only video packets (0b/53), else None."""
    frame = video_frame(data, control)
    return None if frame is None else len(frame)


class GuardedTransport:
    """goggles-bridge transport with a frame-size guard on every OS.

    goggles-bridge writes each encoded frame as one write. A frame over the limit is not sent, and
    the frames after it are dropped until a keyframe that fits (later frames reference the dropped
    one). The session is kept: live, a reconnect made Goggles 2 reject simulator mode (0b/1a: d6).
    OVERSIZE_LIMIT such frames within OVERSIZE_WINDOW_S stop the run with a plain message.
    """
    history = []                    # times of refused frames, shared across reconnects

    def __init__(self, inner, control, usb_transport, clock=time.monotonic, on_oversize=None,
                 limit=MAX_FRAME_BYTES):
        self.inner = inner
        self.limit = limit
        self.resync = False
        self.control = control
        self.errors = usb_transport
        self.clock = clock
        self.on_oversize = on_oversize or (lambda n: None)

    def read(self, *a, **k):
        return self.inner.read(*a, **k)

    def write(self, data):
        frame = video_frame(data, self.control) if self.limit else None
        if frame is not None:
            if len(frame) > self.limit:
                now = self.clock()
                GuardedTransport.history = [t for t in GuardedTransport.history if now - t < OVERSIZE_WINDOW_S]
                GuardedTransport.history.append(now)
                self.on_oversize(len(frame))
                if len(GuardedTransport.history) >= OVERSIZE_LIMIT:
                    raise RuntimeError('Encoded frames repeatedly exceed %d bytes. Start again with a lower '
                                       '--bitrate, or with --no-frame-guard.' % self.limit)
                self.resync = True
                return None
            if self.resync:
                from goggles_bridge.annexb import is_idr
                if not is_idr(frame):
                    return None
                self.resync = False
        return self.inner.write(data)

    def close(self):
        return self.inner.close()

    def __enter__(self):
        self.inner.__enter__()
        return self

    def __exit__(self, *exc):
        return self.inner.__exit__(*exc)


# ---------------------------------------------------------------------------------------------
# Encoder
# ---------------------------------------------------------------------------------------------

def find_ffmpeg(given=None):
    """--ffmpeg, then SHRAMKO_FFMPEG, then PATH, then the imageio-ffmpeg wheel (macOS without Homebrew)."""
    for cand in (given, os.environ.get('SHRAMKO_FFMPEG')):
        if cand:
            if Path(cand).is_file():
                return str(Path(cand))
            raise NoPipeline('ffmpeg not found at %s' % cand)
    found = shutil.which('ffmpeg')
    if found:
        return found
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001 - not installed: the caller says what to install
        return None


# macOS + 56 KB cap: VideoToolbox keyframes measured 105-333 KB on an Intel Mac at any bitrate (and its CBR
# mode is refused there), so every keyframe would be dropped. libx264 with its buffer capped at 56 000 bytes
# bounds every frame, keyframes included, like goggles-bridge caps NVENC on Windows (MAX_VBV_BITS).
# Measured on an i7-1068NG7 (scripts/mac_frame_sizes.py, scrolling text 1080p60): ultrafast 8 Mbps 9.9x real
# time, superfast 6.1x, largest frame 52.6 KB, none over 56 KB. Live (Goggles 2 fw 01.11, 100 fps): ultrafast
# 8 Mbps sent 100 fps, largest frame 54 KB, but moving windows left trails. Scrolling text at 100 fps, SSIM
# against the source: ultrafast 8 Mbps 0.797, ultrafast 16 Mbps 0.831, superfast 20 Mbps 0.889 (veryfast is
# too slow for 100 fps). Default: superfast, 20 Mbps (25 KB a frame on average at 100 fps).
MAC_X264_BITRATE = 20
X264_PRESETS = ('ultrafast', 'superfast', 'veryfast')
MAC_X264 = {'preset': 'superfast'}


def mac_x264_command(engine, settings, frames=0):
    """goggles-bridge's AVFoundation capture, encoded by libx264 with a 56 KB buffer (CPU scaling)."""
    wide = 'gte(iw/ih,16/9)'
    W, H = engine.WIDTH, engine.HEIGHT
    bitrate = settings.bitrate_mbps * 1_000_000
    period = settings.fps * settings.keyframe_seconds
    command = [str(Path(settings.ffmpeg)), '-hide_banner', '-nostdin', '-loglevel', 'info',
               '-f', 'avfoundation', '-capture_cursor', str(int(settings.show_cursor)),
               '-framerate', str(settings.capture_fps), '-pixel_format', 'nv12',
               '-i', 'Capture screen %d:none' % settings.display_index, '-r', str(settings.fps), '-fps_mode', 'cfr',
               '-vf', "scale=w='if(%s,%d,-2)':h='if(%s,-2,%d)':flags=fast_bilinear,"
                      'pad=%d:%d:(ow-iw)/2:(oh-ih)/2,format=nv12' % (wide, W, wide, H, W, H),
               '-an', '-c:v', 'libx264', '-preset', MAC_X264['preset'], '-tune', 'zerolatency',
               '-profile:v', 'baseline' if settings.h264_profile == 'baseline' else 'high',
               '-b:v', str(bitrate), '-maxrate', str(bitrate), '-bufsize', str(MAX_FRAME_BYTES * 8),
               '-bf', '0', '-g', str(period), '-level:v', '4.2' if settings.fps == 60 else '5.1',
               '-x264-params', 'ref=1', '-flush_packets', '1',
               # an AUD at the start of every picture, as goggles-bridge does for VideoToolbox (its readers need it)
               '-bsf:v', 'h264_metadata=aud=insert']
    if settings.low_latency:
        command += ['-thread_queue_size', '1']
    if frames:
        return command + ['-frames:v', str(frames), '-f', 'null', '-']
    return command + ['-f', 'avi' if settings.low_latency else 'h264', 'pipe:1']


def use_mac_x264(engine, preset=None):
    """Make goggles-bridge's engine (its test encode and its stream) use mac_x264_command for AVFoundation."""
    if preset:
        if preset not in X264_PRESETS:
            raise NoPipeline('--x264-preset is one of %s' % ', '.join(X264_PRESETS))
        MAC_X264['preset'] = preset
    original = getattr(engine, '_original_encoder_command', engine.encoder_command)
    engine._original_encoder_command = original

    def command(settings, frames=0):
        if settings.capture == 'avfoundation':
            return mac_x264_command(engine, settings, frames)
        return original(settings, frames)
    engine.encoder_command = command


def _settings(engine, **kw):
    return engine.BridgeSettings(dll=Path(''), **kw)


def _pick_mac(engine, ffmpeg, want_capture, fps, bitrate, log, frame_guard=True, x264_preset=None):
    """macOS. With the 56 KB frame guard (default): AVFoundation + libx264 (every frame under 56 KB).
    Without it: the ScreenCaptureKit helper first (VideoToolbox, lower delay), then AVFoundation + VideoToolbox."""
    from goggles_bridge import mac_capture
    if want_capture and want_capture not in MAC_CAPTURES:
        raise NoPipeline('On macOS the capture is screencapturekit or avfoundation, not "%s"' % want_capture)
    if frame_guard:
        if want_capture == 'screencapturekit':
            raise NoPipeline('screencapturekit encodes with VideoToolbox, whose keyframes are 105-333 KB: with the '
                             '56 KB frame guard the goggles would get no picture.\n  Leave out --capture (AVFoundation '
                             '+ libx264), or add --no-frame-guard.')
        if not ffmpeg:
            raise NoPipeline('ffmpeg is needed on macOS (libx264 keeps every frame under 56 KB). Install it:\n'
                             '  python3 -m pip install imageio-ffmpeg     (no Homebrew needed)\n'
                             '  or: brew install ffmpeg')
        use_mac_x264(engine, x264_preset)
        try:
            settings = _settings(engine, ffmpeg=Path(ffmpeg), fps=fps, capture='avfoundation',
                                 bitrate_mbps=bitrate or MAC_X264_BITRATE)
        except ValueError as e:
            raise NoPipeline('avfoundation + libx264: %s' % e) from None
        problem = engine.check_encoder(settings)
        log('test encode libx264 %s + avfoundation: %s' % (MAC_X264['preset'], problem or 'OK'))
        if problem is None:
            return settings
        raise NoPipeline('The screen could not be captured and encoded with libx264.\n  %s\n  Allow screen recording '
                         'for this terminal in System Settings > Privacy & Security > Screen Recording, then start '
                         'again.' % problem.splitlines()[0])
    captures = [want_capture] if want_capture else (
        list(MAC_CAPTURES) if mac_capture.supported() else ['avfoundation'])
    problems = []
    for cap in captures:
        if cap == 'screencapturekit':
            try:
                if not mac_capture.helper_path().is_file():
                    log('building the ScreenCaptureKit helper (xcrun swiftc)...')
                mac_capture.build()
            except Exception as e:  # noqa: BLE001 - no Xcode tools: fall back to AVFoundation
                problems.append('screencapturekit: %s (install the tools with: xcode-select --install)'
                                % str(e).splitlines()[0])
                continue
        elif not ffmpeg:
            problems.append('avfoundation: ffmpeg not found (brew install ffmpeg, or --ffmpeg <path>)')
            continue
        try:
            settings = _settings(engine, ffmpeg=Path(ffmpeg or 'ffmpeg'), fps=fps, capture=cap,
                                 bitrate_mbps=bitrate)
        except ValueError as e:
            problems.append('%s: %s' % (cap, e))
            continue
        problem = engine.check_encoder(settings)
        log('test encode VideoToolbox + %s: %s' % (cap, problem or 'OK'))
        if problem is None:
            return settings
        problems.append('%s: %s' % (cap, problem.splitlines()[0]))
    raise NoPipeline('The screen could not be captured and encoded.\n  ' + '\n  '.join(problems)
                     + '\n  Allow screen recording for this terminal in System Settings > Privacy & Security'
                       ' > Screen Recording, then start again.')


def pick_pipeline(ffmpeg, want_encoder=None, want_capture=None, fps=100, bitrate=None, log=lambda s: None,
                  frame_guard=True, x264_preset=None):
    """BridgeSettings for the first capture + encoder that encodes a test frame."""
    _c, engine, _s, _u = load()
    if MAC:
        return _pick_mac(engine, ffmpeg, want_capture, fps, bitrate, log, frame_guard, x264_preset)
    if not ffmpeg:
        raise NoPipeline('ffmpeg not found. Install it (winget install Gyan.FFmpeg) or pass --ffmpeg <path>.')
    if want_encoder:
        encoders = [ENCODER_ALIASES.get(want_encoder.lower())]
        if encoders == [None]:
            raise NoPipeline('Goggles 2 / Integra need an NVIDIA (nvenc) or AMD (amf) encoder; "%s" is '
                             'not one of them' % want_encoder)
    else:
        first = engine.default_windows_encoder()
        encoders = [first] + [e for e in ('nvenc', 'amf') if e != first]
    problems = []
    for enc in encoders:
        captures = [want_capture] if want_capture else (['ddagrab', 'gfxcapture'] if enc == 'amf'
                                                         else ['gfxcapture', 'ddagrab'])
        for cap in captures:
            try:
                settings = _settings(engine, ffmpeg=Path(ffmpeg), fps=fps, encoder=enc, capture=cap,
                                     bitrate_mbps=bitrate)
            except ValueError as e:
                problems.append('%s + %s: %s' % (enc, cap, e))
                continue
            problem = engine.check_encoder(settings)
            log('test encode %s + %s: %s' % (enc, cap, problem or 'OK'))
            if problem is None:
                return settings
            problems.append('%s + %s: %s' % (enc, cap, problem.splitlines()[0]))
    raise NoPipeline('No encoder for DJI Goggles 2 / Integra works on this PC.\n  ' + '\n  '.join(problems)
                     + '\n  These goggles need an NVIDIA or AMD graphics card with a current driver.')


# ---------------------------------------------------------------------------------------------
# Stream
# ---------------------------------------------------------------------------------------------

def run(settings, log_dir, say, status, log_only, seconds=0, transport_factory=None, process_factory=None,
        stop=None, frame_guard=True):
    """Stream the display to Goggles 2 / Integra until Ctrl+C (or `seconds`). Reconnects by itself."""
    control, engine, session_mod, usb_transport = load()
    if settings.capture == 'avfoundation' and engine.encoder_command is not getattr(
            engine, '_original_encoder_command', engine.encoder_command):
        vendor = 'libx264 %s (CPU, every frame under 56 KB)' % MAC_X264['preset']
    elif settings.capture in MAC_CAPTURES:
        vendor = 'Apple VideoToolbox'
    else:
        vendor = {'nvenc': 'NVIDIA', 'amf': 'AMD'}[settings.encoder]
    say('Encoder: %s, screen capture: %s, %d fps, %d Mbps.'
        % (vendor, settings.capture, settings.fps, settings.bitrate_mbps))
    log_path = Path(log_dir) / time.strftime('goggles2-%Y%m%d-%H%M%S.jsonl')
    state = {'said': None, 'stats': 0}
    GuardedTransport.history = []

    def tell_once(key, text):
        if state['said'] != key:
            state['said'] = key
            say(text)

    def on_event(row):
        ev = row['event']
        if ev == 'waiting':
            msg = row['message']
            log_only('bridge waiting: %s' % msg)
            if msg == session_mod.SIMULATOR_SILENT:
                tell_once('vf', '\nThe goggles answer, but Virtual Flight is not open.\n'
                                '  On the goggles open: %s. This window continues by itself.' % VIRTUAL_FLIGHT)
            elif 'Waiting for' in msg or 'service mode' in msg:
                tell_once('usb', 'Waiting for DJI Goggles 2 / Integra on USB...')
            elif 'full-speed' in msg:
                tell_once('slow', 'The USB link is too slow (12 Mbps). Use another port (not a hub) or '
                                  'another cable.')
            else:
                tell_once(msg, 'Waiting: %s' % msg)
        elif ev == 'ready':
            log_only('bridge ready: %s (%s)' % (row['model'], row['identity']))
            tell_once('ready', '%s is in Virtual Flight mode (%s). Starting the picture...'
                      % (row['model'], row['identity']))
        elif ev == 'streaming':
            state['said'] = 'streaming'
            say()
            say('READY: the goggles are receiving your screen (%dx%d, %d fps).'
                % (engine.WIDTH, engine.HEIGHT, settings.fps))
            say('Leave this window open; press Ctrl+C to stop. No head tracking on Goggles 2 / Integra.')
            say()
        elif ev == 'stats':
            state['stats'] += 1
            line = ('Sent %.1f fps | queue p95 %.1f ms | send p95 %.1f ms | largest frame %d KB'
                    % (row['fps'], row['queue_ms_p95'], row['send_ms_p95'], row['frame_bytes_max'] // 1000))
            status(line)
            if state['stats'] % 10 == 1:
                log_only(line)
        else:
            log_only('bridge %s: %s' % (ev, {k: v for k, v in row.items() if k != 'event'}))

    def oversize(n):
        say('A frame of %d KB was not sent (limit %d KB); the picture goes on from the next keyframe.'
            % (n // 1000, MAX_FRAME_BYTES // 1000))

    def make_transport(dll):
        inner = (transport_factory or (lambda d: usb_transport.ControlUsb(
            d, write_size=settings.usb_write_size)))(dll)
        return GuardedTransport(inner, control, usb_transport, on_oversize=oversize,
                                limit=MAX_FRAME_BYTES if frame_guard else None)

    stop = stop or threading.Event()
    kwargs = dict(on_event=on_event, stop_event=stop, reconnect=True, duration=seconds,
                  transport_factory=make_transport)
    if process_factory is not None:
        kwargs['process_factory'] = process_factory
    eng = engine.BridgeEngine(settings, log_path, **kwargs)
    previous = None
    if threading.current_thread() is threading.main_thread():
        previous = signal.signal(signal.SIGINT, lambda *_: stop.set())
    say('If the goggles show their normal view, open %s on them.' % VIRTUAL_FLIGHT)
    try:
        eng.run()
    finally:
        if previous is not None:
            signal.signal(signal.SIGINT, previous)
    if stop.is_set():
        say('\nStopped.')


# ---------------------------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------------------------

def log_folder():
    if MAC:
        base = Path.home() / 'Library' / 'Logs' / 'ShramkoGogglesLink'
    elif sys.platform == 'win32':
        base = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'ShramkoGogglesLink' / 'logs'
    else:
        base = Path(os.environ.get('XDG_STATE_HOME', Path.home() / '.local' / 'state')) / 'ShramkoGogglesLink'
    base.mkdir(parents=True, exist_ok=True)
    return base


def parse_args(argv):
    ap = argparse.ArgumentParser(
        prog='bridge_goggles2.py',
        description='Experimental: your screen in DJI Goggles 2 / Goggles Integra (open %s on the goggles).'
                    % VIRTUAL_FLIGHT)
    ap.add_argument('--fps', type=int, default=100, choices=(60, 75, 90, 100))
    ap.add_argument('--bitrate', type=int, default=None, help='Mbps (default: goggles-bridge default)')
    ap.add_argument('--capture', default=None,
                    help='screencapturekit | avfoundation (macOS), gfxcapture | ddagrab (Windows)')
    ap.add_argument('--encoder', default=None, help='nvenc | amf (Windows)')
    ap.add_argument('--ffmpeg', default=None, help='path to ffmpeg')
    ap.add_argument('--x264-preset', default=None, choices=X264_PRESETS,
                    help='macOS with the frame guard: libx264 speed / quality (default superfast)')
    ap.add_argument('--seconds', type=int, default=0, help='stop after this many seconds (0 = until Ctrl+C)')
    guard = ap.add_mutually_exclusive_group()
    guard.add_argument('--frame-guard', dest='frame_guard', action='store_true', default=True,
                       help='do not send frames over 56 000 bytes; the picture resumes at the next keyframe that '
                            'fits (default, every OS; on macOS it encodes with libx264 so that keyframes fit)')
    guard.add_argument('--no-frame-guard', dest='frame_guard', action='store_false',
                       help='send every frame (macOS: VideoToolbox, keyframes 105-333 KB)')
    ap.add_argument('--selfcheck', action='store_true',
                    help='show what is on USB and which encoder works; sends nothing to the goggles')
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)
    log_dir = log_folder()
    log_file = open(log_dir / time.strftime('goggles2-%Y%m%d-%H%M%S.log'), 'a', encoding='utf-8')

    def log_only(text):
        log_file.write('%s %s\n' % (time.strftime('%H:%M:%S'), text))
        log_file.flush()

    def say(text=''):
        print(text, flush=True)
        log_only(text)

    def status(line):
        print('\r' + line.ljust(100), end='', flush=True)

    say('Shramko Goggles Link - DJI Goggles 2 / Integra path (experimental)')
    try:
        load()
        devices = dji_devices(backend=prepare_usb_backend())
        say('DJI 2ca3:0020 devices on USB: %d' % len(devices))
        check_one_device(devices)
        ffmpeg = find_ffmpeg(args.ffmpeg)
        say('Checking the encoder...')
        settings = pick_pipeline(ffmpeg, args.encoder, args.capture, args.fps, args.bitrate, log=log_only,
                                 frame_guard=args.frame_guard, x264_preset=args.x264_preset)
        if args.selfcheck:
            say('Encoder check OK (%s). Selfcheck sends nothing to the goggles.' % settings.capture)
            return 0
        if not args.frame_guard:
            say('Frame guard off: frames over 56 KB are sent. If the goggles freeze or go black, switch them '
                'off and on.')
        run(settings, log_dir, say, status, log_only, seconds=args.seconds, frame_guard=args.frame_guard)
        return 0
    except (BridgeMissing, NoPipeline, Refused) as e:
        say(str(e))
        return 2
    except RuntimeError as e:
        say('\n%s' % e)
        if 'Unsupported goggles' in str(e):
            say('  This path is only for DJI Goggles 2 / Goggles Integra; the simulator command was not sent.')
        say('Log folder: %s' % log_dir)
        return 1
    finally:
        log_file.close()


if __name__ == '__main__':
    sys.exit(main())
