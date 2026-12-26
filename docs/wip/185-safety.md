# Lane 185-safety: no session streams without a watchdog; no "Stopped." over a permissive stop

Worktree `C:/dev/ggl-wt/185-safety`, branch `lane/185-safety`, based on `5452595b` (origin/train-184, release 1.8.4).
Code and unit tests only. No goggles run, no launcher run, no gates: **not live-verified**. The lead runs a G8 later.

## Status

- [x] 1. F1: a watchdog known gone after the SELinux write is started again the closed way, else the run ends
- [x] 2. CLI ending: the unconfirmed sentence instead of "Stopped."; the window's ending on the same path
- [x] 3. BLIND_UNKNOWN: an unreadable watchdog log says "could not read"
- [x] 4. Flaky `test_harness_total_cap_fails_a_run_the_tick_limit_does_not_end`
- [x] 5. Related test files, push

## F1: the choice

Source: G8 1.8.4 report section 5 (`U:/Temp/goggles-video/184/g8-f8b4511.md`), sim1 02:32; lane 182-360stop
(`docs/wip/182-360stop.md`: `closed_seen` per process, `wd_left_acting` + `_watchdog_survives` for a new process).

**Chosen: (a) only.**

- The rule of this lane is "once the PC knows the watchdog is gone, it never streams on unguarded". Only (a) gives
  that rule: it acts on what the PC reads after the SELinux write, whatever made the watchdog end (the leftover after
  a restore, or any other cause), with or without an 'acting' trace, in a new process and in a later session alike.
- (b) only shrinks the chance of one cause (the 'acting' trace in a new process). A watchdog that ends for another
  reason after a passing check would still stream unguarded, so (b) alone does not meet the rule, and with (a) in
  place it adds nothing to safety.
- (b) would also undo a decision of 182-360stop: open-folder goggles with an 'acting' trace keep the 1.5.0 order
  after one extra read (`test_control_open_folder_with_acting_left_keeps_the_1_5_0_order_after_one_check`, golden
  `tests/data/fix_tmp_order_1_5_0.json`). The closed order costs a few seconds with SELinux permissive before the
  watchdog watches; (a) costs that only on the units where the watchdog was really lost.
- `_watchdog_survives` stays as the first line (it catches the watchdog that ends before the SELinux write).

What (a) does (`orchestrator/deploy_goggles3.py`):

1. `watchdog_cgroup` keeps the reason of an 'unknown' read in `SESSION['wd_cgroup_why']`.
2. `watchdog_lost(adb)` right after every `watchdog_cgroup` of `deploy` (every round): only an 'unknown' read counts;
   then one read-only `WD_PROC`: no watchdog in a full answer = gone; no full answer = gone only when the group read
   was a goggles answer (`cg_noread`, no pid file); a silent read (adb timeout, error) stays as before.
3. `reguard_lost_watchdog`: `WD_STOP` (as take_guard's fallback), `closed_tmp` and `closed_seen`, then the closed
   order's guard while permissive (`_push_start_permissive`, factored out of `permissive_first` unchanged: push
   hash-checked, start with `WD_CLOSED=deploy` and the restore file). Then `watchdog_cgroup` and `watchdog_lost` again.
4. If the watchdog does not start, or is gone again at that second read: `SystemExit(WD_LOST_TEXT)` before `[2/6]`;
   deploy's unwind runs `stop_receiver`; the stop's RECOVERY lines set the stop doubt. No second retry.

Device commands: no new kind. `WD_PROC`, `WD_STOP`, the hash-checked push and the watchdog start all exist on the
take_guard / permissive_first paths. No /system, setprop, sysrq, reboot or kill by PID.

Who restores SELinux: **changed by lead decision 21.12.2026** (the case this lane wrote; first commit `fd3d03c3`
kept rule A as it was). In `reguard_lost_watchdog`, after `WD_STOP`, one read-only `WD_PROC`: only when it confirms
that no watchdog of this session runs, `wd_pending = True` before the closed-way start. If the start fails, the stop
(`_closed_stop`, `WD_STOP` again) reaches `_pc_restore`: the one byte this program wrote, rule 4, read back, `blocked`
and RECOVERY on a mismatch. Once the new watchdog watches, `wd_pending` is False again and only the watchdog restores
(as in the closed order). `WD_PROC` without a full answer does not confirm: `wd_pending` stays False and the stop
only reads SELinux (RECOVERY), as before the decision. Lead's reason: it is the rollback of our own change, the same
situation as the closed order's pre-guard window; leaving the goggles permissive until a power cycle is worse.

Not covered: `--uninstall` also calls `watchdog_cgroup` after its SELinux write; it is not a stream, so it is left as
it was.

## Item 2: the end of a stop that could not confirm

- Console: `_run_main` (Ctrl+C) prints `stopped_line()`: "Stopped." only when `stop_unconfirmed()` is empty, else
  `STOP_UNCONFIRMED_TEXT`, the window's sentence word for word ("could not confirm ... Switch the goggles off and on").
  The verdict is the one the window reads, so it also covers the other doubts (adb offline at the stop, a receiver
  left, a cut checked stop). `tests/test_feedback_stop_unfinished.py` pinned "Stopped." for a cut stop; updated.
- Window: the stop result is `gui/stream.py` `LauncherCore.stop_end` (via `run()` and `StreamSession._stop_end`),
  shown by `clean_stop` / `_ended`. It already read `stop_unconfirmed()`, and the sim1 stop's RECOVERY sets the doubt,
  so the window already ended with `STOP_UNCONFIRMED_TEXT` on this path: pinned by a test (passes on the old code
  too, no negative control possible), plus a test that the two sentences are equal.

## Item 3: an unreadable watchdog log

`watchdog_stock_verdict` read `tail ... 2>/dev/null`: a log the PC may not read (folder closed under enforcing) gave
no lines, the same as "no result", so the stop said BLIND_UNKNOWN. The read is now `WD_LOG_READ` (`... || echo
wd_log=unread`, read-only marker); verdict 'unread' gives `BLIND_UNREAD` ("could not read their watchdog's log ...
switch them off and on"). It is no RECOVERY and no "did not come back" (no false problem), and it keeps the stop
doubt, so the window does not claim "back to their own state" (no hidden problem; 183-stopfix review 2's rule).

## Tests

`tests/test_185_safety.py` (fake adb, `LateDeath` = `AfterSession` of 182-360stop whose leftover watchdog lives
through the survive check and is ended by the PC's permissive write). Negative controls by `neg_control.py`
against `5452595b`:

| Test | Old code | Neg control |
|---|---|---|
| `test_sim1_watchdog_gone_after_the_selinux_write_is_started_again_the_closed_way` (lead test 2) | fails: did not finish the stop, SELinux permissive | NEG OK (with the next two: 3 failed) |
| `test_a_watchdog_that_cannot_be_started_again_is_set_back_by_the_pc_once` (lead test 1) | fails: DID NOT RAISE (streamed on) | NEG OK; also NEG OK against `9e979679` (pre-decision: RECOVERY) |
| `test_a_mismatching_read_back_is_blocked_with_the_power_cycle_advice` (lead test 3) | fails: DID NOT RAISE | NEG OK; also NEG OK against `9e979679` |
| `test_the_pc_writes_nothing_back_unless_no_watchdog_is_confirmed[new-watchdog-watched, no-watchdog-not-confirmed]` | fails: DID NOT RAISE | NEG OK; passes on `9e979679` (guards the narrowness) |
| `test_watchdog_lost_decides_by_the_group_read_and_the_process_read` (8 cases) | no `watchdog_lost` | not run (unit) |
| `test_cli_after_a_stop_that_left_selinux_permissive_ends_with_the_unconfirmed_sentence` | fails: "Stopped." | NEG OK |
| `test_window_end_on_the_same_path_says_the_same` | passes (already right) | none possible |
| `test_unreadable_watchdog_log_says_could_not_read_and_keeps_the_doubt` | fails: BLIND_UNKNOWN | NEG OK |
| controls: confirmed stop still "Stopped.", readable log keeps its verdict | pass | - |

Existing tests changed to the new behaviour: `test_183_stopfix.py::test_5c_a_watchdog_that_dies_after_the_check_*`
(was: the stop leaves SELinux permissive with a doubt; now: started again, clean stop; renamed `..._is_started_again`),
`test_watchdog_cgroup_pc.py::test_no_pid_file_is_unknown` (a pid file gone = watchdog gone: the run now stops with
`WD_LOST_TEXT`), `test_feedback_stop_unfinished.py` (item 2).

Related run before items 2-3 (115 test files that use deploy_goggles3 or stop_receiver, without test_watchdog_sh):
2072 passed, 22 skipped, 2 failed = the two tests above, changed since.

## Checks run (lane head before the push)

- Related: the 115 test files that use `deploy_goggles3` or `stop_receiver`, plus `tests/test_watchdog_sh.py`,
  `tests/test_185_safety.py`, `tests/test_feedback_stop_unfinished.py` (116 files): **2119 passed, 22 skipped,
  0 failed** in 597 s. `ruff check` on every changed file: OK.
- After the lead decision (lane head `4269b0b2`): the same 116 files plus the 3 that read SECURITY.md or
  docs/warnings.md: **2121 passed, 22 skipped, 0 failed** in 706 s.
- Full suite: **not run to the end**. Started in the background; 27 % after about 9 min with no failure so far, so the
  whole run would take over 30 min; stopped. Left to the lead's gates.
- Not run: gates, browser regressions, any goggles or launcher run (lane rules).

## Item 4: the flaky total-cap test

Cause (from the code, not reproduced on CI): `Goggles._wait` decided the cap and the stall partly by how long one
`p.wait` lasted. On Windows `Popen.wait` waits in whole milliseconds (`WaitForSingleObject`, the timeout truncated),
so the wait meant to end at the cap can come back just before it; the clock is not past the cap, the tick is read
and kept, the next wait is near 0 s, the tick has not moved in it, and that read as a stall: the run was killed
without the cap flag and the test saw DID NOT RAISE. Fix in `tests/watchdog_harness.py`: the cap is the clock past
it; a stall is `stall_s` s by the clock since the tick last moved (the first read only starts the count, as before);
the shortest wait is `STEP_MIN_S` = 0.05 s. The checked behaviour is unchanged (cap 6 s, same message).
Test `test_harness_wait_decides_the_cap_and_a_stall_by_the_clock` (fake clock modelling the early wait, no sh):
`clock-ticks-cap` fails on the old harness (NEG OK), `stalled` is the control (passes on both).
`tests/test_watchdog_sh.py -k harness`: 6 passed.

## Review of b62b09fc (adversary: SHIP), text findings fixed

- `WD_LOST_LINE` says "confirmed: no watchdog process runs" only when `WD_PROC` confirmed it (`SESSION['wd_lost_confirmed']`);
  on doubt `WD_LOST_DOUBT_LINE` ("was not found ... the process check gave no full answer").
- `WD_LOST_TEXT` ("could not be started again") only when the restart failed; `WD_LOST_AGAIN_TEXT` when it started and
  was not found running at the next read. Both say "was not found running", not "ended".
- The blind stop's log read keeps tail's own error (`2>&1`, read-only): Permission denied = `BLIND_DENIED` (closed
  folder), No such file = `BLIND_NOLOG` (no log), anything else = `BLIND_UNREAD` (no cause named). Doubt kept in all.
- These texts are console and run-log lines (the window shows deploy's SystemExit text as it is); none has an i18n key
  (`gui/ui/i18n/*.json` has none of them), so no locale file changed.
- Tests `test_lost_watchdog_texts_say_what_happened` (3) and `test_unreadable_watchdog_log_says_why_it_could_not_read_*`
  (3): NEG OK against `b62b09fc`. Related run (same 119 files): **2126 passed, 22 skipped, 0 failed** in 651 s.

## Not done, queued

- Once-only check during streaming: the watchdog is checked only right after the SELinux write of each round; a
  watchdog that dies later in a running session is seen only at the stop (RECOVERY and the unconfirmed ending tell the
  person). A periodic read-only check during the stream is a separate lane.
- `--uninstall` calls `watchdog_cgroup` without `watchdog_lost`/`reguard_lost_watchdog`: in the F1 scenario it runs
  /vendor rw and rm without a watchdog and ends with RECOVERY (honest text). Same fix with `kind='uninstall'` queued.

## Cost notes

- 185-safety (1 worker, ~45 replies): most turns went to reading the deploy/stop/restore flow of
  `deploy_goggles3.py` and the fakes of three earlier lanes (182-360stop, 183-stopfix, fix-tmp-order) to place F1 and
  model sim1; 183-stopfix already had the sim1 fake (`LateDeath`), found only when its test broke. Cheaper: an
  agent-map row "fakes for watchdog/SELinux scenarios" naming `AfterSession`, `LateDeath`, `Cached`, `FakeAdb` and
  which lane's test pins which device behaviour; and a lighter related-test list than 115 files (4 min).
- 185-safety, lead decision round (~20 replies): most turns were waits on the 12-min related run (sleep turns of 3 min,
  because a foreground wait moves to the background after 180 s). Cheaper: a related list cut to the files that drive
  deploy's watchdog and stop paths (about 15 files, under 1 min), with the 116-file run left to the lead's gates.
- 185-safety, review-text round (~15 replies): again the 11-min related run in 3-min sleep turns cost most. Cheaper: a
  15-file related list for text-only changes.
