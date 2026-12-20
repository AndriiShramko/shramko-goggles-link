# Release 1.8.3 (train-183)

Worktree `C:/dev/ggl-wt/train-183`, branch `train-183` from origin/main 09f0629f (the 1.8.2 merge). Contents:
`lane/183-stopfix` head 3e00cc83 (adversary SHIP): 3b Stop after a reconnect, R1 honest stop result, 5c safe order
after Analog Try, small stop-path items, load-robust watchdog test. Facts from `docs/wip/183-stopfix.md`. No app,
launcher, goggles, adb or USB in this run.

## Status

- [x] 1. Worktree `train-183` from origin/main 09f0629f.
- [x] 2. `git merge --no-ff 3e00cc83` (merge 023387cf): clean, no conflicts.
- [x] 3. Version commit: `__version__ = '1.8.3'`; docs/STATUS.md (line 3, `## What 1.8.3 changes`, the three 1.8.2
  known problems moved to "Fixed in 1.8.3, pending live check"), README.md (status line, `## What 1.8.3 changes`),
  docs/i18n/README.ko.md status line, llms.txt (Version 1.8.3 line), AGENTS.md (current version + stop verdict rule),
  docs/releases/1.8.3.md, this file. Checks: test_start_notice 12 passed; `-k "version or status or readme or llms or agents or release or docs
  or links"` 290 passed, 5 skipped, 8893 deselected; `gates.py --only LINKS` PASS, 0 missing relative links.
- [x] 4. Push `train-183` (plain), draft PR #423.
- [ ] 5. CI on the head: `gates (windows-2022)` and `gates (ubuntu-24.04)` completed success.
  **RED on 33cbf22f (stopped here).** `gates (ubuntu-24.04)`: G4 FAIL, 1 failed, 8940 passed, 241 skipped:
  `tests/test_watchdog_sh.py::test_harness_total_cap_fails_a_run_the_tick_limit_does_not_end` -
  `FileNotFoundError: 'taskkill'`. Cause: the lane's total-cap kill in `tests/watchdog_harness.py:227` calls Windows
  `taskkill`, which Linux does not have (from 183-stopfix review round 3, 380a9f6e follow-up). G1, G2, G6, LINKS
  passed on ubuntu. `gates (windows-2022)`: completed success. Fix belongs to the lane
  (kill the process group / `p.kill()` off Windows), then a new head and CI.
  Local full gates were started in parallel under the lock (G1 PASS, G2 PASS, G3 PASS 235 s) and ended by this
  worker during G4 when CI went red; lock released. G4 counts, base gates and G7: not run (CI red).
- [x] 5b. Lane fixed the POSIX kill (2de59f04: own process group + SIGKILL on POSIX, taskkill on Windows). Merge
  4684c0db, pushed. CI on 4684c0db: `gates (ubuntu-24.04)` success (G4 8944 passed, 241 skipped: the formerly failing
  total-cap test now passes on ubuntu, +3 new kill_tree tests, skips unchanged), `gates (windows-2022)` success.
- [x] 6. Under the lock (16:16-17:29, owner file; gsfpv runs left alone), head 4684c0db. Full `gates.py`: G1, G2,
  G3 (237 s), G5, G6, LINKS PASS; G4 FAIL under load: 2 failed, 9068 passed, 114 skipped in 3872 s.
  The two failures, `test_simcaps_put_back::test_the_helper_waits_for_a_process_whose_name_only_starts_with_the_sims`
  and `test_web360_fix20a::test_m1_stop_during_launch_leaves_no_browser` (took 20.56 s, limit 20), touch no file of
  this train; rerun alone after the build: 2 passed in 57 s, so they fail only under load. Against 1.8.2 (9004 passed,
  159 skipped): 9070 run (+66), 114 skipped (-45), 9184 collected (+21, the lane's new tests); the cause of the fewer
  skips is not checked (environment-dependent skips). `--only G1,G5,G6,LINKS --base origin/main`: 4 run, 0 failed.
- [x] 7. G7: `build_release.sh --check-only` PASS (4684c0d, 1.8.3). Build PASS: `C:/dev/ggl-wt/builds/build-4684c0d/
  ShramkoGogglesLink-Setup-1.8.3.exe`, 63,606,788 bytes, SHA-256
  01e42301e679fb751087eb97dfa8a58a720c8353fc887ababb7a023219018f49; selfcheck PASS (3 PASS lines, bundled ffmpeg
  with h264_nvenc, h264_amf, h264_qsv, libx264). Inventory diff build-7adef91 -> build-4684c0d (run on each build's
  `inventory.json`: the tool takes an exe or JSON, the folders gave PermissionError): 21 lines, all explained.
  Changed: modules `gui.stream`, `deploy_goggles3` (lane aa7a1935, 61822395), `shramko_goggles_link` (lane + version
  d79e1f57, 8e9aec2c), entries `shramko_goggles_link`, `gui/ui/shell.html` and the 14 `gui/ui/i18n/*.json` (61822395,
  key `py.stream.stop_unconfirmed`), the PYZ container that holds those modules, `base_library.zip` order/metadata
  only (members identical). Nothing added or removed. `git diff 7adef917 HEAD` outside docs and tests: exactly these
  18 files.
- [ ] 6. Full gates under `C:/dev/.goggles-lock`: `gates.py` (G1-G6, LINKS), then `--only G1,G5,G6,LINKS --base
  origin/main`. G4 against 1.8.2: 9004 passed, 159 skipped.
- [ ] 7. G7: build_release.sh `--check-only`, real build, selfcheck, installer_inventory diff against build-7adef91.
- [x] 8. Lock released (owner file and folder removed by this worker, no other process touched), Status updated,
  pushed. Logs: `C:/dev/ggl-wt/logs-183/`. Second run: the script's trap released the lock at 17:28:56.

## Release run (lead decision after G8 PASS on 4684c0db, release.md §0-§4a)

- [x] R1. Docs-only commit: `docs/wip/183-g8.md` (masked G8 summary, SHA 01e42301...8f49 = `manifest.json`),
  known problems in docs/releases/1.8.3.md and docs/STATUS.md (power-cycle half of the permissive memory, Integra
  3+3 pending), "pending live check" replaced in README.md and llms.txt. test_start_notice 12 passed; docs tests
  293 passed, 2 skipped; `--only G1,G5,G6,LINKS --base origin/main` 4 run, 0 failed. CI: see R2.
- [x] R2. CI on 4334cecf: both runners completed success. PR #423 ready, `gh pr merge 423 --merge --admin` (reason in
  the merge commit body, no comment): merge 732d3c0f. `git diff --quiet 4684c0db origin/main` minus tests, docs,
  windows-native, README, llms.txt, AGENTS.md: equal (code = installer).
- [x] R3. Annotated tag v1.8.3 on 732d3c0f; GitHub release https://github.com/AndriiShramko/shramko-goggles-link/releases/tag/v1.8.3
  (notes + Issues and pull requests + People, 0 assets, latest). No issue closed (none linked in the PR body).
- [x] R4. Site release 0.6.26 (live /release.json); set_release 1.8.3, lacks 1.8.2 (4 languages, 268-294 chars),
  check, build (Node 22.12), backup room, sync-files, sync-api, dist. verify-live --only=gate 321/321 PASS (form
  download of 1.8.3: 63606788 B, SHA-256 01e42301...8f49 = exe = api = G8), outside check ALL PASS, form_health 60
  PASS (0 answers other than 200). Site commit bcc9589 pushed.
- [x] R5. Feed 443f14a5 on update-feed: serial 23, latest 1.8.3, safety false; update_feed_check OK. Read back: Pages 23,
  raw 23, jsDelivr 22 at first then 23 after a cache purge. community.json rebuilt (71 people), valid, unchanged:
  raw and jsDelivr equal the local file.
- [x] R6. §5 not done here (lane-worker): list with facts returned to the lead. Open follow-ups: Integra A/B 3+3,
  the power-cycle half of the permissive memory.

## Cost notes

- train-183 worker: most turns went to waiting (foreground sleeps are moved to background after 180 s, so each CI or
  gates poll is a turn); a Monitor-style wait or one notification per finished stage would cut about 15 turns. The
  ubuntu-only failure would have been caught before the train by running the lane's new harness test on Linux (or a
  grep for `taskkill` in tests without a platform guard).
- train-183 second run: again the waiting (G4 under load took 65 min against 22 on CI) cost about 20 poll turns;
  starting gates in parallel with CI saved wall time. The inventory command in the brief passes build folders, but
  the tool needs the exe or `inventory.json`: name the files in the brief.
- train-183 release run: most turns went to polling CI (about 50 min for windows) and the site's verify-live (51 min
  over every version's file); a single background chain that ends with one summary line per step, plus one notification,
  would cut about 25 poll turns.
