# Lane 181-train: train-181 merges, gates G3/G4 on the lead's PC (lead 39, 18.12.2026)

Branch `train-181`, worktree `C:/dev/ggl-wt/train-181`, start head `aafb2bcb` (main 1.8.0 + models + mac-analog).
No goggles, read-only on GitHub. Logs: `U:/Temp/goggles-video/181/train/`.

## Checklist

- [x] merge `origin/wip/181-g2-bridge` (8601d660), `--no-ff`, clean: `8cc1af00`
- [x] G3 `start_notice` isolates APPDATA, LOCALAPPDATA, USERPROFILE, HOME and the update check's GitHub fetch:
      `aaed9728` (NEG OK); the one-copy guard of its own name (the owner's program window holds
      `Global\ShramkoGogglesLink-1`): `590ae943` (NEG OK, exit 3 before)
- [x] G4 limit 5400 s (measured 3352 s + 60 %), other gates 900 s, CI `--timeout 2700` unchanged: `5293a8c4` (NEG OK)
- [x] tests: the launcher's one-copy guard is the pytest process's own (`tests/conftest.py`): `23c8d709`; with the
      live window present test_deploy_guard + test_linux_adb_pin + test_instance_guard 99 passed, 1 skipped; NEG OK
      (12 failed before)
- [x] all gates on `23c8d709` (`gates4.log`): G1 G2 G5 G6 LINKS pass; G3 rc 3 (fixed in `590ae943`); G4 2 failed,
      8128 passed, 148 skipped, 3477 s: the known N3 page test (fixed by wip/181-n3-gate) and the boundary below
- [x] G3 on `590ae943` with the live window present: PASS rc 0, 236.3 s (`g3-590.log`); push `train-181`
- [x] pushed `train-181` e1df0fad; merged `origin/wip/181-n3-gate` (aa84d311) clean, shell.html in sync: `39c3a9f9`
- [x] all gates on `39c3a9f9` (`gates5.log`): G3 start_notice refused (DJI Assistant 2 open on this PC: the scene
      read the real process list; fixed in `1a2a6ecc`, NEG OK with a faked DJIBrowser.exe listing); G4 1 failed,
      8159 passed, 148 skipped, 3520 s: the web360 boundary again (14.156 s), set from measurement below
- [x] all gates `--base origin/main` on `3b2e8796` (`gates6.log`): 7 run, 0 failed; G4 8160 passed, 148 skipped,
      3439.5 s; G6 3 notices, all signed off above; push `train-181`

- [x] release.md section 0 before G7: `origin/main` had moved to d2c10e1e (PR #405, README.md only, not in the train):
      merged clean `--no-ff`: `6335de35`, pushed. On `6335de35`: `gates.py --only G1,G2,G5,G6,LINKS --base origin/main`
      5 run, 0 failed (G6 3 notices, the ones signed off below; `gates7-fast.log`); the 24 test files that read README.md:
      519 passed, 43 skipped (`readme-tests.log`). G3 and G4 not run on `6335de35`: a live program window
      (`shramko_goggles_link.py --gui`, another session, goggles lock) runs on this PC; the gates and a live run never
      go together (SKILL.md). Lead: G3 and G4 on `6335de35` once the window is closed.
- [ ] CI on `6335de35`: not green on Windows. `ci.yml` has no `workflow_dispatch` (push to main and pull_request
      only), so draft PR #407 (train-181 into main, no review asked) runs it; `macos.yml` dispatched on train-181 (its
      `app` and `package` jobs skip on pull_request); `native-helper.yml` dispatched.
  - `ci` [50309832604](https://github.com/AndriiShramko/shramko-goggles-link/actions/runs/50309832604):
    `gates (ubuntu-24.04)` success (G4 8080 passed, 222 skipped, 1228.6 s); `gates (windows-2022)` failure: G4 rc 124 at
    CI's `--timeout 2700`, 97 % through the suite in order (the test running then:
    `test_web360_u164q_slow_draw.py::test_not_before_ten_seconds_of_low_rate`); G1 G3 G6 LINKS pass; `dco` skipped (forks only).
  - Cause: the Windows runner's time budget, not a failing test and not this train: the same rc 124 at 2700 s today on
    `main` (run 50289506592) and on `instance-guard-sudo` (50266130195, at 99 %); passing Windows runs today took
    2309 s (50282253368) and 2193 s (50289717215). No fix made: the log shows no hang, and `--timeout 2700` was kept by
    the lead in this train (sign-off below); raising it is the lead's call, from measured runner times. Windows gate logs:
    `U:/Temp/goggles-video/181/train/ci-art-50309832604/`. The push of these notes starts `ci` again on the PR (second
    Windows sample, docs-only change).
  - `macos` dispatch [50310618299](https://github.com/AndriiShramko/shramko-goggles-link/actions/runs/50310618299):
    success (swift; app and package, arm64 and x86_64); on the PR [50309832726](https://github.com/AndriiShramko/shramko-goggles-link/actions/runs/50309832726): swift success.
  - `native-helper` [50309999151](https://github.com/AndriiShramko/shramko-goggles-link/actions/runs/50309999151): success.
- [ ] G7 on `6335de3`: not passed, no candidate. `build_release.sh --check-only`: CHECK-ONLY PASS. Full build: built,
      bundle check ok (ffmpeg.exe = pin, no av*/sw* DLL, adb = `C:/dev/_tools/platform-tools`), then `--selfcheck`
      refused, rc 3: "Shramko Goggles Link is running in another window" (another session's live window,
      `pythonw shramko_goggles_link.py --gui`; closed at 15:41, reopened 15:43:09). No `manifest.json` = no candidate;
      `installer_inventory.py --diff` not run. Attempts: 1 rc 3 (selfcheck), 2 rc 2 (worktree dirty: these notes,
      uncommitted), 3 rc 3 (selfcheck). Attempt 3's exe, not a candidate: SHA-256
      `da9ebea0f5d3356698aaa9deb3951a6af610e8f222dc14ad131b56a759b8bcf4`, 63332175 bytes, with its logs in
      `U:/Temp/goggles-video/181/train/build-6335de3-no-selfcheck/` (moved off C:, so the script can build again).
      Attempt 1's exe had SHA-256 `a5b1e94f…94c4`, 63333338 bytes: the PyInstaller output differs between runs.
      Lead: run `build_release.sh` on the final head with no program window open and a clean worktree.
- [ ] G8 (live goggles check): pending, not this lane: the goggles lock is held by another session.
- [x] Lead decisions 18.12.2026 (same commit as this line):
  - Windows CI limit: no sharding in CI (one pytest process; pytest-xdist is not a dependency), so the limit:
    `ci.yml` Windows `--timeout 4200` (~2780 s + 50 %, the runs named in its comment), step 85 min, job 95 min;
    Linux stays 2700 s / 55 / 65 min, `macos.yml` untouched. Test `tests/test_ci_windows_limit.py`, NEG OK.
  - `--selfcheck` alone runs before the one-copy guard (`main()` in `shramko_goggles_link.py`): no guard, no
    Assistant gate, no `sim_cap_leftover` (an open copy's frame cap is not a leftover); with an N3 mode or
    `--restore-usb` it still takes the guard. Tests in `tests/test_launcher_131.py`: selfcheck beside a running copy
    (NEG OK, rc 3 before) and plain start, `--cli`, `--selfcheck --restore-usb` still rc 3. Updated to the decision:
    `test_int_pr73_order.py` (selfcheck order without the guard), `test_simcaps_put_back.py` (the put back is shown
    on `--restore-usb`; `--selfcheck` leaves the cap). The 51 test files that name selfcheck or the guard: 4 failed
    before these updates, the three files 62 passed after; G1 G5 G6 LINKS pass. G7 waits for the final head (lead).
- [x] merged `origin/wip/181-n3-onebutton` 78bc4f1b (`--no-ff`): `48edbcf9`. One conflict, `main()` in
      `shramko_goggles_link.py`: the train's `--selfcheck` before the guard kept, the branch's `N3_ANALOG_FLAG` added to
      `goggles_modes_first` (so `--selfcheck` with it still takes the guard). The build path is touched
      (`packaging/ShramkoGogglesLink-Setup.spec`): G7 and G8 again on the final head. On `48edbcf9`: G1 G2 G5 G6 LINKS
      5 run, 0 failed (`gates8-fast.log`; G6 4 notices: the three signed off below and `.github/workflows/ci.yml`,
      the lead's Windows-limit decision above); N3, analog and GUI tests plus the selfcheck and CI-limit tests
      (114 files): 2127 passed, 7 skipped (`n3-analog-gui-tests.log`). G3 and G4 not run here (lead). PR #408 closed
      without a comment (same patch as b1f84347, in this branch).
- [x] CI on `7a237ff5` (PR #407), `ci` [50323325687](https://github.com/AndriiShramko/shramko-goggles-link/actions/runs/50323325687):
      green. windows-2022: G1 G3 (227.7 s) G4 G6 LINKS pass, G4 8216 passed, 141 skipped, 2863.1 s (over the old
      2700 s, under the new 4200 s); ubuntu-24.04: G4 8145 passed, 222 skipped, 1224.6 s; `macos` on the PR
      (50323325727, swift): success. The push of this line starts `ci` again on a docs-only commit.
- [x] merged `origin/lane/181-recv` 140ef830 (goggles-to-PC whole-screen tab) into `9365c2dd`, `--no-ff`, clean:
      merge commit `49397b31b2dd35bb4bcda99434d4b4b963df7d99` (tree `47480366`, equal to `git merge-tree`). Not pushed:
      the adversary review of the lane runs in parallel; the lead says when.
- [x] relay: `bash tools/goggles-recv/lvrelay/build.sh` (NDK r26d) on `49397b31`: `dist/ggl_lvrelay` 8392 bytes,
      SHA-256 `2a3f7c1bbb192fd6bef8479ae4d759b70fc3106d9049eaaf9a4694e2e35dfa7e`, matches `RELAY_SHA256` in
      `gui/recv/source.py` (rc 0; `dist/` is git-ignored, the tree stays clean).
- [x] all gates `--base origin/main` on `49397b31` (`gates9-49397b3.log`, per-gate logs `gates9-logs/`), 18:05 to
      19:08, no program window open (only DJI Studio ran): 7 run, 0 failed.

      | gate | result | counts | duration |
      |---|---|---|---|
      | G1 | PASS | duml self-test | 0.1 s |
      | G2 | PASS | 300 frames, no B-frames | 7.1 s |
      | G3 | PASS | window_closed: PC side ok, goggles side ok | 234.7 s |
      | G4 | PASS | 8535 passed, 0 failed, 159 skipped, 1456 subtests passed | 3534.6 s |
      | G5 | PASS | ruff: all checks passed | 0.2 s |
      | G6 | PASS | 0 hard, 5 notices (below) | 1.0 s |
      | LINKS | PASS | 0 missing relative links | 0.9 s |

      G6 notices: four are the ones signed off below and unchanged by this merge (`n3_video0_rx`,
      `scripts/reviewed-binaries.txt`, `scripts/gates.py`, `.github/workflows/ci.yml`); one is new and not signed:
      `.github/workflows/macos.yml` (from the lane, 2161158d and 69a0e1bc, +32/-0): one new step in the `app` job,
      "Goggles-side relay", `timeout-minutes: 20`, `continue-on-error: true`; if the runner has no NDK r26d it installs
      `ndk;26.3.11579264` with the runner's own `sdkmanager` (licences accepted with `yes`; a download from Google's
      repository), then runs `tools/goggles-recv/lvrelay/build.sh` and prints the relay's SHA-256. No new action,
      permission, trigger, secret or `${{ }}` expression; the app is built without the relay when the step fails.
- [ ] G7 on `49397b31`: not built. `build_release.sh C:/dev/ggl-wt/train-181 --check-only` (`g7-check-49397b3.log`,
      55 s): rc 2, "49397b3 is on no branch or tag of origin ... a local-only commit is not built (push it first)";
      every check before it ok (tree clean, `git fsck` clean). No installer, no SHA-256, no `manifest.json`. Next,
      after the lead's push: `--check-only`, then the full build with no program window open; output goes to
      `C:/dev/ggl-wt/builds/build-49397b3/` (`OUTROOT` fixed in the script; past builds there are 61 MB each; the
      temporary export also sits under that folder and its size was not measured).
- Note for the lead: `origin/main` moved to `52c0b482` (PR #406: `README.md`, `tests/test_305_analog_site_note.py`),
  not in the train; `git merge-tree` of it with `49397b31` is clean. Release section 0 merges it before G7.
- [x] Lead decisions 18.12.2026 (after the recv merge): merged `origin/main` 52c0b482 (PR #406) `--no-ff`, clean:
      `3f92464e`; merged `origin/wip/181-i18n-gaps` 201b1138 (22 missing keys in 6 locales, completeness test, step 5
      of the guide) `--no-ff`, clean: `292821d9`. G6 notice 5 (`macos.yml`) signed off by the lead (section below).
      On `292821d9`: `gates.py --only G1,G2,G5,G6,LINKS --base origin/main` 5 run, 0 failed (`gates10-fast-292821d.log`;
      G6 0 hard, 5 notices, all five signed off below); i18n, GUI and recv tests (96 files: `test_*i18n*`, `test_gui_*`,
      `test_*recv*`, `test_rndis*`, `test_305*`, `test_mac_relay_ndk`; list `tests10-files.txt`): 2020 passed,
      16 skipped, 0 failed, 309 s (`tests10-i18n-gui-recv.log`). G3 and G4 not run on this head. Pushed `train-181`;
      CI on PR #407 not awaited. G7 not built (lead): the head changes again with the recv fixes from the adversary
      review.
- [x] G3 on `a8e0bbb7` failed 6 scenes (`g3-a8e0bbb.log`, rc 1): the bench, not the code. The real goggles on this PC
      are in tinkerglass' USB mode, and the tinkerglass guard (top of every `reach_service_mode` round) read the real
      interfaces under tinkerglass' GUID (`tinkerglass_guard._windows_paths`, SetupAPI: 3 with `VID_2CA3&PID_0020`);
      `fake_nodes` hid the real DJI nodes only from the hardware-ID check. 15 of 17 scenes were refused, and the nine
      with no device to check counted that as PASS. Fix in `scripts/simulate_waiting.py` `run_scene` (as 1a2a6ecc did
      for the process list): `_windows_paths` returns no interface during a scene and is put back after; the program
      is unchanged. NEG OK (the six scenes fail on the old file, exit 1; `g3-neg.log`); full G3 with the stub: rc 0,
      234 s, 0 refusals (`g3-stub.log`).
- [x] merged `origin/lane/181-recv` 34a1f11c (review fixes 1-7, 13 commits since 140ef830) `--no-ff`, clean:
      `efa60552bb7ceace568c7f0e5d68439eb2991b20`. Not pushed (lead). Relay rebuilt: SHA-256 `2a3f7c1b…dfa7e`, matches
      the pin. All gates `--base origin/main` on `efa60552` (`gates11-efa6055.log`, per-gate logs `gates11-logs/`),
      21:23 to 22:25: 7 run, 0 failed. G1 PASS 0.1 s; G2 PASS 7.4 s; G3 PASS 235.2 s; G4 PASS 8618 passed, 0 failed,
      159 skipped, 1456 subtests, 3474.1 s; G5 PASS 0.2 s; G6 PASS 0 hard, 5 notices, 1.0 s; LINKS PASS 0.8 s.
      G6: the same five files. `.github/workflows/macos.yml` changed again after notice 5 was signed (581e396c, recv
      fixD, review item 7; now +51/-0 against main): the relay step is required (no `continue-on-error`; no NDK r26d
      or a failed `build.sh` exits 1), and a new step "Negative control - the check fails on an app whose goggles-side
      relay is changed or missing" runs `mac-app/scripts/check_app.sh` on a copy with one byte added to the relay and
      on a copy without it. No new action, permission, trigger, secret or `${{ }}` expression. This is the condition
      of the sign-off below; the lead confirms the new text. G7 waits for the push.
- [x] `origin/main` still 52c0b482 (in the train). Merged `origin/lane/181-recv` 7aa8a211 (re-review fixes: failed
      Start cleanup, consent text; nothing in `.github`, `scripts`, `packaging`, `goggles-mods`) `--no-ff`, clean:
      `f471f3f7a47611dd0f189403f9338827d100c4cf`. Relay `build.sh`: `2a3f7c1b…dfa7e`, matches the pin. All gates
      `--base origin/main` on `f471f3f7` (`gates12-f471f3f.log`, `gates12-logs/`), 22:41 to 23:41: 7 run, 0 failed.
      G1 PASS 0.1 s; G2 PASS 6.8 s; G3 PASS 234.4 s; G4 PASS 8645 passed, 0 failed, 159 skipped, 1456 subtests,
      3316.6 s; G5 PASS 0.1 s; G6 PASS 0 hard, 5 notices (the five signed off below, unchanged), 0.9 s; LINKS PASS
      0.1 s. Pushed `train-181` f471f3f7 (no `[skip ci]`); CI on PR #407 not awaited.
- [x] G7 on `f471f3f7`. C: had 21 GB free (`OUTROOT` is fixed on C:). Build tool gap found and closed first: the
      build is a `git archive` export, `dist/ggl_lvrelay` is git-ignored, so the export had no relay and the spec
      would stop the build. `C:/dev/ggl-wt/lead-tools/build_release.sh` step 7b (new) runs the commit's own
      `tools/goggles-recv/lvrelay/build.sh` in the export under `env -i` with the fixed NDK r26d and refuses unless
      the result is the commit's `RELAY_SHA256`; step 9 refuses unless the bundle holds exactly one `ggl_lvrelay`
      with that SHA-256; the manifest gets `relay.*`. `ffhash.py` lists `ggl_lvrelay` too. Backups:
      `build_release.sh.bak-pre181relay`, `ffhash.py.bak-pre181relay` (25 changed lines; lead: review the tool
      change). Not verified: a negative control of the two new relay checks (no export with a wrong relay was built).
      `--check-only` (`g7-check-f471f3f.log`): CHECK-ONLY PASS, rc 0, 77 s, relay in the export = pin. Full build
      (`g7-build-f471f3f.log`): PASS, rc 0, 155 s; bundle check ok (ffmpeg.exe = pin, no av*/sw* DLL, adb = folder),
      `bundle: ggl_lvrelay = RELAY_SHA256` (entry `goggles-recv\ggl_lvrelay`), selfcheck PASS (3 PASS lines).
      Installer `C:/dev/ggl-wt/builds/build-f471f3f/ShramkoGogglesLink-Setup-1.8.0.exe`, SHA-256
      `4af3c1f8bb0494ea00927574511c6db4ba8e191ee480e8ccae0fef31fc569143`, 63558118 bytes (the 6335de3 test build above: 63332175);
      `C:/dev/ggl-wt/builds/build-f471f3f/manifest.json`, `inventory.json` beside it. `installer_inventory.py --diff`
      against 1.8.0 not run.
      **Version: `__version__` is still '1.8.0'** (no 1.8.1 bump in the train; 1.8.0 had its own commit caba59ff:
      version, release notes, README/STATUS/llms.txt). This exe is a build check of the head, not a 1.8.1 candidate:
      after the bump commit, G7 again on that head.
- [x] Lead accepted the relay steps of `build_release.sh`. NEG of the tool change on the pushed head `6b4bd001`, with
      scratch copies of the script that differ by one line after the relay's `build.sh` (made by
      `U:/Temp/claude/s/655603013387/scratchpad/neg/make_neg.py`), full build mode, not `--check-only`:
      one byte of the relay in the export changed: rc 2, 75 s, "FAIL: the relay built in the export is 2b0bdb54…e423,
      RELAY_SHA256 is 2a3f7c1b…dfa7e" (`g7-neg-byte.log`); the relay removed: rc 2, 81 s, "FAIL: build.sh left no
      dist/ggl_lvrelay in the export" (`g7-neg-missing.log`); both before PyInstaller, no `build-6b4bd00/` and no
      export left. The right-relay run on `6b4bd001` refused at the clean-tree check (the bump was being written,
      `g7-neg-right.log`); the right-relay pass is the G7 on `e0ebb376` below. The bundle check of step 9 has no NEG
      of its own (step 7b stops a wrong relay before it can be bundled).
- [x] Canonical copy: neither `build_release.sh` nor `ffhash.py` lives in the vault (`find .claude`; the skill names
      `C:/dev/ggl-wt/lead-tools/` only), so nothing was committed there. Backups `*.bak-pre181relay` kept.
- [x] Bump to 1.8.1 (`e0ebb376`, signed, as caba59ff did for 1.8.0): `__version__`, README status line and "What
      1.8.1 changes", `docs/STATUS.md`, `llms.txt`, `docs/i18n/README.ko.md`, new `docs/releases/1.8.1.md` (Live
      check: pending; Not verified: the final Goggles → PC build on goggles, everything N3 / Goggles 2 / Mac). No Pi
      bridge for Goggles 2 or Integra is in this train (only research mentions of a Raspberry Pi), none claimed.
      AGENTS.md names no version. The 38 test files that read the version, README, STATUS, llms.txt or the release
      notes: 955 passed, 43 skipped, 0 failed, 132 s (`bump-tests.log`). Gates after the bump (release.md section 1:
      G1, G5, G6, LINKS; plus G2): 5 run, 0 failed (`gates13-bump-fast.log`); G6 6 notices: the five signed off
      below and **`llms.txt` (agent-steering file, the 1.8.1 line): not signed, lead**. G3 and G4 not run on
      `e0ebb376` (it changes the version string and docs only); CI on PR #407 runs G4 on this head. Pushed.
- [x] G7 on `e0ebb376` (C: 21 GB free): `--check-only` CHECK-ONLY PASS, 65 s (`g7-check-e0ebb37.log`); full build
      PASS, rc 0, 126 s (`g7-build-e0ebb37.log`): relay built in the export = `RELAY_SHA256`, bundle ffmpeg = pin, no
      av*/sw* DLL, adb = folder, `bundle: ggl_lvrelay = RELAY_SHA256 2a3f7c1b…dfa7e`, selfcheck PASS.
      Installer `C:/dev/ggl-wt/builds/build-e0ebb37/ShramkoGogglesLink-Setup-1.8.1.exe`, SHA-256
      `a8ad44f8e7e9817e38acc989242c090862874cf5ab0a2418e70cc210d151d007`, 63558113 bytes; manifest
      `C:/dev/ggl-wt/builds/build-e0ebb37/manifest.json` (commit e0ebb376, version 1.8.1, `relay.sha256` and the
      bundled `goggles-recv\ggl_lvrelay` both `2a3f7c1b…dfa7e`). `installer_inventory.py --diff` against 1.8.0 not run.
      G8 not run (no goggles in this lane).
- [ ] CI: `ci` on `a13c7236` (run 50391723750): windows-2022 G4 4 failed, 8605 passed, all four in
      `tests/test_mac_relay_required.py` (from recv fixD 581e396c), rc 127: `mac-app/scripts/check_relay.sh` line 21
      calls `shasum -a 256`, which the Windows runner's bash lacks (this PC's Git Bash has it in
      `/usr/bin/core_perl`, so the local G4 passed). Expected again on `e0ebb376` (run 50405328028, in progress).
      Fix (not made: it changes the head after G7, lead's call): the `sha256sum`-or-`shasum` helper of
      `tools/goggles-recv/lvrelay/build.sh`, then the four tests, G7 again on the new head.
- [x] Lead decision: fixed. `mac-app/scripts/check_relay.sh` hashes with `sha256sum`, else `shasum -a 256`, and with
      neither refuses (exit 1, one ERROR line). `tests/test_mac_relay_required.py`: the tool probe of the skip now
      asks for sed, cut and one of the two; new `test_check_relay_passes_with_only_sha256sum_on_path` and
      `test_check_relay_refuses_with_neither_sha256sum_nor_shasum` run the script under its bash with PATH = a folder
      of wrappers for the named tools only. `test_mac_relay_required.py`, `test_mac_relay_ndk.py`,
      `test_recv_relay_spec.py`: 26 passed. NEG against the old script: both new tests fail, rc 127 "shasum: command
      not found" (the CI failure) at the tests' asserts (`neg-check-relay.log`); `neg_control.py` printed "NEG ERROR:
      the test command did not run" because its guard matches "command not found" in that very failure text; files
      restored. The e0ebb376 installer is superseded by the G7 of the head with this fix.
- [x] On `59c28050` (fix + notes, pushed): G1 G2 G5 G6 LINKS 5 run, 0 failed (`gates14-fast.log`; G6 6 notices, all
      signed off below); relay, version and docs tests (41 files): 981 passed, 43 skipped, 0 failed (`tests14.log`).
      **G7, the 1.8.1 candidate:** `--check-only` PASS 78 s; build PASS rc 0, 124 s (`g7-build-59c2805.log`): relay in
      the export = pin, bundle ffmpeg = pin, no av*/sw* DLL, adb = folder, `bundle: ggl_lvrelay = RELAY_SHA256
      2a3f7c1b…dfa7e`, selfcheck PASS. Installer `C:/dev/ggl-wt/builds/build-59c2805/ShramkoGogglesLink-Setup-1.8.1.exe`,
      SHA-256 `a986ff66587a3c3e2555bb0e52214d696b54c50199f92bf94b1b7ef9f1f8d7c3`, 63557618 bytes; manifest
      `C:/dev/ggl-wt/builds/build-59c2805/manifest.json` (commit 59c28050, 1.8.1, `relay.sha256` and the bundled
      `goggles-recv\ggl_lvrelay` = pin). G3 and G4 after the build (`gates15-g3g4-59c2805.log`, 00:05 to 01:04):
      G3 PASS 234.9 s; G4 PASS 8647 passed, 0 failed, 159 skipped, 1456 subtests, 3299.3 s.
      CI on PR #407: `ci` 50406650929 success (windows-2022 G4 8638 passed, 152 skipped, 2926.0 s; ubuntu-24.04 G4
      8561 passed, 239 skipped, 1381.9 s; dco skipped); `macos` 50406650574 success (swift; `app` and `package` skip
      on pull_request, so the required relay step of the app job has not run in CI on this head: a `macos.yml`
      dispatch on train-181 would run it, a GitHub write this lane did not make). G8: the lead's.
- [x] Lead decision: `macos.yml` dispatched on train-181 (head `a4a70893`, the code of `59c28050`), run
      [50415284116](https://github.com/AndriiShramko/shramko-goggles-link/actions/runs/50415284116): success. swift,
      `package` arm64 and x86_64, `app` arm64 and x86_64 all success. Relay step on both app runners: NDK r26d was not
      on the runner (it had 27.3, 28.2, 29.0), installed `ndk;26.3.11579264` with the runner's sdkmanager, `build.sh`
      printed `ggl_lvrelay sha256 2a3f7c1b…dfa7e`, "matches RELAY_SHA256", same SHA on arm64 and x86_64; check_app:
      "goggles-side relay in the app is the pinned build". NEG steps: signature NEG OK; relay changed NEG OK (sha256
      2eab3105…c032 named); relay missing NEG OK; package jobs' framework-seal NEG OK. Artifacts (GitHub artifact
      sizes): `ShramkoGogglesLink-macOS-app-1.8.1-arm64.zip` 58142897, `ShramkoGogglesLink-macOS-app-1.8.1-x86_64.zip`
      63668096, `ShramkoGogglesLink-macOS-1.8.1-arm64.zip` 42855758, `ShramkoGogglesLink-macOS-1.8.1-x86_64.zip`
      48883186, `mac-shots` 1818415. Log: `macos-dispatch-50415284116.log`. This notes commit is local (not pushed).
- [x] Merged `origin/lane/181-recv` 3ef20ed0 (one commit on top of a4a70893: G8 59c28050 fixes F1 Stop during the
      service-mode step, F2a fallback reason in 14 locales + `run-*-recv.log`, F2b connect-only UDP socket; 28 files,
      `RELAY_SHA256` unchanged) `--no-ff`, clean: `bf89fe24`, the local notes commit 7b1f98d8 kept. Not pushed (lead:
      adversary review of the delta). `docs/releases/1.8.1.md`: the three fixes in plain words, "checked by tests
      only, not yet on the goggles; G8 will check them".
- [x] All gates (default base origin/main) on `447ed710` (3ef20ed0 merge + notes; `gates16-447ed71.log`, 02:56 to
      03:58): 7 run, 0 failed. G1 0.1 s; G2 6.9 s; G3 235.8 s; G4 8672 passed, 0 failed, 159 skipped, 1456 subtests,
      3469.7 s; G5 0.1 s; G6 0 hard, 6 notices (the six signed off below, none new); LINKS 0.1 s. Review of 3ef20ed0:
      FIX.
- [x] Merged `origin/lane/181-recv` aba57bae (review 3ef20ed0 fixes: OTG answer limit 15 s with reason, Stop during
      prompt/detect/find_adb, OTG fallback text, serial masking; `RELAY_SHA256` unchanged) `--no-ff`, clean:
      `ebaafec8`. Early check only: the review of aba57bae is FIX too; full G3/G4 wait for the final recv head
      (lane head on origin is already 607a6495, not merged: the lead names the final head). `docs/releases/1.8.1.md`
      updated to the five points of the lead (two waits Stop cannot cut, 15 s limit, OTG screen, run log, firewall
      not yet checked on the goggles). Not pushed.
- [x] Early check on `cb0ad6a1` (aba57bae merge + notes): G1 G2 G5 G6 LINKS 5 run, 0 failed (`gates17-fast.log`);
      recv, i18n, feedback, winpnp tests (32 files): 635 passed, 12 skipped (`tests17.log`).
- [x] SHIP of the recv review at 7861a8b7: merged `origin/lane/181-recv` 7861a8b7 (607a6495 + 7861a8b7: silent goggles
      named as switched off, only charging after `SILENT_HINT_S` = 25 s, no OTG path and no prompt then; Mac texts EN
      and DE; Stop-before-prompt test; scrubber; no gate file touched, `RELAY_SHA256` unchanged) `--no-ff`, clean:
      `19cbe5eb`. `docs/releases/1.8.1.md`: the switched-off goggles point.
- [x] Gates on `9dba3082` (merge + notes): 7 run, 0 failed (`gates18-9dba308.log`). G3 PASS 235.0 s; G4 8747 passed,
      159 skipped, 3377.6 s; G6 0 hard, 6 notice, the same six as signed (no diff in those files since `a4a70893`).
      Pushed `origin/train-181` = `9dba3082` (no `[skip ci]`). `macos` dispatch run 50443326725; `macos` on the PR
      50443324966 success; `ci` 50443325114 was still running at the time of writing.
- [x] G7 on `9dba3082`: relay `build.sh` = `RELAY_SHA256`; check-only rc 0 (`g7-9dba308-check.log`); build rc 0
      (`g7-9dba308-build.log`). `C:/dev/ggl-wt/builds/build-9dba308/ShramkoGogglesLink-Setup-1.8.1.exe`, SHA-256
      `cf4261a1590e5c8e2fa0a5ccb6bf5b8865af00c0862c1d314653782753950ef5`, 63576616 bytes; manifest version 1.8.1,
      commit `9dba3082`, bundled `ggl_lvrelay` = `RELAY_SHA256` (NDK r26d).
- [x] Release prep, nothing published: `docs/releases/1.8.1.md` Live check from G8 on `cf4261a1` (G8 PASS items,
      Integra A/B 9+9 +0.5 %), Not verified (OTG with replies, Mac and Linux on goggles, other graphics cards, the
      items other lanes still run), Known problems (Record during Album playback, low frame rate B-006 / #77, delay
      and stutters B-048, AMD #36); `docs/wip/181-g8.md` masked G8 summary naming the SHA. Doc-reading tests (31
      files): 754 passed, 43 skipped. macOS artifacts of 50443326725 downloaded to `build-9dba308/mac/`
      (`build_info.txt` names `9dba308`).
- [ ] Before the release: G8-13, the Analog FPV panel buttons, the main simulator scenario and A-UX (other lanes);
      the notes' "Still running" line changes when they pass. Site: `tools/goggles/notes/1.8.0-lacks.json` does not
      exist yet. Mac package on the site only after a tester's "works on goggles" for these files.

## Lead sign-off (G6 notices)

G6 (`scripts/scan_injection.py`) prints a notice for a changed gate file and reads no sign-off; the lead's sign-off
is recorded here, as in `docs/wip/180-train-tests.md`.

- `scripts/gates.py` (`5293a8c4`): accepted by the lead 18.12.2026 (lead 39): G4's own limit 5400 s is the measured
  3352 s full-suite run on the lead's PC plus 60 %; the other gates stay at 900 s and CI's `--timeout 2700` is unchanged.
- `goggles-mods/dist-n3-video0/n3_video0_rx` (SHA-256 `ae4ce595…49eb`, matches the file) and its line in
  `scripts/reviewed-binaries.txt` (from wip/181-n3-gate): accepted by the lead 18.12.2026: rebuilt byte for byte from
  its source in `src/` with NDK r26b (`build.sh`); the lead signed the entry on the n3-gate branch.
- `tests/test_web360_fix20a.py` limit 20 s (`3b2e8796`): accepted by the lead 18.12.2026: set from the measured
  14.16 s under the full suite plus 40 %, NEG OK (a start that ignores stop takes 26.5 s and fails).

- G6 notice 4 (ci.yml, injection-scan): lead 39 signed off 18.12. Windows-only limit raise from measured runs: job timeout 65→95 min and step timeout 55→85 min via ${{ matrix.os == 'windows-2022' && … || … }} (reads only our matrix, no event input); in the existing test script limit=2700 by default, limit=4200 on Windows, --timeout "$limit". No new steps, actions, permissions, triggers, secrets or run: keys; ci.yml only, +6/−4.
- G6 notice 5 (.github/workflows/macos.yml, +32/-0, from lane/181-recv): lead 39 signed off 18.12. One step "Goggles-side relay" in the app job: NDK r26d (fixed version) via the runner's own sdkmanager from Google's official repository, build.sh, prints the relay SHA-256; 20 min limit. No new actions, permissions, triggers, secrets or ${{ }} expressions. Condition: the Mac app must not ship without a relay matching the pin — that check is being fixed in the recv lane.
- G6 notice 5 updated (macos.yml +51/-0 after recv fix 581e396c): lead 39 signed off 18.12. The relay step is now required and fails the app job without a relay matching RELAY_SHA256. A new NEG step checks that check_app.sh rejects an app with a changed or missing relay. This is the condition of the first sign-off. No new actions, permissions, triggers, secrets or ${{ }} expressions.
  Checked before the line was added: `git diff a8e0bbb7 efa60552` touches no other G6-notice file (ci.yml, gates.py,
  reviewed-binaries.txt, n3_video0_rx unchanged); macos.yml there +26/-7, against main +51/-0, two named steps
  (the relay step, the NEG step), no `uses:`, `permissions`, trigger, `secrets` or `${{ }}` in the added lines.
- G6 notice 6 (llms.txt): lead 39 signed off 18.12. Only the version line 1.8.0→1.8.1.
  Checked before the line was added: `git diff origin/main...HEAD -- llms.txt` is +1/-0, the one new line
  "Version 1.8.1" (release-notes link and summary) above the kept 1.8.0 line; nothing else in the file changed.

## Known boundary

- `tests/test_web360_fix20a.py::test_m1_stop_during_launch_leaves_no_browser`: load-sensitive boundary. Under the
  full suite on `23c8d709` the launch-stop took exactly 14.0 s against `assert took < 14.0`; alone it passes (1 passed,
  34 s). If it fails again in the final run: measure its real launch-stop time under full-suite load and set the
  limit from that with a margin, with a negative control; never loosen it blindly.
  Done after it failed again (14.156 s): measured alone 13.30, 13.44, 13.44, 13.11 s (probe plugin: nearly all in
  Browser.close, 2 PowerShell process lists ~3.2 s, 2 taskkill ~2.8 s; not load-made, this PC's close path), under
  the full suite 14.00 and 14.16 s. Limit 20 s (14.16 + 40 %), stop(timeout=60) so the limit decides, not the 15 s
  join. NEG OK: with the browser start ignoring stop (mutation) the stop took 26.5 s and the test failed.

## Cost notes

- Most turns: three course changes during one ~60 min gate run (a new merge, the flaky tests, the G3 guard); each
  forced a new full run. Cheaper: check for a live program window (`Global\ShramkoGogglesLink-1`) before the first
  gate run, and give a train its lane notes file at the start.
- CI and G7 stage: most turns were 3-minute waits for the 45-minute Windows CI and two G7 builds lost to the live
  program window and the dirty notes file. Cheaper: build G7 only when no program window runs (check the process
  list first) and keep lane notes uncommitted outside the worktree until the build ends; `ci.yml` with
  `workflow_dispatch` (or a standing draft PR per train) would start CI without a PR step.
- Lead decisions + n3-onebutton stage: most turns again were 3-minute waits on the ~55-minute Windows CI (now ~48 min
  of G4 alone). Cheaper: a waiter that blocks until the run ends and wakes the worker once (Monitor tool), instead of
  a reply per 3 minutes.
- recv merge + gates stage: 18 of ~35 turns were 3-minute polls of the 59-minute G4 (foreground commands are moved
  to the background after 180 s), and G7 could not run because the merge is held local. Cheaper: start G7's
  `--check-only` before the gates to learn of the origin rule at once, and let the push and the gates go in one order
  the lead fixes in advance (push to a scratch branch on origin would let G7 build without touching `train-181`).
- G3 bench fix + second recv merge: again ~20 turns of 3-minute polls of G4 (58 min). The G3 cause took 3 turns once
  the scene runner and the guard's `detect()` were read side by side. Cheaper: a gate scene runner that replaces
  every reader of the real PC state (process list, USB nodes, SetupAPI interfaces) in one place.
- Final merge + G7: again ~20 polls of G4 (55 min); the build itself took 3 turns. The relay gap in the export and
  the missing version bump were found only by reading `build_release.sh` and the check-only line. Cheaper: a lane
  that adds a build input outside git names the release tool's step for it in its done-when, and the train plan
  lists the version bump as a step before G7.
- NEG + bump + G7: most turns went to collecting the lanes' facts for the release notes (six lane files read by
  slices). Cheaper: each lane writes its two release-note lines (what is new, what is not verified) at the top of
  its notes file. One NEG run was lost because the bump was written while it ran (clean-tree check).
- SHIP 7861a8b7: most turns went to waiting for G4 (about 56 min, about 20 polls at 176 s each). Cheaper: one
  background waiter that ends when the log has its end line, with no progress polls. G7 check-only cost one extra
  turn: build_release.sh needs the worktree path as its first argument.
- Release prep: most turns went to waiting for `gh run download` (about 10 minutes per macOS artifact, one after
  another). Cheaper: start the four downloads in parallel in the background as the first step.
