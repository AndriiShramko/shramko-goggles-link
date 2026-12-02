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
import os
import select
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
from annexb import AccessUnitSplitter, is_idr  # noqa: E402
from _paths import bundled_exe  # noqa: E402

WIDTH, HEIGHT = 1920, 1080
IS_MAC = sys.platform == 'darwin'
ALL_ENCODERS = ['h264_nvenc', 'h264_amf', 'h264_qsv', 'h264_videotoolbox', 'libx264']
ALL_CAPTURES = ['ddagrab', 'gdigrab', 'sck', 'avfoundation']
# macOS: Apple's hardware encoder (VideoToolbox) first, then the processor. Screen via AVFoundation.
ENCODERS = ['h264_videotoolbox', 'libx264'] if IS_MAC else ['h264_nvenc', 'h264_amf', 'h264_qsv', 'libx264']
ENCODER_NAMES = {'h264_nvenc': 'NVIDIA', 'h264_amf': 'AMD', 'h264_qsv': 'Intel',
                 'h264_videotoolbox': 'Apple VideoToolbox', 'libx264': 'processor (x264)'}


def find_sck():
    """The ScreenCaptureKit helper (mac/build_sck.sh): grabs + encodes with less latency than
    ffmpeg's avfoundation. None if it isn't built."""
    for c in (os.environ.get('SHRAMKO_SCK', ''),
              str(Path(__file__).resolve().parent.parent / 'mac' / 'bin' / 'sck-h264')):
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


# macOS: the ScreenCaptureKit helper first (if built), then ffmpeg's avfoundation as the fallback.
CAPTURES = ((['sck'] if find_sck() else []) + ['avfoundation']) if IS_MAC else ['ddagrab', 'gdigrab']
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
                    encoder='h264_nvenc', capture='ddagrab', out='pipe:1', zoom=1.0,
                    scale_flags='bicubic'):
    """Full ffmpeg command: grab the screen, fit it into 1920x1080, encode, write raw H.264."""
    if capture == 'sck' and source != 'test':
        # ScreenCaptureKit helper: does grab + scale + VideoToolbox encode itself, Annex-B to stdout
        return [find_sck() or 'sck-h264', '--display', str(display), '--fps', str(fps), '--mbit', str(mbit),
                '--keyint', str(keyframe_s), '--zoom', '%g' % zoom, '--frames', str(frames)]
    # zoom > 1 crops a centred region (W/zoom x H/zoom) and scales it back up to fill the
    # goggles, so the Mac's screen looks bigger inside them. zoom = 1 is the whole screen.
    crop = '' if zoom <= 1.0 else 'crop=iw/%g:ih/%g,' % (zoom, zoom)
    fit = (crop + 'scale=%d:%d:force_original_aspect_ratio=decrease:flags=%s,'
           'pad=%d:%d:(ow-iw)/2:(oh-ih)/2,format=nv12' % (WIDTH, HEIGHT, scale_flags, WIDTH, HEIGHT))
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
        for encoder in (['h264_videotoolbox'] if capture == 'sck' else encoders):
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
                # pts is our own send time (time.monotonic in us), echoed back when shown:
                # now - pts = Mac send -> goggles display (+ the tiny trip back over USB)
                lat = stats['lat']
                lat['total'].append(time.monotonic() * 1e6 - fr['pts'])
                if fr['t_shown'] and fr['t_recv'] and fr['t_shown'] >= fr['t_recv']:
                    lat['goggles'].append(fr['t_shown'] - fr['t_recv'])
                lat['queue'].append(fr['queue_depth'])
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
    cmd = encoder_command(ffmpeg, args.source, fps, args.mbit, args.display, args.keyframe_seconds,
                          frames=args.frames, encoder=encoder, capture=capture,
                          zoom=getattr(args, 'zoom', 1.0),
                          scale_flags='fast_bilinear' if args.low_latency else 'bicubic')
    # Low latency: the splitter only knows a frame is complete when the NEXT frame's AUD
    # arrives, i.e. every frame waits one frame period (10 ms at 100 fps). ffmpeg writes each
    # frame in one go, so a short pause on the pipe also means "frame complete": send it then.
    # the sck helper always writes one whole frame per write(), so it gets this unconditionally
    idle_flush = os.name == 'posix' and (args.low_latency or capture == 'sck')
    try:
        sock = socket.create_connection((args.host, args.port), timeout=10)
    except OSError as e:
        raise GogglesLost('cannot reach the receiver in the goggles (%s)' % e)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    sock.settimeout(None)
    stats = dict(sent=0, keys=0, bytes=0, shown=0, dropped=0, decode_us=0, pose=None, info=None,
                 goggles_log=[], lost=False, lat=dict(total=[], goggles=[], queue=[]))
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
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0,
                                creationflags=NO_WINDOW)
        splitter = AccessUnitSplitter()
        t0 = time.monotonic()
        last = t0
        confirmed = False
        while not stop.is_set():
            chunk = proc.stdout.read(1 << 16)
            if not chunk:
                break
            aus = splitter.feed(chunk)
            if idle_flush and not select.select([proc.stdout], [], [], 0.002)[0]:
                aus += splitter.flush()
            for au in aus:
                key = is_idr(au)
                sock.sendall(ep.video_msg(au, int(time.monotonic() * 1e6), key))
                stats['sent'] += 1
                stats['keys'] += key
                stats['bytes'] += len(au)
            now = time.monotonic()
            if not confirmed and stats['shown'] >= 30:
                confirmed = True
                args.on_picture(capture, encoder, fps, stats)
            if not confirmed and now - t0 > args.blind_seconds and stats['sent'] > fps * 3:
                result['reason'] = 'blind'
                break
            if now - last >= 3:
                dt = now - last
                line = ("send %5.1f fps avg | %5.1f Mbit/s | keys %d | shown %d dropped %d decode %dus"
                        % (stats['sent'] / max(now - t0, 1e-6), stats['bytes'] * 8 / dt / 1e6, stats['keys'],
                           stats['shown'], stats['dropped'], stats['decode_us']))
                lat = stats['lat']
                if lat['total']:
                    tot = sorted(lat['total'])
                    line += ('\n  latency Mac->goggles screen: median %.1f ms, p95 %.1f ms | inside goggles '
                             '(recv->shown) median %s | goggles queue max %d'
                             % (tot[len(tot) // 2] / 1000, tot[int(len(tot) * .95)] / 1000,
                                ('%.1f ms' % (sorted(lat['goggles'])[len(lat['goggles']) // 2] / 1000))
                                if lat['goggles'] else 'n/a', max(lat['queue'] or [0])))
                    stats['lat'] = dict(total=[], goggles=[], queue=[])
                args.on_stats(line)
                stats['bytes'] = 0
                last = now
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
    p.add_argument('--low-latency', action='store_true',
                   default=os.environ.get('SHRAMKO_LOW_LATENCY', '') not in ('', '0'),
                   help='send each frame as soon as ffmpeg writes it (-1 frame of delay) and use '
                        'a faster scaler; also SHRAMKO_LOW_LATENCY=1')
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
