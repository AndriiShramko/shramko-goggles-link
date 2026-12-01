# t2c latcam stand assembly — status

Branch `t2c-latcam-analyze` (worktree `C:/dev/ggl-wt/latcam-an`). No pattern window, no goggles, no adb.

- [x] 1. Merge `t2c-latcam` (gopro.py, README, test); gopro.py module interface for run.py
      (set_mode/start/stop/download_newest/restore, rehearse CLI); 2.7K chosen (decode 4.6 s for a
      2.89 s clip = 1.6 x real time).
- [x] 2. Eye-safe pattern.py: holds >= 340 ms (<= 3 changes in any 1 s, check_safe before any window),
      Escape polled every 10 ms, window closed in finally. Staircase left out: a quarter window at linear
      0.80..1.00 is not separable in the eyepiece (synth). Delay recovery on synth: |err p50| <= 0.19 ms,
      per-edge |err| p95 <= 0.51 ms (6 clips). Older logs with a staircase: still counted (test).
- [x] 3. latcam tests 16 passed (141 s); `run.py --dry-run` ok. Rehearsal (`gopro.py rehearse --seconds 4`,
      saved file U:/Temp/goggles-video/latcam/saved/): camera took all of 2.7K/240, lens linear,
      Hypersmooth off, shutter 1/240 (145=18), ISO min=max 400 (2/2), WB 5500K (115=2); clip
      GX013468.MP4 (990 frames, 239.76 fps, 2704x1520) downloaded; all settings equal the originals
      after restore. First rehearsal found a bug: shutter back to Auto reset ISO to 9/9, restore
      failed; ISO put back by hand, restore now sets the shutter first (+ one retry round, test).
      Analyzer on the clip: REFUSED no_pattern (best correlation 0.47) with a log fitting the clip,
      clip_short with the full SHORT log; decode 6.2-8.4 s for 4.13 s (1.5-2.0 x real time).
- [x] 4. First live measurement on 1.3.0 (01.12.2026, runs U:/Temp/goggles-video/latcam/runs/run-01..08,
      program log run-20261201-192632.log). Live runs found four analyzer bugs, fixed with tests and negative
      controls (8478f31, e0c1729, cfad969, 6ec976a): Path in the JSON report; goggles light spilled on the
      desk touching the monitor-lit desk (regions_touch) and read as camera shake (2.71 -> 0.087 blocks
      rms); stray early shelf blocks taken as the monitor (run-03 crash, run-05); two shelf blocks taken
      as the eyepiece (run-07). All 8 clips re-analyzed with 6ec976a: all accepted, p50 107.0..114.9 ms;
      the three in a row 06/07/08: 114.7 / 114.9 / 113.2 ms (p95 128.4 / 129.7 / 125.0). latcam tests 20 passed.
      Note: 1.3.0 with `--goggles Goggles3-<bus serial>` never finds the goggles (adb serial differs);
      Ctrl+C did not reach the program started from the agent shell (inherited Ctrl+C-ignore flag);
      quit by closing its console window. Next time clear the flag (SetConsoleCtrlHandler(None, False))
      in the launcher before starting the program.

## Cost notes

- Most turns: reading analyze/synth/pattern to judge the staircase and the first rehearsal's restore
  failure (ISO reset by shutter). Cheaper: a camera note that settings interact (145 resets 13/102), and
  a stated eye-safety rule in the analyzer lane's plan before the pattern was designed.
- Live stage: most turns went to analyzer region bugs found one live run at a time (each re-analysis
  2.5 min). Cheaper: a diagnostic lag map (block x lag) saved by analyze.py on every run, so all region
  failures show up on the first clip; and a launcher in tools/ that starts the program with Ctrl+C enabled.
