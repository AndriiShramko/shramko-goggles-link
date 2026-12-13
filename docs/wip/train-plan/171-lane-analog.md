```
RESUME-FIRST: before anything run `git log <BASE>..HEAD --oneline`, `git status --short` and read
"## Status" in docs/wip/<LANE>.md. If work exists, you are continuing it: never redo committed steps or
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

`<LANE>` = `train-plan/171-lane-analog` (this file). Branch `wip/171-analog` from the 1.7.1 train base; `<BASE>` is the
sha the lead writes into Status at the start (main was 6a992f8 on 13.12). Spec: `171-analog-panel.md` r3 (A0-A8; part B
is not this lane). Package side: the contract in the vault note "Shramko Goggles Link — аналог в программе, канал версий
(договор 13.12)". Order in the app lane (`171-tasks.md`): after #342; `jsapi.py`, `shell.html`, `en.json` and the spec are
shared, so this lane rebases on whatever merged before it. Touches the goggles path: goggles and adb only by the lead
holding `C:/dev/.goggles-lock`; a worker runs no adb and no goggles, ever.

**Goal (the owner, 13.12):** read it in the program and with one button install and activate the newest colour analog
version on the goggles, 01.00.1600 first, new versions without a new Goggles Link release, nothing from a site.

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
rule cases. 10 min fake clock. Each new test gets its negative control (`neg_control.py`) against `<BASE>`.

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
- **Power cut at the start-up file write** (A8 q5), lead decision 13.12: no deliberate power cut on the owner's goggles.
  Keep ships when (a) the analog package writes the start-up files by temp file, fsync, rename on the same filesystem,
  with the backup and its manifest fsynced first (read in `analog_cli.py`/`analog_menu` of the exact sha256 in the
  channel), (b) the analog repo has a fault-injection test that stops the write after each step and shows that the
  goggles' files are either the old or the new set, never a mix, and (c) the Permanent checks above pass on our goggles.
  Any of (a)-(c) missing: 1.7.1 ships with an empty permanent allowlist (Try only) and Keep says "coming soon".
  Why: the analog project already ships Permanent to people outside our program; the panel adds no new write, it runs
  the same verb, so the lever is the package's write method, proven by its code and test, not a bricked unit.
- **Cannot be checked here:** 01.00.1400 (no goggles on it; 1400 has no Start until the A8 q2 wrapper, then a tester run
  by exact sha256 or the release notes say "not run"); a DJI firmware update with the start line present (A8 q9);
  Integra and N3 analog (not supported); the Mac app (out of scope).

## Status

- [ ] 0. Lead: `<BASE>` sha written here; first-screen lane merged; analog lead answered A8 q1, q2, q6, q8 (answers here)
- [ ] 1. Verifier from #301 with RFC 8032 vectors
- [ ] 2. Channel module and its tests, NEG against #301
- [ ] 3. Package handling and Startable rule
- [ ] 4. Runner, journal, stop, restored rule, no-kill grep test
- [ ] 5. Read path, slot and lock, state machine
- [ ] 6. Panel, i18n, jsapi, community doors removed, spec hiddenimports
- [ ] 7. Goggles-safety adversary `REVIEW: PASS`
- [ ] 8. G8 Temporary on 01.00.1600
- [ ] 9. G8 Permanent: install, power-off survival, remove, nothing left
- [ ] 10. G8 guard path; Keep gate (a)-(c) of the power-cut line met, or empty permanent allowlist
- [ ] 11. Lead: agent-map row, #301/#344/#299 closed with links, 01.00.1400 named "not run" or tester result

## Cost notes

- 13.12 (spec r3 + this plan, one worker): the most turns went into matching 39 review findings against the code and
  the contract; a contract note with the package's exact CLI and stop semantics would have settled half of them at once.
