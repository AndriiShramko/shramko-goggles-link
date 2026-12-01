# t2c latcam stand assembly — status

Branch `t2c-latcam-analyze` (worktree `C:/dev/ggl-wt/latcam-an`). No pattern window, no goggles, no adb.

- [x] 1. Merge `t2c-latcam` (gopro.py, README, test); gopro.py module interface for run.py
      (set_mode/start/stop/download_newest/restore, rehearse CLI); 2.7K chosen (decode 4.6 s for a
      2.89 s clip = 1.6 x real time).
- [x] 2. Eye-safe pattern.py: holds >= 340 ms (<= 3 changes in any 1 s, check_safe before any window),
      Escape polled every 10 ms, window closed in finally. Staircase left out: a quarter window at linear
      0.80..1.00 is not separable in the eyepiece (synth). Delay recovery on synth: |err p50| <= 0.19 ms,
      per-edge |err| p95 <= 0.51 ms (6 clips). Older logs with a staircase: still counted (test).
- [ ] 3. Full latcam tests, `run.py --dry-run`, camera-only rehearsal (4 s, restore, analyzer refuses).

## Cost notes
