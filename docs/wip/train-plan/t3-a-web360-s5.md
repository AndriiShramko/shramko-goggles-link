# t3-a web360 stage 5 (lead chat 21): self-test of the two sites, daily CI job, delay notice

Worker file of `t3-a-web360.md` "Stages" row 5. Branch `t3-a-web360-s5` from `ddacba7`, worktree `C:/dev/ggl-wt/t3-a-s5`.

## Status
- [x] 1. `scripts/web360_selftest.py` + `tests/test_web360_selftest.py` (local page: pass, fail with the driver
  broken, blocked; DeoVR hook broken -> fallback with the plan's notice reported as `fail`)
- [ ] 1b. live run on this PC (JSON and console lines below)
- [x] 2. `.github/workflows/web360-selftest.yml` + `tests/test_web360_selftest_workflow.py` (4 passed, 1 skipped:
  PyYAML not installed; text check of triggers, permissions, runner, pins as `ci.yml`, fail only on `fail`). The
  job does not open an issue (lead decision 1 of chat 18 asks for one; the brief forbids write permissions): a red
  scheduled run is the signal. Not run on GitHub (no push).
- [ ] 3. delay notice: which line serves; once per session, not per reconnect (test)
- [ ] 4. DeoVR hook broken on the local page: the session says the plan's fallback notice (test)

## Decisions (worker)
- Harness, not product: YouTube's cookie question is pre-answered "Reject all" with Google's stored answer (SOCS
  cookie; the button's `.click()` and a trusted click did not close it in a headless browser here, two runs); the
  video is paused for a still picture; YouTube is redrawn while paused by a seek to the same time (a paused
  spherical video is not drawn again on a view change in a headless browser); the top quality is asked AFTER the
  measurement (at 7680 wide the paused picture never changed: 0 px for every step; at 1280 wide 187 px for 10 deg).
- DeoVR fallback (direct hook not used) = `fail` of the self-test with the notice checked: lead decision 1 of chat 18
  wants the daily job to learn of a DeoVR change before the users.
- Driver-off bound 0.05 deg (half the accuracy tolerance): paused live DeoVR moved 0.34 px = 0.020 deg in 0.5 s
  (its fading bar over the band); the local page and paused YouTube move 0.000.
- Delay = the session's own draw log (`session.PAGE_JS`, mark on the page clock, frame after use), 300 poses at 100 Hz.

## Live run on this PC

## Not verified

## Requests

## Cost notes
