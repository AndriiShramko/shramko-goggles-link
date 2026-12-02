# fix-x264-args (issue #48)

## Status

- [x] 1. Read: x264 branch is the fallback and first choice without a hardware encoder; CPU path = 1920x1080 at SOFTWARE_FPS 50, ultrafast, zerolatency, `-profile:v high` requested. Hardware branches send NO colour tags and the grab is converted by swscale defaults (not BT.709), so no colour signalling was added to x264 (it would be a false claim).
- [x] 2. Fix: `threads=1:8x8dct=1` in `-x264-params`; option `--x264-threads` (default 1) in eyepiece_pc.py, passed by the launcher through STREAM_PREFIXES (`--x264-threads=N`) like `--encoder=`; usage text updated.
- [x] 3. Tests `tests/test_x264_args.py` (5 tests). NEG OK (4 of 5 fail on train-1 code).
- [x] 4. Offline proof (1080p50 testsrc2, 5 s, files in U:/Temp/goggles-video/x264-fix/):
  - old: 16.00 slices per frame (16 CPU threads), SPS profile_idc 66 (Constrained Baseline), 291.9 fps
  - new: 1.00 slice per frame, profile_idc 100 (High), 124.7 fps with 1 thread (2.5x the 50 fps target, synthetic source, no screen capture and scaling cost)
- [x] 5. Full tests: 190 passed. ruff on changed files: all checks passed (whole-repo ruff baseline was already failing, see ENV.md). Docs: no sentence became wrong (STATUS.md line 52 is a dated measurement, left).

Not verified on goggles: the decoder accepting the new x264 stream is checked in the next live gate. Not verified: speed with real screen capture; weak-CPU headroom on other PCs.

## Cost notes

- Most turns went on a shell heredoc eating `\n` in the usage string and a stray `cat` that hung; use the Write/Edit tools for any edit with backslashes.
