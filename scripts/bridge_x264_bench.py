"""Lane 186-bridge-x264: the largest frame, the time per picture and the processor use of the Goggles 2 / Integra path's
libx264 step (orchestrator/bridge_goggles2.py x264_encoder_args). Windows, offline: nothing is sent to any device.

    python scripts/bridge_x264_bench.py --ffmpeg C:/path/ffmpeg.exe sizes            # hard content, 3600 pictures each
    python scripts/bridge_x264_bench.py --ffmpeg C:/path/ffmpeg.exe time --load 4    # paced at the frame rate, pinned
    python scripts/bridge_x264_bench.py --ffmpeg C:/path/ffmpeg.exe screen           # the session's own command
    python scripts/bridge_x264_bench.py --ffmpeg C:/path/ffmpeg.exe time --encoder nvenc --fps 100   # NVENC as on Integra

The pictures are generated (scrolling text, noise, a cut
between both at every picture, testsrc2); the text is drawn once into a tall picture that scrolls 11 rows a picture. The stream
is read as goggles-bridge reads it: AVI on a pipe, one frame per chunk, filler removed. `time` writes one picture at a
time at the frame rate and takes the time until its frame is out; ffmpeg runs on the first --cores processor cores
(two logical processors each) and --load busy loops run on the same ones, as a stand-in for a simulator. `screen` runs
the command of a session (ddagrab of this screen, download, colour conversion, libx264); its frames are only counted.
"""
import argparse
import ctypes
import json
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))
sys.path.insert(0, str(ROOT))

import bridge_goggles2 as bridge  # noqa: E402

WIDTH, HEIGHT = 1920, 1080
PICTURE = WIDTH * HEIGHT * 3 // 2                 # nv12
TAIL = ['-bsf:v', 'filter_units=remove_types=12', '-thread_queue_size', '1', '-f', 'avi', 'pipe:1']   # goggles-bridge's
BURN = 'import sys, time; end = time.time() + float(sys.argv[1])\nwhile time.time() < end: pass'   # ends by itself


TALL = 16000                                      # rows of the drawn text


def escaped(path):
    return str(path).replace('\\', '/').replace(':', '\\:')


def tall_text(ffmpeg, text_file, folder):
    """`text_file` drawn once into a picture TALL rows high (kept in `folder`)."""
    png = Path(folder) / 'tall-text.png'
    if not png.is_file():
        subprocess.run([ffmpeg, '-hide_banner', '-nostdin', '-loglevel', 'error', '-f', 'lavfi', '-i',
                        "color=c=0x101418:s=%dx%d,drawtext=fontfile='C\\:/Windows/Fonts/consola.ttf':textfile='%s':"
                        "fontsize=15:fontcolor=white:expansion=none:x=8:y=4" % (WIDTH, TALL, escaped(text_file)),
                        '-frames:v', '1', '-y', str(png)], check=True)
    return png


def content_graph(name, png, rate):
    """The lavfi graph of one kind of picture; `png` is tall_text()."""
    size = '%dx%d' % (WIDTH, HEIGHT)
    text = ("movie='%s',loop=loop=-1:size=1:start=0,setpts=N/(%d*TB),fps=%d,crop=%d:%d:0:'mod(n*11,ih-%d)',format=yuv420p"
            % (escaped(png), rate, rate, WIDTH, HEIGHT, HEIGHT))
    noise = 'color=c=gray:s=%s:r=%d,noise=alls=100:allf=t+u' % (size, rate)
    return {'text': text, 'noise': noise, 'easy': 'testsrc2=s=%s:r=%d' % (size, rate),
            'cuts': "%s[a];%s[b];[a][b]overlay=enable='mod(n,2)'" % (text, noise)}[name] + ',format=nv12'


def avi_frames(read):
    """goggles-bridge's own splitter on `read(n)`: the frames as the session gets them."""
    up = bridge.load_upstream()
    module = sys.modules[up.engine.__name__]
    stream = module.AviPacketStream()
    while True:
        data = read(16384)
        if not data:
            return
        yield from stream.feed(data)


def nal_types(frame):
    """The NAL unit types of one Annex B frame."""
    out, i = [], frame.find(b'\x00\x00\x01')
    while i >= 0 and i + 3 < len(frame):
        out.append(frame[i + 3] & 31)
        i = frame.find(b'\x00\x00\x01', i + 3)
    return out


def encoder(opts):
    """libx264 as the bridge runs it (plus --more x264 options), or --encoder nvenc: the encoder part of the NVENC command
    of the Integra path (goggles-bridge's, edited by bridge_command) at --fps, its own bitrate."""
    if opts.encoder == 'nvenc':
        up = bridge.load_upstream()
        s = up.engine.BridgeSettings(Path('x.dll'), Path(opts.ffmpeg), fps=opts.fps, capture='ddagrab', encoder='nvenc')
        cmd = [str(c) for c in bridge.bridge_command(up.engine.encoder_command(s), s, 'new')]
        return cmd[cmd.index('-c:v'):cmd.index('-bsf:v')]
    args = bridge.x264_encoder_args(opts.fps, opts.mbit, preset=opts.preset, threads=opts.threads)
    if opts.more:
        args[args.index('-x264-params') + 1] += ':' + opts.more
    return args


def label(opts):
    return dict(encoder=opts.encoder, preset=opts.preset, threads=opts.threads, more=opts.more) \
        if opts.encoder != 'nvenc' else dict(encoder='nvenc')


def sizes(opts, png):
    rows = []
    for name in opts.content:
        cmd = [opts.ffmpeg, '-hide_banner', '-nostdin', '-loglevel', 'error', '-f', 'lavfi',
               '-i', content_graph(name, png, opts.fps), '-frames:v', str(opts.pictures)] + encoder(opts) + TAIL
        t0 = time.perf_counter()
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=0)
        got, keys, slices_key, slices_p = [], [], {}, {}
        for frame in avi_frames(proc.stdout.read):
            types = nal_types(frame)
            got.append(len(frame))
            n, seen = sum(t in (1, 5) for t in types), slices_key if 5 in types else slices_p
            seen[n] = seen.get(n, 0) + 1
            if 5 in types:
                keys.append(len(got) - 1)
        proc.wait()
        rows.append(dict(content=name, **label(opts), pictures=len(got), largest=max(got),
                         largest_key=max(got[k] for k in keys), mean=round(sum(got) / len(got)),
                         over_limit=sum(n > bridge.MAX_FRAME_BYTES for n in got),
                         mbit=round(sum(got) * 8 * opts.fps / len(got) / 1e6, 1), keys=len(keys), first_keys=keys[:5],
                         slices_key=slices_key, slices_p=slices_p, s=round(time.perf_counter() - t0), exit=proc.returncode))
        print(json.dumps(rows[-1]), flush=True)
    return rows


def pin(proc, cores):
    """`proc` on the first `cores` cores (two logical processors each)."""
    mask = ctypes.c_size_t((1 << (2 * cores)) - 1)
    if not ctypes.windll.kernel32.SetProcessAffinityMask(ctypes.c_void_p(int(proc._handle)), mask):
        raise OSError('SetProcessAffinityMask failed')


def cpu_seconds(proc):
    """User + kernel time of `proc` in seconds."""
    t = [ctypes.c_ulonglong() for _ in range(4)]
    ctypes.windll.kernel32.GetProcessTimes(ctypes.c_void_p(int(proc._handle)), *(ctypes.byref(x) for x in t))
    return (t[2].value + t[3].value) / 1e7


def timed(opts, png, folder):
    for name in opts.content:
        raw = folder / ('%s.nv12' % name)
        if not raw.is_file():
            subprocess.run([opts.ffmpeg, '-hide_banner', '-nostdin', '-loglevel', 'error', '-f', 'lavfi', '-i',
                            content_graph(name, png, 60), '-frames:v', '120', '-f', 'rawvideo', str(raw)],
                           check=True)
        data = raw.read_bytes()
        pictures = [data[k:k + PICTURE] for k in range(0, len(data), PICTURE)]
        burners = [subprocess.Popen([sys.executable, '-c', BURN, str(opts.pictures / opts.fps + 20)]) for _ in range(opts.load)]
        cmd = [opts.ffmpeg, '-hide_banner', '-loglevel', 'error', '-f', 'rawvideo', '-pixel_format', 'nv12',
               '-video_size', '%dx%d' % (WIDTH, HEIGHT), '-framerate', str(opts.fps), '-probesize', '32',
               '-analyzeduration', '0', '-i', 'pipe:0'] + encoder(opts) + TAIL
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
        try:
            for p in burners + [proc]:
                pin(p, opts.cores)
            done, sent = [], []

            def reader():
                for frame in avi_frames(proc.stdout.read):
                    done.append((time.perf_counter(), len(frame)))
            thread = threading.Thread(target=reader, daemon=True)
            thread.start()
            t0, late = time.perf_counter() + 0.2, 0
            for n in range(opts.pictures):
                due = t0 + n / opts.fps
                while time.perf_counter() < due:
                    time.sleep(0.0005)
                late += time.perf_counter() > due + 1 / opts.fps
                proc.stdin.write(pictures[n % len(pictures)])
                sent.append(time.perf_counter())
            wall, cpu = time.perf_counter() - t0, cpu_seconds(proc)
            proc.stdin.close()
            thread.join(30)
            proc.wait(30)
        finally:
            for p in burners + [proc]:
                if p.poll() is None:
                    p.kill()
        skip = opts.fps                          # the first second: start of the encoder
        ms = sorted((d[0] - s) * 1000 for d, s in list(zip(done, sent))[skip:])
        print(json.dumps(dict(content=name, **label(opts), fps=opts.fps, mbit=opts.mbit,
                              cores=opts.cores, load=opts.load, pictures=len(done), late=late,
                              ms_p50=round(ms[len(ms) // 2], 1), ms_p95=round(ms[int(len(ms) * .95)], 1),
                              ms_max=round(ms[-1], 1), cpu_ms_per_picture=round(cpu * 1000 / len(sent), 1),
                              cores_used=round(cpu / wall, 2), largest=max(d[1] for d in done))), flush=True)


def screen(opts):
    up = bridge.load_upstream()
    settings = bridge.x264_settings(up, {}, Path('x.dll'), Path(opts.ffmpeg), 'ddagrab')
    cmd = [str(c) for c in bridge.bridge_command(up.engine.encoder_command(settings), settings, 'new')]
    cmd[cmd.index('-c:v'):cmd.index('-bsf:v')] = encoder(opts)       # --preset, --threads, --more
    burners = [subprocess.Popen([sys.executable, '-c', BURN, str(opts.pictures / opts.fps + 20)]) for _ in range(opts.load)]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
    try:
        for p in burners + [proc]:
            pin(p, opts.cores)
        got, t0, cpu0 = [], None, 0
        for frame in avi_frames(proc.stdout.read):
            got.append(len(frame))
            if len(got) == settings.fps:              # after the first second
                t0, cpu0 = time.perf_counter(), cpu_seconds(proc)
            if len(got) == opts.pictures:
                break
        wall, cpu, n = time.perf_counter() - t0, cpu_seconds(proc) - cpu0, len(got) - settings.fps
    finally:
        for p in burners + [proc]:
            p.kill()
    print(json.dumps(dict(content='screen', **label(opts), load=opts.load, cores=opts.cores, pictures=n, fps=round(n / wall, 1),
                          cpu_ms_per_picture=round(cpu * 1000 / n, 1), cores_used=round(cpu / wall, 2), largest=max(got))))


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    p.add_argument('what', choices=('sizes', 'time', 'screen'))
    p.add_argument('--ffmpeg', required=True)
    p.add_argument('--content', nargs='+', default=['text', 'noise', 'cuts', 'easy'])
    p.add_argument('--fps', type=int, default=bridge.X264_FPS)
    p.add_argument('--mbit', type=int, default=bridge.X264_MBPS)
    p.add_argument('--preset', default=bridge.X264_PRESET)
    p.add_argument('--threads', type=int, default=bridge.X264_THREADS)
    p.add_argument('--pictures', type=int, default=3600)
    p.add_argument('--cores', type=int, default=4)
    p.add_argument('--load', type=int, default=0)
    p.add_argument('--folder', help='where the generated pictures are kept between runs (default: deleted after it)')
    p.add_argument('--more', default='', help='more x264 options, e.g. 8x8dct=1')
    p.add_argument('--encoder', choices=('libx264', 'nvenc'), default='libx264')
    opts = p.parse_args()
    text_file = ROOT / 'orchestrator' / 'bridge_goggles2.py'
    if opts.what == 'screen':
        return screen(opts)
    with tempfile.TemporaryDirectory() as d:
        folder = Path(opts.folder or d)
        folder.mkdir(parents=True, exist_ok=True)
        png = tall_text(opts.ffmpeg, text_file, folder)
        if opts.what == 'sizes':
            sizes(opts, png)
        else:
            timed(opts, png, folder)


if __name__ == '__main__':
    main()
