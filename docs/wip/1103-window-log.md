# Lane 1103-window-log (for 1.10.3)

Base: `origin/main` 1d3a583b (v1.10.2). Two pieces: A, the window warns while the analog package writes to the goggles'
system memory; B, the PC log can answer "did the PC stall before the disconnect".

## Status

- [x] B. `eyepiece-pc/eyepiece_pc.py` `LoopTurns`: `picture flow 3 s: at 183.2 s | frame bytes ...` (one monotonic clock for
  the whole run, `args.loop_t0`, it goes on over reconnects) and one line for a time over 2 s between two turns of the send
  loop. Tests: `tests/test_1103_pc_stall_line.py`.
- [ ] A. The message, the close question, no Stop while the package writes, the texts in 15 languages.

## Decisions

- B: the stall line starts with `Low picture rate:` like the "picture frozen" lines of 1.8.6. So the launcher always logs it,
  the watchdog never takes it for progress, the Mac backend knows it, and no prefix list changes.
- B: the wait for a picture ends after 0.5 s by itself. A longer wait is the PC. A gap in the loop's own work can also be a
  write that the goggles do not take, and the line then says that both look the same.
- B: a restart of the encoder inside the loop is no stall: it has its own lines.

## What was run

- B, 29.12, `venv313`, only the files that cover the change: `test_1103_pc_stall_line` 10 passed; with it `test_b006_low_fps_182`,
  `test_186_queue_freeze`, `test_shown_guard`, `test_sender_stall`, `test_f2_retry_link_frozen`, `test_idr_wait_slow_capture`,
  `test_resume_after_pause`, `test_deadman_progress`, `test_187_capture_pace`: 259 passed, 1 failed in 181 s
  (`test_no_keyframe_after_a_pause_still_restarts`, a test on real time; alone it passed 3 of 3 with the change and 1 of 1
  without it). `mac-app/backend/tests/test_gl_session.py` 50 passed, 1 skipped.
- B, negative control: with the old `eyepiece_pc.py` 9 of the 10 fail (`neg_control.py`: NEG OK). The tenth is the short write
  that must give no line.

## Not verified

- Nothing was run against goggles, adb or USB.

## Cost notes
