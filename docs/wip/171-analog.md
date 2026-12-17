```
RESUME-FIRST: before anything run `git log b5b3a90..HEAD --oneline`, `git status --short` and read
"## Status" in docs/wip/171-analog.md. If work exists, you are continuing it: never redo committed steps or
re-run checks that passed for unchanged inputs; uncommitted files are your predecessor's work in progress —
inspect the diff, finish or revert it, commit first. CHECKPOINTS: commit after every finished step and
update the Status checklist in the same commit; commit before any run longer than 2 minutes.
```

```
COST: every reply re-reads your whole context. Start from the lane status file and docs/agent-map.md.
Read a file by the needed slice, once; keep
command output under 3k tokens (tail, counts, logs to a file). Write files with the Write tool, never a
heredoc. Negative control in one command: neg_control.py --repo R --ref OLD --files F -- <test>.
Before returning add one line to "## Cost notes": what took the most turns, what would make it cheaper.
```

# Train 1.7.1, lane `analog`: the Analog FPV panel on a signed channel

Lane status file: `docs/wip/171-analog.md` (this file). Branch `lane/171-analog` from `train-171`, base `b5b3a90`. Spec: `171-analog-panel.md` r3 (A0-A8; part B
is not this lane). Package side: the contract in the vault note "Shramko Goggles Link — аналог в программе, канал версий
(договор 13.12)". Order in the app lane (`171-tasks.md`): after #342; `jsapi.py`, `shell.html`, `en.json` and the spec are
shared, so this lane rebases on whatever merged before it. Touches the goggles path: goggles and adb only by the lead
holding `C:/dev/.goggles-lock`; a worker runs no adb and no goggles, ever.

**Goal (the owner, 13.12):** read it in the program and with one button install and activate the newest colour analog
version on the goggles, 01.00.1600 first, new versions without a new Goggles Link release, nothing from a site.

- Lead decision D21 (14.12, review 2j minor): while the tinkerglass guard is true, the rows checked before it keep their ways back: not_restored (retry_restore), running and temporary_until_power_off (stop), unfinished (Remove), foreign (no actions). They only undo or stop; every other action stays hidden under the guard (D20).
- Lead fix (14.12): the helper texts and prompt name the real GitHub label 'level: light' (no coding needed) in all 14 locales; no 'no coding' label exists in the analog repo. nl before4 uses the window's own words (Actief, Klaar); it before3 names the analog, not DJI Assistant 2.

## Files this lane owns

- New `gui/analog_channel.py`: fetch (raw, then jsDelivr), Ed25519 check, strict JSON, `type`/`contract`/fields/caps,
  serial store, sticky withdrawn set, 24 h validity for Install, built-in copy (texts only), package download, zip rules,
  `<sha>.partial` unpack, per-file hash list, keep-installed rule, the Startable rule with the built-in allowlists.
- New `gui/analog_runner.py`: spawn of the hidden mode, run folder and `run.log` tail, flags, `ANALOG_LOCK`, journal,
  `stop.request`, the restored rule, `result.wrote`, sleep and shutdown block for write verbs, 10 min "still working".
- New `gui/analog.py`: `AnalogApi` (jsapi namespace `analog`): the A3 state machine under one lock, the A2 row choice
  (one fixture table), the read path (slot, lock, guard branch, `reach`, transport id, `model_gate`, incremental, status).
- `gui/_ed25519.py` from PR #301 (as is, plus RFC 8032 vectors in its test).
- Shared edits, small and named: `gui/jsapi.py` (`Desktop.analog`, `closing()` waits for a live run),
  `gui/host.py` exit path and `shramko_goggles_link.py` `_stop_bundled_adb` (skip while the journal is live), the
  hidden `--analog-run <pkg dir> <verb> ...` dispatch at the top of `shramko_goggles_link.py` (isolated `sys.path`, no
  GUI, no adb stop at its exit), `gui/community.py` (the 5 analog doors go), `gui/ui/shell.html` (the panel),
  `gui/ui/i18n/en.json` (new keys; removed `shell.analog_*` keys also from the 7 other files),
  `packaging/ShramkoGogglesLink-Setup.spec` hiddenimports (the three modules plus the standard modules `analog_cli.py`
  imports, A8 q8) with `tests/test_spec_hiddenimports.py`.
- Tests: new `tests/test_analog_channel.py`, `test_analog_runner.py`, `test_analog_panel.py`, fixtures
  `tests/fixtures/analog/` (a test Ed25519 key pair made for the tests only, channel files, zips, a fake `analog_cli.py`);
  updated `test_gui_u166_analog.py`, `test_gui_168_building.py`, `test_gui_contract.py` (new namespace).
- `docs/agent-map.md` row "Analog FPV panel".
- Lead decision D5 (14.12): also `tests/u166_analog_fake_api.js`, `tests/u168_building_fake_api.js`,
  `tests/test_analog_package.py`, `tests/test_analog_read.py`, `tests/test_analog_wiring.py`, `gui/ui/i18n/*.json`
  (`gui/ui/i18n/en.json`, `gui/ui/i18n/fr.json`, `gui/ui/i18n/hu.json`, `gui/ui/i18n/pl.json`, `gui/ui/i18n/ru.json`,
  `gui/ui/i18n/tr.json`, `gui/ui/i18n/uk.json`, `gui/ui/i18n/zh-Hans.json`, `gui/ui/i18n/de.json`,
  `gui/ui/i18n/pt-BR.json`), `tests/test_i18n_all_keys.py`, `gui/stream.py` (D2 only).
- Lead decision D12 (14.12 (2)): also `tests/test_analog_panel.py` and `tests/test_analog_release.py`; D9 also
  `gui/stream.py` and `shramko_goggles_link.py` (the two analog texts only). The lane-made tests these decisions name
  or reverse (D7, D12): `tests/test_analog_keep_per_goggles.py`, `tests/test_analog_adversary_7f.py`, `tests/test_analog_adversary_7j.py` (D11),
  `tests/test_analog_adversary_7b.py` (ruff only), the new `tests/test_analog_facts_1412b.py` (D7, D8) and `tests/test_analog_texts_1412b.py` (D9, D10).
- Lead decision D13 (14.12 (3)): `orchestrator/deploy_goggles3.py` (the coexist gate on the Start path only) and the
  new `tests/test_analog_coexist_1412c.py`.

**First-screen texts (spec part B) are a separate small lane, `171-lane-first-screen`**, not lane B and not this lane:
it owns `orchestrator/device_profiles.py` (`Profile.support`, `supported_sentence()`), `gui/home.py`,
`gui/ui/screens/home.html`, the FAQ key and the first-screen keys of all 8 locales. It merges before this lane (both
edit `en.json`). This lane only reads `device_profiles.classify_usb`.

## From the old PRs

- **#301 (reuse):** `gui/_ed25519.py`; from `gui/analog.py` the shape of `status/start/stop/disclaimer`, the sha256 check
  in `_ensure_package`, the run-folder reading idea (`_watch_run_dir`, `_final_text_and_state`); from
  `tests/test_gui_analog.py` the signed-manifest fixtures and the fake runner, adapted to `menu-cli/1`. Read each reused
  function before taking it.
- **#301 (drop):** `releases/latest`, the pinned v0.3.1 and its `except Exception` fallback, bash and `_find_bash`,
  `_read_child_pid`/`_pid_alive`/`_signal_graceful_stop` (kill on an MSYS pid), any `-StopOnly` stop, its doors.
- **#344 (drop all):** `gui/analog_menu_gui.py`, `goggles-mods/dist-tinkerglass/*.zip`, `goggles-mods/tinkerglass/build.sh`,
  `docs/analog-menu.md`; the writing logic lives in the analog package; its tests belong to the analog repo.
- **#299 (drop):** `analog/pin.py` and the pin rule; its state names were read into spec A3.
- Closing #301, #344, #299 with a link and thanks is the lead's step after merge (workers never comment).

## Update 13.12 ~16:00 UTC from the analog lead (overrides the spec, the stage prompts and the lines above where they differ)

Analog repo PR #137 (da572d1, 3cf0ef2), contract `docs/goggles-link-contract.md` there; v0.5.1 zip
`570d9d16e2cef25622d6fd1a2daa2a6a9259019d3d74838fecda057f327ce741`, 1731189 bytes (v0.5.1-alpha pre-release 13.12, built
from 08bbf9e, PR #137 merged; every earlier zip sha is void); channel serial 1 published 13.12 under mainpc-2026-12. Read the contract file with `gh api repos/AndriiShramko/shramko-analog-fpv-link/contents/docs/goggles-link-contract.md?ref=da572d1`
or `gh pr diff 137 -R AndriiShramko/shramko-analog-fpv-link` (read only) when your stage needs a field name.

- **menu-cli/1 verbs are short, there is no long run and no `stop.request`.** `try` returns when the analog session is
  up; stopping is the verb `end`. The runner runs one verb at a time and waits for its exit (with a timeout per verb and
  a "still working" line after 10 min; never kill). Closing the window during a verb waits for it. The stop-by-file
  design is dropped; the "never kill, never a second process while one runs" rule stays.
- **New CLI options:** `--expect-device <serial>`, `--expect-incremental <build>`, `--label <A-Za-z0-9._->`
  (ps1: `-ExpectDevice`, `-ExpectIncremental`, `-Label`). Wrong goggles: exit 3, `code: "wrong_device"`, before any
  write. The panel always passes `--expect-incremental` (the firmware it read) and `--label` (its run id).
- **New JSON fields after every verb that reached the goggles** (a read-back): `stock_now` (nothing of ours on the
  goggles, DJI USB), `needs_power_cycle` (the state changes at the next power-on: the panel asks to switch the goggles
  off and on and never says "as before" while it is true), `firmware` (e.g. 38460), `pinned_bundle`, `label`;
  `tinkerglass_usb: {now, at_power_on}` (`now` read from `sys.usb.config`). New state `firmware_changed` (DJI updated
  the firmware after Keep): the panel offers Remove, then Install.
- **Signature rule:** a channel that has a non-withdrawn entry with `permanent` in `modes` is accepted only when signed
  by `mainpc-2026-12`; the laptop key may publish Temporary entries and withdrawals only. Serial floor is per
  `contract`. (Stage 2 or, if stage 2 is done, stage 3 adds this with tests: a laptop-signed channel with a permanent
  entry is refused; with only temporary entries it is accepted.)
- **Maintenance verbs** (status, end, remove, boot-off, usb-off) run through the recommended `menu-cli/1` entry for that
  firmware; if there is none, through the cached package that installed. `remove_with` is gone.
- **`analog_cli.py` stdlib imports** (for `hiddenimports`): argparse, collections, contextlib, ctypes, hashlib, io, json,
  ntpath, os, pathlib, re, shutil, struct, subprocess, sys, tempfile, threading, time, uuid, zipfile. It imports
  Goggles Link modules only inside functions and only from the program's own paths.
- **Never let the CLI start a second Goggles Link.** `analog_cli.py` v0.5.1 `bring_up_adb` (line 160): with no adb
  device it searches Downloads for a Goggles Link installer and runs it (`--cli --scan-report`). The panel raises service
  mode itself before any verb and always passes `--no-service-mode` (in v0.5.1 since 3ceaf71: with no adb device the
  CLI answers `needs_service_mode`, exit 3, and starts nothing). The runner also refuses to call a verb when its own
  `adb devices` shows no device (test: zero spawns of anything but the CLI).
- **01.00.1400:** recommended stays v0.4.2 with `oneclick/1`; the panel shows its version and notes with no Start (no
  1400 goggles for a live run). A `menu-cli/1` package for 1400 comes after a tester run.
- **Keep gate (power cut), lead decision revised:** the analog lead read tinkerglass f5042f0: each start-up file is
  temp, fsync, rename, fsync of the folder (`tgc.c:89-103`), `/vendor` rw only during the write, and the start trigger is
  armed only after a healthy start (`settle ... arm`, `install.c:567`), so a cut during install gives a normal DJI boot;
  the analog side now `sync`s after the backup copy. Gate (b) becomes: the goggles-safety adversary (stage 7) confirms
  this by reading the pinned bundle's source in the package zip. Keep shows "Do not switch the goggles off while
  installing" during install.

## Lead decisions after wave 1 (13.12, overrides the stage list below where they differ)

Answers to the stage 2-5 requests:
1. **PC screen during an analog step** (stage 5, request 1): `gui/stream.py` `Session.run_session` refuses Start while
   `analog.pc_screen_gate()` is not None. Stage 6a may edit `gui/stream.py` for this check only.
2. **kill-server** (stage 4): the launcher's reach path (`adb.kill_server()` near line 1520 of `shramko_goggles_link.py`)
   does not kill the adb server while the analog journal shows a live run. Stage 6a, this check only.
3. **DJI Assistant 2** (stage 5, request 2): `reach_service_mode(..., close_assistant=True)`; the panel passes False and
   refuses with its own text when DJI Assistant 2 runs. Default True keeps today's behaviour for the PC screen. Stage 6a.
4. **Shutdown block** (stage 4): wired in the host with `closing()`. Stage 6a.
5. **Allowlist:** add `/data/vendor/tinkerglass` (tinkerglass's own old folder, removed by `remove`) to
   `WRITES_ALLOWED_DIRS`, with a test; nothing else is widened. Stage 6a.
6. **Left from stage 5:** Cancel during a download, the Update flow, the band and channel arguments for `needs_channel`:
   Python side in stage 6a; their user texts are listed in Status for 6b.
7. **Contract fields `adb_version` and `writes`:** asked of the analog lead 13.12 (with the exact paths). Until the real
   channel carries them nothing is startable; that is the intended behaviour. Tests keep using the fake.
8. **Built-in channel copy** `gui/analog_channel_builtin.json` and its packaging `datas` line: the lead, at release.
9. **Keep gate (b):** the stage 7 adversary reads the tinkerglass source at commit f5042f0, pre-cloned read-only at
   `C:/dev/ggl-wt/_ref/tinkerglass-f5042f0` (`device/runtime/common/tgc.c`, `device/runtime/tgd/install.c`,
   `device/runtime/tgd/session.c`). Never build or run it. The package zip has no tinkerglass source.

Stage 6 is split: **6a** wiring and safety (items 1-6, no `en.json`, `shell.html` or i18n edits) and **6b** the panel
(`shell.html`, `en.json`, the 7 other locales, `Desktop.analog`, doors removed, hiddenimports), after the lead merges
lane/171-first-screen into train-171 and train-171 into this lane. Stage 7 is two agents: an independent code review
and the goggles-safety adversary.

The lead does not edit this file while a stage runs (`ff59ce6` swept stage 2's uncommitted lines into a lead commit).

## Lead decisions 14.12

D1 Allowlist: v0.5.2-alpha of the analog package writes /data/shramko-analog/ (root, 0700), not /data/local/shramko-analog. In gui/analog_channel.py WRITES_ALLOWED_DIRS, /data/shramko-analog replaces /data/local/shramko-analog. Boundary tests: /data/shramko-analog-x, /data/shramko-analogx, /data and /data/local/shramko-analog are refused. With the real signed channel serial 2 (copy the bytes of U:/Temp/claude/s/371095445015/scratchpad/chan-s2/cdn.json and cdn.sig unchanged into a test fixture), start_problems for the 01.00.1600 v0.5.2-alpha entry is [] and v0.5.1 stays [], the 1400 entries still give 'protocol'. If the lane keeps a built-in offline channel (gui/analog_channel_builtin.json/.sig), replace it by these serial-2 bytes when check_bytes accepts them; else say why. Panel text analog.writes.backup in all 8 maintained locales names the new folder.
D2 Keep key: the adb serial is shared by DJI goggles (987654321ABCDEF, orchestrator/deploy_goggles3.py D9), so it never keys a Keep or power-cycle fact. Key = sha256 of the unit serial inside the Windows bus name (Goggles3-<SN>, e3t-<SN>), taken where the window or the panel already chose the goggles by bus name. No bus name known (not Windows, console path without --goggles, any doubt): the key is unknown and every stored fact blocks the PC screen (PC-wide). A fact is cleared only by a restored Remove or End whose read-back shows stock_now true on goggles with the same bus key; a Check never clears; a refused or needs_risk Try restores try_up and the key's facts to their values before the spawn (7h MAJOR, test as probed in 7h). keep_gate's no-panel path (console, restart) reads try_up too (7h minor). gui/stream.py Start passes the bus key it already knows (one argument; the assistant lane also edits stream.py, keep your change small). Fix the goggles_key docstring.
D3 analog.row.installed (8 maintained locales): say that after Remove the goggles must be switched off and on.
D4 tests/test_i18n_all_keys.py: the 8 maintained files (en fr hu pl ru tr uk zh-Hans) have every en key; community files (de it pt-BR nl cs es id, whichever are present) may lack keys (English fallback) but have no unknown key and the same {placeholders}; drop any rule that the folder holds exactly 8 files.
D5 Files this lane owns now also: tests/u166_analog_fake_api.js, tests/u168_building_fake_api.js, tests/test_analog_package.py, tests/test_analog_read.py, tests/test_analog_wiring.py, gui/ui/i18n/*.json, tests/test_i18n_all_keys.py, gui/stream.py (D2 only). Write that into the lane file.
D6 The v0.5.2 verbs pause/resume and the fields ours/session are for 1.7.2, not now (lane file note only).

Note (D6): 1.7.1 does not call the v0.5.2 verbs `pause`/`resume` and does not read the fields `ours`/`session`; they are 1.7.2 work.

## Lead decisions 14.12 (2)

(Panel, lane 171-analog (after 7k, origin 440fe12))

D7 Check with a known bus key. A Check whose read-back of the same goggles shows the analog not installed (stock) and no analog process in memory clears every fact of that bus key (keep, power_cycle) and clears try_up when the Try ran on that key. A Check under the unknown key clears nothing. Why: D2's "a Check never clears" was aimed at the shared adb serial (987654321ABCDEF). With the bus key, the goggles' own read-back is the strongest evidence, and without it the user stays locked out after the power cycle (round-2 major). The asserts 7k reversed (test_analog_adversary_7f.py:34-35, test_analog_read.py:323) go back to "a Check after the power cycle opens the gate" for the same bus key. Add: a Check of goggles B (another bus key) leaves every fact of goggles A.

D8 Facts under the unknown key (no bus name, for example layout REV_0540 / trd.G3_TG). keep and try_up stored under the unknown key are cleared by a restored Remove or End whose read-back says stock_now true, under any key. Such a Remove sets the power_cycle fact (never try_up) under its own key when the analog may still be in memory. A power_cycle fact under the unknown key is cleared by a Check under a known bus key that reads stock and nothing in memory: after the power cycle the goggles come back with a bus name. Before you build the last sentence, read the coexist gate on the Start path (TG_STATE read in shramko_goggles_link.py and gui/stream.py) and write in Status, with file:line, whether it refuses the PC screen while the analog process is still in memory. If it does not, the last sentence becomes: an unknown-key power_cycle fact is cleared only by a restored Remove or End. Say which one you built. Test the round-2 probe sequence: G3_TG Check (installed, on at power-on) sets keep PC-wide; a restored Remove under the unknown key clears keep, sets power_cycle and leaves try_up false; power cycle; a G3 Check (bus key, stock, nothing in memory) opens the gate.

D9 Texts. py.stream.analog_after_try: "switch the goggles off and on (or press End in Analog FPV), then press Check my goggles and start again". py.stream.analog_power_cycle: "switch the goggles off and on, then press Check my goggles and start again". The Keep refusal names Remove in Analog FPV as the way out. All 8 maintained locales and the English copies in gui/stream.py and shramko_goggles_link.py. grep the tests for the old wording.

D10 analog.writes.backup names no device path: the BANNED rule in tests/test_analog_panel.py stays, and the panel list already shows the declared path. D3 gets its pin test: in each maintained locale, analog.row.installed holds the power-cycle phrase after that locale's analog.btn.remove value.

D11 /data/local/tmp. Inside it, refuse any declared write whose file name is one of Goggles Link's own files (orchestrator/deploy_goggles3.py OUR_TMP_FILES). The one exception is natartos_watchdog.state, and only if the coexist contract names it as written by the analog package (look in docs/wip/171-coexist.md and docs/wip/train-plan/; cite file:line in Status). If no contract names it, refuse it too and say so in Status: the lead then asks the analog lead. Test both.

D12 Test hygiene and files. The console case in tests/test_analog_keep_per_goggles.py sets SHRAMKO_GOGGLES through monkeypatch (round-2 blocker); run that file together with tests/test_device_profiles.py. The lane also owns tests/test_analog_panel.py and tests/test_analog_release.py (point its serial-1 pin at a serial-1 fixture if the built-in copy is serial 2 now). Fix the ruff F401/F811 in the three lane test files. Gate: stage_check with --base 440fe12. The whole suite is run by the lead at the merge, not by you.

## Lead decisions 14.12 (3)

(Panel, lane 171-analog (after 7n, origin 4b293b1))

D13 The goggles' own state at Start is the main guard. orchestrator/deploy_goggles3.py is granted to this lane for the coexist gate on the Start path only (the coexist lane is merged into the train; no other 1.7.1 lane touches this function). When /vendor/tinkerglass is gone but an analog process is still in memory, the gate refuses the PC screen with the power-cycle text, instead of returning 'today' (deploy_goggles3.py:1280 at 7l). Read it with the same read-only marker the panel's read-back uses for "in memory" (needs_power_cycle; find how analog_cli status and tg_coexist decide it, cite file:line) and only read-only commands (pidof, ls, cat). No new adb write, no kill. Test: folder gone + process in memory gives the refusal; folder gone + nothing in memory gives 'today'; a read that fails counts as "in memory" (fail closed) on goggles where the panel ever saw the analog, and as 'today' otherwise (say which rule you built and why in Status).

D14 With D13 in place, D8's main sentence applies: a power_cycle fact under the unknown key is cleared by a Check under a known bus key that reads stock and nothing in memory. The any-key clear of the unknown-key keep and try_up by a restored Remove/End (round 7m MAJOR 3) is accepted as a documented risk: write it under "Known risks" in the lane file with the reason (D13 reads the goggles' own state at Start, so a stale or wrongly cleared fact can no longer give the PC screen to goggles with the analog in memory). The D9 power-cycle text then holds for both keys.

D15 A Check reads USB again after the status read; when bus_key differs from the key taken before the read, it notes no fact (no _note_stock, no _note_keep) and says the goggles changed (round 7m minor).

D16 /data/local/tmp/natartos_watchdog.state is allowed for the analog package by name, the only exception to D11. Why: the analog lead declared it on 13.12 in the writes list of v0.5.1 ("natartos_watchdog.state from your deploy_goggles3.py"), our 13.12 writes decision accepted those lists, and v0.5.2-alpha is the main version for 01.00.1600 (owner's brief 13.12 ~14:10). The lead asks the analog lead what it writes there and when; a later answer may narrow this. Pin it: the real serial-2 channel's 01.00.1600 v0.5.2-alpha entry has start_problems [] again; any other Goggles Link name in /data/local/tmp stays refused.

D17 Whole-folder declarations of /data/local/tmp/ (v0.5.1 and v0.3.1, published and signed before D11) stay accepted as a documented exception for exactly those entries (version + zip_sha256 pinned in the code). Any other entry that declares the whole /data/local/tmp/ folder is refused. The lead asks the analog lead to narrow v0.5.1's list in the next channel serial.

D19 (14.12 night, Wave 2h; lane 171-analog, stage 7q): the tinkerglass guard the read took from tinkerglass_guard.present() survives every later USB look while the bus key has not changed (open() at gui/analog.py ~709, _spawn_checked ~1021, the Check path of 7p): keep it in one place (facts/choose_row read guard = USB guard OR the current read's guard), not three copies. Test: Check on guard goggles, then open(), the row is still 'guard' with usb_off; goggles swapped between them, the old guard is not carried over. Correct the 7p Status line about the action path.

Gate: stage_check with --base 4b293b1. Run tests/test_deploy*.py and tests/test_tg_coexist*.py (whatever exists) with the lane's analog tests.

## Known risks

- D14 (14.12 (3)), accepted by the lead: the unknown-key facts (the PC-wide Keep `keep`, a try_up stored without a
  key, and CYCLE_UNKNOWN) end on a restored Remove/End of ANY goggles whose read-back says stock_now true (for
  CYCLE_UNKNOWN also nothing in memory), and CYCLE_UNKNOWN also on a stock Check with nothing in memory under any
  known bus key (round 7m MAJOR 3): goggles B can end goggles X's wait. Why accepted: since D13 the Start path's
  coexist gate (orchestrator/deploy_goggles3.py coexist_gate, `analog_in_memory`) reads the goggles' own state at
  every Start and refuses the PC screen while an analog process is in memory, so a stale or wrongly cleared fact can
  no longer give the PC screen to goggles with the analog in memory. What it does not cover: the analog still
  INSTALLED (Keep) is the coexist gate's own tinkerglass-present path (T1 decision order), not this fact.

## Stages (one kind of work each)

1. **Verifier** (copy). `_ed25519.py` from #301 at da742bb. Done: RFC 8032 test vectors 1-3 pass; a flipped bit fails.
2. **Channel** (think). `analog_channel.py` without the package part. Done: the A7 channel and withdrawn tests pass;
   NEG: the "HTTP 404 falls back to v0.3.1" test fails on #301's `gui/analog.py` (neg_control against da742bb).
3. **Package** (think). Download cap, size, sha256, member rules, `.partial`, hash list, re-verify, keep-installed,
   Startable. Done: the A7 package and Startable tests pass; nothing written outside the test temp dir.
4. **Runner** (think, safety). Hidden `--analog-run` mode, `run.log`, flags, journal, `stop.request`, restored rule,
   write-verb block, no kill anywhere, `_stop_bundled_adb` skip. Done: the A7 runner, restored and stop tests pass; a grep
   test finds no `terminate(`, `.kill(`, `os.kill`, `taskkill`, `-StopOnly` in the three new modules.
5. **Read path and state machine** (think, safety). Slot, `ANALOG_LOCK`, guard branch, `reach`, `-t`, `model_gate`,
   strict incremental, re-read at write verbs, report without adb during a run. Done: the A7 device, read and double-click
   tests pass with fake `winpnp` and a fake adb that records calls (zero DUML and zero `reach()` on the guard path).
6. **Panel** (by spec). `shell.html` panel, `en.json` keys, `Desktop.analog`, `closing()`, doors removed, spec
   hiddenimports. Done: the A2 fixture table drives the DOM test; the A7 invariants (one primary button, one external
   link, banned words, textContent only) and i18n tests pass; the frozen build has the modules (spec test).
7. **Adversary** (required). The goggles-safety adversary reads A0, A2 "Reading the goggles", A3, A6, the diff and the
   tests. Done: `REVIEW: PASS` recorded here. No G8, no merge before it.
8. **G8 live** (lead, goggles lock). The list below; evidence path and verdict per line written here.

## Tests without goggles (all in stage 2-6; no network, stubbed `urlopen`, test key)

Fake channel signed with the test key: 38460 both cards, Try first; 32055 `oneclick/1` listed, no Start, zero Popen;
unknown firmware -> "Tell us your firmware". Bad signature, no prefix line, unknown key, laptop-only + permanent.
Strict JSON (two `status` keys, BOM, NaN). Rollback: lower serial, equal serial with other bytes, 11 digits, serial stored
only after all checks. Withdrawn: sticky across a later channel, installed withdrawn with `remove_with`. Offline: cache
used, Install needs 24 h, nothing cached -> "internet once". Bad zip: prefix, size, sha256, each bad member name, crash at
member 3, edited file, stray `json.py`. Startable: `adb_version`, `writes`, permanent on 32055, powershell kind. Fake
device: none, two (Goggles 3 + Integra), REV_0540 with adb online, Integra, Goggles 2, N3, unknown DJI. Fake adb: wrong
model, bad getprop answers, firmware changed between Check and Install, DJI Assistant 2 after Check, lock held, PC screen
session. Double click (two threads, one spawn). Close during Try (one Stop, waits), during a write verb (no Stop, waits).
Stop during `starting`. Host exception during install (no `kill-server`). Broken read end (runner finishes). Restored
rule cases. 10 min fake clock. Each new test gets its negative control (`neg_control.py`) against `b5b3a90`.

## G8 on real goggles (lead only, DJI Goggles 3, firmware 01.00.1600)

Needs: the analog lead's `channel` branch signed with the mainpc key and v0.5.1 `menu-cli/1` published (A8 q1); the
built exe of the lane head. Evidence under `U:/Temp/goggles-video/train-171/analog/<check>/`.
- **Temporary:** Check -> Start analog -> ANALOG in the goggles' menu -> picture from an analog drone on the bench (colour
  or not, recorded) -> Stop analog -> restored line -> switch off and on -> stock DJI screen; nothing left (no
  `/vendor/tinkerglass`, `/data/tinkerglass`, no temp files of the run). Window close during Try: one Stop, restored.
- **Permanent:** Install (`install` + `usb-off`) -> switch off and on -> ANALOG still in the menu (power-off survival), bus
  `REV_0504`, the PC screen starts. Remove -> switch off and on -> the two start-up files byte-identical to the saved copy
  (sha256), no start line, no tinkerglass folders, stock USB layout. Update flow from an older to a newer test entry.
- **Guard path:** Permanent without `usb-off` (REV_0540) -> the panel offers Remove and "Let the PC screen work", zero DUML
  (log); our `--uninstall` leaves tinkerglass files alone and the analog `remove` leaves our receiver alone.
- **Adb serial of two Goggles 3** (review 7e/7f, from 7g): read the adb serial of two Goggles 3 units, write it masked
  (first 2 and last 2 characters) and whether they are equal. While equal or not read, a Keep fact is cleared only by a
  restored Remove (7g); lead decides on a unit-unique id. Also: after Remove and before the power cycle, Start of the
  PC screen (window and `--cli`) shows the power-cycle text; after off and on plus Check my goggles it starts.
- **Power cut at the start-up file write** (A8 q5), lead decision 13.12: no deliberate power cut on the owner's goggles.
  Keep ships when (a) the analog package writes the start-up files by temp file, fsync, rename on the same filesystem,
  with the backup and its manifest fsynced first (read in `analog_cli.py`/`analog_menu` of the exact sha256 in the
  channel), (b) the goggles-safety adversary confirms the atomic write and the arm-after-healthy-start in the pinned bundle's
  source (see the Update 13.12 section), and (c) the Permanent checks above pass on our goggles.
  Any of (a)-(c) missing: 1.7.1 ships with an empty permanent allowlist (Try only) and Keep says "coming soon".
  Why: the analog project already ships Permanent to people outside our program; the panel adds no new write, it runs
  the same verb, so the lever is the package's write method, proven by its code and test, not a bricked unit.
- **Cannot be checked here:** 01.00.1400 (no goggles on it; 1400 has no Start until the A8 q2 wrapper, then a tester run
  by exact sha256 or the release notes say "not run"); a DJI firmware update with the start line present (A8 q9);
  Integra and N3 analog (not supported); the Mac app (out of scope).

## Status

Lead decisions after wave 2b (13.12 evening; read first):
- Keep fact: keyed per goggles (sha256 of the USB serial the panel passes as --serial, never the serial itself),
  not one PC-wide boolean. Cleared for those goggles only by a restored Remove or by a Check of the same goggles whose
  package status reads not_installed. `pc_screen_gate()` reads the keep facts also when no window panel exists
  (ACTIVE None); with goggles whose serial is not known yet it refuses if any keep fact is set.
- Writes allowlist: add `/data/local/shramko-analog` (analog v0.5.2 moves its backup there; agreed 13.12) with a
  boundary test (`/data/local/shramko-analog-x` refused).
- Old doors: the u166/168 tests and their fake JS test doors this lane removed: delete those tests or rewrite them to
  assert the doors are gone, per the lane spec; no test may stay red.
- 7 locales: translate all analog.* and py.stream.analog_* keys from en.json (placeholders and model names kept),
  and proofread the e3t keys py.home.e3t* that came with the train merge.
- 1.7.1 keeps its own handling; v0.5.2 pause/resume, ours/session and channel `features` are 1.7.2.

- [x] 0. Lead: base `b5b3a90` (main, 1.7.0) on branch train-171. Stages 1-5 start now on a fake channel and a fake
  `menu-cli/1` package built to this spec (stop by `stop.request`, final JSON line, exit codes 0/1/2/3). Stage 6 waits
  for the first-screen lane to merge into train-171 (both edit `en.json`). Analog lead answers to A8 (q1, q2, q6, q8)
  are needed before G8, not before code; the lead writes them here when they come.
- [x] 1. Verifier from #301 with RFC 8032 vectors (gui/_ed25519.py as in da742bb; tests/test_ed25519_verifier.py 5 pass; NEG OK vs b5b3a90)
- [x] 2. Channel module and its tests, NEG against #301 (gui/analog_channel.py, tests/test_analog_channel.py 32 pass,
  fixtures tests/fixtures/analog/channel_kit.py with test-only keys; NEG OK vs da742bb on the 404 test, the failure is
  the "pinned fallback offered" assertion; NEG OK vs b5b3a90, 32 failed). Notes for the lead and stage 3:
  - Field names follow the analog repo's contract doc (`docs/goggles-link-contract.md` on its branch
    `feat/goggles-link-channel`, PR #137 there): `firmwares[]` of {name, incremental, versions}, `zip_size`,
    `zip_sha256`, flat `headline`/`status_text`/`limits`, `.sig` = 64 raw bytes, file cap 256 KiB, the built-in
    copy's serial as the floor. Spec r3 items the contract lacks are optional fields: firmware `device` (default
    e3t_zv902, key `device/incremental`), version `adb_version`, `writes`, `remove_with`, `needs_channel`, `use`,
    `changes`, `reason`. Unknown keys are ignored. Serial at most 10 digits (spec) vs the contract's < 2^53: the
    analog lead must keep serials to 10 digits (A8 q1).
  - Update 13.12 ~16:00 applied here: a laptop-signed channel with a non-withdrawn permanent version is refused
    (temporary-only and withdrawals accepted; test), serial kept per contract, `remove_with` dropped:
    `ChannelView.maintenance_entry()` = the firmware's recommended menu-cli/1 entry, None = the cached installing
    package (stage 3).
  - Stage 2 has only the protocol part of Startable (`ChannelView._offer`, `startable`); stage 3 adds adb_version,
    the permanent allowlist and the writes lists there. Install gate: `ChannelView.install_allowed` (24 h).
  - `gui/analog_channel_builtin.json` (the built-in copy) is not shipped yet: the lead adds it at release time with
    a packaging `datas` line; absent means no floor and no offline texts.
- [x] 3. Package handling and Startable rule (gui/analog_channel.py package part; tests/test_analog_package.py 57
  pass, test_analog_channel.py 32 and test_ed25519_verifier.py 5 still pass; NEG OK vs ef6774c (stage-2 module):
  57 failed; NEG OK vs b5b3a90: module absent, collection error). Notes for the lead and stage 4/5:
  - Startable = `start_problems()` empty (python + menu-cli/1, entry path ends in `analog_cli.py`, `adb_version`
    == the bundled adb's, `writes` non-empty and inside the built-in lists) and the download allowed; offers carry
    `runnable`, `why_not`, `key`; `permanent` only for `PERMANENT_KEYS` = {e3t_zv902/38460}. The two named files
    are `/cache/upgrade_test/upgrade_info` and `/cache/upgrade_test/UP_INFO_BLK_UP_TEST_SAVED_CMD` (analog_menu.py
    v0.5.1 TRIGGER_FILES). `maintenance_entry` now needs `runnable`.
  - The bundled adb's version is a parameter (`ChannelStore(adb_version=...)`, `parse_adb_version(text)` of
    `adb version` output); stage 5 must read it once from the bundled adb (not done here: no adb in a worker).
  - For the lead / analog lead (A8 q1): the contract has no `adb_version` and no `writes`; without both in the real
    channel nothing is startable. analog_menu.py also purges `/data/vendor/tinkerglass` (LEGACY_DATA_ROOT, `tgd
    uninstall --purge`), which is outside the spec's write list: widen the list (release + review) or the analog
    side leaves it out of `writes`.
  - `PackageStore(base)`: `prepare(offer, view)` before every run (kept zip sha256 again, the hash list, re-unpack
    on mismatch), `mark_installed(offer)` BEFORE `install` spawns, `prepare_installed(sha)` = the offline way out,
    `cleanup(keep)` never deletes an installing package. `wrote_as_declared(writes, wrote)` for "not as declared".
  - Stage 4: the real CLI writes its run folder into the package (`HERE/runs`) unless `--out` is given, and Python
    writes `__pycache__` next to imported modules: the runner must pass `--out <run dir>` outside the package and run
    with bytecode writing off, or the next hash-list check refuses and re-unpacks. The contract CLI has no
    `--transport-id` (argparse exits 64 on it); the fake package (tests/fixtures/analog/fake_pkg/analog_cli.py)
    mirrors that and accepts `--no-service-mode`; its `try` can `hold` and poll `stop.request` for the stop tests.
- [x] 4. Runner, journal, stop, restored rule, no-kill grep test (gui/analog_runner.py; launcher: hidden
  `--analog-run` dispatch at the top, `_analog_run_live()` gate in `_stop_bundled_adb`; tests/test_analog_runner.py 50
  pass, fixtures `fake_host.py` + fake CLI `probe`; test_analog_package/channel/ed25519 + 5 launcher/GUI test files 207
  pass, test_spec_hiddenimports 4 pass; NEG OK vs b5b3a90 (collection error) and vs 2981717 on the launcher only: the
  kill-server and dispatch tests fail). Notes for the lead and stage 5/6:
  - API: `Runner(base, adb_devices=<callable: serials of adb devices>, power=PowerBlock(...))`, `start(verb, package,
    adb=, expect_device=<serial>, expect_incremental=, writes=offer['writes'], accept_risk=, label=)` -> `Run`
    (`outcome` done/restored/not_restored/not_as_declared/needs_risk/refused/failed, `code`, `final`, `lines`,
    `status`, `stop_run`), `request_stop()`, `close(timeout, stop_session=False)`, events started/line/still_working/
    stop_requested/refused/finished; `adb_copy(bundled_adb, version)` gives `--adb`; `journal_live()`.
  - Stop reconciles the update (v0.5.1 has no stop.request): Stop writes `stop.request` (harmless; a package that
    polls it ends by itself) and runs `end` after `try` exited, then `status`. Window close: during a `try` one Stop and
    wait; during a write verb no Stop, wait; an up Try session after `try` exited stays (until power-off) unless
    `close(stop_session=True)` (stage 5/6 decide per row).
  - `adb_devices` comes from stage 5 (the runner runs no adb; None or an error = no device = nothing spawned).
  - ShutdownBlockReasonCreate must run on the window's thread: `PowerBlock(shutdown_create=, shutdown_destroy=)`
    hooks, stage 6 wires them in the host; SetThreadExecutionState is set and reset by the waiting thread.
  - `ANALOG_LOCK` = `%TMP%\shramko-analog-goggles.lock`, the CLI's own default (a run by hand shares it). The panel
    must not create that file (the CLI answers `busy`); stage 5 only reads its owner pid line.
  - Not journal-gated: the PC screen's `adb.kill_server()` in the launcher's reach path (~line 1520): stage 5's slot
    must keep the PC screen from starting during a run, or the lead gates them too. host.py needed no change (its exit
    path calls `sl._stop_bundled_adb`).
  - Restored: expected states from the contract (end, remove: not_installed; boot-off: installed_not_at_power_on or
    turned_off); also not restored when end/remove report `stock_now` false with `needs_power_cycle` false. The
    contract has no `result.wrote` yet, so "not as declared" cannot fire on the real package until A8 q1.
  - Not verified (no frozen build in a worker): the hidden mode in the windowed exe (std handles fall back to run.log),
    CREATE_BREAKAWAY_FROM_JOB there (fallback without it on ERROR_ACCESS_DENIED is tested), PYINSTALLER_RESET_ENVIRONMENT
    (needs PyInstaller >= 6.9 to unpack the child on its own), the real v0.5.1 CLI under the hidden mode.
- [x] 5. Read path, slot and lock, state machine (gui/analog.py `AnalogApi`, `choose_row`, `UsbSlot`/`SLOT`;
  tests/test_analog_read.py 70 pass (3 runs), test_analog_runner + test_analog_package 107 pass; fixture
  tests/fixtures/analog/a2_rows.json (33 A2 cases, stage 6 drives the DOM from it); NEG OK vs b5b3a90 (module absent,
  collection error) and vs 14564c1 on gui/analog_runner.py (the journal-reader test fails with PermissionError)).
  Notes for the lead and stage 6:
  - API: `AnalogApi(runner=, packages=, channel=<() -> ChannelView>, usb_nodes=, guard=, assistant=, adb_path=,
    adb_factory=, adb_version=, reach=, session_busy=, pid_alive=, cli_adb=, slot=, emit=)`; it sets the runner's
    `adb_devices` and `on_event`. Calls: `open()` (USB list + channel, no adb), `check()`, `start(version, consent)`,
    `install(consent)` (install, then usb-off as step 2 of 2), `remove()`, `boot(on, consent)`, `usb_off()`,
    `clean_up()` (our leftovers only), `retry_restore()`, `stop()`, `closing(timeout)`, `status()`,
    `pc_screen_gate()`, `report_context()`. Every answer carries `state`, `still_working`, `step`, `last_code`, `row`
    = `choose_row(facts())` {row, primary, actions, banner, try_only, params}; refusals are `{ok: false, code}`
    (busy, consent, not_checked, foreign, not_startable, changed, dji_assistant, pc_screen, lock_held, run_live,
    usb_<kind>, write_verb, status:<code>, package:<why>). Emits event `analog` with the snapshot on every state change.
  - Persisted in `<runner base>/panel-state.json`: not_restored + restore_verb, unfinished (install/remove), try_up
    (cleared when a check's `status` shows no Try), last verb (the "removed, not yet off" row).
  - Wiring for stage 6: `session_busy` = the PC screen Session's `busy`; `reach` default = the launcher's
    `reach_service_mode(adb)` (lazy import); the production factories (`winpnp.usb_nodes`,
    `tinkerglass_guard.present`, `winpnp.dji_assistant_processes`, `deploy_goggles3.find_adb/Adb`, `adb version`) are
    defaults in gui/analog.py and never ran in a test.
  - Request to the lead (files outside this lane): (1) `gui/stream.py` `Session.run_session` must refuse while
    `analog.pc_screen_gate()` is not None ("The analog panel is using the goggles" / after a Try: "check first", A8
    q7), under its own lock; the panel already asks `session_busy` when it takes `SLOT`. (2) The launcher's
    `reach_service_mode` closes DJI Assistant 2 on a busy DUML claim (~line 1579); the panel checks DJI Assistant 2
    right before `reach()`, but one started in between would be closed: add a `close_assistant=False` parameter (or
    the adversary accepts the window).
  - Stage-4 fix found here: on Windows the panel's status poll reading `journal.json` made the runner's rename fail
    (WinError 5) and the run ended as failed; `analog_runner._write_atomic` now retries the rename for up to 1 s and
    the panel reads the journal only while its own runner is idle.
  - Not done in stage 5 (spec items without a stage-5 test): Cancel during a download (A3), the Update flow (A2 Keep
    "Update": remove, power cycle, install), the `needs_channel` band/channel picker arguments. The Stop of an up Try
    session (`end` after `try` exited) goes straight to the runner (no identity re-read; the runner still requires the
    serial in `adb devices`). An unparseable lock file counts as held.
- [x] 6a. Wiring and safety, lead items 1-6 (tests/test_analog_wiring.py 42 pass; with test_analog_read/runner/package/
  channel, ed25519, test_gui_i18n and the 82 test files that touch gui.stream, gui.host or reach_service_mode: 1601
  pass, 3 failed before the package-list fix, of which 2 (test_gui_spec_lane_modules hiddenimports) fail on 221b11a too
  (NEG run) = 6b's hiddenimports; NEG OK vs 221b11a: 34 failed, 8 passed (the unchanged-behaviour controls)).
  - 1: `gui/stream.py` `Session.run_session` asks `stream._analog_gate()` = `analog.pc_screen_gate()` under the session
    lock (fail code `analog_busy`); module-level `analog.ACTIVE`/`set_active(api)`; without a panel a live journal
    still refuses; ImportError = no panel = None, any other error = busy. `UsbSlot.take` sets the owner before it asks
    `busy()` (no window where both start).
  - 2: both `adb.kill_server()` of the launcher's reach path skip while `_analog_run_live()`.
  - 3: `reach_service_mode(adb, first=True, close_assistant=True)`; False: a busy claim with DJI Assistant 2 open is a
    Fatal, never closed. The panel's `_default_reach` passes False and maps it to `NotRead('dji_assistant')`; `check()`
    then answers `fail('dji_assistant')`, row `dji_assistant`, zero CLI runs.
  - 4: `gui/host.py` `ShutdownBlock(on_window_thread)` + `winforms_caller(window)` (pywebview WinForms `Form.Invoke`,
    hwnd from `form.Handle`) + `wire_analog_shutdown()` in `run_window` -> `analog.set_shutdown_hooks()` -> the active
    panel's `runner.power`. `Program._exit_stop` (window, signal, exception, atexit) ends with `analog_closing()` =
    `analog.closing()` (Try: one Stop, write verb: no Stop, wait; an Update waiting for the power cycle is ended).
  - 5: `WRITES_ALLOWED_DIRS` + `/data/vendor/tinkerglass` only (test with the neighbours refused).
  - 6: `cancel()` (states downloading/verifying: the download stops at its next chunk, PackageError `cancelled`, nothing
    kept, no fallback to the cached package; state power_cycle: the Update ends, state `removed`); `update(consent)`
    (remove -> state `power_cycle`, slot kept, waits for the goggles off USB and back, max `UPDATE_WAIT_S` 15 min,
    `last_code` `update_timeout` -> reach -> install of the newer Keep offer -> usb-off; step dict `{n, m, verb, update,
    old, new}`); `start(version, consent, band, channel)`: a `needs_channel` offer needs `channel_arg(band, channel)`
    (bands A B E F R per the analog v0.4 README, 1-8) else `fail('channel')`; the runner passes `--channel R1` to `try`
    only. `_card` carries `needs_channel`.
  - For 6b (wiring): `Desktop.analog` must call `analog.set_active(api)` with `session_busy=<Session>.busy`; without it
    the gate is journal-only and the exit wait and shutdown hooks do nothing. New codes: `cancelled`, `channel`,
    `nothing_to_cancel`, `usb_guard`; `last_code` `update_timeout`; state `power_cycle` (in BUSY_STATES).
  - New user texts for 6b (key: English): `py.stream.analog_busy`: "The Analog FPV panel is using the goggles. Start
    again when it is done." and `py.stream.analog_after_try`: "Analog FPV may still run on the goggles. Open Analog FPV
    and press Check my goggles first, then start again." (add both to `stream._KNOWN` with en.json, else test (b)
    fails; until then shown English); `analog.state.power_cycle`: "Switch the goggles off and on and connect them
    again. This window continues by itself."; `analog.update.step1`: "Step 1 of 2: removing {old}...";
    `analog.update.step2`: "Step 2 of 2: installing {new}..."; `analog.btn.update`: "Update"; `analog.btn.cancel`:
    "Cancel"; `analog.state.downloading`: "Downloading {version}: {done} of {total} MB."; `analog.state.verifying`:
    "Checking the download..."; `analog.code.cancelled`: "Cancelled. Nothing was changed on the goggles. Press Check my
    goggles to start again."; `analog.code.update_timeout`: "The goggles did not come back within 15 minutes. Analog
    is removed: press Check my goggles, then Install."; `analog.channel.label`: "Your drone's video channel:";
    `analog.channel.band`: "Band"; `analog.channel.channel`: "Channel"; `analog.channel.note`: "This version shows
    only this channel; set the same on your drone."; `analog.code.channel`: "Pick your drone's band and channel
    first."; `analog.code.dji_assistant`: "Close DJI Assistant 2 first (it may be only an icon next to the clock),
    then press Check my goggles." The shutdown-screen reason stays the runner's English line (Windows shows it).
  - Request to the analog lead (via the lead): menu-cli/1 has no `--channel`; the real CLI answers exit 64 (usage,
    nothing written) until the contract names it. No v0.5.1 entry sets `needs_channel`.
  - Not verified (no window, no goggles in a worker): `winforms_caller` on a real pywebview window (pythonnet
    `Form.Invoke`, `Handle.ToInt64()`) and Windows' shutdown screen; the Update flow on goggles (G8 Permanent line).
- [ ] 6b. Panel, i18n, jsapi `Desktop.analog` + `set_active`, community doors removed, spec hiddenimports
  - [x] 6b-1 item 1: `gui/host.py` `analog_panel(bus)` -> `analog.window_api(emit)`; `Desktop(..., analog=)` sets
    `Desktop.analog` and calls `analog.set_active(api, session_busy=session.busy)`; `stream._KNOWN` has
    `py.stream.analog_busy` and `py.stream.analog_after_try`; spec hiddenimports + the 4 panel modules + the package's
    20 stdlib names (`ANALOG_STDLIB`, same over all 7 .py of zip 570d9d16); test_gui_adversary sweeps the panel on fakes.
    For 6b-2: en.json keys `py.stream.analog_busy` / `py.stream.analog_after_try` (English in stream.py; until then
    test_gui_i18n test_b_every_python_message is red by design); `analog` is not in `jsapi.NAMESPACES` (pywebview
    exposes every public AnalogApi method, also `closing`, `pc_screen_gate`, `facts`: 6b-2/review decide).
  - [x] 6b-1 item 2: `WRITES_ALLOWED_DIRS` += `/cache/upgrade_test` (in place of the two file names),
    `/mnt/media_rw/sdcard0/DCIM`; `WRITES_ALLOWED_FILES = ('/tmp/odji_rows.shm',)`; a path ending in '/' is a folder
    (allowed only at or inside an allowed folder, never a named file; one '/' only); `wrote_as_declared` takes folder
    forms. Tests on the real `writes` of v0.5.1, v0.4.2, v0.3.1 (channel serial 1). For 6b-2, the DCIM panel line:
    `analog.writes.dcim`: "Videos you record in analog mode on the goggles' SD card get their timing fixed in place."
  - [x] 6b-1 item 3: `gui/analog_channel_builtin.json` (+ `.json.sig`, 64 bytes) = the published channel serial 1
    byte for byte (sha256 9e60b8e2..., raw = jsDelivr), spec `datas` ships both into `gui/`. The code reads only the
    json (texts and the serial floor, signer None); the test checks the .sig with our verifier: `mainpc-2026-12`.
    Tests on it: every real field is one `_version_entry` reads, no `needs_channel`, six `limits` lines, v0.5.1 on
    38460 runnable with cards temporary+permanent, 1400 lists v0.4.2 + v0.3.1 with no Start, offline = builtin texts
    only. For the lead: `shramko_goggles_link.__version__` is still '1.7.0' and the channel asks `min_ggl_version`
    1.7.1, so nothing is startable until the release bump (tested).
  - [x] 6b-1 item 4: the `--channel` path is gone: no `channel_arg`/`BANDS` (analog.py), no `_CHANNEL`/`channel=`
    (runner), `AnalogApi.start(version, consent)`; a version with `needs_channel: true` gets `why_not` `needs_channel`
    (start_problems), so it is never startable. Tests: argv of every CLI call has no `--channel`/`--band`, the old
    keyword raises TypeError, source grep of the three modules. For 6b-2: DROP the 6a texts `analog.channel.label`,
    `.band`, `.channel`, `.note` and `analog.code.channel` (no picker).
  - [x] 6b-1 item 5 (CLI changes 1-7 of the 13.12 release): runner `_SERIAL` = the CLI's SERIAL_RE (no leading '-'),
    `serial_ok()`; a read serial outside it = check `why: serial`, zero CLI runs; `judge`: exit 64 = refused (restore
    verbs: not_restored), code `usage`; `panel_code()`: CLI `busy` -> `cli_busy`, `refused` naming DJI Assistant ->
    `dji_assistant`, `tampered`/`usage`/other `refused` as is (also the status before a verb and the check's
    `status_why`); runner RunError -> `arguments`, Busy -> `run_live` (were uncaught); snapshot `last` =
    `run_facts()` {verb, outcome, code, rc, text (the CLI's sentence, plain, <= 600), state, tinkerglass_usb,
    stock_now, needs_power_cycle, left}; the install disarm sentence passes through as `last.text`. Test: a real
    fake-host run of status/install/remove leaves the unpacked folder file-for-file unchanged.
    For 6b-2 (key: English): `analog.code.usage`: "This analog version did not accept the request from Goggles Link
    and did nothing. Nothing was changed on the goggles. Please send a report."; `analog.code.tampered`: "The analog
    files on this PC were changed after the download, so the analog program did nothing. Nothing was changed on the
    goggles. Press Check my goggles: the files are unpacked again before the next step."; `analog.code.cli_busy`:
    "Another analog program is using the goggles (another window, or one started by hand). Nothing was changed. Wait
    until it finishes, then press Check my goggles."; `analog.code.refused`: "The analog program stopped before
    changing anything. It said: {text}"; `analog.code.arguments`: "Goggles Link could not prepare this step (the
    goggles report an unusual serial number or firmware). Nothing was changed. Please send a report.";
    `analog.code.serial` (check): the same sentence; `analog.last.said`: "The analog program said: {text}";
    `analog.last.state`: "The goggles now: {state}."; `analog.last.usb`: "Analog USB mode now: {now}; at the next
    power-on: {at_power_on}."; `analog.last.stock_now`: "The goggles are stock DJI right now."; `analog.last.left`:
    "Left on the goggles: {left}". (`analog.code.dji_assistant` exists from 6a.)
    For the analog lead (via the lead): v0.5.1 puts `left` only inside a status result, never at the top of a
    `failed` answer (analog_cli.py ~441-451 fills state + the three power fields); the DJI Assistant refusal has no
    code of its own (`refused`; the panel matches "DJI Assistant" in its text): a `dji_assistant` code in v0.5.2?
  - [x] 6b-1 item 6: the zip sha in this file is 570d9d16... (1731189 bytes); no 206c6383/f6c8ca79/55e45d26/1728615
    left in the repo (grep). 6b-1 DONE (42948b0 7d88c56 83860e1 4350e77 9b0b0d4 + this commit): tests/test_analog_release.py
    35 pass; NEG OK vs f87cb7b on the 9 changed source files (28 failed, 4 errors, 3 passed); every test file that
    greps a changed name passes (688 + 269 tests) except test_gui_i18n test_b_every_python_message (by design, the two
    py.stream keys come with 6b-2's en.json + shell.html sync). Not verified: the built exe (no build in a worker),
    the real CLI v0.5.1 under the hidden mode, pywebview exposure of `Desktop.analog` in a real window.
  - [x] 6b-2 part 1 (panel, en.json, doors): `shell.html` drawer `#analog` rebuilt per A1-A4 (chip, title, what, "Your
    goggles" box with the A2 row `#ana-row`, A3 line `#ana-state`, Details of `last`, action buttons `[data-act]`, the
    two cards with consent boxes and folds, Using it, Other versions, did-you-see buttons, disclaimer, A4 help with
    Copy the helper prompt, More on GitHub `#ana-more` = the one `[data-ext]`); script renders the snapshot with
    textContent only, `ggl.analogRender` exposed for the DOM test; `gui/analog.py` snapshot + `news` (version,
    headline, status_text, six `limits`, notes_url, date) + `read`, `_card` texts, `more()` (notes_url under the repo,
    else the repo; `opener=`); `gui/community.py` ANALOG_DOORS/ANALOG_MEDIA and the `analog`/`analog_media` fields gone
    (LINKS keeps `analog_repo/issues/join` for the Mac app's ProjectLink.swift); en.json +171 `analog.*` keys (incl.
    the 6a/6b-1 texts and `py.stream.analog_*`), 30 `shell.analog_*` keys removed from all 8 files (the 3 nav-button
    keys stay), inline table synced. tests/test_analog_panel.py 9 pass (incl. the Edge DOM test over all 33 A2 rows:
    one primary = the row's, one link out, row text, cards, six limits); test_gui_i18n + ui_rules a/b/c 93 pass; NEG OK
    vs fc2d122 (shell.html, en.json, analog.py, community.py swapped; collection error).
  - [ ] 6b-2 LEFT for the next worker: (1) old-door tests to rewrite for the new panel (11 fail now, by design):
    test_gui_u166_analog.py (drawer content, languages, honesty, doors, Edge doors run: the fake
    u166_analog_fake_api.js presses `[data-door]`), test_gui_168_building.py (media/doors tests, the en keys test,
    u168_building_fake_api.js presses `#analog [data-media]` and reads `#analog-msg`), test_gui_u167_recv_tab.py:92
    (`r['analog']`), test_gui_169_phone_item.py:75 (`'shell.analog_title' in table` -> `analog.title`). (2) The 7
    locales: translate the 171 new `analog.*` + `py.stream.analog_*` keys (en.json order; same `{placeholders}`;
    `analog.help_prompt` may stay English). (3) Not in part 1: A4 item 2 (channel `questions`), the `{path}` of the PC
    copy in the Keep text and the not-restored row (the snapshot has no backup path), channel `changes` per mode, the
    "New: {version}" badge on the nav button, `analog.closing` text at window close. (4) `analog` is still not in
    `jsapi.NAMESPACES` (pywebview exposes every public AnalogApi method): a page facade is the review's call.
- [ ] 7a. Code review of 6b (f87cb7b..8af84e1): HOLD. 45 test files that grep a changed name: 12 failed, 1019 passed;
  11 = the old-door tests named above, 1 NOT named: test_bridge_bundle.py::test_spec_wires_the_bundle_into_the_build
  (83860e1 split the spec's `'licenses')] + BRIDGE_DATAS,` line; fix: `+ BRIDGE_DATAS + ANALOG_DATAS`). Also: 7 locales
  0 of 171 keys; `analog` not in NAMESPACES (review's call: a page facade without closing/pc_screen_gate/facts/status,
  test_gui_contract updated); Stop shown live in `stopping`; raw codes no_package/nothing_runs and raw verb names in
  the step line; Keep `{path}` and the 3 A1/A4 items of LEFT (3).
- [ ] 7. Goggles-safety adversary `REVIEW: PASS`
- [ ] 7b. Goggles-safety adversary over b5b3a90..9934189: HOLD. tests/test_analog_adversary_7b.py: 8 fail on HEAD by
  design (the findings), 1 passes. (1) BLOCKER: after Keep (install + usb-off, the button "Let the PC screen work")
  pc_screen_gate() is None, and the PC screen path has no Permanent check (the guard sees nothing with usb-off); the
  coexist design section 1 (kill of tgd's UI, two UIs, tgd's UI counted as stock) is not built: gate the PC screen on
  a known Permanent install (rule B) or empty PERMANENT_KEYS until it is. (2) A failed `try` clears `try_up`: the PC
  screen may start over a Temporary the CLI read back as up. (3) After Try/Keep/Remove the row comes from the stale
  check: after Try "Analog is not on these goggles now", no Stop, Try and Keep offered; after Keep Try/Keep offered;
  after Remove "Installed: ANALOG ..." with Remove and the boot switch; `running`/`removed` show "This step did not
  finish (done)". (4) After a DJI firmware update `_maintenance` looks for the installing package by the NEW key:
  no status, row fw_unknown, Permanent never shown, no Remove (firmware_changed unreachable). (5) minor: an install
  refused with exit 3 keeps `unfinished`; the CLI's lock is a folder, the panel reads it as a file (a dead CLI's lock
  holds the panel forever); the view between check and press is not refreshed (a withdrawal or the 24 h limit after
  the check is not seen). Keep gate (b) confirmed by reading tinkerglass f5042f0 (tgc.c:89-103 temp/fsync/rename/
  fsync dir; boot.c:256-318 block then tag, both atomic, refused when DJI's own command is pending, read back;
  install.c:559-567 arm only after tgd_session_healthy).
- [ ] 7c. Fix stage after 7a/7b (base f87cb7b, from f5d76f0):
  - [x] step 1 (safety and rows): `pc_screen_gate()` 'keep' from a persisted `keep` fact (set at the install spawn
    and by any read of an installed/firmware_changed state; cleared only by a restored remove or a check whose package
    status read not_installed, the same read-back a restored remove needs); stream.py `ANALOG_KEEP_TEXT`
    (`py.stream.analog_keep`); a failed try clears `try_up` only when refused/needs_risk or the read-back says
    stock_now true or not_installed; `_absorb()` = each verb's final (state, USB at power-on, power cycle, installed
    version) becomes the read, so the row follows the verb (not on refusals and not_restored; not_restored now comes
    before running unless the try process runs); `_maintenance` falls back to the newest installed record of the same
    device (status and way-out verbs only); a refused/needs_risk install clears `unfinished` and `keep`; `lock_owner`
    reads the CLI's lock FOLDER by its `owner` pid; `_fresh_offer()` re-reads the channel before try/install
    (withdrawn/changed zip/24 h limit -> `offer_changed`); `_news` None for a known firmware without a main entry;
    spec `ANALOG_DATAS` before the list (licenses line unchanged); shell.html: states running/removed listed, step
    names `analog.step.*` under the flow's key, Stop disabled in `stopping`; en.json +13 keys, usb_off/guard/installed/
    usb_guard texts no longer promise the PC screen. Tests: 7b's 9 pass; 3 old asserts (gate None after Keep) now
    'keep'; 395 pass over the analog/panel/i18n/ui_rules set; NEG OK vs f5d76f0 (9 failed: 8 of 7b + bridge spec).
  - [x] step 2 (7a major, page facade): `jsapi.AnalogApi` contract (open, check, start, install, update, cancel,
    stop, remove, boot, usb_off, clean_up, retry_restore, more, report_context, snapshot) in `NAMESPACES['analog']`;
    `gui/analog.py AnalogPage(api)` delegates only those; `Desktop` makes the inner panel active and exposes the page.
    test_gui_contract PLANNED + `analog`; test_analog_release: the exposure walk sees exactly the contract, never
    closing/pc_screen_gate/facts/status. 245 pass over the 11 files that grep NAMESPACES/public_methods/Desktop( +
    adversary/wiring/7b; NEG OK vs 422a195 (5 failed). Not verified: pywebview's own walk in a real window.
  - [x] step 3 part 1: test_gui_u167_recv_tab (doors: `analog`/`analog_media` absent from build_with_us) and
    test_gui_169_phone_item (language files by `shell.analog_aria`, in all 8) fixed: 17 pass.
  - [ ] LEFT for the next worker (stopped at the reply budget; all above committed):
    (1) BLOCKER, 9 old-door tests still red by design: test_gui_u166_analog.py (drawer content, languages, English
    promises, doors, Edge run) and test_gui_168_building.py (drawer video/page, links exact, languages with analog
    keys, Edge run) + fakes tests/u166_analog_fake_api.js, tests/u168_building_fake_api.js: rewrite for the A1-A4
    panel (no `[data-door]`, `[data-media]`, `#analog-msg`, `r.analog_media`; `analog.title` for `shell.analog_title`;
    the one link out is `#ana-more` -> `api.analog.more()`; the fake needs `api.analog` answering a snapshot). Keep
    the dialog/drawer/focus/Escape/backdrop checks.
    (2) BLOCKER i18n: fr hu pl ru tr uk zh-Hans have 0 of the 184 `analog.*` + `py.stream.analog_*` keys of en.json
    (171 of 6b-2 + 13 of 7c step 1); translate in en.json order, same `{placeholders}`, `analog.help_prompt` may stay
    English; then a parity test over the 8 files (key set and placeholders equal).
    (3) Minors for the lead (spec items not built, or deferred by a lead note): the `{path}` of the PC copy in the
    Keep card and the not-restored row, the "New: {version}" nav badge, channel `questions` (A4 item 2), `changes`
    per mode, `analog.closing` text at window close.
    Decision to confirm (lead/adversary): the `keep` fact is also cleared by a check whose package status read
    `not_installed` (the read-back a restored remove itself needs), not only by a restored remove; without it a
    remove made by hand would block the PC screen forever. `analog.pc_screen_gate()` without a window panel
    (ACTIVE None: the panel failed to load) still reads only the journal, not panel-state.json's `keep`.
- [ ] 7d. Review round 2 of 7c (f5d76f0..c0bbba5): HOLD. Fixed and checked: spec datas line (test_bridge_bundle
  passes), Keep gate, failed Try, rows after each verb, maintenance fallback, page facade (pywebview's walk skips
  `_` names); NEG OK vs f5d76f0 (13 failed). 94 test files that grep a changed name: 9 failed (the u166/168 old-door
  tests), 1761 passed, 12 skipped. Still open: (1) BLOCKER the 9 old-door tests, (2) BLOCKER 7 locales 0 of 184 keys,
  (3) MAJOR the `keep` fact is one PC-wide flag: a check of OTHER goggles that reads not_installed clears it, and the
  Keep goggles then get the PC screen (probe confirmed); key it by serial, clear only on the same serial's read.
- [x] 6c-1. Lead decisions after wave 2b, points 1-3 (base 595db4e; point 1 94f11f2, point 2 7a70dea, point 3 the
  commit after 7a70dea; locales are 6c-2):
  - [x] point 1, Keep fact per goggles: panel-state.json `keep_goggles` = sorted sha256 of the USB serial (never the
    serial); set by an install spawn and any read of an installed/firmware_changed state, cleared for those goggles
    only by a restored remove (serial = the run's `expect_device`), a refused install, or their own check that read
    not_installed. `keep_gate(saved, serial)`: serial None + any fact, the pre-6c-1 `keep: true` flag, or unreadable
    facts = 'keep'. `pc_screen_gate(serial=None)` with no window panel reads `default_base()/panel-state.json` too
    (missing file = no facts). gui/stream.py unchanged: its Start passes no serial, so any Keep fact refuses.
    tests/test_analog_keep_per_goggles.py 6 pass (two-goggles probe, same-goggles clear, restart, no-panel gate via
    stream._analog_gate, old flag/broken facts, restored remove of A keeps B); NEG OK vs 595db4e (6 failed: probe,
    restart, no-panel by assertion `None == 'keep'`). stage_check: 11 files, 234 passed, STAGE OK.
  - [x] point 2, `/data/local/shramko-analog` in `WRITES_ALLOWED_DIRS` (gui/analog_channel.py); panel line
    `analog.writes.backup` (en.json only, other locales 6c-2; sync_shell_i18n run), shown in the writes list when a
    write is that folder or under it (shell.html). Tests: test_analog_package.py `test_builtin_lists_are_the_spec_lists`
    exact tuple extended by the new folder (same exact-equality assert, not weaker), new
    `test_analog_backup_folder_is_allowed_and_only_that_folder` (`/data/local/shramko-analog-x`, `...analogx`,
    `/data/local` refused); test_analog_panel.py new `test_the_backup_folder_gets_its_own_line_in_the_writes_list`.
    NEG OK vs 94f11f2 (3 failed by assertion). stage_check: 12 files, 293 passed; FLAGGED only "outside the lane:
    tests/test_analog_package.py": the lane's own stage-3 test file, missing from "Files this lane owns". Request to
    the lead: list `tests/test_analog_package.py`, `tests/test_analog_read.py`, `tests/test_analog_wiring.py` there.
  - [x] point 3, the 9 red old-door tests rewritten to assert the doors are gone (no test deleted: each still had
    checks that stand, dialog/drawer/focus/Escape/backdrop, the Build list, languages). test_gui_u166_analog.py:
    drawer = dialog from the right with no `data-door`/`data-media`, the one `data-ext` button is `#ana-more`, JS has
    `anaCall('more')` and no `#analog [data-door]`/`dataset.media`/`r.analog_media`; every language (and the inline
    table) has exactly shell.analog_aria/button/new; `shell.analog_links_failed` gone and the honesty regex still runs
    over the panel's 70 keys; build_with_us has no `analog`/`analog_media`, `ANALOG_DOORS`/`ANALOG_MEDIA` absent, the
    drawer-only links (CONTRIBUTING, ROADMAP) and the old foreign list refused, before and after the board. Edge run:
    fake `api.analog` (open/snapshot/more, records args); focus trap checked on the shell's own focusable list; More
    on GitHub calls `more()` once with no address and nothing reaches community.open. test_gui_168_building.py: drawer
    has no media/door buttons, `#ana-more` is its link out; links test opens PLAIN + the phone page with its UTM rule
    (4 opened), video and page now refused; languages: all 8 files have the building keys and none of
    shell.analog_video/page/title (inline too); Edge run: the item opens the drawer, `api.analog.open` answered, 0
    media/door buttons, nothing opened. Fakes tests/u166_analog_fake_api.js, tests/u168_building_fake_api.js rewritten.
    The 32 removed asserts stage_check lists (168:101-134,179,249; u166:94-152,214-215) pinned the removed doors,
    media, drawer texts and their keys; each is replaced by the "gone" assert above for the same item (u166:215 kept
    as msg/helpMsg/windowStayed). Check: 17 pass (u166, 168, 169 which imports 168's helpers), Edge present, no skip;
    control: neg_control --ref b5b3a90 (1.7.0 community.py, shell.html, en.json): NEG OK, 9 failed 5 passed. ruff
    clean. stage_check: 12 files, 293 passed; FLAGGED for the 32 removed asserts (explained here) and 3 files outside
    the lane: the two fakes (Request to the lead: list them with the two test files) and test_analog_package.py.
- [x] 6c-2. 7 locales (base 595db4e, after 20fe66e): every missing en.json key (185: analog.* + py.stream.analog_*)
  translated, py.home.e3t* proofread; each file written by a load-merge-dump script (en.json key order, indent 1,
  ensure_ascii False), so the old keys that were out of en order moved (no text change besides e3t).
  - [x] fr, pl, uk (uk e3t: informal imperative like the rest of uk, «Старт» quoted). stage_check: 22 files, 547
    passed, exit 0; FLAGGED: the 3 locale files are outside the lane list (Request to the lead: list
    `gui/ui/i18n/*.json` for this lane) plus the 6c-1 items above. test_gui_i18n + test_e3t_window: 52 passed.
  - [x] ru, hu (ru e3t: informal imperative, «Старт» quoted; hu e3t_nodriver: informal kapcsold/csatlakoztasd like
    the rest of hu, "semmit nem küldtünk neki"). stage_check: 23 files, 554 passed, exit 0; FLAGGED only for the
    locale files outside the lane list and the 6c-1 items. test_gui_i18n + test_e3t_window: 52 passed.
  - [x] tr, zh-Hans + new tests/test_i18n_all_keys.py (every en.json key in all 8 files, non-empty, same
    placeholders via gui.i18n.PLACEHOLDER; the folder holds exactly the 8 files; analog.* and py.stream.analog_*
    longer than 20 chars are not English copied in, `analog.fw` exempt; a self-check that a missing key and a lost
    placeholder fail). tr e3t: "Başlat önce gözlüğe modelini sorar", "gözlüğe hiçbir şey gönderilmedi"; zh e3t:
    点击“开始”后, 没有向眼镜发送任何内容. fr, pl e3t read and kept. Terms: button names in each text are the same
    locale's analog.btn.* values; Try/Keep named per locale (Essayer/Garder, Na próbę/Na stałe, Спробувати/Залишити,
    Попробовать/Оставить, Kipróbálás/Megtartás, Deneme/Kalıcı, 试用/保留); `analog.help_prompt` translated too; the
    'no coding' label, repo name, CONTRIBUTING.md, DCO, pull request kept. Checks: test_i18n_all_keys + test_gui_i18n
    + test_e3t_window 69 passed; NEG OK vs 20fe66e (7 locale files swapped: 7 failed by assertion, 10 passed); ruff
    clean. Last stage_check (`--trailer` given): 25 files, 588 passed, pytest exit 0, STAGE FLAGGED for: 7 locale
    files outside the lane list (Request to the lead: list `gui/ui/i18n/*.json` and `tests/test_i18n_all_keys.py`
    for this lane), and the 6c-1 items already explained above (test_analog_package.py, two .js fakes, 32 removed
    old-door asserts). No trailer finding. Not verified: how the longer texts fit the panel width (no window run;
    zh and hu are the longest), and a native speaker's read of the 7 locales (lead decides).
- [ ] 7e. Review round 3 of 595db4e..fcbbff3: HOLD on one MAJOR. Good: allowlist boundary (`_under` = root or
  root + '/', `..` refused; shell note regex anchored), old analog doors gone from gui/ (data-door left only in other
  panels; community.py keeps analog_* for the Mac app), 7 locales: 187 keys each, 0 missing/empty, placeholders, tags,
  numbers and product names kept (script), button names reused in texts; ru, uk, pl read in full: correct, no finding.
  stage_check --run: 25 files, 588 passed, pytest exit 0, FLAGGED only for the items explained in 6c-1/6c-2.
  MAJOR: the Keep key is sha256 of the adb serial, but orchestrator/deploy_goggles3.py:276-279 (train-1-fix D9)
  records that the serial does not tell goggles apart (Goggles 3 and Integra report the same one). If two Goggles 3
  share it, a Check of goggles B reading not_installed (gui/analog.py:703) clears A's fact and A gets the PC screen:
  the 7d MAJOR is back in the case it targets. Not verified (no goggles). Fix, lead decides: G8 reads the serial of
  two Goggles 3 (masked); until shown unique, only a restored Remove clears a Keep fact, or key by a unit-unique id.
  MINOR: with a Keep fact on A, Start on B (stream passes no serial) shows py.stream.analog_keep "installed on these
  goggles ... press Remove", untrue for B, and B has no Remove: say "on goggles used with this PC" or pass the serial.
- [ ] 7f. Goggles-safety adversary over b5b3a90..b4bb8bb (focus 595db4e.., the Keep gate): HOLD. Invariant: the 1.7.0
  PC screen never starts while something of analog runs or is left on the goggles now. New
  tests/test_analog_adversary_7f.py, 2 fail on b4bb8bb by design (assertion `None is not None`, not import):
  (1) BLOCKER gui/analog.py `_finished` (remove restored -> `_keep(ran_on, False)`) and `_note_keep(clear=True)` in
  check: analog_runner.judge calls remove/end "restored" with stock_now false + needs_power_cycle true (the contract's
  "a removed version still in memory"), the Keep fact and try_up are cleared at once, pc_screen_gate() is None while
  tgd's UI still runs (coexist section 1); analog.row.removed itself says ANALOG stays until power-off. Fix: clear Keep
  and try_up only on a read of the same goggles with stock_now true; until then a 'power_cycle' gate.
  (2) MAJOR shramko_goggles_link.py main(): the console `--cli` PC screen has no Keep gate (only gui/stream.py
  run_session asks pc_screen_gate); coexist B5 not built. Fix: refuse before reach_service_mode when
  gui.analog.pc_screen_gate() is not None (it reads panel-state.json with no window). Not tested here (budget).
  (3) MAJOR still open from 7e: Keep key = shared adb serial. (4) MINOR: analog.row.installed "press Remove here to
  use the PC screen again" (all 8 locales) omits the power cycle. ru/pl of Keep, Remove, removed, power-cycle,
  not_restored read: faithful to en, no false claim beyond (4). Keep gate (b) stays as 7b confirmed. Not re-checked
  this round: allowlist (7e), refusal codes, two-at-once (7b/7d). stage_check --base 595db4e --run: 26 files,
  2 failed (the 7f tests), 588 passed, STAGE FLAGGED (7f tests by design; outside-lane items as in 6c-1/6c-2).
- [x] 7g. Fix of 7e/7f (base 595db4e, on 12bbaeb; this commit). (1) BLOCKER fixed, gui/analog.py: a restored
  remove/end clears try_up only when its read-back says stock_now true; else those goggles get a persisted power-cycle
  fact (panel-state.json `power_cycle_goggles`, sha256 keys like Keep; a remove moves Keep to it). A Try spawn sets it
  too. It ends only on a read of the same key with stock_now true (Check's status or a verb read-back). Check clears
  try_up only on stock_now true (was: any state but temporary); a failed try only on refused/needs_risk/stock_now (the
  `state == not_installed` disjunct dropped). `keep_gate` gives 'power_cycle' (any fact with serial None, own key,
  unreadable list). gui/stream.py: ANALOG_POWER_CYCLE_TEXT, key py.stream.analog_power_cycle (8 locales),
  ANALOG_GATE_TEXTS. v0.5.1 emits stock_now on status (package analog_cli.py power_fields: not_installed, no tinkerglass
  USB, no tgd session). (2) MAJOR fixed: shramko_goggles_link.py `analog_gate()`; main() raises Fatal (English text per
  reason + "Nothing was sent to the goggles.") before `import deploy_goggles3`, so before reach_service_mode, dead-man
  and deploy; --scan-report and --uninstall are not gated (lead decides). The window's main() asks it too (after
  stream's own check). (3) MAJOR shared serial: a Check never clears a Keep fact; only a restored Remove that ran on
  those goggles (expect_device) does. This drops "or by a Check of the same goggles whose package status reads
  not_installed" from lead decision 1: lead confirms. Changed assert (file new in 6c-1): test_analog_keep_per_goggles.py
  `pc_screen_gate(A) is None` after A's not_installed check is now `== 'keep'` (test renamed
  `test_a_check_never_clears_a_keep_fact_only_a_restored_remove_does`); the clear by a Remove stays asserted in
  `test_a_restored_remove_clears_only_the_goggles_it_ran_on`. State with no way out, lead decides: a Keep fact whose
  goggles were removed outside the panel, or are gone, refuses the PC screen to every goggles under that key; ways
  out: a unit-unique id, or a "forget" action with a warning. G8 line added. (4) MINORS fixed: py.stream.analog_keep
  says "on goggles used with this PC" plus the way out (connect, Remove, off and on); analog.row.installed names the
  power cycle; 8 locales by a load-merge-dump script (3 lines each), sync_shell_i18n run. Tests:
  test_analog_keep_per_goggles.py +4 (check never clears; one serial for two goggles; power-cycle fact survives a
  restart and gives stream's text; `--cli` through real_launcher: Fatal, 0 service_mode, 0 deploy, no dead-man) and
  the 7f tests as the adversary wrote them: 11 pass. NEG OK vs 12bbaeb (analog.py, stream.py, launcher): 6 failed (4
  new + 2 7f, by assertion), 5 passed. ruff clean. stage_check --run: 53 files, 954 passed, 11 skipped, pytest exit
  0, STAGE FLAGGED only for outside-lane files (gui/stream.py: gate text, as lead item 1 allows; 7 locales,
  test_analog_package.py, two .js fakes: as 6c-1/6c-2) and the 32 old-door asserts explained in 6c-1. stage_check does not print skip reasons (it sets no SHRAMKO_GOGGLES_BRIDGE): a second run of the
  52 test files its list names, with SHRAMKO_GOGGLES_BRIDGE set and -rs: 916 passed, 0 skipped. Not matched: which
  files gave stage_check's other 38 passes and 11 skips (its full list is not printed).
  Not verified (no goggles): the power-cycle and Keep gates live (G8 line above); the 7 new locale texts by a native
  speaker (lead decides).
- [x] 7h. Re-review of 7g (595db4e..44b4b89; this commit): HOLD. Fixed and proven: Check never clears Keep, restored
  remove/end without stock_now keeps a power-cycle fact, `--cli` refuses before service mode (a probe that uses only names
  present at 12bbaeb: old main() reached deadman_install and service_mode, new main() raises Fatal). MAJOR
  gui/analog.py `_finished` try branch (`out in ('refused','needs_risk')` -> `_power_cycle(ran_on, False)`): a refused
  Try clears a power-cycle fact it did not set. Probe: Keep on A, remove read-back not_installed stock_now false, Check,
  Try whose CLI exits 3 -> pc_screen_gate(A) and pc_screen_gate() are None while tgd is still in memory (the 7f harm);
  fix: on refused/needs_risk restore try_up and the key's fact to their values before the spawn, test as probed. MAJOR,
  lead decides (G8 serial line): the power-cycle fact is cleared by any Check under the same key with stock_now true,
  so with a shared serial a Check of goggles 2 frees goggles 1 (probe confirms); the goggles_key docstring says the
  opposite. MINOR gui/analog.py keep_gate: the no-panel path (console, restart) never reads try_up. MINOR tests: of the
  6 NEG failures 3 are KeyError 'stock_now' (lines 78, 88) or AttributeError POWER_CYCLE_FACTS (126), not assertions
  as 7g says; the behaviour is proven by the probe above. stage_check --run: 954 passed, 11 skipped, exit 0, STAGE
  FLAGGED (11 outside-lane files, 32 old-door asserts, as explained in 6c-1/7g); the same 53 files with
  SHRAMKO_GOGGLES_BRIDGE at the pin f153064: 964 passed, 1 skipped (os.kill on Windows). Not live-verified (no goggles).
- [ ] 7i. Lead decisions 14.12 (D1-D6, section above). Done: step 0, merge of origin/train-171 (24f5e55) with
  --no-ff --signoff: conflicts fr.json (both sides' new keys kept), test_gui_169_phone_item.py (the lane's key
  `shell.analog_aria` with train's `<=` rule), test_gui_u166_analog.py (train's `>= 8` rule with the lane's `keep`
  list); de.json and pt-BR.json lost the 30 `shell.analog_*` keys en.json no longer has; sync_shell_i18n run.
  Decisions written above; D5 written under "Files this lane owns"; D6 note written. D4: tests/test_i18n_all_keys.py
  (maintained 8 need every key; community files: no unknown key, no empty value, same placeholders; no "exactly 8").
  Merge commit 50bd586; D4 + decisions + fixture in the next commit. Checks: test_i18n_all_keys + test_gui_i18n +
  test_gui_169_phone_item + test_gui_u166_analog 71 passed (SHRAMKO_GOGGLES_BRIDGE set, -rs, 0 skipped); NEG OK vs
  origin/train-171 (de.json, pt-BR.json swapped: 2 community tests failed by assertion, 2 passed). The removed assert
  "folder holds exactly the 8 files" is replaced by "the 8 maintained are present and every other file is a known
  community file" (lead decision D4 drops the exact count). stage_check --base origin/train-171: "changed names
  386 ... test files that name them: 384" (the whole lane diff, mac-app included); the --run of the merge state was
  still running after 33 min (web360 Chrome tests) and was stopped by this worker: NO full gate result for 50bd586
  or this commit. List-only run: STAGE FLAGGED for 5 files outside the lane (gui/analog_channel_builtin.json(.sig):
  6b-1 item 3; tests/test_gui_169_phone_item.py: merge conflict, the lane's key kept with train's rule;
  tests/test_gui_adversary.py, tests/test_gui_u167_recv_tab.py: earlier stages) and 48 removed assert lines (32
  old-door asserts in 168/u166 as in 6c-1, 13 test_analog_wiring.py + 1 test_analog_package.py + 1
  test_analog_read.py from earlier stages; none removed in 7i except the u166/169 merge lines named above); 1
  Co-Authored-By kind. Next worker: gate with --base 50bd586 (this stage's own diff), the lead runs the full suite.
  Fixture copied for D1: `tests/fixtures/analog/channel_serial2.json` + `.sig` = the bytes of the serial-2 cdn files
  (sha256 of the json starts fa521d00). LEFT for the next worker (exact entry points):
  - D1: gui/analog_channel.py:87-89 (comment + WRITES_ALLOWED_DIRS), gui/ui/shell.html:917 (regex
    `/^\/data\/local\/shramko-analog(\/|$)/` -> `/data/shramko-analog`), tests/test_analog_package.py:107-132 (spec
    list, boundary lists: add /data/shramko-analog-x, /data/shramko-analogx, /data, /data/local/shramko-analog as
    refused), tests/test_analog_panel.py:100-111 (the panel regex), analog.writes.backup in 8 locales (name
    /data/shramko-analog). New test on the fixture: check_bytes accepts (signer mainpc-2026-12, serial 2),
    start_problems([], adb '37.0.3-16887417') for 1600 v0.5.2-alpha and v0.5.1-alpha, 'protocol' for both 1400 entries.
    The v0.5.2 entry writes also `/data/local/tmp/natartos_watchdog.state` (inside /data/local/tmp, allowed). Built-in
    copy: the lane keeps gui/analog_channel_builtin.json(.sig) = serial 1; tests/test_analog_release.py:165-236 pin it
    (sha 9e60b8e2, serial 1, v0.5.1 main, stored_serial()==1). Plan: move the serial-1 bytes to a fixture and point
    those tests at it unchanged, then copy the serial-2 bytes over the built-in and assert serial 2 / v0.5.2 there
    (test_analog_release.py is a lane-made test; not in D5's list: Request to the lead if stage_check flags it).
  - D3: since 7g analog.row.installed already ends "press Remove here, then switch the goggles off and on" in all 8
    (fr "puis éteignez et rallumez les lunettes", hu "aztán kapcsold ki és be a szemüveget", pl "potem wyłącz i włącz
    gogle", ru "потом выключи и включи очки", tr "sonra gözlüğü kapatıp açın", uk "потім вимкни й увімкни окуляри",
    zh "然后将眼镜关机再开机"). Left: a pin test per locale (phrase after the locale's analog.btn.remove value), NEG vs
    12bbaeb with the 8 locale files; reword to "must" only if the lead wants more than this.
  - D2 (largest): gui/analog.py goggles_key:59 (docstring), keep_gate:74 (no-panel path must read try_up),
    pc_screen_gate:177 and method :1278, identity():321 (adb serial, shared), usb_census:269 (bus_name per DJI device,
    the place the panel chooses the goggles), _note_keep:1026, _power_cycle:1035, _keep:1050, _finished:1154 (refused
    / needs_risk Try: restore try_up and the key's facts to the pre-spawn values; spawn sets them at :1003-1008);
    gui/stream.py run_session:750 -> `_analog_gate()`:84 (pass the bus key from the session's --goggles /
    GOGGLES_ENV:283); shramko_goggles_link.py analog_gate():2560 (console: key from --goggles, else unknown).
    Tests to update: tests/test_analog_keep_per_goggles.py, tests/test_analog_adversary_7f.py (keys by serial today).
- [ ] 7j. Review + goggles-safety adversary of 2501b37..48627b7 (lane's own commit 48627b7 only; merge excluded): HOLD. 48627b7 is texts, D4 test, fixture (bytes = serial-2 cdn files, sha fa521d00/88e0a094): D4, D5, D6 met; D1, D2, D3-pin NOT done (gui/analog.py, gui/analog_channel.py, gui/stream.py, shramko_goggles_link.py equal 2501b37). tests/test_analog_adversary_7j.py: 7 strict xfails (AssertionError only), `--runxfail` on 48627b7: 7 failed at the finding line (D1 x2; D2: refused Try clears the remove's power-cycle fact, refused Install on B and restored Remove on B clear A's Keep, a Check of B ends A's Try, no-panel gate ignores try_up); NEG: neg_control says nothing to control (the source equals 2501b37). Fix removes each marker; D2 also flips test_analog_adversary_7f.py:34 (a Check clears).
- [x] 7k. Fix of 7j (base f938a7f): D1 and D2 built, the 7 strict-xfail markers of test_analog_adversary_7j.py removed
  (7 pass). D2, gui/analog.py: `bus_key(bus_name)` = `goggles_key(<SN>)` of `Goggles3-<SN>`/`e3t-<SN>` (else None =
  unknown key, every fact blocks); `_look_usb` keeps `_bus` (the one DJI device's bus name, the goggles the panel
  chose), `_read_goggles` stores `bus_key`; `_spawn_checked` re-reads the USB list and refuses `changed` when the key
  differs from the check's, or is unknown for try/install (a fact set there could never be cleared); facts are set and
  cleared by that key, never the adb serial. Before every spawn `_fact_snapshot` (try_up, the key's Keep and power-cycle
  membership); a refused/needs_risk Try or Install puts it back (`_restore_facts`; findings 2, 3). A Check never clears
  (finding 4; `_note_keep` only sets Keep); only a restored Remove/End whose read-back says stock_now under a known key
  clears try_up and that key's power-cycle and Keep facts; nothing keyed clears the PC-wide `keep` flag. `keep_gate(saved,
  bus)` reads try_up ('after_try') on the no-panel path (7h minor); `pc_screen_gate(bus)`; gui/stream.py run_session
  passes the session's `--goggles` value; launcher `analog_gate(bus)` from `--goggles` in argv, else unknown. Way out
  (a Check no longer opens the gate): `facts()['held']` and `choose_row` add `remove` to the ready, ready_older,
  older_not_startable and nothing_startable rows while this bus has a fact (a2_rows.json unchanged, `held` defaults
  False). Changed asserts under lead decision D2 (a Check never clears), each replaced by a stronger one:
  test_analog_adversary_7f.py:34-35 and test_analog_read.py:323 (the Check after the power cycle opened the gate) now
  assert the gate stays closed after that Check, the row offers Remove, and only the restored Remove opens it.
  test_analog_keep_per_goggles.py moved from adb serials to bus names (A/B share the adb serial): every assert kept;
  `r['serial'] == B` became `serial == trd.SERIAL and bus_key == bus_key(B) != bus_key(A)`; "A not in text" became
  "no unit serial and no adb serial in the file"; the console test adds `--goggles A` (refused) and
  `analog_gate(B) is None`; +1 test on `bus_key`. D1: `/data/shramko-analog` in place of `/data/local/shramko-analog`
  (gui/analog_channel.py, shell.html regex), boundary tests in test_analog_package.py (-x, x, /data, /data/, old
  folder refused); built-in copy = the serial-2 bytes (fa521d00, check_bytes: mainpc-2026-12, serial 2; new
  test_the_builtin_copy_is_the_signed_channel_serial_2); the serial-1 bytes moved to
  tests/fixtures/analog/channel_serial1.json(.sig), and test_analog_release's `real_channel` + floor test and
  test_analog_panel's `_builtin_view` point there with their asserts unchanged. NOT changed, request to the lead:
  `analog.writes.backup` keeps no path, because test_analog_panel.py:38-39 `BANNED` forbids `/data/` in panel texts; the
  writes list shows the declared path itself with this line under it (regex on `/data/shramko-analog`). If the text
  must spell the path, the lead relaxes BANNED. NEG OK vs f938a7f (7 source files incl. the built-in copy): 22 failed, 1
  passed. LEFT for the next worker: `py.stream.analog_after_try` / `analog_power_cycle` (8 locales, stream.py and
  launcher ANALOG_* texts) still end "press Check my goggles, then start again": under D2 they should say "press Check
  my goggles, then Remove (or Stop analog)"; D3 pin test. Not verified: live (G8 Keep/power-cycle lines); bus names of
  two real Goggles 3 (G8 serial line: are the unit serials in `Goggles3-<SN>` different); `e3t-<SN>` = the same SN as
  `Goggles3-<SN>` for one unit (device_profiles comment only, lead decides). Checks (SHRAMKO_GOGGLES_BRIDGE set, -rs):
  the 9 test files that name a changed gate name (pc_screen_gate, analog_gate, keep_gate, goggles_key, bus_key,
  choose_row, WRITES_ALLOWED, BUILTIN_COPY, a2_rows): 230 passed, 0 skipped. stage_check --base origin/train-171 --run:
  385 test files (the whole lane diff, as in 7i); still in its pytest phase after 20 min when this stage ended, NO
  result (its list phase printed only the removed-assert list of earlier stages). Commit 00d2617 = the fix.
- [x] 7l. (closed by 7l-2, the lead decisions 14.12 (2)) Re-review of the 7j findings on f938a7f..440fe12: HOLD. Fixed and checked in the code: the blocker (facts keyed
  by bus_key of Goggles3-/e3t-<SN>, `changed` on a key change, try/install refused on an unknown key), majors 2-3
  (_fact_snapshot/_restore_facts on refused or needs_risk Try/Install), major 4 (a Check only sets Keep; flips of
  test_analog_adversary_7f.py:34 and test_analog_read.py:323 confirmed, each replaced by a stronger assert), major 5
  (D1 allowlist + boundaries, built-in = serial-2 bytes, serial-1 fixture); every removed 7k assert has an equal or
  stronger one. Open: (1) BLOCKER tests/test_analog_keep_per_goggles.py:127 (new `sl.main(['--cli', '--goggles', A])`)
  leaves os.environ SHRAMKO_GOGGLES set (launcher :1981 writes it, nothing restores it): in one process
  test_device_profiles.py turns red (pick_device x2, two_goggles3_need_a_choice); `pytest test_analog_keep_per_goggles.py
  test_device_profiles.py`: 3 failed here, 25 passed on f938a7f; fix: `monkeypatch.setenv('SHRAMKO_GOGGLES', '')` at the
  test's start (records the undo), then the launcher may overwrite it. (2) MAJOR gui/analog.py `_keep(None, True)`
  (via `_note_keep` of a Check with an unknown key) sets the PC-wide `keep`, and since 7k nothing clears it (old `_keep`
  cleared it on any keyed clear); the guard layout REV_0540 has no bus name (trd.G3_TG), so Permanent without usb-off ->
  Check -> keep=True forever; also a restored Remove with stock_now true under an unknown key sets try_up
  (`stock` forced False -> `_power_cycle(None, True)`). Probe (scratch): G3_TG check on_at_power_on, restored Remove
  stock_now, power cycle to G3, Check, restored Remove on the known key -> pc_screen_gate(A) == 'keep' for good; the G8
  guard path line expects the PC screen after Remove. Lead decides the way out (e.g. a restored Remove/End with
  stock_now under an unknown key clears the PC-wide flags and sets none). (3) MAJOR texts py.stream.analog_after_try /
  analog_power_cycle (8 locales, stream.py:74-79, launcher :2556) still say "press Check my goggles, then start again",
  which since 7k never opens the gate. (4) minor: analog.writes.backup without the path (D1 vs BANNED
  test_analog_panel.py:38-39, lead decides); D3 pin test missing; ruff 3 errors in 3 test files, all present at f938a7f.
  stage_check --base origin/train-171 --run: 385 files, "5 failed, 6084 passed, 65 skipped in 2286.04s", STAGE FLAGGED
  (outside lane: the built-in .json/.sig per D1, 3 test_gui files of earlier stages; 48 removed asserts, 7k's checked).
  The 5: the 3 above + test_first_screen_models.py::test_first_screen_keys_never_name_goggles_3_alone[de|pt-BR], red on
  origin/train-171 too (train, not lane). Skips: 9 for missing ffmpeg (SHRAMKO_FFMPEG not set here; not verified), none
  for goggles-bridge/needs_upstream/moderngl in the 3 chunks that finished. Not live-verified (no goggles).
- [x] 7l-2. Lead decisions 14.12 (2), D7-D12 (base 440fe12; section "Lead decisions 14.12 (2)" copied word for word).
  Commits: D12 87b7057, D7 c9fee2c, D8 bf80bc2, D9 6d15e4b (+ 1e3d0b9 shell.html inline English), D10 b31078e, D11
  87f4a26; pushed to origin/lane/171-analog. Last stage_check (--base 440fe12 --run, after D11): 12 test files, "284
  passed in 60.44s", STAGE FLAGGED only for the 7 removed asserts explained under D7 and D11. Not verified: live (G8
  Keep/power-cycle lines; G8 guard path line: after Remove on the REV_0540 layout the PC screen now waits until a
  restored Remove/End with nothing in memory, not a Check, lead decides); the whole suite (lead, at the merge);
  SHRAMKO_FFMPEG skips not run here. Requests to the lead: ask the analog lead about natartos_watchdog.state (v0.5.2
  on 1600 not startable meanwhile); whole-folder /data/local/tmp/ declarations (D11 open); no End button (D9).
  - D12: tests/test_analog_keep_per_goggles.py console case sets SHRAMKO_GOGGLES through `monkeypatch.setenv(..., '')`
    before every `sl.main` (undone after the test; each run starts without the previous run's goggles). `pytest
    test_analog_keep_per_goggles.py test_device_profiles.py`: 3 failed, 23 passed before the edit; 26 passed after.
    ruff F401 x3 (test_analog_adversary_7b, test_analog_package, test_analog_panel) removed, F811 in test_analog_release
    (the `real` fixture parameter) marked noqa like test_analog_keep_per_goggles; `ruff check tests/test_analog*.py
    tests/test_i18n_all_keys.py`: All checks passed. test_analog_release's serial-1 pin already reads
    tests/fixtures/analog/channel_serial1.json since 7k (SERIAL1, :167), nothing to move. Owned files: D12 line added.
  - D7: gui/analog.py `_note_stock` (called by check() after `_note_keep`): a Check whose read of goggles with a known
    bus key says state not_installed, stock_now true and needs_power_cycle false (new read field `nothing_in_memory`;
    a missing field counts as in memory) clears that key's Keep and power-cycle facts and try_up when `try_on` (new
    panel-state field, the key a Try ran on; snapshot/restore and the stock Remove/End carry it) is that key. Unknown
    key: nothing. Reverted under D7 (the 7k asserts): test_analog_adversary_7f.py:34-35 (the Check after the power
    cycle opens the gate for A; plus gate() None, not held, no Remove offered) and test_analog_read.py:323 (status
    read-back now says needs_power_cycle false, as after a power cycle; plus try_up False, not held), each replacing
    the 7k remove-flow asserts with ones on the Check itself. New tests/test_analog_facts_1412b.py, 5 tests: Try on A
    then a stock Check of A opens; Keep on A then a stock Check clears it; needs_power_cycle true/missing or stock_now
    false/missing clears nothing (an installed read only adds Keep); unknown key (G3_TG) clears nothing; a Check of B
    leaves every fact of A, then a Check of A clears them. NEG OK vs 87b7057 (gui/analog.py): 7 failed, 70 passed.
    stage_check --base 440fe12 --run: 6 test files, "165 passed in 46.87s", FLAGGED only for the 6 removed asserts
    test_analog_adversary_7f.py:36,37,39 and test_analog_read.py:323-325: the 7k remove-flow asserts D7 orders
    reversed, replaced as above.
  - D8, the coexist gate on the Start path (read first): gui/stream.py and shramko_goggles_link.py read no TG_STATE
    (grep 0); the PC screen's deploy (orchestrator/deploy_goggles3.py:1359) calls coexist_gate, which reads TG_STATE
    (:1257) and returns 'today' at :1280 when `installed` is False, i.e. t1=0 and t1dir=0, /vendor/tinkerglass gone
    (orchestrator/tg_coexist.py:204-208), before any look at a live tgd (`live_tgd`/`live`, tg_coexist.py:234-236;
    decide() does the same at :314). So it does NOT refuse the PC screen while the analog process is still in memory.
    BUILT: the alternative, an unknown-key power_cycle fact is cleared only by a restored Remove or End (whose
    read-back says stock_now true and needs_power_cycle false, under any key), never by a Check. gui/analog.py: new
    PC-wide flag `CYCLE_UNKNOWN` ('power_cycle_unknown'; keep_gate -> 'power_cycle' for every bus, panel and no-panel
    path, so `held` offers Remove); `_power_cycle(None, True)` sets it, never try_up; `_finished` on a restored
    Remove/End: stock_now true -> PC-wide keep cleared, try_up cleared when `try_on` is None (unknown key, older
    file) or the run's key, CYCLE_UNKNOWN cleared when also needs_power_cycle false; under the unknown key a read-back
    that may leave the analog in memory (needs_power_cycle not false, or stock_now not true) sets CYCLE_UNKNOWN; known
    key as in D2. tests/test_analog_facts_1412b.py +5: the round-2 probe (G3_TG Check installed -> PC-wide keep;
    restored Remove stock_now + needs_power_cycle true -> keep cleared, CYCLE_UNKNOWN set, try_up not set; power cycle
    to the bus name, stock Check -> still 'power_cycle', Remove offered; restored Remove with nothing in memory ->
    gate open); an End (Retry) under the unknown key with nothing in memory clears keep and a keyless try_up and sets
    nothing; a Remove with stock_now false under the unknown key sets only CYCLE_UNKNOWN; a stock Remove under the
    unknown key or under B never clears A's Try (try_on A) or A's power-cycle fact; a known-key Remove clears a keyless
    try_up, CYCLE_UNKNOWN only with nothing in memory. NEG OK vs c9fee2c (gui/analog.py): 5 failed, 5 passed (the D7
    five). 7 fact test files: 136 passed. ruff: All checks passed.
    stage_check --base 440fe12 --run: 8 test files, "185 passed in 52.81s"; FLAGGED only for the same 6 D7 asserts.
  - D9: py.stream.analog_after_try = "Analog FPV may still run on the goggles. Switch the goggles off and on (or press
    End in Analog FPV), then press Check my goggles and start again."; py.stream.analog_power_cycle = "... until they
    are switched off. Switch the goggles off and on, then press Check my goggles and start again." In en and the 7
    other maintained locales (each with its own Check button label; End translated), gui/stream.py
    ANALOG_AFTER_TRY_TEXT/ANALOG_POWER_CYCLE_TEXT (= en.json), the console's ANALOG_GATE_TEXTS ("... in the program
    window"). The Keep refusal already says "open Analog FPV, press Remove" (all 8 name their Remove label): kept.
    grep of tests for the old wording ("first, then start again", "open Analog FPV and press Check"): no pin; the
    keep_per_goggles asserts ('switch', 'Check my goggles', 'Switch the goggles off and on') hold. New
    tests/test_analog_texts_1412b.py, 3 tests; NEG OK vs bf80bc2 (stream.py, launcher, 8 locales): 3 failed. Request to
    the lead: the panel has no button named End (the end verb is "Stop analog", analog.btn.stop, after a Try, or
    "Clean up"); the text follows D9 word for word. Under D8's built alternative a Check after the power cycle does
    not clear the unknown key's power-cycle fact (the row then offers Remove); the power-cycle text does not say so.
    stage_check --base 440fe12 --run: 10 test files, "216 passed in 54.21s" (FLAGGED only for the 6 D7 asserts);
    plus test_i18n_all_keys, test_bridge_texts, test_bridge_launcher, test_start_notice, test_analog_panel,
    test_analog_keep_per_goggles: 82 passed, 0 skipped.
    Follow-up: shell.html's inline English table still held the old after_try/power_cycle values (stage_check does not
    pick tests/test_gui_i18n.py::test_inline_english_table_equals_en_json for a changed value); synced with
    scripts/sync_shell_i18n.py; test_gui_i18n.py + test_analog_panel.py: 50 passed.
  - D10: analog.writes.backup already names no path in all 8 maintained locales (7k); BANNED in test_analog_panel.py
    unchanged; no product change. New in tests/test_analog_texts_1412b.py: the D3 pin (each maintained locale's
    analog.row.installed holds its power-cycle phrase after its analog.btn.remove value, and the same phrase is in its
    py.stream.analog_power_cycle) and the backup-line pin (no '/' and no folder name in any maintained locale; shell.html
    adds the line under a declared /data/shramko-analog path; BANNED still matches /data/ and /vendor). NEG: the D3 pin
    vs 12bbaeb (the 8 locales before 7g wrote the phrase; 50bd586 had it already, NEG BAD there): NEG OK, 1 failed; the
    backup pin vs f938a7f (shell.html with the old folder): NEG OK. 5 passed; ruff clean.
  - D11: no contract names natartos_watchdog.state as written by the analog package: grep of docs/wip/171-coexist.md
    and docs/wip/train-plan/ for "watchdog.state"/"WD_STATE": 0 lines in the coexist docs (the only hits are
    t3-d-feedback.md:196,256, our own feedback reader). So it is REFUSED with the rest; Request to the lead: ask the
    analog lead. gui/analog_channel.py: `GGL_TMP_FILES` (copy of orchestrator/deploy_goggles3.py:1496-1500
    OUR_TMP_FILES, pinned equal by the test) and `write_allowed` refuses a path under /data/local/tmp whose last name
    is one of them (file, folder form, nested). Effect on the real channel (serial 2, built-in copy): the 01.00.1600
    v0.5.2-alpha entry declares /data/local/tmp/natartos_watchdog.state, so start_problems is ['writes'] (was []):
    v0.5.2 is not startable until the analog lead answers; v0.5.1 stays []. Changed assert under D11:
    test_analog_adversary_7j.py:59 `== []` -> `== ['writes']` plus an assert that natartos_watchdog.state is the only
    refused write of that entry. Open (lead decides): v0.5.1 and v0.3.1 declare the whole folder '/data/local/tmp/',
    which covers our files too; D11 names file names only, so a folder declaration is still allowed. New
    test_analog_package.py::test_d11_... (every OUR_TMP_FILES name refused as file, folder and nested; the state file
    named; other names in /data/local/tmp and our names outside it allowed). NEG OK vs b31078e (analog_channel.py):
    2 failed (the new test and the 7j pin). package/7j/release/channel: 135 passed; ruff clean.
    stage_check --base 440fe12 --run: 12 test files, "284 passed in 60.44s"; FLAGGED only for 7 removed asserts: the 6
    of D7 and 7j:59 of D11, each replaced as written above.
- [ ] 7m. Review + adversary of 440fe12..7309fe2 (D7-D12): HOLD. tests/test_analog_review_7m.py, 2 failing tests: (1) D8
    "under its own key": a known-key restored Remove with stock_now true + needs_power_cycle true clears Keep and the
    power-cycle fact (gui/analog.py `_finished`, `_power_cycle(ran_on, not stock)`), PC screen opens while the analog
    may be in memory; (2) D11: tg_coexist.MARKER (natartos_tg_paused) and /data/local/tmp/eyepiece_bridge accepted.
    For the lead: any-key clear of CYCLE_UNKNOWN / PC-wide keep (goggles B ends goggles X's wait). No env leak: 10
    changed files + test_device_profiles 234 passed; reverse order 52 passed.
- [x] 7n. Fix of 7m (base 440fe12, from 85956b3). Both 7m tests pass; stage_check --base 440fe12 --run: 13 test files,
  "288 passed in 61.18s", files outside the lane 0, STAGE FLAGGED only for the same 7 removed asserts explained under
  7l-2 D7 and D11 (none new). Not verified: live (G8 Permanent "after Remove and before the power cycle, Start shows the
  power-cycle text; after off and on plus Check my goggles it starts"); the whole suite (lead, at the merge).
  - MAJOR 1 (D8 "under its own key") fixed, gui/analog.py `_finished`: under a known bus key the same in_memory rule
    as under the unknown key, `self._power_cycle(ran_on, in_memory or not stock_now)`; the Keep fact of those goggles
    becomes their power-cycle fact; a try_up whose `try_on` is these goggles is cleared only when nothing is in memory
    (a keyless try_up still ends on stock_now under any key, D8 letter). A D7 stock Check after the power cycle clears
    both, so nobody is locked out. New test tests/test_analog_facts_1412b.py::test_a_known_key_end_or_remove_that_may_
    leave_the_analog_in_memory_waits_for_the_power_cycle (End of a Try and Remove of a Keep, needs_power_cycle true and
    missing; panel and no-panel gate; goggles B not held; stock Check opens). NEG OK vs 85956b3 (gui/analog.py): this
    test and the 7m D8 test, 2 failed. Changed test INPUT, no assert line changed: tests/test_analog_keep_per_goggles.py
    ::test_a_restored_remove_clears_only_the_goggles_it_ran_on and tests/test_analog_wiring.py::test_update_cancel_
    during_the_wait_installs_nothing used the fake's default remove read-back (needs_power_cycle true, test_analog_
    runner.py:57) and asserted an open gate right after it; under D8 that read-back now keeps A waiting, so both script
    the remove with needs_power_cycle false (nothing in memory); the in-memory case is the new test above.
  - MAJOR 2 (D11, our tmp files) fixed, gui/analog_channel.py: `GGL_TMP_FILES` stays the pinned copy of OUR_TMP_FILES
    (test_analog_package.py:140 unchanged); new `GGL_TMP_MORE` = natartos_tg_paused (tg_coexist.MARKER), eyepiece_bridge
    (shramko_goggles_link.py:3094), natartos_inject.pid (deploy_goggles3.INJECT_PID :1550, inject.sh PIDFILE), the N3
    scripts of orchestrator/n3_adb.py push_script (usb_adb.sh, stock_usb.sh, stop_root.sh, stop_revert.sh);
    `GGL_TMP_SUFFIXES` ('.tmp' of a checked push, rule 6; '.b64' of push_script); `GGL_TMP_PREFIXES` ('.ggl_probe_',
    deploy_goggles3 TMP_PROBE :2007). New test tests/test_analog_package.py::test_review_7m_every_name_goggles_link_
    writes_in_data_local_tmp_is_refused sweeps the launcher, orchestrator/*.py and goggles-mods/dist{,-n3}/* for every
    /data/local/tmp name and asserts each is refused (file, folder, .tmp, .b64, nested) and pins each extra name to its
    source constant. NEG OK vs 85956b3 (gui/analog_channel.py): this test and the 7m D11 test, 2 failed. Real channel:
    test_analog_release/7j unchanged and green (v0.5.1 stays startable). One shared constant across orchestrator and
    gui was not made: deploy_goggles3.py is not a lane file (Request to the lead, optional: move OUR_TMP_FILES + these
    names into one orchestrator constant and let analog_channel read it).
  - MAJOR 3 (any-key clear of PC-wide keep, keyless try_up, CYCLE_UNKNOWN): not changed, lead decision needed.
    Request to the lead: (a) accept as a documented risk (goggles X without a bus name wait until any goggles' restored
    Remove/End reads stock_now, for CYCLE_UNKNOWN also nothing in memory), or (b) tie CYCLE_UNKNOWN to a power-cycle
    proof (boot_id/uptime change read with TG_STATE) instead of another goggles' Remove. Restricting the clear to the
    unknown key would lock users out (after the power cycle the goggles come back with a bus name).
- [x] 7o. Lead decisions 14.12 (3), D13-D17 (base 4b293b1; section "Lead decisions 14.12 (3)" copied word for word).
  Commits: D13 a643aad, D14 e201631, D15 b00b76a, D16 d554bd2, D17 (this commit); pushed to origin/lane/171-analog.
  Not verified: live (G8: tgd/analog_view in memory after Remove on real goggles giving the D13 refusal; the
  TG_STATE markers after /vendor/tinkerglass is deleted are read from tg_coexist and the package source, not
  measured); the whole suite (lead, at the merge). Requests to the lead: D16 analog answer points (a) and (b) below.
  - D13: orchestrator/deploy_goggles3.py coexist_gate, Start path only (kind 'deploy'; 'uninstall' unchanged): when
    T1 says /vendor/tinkerglass gone (t1=0, t1dir=0), new `analog_in_memory(st, out)` reads the SAME TG_STATE answer
    (one read-only command already sent: pidof, cat /proc, stat, getprop; no new adb command, no write, no kill) and
    refuses with `TgRefused('analog_in_memory', ANALOG_IN_MEMORY_TEXT)` = gui/stream.py ANALOG_POWER_CYCLE_TEXT (the
    window localizes it, pinned equal) instead of 'today'. The marker: analog_cli.py power_fields (v0.5.1 pkg,
    analog_cli.py:215-229: needs_power_cycle = a running tgd session (`tgd status` session.running, :224-225) or USB
    now != at power-on, or state leftovers/temporary; stock_now = not_installed and no USB 'tinkerglass' and no
    session) is what the panel's read-back uses (gui/analog.py:822 nothing_in_memory = needs_power_cycle false;
    _finished :1245). With the folder gone `tgd status` cannot run (analog_menu.py:421-423 `[ -x tgd ]`), so the gate
    uses tg_coexist's process markers from TG_STATE: any `pidof tgd` pid (tg_coexist.py:47-48, also cmdline 'other'),
    live session (session.lock in /proc/locks, :236), service.lock held or `pidof analog_view` (t5c, :59, :257), a
    dji_glasses that maps /vendor/tinkerglass (a deleted file stays in maps, :49-51), init.svc.tinkerglass(_boot)
    running/stopping (:67). sys.usb.config is not in TG_STATE (tg_coexist.py is not a lane file; a new command would
    change the deploy's pinned command list, test_deploy_guard.py:388). Fail rule BUILT: a failed read (no
    tg_check=done, or locks_rc not 0) counts as in memory when `ANALOG_SEEN()` (deploy_goggles3.analog_seen) is true:
    this PC's panel-state.json (%LOCALAPPDATA%/ShramkoGogglesLink/analog, analog_runner.default_base) holds the new
    never-cleared `analog_seen` or any fact, or exists and cannot be read; else 'today'. PC-wide, not per goggles:
    the deploy has only the shared adb serial (D2), no bus key. gui/analog.py sets `analog_seen` (ANALOG_SEEN) in
    _save when any fact is set and in _note_keep on any read other than not_installed. New
    tests/test_analog_coexist_1412c.py, 15 tests (8 in-memory markers refuse with calls == [TG_STATE]; nothing in
    memory -> today; failed read seen -> refusal, not seen -> today; uninstall unchanged; text pin; analog_seen file
    cases; the panel records it). NEG OK vs 4b293b1 (deploy_goggles3.py, gui/analog.py): 15 failed. tests/test_deploy*,
    test_tg_coexist*, test_analog*, test_fix_tmp_order, test_gui_stop_at_selinux*: 708 passed. stage_check --base
    4b293b1 --run: "359 passed in 93.19s", removed asserts 0; flagged only deploy_goggles3.py outside the lane, now
    listed under "Files this lane owns" (the D13 grant).
  - D14: gui/analog.py `_note_stock`: a Check under a known bus key that reads not_installed, stock_now true and
    nothing in memory also clears CYCLE_UNKNOWN (D8's main sentence). Unknown-key Check: nothing (unchanged); the
    PC-wide keep is never cleared by a Check. The any-key clear is written under "## Known risks" with the reason. The
    D9 power-cycle text ("switch the goggles off and on, then press Check my goggles and start again") now holds for
    both keys. Changed asserts (D14 reverses D8's built alternative), tests/test_analog_facts_1412b.py round-2 probe:
    `_cycle_unknown(w) and gate(A) == 'power_cycle'`, `facts()['held'] and 'remove' in actions` and the following
    restored-Remove asserts replaced by: CYCLE_UNKNOWN cleared, every fact empty, not held, keep_gate(B) and
    keep_gate() None, pc_screen_gate(A) and () None (stronger: the no-panel path too). New test test_d14_only_a_
    stock_check_...: needs_power_cycle true/missing or stock_now false keep CYCLE_UNKNOWN; unknown-key stock Check
    keeps it; a stock Check of B clears it but never the PC-wide keep. NEG OK vs a643aad (gui/analog.py): 2 failed.
    test_analog_facts_1412b + test_analog_coexist_1412c: 27 passed. stage_check --base 4b293b1 --run: "372 passed
    in 94.86s"; FLAGGED only for the 2 removed asserts test_analog_facts_1412b.py:144-145 (the D8 alternative, D14
    reverses them), replaced as written above.
  - D15: gui/analog.py check(): after a read that reached the goggles, `_look_usb()` again (USB list only, no adb);
    when bus_key(now) differs from the read's bus_key (taken before the read; also unknown <-> known) the read is
    dropped (`{'ok': False, 'why': 'changed'}`), no `_note_keep`, no `_note_stock`, and the Check answers code
    'changed' (analog.code.changed: "The goggles changed since the check. Press Check my goggles again.", all 8
    locales already). New tests in tests/test_analog_coexist_1412c.py: an installed read of A ending with B on USB
    notes no Keep; a stock read of A ending with B (and B -> no bus name) clears none of A's facts nor CYCLE_UNKNOWN;
    the same goggles before and after clear them (D7/D14). NEG OK vs e201631 (gui/analog.py): 2 failed.
    stage_check --base 4b293b1 --run: "374 passed in 105.72s"; FLAGGED only for the 2 D14 asserts above.
  - D16: gui/analog_channel.py `GGL_TMP_ANALOG` = {'/data/local/tmp/natartos_watchdog.state'}; write_allowed lets that
    exact file through D11's check (its folder form, a nested path, .tmp/.b64 stay refused; every other Goggles Link
    name stays refused). Real serial-2 channel: 01.00.1600 v0.5.2-alpha start_problems [] again, v0.5.1 []. Changed
    asserts under D16 (D11's refusal of that one file reversed): test_analog_adversary_7j.py:61 `== ['writes']` ->
    `== []` plus every v0.5.2 write allowed and the state file its only /data/local/tmp write (stronger);
    test_analog_package.py test_d11 (`write_allowed(p) is False` over OUR_TMP_FILES -> `is (p in GGL_TMP_ANALOG)`,
    the state file refused -> the exception pinned to exactly that one path, and its 4 other forms refused) and the
    review-7m sweep (the same `is (p in GGL_TMP_ANALOG)` form). New test test_d16_... in
    tests/test_analog_coexist_1412c.py (serial-2 both 1600 entries [], every other name and form refused, also as
    an added v0.5.2 write -> ['writes']). NEG OK vs b00b76a (gui/analog_channel.py): 1 failed. Channel/package/7j/
    release/7m/1412c: 156 passed. stage_check --base 4b293b1 --run: "470 passed in 122.01s"; FLAGGED only for the 2
    D14 asserts and the 7 D16 lines named here (7j.py:61-62, test_analog_package.py:143-144,147,175-176).
    analog-answer-watchdog.md (data from the analog session, 14.12) read: it does NOT change D16. It says the writer
    is the package's copy of our selinux_permissive (rule B: `echo blocked > .../natartos_watchdog.state` only when
    the one-byte SELinux write reads back wrong; value always 'blocked'; status/pause never write it); v0.5.3 and the
    next serial move the mark to /data/shramko-analog/selinux.blocked and drop the state file from writes (D16 can
    then narrow to v0.5.2's zip_sha256). For the lead: (a) the package does not READ our 'blocked' before its own
    SELinux write (only its in-process SESSION['blocked']), a rule-B gap until v0.5.3; (b) it names a symlink risk
    of a root write into 0777 /data/local/tmp, the same pattern as our deploy_goggles3.py selinux_permissive and
    _pc_restore writes of WD_STATE (outside this lane's D13 grant; not changed). v0.5.1 also writes
    /data/local/tmp/shramko-analog-menu/ and tinkerglass-tgd.<16 hex> (not expressible as exact paths): the analog
    lead keeps v0.5.1 as 'old' with our zip_sha256-pinned exception, which is D17.
  - D17: gui/analog_channel.py `GGL_TMP_WHOLE_OK` pins (version, zip_sha256) of v0.5.1-alpha (570d9d16..) and
    v0.3.1-alpha (9198c795..), the two entries of serial 1 and 2 that declare '/data/local/tmp/'; new `tmp_folder_ok(v)`
    in start_problems: any other entry that declares the whole folder ('/data/local/tmp/' or '/data/local/tmp') gets
    'writes'. A folder inside it (v0.4.2's /data/local/tmp/shramko-v04/) is not the whole folder. Real serial 2:
    v0.5.1 [] and v0.3.1 ['protocol'] unchanged. New test test_d17_... in tests/test_analog_coexist_1412c.py (v0.5.2 +
    the folder, v0.5.1 with other bytes, another version with v0.5.1's bytes, v0.3.1's bytes named v0.5.1: each
    refused, both spellings; a folder inside it allowed). NEG OK vs d554bd2 (gui/analog_channel.py): 1 failed.
    tests/test_analog*.py + test_i18n_all_keys: 372 passed. No assert changed. stage_check --base 4b293b1 --run:
    "471 passed in 100.29s", outside the lane 0; FLAGGED only for the same 9 removed lines explained under D14, D16.
- [x] 7p. Review 7o (D13-D17): HOLD, 2 MAJOR as failing tests in tests/test_analog_review_7o.py: (1) D15's second `_look_usb()` in check() drops the read's tinkerglass_guard.present() guard from self._usb, so the row is 'installed' instead of 'guard' (passes on e201631); (2) a Check reading not_installed + needs_power_cycle true does not set `analog_seen`, so D13's failed read gives 'today' on a PC whose panel saw the analog in memory.
  Fixed in gui/analog.py check(): (1) when bus_key is unchanged after D15's second look, `self._usb['guard'] =
  bool(self._usb.get('guard') or self._read.get('guard'))` (a changed key drops the read to 'not_read' anyway, and
  the action path looks USB and the guard again itself). (2) `_read_goggles` sets `analog_in_memory` from the raw
  read-back (needs_power_cycle true, stock_now said false, tinkerglass_usb now or at_power_on true; a field left out
  does not count), and new `_note_seen(r)` records ANALOG_SEEN after a done read whose key did not change, next to
  _note_keep/_note_stock; test_the_panel_records_that_it_saw_the_analog unchanged and green. New test
  test_7p_each_in_memory_marker_... (each marker alone records it; stock read, fields left out, and goggles changed
  during the read record nothing). NEG OK vs 0d1b55c (gui/analog.py): 3 failed (both review tests and the new one).
  review_7o + coexist_1412c + facts_1412b: 34 passed. No assert changed. stage_check --base 4b293b1 --run: "474
  passed in 101.41s", outside the lane 0; FLAGGED only for the same 9 removed lines explained under D14, D16.
- [x] 7q. Review 7p (round 2, git diff 46574ec..bcfd020): SHIP. Both round-1 majors closed (review_7o + coexist_1412c + facts_1412b + keep_per_goggles + test_analog_read: 114 passed; NEG vs 0d1b55c on gui/analog.py: 3 failed). analog_seen only from a done read of the same bus key with the field said; a changed key keeps no guard in self._usb; the OR uses the read just made. MINOR (pre-existing since stage 5, not 7p): open() (shell.html:1022, each panel open) and _spawn_checked's look (analog.py:1021) also rebuild self._usb from the census and drop the read's guard (probe: Check on guard=True goggles gives row 'guard', open() then 'installed' without usb_off; no reach/DUML on that path). 7p's Status "the action path looks ... the guard again" is inaccurate: it looks USB only. Corrected by 7q-fix (D19).
- [x] 7q-fix. D19 (base bcfd020; text copied under "Lead decisions 14.12 (3)"). `_look_usb()` now keeps the read's guard in the one place: after rebuilding self._usb it sets guard when the read is ok, has guard, a bus_key equal to the current key and USB says goggles3; the copy in check() is removed (facts/choose_row read self._usb['guard'], which every look refreshes from the read). New tests/test_analog_guard_kept_7q.py (3): open() after a guard Check keeps row 'guard'/usb_off; a later look keeps it; swapped goggles carry nothing (this one passes on old code, a regression guard). NEG OK vs HEAD on gui/analog.py: 2 failed. Not live-verified.
- [ ] 7r. Review 7q-fix (git diff bcfd020..a90db3d): HOLD. MAJOR (regression of a90db3d): check()'s first `_look_usb()` (analog.py:743) runs while self._read is still the old read, so D19 puts the old guard into self._usb, and `_read_goggles` (790) then never asks tinkerglass_guard again: USB mode switched off on the same goggles, Check again, the read still says guard=True and the row stays 'guard'/usb_off for good (a replug of the same goggles brings it back too). Failing test tests/test_analog_review_7q.py (fails on HEAD, passes on bcfd020). Fix: the read decides its guard from the USB list and tinkerglass_guard.present() now, never from a previous read (e.g. keep the census guard apart, or drop the carried guard on check()'s first look). Minor: an unknown bus key (None == None) carries the guard to swapped goggles; D19 test 1 does not assert 'usb_off'. No new adb or USB access in the diff; no row offers boot_switch under guard.
- [x] 7qb. Fix review 7r (base a90db3d..bc0b26d). MAJOR fixed: `_look_usb()` keeps the USB list's own guard apart (`self._usb_guard`, set before the D19 copy), and `_read_goggles` starts from it, then asks tinkerglass_guard.present(); the D19 copy into self._usb['guard'] stays for the row and the actions only (open, spawn, Update wait). A Check after USB mode off on the same goggles (also after a replug) reads guard False and leaves the 'guard' row. tests/test_analog_review_7q.py now passes; new tests/test_analog_guard_fresh_7r.py (2): replug + Check asks present() once and leaves 'guard'; a second Check with USB mode still on stays 'guard'/usb_off. NEG OK vs HEAD bc0b26d on gui/analog.py: 2 failed (7r replug test + review test). The 3 D19 tests stay green. Minor (unknown bus key None == None carries the guard to swapped goggles) left as is: it errs toward blocking writes and the next Check now re-decides the guard. Not live-verified.
- [x] 7r2. Review 7qb (round 2, git diff a90db3d..7f10902): SHIP. 7r's major closed: `_usb_guard` is set from the USB list on every look before the D19 copy and read only by `_read_goggles`, whose one caller (check()) looks USB just before; USB mode off + Check (same goggles, also after a replug) asks present() and leaves 'guard', a later open() does not bring it back. D19 holds: open() after a guard Check gives ('guard','usb_off',['remove']) with no reach(). review_7q + guard_fresh_7r + guard_kept_7q + keep_per_goggles + test_analog_read + review_7o: 89 passed; NEG vs a90db3d on gui/analog.py: 2 failed. Probes (scratchpad, not committed): a swap between Checks asks present() once; a guard read that fails (adb offline) leaves the stale copy in self._usb but the row is not_read and the next look drops it (errs to blocking). Nothing 7qb broke found. Minor, pre-existing, not 7qb: choose_row's 'guard' row needs state in INSTALLED, so guard=True with a not_installed read gives 'ready' with start/install (D13's Start gate is the backstop). Not live-verified.
- [x] 2j-fix. Review 2j of 5d0cb46, two majors fixed: (1) under the guard, firmware_changed keeps Remove (gui/analog.py
  choose_row: `['remove'] if state in INSTALLED or state == 'firmware_changed' else []`; spec line 96, _note_keep);
  tests/test_analog_guard_any_state_d20.py now expects Remove for firmware_changed; NEG OK vs 5d0cb46 on gui/analog.py
  (1 failed, 12 passed); reviewer's test_review2j_d20_firmware_changed.py passes. (2) cs.json analog.row.installed:
  "Obraz z PC nefunguje, dokud je analog nainstalován." Checks: d20 + test_i18n_all_keys + test_gui_i18n + reviewer
  test: 84 passed; tests/test_analog*.py: 371 passed, 3 skipped.
- [ ] 8. G8 Temporary on 01.00.1600
- [ ] 9. G8 Permanent: install, power-off survival, remove, nothing left
- [ ] 10. G8 guard path; Keep gate (a)-(c) of the power-cut line met, or empty permanent allowlist
- [ ] 11. Lead: agent-map row, #301/#344/#299 closed with links, 01.00.1400 named "not run" or tester result

## Cost notes

- 13.12 (spec r3 + this plan, one worker): the most turns went into matching 39 review findings against the code and
  the contract; a contract note with the package's exact CLI and stop semantics would have settled half of them at once.
- 13.12 stage 2: most turns went into reconciling spec r3's channel layout with the analog repo's own contract doc
  (found only on its unmerged branch); the lane file naming that doc and its field list would have saved the search.
  The 32 tests take ~30 s because of pure-Python Ed25519 signing and checking.
- 13.12 stage 3: most turns went into finding the real write paths and CLI options (analog_cli.py and analog_menu.py
  v0.5.1 read via gh); the lane file naming the two /cache/upgrade_test files and the CLI's --out/runs behaviour would
  have saved three calls. Building zips in memory and ChannelView over `validate()` (no Ed25519) keeps the 57 tests ~2 s.
- 13.12 stage 4: most turns went into reconciling the stage line (`stop.request`) with the update (short verbs, `end`)
  and the contract's state names (read via gh); the lane file listing the contract's `state` values and the lock
  default would have saved that call. A fake Popen that writes the done marker keeps 46 of the 50 tests at ~0 s.
- 13.12 stage 5: most turns went into reading the shapes of four existing APIs (winpnp nodes, Adb, ChannelView offers,
  Runner) and one Windows race (journal reader vs rename) that only showed under pytest's status polling; a short API
  card per stage module in the lane file (signatures + return shapes) would have saved three reads. 70 tests ~5 s.
- 13.12 stage 6a: most turns went into reading the stage-5 API and three host/stream/launcher paths before any edit,
  and the 3-minute run of the 82 files that touch gui.stream/gui.host/reach_service_mode; a list of the exact test files
  per shared function in agent-map, and the module-level `ACTIVE` decided in the lead items, would have saved ~5 replies.
- 13.12 stage 6b-1: most turns went into finding that host.build's real panel would break the adversary page sweep
  (USB read, network) and reading the runner/panel result paths for the CLI codes; a note that test_gui_adversary
  sweeps every Desktop attribute, and the real CLI's final JSON keys in the lane file, would have saved ~4 replies.
- 13.12 stage 6b-2 part 1: most turns went into exploring shell.html's i18n/test rules (inline table, icon per
  button and summary, no URL in shell, computed keys via `ggl.t('x.' + y)` counted as keys) after writing; a list of
  the shell.html rules (test_gui_ui_rules, test_gui_i18n) in agent-map would have saved two fix rounds. Splicing the
  panel by a script from scratch fragments (HTML, JS, en keys) kept the big edit to one run.
- 13.12 stage 1: no 'cryptography' in the venv, so vector 3 is derived with an RFC reference signer in the test; a misremembered hex prefix cost one rerun. Cheaper: pin vectors from the RFC text.
- 13.12 stage 7a review: most turns went into the shell.html diff (the inline i18n table is one 60k-char line that broke
  Read) and a first test run that picked up .js fixtures; cheaper: `git diff -- shell.html | awk 'length<400'` and
  `grep -l` limited to `test_*.py`.
- 13.12 stage 7b adversary: most turns went into reading analog.py, the runner and shell.html's anaRender to see which
  row a state shows; cheaper: a lane test helper that prints snapshot()['row'] after each verb of the fake World.
- 13.12 stage 7c fix: most turns went into Python writes that silently produced CRLF-free but unverifiable files and
  three exact-text edit scripts for files Edit could not touch unread; the 7b tests already written made the safety
  fixes cheap. Cheaper: split the fix stage in two (safety+facade, then old-door tests+i18n) so each fits 30 replies.
- 13.12 stage 7d review 2: most turns went into the 94-file sweep (3.5 min, a fixtures/*.py in the grep list crashed
  the first run) and a probe outside the repo that needed `from conftest import *`; cheaper: a saved sweep list of
  `test_*.py` files in the lane file and a probe folder inside tests/ that the reviewer may use.
- 13.12 stage 6c-1: most turns went into reading the two old-door test files and their JS fakes in full (465 + 168 lines) and the panel JS to build a fake api.analog; one stage_check run is ~95 s. Cheaper: a shared fake api.analog snapshot in tests/fixtures/analog for every Edge harness, and the old-door rewrite split from the safety points.
- 13.12 stage 6c-2: most turns went into the 7 translation files (185 keys each, one Write per locale) and three ~100 s stage_check runs; a load-merge-dump script with key/placeholder checks made each merge one command. Cheaper: a list of each locale's button and term names (Start, Report a problem, PC screen, register) in the lane file, so a worker does not grep for them first.
- 13.12 review 7e: most turns went into reading 187 keys x 4 languages (one dump file, two reads) and the ~100 s stage_check; cheaper: a saved side-by-side dump script in lead-tools, and a lane fact line "adb serial is shared across goggles (D9)" next to decision 1.
- 13.12 fix 7g: most turns went into finding where main() reaches the goggles and making the `--cli` test end on old
  code (the fake stream loops forever); cheaper: a lane note on which launcher fixture stops at reach_service_mode, and
  stage_check printing skip reasons (a second 140 s run only to read them).
- 13.12 adversary 7f: most turns went into reading the runner's restored rule, the fake runner and World harness before a test could script a read-back; cheaper: a lane fixture helper `world_with_final(verb, **fields)` and the contract's read-back field definitions copied into the lane file.
- 14.12 stage 7i (partial): most turns went into waiting for stage_check with `--base origin/train-171`: after the
  merge the whole lane diff names 384 test files (generic names like start/writes/serial), one run >25 min, so a gate
  per commit does not fit a 30-reply stage; cheaper: a stage base at the merge commit (50bd586) for the next worker,
  and the stage split into D1+D3+D4 (texts, allowlist) and D2 (Keep key) as two workers.
- 14.12 review+adversary 7j: most turns went into reading the gate code paths (goggles_key, keep_gate, _finished, _act) to confirm D1/D2 were simply not built (7i stopped before them); cheaper: the prompt naming that 48627b7 holds no source change, and stage_check --base 50bd586 (the 385-file origin/train-171 list is a whole-suite run).
- 14.12 fix 7k: most turns went into the test rewrites a key change forces (keep_per_goggles by bus name, two
  Check-clears asserts, D1 fixtures) and one discovery that BANNED forbids paths in panel texts after the locale edit;
  cheaper: the lead decision naming the pinning tests (BANNED, test_analog_read:323) and the way-out row up front.
- 13.12 re-review 7h: most turns went into the waits (two 150 s pytest runs) and a second NEG run with --tb=line to see that 3 of 6 failures were KeyError/AttributeError; cheaper: neg_control printing one reason line per failed test, and stage_check taking SHRAMKO_GOGGLES_BRIDGE and printing skip reasons.
- 14.12 re-review 7l: most turns went into the whole-suite stage_check (385 files, 38 min, summary only, no FAILED names) and a 4-chunk rerun with -rfEs to name the 5 failures; cheaper: stage_check printing the FAILED/SKIPPED lines, and a base such as f938a7f for a fix round.
- 14.12 stage 7l-2 (D7-D12): most turns went into finding the right fake knobs (the World status defaults to needs_power_cycle true, End needs retry_restore) and a NEG that hit an already-correct ref (NEG BAD) before finding the commit that wrote the D3 phrase; cheaper: a fake-World cheat sheet in the lane file (status/remove/end defaults, how to reach each verb) and stage_check also picking tests/test_gui_i18n.py when en.json values change.
- 14.12 review 7m: most turns went into tracing which read-back fields each `_finished` branch trusts per key; cheaper: one table in the lane file (verb x key known/unknown x stock_now x needs_power_cycle -> facts set/cleared).
- 14.12 stage 7n (fix of 7m): most turns went into the source sweep for every /data/local/tmp name (n3_adb's '%s/' form, the [g] grep trick) and into finding which 2 gate tests failed (stage_check's log prints no test names); cheaper: stage_check printing the FAILED node ids, and one orchestrator constant for all our tmp names.
- 14.12 stage 7o (D13-D17): most turns went into D13's "in memory" marker (tracing analog_cli power_fields through analog_menu.tgd_status to tg_coexist's TG_STATE lines) and five ~2 min stage_check runs; cheaper: a one-line table in the lane file of which TG_STATE field means "analog process in memory", and stage_check accepting a list of explained removed-assert lines so a re-run after a Status-only edit is not needed.
- 14.12 review 7o: most turns went into tracing where the guard flag of a Check lives (self._usb vs the read) and how test Worlds are built; cheaper: a lane-file line naming which panel fields a second `_look_usb()` resets.
- 14.12 fix 7p: few turns; the reviewer's failing tests named the exact lines and fix, so the cost was the ~100 s stage_check; cheaper: nothing beyond stage_check accepting already-explained removed-assert lines.
- 14.12 review 7p: most turns went into finding every other `_look_usb()` caller that resets the guard (open, _spawn_checked, the Update wait); cheaper: the guard kept in one place (the read) instead of copied into self._usb.
- 14.12 stage 7q-fix: few turns; D19 named the three callers, the fix was one place in _look_usb; cheaper: nothing, the ~100 s stage_check dominates.
- 14.12 review 7q-fix: few turns; the find was reading check() next to `_read_goggles` (the first look feeds the read's guard); cheaper: a lane-file line saying which callers of `_look_usb()` feed a later read, so a "keep it in one place" fix is checked against them.
- 14.12 stage 7qb: few turns; the review named the line and the cause; most time is the ~100 s stage_check; cheaper: nothing.
- 14.12 review 7qb: few turns; one probe file covering D19, USB mode off, swap, failed read and not_installed answered all hunt questions at once; cheaper: nothing, the ~100 s stage_check dominates.
- 14.12 stage 2j-fix: few turns; the review named the line, the fix and the text; most time is the 74 s tests/test_analog*.py run; cheaper: nothing.
