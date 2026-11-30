"""Path A: DJI Goggles 2 / DJI Goggles Integra - stock firmware, Virtual Flight mode, no root.

These goggles accept a PC picture on their own: in the menu More > DJI Virtual Flight they take
H.264 over the vendor USB interface (V1 packets 0b/53 after the simulator-mode handshake 0b/1a).
Nothing is installed on the goggles and service mode (ADB) is never turned on for them.

The protocol and the encoder settings that the goggles accept come from goggles-bridge
(Ammaar-Alam, GPL-3.0), pinned in THIRD_PARTY.md and used as a dependency, not a fork. This
module adds what the launcher needs around it:

  LinkTransport     goggles-bridge's byte transport on top of our USB link, so path A works with
                    every driver goggles_usb supports (new and old DJI driver, libusb-win32,
                    WinUSB bound by this program) instead of only DJI driver 5.0.0.7.
  probe_identity()  a read-only V1 heartbeat + identity exchange ('E3T ZV900 ...'), used when the
                    Goggles 3 handshake gets no answer. It never changes the goggles' mode.
  pick_pipeline()   Windows: NVIDIA or AMD encoder with whichever screen capture this ffmpeg build has.
                    macOS: Apple VideoToolbox through ScreenCaptureKit (goggles-bridge's helper,
                    macOS 12.3+, built with the Xcode command line tools) or AVFoundation + ffmpeg.
  run()             the stream, with the launcher's messages; reconnects by itself.

No head tracking on this path: Virtual Flight sends no head pose to the PC.

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import os
import signal
import sys
import threading
import time
from pathlib import Path

import goggles_usb
from _paths import resource_path

BRIDGE_CODES = {'zv900': 'DJI Goggles 2', 'zv901': 'DJI Goggles Integra'}
IDENTITY_MODELS = {'ZV900': 'DJI Goggles 2', 'ZV901': 'DJI Goggles Integra', 'ZV902': 'DJI Goggles 3'}
CONTROL_IFACE, CONTROL_OUT = 4, 0x04
PROBE_SECONDS = 4.0
VIRTUAL_FLIGHT = 'More > DJI Virtual Flight'


class BridgeMissing(RuntimeError):
    """goggles-bridge is not available (source tree without _upstream/goggles-bridge)."""


class NoPipeline(RuntimeError):
    """No encoder + capture combination works for path A on this PC."""


def load():
    """Import goggles-bridge: installed, bundled, or from _upstream/goggles-bridge in the source tree."""
    try:
        import goggles_bridge  # noqa: F401
    except ImportError:
        for where in (resource_path('_upstream/goggles-bridge'), resource_path('goggles-bridge')):
            if os.path.isdir(os.path.join(where, 'goggles_bridge')) and where not in sys.path:
                sys.path.insert(0, where)
        try:
            import goggles_bridge  # noqa: F401
        except ImportError:
            raise BridgeMissing('goggles-bridge is missing. From the repository root run:\n'
                                '  powershell -ExecutionPolicy Bypass -File scripts\\fetch_upstreams.ps1')
    from goggles_bridge import control, engine, session, usb_transport
    return control, engine, session, usb_transport


def model_for(code):
    """'DJI Goggles 2' / 'DJI Goggles Integra' for a device id or V1 identity, else None."""
    low = (code or '').lower()
    return next((name for c, name in BRIDGE_CODES.items() if c in low), None)


def _control_link(goggles):
    """The bulk link on the control interface (MI_04, OUT 0x04 / IN 0x85), or None."""
    return next((lk for lk in goggles.links if lk.iface == CONTROL_IFACE and lk.ep_out == CONTROL_OUT), None)


# ---------------------------------------------------------------------------------------------
# Transport
# ---------------------------------------------------------------------------------------------

class LinkTransport:
    """goggles-bridge transport interface (read / write / context manager) over goggles_usb.

    goggles-bridge calls the factory with the DLL path from its settings; it is ignored here
    because goggles_usb finds the driver by itself.
    """

    def __init__(self, _dll=None, *, write_size=16384, opener=None):
        _c, _e, _s, ut = load()
        self.errors = ut
        self.write_size = write_size
        self.link = None
        try:
            g = (opener or goggles_usb.Goggles.open)()
        except goggles_usb.NotConnected as e:
            raise ut.DeviceNotFoundError('Waiting for the goggles on USB') from e
        except goggles_usb.NoDriver as e:
            raise ut.UsbTransportError('No USB driver on the goggles control interface: %s' % e) from e
        if g.adb_mode:
            raise ut.DeviceNotFoundError('The goggles are in service mode; switch them off and on')
        link = _control_link(g)
        if link is None:
            raise ut.DeviceNotFoundError('Waiting for the goggles control interface')
        try:
            link.open()
        except goggles_usb.UsbBusy as e:
            raise ut.UsbTransportError('Another program is using the goggles over USB (DJI Assistant 2?): %s'
                                       % e) from e
        except Exception as e:  # noqa: BLE001
            raise ut.UsbTransportError('Cannot open the goggles USB link: %s' % e) from e
        self.link = link
        self.label = link.label

    def read(self, timeout_ms=100):
        try:
            return self.link.read(4096, timeout_ms)
        except goggles_usb.UsbGone as e:
            raise self.errors.UsbTransportError('USB link lost: %s' % e) from e

    def write(self, data):
        data = bytes(data)
        try:
            for offset in range(0, len(data), self.write_size):
                self.link.write(data[offset:offset + self.write_size], 500)
        except goggles_usb.UsbGone as e:
            raise self.errors.UsbTransportError('USB link lost: %s' % e) from e

    def close(self):
        if self.link is not None:
            try:
                self.link.close()
            finally:
                self.link = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


# ---------------------------------------------------------------------------------------------
# Model probe (read-only)
# ---------------------------------------------------------------------------------------------

def probe_identity(goggles, seconds=PROBE_SECONDS, log=lambda s: None):
    """Ask for heartbeat + identity over V1. Returns the identity string ('E3T ZV900 AC') or None.

    Read-only: the session stops at 'identified' and never sends the simulator-mode command.
    Raises goggles_usb.UsbBusy when another program holds the link.
    """
    control, _e, session_mod, _u = load()
    link = _control_link(goggles)
    if link is None:
        return None
    link.open()
    try:
        s = session_mod.ControlSession(models=IDENTITY_MODELS, enter_simulator=False)
        stream = control.V1Stream()
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                for pkt in s.poll(time.monotonic()):
                    link.write(pkt.serialize(), 500)
                data = link.read(4096, 100)
                for reply in stream.feed(data):
                    for pkt in s.receive(reply, time.monotonic()):
                        link.write(pkt.serialize(), 500)
            except session_mod.SessionError as e:
                log('V1 probe: %s' % e)
                return s.identity
            except goggles_usb.UsbGone as e:
                log('V1 probe: link lost: %s' % e)
                return None
            if s.state == 'identified':
                return s.identity
        return s.identity
    finally:
        link.close()


# ---------------------------------------------------------------------------------------------
# Encoder
# ---------------------------------------------------------------------------------------------

ENCODER_ALIASES = {'h264_nvenc': 'nvenc', 'nvenc': 'nvenc', 'h264_amf': 'amf', 'amf': 'amf'}


MAC = sys.platform == 'darwin'
MAC_CAPTURES = ('screencapturekit', 'avfoundation')


def _pick_mac(ffmpeg, want_capture, fps, log):
    """macOS: ScreenCaptureKit helper first (lower delay, no ffmpeg needed), then AVFoundation."""
    _c, engine, _s, _u = load()
    from goggles_bridge import mac_capture
    if want_capture and want_capture not in MAC_CAPTURES:
        raise NoPipeline('On macOS the screen capture is screencapturekit or avfoundation, not "%s"' % want_capture)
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
            problems.append('avfoundation: ffmpeg not found (brew install ffmpeg)')
            continue
        try:
            settings = engine.BridgeSettings(dll=Path(''), ffmpeg=Path(ffmpeg or 'ffmpeg'), fps=fps, capture=cap)
        except ValueError as e:
            problems.append('%s: %s' % (cap, e))
            continue
        problem = engine.check_encoder(settings)
        log('test encode VideoToolbox + %s: %s' % (cap, problem or 'OK'))
        if problem is None:
            return settings
        problems.append('%s: %s' % (cap, problem.splitlines()[0]))
    raise NoPipeline('The screen could not be captured and encoded for DJI Goggles 2 / Integra.\n  '
                     + '\n  '.join(problems)
                     + '\n  Allow screen recording for this terminal in System Settings > Privacy & Security,'
                       ' then run this program again.')


def pick_pipeline(ffmpeg, want_encoder=None, want_capture=None, fps=100, log=lambda s: None):
    """Return BridgeSettings for the first encoder + capture that encodes a test frame."""
    if MAC:
        return _pick_mac(ffmpeg, want_capture, fps, log)
    _c, engine, _s, _u = load()
    if want_encoder:
        encoders = [ENCODER_ALIASES.get(want_encoder.lower())]
        if encoders == [None]:
            raise NoPipeline('Goggles 2 / Integra need an NVIDIA (h264_nvenc) or AMD (h264_amf) encoder; '
                             '"%s" is not one of them' % want_encoder)
    else:
        first = engine.default_windows_encoder()
        encoders = [first] + [e for e in ('nvenc', 'amf') if e != first]
    problems = []
    for enc in encoders:
        captures = [want_capture] if want_capture else (['ddagrab', 'gfxcapture'] if enc == 'amf'
                                                         else ['gfxcapture', 'ddagrab'])
        for cap in captures:
            try:
                settings = engine.BridgeSettings(dll=Path(''), ffmpeg=Path(ffmpeg), fps=fps,
                                                 encoder=enc, capture=cap)
            except ValueError as e:
                problems.append('%s + %s: %s' % (enc, cap, e))
                continue
            problem = engine.check_encoder(settings)
            log('test encode %s + %s: %s' % (enc, cap, problem or 'OK'))
            if problem is None:
                return settings
            problems.append('%s + %s: %s' % (enc, cap, problem.splitlines()[0]))
    raise NoPipeline('No encoder for DJI Goggles 2 / Integra works on this PC.\n  '
                     + '\n  '.join(problems)
                     + '\n  These goggles need an NVIDIA or AMD graphics card with a current driver.')


# ---------------------------------------------------------------------------------------------
# Stream
# ---------------------------------------------------------------------------------------------

def run(model, ffmpeg, log_dir, say, status, log_only, want_encoder=None, want_capture=None, fps=100,
        seconds=0, transport_factory=None, process_factory=None, settings=None):
    """Stream the desktop to Goggles 2 / Integra until Ctrl+C. Reconnects by itself."""
    _c, engine, session_mod, usb_transport = load()
    if settings is None:
        say('Checking the graphics card encoder...')
        settings = pick_pipeline(ffmpeg, want_encoder, want_capture, fps, log=log_only)
    vendor = 'Apple VideoToolbox' if settings.capture in MAC_CAPTURES else \
        {'nvenc': 'NVIDIA', 'amf': 'AMD'}[settings.encoder]
    say('Encoder: %s, screen capture: %s, %d fps, %d Mbps.'
        % (vendor, settings.capture, settings.fps, settings.bitrate_mbps))
    log_path = Path(log_dir) / time.strftime('bridge-%Y%m%d-%H%M%S.jsonl')
    state = {'said': None, 'stats': 0}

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
                tell_once('usb', 'Waiting for %s on USB...' % model)
            elif 'full-speed' in msg:
                tell_once('slow', 'The USB link is too slow (12 Mbps). Plug the cable into another port, '
                                  'not a hub, or use another cable.')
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
            say('Put the goggles on. Leave this window open; close it or press Ctrl+C to stop.')
            say('Head tracking is not available on %s (Virtual Flight sends no head pose).' % model)
            say()
        elif ev == 'stats':
            state['stats'] += 1
            line = ('Sent %.1f fps | queue p95 %.1f ms | send p95 %.1f ms | largest frame %d KB'
                    % (row['fps'], row['queue_ms_p95'], row['send_ms_p95'], row['frame_bytes_max'] // 1000))
            status(line)
            if state['stats'] % 10 == 1:
                log_only(line)
        elif ev in ('oversize_frame', 'encoder_restart', 'capture_restart', 'session_ended', 'connected',
                    'error', 'starting', 'stopped'):
            log_only('bridge %s: %s' % (ev, {k: v for k, v in row.items() if k not in ('event',)}))

    stop = threading.Event()
    kwargs = dict(on_event=on_event, stop_event=stop, reconnect=True, duration=seconds,
                  transport_factory=transport_factory or (lambda dll: LinkTransport(
                      dll, write_size=settings.usb_write_size)))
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
