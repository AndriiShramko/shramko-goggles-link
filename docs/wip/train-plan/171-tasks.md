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

## Status

- 12.12.2026: register written. No task started. Interim tools in `C:/dev/ggl-wt/lead-tools`: `g8_ab.sh` (generalised
  from the 12.12 A/B run, syntax-checked, not run), `skips_vs_base.sh` (fixture-tested), `ffhash.py` (copied from the
  12.12 session). The 1.6.9 release exe is kept in `C:/dev/ggl-wt/builds/build-40a9f92/` (SHA-256 equals the site
  JSON, checked 12.12).
