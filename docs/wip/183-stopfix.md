# Lane 183-stopfix: three stop bugs of the 1.8.2 live A/B (Goggles Link 1.8.3)

Worktree `C:/dev/ggl-wt/183-stopfix`, branch `lane/183-stopfix`, based on `7adef917` (the 1.8.2 release code).
Code and unit tests only. No app, launcher, adb or USB run in this lane: **not live-verified**.

## Status

- [x] Worktree from 7adef917, status file
- [x] 3b: Stop after a reconnect (gui/stream.py `Events._lost_path_stop`)
- [x] R1: honest end text when the stop could not confirm (`STOP_UNCONFIRMED_TEXT`, `LauncherCore.stop_end`,
      launcher `stop_unconfirmed()`, deploy `SESSION['stop_doubt']`)
- [x] 5c: a permissive start is remembered as doubt (`take_guard`, `SESSION['closed_why']`); the 5c stop shows the
      problem text (same verdict as R1)
- [x] Item 4: FB stop verdict reset at the top of `main()`; stop trace lines masked (`gui/stream.py masked()`)
- [x] tests/test_183_stopfix.py; the 182 control test that pinned "a permissive start is not remembered" rewritten
- [x] Negative control on 7adef917 (neg_control.py, the three source files swapped): NEG OK for each group:
      3b 3 of 3 failed, R1 1 of 1, 5c 3 of 3, item 4 3 of 3. Not in it by design: the two guard cases of a real
      stop (pass on old code too) and `test_r1_core_verdict_words` (unit of the new `stop_end`)
- [x] Related tests: 206 files that name the stop, deploy_goggles3, the window session or i18n (incl.
      test_stop_reconnect_182, test_360stop_182, test_gui_u4_steps, test_gui_i18n, test_i18n_all_keys, test_fix_tmp_order*):
      3991 passed, 35 skipped, 0 failed (16 min). `ruff check` on the five changed Python files: clean. Gates and the
      whole suite: not run (the lead's)
- [x] Push `lane/183-stopfix` (plain)

## Causes and fixes

**3b.** The lost path (`eyepiece_pc.run`'s finally on `GogglesLost` calls `stop_once`) logs `bridge stopped`; `LINE_STEPS`
maps it to the stop step `selinux`, and `Events._status` then refuses every start step, so the reconnect's install,
picture and confirmed never reached the page (state `stopping`, no Stop). Fix: that line is a stop step only when the
window's stop already began (a stop step is shown) or the launcher left its rounds (core phase `stop`: main()'s own
stop). In phase `stream` without a window stop it is the lost path's stop and shows nothing. Unchanged: once a stop
step is shown, no start step follows; `uninstall` sessions (phase `setup`) and fake cores keep the old mapping.

**R1.** `LauncherCore.run()` mapped every KeyboardInterrupt to `STOPPED_TEXT` (since 1bad9107). With adb offline,
`stop_receiver` hits `VendorRefused(NO_ANSWER_CHANGED)` and only logs it. Fix: deploy keeps this stop's verdict in
`SESSION['stop_doubt']` (cleared at the start of `stop_receiver`; set by every `_recovery` text, `SILENT_BLOCK_TEXT`, a
receiver left (`report_bridge_left`), and `VendorRefused` after this run changed the goggles). `stop_once` copies it to
`FB['stop_doubt']` after each stop (the last stop decides: a lost-path stop before a good reconnect does not count).
`stop_unconfirmed()` = that, or `FB['stop_open']` (a cut stop). The window ends with code 1 and
`STOP_UNCONFIRMED_TEXT` (problem, switch the goggles off and on before you fly, send a report), new i18n key
`py.stream.stop_unconfirmed` in all 14 files and the inline table of shell.html.

**5c.** `tmp_probe` treats a permissive start as refused (closed order for that run), but 29c7e2c9 remembered only a
folder that refused under enforcing (`tmp_shut`). After Analog FPV's Try the picture session started permissive, its
watchdog set SELinux back, and the 360 session probed inside the few-second leftover, took the 1.5.0 order and could
lose its watchdog after the 2-s check (`WD_SURVIVE_S` is an estimate). Fix: any refused probe sets `closed_seen`, with
`closed_why` = `shut` or `permissive` (log line names which). Reason from the code: a permissive start cannot tell an
open folder from a closed one (the write passes for that reason alone), so it is doubt, and the closed order (1.2.0)
works on every unit; the cost is a few seconds permissive before the watchdog watches, with the PC's own restore if
the run fails in that window (`wd_pending`, `_pc_restore`). No new goggles command. The second half (no "Stopped" when
the stop's checks read permissive) is the R1 verdict: `restore_enforcing`'s RECOVERY sets the doubt.

**Item 4.** `FB.update(stop_open=False, stop_doubt='', stop_unfinished=False, receiver_left=False)` at the top of
`main()`. `Session.note` and the dead-man request line pass the text through `feedback.sanitise` (the report's
masking); if masking fails the text is left out.

Not changed: rule E's `BLIND_UNKNOWN` (tinkerglass installed, SELinux permissive by design) does not set the doubt. A
new window process still has only the 'acting' trace; a watchdog that outlives the 2-s check and dies later is not
prevented (no new goggles write allowed here), but its stop now ends in the problem text, not "Stopped".

## Review round 1 (adversary of a28dac46: FIX, six findings)

- [x] 1. Deploy's own stop (its except paths at [4/6]-[6/6] call `stop_receiver` directly, warn = say) never reached FB,
      and main()'s `stop_once` had nothing left: `stop_unconfirmed()` also reads `deploy_goggles3.SESSION['stop_doubt']`,
      cleared at the top of `main()` and per run (`RUN_FLAGS`). `_doubt` docstring corrected.
      Test `test_review1_stop_during_inject_whose_own_stop_logs_recovery_never_says_stopped`.
- [x] 2. `BLIND_UNKNOWN` sets the doubt (lead's decision). Test `test_review2_blind_unknown_sets_the_stop_doubt`.
- [x] 3. The permissive-start memory is scoped to the unit and its power-on: `SESSION['permissive_seen']` = {adb serial:
      boot id}. The boot id comes from coexist_gate's existing read-only TG_STATE answer (`boot_id=` from
      `/proc/sys/kernel/random/boot_id`), so no new adb command and the 1.5.0 golden is unchanged. Boot id unreadable
      (then or now) = the closed order for that serial for the process. A refused (shut) folder keeps 182-360stop's
      per-process `closed_seen`. Tests `test_review3_*` (same unit same boot, new boot, other serial, unreadable boot id);
      the 360stop control asserts the scoped memory.
- [x] 4. Stop during the lost path's checked stop (`FB['stop_open']`, phase 'stream') no longer cuts it: `interrupt()`
      skips, the park point right after it ends the session (as main()'s own stop in phase 'stop').
      Test `test_review4_stop_during_the_lost_path_stop_waits_for_it`.
- [x] 5. `prepare_mask()` builds the full masking context in the session thread at `Session._worker` start; before that
      `masked()` uses `make_ctx(full_name='')` (no GetUserNameExW in the Stop path).
      Test `test_review5_the_stop_path_never_asks_windows_for_the_account_name`.
- [x] 6. adb offline with `unrestorable` (permissive at start, not checkable) counts as a doubt.
      Test `test_review6_adb_offline_after_an_unrestorable_permissive_start_is_a_doubt` (with a guard: nothing changed,
      no doubt).
- [x] Negative control of the review tests on 7adef917: NEG OK for review 1, 2, 3 (same unit same boot; unreadable boot
      id), 4, 5, 6 (unrestorable). Scope guards that pass on old code by design: another serial, review 6 without changes;
      the new-power-on guard fails on old code only on the new SESSION key
- [x] Related suites (214 files: stream, stop, 360stop, reconnect, deploy, i18n, start_notice, feedback_stop and the
      grep list): 4075 passed, 42 skipped, 1 failed in 1045 s. The failure is a timing test of the watchdog script
      (test_watchdog_sh::test_keepalives_arriving_never_act_whatever_the_counter_does, 100 ticks < 150 under load); this
      lane does not touch the script or that test, and it passed twice alone (70 s each)
- [x] Push (plain, lane/183-stopfix)

## Review round 2 (adversary of f6b04245: SHIP, one low item; plus a flaky watchdog test)

- [x] `stop_once` cleared `FB['stop_open']` only after a normal return: an ordinary error in `stop_receiver` left it True,
      so the window skipped every later interrupt of the run. Now the clear sits in a `finally`; only a Ctrl+C
      (BaseException) inside the checked stop leaves it True (R2-m2 b). The error also becomes the doubt, so the end never
      says Stopped for it. Test `test_final_review_a_stop_that_raises_does_not_disable_later_interrupts` (round 2 calls
      no park point, so only the interrupt can end it). neg_control vs f6b04245: NEG OK (the old code ends "The stop did
      not finish in time").
- [x] `test_watchdog_sh::test_keepalives_arriving_never_act_whatever_the_counter_does` (failed 3 times under load at 87 and
      100 of 150 ticks): `Goggles.run(stall_s=30)` waits while the tick clock moves and gives up only after 30 s without a
      tick; the test still needs all 150 ticks, no kill and no write. Mutation check with temporary copies of the
      script (not committed): no stall reset on a keep-alive -> the test fails; no quiet reset -> the test fails.
- [x] Lane, 360stop, reconnect and feedback_stop_unfinished files: 61 passed; the watchdog test alone: 1 passed in 66.5 s.
- [x] Review of 380a9f6e (SHIP, one low item): `stall_s` had dropped the total cap. `Goggles.run` keeps the stall rule and
      also caps the run at timeout * 3 s; at the cap it kills the run and fails with "watchdog run passed its total cap".
      Test `test_harness_total_cap_fails_a_run_the_tick_limit_does_not_end`. test_watchdog_sh: 34 passed in 357 s.
- [x] CI on train-183 (ubuntu): the cap's kill used Windows `taskkill`. `kill_tree`: Windows keeps `taskkill /T /F`; POSIX
      starts the run in its own process group (`popen_kw`, start_new_session) and sends SIGKILL to the group, else
      `proc.kill()`. No other Windows-only call in the harness (find_sh tries `which sh` first). The POSIX branch is
      checked by unit tests with `POSIX` patched (no WSL distribution on this PC, so it did not run for real here):
      `test_harness_kill_tree_takes_the_branch_of_the_system[True|False]`,
      `test_harness_kill_tree_falls_back_to_the_run_when_the_group_is_gone`. test_watchdog_sh: 37 passed in 376 s.

## Live check needed (rig, Goggles 3, closed-folder unit fw 01.00.1400)

1. 3b: picture on; pull the cable for ~3 s (or let the link drop) so the run log shows `bridge stopped`, then plug it
   back. Expect the window to go to the reconnect steps and "Picture confirmed" with Stop enabled; press Stop: Stopped,
   SELinux Enforcing.
2. 3b guard: as 1, but press Stop during the reconnect pause (before the picture is back). Expect Stopped at once.
3. R1: picture on; make the drop leave adb offline (cable out and keep it out), press Stop. Expect the problem text
   "could not confirm ... switch the goggles off and on", not "back to their own state".
4. 5c: Analog FPV panel Try, then End; picture on, then DeoVR at once, then Stop on the 360 screen. Repeat 3 times.
   Expect the line "found these goggles permissive at an earlier start ... SELinux is switched first" in the 360
   session's run log, a clean stop with Enforcing each time, and no "Problem" on the next Stop.
5. Report check: the run log's `stop trace` lines carry no serial, user path or PC name.
6. Review 3: Analog FPV Try, End; picture on, Stop; switch the goggles off and on; picture on again. Expect the 1.5.0
   order (no "permissive at an earlier start" line) after the power cycle, and the closed order with that line when
   the second picture session runs without the power cycle.
7. Review 4: picture on; pull the cable and press Stop within ~2 s, while the run log is still writing the lost path's
   stop (before `bridge stopped`). Expect the stop trace line "interrupt skipped: the checked stop of the receiver
   runs", the lost stop's lines complete, then Stopped (or the problem text if adb stayed offline).

## Cost notes

- 183-stopfix worker: most turns went to reading the stop path across three files (gui/stream.py, the launcher, deploy_goggles3) before any edit; a lane brief naming `stop_once` / `stop_receiver` / `take_guard` line ranges and the 360stop fakes (AfterSession, Cached) would have saved about 8 turns. The related run (206 files) took several minutes: a pinned list of related test files in agent-map would cut it.
- 183-stopfix review round: cheap (about 12 turns) because the fixes were exact string replacements in one script per
  file; the related run (~16 min) is the cost. A pinned related-test list would shorten it.
- 183-stopfix round 2: the first version of the new test failed on the old code for the wrong reason (the doubt text,
  and the fake stream's on_stats park point ended the session anyway); checking which assertion neg_control hit
  cost two extra turns. Write the fake without park points from the start when a test is about an interrupt.
- 183-stopfix round 3: cheap (5 turns); the 6-minute watchdog file run is the whole cost.
- 183-stopfix round 4: the cap kill was written Windows-only; a POSIX check of every subprocess call in a new harness
  path would have saved the CI round.
