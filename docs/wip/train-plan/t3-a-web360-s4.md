# T3 web360 stage 4: `--web360` wired into the sender, the launcher and the spec

Worker file of lane `t3-a-web360`, stage 4 only (branch `t3-a-web360-s4`, cut from the lane at `6415a1f`). Plan,
lead decisions and the "Stage 4 contract": `docs/wip/train-plan/t3-a-web360.md`. Nothing new goes to the goggles.

## Status
- [x] 1. Sender `eyepiece-pc/eyepiece_pc.py` (every block starts with `# web360:`): options `--web360[=deovr|youtube|URL]`
  (bare = deovr), `--web360-fov` (default 70, limits 20-120 = `web360.session.VIEW_LIMITS`), `--web360-hook=on|off`
  (off -> `Web360Session(direct=False)`: the constructor already takes it, no request to stage 3 needed). Refusals in
  `parse_args` via `web360_check` (wrong start, `--play360` with it, view out of range, no Chrome/Edge); the launcher's
  `sender_args` turns them into "...: nothing was started" before any goggles step. `--web360` sets `headtrack`.
  Life: `web360_prepare` (start of `run()`) wraps `on_picture` (first confirmed picture opens the browser once; every
  later picture hands over the newest `stats` for the pose) and `on_stats` (closed window -> one line, close on a side
  thread, the stream goes on). `run()` closes the browser after the goggles' `on_stop` on every end except
  `GogglesLost` (the launcher reconnects with the same args); the sender's `main()` and the launcher's `finally` close it
  then; an `atexit` belt closes any session left. Monitor rectangle from autotune's analysis in `_run`
  (`web360_monitor_rect`). No line inside the streaming loop (`session`, `_stream_one`) was changed.
  Tests `tests/test_web360_wiring.py`: 21 passed; NEG vs 6415a1f: NEG OK (21 errors on the old sender). Existing
  `test_play360_args`, `test_sender_wiring`, `test_sender_wiring_w2`, `test_sender_options`, `test_start_notice`: 70 passed.
- [ ] 2. Launcher pass-through and help text
- [ ] 3. Spec hiddenimports
- [ ] 4. Launcher tests, spec test

## Not verified
- DPI scaling of the monitor rectangle (DXGI units); `--display N` without `--monitor` takes adapter 0's output N.
- Nothing run with a real browser or goggles (RULE 2): not confirmed on goggles.

## Cost notes
