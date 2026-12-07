# Lane u165-tune: the automatic quality must not cycle 100 -> 50 -> 100

Brief: `C:/dev/ggl-wt/review-36/brief-u165-tune.md` (lead). Branch `u165-tune` from origin/main bada7e7.
Files owned: `eyepiece-pc/autotune.py`, `tests/test_u165_tune.py`, this file.

## Status

- [x] 1. Rule in `StepPolicy` (`autotune.py`: `STEP_UP_HOLD_S`, `entered_by`, `last_up`, `up_failed`; `down()`,
  `up()`, `session_start()`).
- [x] 2. Replay test `tests/test_u165_tune.py` (6 tests, the `tests/test_step_policy.py` style: fake clock, a stats
  window every 3 s, `session_start` at 0 s, `picture_confirmed` at 2 s). NEG OK on origin/main (3 of 6 fail).
- [x] 3. Touched tests green: the new file 6 passed; step-policy family (`test_step_policy`, `test_step_down`,
  `test_u164_smooth`, `test_autotune_choice`, `test_autotune_messages`, `test_dim_after_step_down`, `test_u164_hz`,
  `test_u164_hz_adversary`, `test_feedback_r20`) 123 passed. ruff on both files: all checks passed.
- [x] 4. `scripts/gates.py` G1-G6 once, log `U:/Temp/goggles-video/train-165/tune/gates.log`: G1 G2 G3 G5 G6
  LINKS PASS; G4 FAIL rc=124 = the gate's 900 s time limit (last test started `tests/test_watchdog_sh.py::
  test_keepalives_arriving_never_act_whatever_the_counter_does`, another lane's G4 ran at the same time). Re-run:
  plain pytest without a limit, log `U:/Temp/goggles-video/train-165/tune/g4.log`: 1 failed, 3987 passed, 55
  skipped in 2068 s. The failure `tests/test_web360_fixd9_player_error.py::test_page_that_stops_answering_said_once`
  (waits 16 s for a stall line; the file does not touch autotune) passed alone right after (3 runs, 3 passed each):
  a timing test under the load of two parallel suites, not this change.
- Review 36 (`C:/dev/ggl-wt/review-36/review-u165-tune.md`, SHIP, 3 minors), lead decisions, one commit each:
  - [x] m1: one late try `STEP_RETRY_S` = 300 s after the first failed down; the second failed up pins the level
    for the connection (`STEP_UP_TRIES` = 2, `up_fails`/`retry_at` per level); an up that held (no failing down within
    60 s) clears its count. Lines: first failure `100 fps did not hold; next try in 5 min`, second `100 fps did not
    hold twice, staying at 50 fps for this connection`. Tests: dip case, held-up reset.
  - [x] m2: the count survives a capture-pipeline restart (`session_start` no longer clears it; restarts re-enter
    `session()` on the same plan); a reconnect = a new plan and policy. Tests `test_pipeline_restart_keeps_the_late_
    try_time_and_the_pinned_level` (restarts at 200 s and 600 s), `test_reconnect_is_a_new_plan_and_starts_fresh`;
    the old test that called a restart "a new connection" is gone.
  - [x] m3: `test_failure_window_is_60_s_not_30` (down 39 s after the up = failed, 66 s = ordinary),
    `test_late_try_is_300_s_after_the_failed_down`. Mutation run (scratch script patching the constants):
    `STEP_UP_HOLD_S = 30` -> 1 of 11 lane tests fail (the window test); `STEP_RETRY_S = 240` -> 7 of 11 fail;
    unpatched 0 of 11.
  - Checks after m1-m3: `tests/test_u165_tune.py` + step-policy family 134 passed; ruff on both files clean. NEG on
    origin/main: 8 of 11 fail (the 3 that pass pin unchanged behaviour: held up, heat cycle, heat then low). NEG of
    the restart test on the m1 commit 794c4dd (clear in `session_start`): fails. Full gates not re-run (lead).

### Rule chosen and why
- Failed step up = the next step down returns to the level the up left, within `STEP_UP_HOLD_S` = 60 s of the up,
  for low send fps, and that level had been entered for low send fps too (the same reason twice). The 30 s gap
  (`STEP_MIN_GAP_S`) makes the earliest such down come 30 s after the up, so the window must be longer; 60 s is as
  long as the lower level had to prove itself (`STEP_STABLE_S`). A rate that held a full minute and then dropped is a
  new load: an ordinary down, ups stay allowed.
- First version: one failed up pinned the level. Replaced by lead decision m1 (review 36: a single 6 s dip after a
  good up pinned 50 for the whole session): one late try 300 s after the first failed down, the second failed up
  pins the level for the connection; an up that held clears the count. The count survives capture-pipeline restarts
  (m2); a reconnect builds a new plan, so it starts fresh.
- Heat steps are not counted (87/80 C hysteresis kept, brief: heat behaves as now); a low-fps down after a heat
  entry is a different reason and does not block. Warm-up, IDR cap steps, 360 order: untouched.
- The line: the step-down's reason, e.g. `autotune step-down: 100 fps 30.0 Mbit/s -> 50 fps 30.0 Mbit/s, restarting
  the encoder in the same connection (reason: low send fps 90.0/95 over 2 windows of 3 s; fps 100 to 50; 100 fps did
  not hold; next try in 5 min)`, the second time `...; 100 fps did not hold twice, staying at 50 fps for this
  connection)`. A bitrate level says it in Mbit/s. GUI `STEP_LINE` reads only up to `restarting`, unchanged.

### Replay numbers (after m1-m3; scratch script over `run()` of the test, origin/main swapped in by neg_control)
| Case | main 300 s | main 900 s | lane 300 s | lane 900 s |
|---|---|---|---|---|
| Mac #153 (avfoundation 88.5-90.5 at 100, 50 at 50) | 4 downs, 3 ups | 10 downs, 9 ups | 2 downs, 1 up | 3 downs, 2 ups (late try 414 s), 50 from 444 s |
| Windows hybrid NVENC 50 Mbit (87 at 100, GPU 70 C) | 4 downs, 3 ups | 10 downs, 9 ups | 2 downs, 1 up | 3 downs, 2 ups, 50 from 444 s |
| Reviewer's dip (89 until 60 s, one 6 s dip at 111-114 s) | 2 downs, 2 ups, 100 from 177 s | same, holds 100 | 2 downs, 1 up | 2 downs, 2 ups, 100 from 414 s, holds |

### Mac 89.5 at 100 asked (report only, Mac capture code not changed)
- u164-hz `capture_rate` does not apply on the Mac: it returns the asked fps unless `capture == 'ddagrab'`
  (`eyepiece_pc.py` ~488). avfoundation is opened with `-framerate <fps>` (~600) as asked.
- Not the refresh: the M1 13" (60 Hz) and the M1 Max (120 Hz ProMotion) both send ~89.5, so a 60 Hz screen gets
  repeated pictures and a 120 Hz one still misses 100. Most likely avfoundation's own delivery ceiling at 1080p
  scale-down plus `h264_videotoolbox` (not verified: no Mac here). `--capture sck` (ScreenCaptureKit) was not tried by
  the testers; a Mac author could measure it or ask 90 fps on avfoundation.

### Requests for files not owned
- none.

### Not verified
- No live run (no goggles, no Mac, the program not started by brief); the replay is a model of the testers' logs.

## Cost notes
- u165-tune (opus, 2026-12-07, ~40 replies): half the turns were waiting on gates (G4 hit the 900 s limit while
  another lane's G4 ran, the re-run took 34 min, polled in 175 s chunks); the code and test took ~15. Cheaper: lanes
  run `gates.py --only G1,G2,G3,G5,G6` plus the touched tests and leave the full G4 to the lead once per milestone,
  or the gate default limit raised to 3000 s on this machine.
- u165-tune review fixes m1-m3 (opus, ~20 replies): most turns went to hand-computing window times for the expected
  timelines (two wrong by one window); cheaper: print the timeline once with a scratch run and paste it as expected.
