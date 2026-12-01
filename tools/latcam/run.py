"""One live run of the camera latency stand: record the pattern with the GoPro, analyze, report.

Part of Shramko Goggles Link (AGPL-3.0-or-later).

Interface this file expects from tools/latcam/gopro.py (owned by the camera lane, not this file):

    saved = gopro.set_mode(fps=240, resolution='2.7k', lens='linear', shutter='1/240')
        Put the camera in the recording mode; return an opaque dict of the settings it changed.
    gopro.start()                     start recording (returns when the camera confirms)
    gopro.stop()                      stop recording (returns when the file is closed)
    path = gopro.download_newest(dest_dir)
        Copy the newest clip to dest_dir and return its local path.
    gopro.restore(saved)              put back the settings set_mode changed (always called)

Why these settings: 240 fps gives 4.2 ms per frame. A shutter of 1/240 (360 degrees) makes every
edge a ramp of at least one frame, so the 50 % crossing interpolates linearly (shorter exposures leave
up to +-(frame - exposure)/2 per edge; see analyze.py). Linear lens keeps the screen rectangular.
Exposure and white balance locked, so the brightness does not drift during the pattern.
2.7K rather than 1080: analyze.decode of a 2.89 s 2.7K/240 clip (GX013466) took 4.6 s on the laptop
(1.6 x real time, 01.12.2026), so a ~45 s run decodes in about a minute; 1080 stays as a fallback.

Order of one run (the analyzer finds both regions itself every run, so the camera and the goggles may
be moved between runs, never during one):
  1. set_mode, start; wait `--pre-s` so the camera is recording before the first change;
  2. pattern.py plays full screen (~40 s; the goggles must be showing the PC screen);
  3. wait `--post-s` (covers the goggles delay), stop, download the newest clip, restore (finally);
  4. analyze.py -> <run dir>/report.json and regions.png; exit 0 measured, 2 refused (reason + hint).

`--analyze-only CLIP PATTERN_JSON` re-analyzes a recorded run without the camera and without a window.
`--dry-run` prints the steps and touches nothing.
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze  # noqa: E402
import pattern  # noqa: E402


def live(run_dir, seed=None, short=False, pre_s=2.0, post_s=2.5, mode=None):
    import gopro  # provided by the camera lane; see the interface above
    os.makedirs(run_dir, exist_ok=True)
    mode = mode or {'fps': 240, 'resolution': '2.7k', 'lens': 'linear', 'shutter': '1/240'}
    saved = gopro.set_mode(**mode)
    try:
        gopro.start()
        try:
            time.sleep(pre_s)
            log = os.path.join(run_dir, 'pattern.json')
            pattern.run_pattern(log, seed, pattern.SHORT if short else pattern.DEFAULTS)
            time.sleep(post_s)
        finally:
            gopro.stop()
        clip = str(gopro.download_newest(run_dir))   # gopro returns a Path; the report is JSON
    finally:
        gopro.restore(saved)
    return clip, log


def main(argv=None):
    ap = argparse.ArgumentParser(description='camera latency stand: one run')
    ap.add_argument('--run-dir', required=True)
    ap.add_argument('--seed', type=int)
    ap.add_argument('--short', action='store_true', help='~20 s pattern instead of ~40 s')
    ap.add_argument('--readout-ms', type=float, default=analyze.OPTS['readout_ms'])
    ap.add_argument('--analyze-only', nargs=2, metavar=('CLIP', 'PATTERN_JSON'))
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args(argv)
    if a.dry_run:
        print('would: gopro.set_mode(240 fps, 2.7k, linear, 1/240, ISO 400 locked, WB 5500K); gopro.start(); wait 2 s; '
              'pattern.py full screen -> %s/pattern.json; wait 2.5 s; gopro.stop(); '
              'gopro.download_newest(%s); gopro.restore(); analyze -> %s/report.json, regions.png'
              % (a.run_dir, a.run_dir, a.run_dir))
        return 0
    if a.analyze_only:
        clip, log = a.analyze_only
    else:
        clip, log = live(a.run_dir, a.seed, a.short)
    rep = analyze.analyze(clip, log, a.run_dir, readout_ms=a.readout_ms)
    print(rep['summary'])
    return 0 if rep['ok'] else 2


if __name__ == '__main__':
    sys.exit(main())
