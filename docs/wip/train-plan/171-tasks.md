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
| PR #301 analog receiver button (ours), #302 its follow-ups | CI green, review, merged; each #302 follow-up done or moved with a reason | analog |
| PR #299 analog module design (#298) | the author's update re-read against our 12.12 list; the design part lands, or the exact remaining changes are posted | analog |
| PR #308 site note (#305), #305 site button | reviewed with #301; after #301 is released the site has the button; #308 merged or answered | analog |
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

## Status

- 12.12.2026: GitHub sweep: 32 open items decided `1.7.1` (19 PRs, 13 issues; the table above), 7 close with the 1.7.0
  release, 15 need information from their reporters. Tool `lead-tools/train_intake.py` (read only).
- 12.12.2026: register written. No task started. Interim tools in `C:/dev/ggl-wt/lead-tools`: `g8_ab.sh` (generalised
  from the 12.12 A/B run, syntax-checked, not run), `skips_vs_base.sh` (fixture-tested), `ffhash.py` (copied from the
  12.12 session). The 1.6.9 release exe is kept in `C:/dev/ggl-wt/builds/build-40a9f92/` (SHA-256 equals the site
  JSON, checked 12.12).
