# Lane 171-assistant: DJI Assistant 2 is never ended by force (PR #342) and the bridge launcher rig (PR #328)

Base: `origin/train-171` (fb36995). Branch `lane/171-assistant`, worktree `C:/dev/ggl-wt/171-assistant`.

Owner's words (lead prompt): "never end DJI Assistant 2 by force; ask before closing it ... While Assistant runs,
nothing may be sent to the goggles on any path, and the default answer to closing it is No." train-171 changed
`reach_service_mode` for the e3t fix (asks an e3t device for its model): both behaviours stay.
How this lane meets it: PR #342 and PR #328 come in as merge commits of their unchanged heads; conflicts are resolved
in the merge commit (train-171's e3t text plus #342's `assistant_gate`); the CI cause of #342 is fixed by our commit.

## Files this lane owns

PR #342: `README.md`, `docs/i18n/README.es.md`, `docs/i18n/README.fr.md`, `docs/i18n/README.hu.md`,
`docs/i18n/README.it.md`, `docs/i18n/README.nl.md`, `docs/i18n/README.pl.md`, `docs/i18n/README.tr.md`,
`docs/i18n/README.zh-Hans.md`, `docs/releases/1.7.0.md`, `docs/warnings.md`, `gui/home.py`, `gui/host.py`,
`gui/jsapi.py`, `gui/stream.py`, `gui/texts.py`, `gui/ui/i18n/en.json`, `gui/ui/i18n/fr.json`, `gui/ui/i18n/hu.json`,
`gui/ui/i18n/pl.json`, `gui/ui/i18n/ru.json`, `gui/ui/i18n/tr.json`, `gui/ui/i18n/uk.json`, `gui/ui/i18n/zh-Hans.json`,
`gui/ui/shell.html`, `orchestrator/winpnp.py`, `scripts/simulate_waiting.py`, `shramko_goggles_link.py`,
`tests/conftest.py`, `tests/test_assistant_safety.py`, `tests/test_bridge_launcher.py`, `tests/test_bridge_texts.py`,
`tests/test_device_profiles.py`, `tests/test_gui_contract.py`, `tests/test_int_pr73_order.py`, `tests/test_n3_check.py`,
`tests/test_n3_report.py`, `tests/test_web360_fixd6c_launcher_gates.py`,
`tests/test_web360_fixd6c_review_adversary.py`.
PR #328: `tests/test_bridge_launcher.py`.
Our fix of the CI cause: `.github/workflows/ci.yml` (see Status). Our test: `tests/test_assistant_e3t.py`.
Status file: `docs/wip/171-assistant.md`.
Lead decision 14.12: `orchestrator/bridge_goggles2.py` is granted to this lane for the M1 fix; no other 1.7.1 lane
touches it. M1 test files: `tests/test_assistant_bridge_reconnect.py`, `tests/test_assistant_adversary.py`.
Merge of train-171 (24f5e55, step 9): `tests/test_analog_wiring.py` (semantic conflict, see Status step 9).

## Lead decisions 14.12 (2)

Copied word for word from the lead's decisions 14.12 (wave 2e), section "Assistant, lane 171-assistant (after M3, origin
2d7f089)":

A1 orchestrator/winpnp.py _processes(): a failed process snapshot fails closed on every path that reaches the goggles. Retry once, then raise AssistantUnknown, handled like AssistantOpen (nothing sent, nothing ended). Console text, English constant: "Could not check whether DJI Assistant 2 is running. Close it if it is open, then start again." The window path shows the existing AssistantOpen text. No new i18n key: the analog lane owns gui/ui/i18n/*.json.

A2 The "never ended by us" protection covers every process that can show the DJI Assistant 2 window: DJI Assistant 2.exe and DJIBrowser.exe, visible or hidden. "End it?" is offered only when neither runs and DJIService.exe is the only DJI process left; then two yeses, as #342 shipped. Why: a firmware update is started from and shown in the Assistant window, and ending a window process could cut it. This is also the default for the open question "may DJIService ever be ended": only alone, after two yeses.

A3 The end-of-run read-only adb reads with no Assistant check after an Assistant appeared mid-run: known minor, for 1.7.2. Write it under "Known for 1.7.2" in the lane file.

## Lead decisions 14.12 (3)

Copied word for word from the lead's decisions 14.12 (wave 2f), section "Assistant, lane 171-assistant (after fix 10,
origin 1246e64)":

A4 Round-4 minor R4-2: in orchestrator/winpnp.py _snapshot, a Process32NextW failure other than ERROR_NO_MORE_FILES (18) makes the list unknown (return None), so the retry and then AssistantUnknown apply. Test with the fake kernel32.

A5 The start gate (dji_assistant_processes and every caller that decides "Assistant is open") also refuses when DJI Assistant 2.exe or DJIBrowser.exe runs from any folder, by name over every process (the safe side: it only refuses a start). The refusal text names the program file name, never its folder.

From the lead decisions 14.12 (wave 2g additions, evening):

A6 (lane 171-assistant): after the person's yes, close_dji_assistant sends WM_CLOSE only to windows of processes whose folder is read and lies in the DJI Assistant 2 folder; a DJIBrowser.exe or DJI Assistant 2.exe from any other folder is only named in the refusal, never closed. _terminate opens the process with PROCESS_TERMINATE | PROCESS_QUERY_LIMITED_INFORMATION and calls TerminateProcess only when QueryFullProcessImageNameW on that same handle ends in DJIService.exe and its folder is the Assistant folder (round-5 minors 1 and 2). An unreadable folder is never closed or ended, and still refuses the start.

From the lead decisions 14.12 (wave 2h, night):

A7 (lane 171-assistant, stage 15): (1) WM_CLOSE: open each target pid with PROCESS_QUERY_LIMITED_INFORMATION, check the image path on that handle with in_assistant_folder, keep the handles open while posting, close them in finally. (2) When the second yes ended nothing (folder unreadable or not the Assistant folder), the window and the console show the not-ended text (ASSISTANT_NOT_ENDED_TEXT, a 'assistant_not_ended' state in the window), never the 'End it?' text again; assistant_gate still raises AssistantOpen for that row (test).

## Status

- [x] 1. Merge PR #342 head 11067c0 (`git merge --no-ff pr-342`, commit 02c0d75); conflicts: `shramko_goggles_link.py`
  bridge_path (kept train-171's `not_goggles3_text(..., bridge_run_of(argv))`, took #342's `assistant_gate()` in place
  of the old read-only Assistant line), `gui/ui/shell.html` inline English block (regenerated by
  `scripts/sync_shell_i18n.py` from the merged `en.json`). `reach_service_mode` merged without conflict: #342's
  `assistant_gate()` runs at the top of every round, before train-171's e3t identity request (inside `Goggles.open`).
  stage_check on the merge: 2223 passed, 4 skipped (exit 0) on the touched files.
  Removed asserts flagged by stage_check, all in #342's own commits, each replaced:
  `test_bridge_launcher.py:94` kills == [] kept in both new tests (plus run == []); `:97` the "does not close it" line
  is replaced by `pytest.raises(sl.AssistantOpen)` (owner's new rule: the bridge path stops);
  `test_bridge_texts.py:97` replaced by two asserts on the new launcher description;
  `test_device_profiles.py:195-196` (WM_CLOSE then terminate) pinned the behaviour #342 forbids, replaced by
  `tests/test_assistant_safety.py` (22 tests: a window is never ended, background only after a second yes);
  `test_n3_check.py:360`, `test_n3_report.py:229` allow only `winpnp.dji_assistant_processes` (a process list, no USB)
  among winpnp calls; Adb, find_adb, reach_service_mode and every other winpnp call stay forbidden.
- [x] 2. CI cause of #342: not its code. Run 49116362292 (pull_request, head 11067c0): windows G4 hit
  `gates.py --timeout 1800` at 1800.1 s with 95 % done (last test started
  `test_web360_session.py::test_deovr_direct_hook_armed_after_full_screen_settles`, no faulthandler dump); the push
  run 49116356448 of the same commit passed, windows G4 1773.4 s. main's windows G4: 1607.5 s, 1792.0 s, 1590.7 s
  (runs 49153872684, 49152464399, 49155206132). Fix (our commit): `.github/workflows/ci.yml` gate 2700 s, gates step
  55 min, job 65 min. New test of ours `tests/test_assistant_e3t.py` (3 tests): with Assistant open the e3t device gets
  not even 00/ff on the console and the bridge path; with it closed it is asked as before. NEG OK against
  origin/train-171 (files `shramko_goggles_link.py`, `orchestrator/winpnp.py`; 2 failed on the old code, at the
  "nothing reached the goggles" assert).
- [x] 3. Merge PR #328 head 9546b49 (commit e6b814d), no conflicts after #342's edits of `tests/test_bridge_launcher.py`.
  Test-only diff read line by line: `main_rig` replaces `sl.os` with a proxy that answers `name == 'nt'` and delegates
  the rest; nothing else changes. With #342's `assistant_gate()` in `main()` the proxied `os.name` reaches only
  `elevated_restore` (needs `--restore-usb`) and `_stdout_is_shown` (only when stdin is a console, never under pytest).
  `tests/test_bridge_launcher.py` 22 tests pass here (Windows, Python 3.13); the 3.14-on-Linux failure of issue #324
  could not be reproduced here.
- [x] 4. Tests the changes touch after both merges. Last `stage_check.py --base origin/train-171 --run` (e6b814d):
  "pytest on the touched files (exit 0): 2226 passed, 4 skipped in 198.65s"; "files outside the lane: 0";
  "removed assert/raises lines in tests that existed at the base: 7" (explained in step 1); "STAGE FLAGGED" only for
  those 7 lines and for the trailers of the PR commits: 11067c0 and 758d01f (#342) carry
  `Claude Sonnet 5.5 <noreply@anthropic.com>`, 9546b49 (#328) none. They are the authors' commits, merged unchanged by
  rule; our three commits carry the Opus 5.5 trailer. Skip reasons read with `-rs`: 2 review-range guards
  (`test_gui_u161_quality_r2.py:123,141`), 1 `os.kill ends the process on Windows` (`test_gl_session.py:274`); the 4th
  not identified (the 18 touched files that can skip on goggles-bridge, ffmpeg or moderngl: 294 passed, 0 skipped).
- [x] 5. Independent review of origin/train-171..d86a55e: SHIP. stage_check --run: 2226 passed, 4 skipped (4th skip:
  `test_launcher_one_copy_sigterm.py:16` Linux only; none is goggles-bridge/needs_upstream/ffmpeg/moderngl); the 7
  removed asserts and the PR trailers confirmed as explained above; NEG OK against origin/train-171 for
  `test_assistant_safety.py` (20 failed) and `test_assistant_e3t.py` (2 failed). Minor, lead decides: a running stream
  does not watch for Assistant (checked at start and each `reach_service_mode` round only); after the "background"
  state the console text ASSISTANT_STAYS_TEXT says "Look at its window" though none is left. CI run 49162223446 of
  d86a55e was still running at review time.
- [ ] 6. Goggles-safety adversary of origin/train-171..a5f20d8: HOLD, 2 major. Failing tests (not committed: they
  fail by design; the fixer copies them into `tests/`): `U:/Temp/goggles-video/intake/1313/test_assistant_adversary.py`,
  3 tests, all 3 fail on a5f20d8 at their safety assert.
  M1 Goggles 2 / Integra: `bridge_path` checks for Assistant once; every reconnect of the engine
  (`bridge_goggles2.transport_factory` factory, called again after a replug) opens the goggles and sends the identity
  request and the stream with no check, while the Goggles 3 path checks each `reach_service_mode` round. Fix: check
  `winpnp.dji_assistant_processes()` before every open in `transport_factory`/`engine_factory` and stop the engine
  (a `Refused` subtype sets `stop`). Not as a `pnp` wrapper in `bridge_path`: `test_bridge_one_device.py::
  test_launcher_hands_the_pnp_list_to_the_bridge` pins `pnp is winpnp.dji_devices`. Request to the lead:
  `orchestrator/bridge_goggles2.py` is not a file this lane owns.
  M2 `winpnp.close_dji_assistant(end_background=True)` (console second "y", window "End it"): `_windows_of` counts
  only visible windows, so `DJI Assistant 2.exe` with a hidden window (tray, or hidden by its own close handler while
  an update finishes) is "no window left" and gets TerminateProcess: close, then kill. Fix: never `_terminate` the
  main program (treat it as 'window'); the owner decides whether DJIService (it talks to the device) may be ended at all.
  Positive control (candidate fixes applied, then `git checkout`): the 3 tests pass, `test_assistant_safety.py`,
  `test_bridge_launcher.py`, `test_assistant_e3t.py` pass; only the `pnp is` pin above fails with the wrapper variant.
  Minor (lead decides, known): a running stream does not watch for Assistant; macOS `_processes()` sees none.
  No default-Yes found: console `[y/N]`, EOF and redirected stdin/stdout (analog launchers `> file`) are No, the
  elevated `--restore-usb` copy and the window's `main` get no `ask`, `--selfcheck` opens no link while Assistant
  runs, the window focuses "Do not close it", Escape/backdrop/a second dialog are No.
  Security over 863 added lines: no text for an agent, 0 hidden characters, no exec/network/obfuscation/downloads;
  build and CI touched (`.github/workflows/ci.yml` timeouts, `tests/conftest.py` autouse fake): needs the lead's build.
  stage_check --run on a5f20d8 plus this status edit: "pytest on the touched files (exit 0): 2226 passed, 4 skipped",
  "files outside the lane: 0", "removed assert/raises lines ...: 7" and STAGE FLAGGED, both as explained in step 1.
- [x] 7. Fix of step 6 (base a5f20d8).
  M2 fixed (our commit, `orchestrator/winpnp.py` `close_dji_assistant`): when `DJI Assistant 2.exe` itself is among the
  running programs the answer is 'window' whatever `_windows_of` sees, so nothing is ended, not its background
  programs either (DJIService talks to the device and may be in an update). Only when the main program is gone and
  background programs are left does a second yes end them, as #342 had it; whether DJIService may ever be ended:
  owner decides. Tests in `tests/test_assistant_safety.py` (3 new, `hidden_assistant`, the file's own `PC` fake):
  winpnp level, console two yeses (raises AssistantOpen, "End it?" never asked), window two clicks
  (`assistant_window` twice). NEG OK against a5f20d8 (`orchestrator/winpnp.py`; 3 failed).
  M1 not fixed in the lane: `orchestrator/bridge_goggles2.py` is not a file this lane owns (00-common 3.3). Request to
  the lead below, with a ready patch: `U:/Temp/goggles-video/intake/1313/m1-bridge-assistant.patch`
  (`git apply --check` clean on this lane). It adds `AssistantRefused(Refused)` and `ASSISTANT_RUNS_TEXT`;
  `transport_factory(..., assistant=None)` (default `winpnp.dji_assistant_processes`) refuses before every open,
  reconnects included, before the one-device check; `engine_factory` then sets `stop`, and the refusal stays for the
  run. `bridge_path` maps `bridge.AssistantRefused` to `AssistantOpen(ASSISTANT_OPEN_TEXT)` (the window's known text;
  this hunk cannot go in alone: the `except` would hit an AttributeError without the bridge class). `pnp` stays
  `winpnp.dji_devices` (pin in `test_bridge_one_device.py` kept). New test file
  `tests/test_assistant_bridge_reconnect.py` (2 tests, in the patch): the factory opens nothing and stays refused; the
  adversary's reconnect rig, now also asserting the run ends with `AssistantOpen` and `stop` set. NEG OK against
  a5f20d8 (`bridge_goggles2.py`, `shramko_goggles_link.py`; 2 failed). Positive control with the patch applied:
  41 test files that name `bridge_goggles2`/`transport_factory`/`bridge_path` plus `test_assistant_safety.py` and
  `test_assistant_e3t.py`: 859 passed, 2 skipped (review-range guards), log `.../1313/m1-poscontrol.log`; then reverted.
  stage_check --run (M2 commit): "pytest on the touched files (exit 0): 2229 passed, 4 skipped in 171.22s",
  "files outside the lane: 0", "removed assert/raises lines ...: 7" and STAGE FLAGGED, both as explained in step 1.
- [x] 8. Second round of the adversary (base 682c776): HOLD.
  M2 fixed: the adversary file (`.../1313/test_assistant_adversary.py`, copied into a clean copy of 682c776) gives
  "1 failed, 2 passed": both two-yeses tests pass; `_terminate` is reached only when `DJI Assistant 2.exe` is not
  among the processes (`winpnp.py` 808), and `close_dji_assistant` has only the two known callers.
  M1 still open on the branch: `test_a_bridge_reconnect_opens_nothing_once_assistant_runs` still fails on 682c776
  (the deferral is valid under 00-common 3.3, but the hole stays until the lead applies the patch). The patch is
  correct: `git apply --check` clean; `AssistantRefused` is a `Refused`, so `engine_factory` sets `stop`, the sticky
  `state['refused']` makes `run_bridge` raise it after the engine ends, and `bridge_path` catches it before
  `BridgeError`. Patch applied in a temporary detached worktree of 682c776 (removed after): the adversary file, the
  patch's 2 tests, `test_assistant_safety.py`, `test_bridge_one_device.py`, `test_bridge_launcher.py`,
  `test_assistant_e3t.py`: 79 passed; the 43 test files that name the bridge plus safety and e3t: 847 passed,
  19 skipped (17 "goggles-bridge not fetched" in the fresh worktree, 2 review-range guards), 0 failed; log
  `.../1313/m1-poscontrol-r2.log`. CI of 682c776 on `lane/171-assistant`: in progress when checked.
- [x] 9. Merge origin/train-171 24f5e55 (`--no-ff --signoff`). Conflicts: `gui/stream.py` start gate keeps both
  #342's Assistant refusal (first) and train-171's `_analog_gate()`; `shramko_goggles_link.py` `reach_service_mode`
  UsbBusy block: train-171 had added `close_assistant=False -> Fatal` to the old in-round close; #342 removed that
  close (assistant_gate() at the top of every round), so the block stays removed, the `close_assistant` parameter and
  the panel's call stay (docstring says no round closes Assistant). Coexist kept: `take_analog_lock()` in main() and
  the pause handover auto-merged after `assistant_gate`. `gui/ui/shell.html`: `scripts/sync_shell_i18n.py` run, no
  change. Semantic conflict: `tests/test_analog_wiring.py::test_reach_closes_dji_assistant_only_when_asked[True]`
  (train-171 5e20027) pinned a close without a question (`closed == [1]`), the behaviour #342 removes; renamed
  `test_reach_never_closes_dji_assistant`, both cases now assert AssistantOpen, `closed == []` and goggles never
  opened. Request to the lead: confirm this edit of a train file (not a lane file before this merge).
  stage_check --run on the merge: "pytest on the touched files (exit 1): 2 failed, 2505 passed, 4 skipped";
  "files outside the lane: 0"; "removed assert/raises lines ...: 11" (the 7 of step 1 plus the 4 lines of
  `test_analog_wiring.py:136-142` above). The 2 failures are train-171's own, not this lane's:
  `test_first_screen_models.py::test_first_screen_keys_never_name_goggles_3_alone[de]` and `[pt-BR]`
  (`home.plug_the_dji_goggles_3_into` names Goggles 3 without `{supported}`); `gui/ui/i18n/de.json`,
  `pt-BR.json` and the test are byte-identical to origin/train-171 (`git diff --stat` empty). Request to the lead:
  fix that key in de/pt-BR on the train (not lane files).
- [x] 10. M1 fixed on the branch (lead decision 14.12): `.../1313/m1-bridge-assistant.patch` applied as is on the
  merge (`git apply --check` clean): `bridge_goggles2.AssistantRefused(Refused)`, `transport_factory(...,
  assistant=None)` checks `winpnp.dji_assistant_processes()` before every open, reconnects included; the refusal
  sets `stop` and stays; `bridge_path` turns it into `AssistantOpen(ASSISTANT_OPEN_TEXT)`; `pnp` stays
  `winpnp.dji_devices`. `tests/test_assistant_bridge_reconnect.py` (from the patch, = the intake file) and
  `tests/test_assistant_adversary.py` (copied from intake): 5 passed. NEG OK against 70093ec
  (`bridge_goggles2.py`, `shramko_goggles_link.py`): 3 failed (both reconnect tests and the adversary's bridge test;
  its two M2 tests pass on 70093ec, M2 was fixed in step 7).
  Console text minors of the review (step 5, step 6): `assistant_gate` no longer ends on ASSISTANT_STAYS_TEXT ("Look
  at its window", "was not forced") when no window is left: No to "End it?" -> new `ASSISTANT_LEFT_TEXT` ("Nothing
  was ended. Start again when it has stopped, or after a restart of the PC."); a second yes that Windows refuses
  (elevated DJIService, still 'background') -> new `ASSISTANT_NOT_ENDED_TEXT` ("Windows did not let this program end
  it ... Restart the PC"). Console only: the window answers 'assistant_background' with its own "End it" dialog.
  2 new tests in `tests/test_assistant_safety.py`; NEG OK against 70093ec (`shramko_goggles_link.py`; 2 failed).
  Assistant tests plus `test_bridge_launcher.py`, `test_bridge_one_device.py`, `test_start_notice.py`: 93 passed.
  stage_check --run: "pytest on the touched files (exit 1): 2 failed, 2653 passed, 4 skipped in 223.14s"; the 2 are
  the train's `test_first_screen_models.py` [de] [pt-BR] of step 9 (that file alone: 2 failed, 22 passed);
  "files outside the lane: 0"; "removed assert/raises lines ...: 11" as in step 9.
- [ ] 11. Goggles-safety adversary round 3 of origin/train-171..1277d33: HOLD, 1 major.
  M3 `shramko_goggles_link.py:2094` main(): the gate is skipped whenever `--selfcheck` is in argv, but the N3 modes
  (`--experimental-n3-report/-check/-adb/-sweep/-stream`) and `--restore-usb` are dispatched before `--selfcheck`
  (2100-2113) and `check_argv` accepts the pair. `--cli --selfcheck --experimental-n3-adb` opens the N3's DUML port and
  switches its USB gadget while DJI Assistant 2 runs, no question; as admin `--selfcheck --restore-usb` changes the
  goggles' driver in-process. Failing test (not committed, fails by design; the fixer copies it into `tests/`):
  `U:/Temp/goggles-video/intake/1314/test_assistant_selfcheck_modes.py`: "6 failed, 1 passed" on 1277d33 (all six
  flags at the "ran while DJI Assistant 2 runs" assert; selfcheck alone passes). Positive control (gate skipped only
  when none of those six flags is present, then `git checkout`): it plus the 5 Assistant test files and
  `test_bridge_launcher.py`: 71 passed. Fix: skip the gate only when selfcheck is the mode that runs (no N3 flag,
  no `--restore-usb`), or refuse `--selfcheck` next to another mode in `check_argv`.
  Minor (lead decides, class "contact after the last check"): `goggles_end_state()` (console `_run_end`, adb reads
  after a non-Assistant error or a run with trouble) and the stop hook / deadman do not check for Assistant; one
  `winpnp.dji_assistant_processes()` check before the end-state reads would close the first.
  Minor (owner decides, as step 7): the "never end" rule keys on `DJI Assistant 2.exe`; the 13.12 rig itself
  (`updating`) has only `DJIBrowser.exe` + `DJIService.exe`, so with a hidden DJIBrowser window two yeses end it.
  Not verified: the real process tree of DJI Assistant 2 (no Assistant here). `_processes()` returns [] when the
  snapshot fails (fail-open; the analog panel's own gate fails closed on an exception).
  Checked, no hole: no `_terminate` outside `close_dji_assistant`, whose only callers are `assistant_gate` and
  `HomeApi.close_assistant`; bridge engine: `factory` checks before every open, reconnects and F1 restarts included,
  `ask_model_first`/`run_probe` follow `bridge_path`'s gate; Goggles 3/Integra e3t: gate tops every
  `reach_service_mode` round; the window: `Session.run_session` gate before `_analog_gate()`, `main` gate with
  `ask=None`; the analog panel: `_gate()` fails closed, `_default_reach` maps AssistantOpen to `dji_assistant`; no
  default Yes (console `[y/N]`, EOF, redirected I/O, window focus on No, Escape/backdrop/second question = No,
  `end_background is True`). Coexist kept: the only removed non-test lines naming analog/lock are the regenerated
  shell.html i18n block, the `transport_factory` signature and the old `close_assistant` docstring line;
  `take_analog_lock()`, `_analog_gate()`, `_analog_run_live()` unchanged against origin/train-171.
  stage_check --run (1277d33 plus this status edit): "pytest on the touched files (exit 1): 2 failed, 2653 passed,
  4 skipped in 203.69s"; the 2 are the train's `test_first_screen_models.py` [de] [pt-BR] of step 9 (that file alone:
  2 failed, 22 passed); "files outside the lane: 0"; "removed assert/raises lines ...: 11" as in step 9.
- [x] 12. M3 fixed (base a31ed36). `shramko_goggles_link.py` main(): the gate is skipped only when selfcheck is the
  mode that runs, i.e. `--selfcheck` present and none of `N3_REPORT/CHECK/ADB/SWEEP/STREAM_FLAG` and `--restore-usb`
  (the six modes dispatched before it); `check_argv` unchanged (the pair stays accepted, the gate now runs for it).
  Elevated `--selfcheck --restore-usb`: gate with no `ask`, as for `--restore-usb` alone (refuses while Assistant runs).
  Test: the intake file `.../1314/test_assistant_selfcheck_modes.py` appended to `tests/test_assistant_adversary.py`
  (a lane file; a new test file would be outside the lane list), fixture renamed `selfcheck_rig`; stronger than the
  intake: `pytest.raises(sl.AssistantOpen)` in place of a `try/except (AssistantOpen, SystemExit)`. 7 tests: all six
  flags refused with nothing run or closed, selfcheck alone still runs. NEG OK against 1277d33
  (`shramko_goggles_link.py`; 6 failed, 1 passed). Assistant files, `test_bridge_launcher.py`, `test_n3_check.py`,
  `test_n3_report.py`: 137 passed. Not live-verified (fakes only; G8, lead).
  stage_check --run: "pytest on the touched files (exit 1): 2 failed, 2660 passed, 4 skipped in 234.85s"; the 2 are
  the train's `test_first_screen_models.py` [de] [pt-BR] of step 9 (that file alone: 2 failed, 22 passed); "files
  outside the lane: 0"; "removed assert/raises lines ...: 11" as in step 9; trailers: only the PR commits of step 4.
- [x] 13. Lead decision A1 (base 2d7f089). `winpnp._processes(fail_closed=False)`: one snapshot read (`_snapshot()`,
  None when Windows gives no snapshot or no first entry, or any exception) is tried again after 0.2 s; when both fail,
  `fail_closed=True` raises `winpnp.AssistantUnknown`. Only `dji_assistant_processes()` passes `fail_closed=True`; the
  other callers (adb.exe lookups in `shramko_goggles_link.py`, `orchestrator/feedback.py`'s report) keep `[]` as before
  (none is an Assistant check; feedback.py is not a lane file). Paths: `assistant_gate` (console main, every
  `reach_service_mode` round) raises `AssistantUnchecked(AssistantOpen)` with `ASSISTANT_UNKNOWN_TEXT` (the lead's
  words), so `run()` gives ASSISTANT_OPEN_RC and skips the end-state reads; `close_dji_assistant` raising inside it ends
  nothing. Bridge engine: `transport_factory`'s check that raises anything refuses with
  `AssistantUnknownRefused(AssistantRefused)` (sets `stop`, sticky), `bridge_path` maps it to `AssistantUnchecked`.
  `--selfcheck`: "INFO  USB link: not opened, could not check whether DJI Assistant 2 is running"; the environment
  report says "unknown". Window: start gate `js.fail('assistant_unknown', shown(texts.ASSISTANT_OPEN_TEXT))` (a code
  the page does not answer with the close question), `HomeApi.close_assistant` the same code and text, ends nothing;
  `LauncherCore.run` shows `texts.ASSISTANT_OPEN_TEXT` for `AssistantUnchecked`. No new i18n key. The analog panel's
  `_gate()` already fails closed on an exception (gui/analog.py, not a lane file). macOS/Linux: `_processes()` still
  returns [] (no WinDLL; known, lead decides).
  Tests (8 new): `tests/test_assistant_safety.py` 6 (a fake kernel32 under the real `dji_assistant_processes`: twice
  then AssistantUnknown, read again after one failure, console gate and `reach_service_mode`, bridge factory with its
  production check, window start and close, window session text), `tests/test_assistant_bridge_reconnect.py` 2 (a
  failing check refuses and stays refused; `bridge_path` text). NEG OK against 2d7f089 (`winpnp.py`,
  `shramko_goggles_link.py`, `bridge_goggles2.py`, `gui/stream.py`, `gui/home.py`): 8 failed. Assistant files,
  `test_bridge_launcher.py`, `test_bridge_one_device.py`: 96 passed. Not live-verified (fakes only).
  stage_check --run (base 1277d33): "files outside the lane: 0", "removed assert/raises lines in tests that existed at
  the base: 0", "pytest on the touched files (exit 0): 1587 passed, 3 skipped in 130.96s", "STAGE OK".
- [x] 14. Lead decision A2 (base d7658b4). `winpnp.close_dji_assistant`: `ASSISTANT_WINDOW_PROGRAMS` =
  `DJI Assistant 2.exe`, `DJIBrowser.exe`: either running, visible or hidden, or any window that shows -> 'window'
  (nothing ended, even after a second yes). New state 'kept': no such program and no window, but the programs left
  are not `DJIService.exe` alone (e.g. `DJIServiceCore.exe`): nothing ended, "End it?" never offered. 'background'
  (and the second yes that ends it) only when `DJIService.exe` is the only DJI program left, as #342 shipped. This
  closes round 3's minor (hidden DJIBrowser of the 13.12 rig) and is the default for the owner's question "may
  DJIService ever be ended": only alone, after two yeses. Console: 'kept' ends on `ASSISTANT_LEFT_TEXT` ("Nothing was
  ended. Start again when it has stopped, or after a restart of the PC."). Window: `HomeApi.close_assistant` 'kept' ->
  `js.fail('assistant_kept', ASSISTANT_OPEN_TEXT)` (no "End it" dialog, no "look at its window"; no new i18n key).
  Tests in `tests/test_assistant_safety.py` (7 new: winpnp, console two yeses, window two clicks, each for a hidden
  DJIBrowser and for DJIServiceCore + DJIService; DJIService alone still ends after two yeses). NEG OK against
  d7658b4 (`winpnp.py`, `shramko_goggles_link.py`, `gui/home.py`): 6 failed (the guard test passes on both).
  Assistant files and `test_bridge_launcher.py`: 86 passed. Not live-verified (fakes only; the real process tree of
  DJI Assistant 2 is not known here, G8 lead).
  stage_check --run (base 1277d33): "files outside the lane: 0", "removed assert/raises lines in tests that existed at
  the base: 0", "pytest on the touched files (exit 0): 1664 passed, 3 skipped in 131.39s", "STAGE OK".
- [x] 15. Lead decision A3: written under "## Known for 1.7.2" below (no code change). stage_check --run (base
  1277d33): "files outside the lane: 0", "removed assert/raises lines ...: 0", "pytest on the touched files (exit 0):
  1664 passed, 3 skipped in 136.57s", "STAGE OK". Lane branch pushed after this commit.
- [x] 16. Adversary round 4 (base 2c1f37e, diff 1277d33..HEAD): HOLD, one major, one minor.
  M3 closed: `goggles_modes_first` is exactly the 6 modes dispatched before `--selfcheck` (N3 report/check/adb/sweep/
  stream, `--restore-usb`); `REPORT_FLAGS` exit before the gate and reach no goggles; selfcheck opens no link when the
  check fails. A1 closed on every goggles path read: main gate, every `reach_service_mode` round, `bridge_path` gate,
  bridge factory (any exception), window Session start, `LauncherCore.run`, `HomeApi.close_assistant`, selfcheck,
  `environment_report`; the Analog panel's `_gate` already refuses on any exception. No answer is never a yes (EOF,
  no console, hidden elevated copy, Escape, a click outside the dialog: all No).
  R4-1 (major, A2): `close_dji_assistant` decides 'window' / 'kept' / 'background' from `dji_assistant_processes()`,
  which keeps a `DJIBrowser.exe` / `DJIServiceCore.exe` only when its folder says "assistant" (or cannot be read). A
  DJIBrowser.exe or DJIServiceCore.exe that runs from another DJI folder is not seen: `DJIService.exe` looks alone, the
  first yes returns 'background', "End it?" is offered and the second yes ends DJIService while a program that can
  show the Assistant window still runs (A2: "only when neither runs and DJIService.exe is the only DJI process left").
  Fix: decide 'window' / 'kept' by name over every process of the PC (`_processes(fail_closed=True)`, any folder);
  end only the DJIService.exe pids of the filtered list, and only when no other DJI-named process runs. Whether a
  DJIBrowser.exe in any folder should also stop a start (the gate; false positives with other DJI apps are fail-closed)
  is the lead's choice. Tests in `tests/test_assistant_adversary.py` (round 4 section): 3 xfail(strict=True) (winpnp
  for a DJIBrowser and a DJIServiceCore elsewhere; console two yeses) and 2 twins that pass (DJIBrowser inside the
  Assistant folder: 'window'; DJIService alone: ended after the second yes). `--runxfail` on HEAD: 3 failed
  ('background' in ('window', 'kept')). NEG OK against 1277d33 (`winpnp.py`, `shramko_goggles_link.py`): 3 failed.
  Normal run of the file: 12 passed, 3 xfailed. The real folder layout of DJI Assistant 2 is not known here (G8 lead).
  R4-2 (minor, A1): `winpnp._snapshot` ends the list on any `Process32NextW` failure without checking for
  ERROR_NO_MORE_FILES (18); a list cut short may miss DJI Assistant 2 and count as "not running". Fix: on a failure
  other than 18 return None (AssistantUnknown after the retry), or require this program's own pid in the list. No
  test (a fake kernel32 order only; not observed on a real PC).
- [x] 17. R4-1 fixed (base 4f17e4f). `winpnp.dji_named_processes()`: every DJI-named program of the PC (DJI_PROCESS_NAMES),
  any folder, from `_processes(fail_closed=True)` (AssistantUnknown as A1). `close_dji_assistant` decides 'window'
  (a DJI Assistant 2.exe / DJIBrowser.exe anywhere, or a window that shows of any of them) and 'kept' by name over that
  list joined with `dji_assistant_processes()`; 'background' only when the only DJI name left is DJIService.exe; the
  second yes ends only the DJIService.exe pids of the filtered list (Assistant's own), never one of another folder.
  `dji_assistant_processes()` (the start gate, "closed") unchanged: whether a DJIBrowser.exe in any folder should also
  stop a start stays the lead's choice (a false positive there only refuses the start). `tests/conftest.py`: the
  autouse fake also replaces `dji_named_processes`, following the test's own listing (real only where a test put the
  real `dji_assistant_processes` back over its own fake `_processes`, as the round-4 rig does): no test reads this PC.
  Tests: the 3 round-4 xfail(strict=True) markers removed (asserts unchanged); 2 new (window two clicks, DJIBrowser /
  DJIServiceCore elsewhere: no "End it" dialog, nothing ended). NEG OK against 1277d33 (`winpnp.py`; 5 failed).
  Assistant files, `test_bridge_launcher.py`, `test_analog_wiring.py`, `test_adb_not_seen.py`: 170 passed; ruff clean.
  R4-2 (minor) not changed: lead decides. Not live-verified (fakes only; real folder layout unknown, G8 lead).
  stage_check --run (base 1277d33): "files outside the lane: 0", "removed assert/raises lines in tests that existed at
  the base: 0", "pytest on the touched files (exit 0): 1671 passed, 3 skipped in 138.89s", "STAGE OK".
- [x] 18. A4 (R4-2, base 1246e64). `winpnp._snapshot`: after the walk, `ctypes.get_last_error()` of the failed
  `Process32NextW` (read before CloseHandle); anything but ERROR_NO_MORE_FILES (18) returns None, so `_processes`
  reads once more and then raises AssistantUnknown (A1 path). Test helper `kernel32()` in
  `tests/test_assistant_safety.py`: a plain list now ends with error 18, `dict(rows, error)` cuts the walk (no assert
  changed). New test `test_a_process_list_cut_short_is_read_once_more_then_unknown` (cut twice: AssistantUnknown;
  cut then whole: read again; error 18: whole list; console gate: UNKNOWN text, nothing asked). NEG OK against 1246e64
  (`winpnp.py`; 1 failed). `tests/test_assistant_safety.py`: 48 passed. Not live-verified (fake kernel32 only).
  stage_check --run (base 1246e64): "files outside the lane: 0", "removed assert/raises lines in tests that existed at
  the base: 0", "pytest on the touched files (exit 0): 226 passed in 19.88s", "STAGE OK".
- [x] 19. A5 (base 9e5c571). `winpnp.dji_assistant_processes()` keeps DJI Assistant 2.exe and DJIBrowser.exe
  (ASSISTANT_WINDOW_PROGRAMS) from any folder by name; DJIService/DJIServiceCore keep the folder rule. Every caller
  refuses through it (console `assistant_gate`, every `reach_service_mode` round, `--check` INFO line, window start
  in `gui/stream.py`, bridge `transport_factory` before each (re)open, the Analog panel `gui/analog.py`). Naming:
  `winpnp.program_names(procs)` (file names via `ntpath.basename`, once each, never a folder);
  `AssistantOpen(text, programs=())` keeps `str(e)` unchanged (pins `str(e.value) == ASSISTANT_OPEN_TEXT` hold);
  console `run()` prints `assistant_refusal(e)` = the text plus "  Running now: DJIBrowser.exe"; the window start adds
  "\n  (DJIBrowser.exe)" under the shown text (no new i18n key). Not named (they only refuse, text unchanged; lead
  decides): the bridge's mid-run ASSISTANT_RUNS_TEXT, the Analog panel's 'dji_assistant' state, the `--check` INFO
  line. Side effect: after the person's yes, `close_dji_assistant` also presses the close button (WM_CLOSE, never a
  force) of a DJIBrowser.exe of another folder; it is never ended ('window'). Tests (`tests/test_assistant_adversary.py`,
  A5 section): console run() + gate for DJIBrowser elsewhere and DJI Assistant 2.exe elsewhere (refused, named by file,
  no folder, nothing ended), window + bridge for DJIBrowser elsewhere, twin: DJIServiceCore elsewhere alone does not
  stop a start. NEG OK against 9e5c571 (`winpnp.py`, `shramko_goggles_link.py`, `gui/stream.py`; 3 failed, the twin
  passes). Assistant test files: 76 passed; ruff clean. Not live-verified (fakes only; real folder layout unknown, G8).
  stage_check --run (base 1246e64; `def run` and `__init__` select 3724 tests): "files outside the lane: 0", "removed
  assert/raises lines in tests that existed at the base: 0", "pytest on the touched files (exit 1): 2 failed, 3695
  passed, 27 skipped in 881.68s (0:14:41)", "STAGE FLAGGED". The 2 failures (named by a rerun with -rf):
  `tests/test_gui_spec_lane_modules.py::test_every_gui_module_is_a_hidden_import` and `::test_every_module_the_gui_
  imports_is_in_the_build`: "not in hiddenimports: gui._ed25519, gui.analog, gui.analog_channel, gui.analog_runner"
  (the analog modules of the train merge; the .spec is not a lane file). Red on the base too: the same 2 fail with
  `winpnp.py`, `shramko_goggles_link.py`, `gui/stream.py` of 1246e64 in place. Request to the lead: the spec's
  hiddenimports (analog lane / train). The 27 skip reasons were not printed (-rf replaced -rs in the rerun): lead
  decides whether to read them in the train run.
- [x] 20. Adversary round 5 (diff 1246e64..6d51fde: A4, A5; R4-1 after fix 10): SHIP, no major, 3 minor.
  R4-1 closed: `close_dji_assistant` decides 'window' / 'kept' by name over `dji_named_processes()` (any folder) joined
  with `dji_assistant_processes()`; 'background' only when the names are {DJIService.exe}; `_terminate` only for the
  DJIService.exe pids of the filtered list, from a fresh read on the second yes (no pid kept from the first yes).
  The round-4 tests pass with no xfail marker.
  A4 closed: `_snapshot` returns None unless the failed `Process32NextW` left error 18 (ctypes' use_last_error copy,
  read right after the call, before CloseHandle). A real read-only run of `_snapshot()` on this PC gave the whole list
  (this program's own pid in it), so A4 does not make every start "unknown". Both Assistant readers
  (`dji_assistant_processes`, `dji_named_processes`) read with `fail_closed=True`.
  A5 closed: DJI Assistant 2.exe / DJIBrowser.exe count by name from any folder in `dji_assistant_processes`, the
  one function every caller uses (console gate and every `reach_service_mode` round, `--check`, the environment
  report, window start, bridge factory before each (re)open, the Analog panel at 2 places, `close_dji_assistant`'s
  'closed'); no caller filters its result. Names in texts come only from DJI_PROCESS_NAMES matches through
  `ntpath.basename`, so no folder can reach a text; the log lines carry names only.
  Minor 1 (hardening, no test: pid reuse within milliseconds cannot be shown with the fakes): `_terminate(pid)` opens
  by pid and does not check the image name on that handle; a pid reused between the last read and TerminateProcess
  would be ended. Fix: open with PROCESS_TERMINATE | PROCESS_QUERY_LIMITED_INFORMATION, end only when
  QueryFullProcessImageNameW on that handle names DJIService.exe.
  Minor 2: a DJIService.exe whose path cannot be read counts as Assistant's own, so "never one of another folder"
  (step 17) is not strict; hardly reachable (a process that refuses QUERY_LIMITED_INFORMATION refuses TERMINATE too).
  Minor 3 (known from step 19, lead decides): the bridge's mid-run refusal, `bridge_path`'s `AssistantOpen(
  ASSISTANT_OPEN_TEXT)`, the Analog panel and `--check` do not name the program; after the person's yes WM_CLOSE (never
  a force) also reaches a DJIBrowser.exe of another folder.
  Assistant test files (safety, adversary, bridge_reconnect, e3t): 76 passed. Not live-verified (fakes and one
  read-only process list only; the real process tree of DJI Assistant 2 is unknown here, G8 lead).
  stage_check --run (base 1246e64): "files outside the lane: 0", "removed assert/raises lines in tests that existed at
  the base: 0", "pytest on the touched files (exit 1): 2 failed, 3695 passed, 27 skipped in 874.42s (0:14:34)",
  "STAGE FLAGGED". The 2 are step 19's `tests/test_gui_spec_lane_modules.py` hiddenimports pair (that file alone with
  -rf: the same 2 FAILED, 2 passed); not this lane's code.
- [x] 21. A6 (round-5 minors 1, 2). `winpnp.in_assistant_folder`: folder read and Assistant folder (file name does
  not count). `close_dji_assistant` sends WM_CLOSE only to those and ends DJIService only when its folder is read
  there; `_terminate` opens with PROCESS_TERMINATE|PROCESS_QUERY_LIMITED_INFORMATION and ends only when
  QueryFullProcessImageNameW on that handle is DJIService.exe in the Assistant folder. Unreadable folder: never closed
  or ended, still refuses the start. Tests in tests/test_assistant_safety.py (fake kernel32), NEG OK.
  (This item had been written into the middle of step 15's line; moved here unchanged, step 15 joined again.)
- [x] 22. Stage 14 finding (major, base 7876871): `in_assistant_folder` matched the text 'assistant' anywhere in the
  folder path (taken from A5's start gate, where matching too much only refuses), so `C:\Users\<user named
  assistant>\...\Temp\DJIService.exe`, `C:\Tools\VoiceAssistant\DJIService.exe`, `D:\Assistant-backup\x\DJIBrowser.exe`
  got WM_CLOSE and the DJIService ones TerminateProcess after two yeses. Fixed: True only when one folder of
  `ntpath.dirname(path)` split on '\' starts with 'dji assistant 2' (`ASSISTANT_FOLDER_PREFIX`, any edition, e.g.
  "DJI Assistant 2 For Mavic", subfolders count); '' and None stay False. `dji_assistant_processes` keeps its broad
  'assistant' match (it only refuses a start). Tests in `tests/test_assistant_safety.py` (`ONLY_SAY_ASSISTANT`: the
  three paths plus `D:\Assistant-backup\x\DJIService.exe`): 4 new cases in `test_terminate_ends_nothing_else`, new
  `test_a_folder_that_only_says_assistant_gets_no_close_button_and_nothing_ended` (4 cases: no WM_CLOSE after the
  first yes, no `_terminate` after the second), new `test_in_assistant_folder_needs_a_folder_named_dji_assistant_2`
  (13 cases). No assert removed. NEG OK against 7876871 (`orchestrator/winpnp.py`; 11 failed, 14 passed: the
  DJIBrowser terminate case and the True cases pass on both). Assistant test files (safety, adversary,
  bridge_reconnect, e3t): 105 passed; ruff clean. Not live-verified (fakes only; the real install folder name of
  each DJI Assistant 2 edition is not known here, G8 lead: a real folder not starting with "DJI Assistant 2" would
  now be refused and never closed or ended, the safe side).
  stage_check --run (base 6d51fde): "files outside the lane: 0", "removed assert/raises lines in tests that existed at
  the base: 0", "pytest on the touched files (exit 0): 306 passed in 12.13s", "STAGE OK".

Not verified:
- Windows CI under the new 2700 s gate limit: lead decides (the lane push runs CI on `lane/171-assistant`; a PR run
  of #342 itself still uses its own ci.yml until the train lands).
- The window's DJI Assistant 2 question (shell.html dialog, Tab/Escape, default focus on "Do not close it") in a real
  window: G8 line "window: Start with DJI Assistant 2 open asks, No keeps it, nothing reaches the goggles".
- A real DJI Assistant 2 (WM_CLOSE answered or refused, background programs): G8 line, lead decides; tests run on
  fakes only. Not live-verified.
- macOS and Linux: `winpnp._processes()` returns [] off Windows, so the gate does not see a DJI Assistant 2 there
  (#342's design). Lead decides.
- PR #328 on Python 3.14 on Linux (issue #324): CI ubuntu job, lead.

Request to the lead: #342 changes `tests/conftest.py` (autouse fake: no DJI Assistant 2 runs) and our commit changes
`.github/workflows/ci.yml`; both are owner/maintainer files, not a foreign PR's.

Step 7 request (M1) closed by the lead decision of 14.12 and step 10. A running stream still does not watch for
Assistant between reopens (minor, known; lead decides).
Owner question of step 7 (M2), "may DJIService / DJIServiceCore / DJIBrowser ever be ended after the main program is
gone": default set by lead decision A2 (step 14): only `DJIService.exe`, only when it is the only DJI program left,
only after two yeses; DJIBrowser and DJI Assistant 2.exe never, DJIServiceCore never offered.

- [x] 23. Stage 15 (A7): `_post_wm_close` opens each pid with PROCESS_QUERY_LIMITED_INFORMATION, checks the image path on that handle with in_assistant_folder, keeps the handles open while posting, closes them in finally. The window's second yes that ended nothing answers `assistant_not_ended` with ASSISTANT_NOT_ENDED_TEXT (7 languages, `py.texts.assistant_not_ended`), never the End-it dialog again; the console already did and a test pins it, with assistant_gate still raising AssistantOpen.
- [x] 24. Goggles-safety adversary of 7876871..af51021 (fix 14 round 2 + A7): SHIP, 1 minor. No close or end outside a folder starting with "DJI Assistant 2" (WM_CLOSE and TerminateProcess both decide on the path read on the handle they hold; pid reuse and an unreadable path get nothing), no handle leak, no repeated question (window and console ask "End it?" once), no folder in a refusal text, and the start gate still refuses DJIBrowser from any folder or one with an unreadable folder. Minor: `gui/ui/i18n/zh-Hans.json` has assistant_open/stays/background but not `py.texts.assistant_not_ended`, so it falls back to English (de and pt-BR have no assistant keys at all, from before). test_assistant_safety.py: 83 passed; neg_control vs 2a4dce7: NEG OK (4 failed).

## Known for 1.7.2

- Lead decision A3 (14.12): the end-of-run read-only adb reads have no DJI Assistant 2 check. When Assistant appeared
  mid-run and the run ended on another error or with trouble, the console's `_run_end` -> `goggles_end_state()` still
  reads the goggles over adb (read-only), and the stop hook / deadman do not check for Assistant either. A run that
  ends on AssistantOpen (or AssistantUnchecked, A1) skips `goggles_end_state()` (code ASSISTANT_OPEN_RC). Fix for
  1.7.2: one `winpnp.dji_assistant_processes()` check (AssistantUnknown counted as running) before the end-state reads.
- A running stream does not watch for Assistant between reopens (known minor of step 5; the bridge engine checks
  before every reopen since step 10).

## Cost notes
- 13.12 worker: most turns went to finding why #342 was red (two runs of one commit, then G4 timings of main and train-171 by run id) and to locating the 4 skip reasons (stage_check prints only 60 of 115 files); a stage_check --rs option that prints SKIPPED reasons, and a CI step that prints the G4 duration per run, would save about 6 turns.
- 13.12 reviewer: most turns went to the two stage_check runs (3 min each, the second only to see the skip reasons) and to waiting for the first; a stage_check that prints the SKIPPED lines of its -rs run would have made the second run unnecessary.
- 13.12 fixer: most turns went to M1 (a fix in a file the lane does not own: patch, positive control, revert) and to the 3-minute stage_check; a lane file that lists the files a fix may need (bridge_goggles2.py) or a lead pre-decision on such findings would have saved about 4 turns.
- 13.12 adversary: most turns went to tracing every path that opens the goggles (main, bridge_path, the engine's reconnect, selfcheck, the window) by reading code; an agent-map row "every place that opens the goggles' USB or adb" would have cut about 5 turns.
- 13.12 adversary round 2: most turns went to checking the M1 patch outside the lane (a git-archive copy gave 17 false errors from tests that `git show` an old commit, so a temporary worktree was needed); a lead tool "apply patch P on ref R in a throwaway worktree and run tests T" would save about 3 turns.
- 14.12 worker (merge + M1 + minors): most turns went to naming the 2 failures behind stage_check's "2 failed" (it prints only the summary and 60 of 131 files; a scratch wrapper to get the list, and a slip that ran pytest with no file list); a stage_check that prints the FAILED lines (-rf) would have saved about 5 turns and a 3-minute run.
- 14.12 adversary round 3: most turns went to tracing main()'s dispatch order against the gate's `--selfcheck` exemption and every window/analog/bridge entry by reading code; an agent-map table "mode flag -> dispatch line -> first goggles contact" would have cut about 4 turns.
- 14.12 fixer M3: few turns; the most went to where the intake test may live (a new test file is outside the lane list, so it went into `tests/test_assistant_adversary.py`) and to the 3-minute stage_check; a lane list that names intake test destinations ahead would save a turn.
- 14.12 worker A1-A3: most turns went to finding a test seam for A1 (Session has no run(), LauncherCore does; an AST pin of close_dji_assistant's callers forbade moving the gate body) and to two 2-minute stage_check waits; an agent-map row "window session runner: LauncherCore.run(options, events)" and a note in the lane file of pins on caller names would have saved about 4 turns.
- 14.12 adversary round 4: most turns went to re-tracing every goggles entry (main, rounds, bridge, window, analog) to confirm A1 and to placing the failing test (a new test file is outside the lane list); a lane-file list "A1/A2 entry points with file:line" kept by the fixer and a named intake test file for adversaries would save about 4 turns.
- 14.12 fixer R4-1: few turns; the most went to keeping tests off this PC's real process list once close_dji_assistant reads every process (which fakes the conftest and the rigs set) and to the 2-minute stage_check; a conftest note "fake every new process-list reader here" in the lane file would save a turn.
- 14.12 worker A4-A5: most turns went to finding which refusal texts are pinned by `str(e) ==` (so the program names went into an exception attribute, not the message) and to reading run()'s tail to test it; a lane-file list "refusal texts and the tests that pin them exactly" would save about 3 turns.
- 14.12 adversary round 5: few turns on the code (the lane file's step 19 list of callers made the trace short); the most cost is the 15-minute stage_check a docs-only commit still needs (`def run`/`__init__` select 3724 tests); a stage_check mode that skips the pytest run when only the lane file changed since its last green run would save it.
- 14.12 stage 13: cheap (about 8 replies); reading winpnp.py once and the existing kernel32 fake in test_assistant_safety.py was enough.
- 14.12 stage 14 fixer: cheap (about 10 replies); the finding named file:line, the fix rule and the tests; the most cost is the stage_check wait and repairing step 21, which had been written into the middle of step 15's line (a lane-file lint "every Status item starts with `- [ ]`/`- [x]` and no `## ` heading inside Status" would catch it).
- 14.12 stage 15 (A7): cheap (about 12 replies); the most went to finding that the console already showed the not-ended text and only the window path (home.close_assistant) needed the new code; a lane-file row 'window vs console answer per close state' would have saved it.
- 14.12 adversary of fix 14 round 2 + A7: cheap (about 15 replies); the most went to tracing the window's End-it chain in the one-line shell.html and to finding which locales carry the assistant keys; a lane-file list "locales that must carry each new py.texts key" (or an i18n parity test per key family) would have saved about 2 turns.
