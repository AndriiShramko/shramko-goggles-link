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
- [ ] Next stage: first live run with the pattern window (needs the owner, the goggles program).

## Cost notes

- Most turns: reading analyze/synth/pattern to judge the staircase and the first rehearsal's restore
  failure (ISO reset by shutter). Cheaper: a camera note that settings interact (145 resets 13/102), and
  a stated eye-safety rule in the analyzer lane's plan before the pattern was designed.
