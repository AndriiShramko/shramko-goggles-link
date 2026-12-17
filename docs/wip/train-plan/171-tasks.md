# Train 1.7.1: the enforcers the process rules wait for

After 1.7.0 (12.12.2026) the build, gate and merge rules of `00-common.md` and of the goggles skill were tightened. A
rule marked "(not enforced)" / «(без сторожа)» there is enforced by one of the tasks below. Until its task is done the
rule is followed by hand, and the default named in the last column applies. Full design of each task: the lead's process
plan (`review-38/process/plan.md`, part 3, outside the repo); this file is the register a lane or the lead reads.

L1, L2, L4 are lanes of this repo (one file, one lane). T-A, T-B, T-C are lead tools in `C:/dev/ggl-wt/lead-tools`
(not in this repo).

| Order | Task | What it enforces | Done when | Until then |
|---|---|---|---|---|
| 1 | T-C interim build command `lead-tools/build_release.sh <worktree>` | one build command; inputs set by the command itself, not by the shell; installer inspected; manifest | the command runs once from a shell that exports the test FFmpeg, and the manifest shows the pinned FFmpeg `ed8f66cb…` | **no build goes to G8** |
| 2 | T-B "from zero without hands": `rig/reboot-plan.md`, goggles-safety review, then the `--from-zero` step | the from-zero path on Goggles 3 without the owner's hands | plan ends `REVIEW: PASS`; one live step after an A1 run | release notes say "from zero after power-on: not covered" with the lead's named risk; no wait, no ask |
| 3 | L1 build-integrity | lock of every bundled binary, scrubbed env, `inspect_installer.py`, `build_release.py --out <dir>`, selfcheck prints commit and ffmpeg SHA, frozen import of all modules | NEG OK of its tests against d6297bd; live check 1-4 of the plan | T-C |
| 4 | L2 gates-honest | skip parser against `tests/skips-allowed.txt`, refusal without `SHRAMKO_GOGGLES_BRIDGE` or while the goggles lock is held, PASS stamp per HEAD, G6 build-path hard finding | NEG OK against d6297bd; full gates on the lane head without the bridge -> rc 2 | `lead-tools/skips_vs_base.sh` against `lead-tools/skips-baseline.txt` |
| 5 | L4 F1: the Integra by bus name next to Goggles 3 | Integra path when the user named it; REFUSED-D5 when nobody did | NEG OK of `tests/test_f1_bus_name.py` against d6297bd; live Integra by name with Goggles 3 on USB | release notes: "Integra next to Goggles 3: not confirmed (F1)" |
| 6 | T-A rig A/B and identity: `goggles_rig.py ab`, generic `g8.sh` without popups | A/B verdict by script (exit 1 = HOLD), exe SHA against the manifest, stock-state preflight | NEG OK against `rig-base`; A/B PASS table in a G8 report | `lead-tools/g8_ab.sh` (Goggles 3 only; the lead applies the thresholds) |

## Cases each task must cover (added by the review of 12.12)

- T-C: a missing exe and a missing `selfcheck: PASS` line are checked explicitly (`[ -f "$EXE" ] || exit 1`,
  `grep -q '^selfcheck: PASS'`). `set -euo pipefail` alone does not catch a failure on the left of `&&`. The output
  folder is `C:/dev/ggl-wt/builds/build-<sha7>/`, the same folder G8 and the release take the exe from; never a temp
  folder. Gates and build never run in one script.
- T-C, L1: the command sets `SHRAMKO_FFMPEG`, `SHRAMKO_ADB_DIR`, `SHRAMKO_PY` and `SHRAMKO_GOGGLES_BRIDGE` to the pins
  (or runs under `env -i` with a whitelist). A "fresh shell" is not clean on the lead's PC: `SHRAMKO_*` variables come
  from the Windows user environment into every new shell, and the program reads one of them.
- L2: `tests/skips-allowed.txt` starts from `lead-tools/skips-baseline.txt` (the first full G4 of this train with
  `-rs` and the bridge variable, written by `skips_vs_base.sh --write-base`).
- L4, an extra offline test: one Integra alone on USB (fake PnP), a normal start without `--goggles` selects the
  Integra path and refuses nothing. This is the owner's own laptop setup (user case of 04.12, 1.5.1).
- T-B, an extra option: make Goggles 3 leave the bus without switching it off, so the Integra-alone case runs live:
  a USB hub with per-port power switching driven by the rig (set up once; the goggles stay on battery), or a reviewed
  `pnputil /disable-device` step (needs administrator rights, so a UAC prompt). Neither is verified. Until one is,
  the release notes say "Integra alone on USB: not confirmed".
- T-A: `lead-tools/g8_170.sh` steps B/C ask the owner to switch Goggles 3 off and on (popup, up to 30 min). The
  generic `g8.sh` has no such step; `g8_170.sh` is not copied for the next train.

## From GitHub (sweep 12.12.2026)

People's bugs and waiting PRs that go into 1.7.1 (rule of 12.12: a waiting PR or a user bug goes into the next train
unless there is a named reason; "big" alone is not a reason, split it). Full table with every open item, its decision
and reason: `C:/dev/ggl-wt/review-38/t171/github-sweep-2026-12-12.md` (outside the repo), made by
`lead-tools/train_intake.py` (read only). "Intake" = `/pr-intake` with its two safety checks; a PR that sends a
different stream to the goggles also gets an A/B on our Goggles 3 by the rig (T-A). Every item ends with a reply on
GitHub after the 1.7.1 site check.

| Item | Done when | Lane |
|---|---|---|
| PR #310 native `--fps` grid (piece 1 of #195) | intake, rig A/B with `--capture native`, merged; ffmpeg path unchanged (tests) | native |
| PR #311 key pictures on request (piece 2 of #195) | after #310: intake, rig A/B, merged | native |
| PR #312 late picture alone (#160 follow-up) | intake, rig A/B, merged | native |
| PR #313 `--synthetic` refuses unused options | its tests pass on the train base, merged | native |
| PR #314 `--red-knee` / `--blue-knee` (#199) | intake; default output byte-identical (test); merged off by default | native |
| PR #315 strong-colour test pictures (tools/) | CI green (the author or we fix the failing check), merged; reply to TN000's 12.12 measurements in #199 | native |
| PR #175 PC-only sanitizer and fuzz harness for the receiver | rebased (conflicts now), runs once on WSL2 or Linux CI, nothing in the installer, merged | native |
| PR #320 one reference by the DPB when a card refuses `-refs 1` (#300) | compared with the 1.7.0 `-refs 0` path (1 active reference, `max_num_ref_frames` <= 2); the comparison posted to the author; any part 1.7.0 does not cover goes through intake and lands | encoder |
| PR #172 genlock patch (goggles-mods, off unless asked) | rebased (conflicts now), intake, rig A/B on our Goggles 3, lands off by default | goggles |
| PR #155 tinkerglass mode (`--tinkerglass`) | rebased (conflicts now), intake, default path unchanged (tests), the author's live run named as his; merged, or split with the first part merged | lead |
| PR #306 Mac to Integra capture (#303) | intake; first-run CI approved and green; opt-in, default Mac path unchanged; live run ours if a Mac and an Integra are at hand, else the author's run named as such in the notes | mac |
| #153 Mac package for the retest | a Mac arm64 package from the 1.7.1 base on the download page and the reporter tagged in #153, or a reply with the named reason why not | mac |
| PR #301 analog receiver button (ours), #302 its follow-ups | **superseded 13.12** by the analog panel lane below: its Ed25519 verifier, runner, Stop logic and tests are reused there; #301 is closed with a link to the lane PR, each #302 follow-up mapped to a panel row | analog |
| PR #299 analog module design (#298) | **superseded 13.12**: the module lives in the analog package, not in Goggles Link (contract with the analog lead); the reply thanks the author and points at the contract file and the panel lane | analog |
| PR #308 site note (#305), #305 site button | after the panel ships, the site says "in the program: Analog FPV"; #308 merged or answered | analog |
| #22 launcher drops `--display N` without a word (user #4) | `--monitor <n|name>` and `--list-monitors` already do what #22/#23 asked (since 1.4.0, checked by Canaill51 on `b5b3a90`, 12.12). Left: the launcher refuses `--display` with a text that points to `--monitor` (option 1 in #22), unit test; Canaill51 offered the PR (our reply 13.12). #23 stays open only for a 2+ monitor run | launcher |
| PR #319 `--selfcheck` version, Windows build, adapter (#57) | CI green, the lines checked on the lead PC, merged | launcher |
| PR #316 Spanish window (#240) | DCO sign-off, i18n test passes against `en.json` of the train base, `es` in the language list, merged | i18n |
| PR #317 French window by a native speaker (#240) | diff against the 1.7.0 `fr.json`; corrections taken key by key, both translators credited; the reply says what was taken | i18n |
| PR #307 Indonesian README (#98) | DCO sign-off, sections as #98 lists them, linked from the README language list, merged | docs |
| PR #318 libwdi plan (ours, docs) | read and merged, or closed with the reason | docs |
| #36 `h264_amf` run on real AMD hardware | the result recorded where encoders are listed (tested on real hardware, with credit), reply posted | docs |

Not in 1.7.1, with the named reason in the sweep file: #161 (receiver patches, after #310-#312 by agreement), #50
(draft kept as a reference), N3 items (no N3 here), signing (needs a decision and money), phone repo items (no
release train there yet), #41 (capture-path answer owed during 1.7.1, the feature later).

## Test runs that cannot lie (review-38 rounds 8 and 9, 12.12.2026)

- **T-G: clean gate environment.** `scripts/gates.py` builds the gate environment with one function that drops
  `PYTHONOPTIMIZE`, `PYTEST_ADDOPTS`, `PYTEST_PLUGINS` and `PYTHONPATH` and runs Python with `-E` where the venv allows;
  it prints the dropped names (no values). Full task text and two tests that fail on the old code:
  `C:/dev/ggl-wt/review-38/process/tools-r9.md`, section "1.7.1 task" (lead copy; the tests move into
  `tests/test_gates_report.py`). Done when: both tests pass, `neg_control.py` on the old `gates.py` prints NEG OK.
- **T-K: canary test.** `tests/test_zz_canary.py`: fails through `pytest.fail` (not `assert`) when
  `sys.flags.optimize` is set, when `assert False` does not raise, or when any `PYTEST_*` switch from the list above is in
  the environment. The skips tool (`lead-tools/skips_vs_base.sh`, moving into the repo with L1) requires this id PASSED in
  every log, compare and `--write-base`. Done when: the canary fails under `PYTHONOPTIMIZE=1`, under
  `PYTEST_ADDOPTS='--assert=plain -W ignore'` and under a `PYTEST_PLUGINS` stub; the tool fails when the id is missing.
- Why: rounds 8 and 9 showed that reading the log text cannot close the class (`--disable-warnings`, `-W ignore`,
  `-o filterwarnings=ignore` leave no trace). The fix is at the source, not in more log patterns. A conftest that hides
  results is repo code and is caught by review of the diff.

## From the 1.7.0 release (13.12.2026)

| Item | Done when | Area |
|---|---|---|
| Decoder stall `hwdec: no free stream buffer` on the goggles | seen in the 1.7.0 A/B (1.6.9 x1, 1.7.0 x1, the FAIL run had queue depth 4) and in user reports since 1.6.4; the run log names the receiver queue depth when it happens, and a G8 A/B shows whether depth predicts it; no fix claimed before a live run | receiver, rig |
| PR #320 after TN000's measurement in #300 | 1.7.0 refuses `-refs 0` when the SPS allows more than 2 reference frames, so a GTX 16xx may still fall back to the processor; #320 (`-refs 0 -dpb_size 1`) goes through `/pr-intake` with the stream check kept | encoder |
| Two first issues in the mobile repo (`docs/wip/170-l4-donewhen.md`) | held 13.12: 19 new issues of both accounts in 7 days, ceiling 15; created when the week allows (`gh_post170.py --mobile` checks it) | mobile |

## Owner brief 13.12.2026: analog in the program, first screen

The owner (13.12, translated): new analog versions must reach users without a new Goggles Link release; the Analog FPV
button must let people read it in the program and activate it on their goggles with one button, the newest colour
version; the newest firmware 01.00.1600 is the main path, 01.00.1400 is "somewhere down there"; everything is installed
and activated from Shramko Goggles Link, no site, no manual download. Also: why the first screen asks only for
"Goggles 3". Contract with the analog lead: vault note "Shramko Goggles Link — аналог в программе, канал версий
(договор 13.12)" (signed channel on the `channel` branch of the analog repo, two trusted keys, monotonic serial,
statuses, entries `menu-cli/1` and `oneclick/1`); in the analog repo `docs/goggles-link-contract.md`.

| Item | Done when | Lane |
|---|---|---|
| Analog panel and channel (replaces #301, #344, #299) | spec `171-analog-panel.md`, lane plan `171-lane-analog.md`; panel reads the signed channel, picks the entry by firmware, installs and activates from the program; fake-channel tests (bad signature, rollback, withdrawn, bad zip path, offline cache); goggles-safety adversary PASS; G8 on Goggles 3 01.00.1600: Temporary and Permanent, install and remove, power-off survival, nothing left after remove; 01.00.1400 run by a tester or named "not run" | analog |
| tinkerglass guard vs analog Permanent (sig cae9, A-20261212-0013, A-20261213-0001, -0002) | the answer of the analog lead recorded (does Permanent keep tinkerglass USB mode at power-on; does `end`/`boot-off` give back the stock layout); Goggles Link either ends analog through the package CLI before its own start, with a line to the pilot, or the guard window has one "turn analog off and continue" button; fake USB layout test, no adb call | analog |
| #344 PR (tinkerglass menu inside Goggles Link) | not merged: its `orchestrator/analog_menu.py` and the bundled tinkerglass stay in the analog package; reply thanks the author of the design and links the lane PR | analog |
| First screen names every supported model (owner's question) | spec `171-analog-panel.md` part B: `Profile.support`, one sentence built from PROFILES, Integra `supported`, N3 "found, not supported yet, nothing sent"; 8 locales by template; a test fails if a first-screen key says "Goggles 3" | app |
| sig 7a58 Goggles 2: frames over 56 000 bytes end the stream after a crash scene (1.7.0, A-20261213-0003) | per-frame size cap on the bridge encoder; one automatic restart a Quality step lower; text names the Quality chip, not `--bridge-bitrate-mbps`; high-entropy clip test (largest frame under the limit; NEG: 1.7.0 args go over) | encoder |
| sig c011 colour: too bright, green shows as blue (RTX 5060 Laptop, 1.6.9 and 1.7.0) | the run log records HDR / advanced colour state, capture pixel format and stream colour tags; a notice when HDR is on; colour-bar encode-decode round trip test; no fix claimed before a report with the new log | app, encoder |
| sig c011 fps: 58-71 fps under games, never 100 | ddagrab measured with the bundled ffmpeg on a 120+ Hz screen with a 144 fps source; the 15.6 ms wait found or ruled out | encoder |
| sig 077a: connection lost mid-stream, then "firmware not supported" | replay test of that sequence on the 1.7.1 code; text fixed if it still names the firmware | app |
| I3 spare FFmpeg for old NVIDIA drivers (moved here by the 1.7.0 notes) | probe test with the spare ffmpeg against a fake old-driver error | encoder |
| I8 QSV behind a flag for Integra / Goggles 2 on Intel-only PCs (promised 12.12) | a fake Intel-only card list picks `h264_qsv` with the flag and refuses as today without it | encoder |
| Goggles 3 seen while off, gone when switched on (1.6.9) | the wait text says so and points at the goggles' USB/OTG setting and the cable (fake PnP present then absent) | app |
| Report tool: `pull.py` warns "text addressed to an agent" on 77 of 79 reports | the pattern stops matching our own "DJI Assistant running" line (site repo `tools/reports/pull.py`); a `pull.py digest` command prints sig, version, model, message and last log lines of all open reports | site repo |

### New on GitHub since 12.12 (full table: `171-github-1213.md`)

Lanes so that one file belongs to one lane:
- **native + encoder** (`eyepiece-pc/`, `windows-native/`, `tests/test_native*`): #343, #310, #311, #312, #313, #314,
  then #320 (review owed first: TN000 rebuilt it on 1.7.0 and asked 13.12 00:18), #315 (rebased on #314), #175, #155
  last. Rig A/B for the stream-changing ones (#310-#312, #314, #320).
- **app** (`gui/`, `shramko_goggles_link.py`, `orchestrator/`, `packaging/`): #342 first (do not force-close DJI
  Assistant 2, adversary), #328, #319, #22, #325 (libwdi, adversary), then the analog panel lane. `jsapi.py`,
  `shell.html`, `en.json` and the spec are shared: serial, #342 first.
- **goggles-mods, Mac, host tools**: #172 (adversary, rig A/B), #306, #322, #326, then #339; #327 and #50 held.
- **docs and translations**: #323 (French fix left after #317 closed), #307 (close our #336 as its duplicate),
  #332-#335, #318, #329, #330, #316, #331, #340, #341, #345; one worker registers `es`, `id`, `de`, `it`, `pt-BR` in the
  language list and guard tests. Docs merge before app (README, `fr.json`).
- Ours to fix before anyone reviews: failing checks of #340, #341, #345 (all) and #330, #335 (windows).
- First-run CI approval for first-time authors (#306, #307, #316, #331): after the diff is read in intake.
- Changed since 12.12: #317 closed, #291 merged, #304 closed, #315 windows check fails, #301 conflicting.

## From the lead-38 retro (next train unless the lead takes one now)

- R1 `scripts/stage_check.py` in the repo, from `C:/dev/ggl-wt/lead-tools/stage_check.py`, with a test that it lists
  `tests/test_n3_report.py` for the diff `04a4c49..b6cabf6`. Done: the test is green and NEG OK. Gap to close: an
  f-string text change (`3e20ae5..a49e809`) does not list `tests/test_goggles3_hand_over.py`.
- R2 Machine lock for heavy runs (`scripts/gates.py` G4 and the build): a second heavy run waits, as `.goggles-lock`
  does. Done: two parallel `gates.py` runs, the second prints "waiting".
- R3 A test fails when a start text in `gui/ui/i18n/en.json` or `shramko_goggles_link.py` names one goggles model
  outside data from `device_profiles`.
- R4 `train_intake.py --reports`: program reports grouped by error signature, each group with an issue or task id; a
  G8 failure is matched against the groups before it is called new.
- R5 `scripts/gates.py`: default `--timeout` 3600 s (G4 alone takes about 2150 s; the 900 s default ended G4 with
  rc=124). Then `--timeout` leaves `C:/dev/ggl-wt/ENV.md` and the lead's commands.

## Status

- 12.12.2026: GitHub sweep: 32 open items decided `1.7.1` (19 PRs, 13 issues; the table above), 7 close with the 1.7.0
  release, 15 need information from their reporters. Tool `lead-tools/train_intake.py` (read only).
- 12.12.2026: register written. No task started. Interim tools in `C:/dev/ggl-wt/lead-tools`: `g8_ab.sh` (generalised
  from the 12.12 A/B run, syntax-checked, not run), `skips_vs_base.sh` (fixture-tested), `ffhash.py` (copied from the
  12.12 session). The 1.6.9 release exe is kept in `C:/dev/ggl-wt/builds/build-40a9f92/` (SHA-256 equals the site
  JSON, checked 12.12).
- 13.12.2026: owner brief (analog in the program, first screen) and intake: 79 program reports triaged (lead copy
  `lead-reports/review-38/reports-1213.md` in the vault, private), GitHub since 12.12 in `171-github-1213.md`; register
  rows added above. Analog panel spec r2 and lane plan are being written (`171-analog-panel.md`, `171-lane-analog.md`).
