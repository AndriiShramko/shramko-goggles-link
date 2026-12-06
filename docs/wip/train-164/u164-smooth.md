# Lane u164-smooth: 360 sessions stay at 100 fps, smaller screen copy (lead 33, 06.12)

Base `train-164` (1d710b2). Rules `docs/wip/train-plan/00-common.md`; code map `docs/agent-map.md`; train plan
`docs/wip/train-164/00-plan.md`. Diagnosis with file:line and log numbers: `C:/dev/ggl-wt/review-33/diag-360-smooth.md`
(read sections Q2, Q3, Q5 first).

## Why
Owner 06.12 ~19:30: in 360 the orientation is fine; "the main problem was the jerking and the large delay; the video
was not smooth, especially on fast-moving objects". Laptop run 2 (1.6.3): autotune stepped every 360 session from 100
to 50 fps ~5 s after start, judging the two 3-s windows of the browser launch (W0 send 75.9, W1 65.1/66.5); W0 later
held 100.2 fps with 0 late drops, W1 stayed at 50 for ~115 of 121 s. At 50 a 60 fps film loses 1 frame in 6. The
2560x1440@165 laptop screen is not switched for 360 sessions by design (`display.py` LARGEST_KEPT).

## Items
1. **S1 warm-up** The fps step-down rule ignores windows until the first picture is confirmed AND for 15 s after the
   session start and 15 s after any browser launch / full-screen change (named constants); for web360/play360 sessions
   the down step needs 4 low windows instead of 2. Put the logic in `autotune.StepPolicy` (an explicit `hold(until)` /
   start-time API); the sender calls it at session start and at browser launch (minimal call lines in
   `eyepiece-pc/eyepiece_pc.py`, only at the caller of the policy and the browser-launch point; another lane (u164-q
   Q3) edits the encoder-argument code of the same file now: do not touch that region). Temperature rules unchanged.
2. **S2 step line** The step line prints the reason (low send fps x/y over n windows, temperature N C, bitrate) and the
   NVENC GPU temperature when read (`eyepiece_pc.py` step line + `plan.messages`).
3. **S3 bits before frames (web360/play360 only)** Step order for these sessions: bitrate x0.75 first, then 100 -> 50;
   desktop sessions unchanged. Step-up order mirrors it.
4. **S4 screen for 360** The web360 display rule also switches a monitor larger than 1920x1080 (or not 16:9; same test
   as u164-res `match_wanted`) to 1920x1080 at its best refresh >= 60 Hz (laptop: 1920x1080@165). `--web360-display=keep`
   still keeps it. Restore paths are the existing DisplayHold ones (list them with their tests in Status). The window /
   browser `--window-size` follows the switched mode (check it).

## Tests
Fake clock for S1 (no step in warm-up; step after it with 4 low windows for web360; desktop unchanged), S2 line text,
S3 order (web360 vs desktop), S4 choose() for 2560x1440@165, 3840x2160@30, 1920x1080@60, 2560x1080@144 (not 16:9) and
`keep`. NEG against base for each.

## Never
Run the program or the launcher with any args, adb, USB, goggles. Change this PC's display mode. No push, no PR, no
stash. Do not edit the encoder-argument building or the launcher's option parser (lane u164-q Q3).

## Status
- [x] S1 `autotune.StepPolicy.session_start(kind)` / `picture_confirmed()` / `hold(until)` / `hold_for(s)`; constants
  `STEP_WARMUP_S = 15`, `STEP_LOW_WINDOWS_360 = 4`, `SMOOTH_KINDS`. A window that began before the hold (or before the
  confirmed picture) is neither low nor stable, like a paused one; the temperature and 1 MiB rules are not held. No
  `session_start` call = the old rule (old tests, fake plans). Plan delegators `session_start`, `picture_confirmed`,
  `hold_steps`. Sender: `tell_plan()` (never raises) at `session()` start (kind web360/play360/desktop), at the
  confirmed picture, in `Web360Link.picture` after the browser start and in `Web360Link.check` on a full-screen change
  (`Web360Session.fs`). Encoder-argument code untouched.
- [x] S2 policy reason `low send fps X/Y over N windows of 3 s[, GPU N C]; fps 100 to 50 | bitrate x0.75`, hot rule
  `temperature N C (GPU, >= 87 C)`; sender `step_line()` + `step_reason()` append ` (reason: ...)` after
  "in the same connection" (gui `STEP_LINE` still matches, test checks it).
- [x] S3 `StepPolicy.steps()` for web360/play360: (100, m), (100, m x0.75), (50, m x0.75); desktop unchanged; up mirrors.
  Tests `tests/test_u164_smooth.py` (18, fake clock, run-2 W1 replay); NEG OK vs ab247fc (15 of 17 S1-S3 tests fail on
  base; the 2 that pass guard the unchanged desktop/no-event rule); session wiring test NEG OK. Touched suites
  (step_policy, step_down, autotune_messages, gui_u161_quality(+r1), web360_wiring, web360_lat, dim_after_step_down,
  launcher_run_log): 143 passed. ruff clean.
- [ ] S4

## Cost notes
