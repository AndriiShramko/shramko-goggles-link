"""Live check of lane 186-queue-freeze: holds OUR sender's ffmpeg for a moment, so its next pictures come as one burst.

  python -X utf8 tests/u186_hold.py [--ms 60] [--every 10] [--minutes 5]

Only an ffmpeg whose parent process runs shramko_goggles_link.py or deploy_goggles3.py, or is the installed program
(ShramkoGogglesLink-Setup-<version>.exe), is touched; none or more than one: it stops and touches nothing. The process is always let go again. Developer tool, needs psutil (as tools/latprobe).
"""
import argparse
import sys
import time

import psutil

OURS = ('shramko_goggles_link.py', 'deploy_goggles3.py')
OURS_EXE = 'shramkogoggleslink'         # packaging/ShramkoGogglesLink-Setup.spec NAME, without the version


def our_ffmpeg():
    found = []
    for p in psutil.process_iter(['name']):
        if (p.info['name'] or '').lower() not in ('ffmpeg.exe', 'ffmpeg'):
            continue
        try:
            parent = p.parent()
            if parent is not None and (parent.name().lower().startswith(OURS_EXE)
                                       or any(name in arg for arg in parent.cmdline() for name in OURS)):
                found.append(p)
        except psutil.Error:
            continue
    return found


def hold(process, seconds):
    """-> how long it really stood, in s."""
    t = time.perf_counter()
    process.suspend()
    try:
        time.sleep(seconds)
    finally:
        process.resume()
    return time.perf_counter() - t


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--ms', type=float, default=60)
    p.add_argument('--every', type=float, default=10)
    p.add_argument('--minutes', type=float, default=5)
    a = p.parse_args()
    end = time.monotonic() + a.minutes * 60
    while time.monotonic() < end:
        found = our_ffmpeg()                       # again each time: a step restart starts a new one
        if len(found) != 1:
            sys.exit('%d ffmpeg of ours found, need exactly one: nothing held' % len(found))
        print('%s held %.0f ms' % (time.strftime('%H:%M:%S'), 1e3 * hold(found[0], a.ms / 1e3)), flush=True)
        time.sleep(a.every)


if __name__ == '__main__':
    main()
