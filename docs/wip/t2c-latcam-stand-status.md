# t2c latcam stand assembly — status

Branch `t2c-latcam-analyze` (worktree `C:/dev/ggl-wt/latcam-an`). No pattern window, no goggles, no adb.

- [x] 1. Merge `t2c-latcam` (gopro.py, README, test); gopro.py module interface for run.py
      (set_mode/start/stop/download_newest/restore, rehearse CLI); 2.7K chosen (decode 4.6 s for a
      2.89 s clip = 1.6 x real time).
- [ ] 2. Eye-safe pattern.py (large-area changes <= 3/s; staircase decision), synth + tests prove recovery.
- [ ] 3. Full latcam tests, `run.py --dry-run`, camera-only rehearsal (4 s, restore, analyzer refuses).

## Cost notes
