# Lane 182-stopreconnect: Stop during a reconnect must always finish

Worktree `C:/dev/ggl-wt/182-stopreconnect`, branch `lane/182-stopreconnect`, base `origin/train-182` 3e176f01.
Code and unit tests only; no goggles, adb, USB, app start or gates: **not live-verified**.

## Steps

- [x] 1. Data read: rig note (b006-ab.md, "Finding 2") and `train/g8-7968783/T1.out`. The full run log
  `run-20261219-223735.log` is no longer in `%LOCALAPPDATA%/ShramkoGogglesLink/logs` (rotated), so only the rig's
  excerpt is known: one `window stop: dead-man stop request sent`, at the window close.
- [x] 2. Reproduce with the real launcher (`stream_rounds`) + real `LauncherCore`/`Session`, fake goggles: a plain
  Stop in the pause, in the re-install and in the second stream already ends clean on 3e176f01 (the one Ctrl+C
  lands). T1 is reproduced only when that one Ctrl+C is lost during the re-install or the stream.
- [x] 3. Fix + test, NEG OK (see below).
- [x] 4. `_watchdog_survives`: reads every 0.5 s, the first read without a watchdog decides at once.
- [x] 5. Nearby tests (57 files that drive stream_rounds / LauncherCore / take_guard): 964 passed, 12 skipped.
  The first try of `parked_sleep` looped on `time.monotonic` and hung tests with a frozen clock; now the console
  keeps one `time.sleep(pause)` (1.8.1 shape) and the window slices the pause by count. Pushed to
  `lane/182-stopreconnect`.

## Review of b99dae91 (FIX), done in bb134d7f

- [x] 1. `_watchdog_survives`: a read without a full answer ends it at once (silent adb: 1 read, about 10 s, not 5).
- [x] 2. `_park_in_stream`: never raises from a line of the stream's cleanup (`eyepiece_pc.in_cleanup()`, set in
  the session's `finally` around ffmpeg's end, `stop.set()`, `pan.stop.set()`, `sock.close()`), and once per stop.
- [x] 3. Service-mode wait: `stream_rounds` passes `cancel=hooks.reach_cancel` (= `core.stopping`) to
  `reach_within`; `ServiceModeCancelled` -> `park()` -> KeyboardInterrupt (clean Stopped). The console passes None.
  `Session.wait_ended` bounded by `EXIT_WAIT_MAX_S` 90 s, then STOP_LATE_TEXT in the window and a run-log line.
- [x] Page path checked: a stop that gives up still pushes `session_end` + status 'error' through
  Bus -> WindowSink -> evaluate_js (test). So T1's "Stopping" for minutes plus the close's
  `window stop: dead-man stop request sent` fit "the first Stop never ran the S1 stop up to its request step"
  (`clean_stop` was owner only at the close: `_stop_evt` is reset only by a new start), not "its end message was
  lost". Where the 22:38:16 press waited is not found in the code (no lock held that long was found).
- Tests: 16 in `tests/test_stop_reconnect_182.py`. On b99dae91: 4 failed + the cleanup test escapes with
  KeyboardInterrupt (5 of 16 fail), 11 pass. On 3e176f01: 12 failed, 4 passed. With the fix: 16 passed.
- [x] Nearby tests: 77 files, 1274 passed, 12 skipped. Lane pushed; merge into train-182 (605cb5dd), LINKS, push train.

## Re-review of a0a40bb8 (FIX), done in 98be338e

- [x] 1. Goggles safety: `Session.wait_ended` no longer exits mid-step after 90 s. Past `EXIT_WAIT_MAX_S` it says
  EXIT_WAIT_TEXT again and logs why; it exits early only when `LauncherCore.exit_safe()` is True: main() returned,
  or launcher phase 'stream' with no `SESSION['wd_pending']`, no `FB['stop_open']` and `FB['phase'] == 'stream'`
  (the picture runs, the watchdog watches). During permissive_first (wd_pending), any setup or stop step, or with a
  core that cannot say, it waits for the step's own end. STOP_LATE_TEXT only in the safe case.
- [x] 2. Stamped `stop trace HH:MM:SS.mmm:` lines in the run log: Stop in the home API; clean_stop arrived / runs the
  stop / joins one / nothing runs; each `_stop` step start and end (request: sent, failed, `request skipped:
  session inactive` or `adb not known yet`; interrupt: lock taken or not, phase, sent or skipped); the join result
  and time; the end message queued; WindowSink: session_end queued with the queue depth, dropped when closed, and
  every page update over 1 s with the depth. No serials, no paths.
- Tests: 29 in `tests/test_stop_reconnect_182.py`. On a0a40bb8: 13 failed, 16 passed. On 3e176f01 (without the
  cleanup test, which escapes there with KeyboardInterrupt): 24 failed, 4 passed. With the fix: 29 passed.
- [x] Nearby tests: 105 files, 1810 passed, 16 skipped. Lane pushed; merged into train-182 (3cd7d1c5), LINKS, pushed.

## Only a live run can prove

- That T1's lost Stop is this mechanism (the run log of 22:37:35 is gone; the rig keeps only grep lines).
- Stop pressed during a real reconnect (goggles' watchdog ends the receiver, PC re-installs) ends in "Stopped",
  with SELinux enforcing and /vendor ro after it; G4/G8 "Stop after DeoVR" with a drop, as the rig asked.
- The window pill after a stop that gave up (STOP_LATE): it showed "Stopping" for minutes in T1; not checked here
  (the shell's mapping of `busy` + 'error' was not read).

## Cause (code reading; the device log line for line is not available)

The window's Stop (`gui/stream.py` `Session._stop`) ends a session with exactly one asynchronous Ctrl+C
(`LauncherCore.interrupt` -> `PyThreadState_SetAsyncExc`). After it, `core.stopping` is read only at the park
points of `stream_rounds` (`shramko_goggles_link.py`): the top of each round and the exception handlers. The
reconnect round of 3e176f01 has none after `deploy.deploy` returns and none in the stream, and its pauses are one
`time.sleep`. In T1 the Stop came at 22:38:16 during the re-install; `_request_stop` sent nothing because the
goggles' watchdog had already ended the receiver (`SESSION` inactive, `gui/stream.py:1370`), the Ctrl+C did not end
the round, and nothing else looked at `stopping` again: the receiver started (22:38:33) and the stream ran until the
window closed. Where exactly the one Ctrl+C was lost is not proven (log rotated); CPython drops an asynchronous
exception raised inside a finalizer or callback ("Exception ignored in").

## Fix

- `shramko_goggles_link.py` `stream_rounds`: park points after `reach_within` and after `deploy.deploy` returns
  (no stream after a Stop during the install; main()'s finally `stop_once` stops the new receiver); every pause of
  the loop is `parked_sleep(park, s)` (park point every `PARK_STEP_S` 0.2 s).
- `gui/stream.py`: the stream's park point `LauncherCore._park_in_stream` in the chained `on_stats` (only the
  thread that runs main(); after the dead-man request, as `WindowHooks.park`); `interrupt` takes `_plock` with a
  bound (`REQUEST_BUDGET_S`), so no stop step waits without end.
- `orchestrator/deploy_goggles3.py` `_watchdog_survives`: up to 5 `WD_PROC` reads, `WD_SURVIVE_STEP_S` 0.5 s apart;
  False at the first full answer without a watchdog; True only from the last read (reads span `WD_SURVIVE_S`).
  Only the existing read-only `WD_PROC`; no new goggles command.

## Tests

`tests/test_stop_reconnect_182.py`: 11 tests. On 3e176f01 (neg_control): 8 failed, 3 passed (the 3 plain-stop
controls). With the fix: 11 passed.

## Cost notes

- Most turns: hunting for where T1's one Ctrl+C was swallowed without the full run log (rotated away), reading
  stream.py, host.py, jsapi.py, deadman.py and deploy by hand; a copy of the run log kept next to try.txt (or the
  rig writing the stop's log lines with stamps) would have cut it to a few reads. Second: a 10-minute nearby run
  that hung on a frozen test clock; running the reconnect tests (13 files, 20 s) first would have shown it at once.
- Review round: most turns went to waiting on the 77-file nearby run (10 min) and to the T1 close-line reasoning;
  a stamped copy of the window's stop lines in the rig output would answer "which fits" directly.
- Re-review round: most turns were the 11-min nearby run (polled with sleeps); a smaller file set chosen by import
  graph, not by grep words, would have been enough for gui-only changes.
