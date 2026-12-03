"""Load the NVIDIA GPU shader cores (stand-in for a simulator) and print GPU load and temperature once a second.

Usage: python scripts/gpuload.py [seconds=60] [--ffmpeg PATH] [--device NAME] [--no-load] [--stop-at-c N]

The load is a libplacebo EWA upscale to 8K on the NVIDIA Vulkan device (measured on the RTX 3070 Laptop:
86 % GPU, 80 C, P0). Output: one CSV row per second `t_s,gpu_pct,temp_c,clock_mhz,power_w` read from
nvidia-smi (empty fields when unreadable). `--no-load` only logs (idle rows). `--stop-at-c N` ends the
load early once the temperature reaches N. Needs an ffmpeg build with libplacebo and Vulkan (the "full" build; the "essentials" build fails with
"Device creation failed"): pass it with --ffmpeg. Our own tool: does not touch goggles, USB or adb.
"""
import argparse
import shutil
import subprocess
import sys
import time

QUERY = 'utilization.gpu,temperature.gpu,clocks.sm,power.draw'


def smi(exe, index=None):
    """One reading as 4 strings, or None."""
    cmd = [exe, '--query-gpu=name,' + QUERY, '--format=csv,noheader,nounits']
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    rows = [r.strip() for r in out.splitlines() if r.strip()]
    if not rows:
        return None
    return [c.strip() for c in rows[0].split(',')]


def load_command(ff, device, secs):
    hw = 'vulkan=vk:' + device if device else 'vulkan=vk'
    return [ff, '-hide_banner', '-loglevel', 'error',
            '-init_hw_device', hw, '-filter_hw_device', 'vk',
            '-f', 'lavfi', '-i', 'color=gray:s=1920x1080:r=1000',
            '-vf', 'libplacebo=w=7680:h=4320:upscaler=ewa_lanczossharp:downscaler=ewa_lanczossharp:format=yuv420p',
            '-t', str(secs), '-f', 'null', '-']


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('seconds', nargs='?', type=float, default=60)
    ap.add_argument('--ffmpeg', default=shutil.which('ffmpeg') or 'ffmpeg')
    ap.add_argument('--device', default=None, help='Vulkan device name (default: the NVIDIA name from nvidia-smi)')
    ap.add_argument('--no-load', action='store_true')
    ap.add_argument('--stop-at-c', type=int, default=0)
    a = ap.parse_args(argv)
    exe = shutil.which('nvidia-smi')
    first = smi(exe) if exe else None
    if first is None:
        print('# nvidia-smi not readable: temperatures empty', file=sys.stderr)
    device = a.device or (first[0] if first else None)
    proc = None
    if not a.no_load:
        proc = subprocess.Popen(load_command(a.ffmpeg, device, a.seconds))
    print('t_s,gpu_pct,temp_c,clock_mhz,power_w', flush=True)
    t0 = time.monotonic()
    try:
        while time.monotonic() - t0 < a.seconds:
            r = smi(exe) if exe else None
            vals = r[1:5] if r else ['', '', '', '']
            print('%d,%s' % (round(time.monotonic() - t0), ','.join(vals)), flush=True)
            if a.stop_at_c and vals[1].isdigit() and int(vals[1]) >= a.stop_at_c:
                print('# stop: %s C reached' % vals[1], file=sys.stderr)
                break
            if proc is not None and proc.poll() is not None:
                break
            time.sleep(max(0.0, 1 - ((time.monotonic() - t0) % 1)))
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()
    return 0


if __name__ == '__main__':
    sys.exit(main())
