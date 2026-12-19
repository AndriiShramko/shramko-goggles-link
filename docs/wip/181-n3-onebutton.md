# Lane 181-n3-onebutton: N3 analog Try behind one start, as on a Goggles 3

Worktree `C:/dev/ggl-wt/181-n3-onebutton`, branch `wip/181-n3-onebutton`, base `origin/wip/181-n3-gate` (`aa84d311`).
Source: the analog lead's checklist in the GL dev-lead inbox (18.12, analog PR #219,
`docs/research/n3/N3-one-button-evidence-2026-12-18.md`). No goggles and no N3 on this PC: every goggles-side
step below is **not live-verified (needs an N3 owner on 01.00.0900, analog issue #73)**.

Safety order kept: firmware gate before any USB activity (B-063); no USB composition change; stop on INACTIVE /
Code 28 (unchanged `n3_adb.activate`); the old values kept on the PC + rollback + power-cycle recovery; never
firmware, bootloader, `/system`, `/vendor`.

## Status

- [x] **Item 1 - DJI Assistant 2 before the N3 activation: already done on 14.12 (2d7f0895)**, `main()` runs
      `assistant_gate` before every N3 mode. Coordinator round 2: not duplicated (a first-round re-check inside
      `n3_adb.run` was reverted to train-181's file). The one-button flag `--experimental-n3-analog` is in main()'s
      `goggles_modes_first`, and the window's `run_session` checks Assistant before any session kind. Test
      `tests/test_n3_onebutton.py::test_the_one_button_runs_behind_the_same_assistant_gate_as_every_n3_mode`
      (NEG OK on origin/train-181: 3 failed with the launcher swapped).
- [x] **Merged `origin/train-181` (6335de35, contains 7b68aef8)** into this branch, no conflicts.
- [x] **The window's one button (backend).** `gui/goggles.py` `GogglesApi.n3_analog(risk_ack, firmware)`: risk ack ->
      `onebutton_refusal` (1000+: `downgrade: true`, `help: true`, the downgrade text; nothing starts) -> the analog
      panel's checked package `gui/analog.py` `AnalogApi.n3_package()` (its own channel copy, `for_goggles('e3t_zv300',
      '29024')`, the temporary card, `PackageStore.prepare`) -> ONE `run_session('n3_analog', [--experimental-n3-analog,
      --n3-firmware=01.00.0900, --analog-package=FOLDER])`. Contract `gui/jsapi.py` + `SESSION_KINDS`, pinned in
      `tests/test_gui_contract.py`. `check_argv` now accepts `--analog-package=FOLDER` (the window test caught it).
      Tests `test_n3_onebutton.py::test_the_window_button_*`, `::test_the_panels_n3_package_*` (NEG OK: 6 + 1 failed).
- [x] **The Goggles 3 panel is unchanged.** `git diff origin/train-181 -- gui/analog.py gui/analog_runner.py`: 0 removed
      lines (only `n3_package` and two constants added). Pinned by `::test_the_goggles3_analog_panel_code_is_unchanged`
      (sha256 of the source of 12 G3 panel / runner steps, taken on train-181) and
      `::test_a_goggles3_try_still_gets_exactly_its_old_arguments`. These two pass on the old code by design (they
      pin, they do not add behaviour), so no negative control applies.
- [x] **Item 2 - one start: temp-root -> the analog package's Try.** `orchestrator/n3_onebutton.py` `run()`:
      preflight -> `n3_adb.run` (root channel, stock RNDIS) -> identity over the channel (`ro.build.product`
      e3t_zv300, incremental 29024) -> Keep check (`n3_analog_kept`) -> old adb values read and logged ->
      `setprop service.adb.root 1; setprop service.adb.tcp.port 5555; stop/start adbd` (no `sys.usb.config`, no
      `persist.*`) -> `adb connect 192.168.60.2:5555` -> the analog package's `try` -> on every end (also error,
      Ctrl+C) `end`, `adb disconnect`, old values back (adbd started again only if it ran), channel closed
      (`n3_adb.stop_and_revert`). Launcher flag `--experimental-n3-analog --n3-firmware=01.00.0900
      --analog-package=FOLDER` (`n3_analog_mode`); the analog verbs go through the analog panel runner's own
      `Runner.params` / `cli_args` (`--no-service-mode --accept-risk`, model e3t_zv300) in the hidden mode, as on
      a Goggles 3. Windows spec hiddenimports gains `n3_onebutton`; `docs/warnings.md` says what it changes.
      Tests `test_n3_onebutton.py::test_one_start_*`, `::test_the_rollback_*`, `::test_a_stop_during_the_try_*`,
      `::test_a_refusal_after_the_preflight_*`, `::test_no_adb_answer_*`, `::test_the_console_one_button_wires_*`.
      NEG OK on aa84d311 (collection error: the module does not exist there).
- [x] **Item 3 - firmware preflight.** `n3_firmware.onebutton_refusal`: 01.00.0900 only; 01.00.1000+ get
      `DOWNGRADE_TEXT` (a one-time downgrade to 0900 in DJI Assistant 2 is the user's own step; this program never
      changes the firmware; nothing changed). `gate_refusal` appends the same sentence for 1000+. The preflight
      runs before adb lookup and USB in `n3_analog_mode`. Tests `::test_the_one_button_preflight_allows_0900_only`,
      `::test_1000_and_newer_are_told_*`, `::test_a_1300_one_button_start_touches_nothing`. NEG OK on aa84d311
      (collection error: `onebutton_refusal` does not exist there).
- [x] **Item 4 - `zv300` stays `refused`** in `device_profiles` until an owner on 0900 confirms the picture
      (analog #73). Pinned by `::test_the_n3_profile_stays_refused_until_hardware_confirms`.

## Round 3 (coordinator, 18.12)

- [x] **The button on the N3 card** (`gui/ui/screens/goggles.html`, card `gg-n3streambox`): heading, what-changes note,
      beta note, its own acknowledgement box `gg-n3analogack`, button `gg-n3analog` (enabled only with the box ticked
      AND a firmware picked, idle), the same `gg-n3fw` picker and firmware-help bar; `MINE` gains `n3_analog`. Nine
      keys in all 14 languages (`goggles.n3_analog_heading/_what/_beta/_ack/_start`, `goggles.starting_n3_analog`,
      `py.goggles.n3_analog_downgrade/_other/_no_package`), `shell.html` rebuilt with `scripts/sync_shell_i18n.py`.
- [x] **Beta + risk acknowledgement like `n3_stream`**: `n3_analog(risk_ack)` refuses without the tick; the notes say
      what changes (root channel + root adb on the USB network link, files in the goggles' temporary folder, ANALOG in
      the menu until power-off; no system area, firmware or USB mode), that it is not confirmed on N3 hardware, and
      the rollback (Stop, or off/on).
- [x] **The Try's real writes are judged** (`shramko_goggles_link.py` `_n3_analog_verb`): the CLI's final
      `result.wrote` against the channel's `writes` (window: `AnalogApi.n3_package` -> JSON file ->
      `--analog-writes=FILE`) with `analog_runner.judge(model='e3t_zv300')`; a mismatch returns `N3_WRITES_RC` (6),
      `n3_onebutton.run` then skips the wait and runs `end` + the full rollback at once. Console without the file:
      nothing declared, so any reported write is refused. Also fixed: a good Try now waits for Stop (the Try exits and
      leaves analog up, menu-cli/1) instead of ending at once. Tests `::test_a_try_that_writes_*`,
      `::test_a_try_that_wrote_outside_*`, `::test_stop_while_analog_runs_*`. NEG OK on 9b158acf (2 + 2 + 2 failed).
- Finding for the analog lead: the N3 module stages into `/data/local/tmp/odji`, which is outside
  `MODEL_WRITES_ALLOWED_DIRS` (`/data/shramko-analog`, `/vendor/shramko-analog`, ...). If its Try reports those paths
  in `result.wrote`, GL refuses and rolls back: the channel's `writes` and that rule must agree before a live run.
- [x] **Fixed on the GL side (coordinator, round 4):** `gui/analog_channel.py` `MODEL_TMP_ALLOWED_DIRS` = exactly the
      `odji` folder under `/data/local/tmp`; `_never_written` lifts the tmp deny only there, `model_write_allowed` allows
      it. Everything else in tmp stays refused: `shramko-n3`, Goggles Link's own files, siblings (`odji2`, `ODJI`,
      `odjix`), `..` / `.` / `//` / backslash escapes, the folders holding it. Tests `tests/test_n3_odji_writes.py`
      (17, each refusal next to the allowed odji path; NEG OK on c18fc876: 17 failed). One line to the analog lead's
      inbox (vault e44f56b): the N3 channel `writes` must list the odji files exactly.
      Checks on 57ed57c6: N3 + analog + GUI + i18n 2159 passed, 7 skipped; gates `--base origin/train-181` 5 run, 0 failed.

- **PR #408 compared (read only).** Its one commit 412c1968 is a cherry-pick of this branch's b1f84347 with the same
  `git patch-id` (d36a4f81) on base 6335de35, which this branch contains: nothing to bring over, same author. One
  intended difference: #408 still has round 1's DJI Assistant 2 re-check inside `n3_adb.run` / `run_sweep`; this
  branch removed it in c81dc598 (main()'s `assistant_gate` from 2d7f0895 covers it, coordinator: no duplicate).

## Round 5 (adversary review FIX, 18.12)

- [x] **F1 (HIGH), dead man.** `n3_analog_mode` installs `deadman.install` like `n3_stream_mode` (after the preflight
      and the package check, so a refused start installs nothing); `active` is cleared in `finally`. Its
      `request_stop` is `n3_onebutton.emergency_stop`: the same rollback as Stop, in the same order, inside the dead
      man's budget: the analog package's `end` (bounded to half the request time, 1.25 s of 2.5 s), the saved adb
      settings put back, `n3_adb.stop_and_revert`; `adb disconnect` skipped (the adbd restart drops it). Shared
      `state` (`new_state`, `undo_once`): the rollback runs at most once, from run()'s `finally` or from the dead man.
      Beta text (14 languages, `goggles.html`, `shell.html` synced) and `docs/warnings.md` now say what a hard kill,
      power loss or pulled cable leaves (analog, root adb over the cable, the command channel; files in
      `/data/local/tmp/odji` can stay) and that switching the goggles off and on ends all three.
- [x] **F2 (LOW), listener on a failed activation.** Fixed in shared code: `n3_adb.activate` now sends the DUML stop
      command (`foo;pkill -f 'nc -l'`, the one `spawn_shell` sends first) once over the still-open log-export port
      when the channel does not come up after `spawn_shell` (INACTIVE / NOTFOUND / ERROR, no answer on the port, no
      reply, an exception). That covers `--experimental-n3-stream` and the one-button; `n3_onebutton.run` marks
      the state undone on that path. The RNDIS adapter is not probed again for it (B-063).
- Tests in `tests/test_n3_onebutton.py`: window close mid-analog (end, adb back, channel closed, once), normal Stop
  rolls back once, refused start installs no dead man, emergency stop with a timed-out `end` still runs every step
  once, five failed-activation cases send exactly the stop packet, an exception sends it before it propagates, a
  working activation keeps its listener. NEG OK on 16c0ba4a: F1 3 failed (the refused-start guard passes there
  too, as expected), F2 6 failed.
- Checks on 27265623: N3 + analog + GUI + i18n + Assistant tests 2170 passed, 7 skipped; gates
  `G1,G2,G5,G6,LINKS --base origin/train-181` 5 run, 0 failed.

## Hardware checks for the N3 tester (#73, firmware 01.00.0900, Windows, PowerShell)

```
# 0. Before: note the USB mode and the network adapter
Get-NetAdapter | ? InterfaceDescription -like '*NDIS*' | ft Name,Status,ifIndex
Get-PnpDevice -PresentOnly | ? FriendlyName -like '*NDIS*' | ft Status,FriendlyName   # Status OK, no Code 28
# in a second window, keep running for the whole test:  ping -t 192.168.60.2
# 1. Start: Goggles screen > N3 card > pick 01.00.0900 > tick the beta box > "Start analog on the N3 (beta)"
adb connect 192.168.60.2:5555                                   # expect: connected to 192.168.60.2:5555
adb -s 192.168.60.2:5555 shell id                               # expect: uid=0(root)
adb -s 192.168.60.2:5555 shell getprop sys.usb.config           # expect: rndis,mass_storage,bulk,acm (no adb added)
# 2. Through the adb restart the adapter must stay up: the ping never stops for more than ~2 s,
#    Get-NetAdapter still says Up, Get-PnpDevice still OK (no Code 28), no blue screen.
# 3. Rollback: press Stop, wait 10 s
adb connect 192.168.60.2:5555                                   # expect: failed / refused (adb over the network is off)
#    the program's log has "adb settings before the change: ..." and no "did not finish" line;
#    switch the goggles off and on: the menu has no ANALOG, the goggles work as before.
# 4. Window close (dead man): start again as in 1, then close the program window with X while analog runs
adb connect 192.168.60.2:5555                                   # after ~5 s expect: failed / refused
#    the menu has no ANALOG any more; if it still has, or adb still connects: switch the goggles off and on.
```

## What is left

1. Done in round 3 (button, 14 languages, writes judge); the dead man for a closed window / console is round 5 (F1).
   Not verified: that the analog `end` finishes within 1.25 s on a real PC (else the goggles keep analog until a
   power-cycle, as the beta text says).
2. **Live check on an N3 on 01.00.0900** (owner, #73): that adbd listens on 192.168.60.2:5555 after the setprops
   without any USB composition change, that Windows keeps the RNDIS adapter up through the adbd restart (B-063
   class), and that the rollback leaves `service.adb.tcp.port` / adbd as before.
3. The fw 11/13 d6 sweeps (`--experimental-n3-sweep`) stay behind the firmware gate (lane 181-n3 decision 1).

## Checks (round 2, on c81dc598)

- `tests/test_n3*.py tests/test_analog*.py tests/test_gui*.py tests/test_assistant*.py` (the N3 probe / sweep tests
  in `test_n3_adb.py` included): 2137 passed, 7 skipped.
- `scripts/gates.py --only G1,G2,G5,G6,LINKS --base origin/train-181`: 5 run, 0 failed.
- Negative controls vs origin/train-181 (`neg_control.py`): window button 6 failed, panel package 1 failed, launcher
  flag / preflight / wiring 3 failed: all NEG OK. Round 1 vs aa84d311: preflight and chain NEG OK by collection error
  (the new symbols did not exist there).

## Checks (round 3, on 3cf7bd2a)

- N3 + analog + GUI + Assistant tests (the headless `tests/test_gui_i18n.py` included): 2142 passed, 7 skipped;
  `tests/test_gui_i18n.py` alone 45 passed. Gates `G1,G2,G5,G6,LINKS --base origin/train-181`: 5 run, 0 failed.

## Cost notes

- Round 1 + 2: the most turns went to reading the G3 analog panel (`gui/analog.py` `_spawn_checked`, `_adb_devices`,
  runner `params`/`cli_args`) to see that it only knows USB adb, and to the re-scope after the coordinator's message
  (item 1 already done in 2d7f0895). A line in `docs/agent-map.md` saying "assistant_gate covers every N3 mode in
  main()" and the analog panel's adb assumptions would have saved about eight turns.
- Round 3: the most turns went to the 14-language texts (one script file with every translation, run once) and to
  finding that `try` exits with analog left up, so the chain must wait for Stop. Reading `analog_runner.request_stop`
  first would have shown that in round 1.
- Round 5: the most turns went to fitting the dead man's emergency into its 3 s budget (reading `Deadman.request`,
  `EXIT_BUDGET_S`, `stop_and_revert`) and to a wrong `git commit -S` (this repo's commits are unsigned, only the
  Signed-off-by trailer). A note in `docs/agent-map.md` on "dead man budget per N3 mode" would have saved three turns.
