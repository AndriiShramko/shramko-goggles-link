"""eyepiece-pc: stream the Mac's screen into DJI Goggles 3 (Eyepiece receiver).

Screen capture -> H.264 1080p -> one access unit per picture -> Eyepiece protocol over TCP
(adb-forwarded to the goggles). Head pose coming back is forwarded to opentrack (UDP 4242).

  - the pipeline is picked by trying them for real, fastest first: the native helper
    (ScreenCaptureKit + VideoToolbox), ffmpeg with VideoToolbox, ffmpeg with software x264;
  - a choice only counts once the goggles report frames on their display; if they do not,
    the next pipeline is tried;
  - when the capture stops (resolution change, a game taking the screen, the lock screen)
    the stream is started again instead of ending.

Usage:
    python3 eyepiece_pc.py                      # desktop -> 127.0.0.1:42420
    python3 eyepiece_pc.py --source test        # synthetic moving pattern (works without a Mac)
    python3 eyepiece_pc.py --encoder libx264

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import argparse
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'orchestrator'))
import ep_protocol as ep  # noqa: E402
from flvdemux import FlvDemuxer, NativeDemuxer  # noqa: E402
from _paths import bundled_exe  # noqa: E402

WIDTH, HEIGHT = 1920, 1080

# Pipelines, fastest first; each is only used once the goggles really display its frames, otherwise
# the next one is tried (see run()):
#   sck + vt_native             the native helper (macos-native/): ScreenCaptureKit scales the screen
#                               to 1080p on the GPU and VideoToolbox encodes it in its low-latency
#                               mode (1 reference frame, no reordering) - no ffmpeg involved
#   avfoundation + videotoolbox ffmpeg grab, Apple hardware encoder
#   avfoundation + libx264      ffmpeg grab, software encoder - the stream verified on Goggles 3
ENCODERS = ['vt_native', 'h264_videotoolbox', 'libx264']
CAPTURES = ['sck', 'avfoundation']
PIPELINES = [('sck', 'vt_native'), ('avfoundation', 'h264_videotoolbox'), ('avfoundation', 'libx264')]

ENCODER_NAMES = {'vt_native': 'native capture + VideoToolbox',
                 'h264_videotoolbox': 'Apple VideoToolbox', 'libx264': 'processor (x264)'}

# ffmpeg's output is FLV: it carries each picture's length, so a picture is forwarded the moment it
# is encoded. A raw H.264 stream could only release a picture when the next one starts, which costs
# one frame interval of latency (see flvdemux.py).

# Option sets tried in order for a grabber + encoder pair; the first one this ffmpeg build accepts is
# used. 'cap' goes before the input, 'enc' after the encoder's own arguments. Newer ffmpeg builds
# know -max_ref_frames / -prio_speed for VideoToolbox; older ones reject them, hence the ladder.
_AVF_FAST = ['-fflags', 'nobuffer', '-flags', 'low_delay', '-probesize', '32', '-analyzeduration', '0',
             '-pixel_format', 'nv12']
VARIANTS = {
    ('avfoundation', 'h264_videotoolbox'): [
        dict(cap=_AVF_FAST, enc=['-max_ref_frames', '1', '-prio_speed', '1']),
        dict(cap=_AVF_FAST, enc=['-max_ref_frames', '1']),
        dict(cap=_AVF_FAST, enc=[]),
        dict(cap=[], enc=[]),
    ],
    ('avfoundation', 'libx264'): [dict(cap=_AVF_FAST, enc=[]), dict(cap=[], enc=[])],
}
_CHOSEN = {}            # (capture, encoder) -> index into VARIANTS, set by probe()


def _variant(capture, encoder, index=None):
    options = VARIANTS.get((capture, encoder)) or [dict(cap=[], enc=[])]
    i = _CHOSEN.get((capture, encoder), 0) if index is None else index
    return options[min(i, len(options) - 1)]


def find_capture_helper():
    """Path of the native macOS capture helper (sgl-capture), or None when it was not built."""
    here = Path(__file__).resolve().parent
    for c in [os.environ.get('SHRAMKO_CAPTURE_HELPER'), bundled_exe('sgl-capture'),
              str(here.parent / 'macos-native' / 'sgl-capture'),
              os.path.expanduser('~/Library/Application Support/ShramkoGogglesLink/bin/sgl-capture')]:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None
SOFTWARE_FPS = 60          # x264 on the processor: 60 frames per second is a safe default

# A bundled copy (frozen build), the override, the installer's copy, then the usual install spots.
FFMPEG_CANDIDATES = [bundled_exe('ffmpeg'),
                     os.environ.get('SHRAMKO_FFMPEG', ''),
                     os.path.expanduser('~/Library/Application Support/ShramkoGogglesLink/bin/ffmpeg'),
                     '/opt/homebrew/bin/ffmpeg',    # Apple-silicon Homebrew
                     '/usr/local/bin/ffmpeg',       # Intel Homebrew / manual install
                     '/opt/local/bin/ffmpeg']       # MacPorts


def _stopped(args):
    """True when a caller (e.g. the GUI) asked the stream to stop via args.stop_event."""
    ev = getattr(args, 'stop_event', None)
    return bool(ev is not None and ev.is_set())


class StreamError(RuntimeError):
    """The stream could not be started with any encoder / grabber."""


class GogglesLost(RuntimeError):
    """The connection to the goggles ended (unplugged, switched off)."""


def find_ffmpeg(explicit=None):
    for c in [explicit] + FFMPEG_CANDIDATES:
        if c and Path(c).is_file() and Path(c).stat().st_size > 0:
            return str(Path(c))
    w = shutil.which('ffmpeg')
    if w and Path(w).stat().st_size > 0:
        return w
    raise SystemExit('ffmpeg not found; run Install.command, or set SHRAMKO_FFMPEG')


def avfoundation_screen_index(ffmpeg, display=0):
    """macOS: ffmpeg's avfoundation input index for 'Capture screen <display>'.

    avfoundation numbers video devices (cameras first, then each screen) in one list, so the screen
    index is not the display number. `ffmpeg -f avfoundation -list_devices true -i ""` prints the
    list to stderr; find the (display+1)-th 'Capture screen' entry and return its [index].
    """
    try:
        r = subprocess.run([ffmpeg, '-hide_banner', '-f', 'avfoundation', '-list_devices', 'true',
                            '-i', ''], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return str(display)
    text = (r.stderr or '') + (r.stdout or '')
    screens = []
    for line in text.splitlines():
        # lines look like:  [AVFoundation indev @ 0x..] [3] Capture screen 0
        m = re.search(r'\[(\d+)\]\s+Capture screen\s+(\d+)', line)
        if m:
            screens.append((int(m.group(2)), m.group(1)))     # (display number, avfoundation index)
    screens.sort()
    for disp, idx in screens:
        if disp == display:
            return idx
    if screens:
        return screens[0][1]
    return str(display)        # last resort: let ffmpeg try the bare number


def _encoder_args(encoder, fps, mbit, keyframe_s, extra=()):
    """Encoder settings the goggles' hardware decoder accepts.

    1 reference frame, no B-frames, real IDRs on a fixed period (the receiver waits for an IDR
    before decoding), constant bitrate, low latency. The access unit delimiter the decoder wants
    before each picture is added by flvdemux.
    """
    bitrate = mbit * 1_000_000
    vbv = max(bitrate * 2 // fps, 200_000)
    period = fps * keyframe_s
    rate = ['-b:v', str(bitrate), '-maxrate', str(bitrate), '-bufsize', str(vbv)]
    gop = ['-g', str(period), '-force_key_frames', 'expr:not(mod(n,%d))' % period]
    if encoder == 'h264_videotoolbox':
        # Apple hardware H.264. VideoToolbox manages its own reference frames; what it can be told
        # is: no B-frames (-bf 0), real IDRs on the keyframe period (-forced-idr 1 + the
        # -force_key_frames expr in `gop`), low latency (-realtime 1), and - on ffmpeg builds that
        # know the option, see VARIANTS - a single reference frame. If the goggles show nothing with
        # it, run() moves on to libx264.
        return (['-c:v', 'h264_videotoolbox', '-profile:v', 'high', '-level:v', '5.1',
                 '-realtime', '1', '-allow_sw', '0'] + rate +
                ['-bf', '0', '-forced-idr', '1'] + list(extra) + gop)
    if encoder == 'libx264':
        x264 = ('aud=1:keyint=%d:min-keyint=%d:scenecut=0:ref=1:bframes=0:nal-hrd=cbr:force-cfr=1:'
                'repeat-headers=1' % (period, period))
        return (['-c:v', 'libx264', '-preset', 'ultrafast', '-tune', 'zerolatency', '-pix_fmt', 'yuv420p',
                 '-profile:v', 'high', '-level:v', '5.1'] + rate + ['-x264-params', x264] + gop)
    raise ValueError('unknown encoder %r' % encoder)


def encoder_command(ffmpeg, source, fps, mbit, display, keyframe_s, frames=0,
                    encoder='libx264', capture='avfoundation', out='pipe:1', variant=None):
    """Full ffmpeg command: grab the screen, fit it into 1920x1080, encode, write FLV-framed H.264."""
    var = _variant(capture, encoder, variant)
    # convert straight to the encoder's own pixel format while scaling (one pass, not two)
    pix = 'yuv420p' if encoder == 'libx264' else 'nv12'
    fit = ('scale=%d:%d:force_original_aspect_ratio=decrease:flags=fast_bilinear,format=%s,'
           'pad=%d:%d:(ow-iw)/2:(oh-ih)/2' % (WIDTH, HEIGHT, pix, WIDTH, HEIGHT))
    cmd = [ffmpeg, '-hide_banner', '-nostdin', '-loglevel', 'error']
    if source == 'test':
        cmd += ['-re', '-f', 'lavfi', '-i', 'testsrc2=size=%dx%d:rate=%d' % (WIDTH, HEIGHT, fps),
                '-vf', 'format=%s' % pix]
    else:
        # The input is an avfoundation device index, not the display number.
        screen = avfoundation_screen_index(ffmpeg, display)
        cmd += var['cap'] + ['-f', 'avfoundation', '-capture_cursor', '1', '-capture_mouse_clicks', '0',
                             '-framerate', str(fps), '-i', '%s:none' % screen, '-vf', fit]
    cmd += ['-r', str(fps), '-fps_mode', 'cfr', '-an']
    cmd += _encoder_args(encoder, fps, mbit, keyframe_s, extra=var['enc'])
    cmd += ['-flush_packets', '1']
    if frames:
        cmd += ['-frames:v', str(frames)]
    if out == 'null':
        return cmd + ['-f', 'null', '-']
    return cmd + ['-flvflags', 'no_duration_filesize+no_metadata', '-f', 'flv', out]


def native_command(helper, fps, mbit, display, keyframe_s, frames=0):
    """Command line of the native macOS capture helper."""
    cmd = [helper, '--fps', str(fps), '--bitrate', str(mbit * 1_000_000), '--display', str(display),
           '--keyint', str(fps * keyframe_s), '--width', str(WIDTH), '--height', str(HEIGHT)]
    if frames:
        cmd += ['--frames', str(frames)]
    return cmd


def probe(ffmpeg, source, capture, encoder, fps, display):
    """Encode a few real frames with this grabber + encoder. Returns (ok, last error lines).

    For ffmpeg pipelines the option sets in VARIANTS are tried in order and the first that works is
    remembered for the real run.
    """
    if encoder == 'vt_native':
        helper = find_capture_helper()
        if not helper:
            return False, 'native helper not built'
        cmds = [(None, [helper, '--probe', '--display', str(display), '--fps', str(fps),
                        '--width', str(WIDTH), '--height', str(HEIGHT)])]
    else:
        n = len(VARIANTS.get((capture, encoder)) or [0])
        cmds = [(i, encoder_command(ffmpeg, source, fps, 20, display, 1, frames=6, encoder=encoder,
                                    capture=capture, out='null', variant=i)) for i in range(n)]
    err = ''
    for index, cmd in cmds:
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=25)
        except subprocess.TimeoutExpired:
            err = 'no frames within 25 s'
            continue
        except OSError as e:
            err = str(e)
            continue
        err = ' | '.join((r.stderr or b'').decode('utf-8', 'replace').strip().splitlines()[-3:])
        if r.returncode == 0:
            if index is not None:
                _CHOSEN[(capture, encoder)] = index
            return True, err
    return False, err


def working_pipelines(ffmpeg, source, display, want_encoder=None, want_capture=None, log=print, allowed=None):
    """Yield (capture, encoder) pairs that really produce frames on this Mac, best first.

    `allowed` (a list of encoder names) narrows the choice without forcing a single encoder.
    """
    def usable(encoder):
        return (not want_encoder or encoder == want_encoder) and (not allowed or encoder in allowed)

    if source == 'test':                      # synthetic pattern: ffmpeg encoders only, no screen grab
        pairs = [('test', e) for e in ENCODERS if e != 'vt_native' and usable(e)]
    else:
        pairs = [(c, e) for c, e in PIPELINES if usable(e) and (not want_capture or c == want_capture)]
    for capture, encoder in pairs:
        fps = SOFTWARE_FPS if encoder == 'libx264' else 100
        ok, err = probe(ffmpeg, source, capture, encoder, fps, display)
        log('  try %-12s + %-17s: %s' % (capture, encoder, 'ok' if ok else 'no (%s)' % (err[:160] or 'failed')))
        if ok:
            yield capture, encoder


class OpentrackForwarder:
    """Send yaw/pitch/roll to opentrack's 'UDP over network' input (6 doubles)."""

    def __init__(self, port):
        self.addr = ('127.0.0.1', port)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM) if port else None

    def send(self, pose):
        if self.sock:
            pkt = struct.pack('<6d', 0.0, 0.0, 0.0, pose['yaw'], pose['pitch'], pose['roll'])
            self.sock.sendto(pkt, self.addr)


def reader_loop(sock, stats, opentrack, stop, on_log):
    rd = ep.Reader()
    sock.settimeout(0.5)
    while not stop.is_set():
        try:
            data = sock.recv(65536)
        except socket.timeout:
            continue
        except OSError:
            break
        if not data:
            break
        for mtype, _flags, payload in rd.feed(data):
            if mtype == ep.EP_POSE:
                pose = ep.parse_pose(payload)
                stats['pose'] = pose
                opentrack.send(pose)
            elif mtype == ep.EP_FRAME:
                fr = ep.parse_frame(payload)
                stats['shown'] += 1
                stats['dropped'] = fr['dropped']
                stats['decode_us'] = fr['decode_us']
                stats['queue'] = fr['queue_depth']
                # received -> on the display, both on the goggles' clock, so no clock sync is needed
                inside = (fr['t_shown'] - fr['t_recv']) / 1000.0
                if 0 <= inside < 2000:
                    prev = stats.get('goggles_ms')
                    stats['goggles_ms'] = inside if prev is None else prev * 0.9 + inside * 0.1
            elif mtype == ep.EP_INFO:
                stats['info'] = ep.parse_info(payload)
            elif mtype == ep.EP_LOG:
                line = payload.decode('utf-8', 'replace').rstrip()
                stats['goggles_log'].append(line)
                del stats['goggles_log'][:-200]
                if on_log:
                    on_log(line)
    stats['lost'] = True
    stop.set()


def session(args, ffmpeg, capture, encoder, fps):
    """One connection to the goggles with one grabber + encoder.

    Returns a dict: reason ('lost' = goggles gone, 'ended' = ffmpeg stopped, 'blind' = the
    goggles never displayed a frame), shown, sent, seconds, err.
    """
    if encoder == 'vt_native':
        cmd = native_command(find_capture_helper(), fps, args.mbit, args.display, args.keyframe_seconds,
                             frames=args.frames)
        demux = NativeDemuxer()
    else:
        cmd = encoder_command(ffmpeg, args.source, fps, args.mbit, args.display, args.keyframe_seconds,
                              frames=args.frames, encoder=encoder, capture=capture)
        demux = FlvDemuxer()
    try:
        sock = socket.create_connection((args.host, args.port), timeout=10)
    except OSError as e:
        raise GogglesLost('cannot reach the receiver in the goggles (%s)' % e)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    sock.settimeout(None)
    stats = dict(sent=0, keys=0, bytes=0, shown=0, dropped=0, decode_us=0, pose=None, info=None,
                 goggles_log=[], lost=False)
    stop = threading.Event()
    result = dict(reason='ended', shown=0, sent=0, seconds=0.0, err='')
    proc = None
    try:
        sock.sendall(ep.stream_msg(WIDTH, HEIGHT, fps))
        if args.headtrack:
            sock.sendall(ep.ctrl_msg(ep.EP_OP_HEADTRACK, 1))
        opentrack = OpentrackForwarder(args.opentrack_port)
        t = threading.Thread(target=reader_loop, args=(sock, stats, opentrack, stop, args.on_goggles_log),
                             daemon=True)
        t.start()
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
        t0 = time.monotonic()
        last = t0
        confirmed = False
        while not stop.is_set():
            chunk = proc.stdout.read(1 << 16)
            if not chunk:
                break
            for au, key in demux.feed(chunk):
                sock.sendall(ep.video_msg(au, int(time.monotonic() * 1e6), key))
                stats['sent'] += 1
                stats['keys'] += key
                stats['bytes'] += len(au)
            now = time.monotonic()
            cap_us = getattr(demux, 'last_capture_us', 0)
            if cap_us:
                # native helper: screen capture -> encoded -> here, on the Mac's own monotonic clock
                mac_ms = now * 1000.0 - cap_us / 1000.0
                if 0 <= mac_ms < 2000:
                    prev = stats.get('mac_ms')
                    stats['mac_ms'] = mac_ms if prev is None else prev * 0.9 + mac_ms * 0.1
            if _stopped(args):
                result['reason'] = 'stopped'
                break
            if not confirmed and stats['shown'] >= 30:
                confirmed = True
                args.on_picture(capture, encoder, fps, stats)
            # the native helper only repeats frames on a still screen, so it needs a lower floor
            if not confirmed and now - t0 > args.blind_seconds and stats['sent'] > (60 if encoder == 'vt_native' else fps * 3):
                result['reason'] = 'blind'
                break
            if now - last >= 1:
                dt = now - last
                mbit = stats['bytes'] * 8 / dt / 1e6
                avg_fps = stats['sent'] / max(now - t0, 1e-6)
                line = ("send %5.1f fps avg | %5.1f Mbit/s | keys %d | shown %d dropped %d decode %dus"
                        % (avg_fps, mbit, stats['keys'], stats['shown'], stats['dropped'], stats['decode_us']))
                args.on_stats(line)
                on_metrics = getattr(args, 'on_metrics', None)
                if on_metrics:
                    shown_fps = (stats['shown'] - stats.get('shown_prev', 0)) / dt
                    stats['shown_prev'] = stats['shown']
                    on_metrics(dict(fps=avg_fps, shown_fps=shown_fps, mbit=mbit, keys=stats['keys'],
                                    shown=stats['shown'], dropped=stats['dropped'],
                                    decode_us=stats['decode_us'], queue=stats.get('queue', 0),
                                    goggles_ms=stats.get('goggles_ms'), mac_ms=stats.get('mac_ms'),
                                    encoder=encoder, capture=capture, target_fps=fps))
                stats['bytes'] = 0
                last = now
    except ValueError as e:
        # The encoder produced a stream the Annex-B splitter cannot use (e.g. no access unit
        # delimiters). Not a lost connection - end this session so run() tries the next encoder.
        result['reason'] = 'badstream'
        result['err'] = str(e)
    except OSError as e:
        stats['lost'] = True
        result['err'] = str(e)
    finally:
        result['seconds'] = time.monotonic() - (locals().get('t0') or time.monotonic())
        if proc is not None:
            proc.kill()
            try:
                result['err'] = (result['err'] + ' ' +
                                 proc.stderr.read().decode('utf-8', 'replace').strip()[-800:]).strip()
            except OSError:
                pass
        stop.set()
        try:
            sock.close()
        except OSError:
            pass
    result['shown'], result['sent'] = stats['shown'], stats['sent']
    result['goggles_log'] = stats['goggles_log'][-12:]
    if stats['lost'] and result['reason'] != 'blind':
        result['reason'] = 'lost'
    return result


def run(args, log=print):
    """Keep the picture in the goggles: pick a working pipeline, restart it when capture stops."""
    ffmpeg = find_ffmpeg(args.ffmpeg)
    log('Choosing how to grab and encode the screen on this Mac...')
    pipelines = working_pipelines(ffmpeg, args.source, args.display, args.encoder, args.capture, log=log,
                                  allowed=getattr(args, 'encoders', None))
    total = dict(sent=0, shown=0, sessions=0)
    tried = []
    for capture, encoder in pipelines:
        fps = args.fps or (SOFTWARE_FPS if encoder == 'libx264' else 100)
        tried.append('%s+%s' % (capture, encoder))
        log('Streaming with %s (%s), %d frames per second.' % (ENCODER_NAMES.get(encoder, encoder), capture, fps))
        quick_fails = 0
        while True:
            r = session(args, ffmpeg, capture, encoder, fps)
            total['sent'] += r['sent']
            total['shown'] += r['shown']
            total['sessions'] += 1
            if args.frames:
                return total
            if r['reason'] == 'stopped' or _stopped(args):
                return total          # the caller asked to stop; exit cleanly
            if r['reason'] == 'lost':
                raise GogglesLost('the goggles stopped answering (%s)' % (r['err'][:200] or 'connection closed'))
            if r['reason'] == 'badstream':
                log('This encoder produced a stream the goggles cannot use (%s) - trying the next one.'
                    % (r['err'][:160] or 'unusable stream'))
                break
            if r['reason'] == 'blind':
                log('The goggles received %d frames but showed none with this encoder - trying the next one.'
                    % r['sent'])
                for line in r['goggles_log'][-4:]:
                    log('  [goggles] ' + line)
                on_blind = getattr(args, 'on_blind', None)
                if on_blind:
                    on_blind(encoder)
                break
            # ffmpeg stopped by itself
            if r['shown'] >= 30:
                quick_fails = 0
                log('Screen capture stopped (%s). Starting it again...'
                    % ((r['err'].splitlines() or ['no message'])[-1][:160]))
            else:
                quick_fails += 1
                log('Capture ended after %d frames (%s).' % (r['sent'], r['err'][-300:] or 'no message'))
                if quick_fails >= 3:
                    break
            time.sleep(1.0)
    raise StreamError('could not get a picture into the goggles with any encoder (tried: %s)'
                      % (', '.join(tried) or 'none worked on this Mac'))


def utf8_line_output():
    """Print any text (the goggles' log has arrows and such) and flush each line."""
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding='utf-8', errors='replace', line_buffering=True)
        except Exception:  # noqa: BLE001 - not a TextIOWrapper (embedded console, a tee, etc.)
            pass


def parse_args(argv=None):
    p = argparse.ArgumentParser(description='Stream the Mac screen into DJI Goggles 3 (Eyepiece).')
    p.add_argument('--host', default='127.0.0.1')
    p.add_argument('--port', type=int, default=ep.EP_PORT)
    p.add_argument('--source', choices=('desktop', 'test'), default='desktop')
    p.add_argument('--display', type=int, default=0, help='display number (0 = main display)')
    p.add_argument('--fps', type=int, default=0, choices=(0, 60, 75, 90, 100, 120),
                   help='0 = automatic (100 with the hardware encoder, 60 with x264)')
    p.add_argument('--mbit', type=int, default=40)
    p.add_argument('--keyframe-seconds', type=int, default=1)
    p.add_argument('--frames', type=int, default=0, help='stop after N frames (testing)')
    p.add_argument('--headtrack', action='store_true', help='ask goggles for head pose')
    p.add_argument('--opentrack-port', type=int, default=4242, help='0 disables')
    p.add_argument('--encoder', choices=ENCODERS, default=os.environ.get('SHRAMKO_ENCODER') or None,
                   help='force one encoder instead of trying them in order')
    p.add_argument('--capture', choices=CAPTURES, default=os.environ.get('SHRAMKO_CAPTURE') or None,
                   help='force one screen grabber')
    p.add_argument('--blind-seconds', type=float, default=10.0,
                   help='give up on an encoder when the goggles show nothing for this long')
    p.add_argument('--ffmpeg')
    p.add_argument('--quiet', action='store_true')
    args = p.parse_args(argv)
    args.on_stats = print
    args.on_goggles_log = None if args.quiet else (lambda line: print('[goggles]', line))
    args.on_picture = lambda capture, encoder, fps, stats: print(
        'PICTURE IN GOGGLES: %d frames displayed (%s + %s, %d fps)' % (stats['shown'], capture, encoder, fps))
    return args


def main(argv=None):
    utf8_line_output()
    args = parse_args(argv)
    total = run(args)
    print('done: sent %d frames, goggles displayed %d' % (total['sent'], total['shown']))


if __name__ == '__main__':
    main()
