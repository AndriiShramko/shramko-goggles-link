# Lane 171-coexist: the PC screen on goggles with the analog Permanent mode

Base: `b5b3a90` (NEG ref). Design: `docs/wip/train-plan/171-analog-coexist.md`. Read-only so far: no adb, no goggles,
nothing built or run.

## Status

Lead decisions after wave 2b (13.12 evening; read first, they settle the for_lead points of rev 3, C2 and the fixes):
- Rule E stays as designed: with tinkerglass installed we never write enforcing; SELinux stays permissive until
  power-off and text E2 says so. The release notes of 1.7.1 must say this case (lead writes them). Reason: harm to
  goggles is zero either way, and enforcing under a tgd session someone else starts (the tinkerglass web tool does not
  take lock L) can make tgd forget ANALOG (service.c:221-223, 275).
- B0 while C1 lands alone: fine, C1 and C2 ship together in 1.7.1 anyway.
- Text `P1_no` ("Analog FPV was left running, so the PC screen did not start. Nothing was changed on the goggles."): accepted.
- 1.7.1 keeps its own `tgd stop`; the analog package v0.5.2 will bring verbs pause/resume, fields ours/session and a
  `features` list in the channel (agreed with the analog lead 13.12); switching to them is 1.7.2, not this lane.
- Train-171 now carries the e3t fix (reach_service_mode asks an e3t device for its model): merged into this lane
  before the next stage; keep both behaviours.
- Next stages, in this order: C1b part 2 together with C1f (gate in deploy, lock L in main(), the ~10 custom fakes
  taught "no tinkerglass"); C1c; C1d (watchdog, new script hash); C1e (--uninstall); the round 2 major
  (restore_stock_ui and the `foreign` class when the su shell cannot see u:r:dji_services:s0 under enforcing: decide
  from markers we can read, never from an empty pidof); mac backend `gl_session._deploy` takes lock L or refuses B6n;
  then C2b; then one review and one goggles-safety adversary on f87cb7b..HEAD.

- [x] Design rev 3: section 6 closed with the analog lead's answers A1-A9; rules L (lock owner line), T5 (picture
  live), R (`tgd status` only with a live session), E (never enforcing while tinkerglass is installed), P (O4 radio
  after `tgd stop`), Return policy (no C+ in 1.7.1); section 7 Code plan (stages C1, C2); "Rev 3" section. Commit `742674d`.
- [ ] Stage C1: detection, refusals with zero writes, SELinux ownership, watchdog rule, `--uninstall` (design section 7).
  NEG ref for C1: `f87cb7b`.
  - [x] C1a: `orchestrator/tg_coexist.py` (TG_STATE, parse_tg_state, analog_state, tg_status_ram rule R, decide,
    TgRefused, VENDOR_RW rule V, AnalogLock lock L with lock_path/pid_alive/other_live, TEXTS) and
    `tests/test_tg_coexist_detect.py` (C1 tests 1-5 module part, 13 shell part; 52 passed, NEG OK). Commit: see git log
    (`tg_coexist: detection module`).
    Choices (safer, plan left open): T1 unread, or a `/vendor/tinkerglass` folder without an executable tgd = B3;
    `tgd status` without a parseable `ram` = B3; a live T3 whose session fields cannot be confirmed (tgd=P not a live
    tgd, Q not a UI mapping /vendor/tinkerglass, or live only by the lock) = B3; mandatory reads (end marker, uptime,
    boot_id, SELinux with both readings agreeing, /proc/locks, `state/`, WD_PROC end) missing = B3 after B8/B2b;
    /proc/locks matched by inode only (no device), so a collision gives more refusals, never fewer; UI age assumes
    CLK_TCK 100 (not read live); lock (changed in 1.9.1, B-124): a marker that names no running program is a leftover and is cleared, never a refusal;
    clearing takes several steps, so our processes go through them one at a time (`one_at_a_time`, a named mutex), and against
    the package's own command line, which has no mutex, the folder's file number and our line are checked again after it;
    known and accepted: a Git Bash session of the package writes its MSYS pid, which Windows does not know, so its marker
    reads as over (as before 1.9.1); a clock set back by more than a minute between a program's start and its line;
    take() that goes on without the marker (a dead line another program keeps open for over 2 s) is safe between copies of
    this program because the one-copy guard is taken before it (tests/test_b124_stale_lock.py pins the order);
    B6 only for a line that is there and cannot be read since the PC was started; `other_live()` by the same rule;
    VENDOR_RW refuses when /vendor's inode or /proc/locks cannot be read.
  - [x] C1b part 1: dg3 `coexist_gate(adb, log, wd_sha)` (C -> B0; B6 if T1 and lock L not held, before any
    `tgd status`; `SESSION['tg_installed']` (doubt counts as installed), `SESSION['selinux_owner']`; an answer without
    `t1=` raises RuntimeError, not a refusal: the goggles went away, today's retry path, zero writes) and
    `COEXIST_GO = ('today',)`: interim, `today_e` and `owner_tg` are refused as B3 until C1c/C1d carry rule E and the
    SELinux ownership. `sgl.stream_rounds` catches `getattr(deploy, 'TgRefused', ())` right after `TmpRefused` ->
    Fatal, never retried (C1 test 14 passes). `tests/fake_adb.FakeAdb` answers TG_STATE as "no tinkerglass".
    tgd liveness read by `case "$(cat /proc/$p/cmdline)"` (tests/test_proc_reads.py bans `tr < /proc`);
    `tg_coexist` added to the spec's hiddenimports. Commits `9d685d0` and the next one.
  - [x] C1b part 2 + C1f (base `5bbcfd0`; commit: see git log, `C1b part 2 + C1f`). `deploy` calls `coexist_gate`
    right after `vendor_gate`, before `take_guard`. Fakes taught `t1=0\nt1dir=0\ntg_check=done\n`: `Unit.shell` of
    test_fix_tmp_order (the adversary/_r2/_r3 subclasses reach it via `super()`), `FakeAdb.shell`/`ByteAdb.shell` of
    test_gui_stop_at_selinux(_adv), the web360 fake (`shell(self, cmd, timeout=None)`). Changed assert (explained):
    the 1.5.0 golden in `test_open_folder_sends_the_commands_of_1_5_0_plus_the_probe` now drops the one TG_STATE read
    before the byte-for-byte compare, after new asserts pin it (once for deploy, none for uninstall, no write before
    it, before `WD_STOP`). Strict xfail dropped: `test_deploy_gate_runs_before_any_write` passes. sgl: `take_analog_lock()`
    in `main()` after `tune_before_goggles`, before the bridge block and `deploy.Adb` (picture run, bridge path too,
    `--uninstall`; `--scan-report` never; `--selfcheck`/`--restore-usb`/report/N3 flags exit earlier); B6a/B6g/B6 ->
    `Fatal(text)` (console "Problem:", window `except sl.Fatal` problem line: no gui/stream.py change). Freed by the
    `@_frees_analog_lock` wrapper after `main()`'s own finally (`stop_once`) on every exit (functools.wraps keeps the
    `inspect.getsource(sl.main)` scans). `_analog_run_live()` also True on `LOCK.other_live()` (or an error);
    `gui/analog_runner.default_lock_path()` = `tg_coexist.lock_path()`. `tests/conftest.py`: session autouse fixture puts
    ANALOG_LOCK in pytest's temp (a live panel in the owner's %TMP% would turn main() tests into B6; Request to the
    lead: shared file). `reach_service_mode` untouched (e3t behaviour of the train merge kept). Tests
    `tests/test_tg_coexist_lock_main.py` (C1 test 5 sgl part, 11 via the detect test): NEG OK against `5bbcfd0`
    (20 failed there, 4 controls passed). Choice: the bridge path (Goggles 2/Integra) holds lock L too (design: before
    any DUML; the panel waits during such a run). Not live-verified (G8). Still open: review round 2 major (a) (GUI
    process, `selinux_wrote` from an earlier session + a TgRefused -> `restore_stock_ui` blind under enforcing),
    ordered later by the lead; mac `gl_session._deploy` lock L. stage_check (base `5bbcfd0`, 60 touched files): "pytest
    on the touched files (exit 0): 1762 passed, 11 skipped", removed assert/raises 0, flagged only "OUTSIDE: the lane
    file has no 'Files this lane owns' section". That run had no SHRAMKO_GOGGLES_BRIDGE; the 8 skip-capable files
    rerun with it (release-168's upstream, same pin f153064): 149 passed, 2 skipped (POSIX-only: SIGHUP/flock).
  - [x] (was) C1b part 2: call `coexist_gate(adb, log=log, wd_sha=sums['natartos_watchdog.sh'])`
    in `deploy` right after `vendor_gate` (it was wired in `9d685d0` and taken out again: 47 tests failed because
    their own fakes answer '' to TG_STATE -> RuntimeError). Fakes to teach the no-tinkerglass answer
    (`t1=0\nt1dir=0\ntg_check=done\n` for a command starting `D=/data/tinkerglass;`): `Unit.shell` in
    tests/test_fix_tmp_order.py and the shell overrides in test_fix_tmp_order_adversary.py, _adversary_r3.py, _r2.py,
    _r3.py; `FakeAdb.shell` in test_gui_stop_at_selinux.py and test_gui_stop_at_selinux_adv.py; the fake in
    test_web360_fixd6b_only_in_360.py (`shell(self, cmd)`, ~line 182) (or patch `dg.coexist_gate` where those tests
    already patch `vendor_gate`). Then drop the strict xfail on `test_deploy_gate_runs_before_any_write` and rerun
    every test file that greps `deploy_goggles3|stream_rounds|fake_adb|tg_coexist|shramko_goggles_link` (154 files,
    ~5 min; last run before the unwiring: 2773 passed, 47 failed, all from the fakes, test_proc_reads and the spec).
  - [x] C1c (base `4ef7fba`; commit: see git log, `C1c`): `COEXIST_GO = ('today', 'today_e')`. dg3 `_rule_e()` =
    `tg_installed` (T1 or doubt) or `selinux_kept` (per process: our permissive write made under rule E, so a later
    window run after `new_run()` never undoes it either). Rule E: `_owed()` runs no hook, `write_restore` only removes
    the restore file, `restore_enforcing` logs E2 and reads/writes/waits nothing (no `_pc_restore` even with
    `wd_pending`), `_closed_watchdog_stop` returns `'kept'` at once (no stop request, no 30 s poll), `_closed_stop`
    decides `seen` by `getenforce` (no devmem); a Permissive found under rule E is never adopted ("cause not known",
    writes nothing). Owner tinkerglass (`selinux_owner`): `selinux_permissive` logs `owner_log` (LOG_MARKER/LOG_BOOT,
    set by `coexist_gate`, new RUN_FLAGS key) and touches no devmem; reading enforcing there = B3 with no devmem;
    `tmp_probe` ignores Permissive. No-T1 adopt line now "already permissive (cause not known)". Changed test
    (explained): `test_gate_refuses_with_zero_writes` case `{STALE, Enforcing} -> B3` was the interim "B3 until C1c";
    it is now `{STALE, Permissive} -> B3` and the today_e case moved to `test_gate_lets_today_e_through_read_only`
    (returns `today_e`, `tg_installed` True, only TG_STATE read). Tests `tests/test_tg_coexist_rule_e.py` (C1 tests 6,
    7, 12): NEG OK against `4ef7fba` (12 failed there, the control passed). Choices: `stop_receiver` still returns
    'ended' (not 'finished') after a rule-E write (`selinux_wrote` stays True for E2): C1e decides for uninstall;
    after a today_e round, round 2 reads Permissive with no marker -> B3 by decide (design gap, see for_lead).
    stage_check (base `5bbcfd0`, SHRAMKO_GOGGLES_BRIDGE = release-168's upstream): "pytest on the touched files (exit
    0): 1806 passed, 7 skipped", removed assert/raises 0, flagged only OUTSIDE (no "Files this lane owns" section).
    Not live-verified (G8: today_e run on goggles with tinkerglass installed and SELinux enforcing).
  - [x] C1d (base `bee50c2`; commit: see git log, `C1d`). dg3 part (`foreign` in `UI_STATE`/`ui_state`/`_stock_ok`/
    `restore_stock_ui`) landed with the review fix (C1 test 8 in test_tg_coexist_review_fix). Watchdog
    (`goggles-mods/dist/natartos_watchdog.sh`): `TG=${WD_TG:-/vendor/tinkerglass}` (WD_TG for tests only);
    `foreign_glasses` (a dji_glasses mapping /vendor/tinkerglass, not natartos); `stock_glasses` excludes it;
    `restore_stock_ui` kills only ours, then with a foreign UI logs "tinkerglass' dji_glasses runs: the goggles' own
    one is not started beside it" and returns 0 (no `start dji_glasses`, no kill of theirs); `restore_selinux` checks
    `[ -e "$TG" ]` right after the 4-byte read and before the one write: logs "SELinux: Analog FPV (tinkerglass) is
    installed, so it stays permissive until power-off: nothing written" (restore file still used once). New hash
    `ceec061f39c9...` in `SHA256SUMS.txt` (was `3424ba7c524b...`; B8 compares against it, so an older watchdog still
    running is B8). `COEXIST_GO` += `owner_tg`. Tests `tests/test_tg_coexist_watchdog.py` (C1 tests 10 and the gate):
    NEG OK against `bee50c2` (4 failed there, the control passed); with test_tg_coexist_rule_e and test_watchdog_sh:
    51 passed. stage_check (base `5bbcfd0`, bridge set): "pytest on the touched files (exit 0): 1811 passed, 7
    skipped", removed asserts 0, flagged only OUTSIDE. Not live-verified (G8: a watchdog stop with tinkerglass installed; toybox `grep -q` on /proc maps
    of tgd's UI is the same read dg3's UI_STATE already uses).
  - [x] C1e (base `b0ccba9`; commit: see git log, `C1e`). `uninstall` calls `coexist_gate(..., kind='uninstall')` after
    `vendor_gate`, before any write. `UNINSTALL_OWNER_TG` (`owner_tg`, and rule 4's live boot session under Permissive:
    C, B1, B1_on, B1_o4, B2; uninstall touches no session) -> `_uninstall_owner_tg`: no take_guard watchdog, no SELinux
    step; `stop_watchdog` (a watchdog of ours, our hash), pkill bridge, `restore_stock_ui` (no start beside `foreign`),
    rule V remount, rm, ro, `_ours_left`; our pause marker stays (rule 3). Other states: deploy's refusals (zero
    writes) and rule E. Rule V: `_vendor_rw()` in deploy and uninstall: `tg_installed` -> `tg_coexist.VENDOR_RW`,
    `REFUSED_B10` -> `refusal('B10', changed=True)` (new arg: never "Nothing was changed", the watchdog/SELinux may be
    done); no T1 -> today's `mount -o remount,rw /vendor`. Uninstall side of for_lead 2 decided: `stop_receiver` returns
    'finished' when the only thing left is rule E's kept permissive (`_rule_e()`, not blocked), so a today_e uninstall
    ends with E2 and no UninstallFailed. Changed tests (equal or stronger): `test_fix_tmp_order` golden now pins one
    TG_STATE read for uninstall too (was "none for uninstall", C1b's interim), before any write and before WD_STOP;
    `test_deploy_guard::test_uninstall_exact_command_list` gains `tg_coexist.TG_STATE` in its place. Tests
    `tests/test_tg_coexist_uninstall.py` (C1 tests 9, 13 dg3 part; 11 passed): NEG OK against `b0ccba9` (10 failed
    there, the no-T1 control passed). stage_check (base `5bbcfd0`, bridge set): "pytest on the touched files (exit 1):
    1 failed, 2361 passed, 22 skipped" (the failure was that exact list; after the fix test_deploy_guard + uninstall +
    fix_tmp_order: 108 passed); removed asserts 0, OUTSIDE only. Not live-verified (G8 line 10, and B10 on goggles).
  - [x] Review round 2 major (a) (base `5fa27ec`; commit: see git log, `round 2 major (a)`). dg3 `restore_stock_ui`:
    before its one `start dji_glasses` (svc not running), `_tg_ui_possible()`: this run read no tinkerglass
    (`tg_installed` False) or the shell sees (getenforce not Enforcing/denied) -> today's commands; else one read-only
    TG_STATE and `tg_coexist.tg_ui_doubt(st, ours_seen)` decides from markers su can read: T1 unread or doubt in
    complete/locks/state/boot_id, `init.svc.tinkerglass(_boot)` running, a live session (session.lock in /proc/locks), a
    session file whose lock inode could not be read, or init's UI stopped with neither our receiver seen in this stop
    nor our pause marker for this boot_id -> no start, `TG_UI_UNKNOWN` + RECOVERY (returns False). `deploy`: a
    `foreign` UI at the read before the remount -> `refusal('B3', changed=True)`, inject.sh never runs. Stop hook:
    `coexist_gate` sets `tg_refused` (new RUN_FLAGS key, reset by `new_run()`) on every zero-write refusal (not after a
    pause); `stop_receiver` then sends nothing (`TG_REFUSED_STOP_LINE`, returns 'left') unless this run started the
    receiver, so an earlier run's `selinux_wrote` no longer drives a stop request (an older B8 watchdog would act),
    kill or start beside tgd's UI. Tests `tests/test_tg_coexist_blind.py` (12 passed): NEG OK against `5fa27ec` (7
    failed there, 5 controls passed). stage_check (base `5bbcfd0`, bridge set): "pytest on the touched files (exit 1):
    1 failed, 2858 passed, 22 skipped"; not reproduced: the 142 files rerun in parts all passed (348, 473, 378, 421
    passed), and one F in a part run cut by my own 590 s timeout lay in its slow tail, which then passed in full
    (421 passed): a timing-sensitive test is suspected, not named (stage_check prints no names; lead's suite run
    decides). Removed asserts 0, OUTSIDE only. Not live-verified (G8: a stop under enforcing beside tgd's UI).
    Watchdog side unchanged: under rule E it never writes enforcing while /vendor/tinkerglass exists, so after our
    write it is not blind; its `foreign_glasses` is pidof-based too (lead decides whether it needs the marker rule).
  - [x] mac backend lock L (base `8f68f70`; commit: see git log, `mac gl_session`). Choice: the mac backend never takes
    lock L, it refuses B6n (its USB guard already refuses tinkerglass' USB mode; the analog panel is Windows-side).
    `gl_session._deploy` and `run_uninstall` catch `deploy.TgRefused` (via `_tg_refused`, before `(RuntimeError,
    SystemExit)`) -> `Fatal('tinkerglass', text)`, never "Setting up ... failed", never retried, no stop (zero writes).
    `coexist_gate(kind='uninstall')` B6n carries new text `B6n_u` ("... so the receiver files were not removed.
    Nothing was changed on the goggles."). Tests `mac-app/backend/tests/test_gl_session_coexist.py` (4: the real
    `coexist_gate` with lock L not held, stream and uninstall, one TG_STATE read and nothing else; the no-T1 control):
    NEG OK against `8f68f70` (3 failed there, the control passed). stage_check (base `5bbcfd0`, bridge set): "pytest
    on the touched files (exit 0): 2863 passed, 22 skipped", removed asserts 0, flagged only OUTSIDE. Not verified on a
    Mac (CI GM).
  - [x] C1f (done with C1b part 2 above; mac `gl_session._deploy`: refuses B6n, see below): sgl `main()` lock L (picture run and `--uninstall`, never `--scan-report`/`--selfcheck`/`--restore-usb`,
    freed after `stop_once`), `_analog_run_live()` on `LOCK.other_live()`, `gui/analog_runner.default_lock_path()` ->
    `tg_coexist.lock_path()`, refusal codes to texts in sgl and `gui/stream.py`. C1 tests 5 (sgl part), 11.
- [ ] Stage C2: handover, post-stop checks, return policy, user texts (design section 7). NEG ref for C2: `a9b924b`.
  - [x] C2a (module part): `tg_coexist.py` `tg_stop_cmd(st)` (rule S text: `S_BEGIN`; marker for this boot_id ->
    `REFUSED_B4`; same `tgd=`/`ui=`/`mode=boot`, tgd cmdline, UI maps /vendor/tinkerglass, boot_id, /proc/locks readable
    else B3; T5c -> B1 (viewing) or B1_on; T5d mode != 0 -> B1_o4; `healthy=1` else B2; marker (`boot_id` + session
    line) written before `( ulimit -c 0; .../tgd stop )`; `S_END rc=`), `handover(adb, st, log, ask, session,
    on_pause)` (P1 via `ask`, None -> B5, declined -> `P1_no`; `session['tg_paused']`/`on_pause` = DONE_TG_PAUSED: set
    before S, cleared only when proven no stop was sent; no `S_BEGIN` -> RuntimeError, round lost, flag kept; timeout,
    no `S_END` or rc != 0 -> TG_STATE re-read: our marker + live -> B4, our marker + ended -> go on, no marker + live ->
    RuntimeError, no marker + ended -> B3), `UI_AFTER` + `after_stop(adb, log, clock, session)` (UI of neither tree
    >= 20 s old, 60 s bound -> B9; rule P `p_sdrs=running` within 10 s else `session['radio_not_back']`),
    `end_lines(session)` (E1 if `tg_paused`, else E2 if `tg_installed` and `selinux_wrote`; R1 if `radio_not_back`),
    `TG_RETURN_SESSION = False`, texts P1, P1_no, B5, B9, E1, R1 (REFUSALS += B5, B9, P1_no).
    Tests `tests/test_tg_coexist_handover.py` (36 passed; rule S runs in Git's sh on a stand-in /data/tinkerglass,
    /proc and marker, `tgd`/`pidof` as shell functions; NEG OK against `a9b924b`). Commit: see git log
    (`tg_coexist: handover`). Choices (plan left open, safer
    side): declined P1 is refusal `P1_no` (new text, "Nothing was changed"); the shell itself refuses B4 on our marker
    (a stale C can never stop twice); a marker write that fails = `REFUSED_B3`, no stop; the shell checks tgd by its
    cmdline only (not `session.lock`).
  - [x] C2b wiring (base `038d609`; commit: see git log, `C2b`). dg3: `coexist_gate(..., ask=None)` on `C` ->
    `_tg_handover` (tg_coexist `handover` with `session=SESSION`, `on_pause=_tg_on_pause`, then `after_stop`; any
    TgRefused there sets `tg_refused`, so the stop hook sends nothing) -> owner tinkerglass, `owner_log` LOG_MARKER,
    returns `owner_tg` (rule S and the UI wait before `take_guard`, any remount, inject.sh). `deploy(..., ask=None)`:
    `_STEP_DONE` reset moved before the gate, `DONE_TG_PAUSED` re-added while `SESSION['tg_paused']` (later rounds), own
    try/except around the gate logs `stopped_before_selinux_line` on Ctrl+C after the pause. `stopped_before_selinux_line`:
    with the pause never "nothing was changed", own part `DONE_TG_PAUSED: TG_PAUSED_TAIL` (not "the stop undoes it").
    Later rounds: decide rule 3 (marker -> owner_tg, B4/B7/B7b) unchanged, and the shell's own marker check: one `tgd
    stop` per power-on; every B code stays TgRefused -> Fatal in `stream_rounds` (no retry). sgl: `--pause-analog`
    (`PAUSE_ANALOG_FLAG`, FLAGS, help lines; never passed to the sender); `pause_ask(argv, hooks)`: the flag = yes (says
    P1 and the pause), else the window hook `ask_pause`, else None; `stream_rounds` passes `ask=` only when not None (the
    1.3.0 call otherwise: deploy's B5); `tg_end_lines(deploy, sys.exc_info()[1])` in main()'s finally after `stop_once`
    and `sampler_stop` (test_feedback_offer pins those two adjacent) (E1/E2/R1 said once; a line already in the pending
    problem text is not repeated). Also fixed (lane's own, from C1b part 2): `import functools` moved into
    `_frees_analog_lock`, so tests/test_analog_runner.py's light-import pin before `--analog-run` passes again (it
    failed since `4ef7fba`). `tmp_refused_text` (H8) ends
    with E1 after a pause. gui/stream.py: `WindowHooks.ask_pause` answers no and logs it (no P1 dialog yet: P1_no,
    zero writes; Wiring debt below). Changed tests (explained): `test_tg_coexist_detect` C1 interim B0 -> B5 (decision C
    with no `ask` = B5, same zero-write asserts) in `test_gate_refuses_with_zero_writes` and
    `test_deploy_gate_runs_before_any_write`; `test_gui_launcher_hook`'s fake `deploy` accepts `ask=None` (the window now
    passes P1's answer; no assert touched). Tests `tests/test_tg_coexist_c2b.py` (12 passed; C2 tests 1, 3, 5, 6, 7, 8
    at deploy/launcher level): NEG OK against `038d609` (12 failed there). `TEXTS['B0']` is now unused (kept: lead
    decides). Wiring debt: GUI P1 dialog (gui/ui + 8 i18n files; closes in the UI stage; test: the window's `ask_pause`
    returns the person's answer). stage_check (base `5bbcfd0`, bridge set): "pytest on the touched files (exit 0): 3059
    passed, 24 skipped"; flagged only OUTSIDE and the one removed assert `test_tg_coexist_detect.py:388` (B0 -> B5,
    explained above; the same zero-write assert stays). The first run (before the two fixes) had 1 failed, named by
    a rerun with -rf: test_feedback_offer (end lines between stop_once and sampler_stop); fixed. Not live-verified
    (G8 steps 8-9: P1, rule S, UI back, rule P, E1).
  - (was) C2b (dg3, sgl, gui wiring; needs C1b part 2 first, the gate is not in `deploy` yet): `DONE_TG_PAUSED` and
    `coexist_gate` on `C` -> `handover` (instead of B0) with `ask` from the caller, then `after_stop` before
    `take_guard`/`inject.sh`, and rule S before any `remount`; `deploy` unwind (`_STEP_DONE` reset moves before the
    handover, own try/finally, `_done(DONE_TG_PAUSED)` mirrored from `on_pause`); `stopped_before_selinux_line` and the
    H8 text: E1 with DONE_TG_PAUSED, never "nothing was changed"; owner tinkerglass on later rounds (C1c). `sgl`:
    `--pause-analog` (else `ask=None` -> B5), `stream_rounds` later rounds through the marker rule (B4/B7b terminal,
    no further DUML send), `end_lines(SESSION)` printed on every exit, Ctrl+C included. `gui/stream.py`: P1 dialog after
    the reads as `ask`, the end lines. C2 tests still owed at that level: (3) `inject.sh` only after `after_stop`, (6)
    second round same/other `boot_id`, own lock line, our watchdog, Fatal with no further DUML send, (7) Ctrl+C after
    DONE_TG_PAUSED -> E1, (8) exit after C -> E1.
- [ ] G8 coexist checklist (lead, goggles lock; design section 5).
- [x] Goggles-safety adversary round 2 on rev 3 (at `31362b9`, read-only): HOLD, 2 major (lock L scope and timing;
  later rounds: lock re-entry, B8 on our own watchdog, terminal refusals, no second `tgd stop`), 6 minor; rev 4 due.
- [x] Design rev 4: all 8 round-2 findings applied, none refuted (section "Adversary round 2"): lock L in `main()`
  before any adb/DUML, held to `stop_once`, never on `--scan-report`, CLI path order, re-entrant; kill-server rule;
  T1 decision order (B8 by watchdog hash, B2b by uptime, marker rule -> B4, liveness not file); T9, T10, rule V (B10);
  `TgRefused` never retried; due = `was_analog`; B6a/B6g, B7b, B9; rule S marks and 60 s bound; Code plan C1/C2 and
  tests updated. Commit `7c3ff4b`.
- [x] Independent review of `f87cb7b..6f52fc6` (read-only): HOLD. 1 major: `after_stop` takes a stock UI while
  tinkerglass' UI still runs (design step 5 "one UI"; fix before C2b). Minor: `RULE_R` cached per process (key by
  boot_id + tgd pid or reset per run); no analog.conf reads as mode=0 (decide and rule S), design says doubt; one
  SELinux reading accepted when the other is unreadable; lock takeover read-unlink not atomic. Tests: 3028 passed,
  2 failed in `test_gui_spec_lane_modules.py` (gui.analog* hiddenimports; also fail on the `f87cb7b` spec: not this
  lane); NEG OK for detect (f87cb7b), the terminal test (sgl only) and handover (a9b924b).
- [x] Goggles-safety adversary on the code `f87cb7b..60bc281`: HOLD. Tests `tests/test_tg_coexist_adversary_code.py`
  (8 strict xfails, each fails on today's code with `--runxfail`; coexist files 96 passed, 9 xfailed). Major: (1)
  `after_stop` takes a stock UI beside tinkerglass' UI, and two stock UIs (still open); (2) the stop hook after a
  zero-write refusal: `restore_stock_ui` sends `start dji_glasses` beside tgd's UI (no `foreign`, C1d), and `stop_once`
  reaches it via `SESSION` flags never reset per GUI run (`unrestorable` only set True, dg3:716): C1d (or a per-run
  reset) must land with C1b part 2; (3) no lock L held by this run (mac `gl_session`, Windows until C1f) gives B6
  "Another program is working". Minor: `RULE_R` per process (None -> B3 for every later GUI run); a refusal after
  DONE_TG_PAUSED still says "Nothing was changed"; t1dir without tgd (tinkerglass Remove leaves busy versions or
  leftovers, tg install.c:639-656) is B3 with "Remove" advice, a loop. Commit: see git log (`adversary on the code`).
- [x] Fix stage after both reviews (base `f87cb7b`, pre-fix code `11b82fc`). Commit: see git log (`review fixes`).
  Fixed, each with a test that fails on `11b82fc` (`tests/test_tg_coexist_review_fix.py` 25 of 27 fail there, the 2
  others are pins: absent analog.conf = C, a plain dead-owner takeover; NEG OK; the adversary's 8 strict xfails now
  pass, markers dropped):
  - major `after_stop` (both findings): ready only when the read shows exactly one dji_glasses, tg=0, ours=0, >= 20 s
    old, read again every poll (not sticky); a tg UI beside a stock UI, or two stock UIs, wait to 60 s -> B9, only
    UI_AFTER sent (inject.sh never).
  - major stop hook beside tgd's UI (C1d dg3 part landed before C1b part 2): `UI_STATE`/`ui_state` class `foreign`
    (dji_glasses mapping /vendor/tinkerglass), `_stock_ok`/`_nothing_visible` see it, `restore_stock_ui` never sends
    `start dji_glasses` or a kill to it. `dg3.new_run()` (called in sgl `main()` before `deadman.install`, GUI runs
    included) resets `unrestorable`, `tg_installed`, `selinux_owner`, `tg_paused`, `radio_not_back` and rule R;
    `selinux_wrote`/`selinux_addr`/`blocked` stay per process on purpose (dg3:56, an owed restore). The golden of
    test_fix_tmp_order maps the new UI_STATE to 1.5.0's text. Still open for C1d: the watchdog part (wd
    `stock_glasses`, rule E check, new hash); "skip stop_receiver after a zero-write TgRefused" not done (the foreign
    class removes the harm; the lead may still want it).
  - major B6 without lock L: own code `B6n` ("cannot check it from here", no other program named).
  - minor: rule R keyed by (boot_id, session tgd, live tgd pids) and reset by `new_run()`; refusals after
    DONE_TG_PAUSED via `tc.refusal(code, paused)`: no "Nothing was changed", E1 appended; analog.conf: TG_STATE
    `t5d_rc` (absent = mode 0 as tinkerglass reads it, entry.c:396; unreadable or unreported = doubt B3), rule S
    `M=$(sed ...) || r B3` (design section 2 says so now); `_sel` needs both readings; lock L takeover = rename to a
    tombstone, re-check the owner line, else put back + B6; a failed owner write removes the new dir + B6.
  - Not fixed (major, scope): the rest of C1/C2 (C1b part 2 wiring, C1c, C1d watchdog part, C1e, C1f, C2b) as listed
    above; production still behaves as 1.7.0 (gate not in `deploy`). Reviewer order kept: C1f with C1b part 2, C1c
    before C2b. mac-app: plan item for C1f: `gl_session._deploy` takes lock L or refuses `B6n` (not done).
  - Tests: every `test_*.py` that greps `deploy_goggles3|stream_rounds|fake_adb|tg_coexist|shramko_goggles_link|
    UI_STATE|ui_state|restore_stock_ui|new_run` (158 files): 2913 passed, 9 skipped, 1 xfailed (the strict xfail
    `test_deploy_gate_runs_before_any_write`, C1b part 2), 0 failed.
  - Not fixed (minor, needs a design call, for the lead): t1dir=1 without tgd (tinkerglass Remove leftovers,
    tg install.c:639-656) stays B3 with the "Remove" advice.
- [x] Review round 2 on the fix `e182b98` (read-only): HOLD. Verified fixed: `after_stop` one UI (both majors), `B6n`,
  the minors; NEG OK against `11b82fc` (review_fix + adversary files: 25 failed, 2 passed there); 162 grep-matched files
  2944 passed, 9 skipped, 1 xfailed, 0 failed. Still open, major: (a) stop hook beside tgd's UI while the goggles are
  enforcing: tgd's UI runs in u:r:dji_services:s0 (tg boot.rc:11-12), so the su shell sees no dji_glasses, `foreign`
  never shows, svc=stopped -> `restore_stock_ui` sends `start dji_glasses`; `stop_once` still reaches it because
  `selinux_wrote` survives `new_run()` (scratchpad probe: both True). Must be closed before C1b part 2: no start while
  tinkerglass is installed (T1 or doubt) and the shell is blind, or no `restore_stock_ui` after a zero-write
  TgRefused. (b) rest of C1/C2 not done (gate not in `deploy`). Minor: `B6n` missing from the design; UI_AFTER/UI_STATE
  count unreadable maps as "neither tree" (not doubt).
- [x] Independent review of `f87cb7b..f43f97f` against rev 4 (read-only): SHIP. Every rule of section 3 has code and a
  test (L, kill-server, T1 order, V, E, owner tinkerglass, C order with rule S/P and B9, terminal, return policy,
  unwind, UI classes, uninstall owner tinkerglass). Without tinkerglass the path changes only by one read-only TG_STATE
  per deploy/uninstall round, the `foreign` grep in UI_STATE, the adopt line, lock L on the PC, `--pause-analog`.
  NEG OK: c2b vs `038d609` (12 failed), blind vs `5fa27ec` (7 of 12), uninstall vs `b0ccba9` (10 of 11), mac coexist vs
  `8f68f70` (3 of 4). stage_check base `f87cb7b`: "3 failed, 5329 passed, 32 skipped"; the same 313+ files rerun with
  -rf: "2 failed, 5330 passed, 32 skipped", both `test_gui_spec_lane_modules` (fail at `f87cb7b` too: not this lane);
  the third was not reproduced in that rerun nor in the two partition runs (5bbcfd0 set 3059 passed; 164 extra
  files 2292 passed): a flaky test, not named. Removed asserts flagged over `f87cb7b`: 3, all from the e3t merge
  (test_gui_u161_integra:64, test_libusb0_device:124,126); over `5bbcfd0`: detect:388 (explained in C2b). Minor:
  (1) `_tg_handover` sets `tg_refused` after `tgd stop` too (B4, B9), so the stop hook logs TG_REFUSED_STOP_LINE "this
  run changed nothing" after a pause (dg3:1308, 2319); (2) the window answers no to P1 (wiring debt) and shows P1_no
  "was left running" though nobody was asked (gui/stream.py:1001); (3) `AnalogLock._mkdir` lets FileNotFoundError or
  PermissionError (TMP missing or read-only) out of `main()` on every PC (tg_coexist.py:442); (4) `_tg_ui_possible`
  with `tg_installed` None and an empty TG_STATE answer under enforcing skips `start dji_glasses` with "Analog FPV is
  installed" on goggles without it (dg3:1654). Not live-verified (G8 coexist checklist).
- [x] Goggles-safety adversary on `f87cb7b..1a23dbe` (read-only; commit: see git log, `adversary final`): HOLD, 1 major.
  Tests `tests/test_tg_coexist_adversary_final.py` (2 strict xfails, both fail with `--runxfail`; 1 control passes).
  Major: no boot-mode read anywhere; the e3t merge routes a Goggles 3 switched on by charging (bootmode 1, the 13.12
  field finding) to the Goggles 3 path once it answers ZV902, and deploy then writes SELinux, remounts /vendor, starts
  inject.sh, and the stop sends `start dji_glasses` in a charger boot; tinkerglass refuses that boot (tgd boot.c:95-105).
  Fix: a read-only `/sys/devices/platform/soc/soc:bootmode/bootmode` read in deploy's (and uninstall's) read-only gate,
  refuse with zero writes unless it reads `0` (unreadable: lead decides); G-e3t must not run the console on a charger
  boot until then. Minor: TG_REFUSED_STOP_LINE "changed nothing" after `tgd stop` + B9/B4 (= review minor 1, test 2);
  review minors 3-4 confirmed; `selinux_kept` per process makes restore_enforcing say E2 "Analog FPV is installed" on a
  later run in the same window after Remove (dg3:745); UI_AFTER/UI_STATE read unreadable maps as "neither tree" (grep
  exit 2 = doubt). Checked, no hole: enforcing writes (PC `restore_enforcing`/`write_restore`/`_closed_*` under `_rule_e`,
  watchdog `[ -e $TG ]` before its one write), `tgd stop` once (shell marker per boot_id; C needs a live session), stale
  files (session by live tgd + UI maps, T5b age, marker boot_id), lock L order in main() and re-entry. Not live-verified.
  stage_check (base `5bbcfd0`, bridge = release-168's upstream): "pytest on the touched files (exit 0): 3060 passed, 24
  skipped, 2 xfailed"; flagged only OUTSIDE and detect:388 (explained in C2b); skip reasons not printed, count = C2b's.
- [x] Fix stage after the review and the adversary final (base `0c826b0` = NEG ref; commit: see git log, `final fix`).
  Major fixed (charger boot): `TG_STATE` also reads `tc.BOOTMODE_PATH` (/sys/devices/platform/soc/soc:bootmode/bootmode,
  `cat`, read-only, no new adb command); `parse_tg_state` -> `st['bootmode']` (None when not read; not a doubt item).
  `coexist_gate` (deploy and --uninstall, before `take_guard` and any write, with or without tinkerglass) refuses a
  value other than `0`: TgRefused `B11` (`B11_u` for --uninstall; terminal -> Fatal, mac backend too), sets
  `tg_refused` + `charger_boot`, so the stop hook sends nothing and logs `BOOT_REFUSED_STOP_LINE`. Not read (older
  firmware, or an answer without the line, as every existing fake gives): today's path, no log line: lead decides (tgd
  itself refuses an unreadable boot mode, boot.c:98-100). Strict xfail dropped on
  `test_charger_boot_goggles3_gets_no_write` (passes). G-e3t may run again only after this lands (not live-verified).
  Minors fixed: (1)=(adversary 2) stop line after `tgd stop` + B4/B9 is `TG_PAUSED_STOP_LINE` (DONE_TG_PAUSED +
  TG_PAUSED_TAIL), still nothing sent; strict xfail dropped on `test_stop_after_pause_and_b9_never_says_changed_nothing`;
  (2) window: `WindowHooks.ask_pause.no_dialog = True` -> handover refuses `P1_win` (names `--cli --pause-analog`), the
  console's real "no" stays `P1_no`; the c2b pin `ask_pause(...) is False` kept; P1 dialog stays wiring debt (UI stage);
  (3) `AnalogLock._mkdir` turns any other OSError into TgRefused `B6t` (Fatal in main(), no adb); (4) `TG_UI_UNKNOWN`
  is neutral now, `_tg_ui_possible` returns it + `TG_UI_INSTALLED` only when the read shows T1 installed, else
  `TG_UI_UNCHECKED` (the blind test's `TG_UI_UNKNOWN in line` assert kept); (5) `restore_enforcing` under a kept
  rule-E write with `tg_installed` False logs `E2_KEPT` ("made it permissive in an earlier run while Analog FPV was
  installed"), not E2. Also: F811 noqa on the adversary file's `clock` fixture parameter (ruff failed on it at `0c826b0`).
  Not fixed, for the lead: UI_AFTER/UI_STATE `grep` exit 2 (unreadable maps) still reads as "neither tree" (UI_STATE is
  pinned by the 1.5.0 golden of test_fix_tmp_order; a change there needs the golden map); the B11 text when the boot
  mode cannot be read (see above). Checked, no change: the adopt line "Analog FPV is installed" (dg3 ~840) runs only
  when `selinux_wrote` is False, so there `_rule_e()` is True only from `tg_installed`. Tests `tests/test_tg_coexist_final_fix.py` (10) + adversary final (3): NEG OK against `0c826b0`
  (11 failed, 2 controls passed there). stage_check (base `5bbcfd0`, bridge = release-168's upstream): "pytest on the
  touched files (exit 0): 3082 passed, 24 skipped" (0 xfailed: both adversary xfails pass); flagged only OUTSIDE and
  detect:388 (explained in C2b); skip count = C2b's. Not live-verified (G8: charger boot refusal on G-e3t, P1_win in the
  window, E1 path).
- [x] Second review round on `5a8a786` (read-only): SHIP. Major (charger boot) fixed: the boot mode is read in
  `coexist_gate` before `take_guard` in deploy (dg3:1359 < 1365) and --uninstall (2425 < 2428), B11 with or without
  tinkerglass, stop hook sends nothing. NEG against `0c826b0`: NEG OK (11 failed, 2 passed). stage_check over
  `5bbcfd0` (bridge release-168): "pytest on the touched files (exit 0): 3082 passed, 24 skipped"; flags OUTSIDE and
  detect:388 (C2b). 15 of the 24 skip reasons checked: Linux only; 9 not printed. Minors for the lead: (1) unread boot
  mode passes with no log line, so a normal-boot G8 log cannot show the guard works (log the value read); (2) tgd also
  skips aging modes (boot.c:106-112, `/data/dji/amt/state`), the gate does not; (3) `restore_stock_ui` still sends
  `start dji_glasses` on a charger boot outside the gate (mac `--stop-receiver`; stop_once after a gate RuntimeError
  with an earlier run's `selinux_wrote`). G-e3t may resume on the train with this commit; not live-verified.

## Cost notes

- Second review of `5a8a786`: about 20 turns; most wall time went to stage_check (14 min) plus one restart, because
  this worktree has no `_upstream/goggles-bridge` and the lane does not name the bridge path; a lane line "bridge =
  C:/dev/ggl-wt/release-168/_upstream/goggles-bridge" would have saved the 3-turn restart.

- Final fix stage: about 25 turns; most went to text collisions (a neutral text that still contained the word the test
  bans, an existing assert that pinned the old wording) and to the long stage_check; a lane list of the asserts that
  pin each user text (test:line) would have saved ~4 turns.

- Adversary final: most turns went to reading the 1900-line lane Status and diff; a 20-line "what changed per file"
  digest at the top of Status would have saved ~5 reads.

- Review of `f87cb7b..f43f97f`: about 45 turns, most of them waits. stage_check over `f87cb7b` takes 27 min (the e3t
  merge adds 164 GUI/browser files) and names no failure, so naming 3 cost a 14-min partition run and a 27-min rerun.
  A stage_check `-rf` (print failing names) and a lane note "review range = 5bbcfd0 set + the merge's extra set" would
  have saved ~8 turns and 40 min.

- C2b: about 25 turns. Most went to reading the launcher/window entry points (stream_rounds, main's finally, WindowHooks)
  and the existing deploy fakes; the 12-minute stage_check ran once in the background. A lane note "deploy fakes: only
  test_gui_launcher_hook lacks **k" and "FakeAdb owns `self.ui`" would have saved 2 turns.

- C1e + round 2 (a) + mac lock L: about 50 turns, over budget. Most went to three 12-minute stage_check runs (any dg3 edit
  touches 142 test files) and to hunting one unnamed failure: stage_check prints only 60 files and no failing test
  names, so I rebuilt its list (scratchpad hits.py) and reran parts. A stage_check option that prints `-rf` failures
  would have saved ~6 turns; writing edit scripts with newline='' from the start would have saved one (CRLF mismatch).

- C1c + C1d: about 30 turns; most wall time went to two stage_check runs (10 min each, 150+ files, because any dg3
  edit touches `deploy`) and the 5-minute watchdog shell tests; the turns went to reading the dg3 SELinux and stop
  paths. Reusing test_fix_tmp_order's `Unit` and watchdog_harness made both test files one write each. A lane note
  "stage_check on dg3 = 10 min, run it once per stage in the background" would have saved a planning turn.

- C1b part 2 + C1f: most turns went to finding a way to free lock L on every exit of `main()` without breaking the
  `inspect.getsource(sl.main)` scans (a wrapper with functools.wraps) and to the stage_check run; the lane's fake list
  was exact (one `Unit.shell` fix covered 5 files). A lane note naming the source scans of `main()` would save a turn.

- Review round 2: most turns went to the 5-minute run of 162 files and tracing the blind (enforcing) stop path; a
  lane note "tgd's UI is in dji_services, invisible to su under enforcing" would have pointed at the gap at once.

- Review fix stage: most turns went to the golden of test_fix_tmp_order (a read-only command text pinned to 1.5.0)
  and to reading the dg3 stop path; a lane note naming the goldens that pin command texts would have saved a run.

- Adversary on the code: most turns went to tracing the refusal's way out (stream_rounds -> stop_once ->
  stop_receiver -> restore_stock_ui) and the SESSION resets; a lane note naming what runs after a Fatal and which
  SESSION flags persist across GUI runs would have saved ~3 reads.

- Review of `f87cb7b..6f52fc6`: most time went to the 5-minute run of 166 grep-matched test files; a lane note
  marking known pre-existing failures (gui spec lane modules) would have saved the extra NEG run on the spec.

- C2a (module part): few turns (about 15); the design's exact rules plus the C1 test helpers (`base`, `posix_sh`)
  made the module and its shell tests a single write. What would make C2b cheaper: finish C1b part 2 first (the
  custom fakes), since every `deploy` change otherwise costs a 5-minute run of 154 files.

- C1a-C1b part 1: most turns went to the broad test run (154 files, 5 min) showing that ~10 custom fakes answer ''
  to any new goggles read, plus the repo bans (`tr < /proc`, spec hiddenimports); a lane note listing the custom
  fakes that a new `deploy` read must teach, and the static source scans (test_proc_reads, test_spec_hiddenimports),
  would have saved ~3 turns and one 5-minute run.

- Rev 4 (design only): most turns went to re-checking the adversary's cites (sgl rounds and kill-server, the package's
  lock path in `_wt/analog-channel/release/v0.5.1`, tg install.c/session.c/entry.c); a lane note giving the real
  package path (not only the zip hash) would have saved ~2 reads.

- Adversary round 2: most turns went to locating tinkerglass' stop, boot-trigger and /vendor-lock code and the
  package's lock code; a lane note with those cites (session.c stop path, boot.rc, install.c:126, analog_cli.py:216-260)
  would have saved ~4 reads.

- Rev 3 (design only): most turns went to checking the C+ question across our code (sgl, dg3, wd, 1.3.2 notes) and
  re-checking tinkerglass cites the answers named; a lane note listing where our code touches adbd, sys.usb.config and
  the DUML service-mode command would have saved ~3 reads.

## B-051 (25.12.2026): installed and not running was refused on every real power-on

Decision 5 of the design never went live. `TG_STATE` asks `getenforce` and `/sys/fs/selinux/enforce`; under enforcing the
policy of 01.00.1600 refuses both to `u:r:su:s0`, and `/proc/uptime` too, so `sel` and `uptime` were doubt and `decide`
said B3 before it came to `today_e`. The fakes said `Enforcing`. What that policy (read from our goggles with
`cat /sys/fs/selinux/policy`, parsed on the PC) does allow under enforcing: `/proc/locks`, `boot_id`, `/data`, `/vendor`,
the `init.svc.*` properties, `bootmode`, `/proc/self`. Not allowed: `/data/local/tmp`, processes of `dji_services`.

- `_sel`: `Permission denied` and no reading that says permissive = enforcing (as `_shell_blind` already had it).
- `uptime`: from `cut`'s own start time in `/proc/self/stat` when `/proc/uptime` is closed.
- `today_p`: permissive, no session, nothing of tinkerglass running (all readable then): our own run under rule E leaves
  the goggles so until the power-off, so the second Start and a reconnect round were B3 as well.
- `leftover`: `/vendor/tinkerglass` without its `tgd`, what a Try leaves after the power-off: goes on like installed (the
  watchdog's rule E reads the same folder), refused when anything of it still runs.
- The three-minute wait after power-on (B2b) is for an installed program only: beside a `leftover` nothing can start.
- Review: `/vendor` held by an installer is B10 before anything starts; a `tgd` or a tinkerglass UI without a session is
  B3 under enforcing too; a failed start in `today_p` ends its watchdog; `--uninstall` under rule E removes its files.
- Live on our Goggles 3 (01.00.1600, 25.12.2026), each after a restart, two starts in one power-on: after a Try
  (`leftover`: `today_e`, then `today_p`), and installed with Boot off (`today_e`, then `today_p`): the PC screen came up.
