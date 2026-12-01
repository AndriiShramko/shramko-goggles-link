# M-A macOS package: build and self-check on GitHub-hosted macOS runners

Branch `m-a-build-ci` from `main` after 1.3.0 is merged and the macOS capture intake (PR #13 as the
base, SGLF framing from PR #12, lifecycle parts of PR #11; decision of 2026-12-01 in the PR intake
journal) has landed in `main`. Read `00-common.md` first (train M contracts 11-13).
Train M runs parallel to trains 2-5 because its files are different. Nobody on the team has a Mac: this
lane's CI is our own check, and the testers loop (m-c) is the only check on real goggles.

## What exists (origin/main, 2026-12-01)

| What | Where |
|---|---|
| Native capture helper (ScreenCaptureKit + VideoToolbox, SGLF records), author JF-Belanger | `macos-native/sgl-capture.swift`, `build.sh` (swiftc, target `<arch>-apple-macos13.0`), `bench.sh` |
| Stream validator from PR #11 (jonkers71), strict mode under `--rewritten` | `macos-native/validate.py`; `tests/test_validate_stream.py` |
| SGLF / FLV demux | `eyepiece-pc/flvdemux.py` `NativeDemuxer` (104); `tests/test_flvdemux.py` |
| Mac port of PR #8 (deanpayne-rgb): own launcher, menubar app, venv setup via Homebrew | `mac/goggles_link_mac.py` `main` (76), `mac/menubar_app.py`, `mac/setup.sh`, `mac/selftest_mac.sh`, `mac/Goggles.app` (a shell script that runs the repo's `.venv-gui`; not a package) |
| Sender capture choice on darwin | `eyepiece-pc/eyepiece_pc.py` `CAPTURES` (48: `avfoundation`), `encoder_command` (avfoundation branch ~140); the PR #13 integration adds `sck` |
| Common launcher with the train-1 guards (device profiles, first-run consent, notices, stop hook) | `shramko_goggles_link.py` |
| CI today | `.github/workflows/ci.yml`: matrix `ubuntu-24.04`, `windows-2022`, gates G1-G4, G6 |

Safety finding for this lane: `mac/goggles_link_mac.py` calls `goggles_usb` and `deploy_goggles3`
directly and skips the launcher's device-profile gate, first-run consent and stop hook. The package must
start the common launcher, never `goggles_link_mac.py`; that file stays a developer tool marked so in
`mac/README.md`, or calls the launcher (stage 2).

## Stages

1. **Workflow** (by spec). New `.github/workflows/macos.yml` (own file: `ci.yml` is not touched),
   triggers: pull requests touching `mac/**`, `macos-native/**`, `eyepiece-pc/**`, `orchestrator/**`,
   `shramko_goggles_link.py`, `packaging/macos/**`; manual `workflow_dispatch` with input `rc` (makes a
   release candidate). Jobs per arch: `arm64` on `macos-14` (or the current arm64 label), `x86_64` on the
   newest Intel label GitHub still offers; if none is offered, build x86_64 on arm64 with
   `-target x86_64-apple-macos13.0` and PyInstaller `--target-arch x86_64`, and mark its self-check
   "ran under Rosetta" (or "not run" if Rosetta is absent on the image). Pinned actions by commit SHA,
   `permissions: contents: read`, no secrets used, no `curl | sh`.
   Ready: `actionlint` clean (run in the job); a planted `curl ... | sh` line in a copy of the workflow
   makes G6 (`scan_injection.py`) report it (fixture test in `tests/test_workflow_rules.py`).
2. **One entry point** (think). The package runs `shramko_goggles_link.py` (all train-1 guards,
   `notices`, `--uninstall`, `--selfcheck`) with the macOS USB layer (`goggles_usb` via libusb, `macusb`
   from PR #12 when the intake has landed it). Decide whether `mac/goggles_link_mac.py` becomes a thin
   wrapper that calls the launcher or is retired to a dev tool; the menubar app (`menubar_app.py`)
   starts the launcher as a child process and shows its lines. Write the decision here.
   Ready: `tests/test_mac_entry.py` (runs on every OS, imports only): the package's entry module calls
   the launcher's main with the first-run consent and device-profile gate in its path (a fake
   device_profiles that refuses -> nothing deployed); fails if the entry calls `deploy_goggles3` itself.
3. **Package** (by spec). New `packaging/macos/ShramkoGogglesLink-mac.spec` (PyInstaller, `.app`
   bundle, `CFBundleIdentifier` `eu.flyreelstudio.shramko.goggles`, `CFBundleShortVersionString` = the
   macOS package version, `NSScreenCaptureUsageDescription` text), bundled: Python, pyusb, libusb dylib,
   `sgl-capture` built by `macos-native/build.sh` for the job's arch, ffmpeg and adb as pinned
   downloads (URL + SHA-256 in `packaging/macos/deps.lock`, a mismatch fails the job), the receiver files
   checked against `goggles-mods/dist/SHA256SUMS.txt`, `packaging/licenses/**` plus the ffmpeg and adb
   licences for the macOS builds. Ad-hoc signature (`codesign -s -`, needed for arm64 binaries to start);
   no Apple Developer ID (owner decision pending, default unsigned). Archive with `ditto -c -k
   --keepParent` (keeps the signature): `ShramkoGogglesLink-macOS-<version>-<arch>.zip`. The job writes
   `rc-manifest.json`: file name, bytes, SHA-256, package version, core version and commit, runner image
   name and version, Xcode and Swift versions, ffmpeg and adb versions with their SHA-256.
   Ready: `tests/test_mac_package_name.py`: name and manifest built from a version and an arch; a
   version not matching `<major>.<minor>.<patch>` is refused, and a candidate number never appears in
   the zip name; `deps.lock` entries all have a 64-hex SHA-256.
4. **Self-check on the runner** (by spec). On the built `.app`, not on the source tree:
   `--version` (prints `Shramko Goggles Link macOS <pkg version> (core <core version>, <commit>)`),
   `--selfcheck` (no device: exit code for "no goggles" = 3, distinct from failure), the unit tests
   (G4) and G1, G3 from the source tree, G2 sender self-test with the bundled ffmpeg on the test source:
   `--encoder h264_videotoolbox` and, separately, `libx264`; `sgl-capture --check-options` (option
   parsing only); `macos-native/validate.py` on a committed recorded SGLF stream; `codesign --verify`;
   `spctl --assess` result recorded (expected: rejected, unsigned); quarantine simulation: `xattr -w
   com.apple.quarantine` on a copy and record what `spctl` says. All outputs uploaded as the job's log
   artifact.
   Ready: the job fails if any of those fails, except `h264_videotoolbox` on a runner without a hardware
   encoder (VMs may lack it): then the line says `videotoolbox: not available on this runner` and the
   release candidate's notes list it under "not checked by CI".
5. **Release candidate artifact** (by spec, contract 12). `workflow_dispatch rc=true version=<x.y.z>`
   on a commit of `main`: the package carries the final version `<x.y.z>` inside (so the tested file is
   the published file, m-c stage 4); the candidate number (run number) is only in the artifact name
   `rc-macos-<x.y.z>-<n>` and in the manifest field `candidate`. Two zips and their manifests,
   retention 30 days. The job summary prints the SHA-256 of each zip (testers compare
   it) and the m-c report link. No GitHub release, no tag, no upload anywhere else.
   Ready: a dry run on a fork or on a branch of this repo by the lead (pushing is lead-only) produces
   the artifact; the summary SHA-256 equals `shasum -a 256` of the downloaded zip (lead checks on Windows
   with `certutil -hashfile`).
6. **macOS user text** (by spec). `mac/README.md` "Install the package" (download from the site, unzip,
   first open: on macOS 15 and newer Control-click > Open no longer bypasses the warning; System
   Settings > Privacy & Security > Open Anyway; Screen Recording permission for the app; what to do when
   the permission was denied), and "Build it yourself" (`setup.sh` path kept for developers). The site
   page (m-b) links this text.
   Ready: `tests/test_mac_readme.py`: the README names the exact package name pattern and the
   Privacy & Security path; fails if it tells users to run `sudo` or `curl | sh`.

## What the hosted runners cannot check, and who checks it

| Not checkable on a GitHub-hosted macOS runner | Why | Who checks |
|---|---|---|
| Screen capture of a real desktop (ScreenCaptureKit, avfoundation) | needs the user's Screen Recording permission (TCC); a hosted VM has no prompt to answer | m-c testers, report item "picture in the goggles" |
| Goggles over USB: identity, deploy, stream, `--uninstall`, stop hook | no USB devices on hosted runners | m-c testers with Goggles 3 |
| VideoToolbox hardware encoder output the goggles accept (firmware 01.00.1300/1500/1600) | runner may have no hardware encoder; no goggles decoder | m-c testers; `validate.py` on their recorded stream |
| Low-latency rate control default (on in PR #13, off in PR #12; field data conflict) | needs real M-series Macs | A/B with `bench.sh` by kot-ezhva (M4) and JF-Belanger (M4 Pro), m-c |
| Gatekeeper first open of the unsigned app on a fresh user account | runner is not a fresh, quarantined user download | m-c testers, report item "first open" |
| Menubar app behaviour, sleep/wake, display off, lid closed | no logged-in GUI session | m-c testers |
| Colours (VUI range) in the goggles | no goggles | m-c testers (kot-ezhva asked for it) |
| x86_64 package on a real Intel Mac | possibly no Intel runner; Rosetta is not a real Intel Mac | m-c tester with an Intel Mac, else "arm64 only" on the site |

## Negative control

`python -X utf8 "$HOME/.claude/skills/limit-safe-work/scripts/neg_control.py" --repo C:/dev/shramko-goggles-link --ref <M base> --files mac/goggles_link_mac.py -- python -X utf8 -m pytest -q tests/test_mac_entry.py`
must print `NEG OK` (the base entry deploys without the gate). New packaging modules: import failure on
the base plus the behaviour assertion named in the stage.

## Live gate items

No live goggles run by the team (no Mac). The gate of this lane is the green `macos.yml` run on the
release candidate commit, with the job summary and manifest attached to the m-c tester request.

## Needs the owner or a contributor

- Owner: Apple Developer ID and notarization (99 USD a year): default unsigned + the README text.
- Contributors: the testers (m-c). PR #12's `notarize_and_dmg.command` waits for the owner's decision.

## Status
- [ ] 1 workflow  - [ ] 2 one entry point  - [ ] 3 package  - [ ] 4 self-check  - [ ] 5 RC artifact  - [ ] 6 user text

## Cost notes
