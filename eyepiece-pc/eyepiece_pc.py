"""eyepiece-pc: stream the Windows desktop into DJI Goggles 3 (Eyepiece receiver).

Screen capture -> H.264 1080p -> Annex-B access units -> Eyepiece protocol over TCP
(adb-forwarded to the goggles). Head pose coming back is forwarded to opentrack (UDP 4242).

It works on any PC, not only on the one it was written on:
  - the encoder is picked by trying them for real: NVIDIA (h264_nvenc), AMD (h264_amf),
    Intel (h264_qsv), then software x264 which needs no particular graphics card;
  - the screen grabber is picked the same way: Desktop Duplication (ddagrab), then GDI;
  - a choice only counts once the goggles report frames on their display; if they do not,
    the next encoder is tried;
  - when the capture stops (resolution change, a game taking the screen, the lock screen)
    the stream is started again instead of ending.

Usage:
    python eyepiece_pc.py                      # desktop -> 127.0.0.1:42420
    python eyepiece_pc.py --source test        # synthetic moving pattern
    python eyepiece_pc.py --encoder libx264 --capture gdigrab

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import argparse
import json
import os
import select
import shutil
import signal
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
from annexb import AccessUnitSplitter, is_idr  # noqa: E402
from _paths import bundled_exe  # noqa: E402

WIDTH, HEIGHT = 1920, 1080
NATIVE_ENCODER = 'native-videotoolbox'
IS_MAC = sys.platform == 'darwin'
ALL_ENCODERS = ['h264_nvenc', 'h264_amf', 'h264_qsv', 'h264_videotoolbox', 'libx264']
ALL_CAPTURES = ['ddagrab', 'gdigrab', 'avfoundation']
# macOS: Apple's hardware encoder (VideoToolbox) first, then the processor. Screen via AVFoundation.
ENCODERS = ['h264_videotoolbox', 'libx264'] if IS_MAC else ['h264_nvenc', 'h264_amf', 'h264_qsv', 'libx264']
ENCODER_NAMES = {'h264_nvenc': 'NVIDIA', 'h264_amf': 'AMD', 'h264_qsv': 'Intel',
                 'h264_videotoolbox': 'Apple VideoToolbox', 'libx264': 'processor (x264)'}
CAPTURES = ['avfoundation'] if IS_MAC else ['ddagrab', 'gdigrab']
SOFTWARE_FPS = 60          # x264 on the processor: 60 frames per second is what most PCs keep up with
FFMPEG_CANDIDATES = [
    bundled_exe('ffmpeg.exe'),        # frozen build: ffmpeg.exe next to the app; None in dev
    os.environ.get('SHRAMKO_FFMPEG', ''),
    r'C:\Program Files\Shutter Encoder\Library\ffmpeg.exe',
    r'C:\ffmpeg\bin\ffmpeg.exe',
    '/opt/homebrew/bin/ffmpeg',       # macOS, Homebrew on Apple Silicon
    '/usr/local/bin/ffmpeg',          # macOS, Homebrew on Intel
]
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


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
    raise SystemExit('ffmpeg not found; set SHRAMKO_FFMPEG')


def _encoder_args(encoder, fps, mbit, keyframe_s):
    """Encoder settings the goggles' hardware decoder accepts.

    1 reference frame, no B-frames, real IDRs on a fixed period (the receiver waits for an IDR
    before decoding), an access unit delimiter before each picture, constant bitrate, low latency.
    """
    bitrate = mbit * 1_000_000
    vbv = max(bitrate * 2 // fps, 200_000)
    period = fps * keyframe_s
    rate = ['-b:v', str(bitrate), '-maxrate', str(bitrate), '-bufsize', str(vbv)]
    gop = ['-g', str(period), '-force_key_frames', 'expr:not(mod(n,%d))' % period]
    if encoder == 'h264_nvenc':
        return (['-c:v', 'h264_nvenc', '-preset', 'p1', '-tune', 'ull', '-rc', 'cbr', '-zerolatency', '1',
                 '-delay', '0', '-profile:v', 'high', '-level:v', '5.1'] + rate +
                ['-bf', '0', '-refs', '1', '-forced-idr', '1', '-aud', '1'] + gop)
    if encoder == 'h264_amf':
        return (['-c:v', 'h264_amf', '-usage', 'ultralowlatency', '-quality', 'speed', '-rc', 'cbr',
                 '-latency', '1', '-profile:v', 'high', '-level', '5.1'] + rate +
                ['-bf', '0', '-refs', '1', '-forced_idr', '1', '-aud', '1', '-header_spacing', str(period)] + gop)
    if encoder == 'h264_qsv':
        return (['-c:v', 'h264_qsv', '-preset', 'veryfast', '-async_depth', '1', '-look_ahead', '0',
                 '-low_delay_brc', '1', '-profile:v', 'high'] + rate +
                ['-bf', '0', '-refs', '1', '-forced_idr', '1', '-aud', '1', '-idr_interval', '0'] + gop)
    if encoder == 'h264_videotoolbox':
        # MAC PORT - UNTESTED ON GOGGLES. The goggles' decoder wants 1 reference frame, no B-frames,
        # one slice per frame and an AUD before each picture. VideoToolbox does no B-frames with -bf 0;
        # max_ref_frames needs FFmpeg 6.1+; the AUD is added by the h264_metadata bitstream filter.
        # If the goggles stay blind with this encoder, the launcher falls back to libx264 by itself.
        return (['-c:v', 'h264_videotoolbox', '-realtime', '1', '-prio_speed', '1', '-allow_sw', '0',
                 '-constant_bit_rate', '1', '-profile:v', 'high', '-level:v', '5.1'] + rate +
                ['-bf', '0', '-max_ref_frames', '1', '-bsf:v', 'h264_metadata=aud=insert'] + gop)
    if encoder == 'libx264':
        x264 = ('aud=1:keyint=%d:min-keyint=%d:scenecut=0:ref=1:bframes=0:nal-hrd=cbr:force-cfr=1:'
                'repeat-headers=1' % (period, period))
        return (['-c:v', 'libx264', '-preset', 'ultrafast', '-tune', 'zerolatency', '-pix_fmt', 'yuv420p',
                 '-profile:v', 'high', '-level:v', '5.1'] + rate + ['-x264-params', x264] + gop)
    raise ValueError('unknown encoder %r' % encoder)


def encoder_command(ffmpeg, source, fps, mbit, display, keyframe_s, frames=0,
                    encoder='h264_nvenc', capture='ddagrab', out='pipe:1', zoom=1.0):
    """Full ffmpeg command: grab the screen, fit it into 1920x1080, encode, write raw H.264."""
    # zoom > 1 crops a centred region (W/zoom x H/zoom) and scales it back up to fill the
    # goggles, so the Mac's screen looks bigger inside them. zoom = 1 is the whole screen.
    crop = '' if zoom <= 1.0 else 'crop=iw/%g:ih/%g,' % (zoom, zoom)
    fit = (crop + 'scale=%d:%d:force_original_aspect_ratio=decrease:flags=bicubic,'
           'pad=%d:%d:(ow-iw)/2:(oh-ih)/2,format=nv12' % (WIDTH, HEIGHT, WIDTH, HEIGHT))
    cmd = [ffmpeg, '-hide_banner', '-nostdin', '-loglevel', 'error']
    if source == 'test':
        cmd += ['-re', '-f', 'lavfi', '-i', 'testsrc2=size=%dx%d:rate=%d' % (WIDTH, HEIGHT, fps),
                '-vf', 'format=nv12']
    elif capture == 'avfoundation':
        # macOS screen grab. Needs Screen Recording permission for Terminal (System Settings >
        # Privacy & Security > Screen Recording). `display` picks the screen: 0 = main display.
        cmd += ['-f', 'avfoundation', '-capture_cursor', '1', '-framerate', str(fps),
                '-pixel_format', 'nv12', '-i', 'Capture screen %d:none' % display, '-vf', fit]
    elif capture == 'gdigrab':
        cmd += ['-f', 'gdigrab', '-framerate', str(fps), '-draw_mouse', '1', '-i', 'desktop', '-vf', fit]
    else:
        cmd += ['-f', 'lavfi', '-i', 'ddagrab=output_idx=%d:framerate=%d:draw_mouse=1' % (display, fps),
                '-vf', 'hwdownload,format=bgra,' + fit]
    cmd += ['-r', str(fps), '-fps_mode', 'cfr', '-an'] + _encoder_args(encoder, fps, mbit, keyframe_s)
    cmd += ['-flush_packets', '1']
    if frames:
        cmd += ['-frames:v', str(frames)]
    if out == 'null':
        return cmd + ['-f', 'null', '-']
    return cmd + ['-f', 'h264', out]


def probe(ffmpeg, source, capture, encoder, fps, display):
    """Encode a few real frames with this grabber + encoder. Returns (ok, last error lines)."""
    cmd = encoder_command(ffmpeg, source, fps, 20, display, 1, frames=6, encoder=encoder, capture=capture,
                          out='null')
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=25, creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired:
        return False, 'no frames within 25 s'
    except OSError as e:
        return False, str(e)
    err = (r.stderr or b'').decode('utf-8', 'replace').strip()
    return r.returncode == 0, ' | '.join(err.splitlines()[-3:])


def working_pipelines(ffmpeg, source, display, want_encoder=None, want_capture=None, log=print):
    """Yield (capture, encoder) pairs that really produce frames on this PC, best first."""
    encoders = [want_encoder] if want_encoder else ENCODERS
    captures = [want_capture] if want_capture else CAPTURES
    if source == 'test':
        captures = ['test']
    found = False
    for capture in captures:
        for encoder in encoders:
            fps = SOFTWARE_FPS if encoder == 'libx264' else 100
            ok, err = probe(ffmpeg, source, capture, encoder, fps, display)
            log('  try %-8s + %-10s: %s' % (capture, encoder, 'ok' if ok else 'no (%s)' % (err[:160] or 'failed')))
            if ok:
                found = True
                yield capture, encoder
        if found and not want_capture:
            return          # the first grabber that works is enough; the second is only a fallback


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


def native_capture(args):
    """Select the optional producer without probing FFmpeg."""
    helper = getattr(args, 'macos_helper', None)
    window = getattr(args, 'macos_window', None)
    if not helper:
        if window is not None:
            raise StreamError('--macos-window requires --macos-helper')
        return None
    if sys.platform != 'darwin':
        raise StreamError('--macos-helper requires macOS')
    if args.capture or args.encoder or getattr(args, 'zoom', 1.0) != 1.0:
        raise StreamError('native capture cannot be combined with --capture, --encoder or --zoom')
    if args.fps not in (0, 60, 100):
        raise StreamError('native capture supports only 60 or 100 fps')
    if args.frames < 0 or args.display < 0 or not 1 <= args.mbit <= 100 or not 1 <= args.keyframe_seconds <= 3:
        raise StreamError('native capture requires nonnegative frames/display, 1–100 Mbit/s and a 1–3 second GOP')
    if window is not None and (args.source != 'desktop' or not window.strip()):
        raise StreamError('--macos-window requires desktop capture and a nonempty name')
    path = Path(helper).expanduser().resolve()
    if not path.is_file() or not os.access(path, os.X_OK):
        raise StreamError('macOS encoder is missing or not executable: %s' % path)
    args.macos_helper = str(path)
    if args.source == 'test':
        return 'test pattern'
    return 'ScreenCaptureKit window' if window else 'ScreenCaptureKit display'


def producer_command(args, ffmpeg, capture, encoder, fps):
    """Both producers return Annex-B on stdout; streaming stays in session()."""
    if encoder != NATIVE_ENCODER:
        return encoder_command(ffmpeg, args.source, fps, args.mbit, args.display, args.keyframe_seconds,
                               frames=args.frames, encoder=encoder, capture=capture,
                               zoom=getattr(args, 'zoom', 1.0))
    command = [args.macos_helper, args.source, str(fps), str(args.frames), str(args.display),
               str(args.mbit), str(args.keyframe_seconds)]
    if getattr(args, 'macos_window', None):
        command.append(args.macos_window)
    return command


def telemetry(kind, **fields):
    print(json.dumps(dict(event=kind, **fields)), file=sys.stderr, flush=True)


def require_video_receiver(sock):
    """Check INFO on the same connection that will carry STREAM."""
    deadline = time.monotonic() + 3
    reader = ep.Reader()
    try:
        while (remaining := deadline - time.monotonic()) > 0:
            sock.settimeout(remaining)
            data = sock.recv(256)
            if not data:
                break
            for kind, _, payload in reader.feed(data):
                if kind == ep.EP_INFO:
                    info = ep.parse_info(payload)
                    if info['version'] == ep.EP_VERSION and info['decoder'] in (1, 2):
                        return info
                    raise StreamError('Eyepiece INFO reports an incompatible protocol or inactive video decoder')
    except (OSError, ValueError, struct.error) as error:
        raise StreamError('could not read compatible Eyepiece INFO: %s' % error) from error
    finally:
        sock.settimeout(None)
    raise StreamError('no compatible Eyepiece INFO from an already-running receiver')


def session(args, ffmpeg, capture, encoder, fps):
    """One connection to the goggles with one grabber + encoder.

    Returns a dict: reason ('lost' = goggles gone, 'ended' = ffmpeg stopped, 'blind' = the
    goggles never displayed a frame), shown, sent, seconds, err.
    """
    native = encoder == NATIVE_ENCODER
    structured = getattr(args, 'telemetry_json', False)
    cmd = producer_command(args, ffmpeg, capture, encoder, fps)
    env = None
    if native:
        env = dict(os.environ)
        for name in ('SHRAMKO_CAPTURE_DURATION', 'SHRAMKO_CAPTURE_WINDOW_ID',
                     'SHRAMKO_CAPTURE_DISPLAY_ID', 'SHRAMKO_TELEMETRY_JSON'):
            env.pop(name, None)
        if structured:
            env['SHRAMKO_TELEMETRY_JSON'] = '1'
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
    proc = reader = opentrack = None
    encoder_finished = False
    sent_at_sample = 0
    try:
        if getattr(args, 'require_eyepiece_info', False):
            info = require_video_receiver(sock)
            if structured:
                telemetry('receiver', **info)
        sock.sendall(ep.stream_msg(WIDTH, HEIGHT, fps))
        if args.headtrack:
            sock.sendall(ep.ctrl_msg(ep.EP_OP_HEADTRACK, 1))
        opentrack = OpentrackForwarder(args.opentrack_port)
        reader = threading.Thread(target=reader_loop, args=(sock, stats, opentrack, stop, args.on_goggles_log),
                                  daemon=True)
        reader.start()
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                stderr=None if native else subprocess.PIPE, bufsize=0,
                                creationflags=NO_WINDOW, env=env)
        splitter = AccessUnitSplitter()
        t0 = time.monotonic()
        last = t0
        confirmed = False
        while not stop.is_set():
            if native and not select.select([proc.stdout], [], [], 0.5)[0]:
                continue  # Check for a disconnected receiver even if capture goes quiet.
            chunk = proc.stdout.read(1 << 16)
            if chunk:
                units = splitter.feed(chunk)
            elif native:
                code = proc.wait(timeout=3)
                if code:
                    raise StreamError('macOS encoder exited with status %d; see stderr' % code)
                encoder_finished = True
                units = splitter.flush()
            else:
                break
            for au in units:
                key = is_idr(au)
                sock.sendall(ep.video_msg(au, int(time.monotonic() * 1e6), key))
                stats['sent'] += 1
                stats['keys'] += key
                stats['bytes'] += len(au)
            if not chunk:
                break
            now = time.monotonic()
            if not confirmed and stats['shown'] >= 30:
                confirmed = True
                args.on_picture(capture, encoder, fps, stats)
            if not confirmed and now - t0 > args.blind_seconds and stats['sent'] > fps * 3:
                result['reason'] = 'blind'
                break
            if now - last >= (1 if structured else 3):
                dt = now - last
                line = ("send %5.1f fps avg | %5.1f Mbit/s | keys %d | shown %d dropped %d decode %dus"
                        % (stats['sent'] / max(now - t0, 1e-6), stats['bytes'] * 8 / dt / 1e6, stats['keys'],
                           stats['shown'], stats['dropped'], stats['decode_us']))
                if structured:
                    telemetry('transport', elapsed_seconds=now - t0, sent=stats['sent'],
                              frame_reports=stats['shown'], dropped=stats['dropped'] if stats['shown'] else None,
                              send_fps=(stats['sent'] - sent_at_sample) / dt,
                              bitrate_mbps=stats['bytes'] * 8 / dt / 1e6)
                    sent_at_sample = stats['sent']
                else:
                    args.on_stats(line)
                stats['bytes'] = 0
                last = now
    except OSError as e:
        stats['lost'] = True
        result['err'] = str(e)
    finally:
        result['seconds'] = time.monotonic() - (locals().get('t0') or time.monotonic())
        try:
            if proc is not None and native:
                if proc.poll() is None:
                    proc.kill()
                try:
                    proc.wait(timeout=3)
                finally:
                    proc.stdout.close()
            elif proc is not None:
                proc.kill()
                try:
                    result['err'] = (result['err'] + ' ' +
                                     proc.stderr.read().decode('utf-8', 'replace').strip()[-800:]).strip()
                except OSError:
                    pass
        finally:
            if native and encoder_finished and reader is not None:
                try:
                    sock.shutdown(socket.SHUT_WR)
                except OSError:
                    pass
                reader.join(timeout=1)
            stop.set()
            try:
                if native:
                    sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass
            if native and reader is not None:
                reader.join(timeout=1)
            if native and opentrack is not None and opentrack.sock is not None:
                opentrack.sock.close()
    result['shown'], result['sent'] = stats['shown'], stats['sent']
    result['goggles_log'] = stats['goggles_log'][-12:]
    if stats['lost'] and not encoder_finished and result['reason'] != 'blind':
        result['reason'] = 'lost'
    return result


def run(args, log=print):
    """Keep the picture in the goggles: pick a working pipeline, restart it when capture stops."""
    capture = native_capture(args)
    if capture is not None:
        fps = args.fps or 60
        log('Streaming with %s (native VideoToolbox), %d frames per second.' % (capture, fps))
        result = session(args, None, capture, NATIVE_ENCODER, fps)
        if result['reason'] != 'ended' or not args.frames or result['sent'] != args.frames:
            raise StreamError('native session ended early (%s; %d frames sent)' % (result['reason'], result['sent']))
        return dict(sent=result['sent'], shown=result['shown'], sessions=1)
    ffmpeg = find_ffmpeg(args.ffmpeg)
    log('Choosing how to grab and encode the screen on this PC...')
    pipelines = working_pipelines(ffmpeg, args.source, args.display, args.encoder, args.capture, log=log)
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
            if r['reason'] == 'lost':
                raise GogglesLost('the goggles stopped answering (%s)' % (r['err'][:200] or 'connection closed'))
            if r['reason'] == 'blind':
                log('The goggles received %d frames but showed none with this encoder - trying the next one.'
                    % r['sent'])
                for line in r['goggles_log'][-4:]:
                    log('  [goggles] ' + line)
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
                      % (', '.join(tried) or 'none worked on this PC'))


def utf8_line_output():
    """Print any text (the goggles' log has arrows and such) and flush each line."""
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding='utf-8', errors='replace', line_buffering=True)
        except Exception:  # noqa: BLE001 - not a TextIOWrapper (embedded console, a tee, etc.)
            pass


def parse_args(argv=None):
    p = argparse.ArgumentParser(description='Stream the PC screen into DJI Goggles 3 (Eyepiece).')
    p.add_argument('--host', default='127.0.0.1')
    p.add_argument('--port', type=int, default=ep.EP_PORT)
    p.add_argument('--source', choices=('desktop', 'test'), default='desktop')
    p.add_argument('--display', type=int, default=0, help='monitor index (ddagrab on Windows, avfoundation screen on macOS)')
    p.add_argument('--zoom', type=float, default=1.0,
                   help='zoom into the centre of the screen so it looks bigger in the goggles '
                        '(1 = whole screen, 1.5 = 1.5x, 2 = half the screen filling the view)')
    p.add_argument('--fps', type=int, default=0, choices=(0, 60, 75, 90, 100, 120),
                   help='0 = automatic (100 on a graphics card encoder, 60 on the processor)')
    p.add_argument('--mbit', type=int, default=40)
    p.add_argument('--keyframe-seconds', type=int, default=1)
    p.add_argument('--frames', type=int, default=0, help='stop after N frames (testing)')
    p.add_argument('--headtrack', action='store_true', help='ask goggles for head pose')
    p.add_argument('--opentrack-port', type=int, default=4242, help='0 disables')
    p.add_argument('--encoder', choices=ALL_ENCODERS, default=os.environ.get('SHRAMKO_ENCODER') or None,
                   help='force one encoder instead of trying them in order')
    p.add_argument('--capture', choices=ALL_CAPTURES, default=os.environ.get('SHRAMKO_CAPTURE') or None,
                   help='force one screen grabber')
    p.add_argument('--blind-seconds', type=float, default=10.0,
                   help='give up on an encoder when the goggles show nothing for this long')
    p.add_argument('--ffmpeg')
    p.add_argument('--macos-helper', help='opt in to the native ScreenCaptureKit/VideoToolbox executable')
    p.add_argument('--macos-window', help='application or window title match for native desktop capture')
    p.add_argument('--require-eyepiece-info', action='store_true', help='verify Eyepiece INFO before sending STREAM')
    p.add_argument('--telemetry-json', action='store_true', help='emit newline-delimited JSON events on stderr')
    p.add_argument('--quiet', action='store_true')
    args = p.parse_args(argv)
    args.on_stats = print
    args.on_goggles_log = None if args.quiet else (lambda line: print('[goggles]', line))
    if args.macos_helper:
        args.on_picture = lambda _capture, _encoder, _fps, stats: print(
            'Eyepiece FRAME reports: %d' % stats['shown'])
    else:
        args.on_picture = lambda capture, encoder, fps, stats: print(
            'PICTURE IN GOGGLES: %d frames displayed (%s + %s, %d fps)' % (stats['shown'], capture, encoder, fps))
    return args


def stop_native(_signum, _frame):
    raise KeyboardInterrupt


def main(argv=None):
    utf8_line_output()
    args = parse_args(argv)
    previous = signal.signal(signal.SIGTERM, stop_native) if args.macos_helper else None
    try:
        total = run(args)
        if args.telemetry_json:
            telemetry('sender_complete', sent=total['sent'], frame_reports=total['shown'])
    except KeyboardInterrupt:
        if previous is None:
            raise
        raise SystemExit(130)
    except StreamError as error:
        if previous is None:
            raise
        if args.telemetry_json:
            telemetry('sender_error', message=str(error))
        raise SystemExit(str(error)) from None
    finally:
        if previous is not None:
            signal.signal(signal.SIGTERM, previous)
    summary = 'done: sent %d frames, Eyepiece FRAME reports %d' if args.macos_helper else (
        'done: sent %d frames, goggles displayed %d')
    print(summary % (total['sent'], total['shown']))


if __name__ == '__main__':
    main()
