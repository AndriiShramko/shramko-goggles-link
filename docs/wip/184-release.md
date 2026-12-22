# Release 1.8.4 (train-184)

Worktree `C:/dev/ggl-wt/train-184`, branch `train-184` from origin/main 732d3c0f (the 1.8.3 merge). Contents:
`lane/184-fixes` head 2f124166 (B-083 report serial mask, B-075 step 2 without a driver, B-081 foreign adb, B-070
analog request, B-020 N3 beta line; three adversary rounds, SHIP; facts in `docs/wip/184-fixes.md`) and
`lane/184-prs` head f019225c (12 PRs of 6 people with authorship kept, adversary CLEAN: #418 #419 #421 #422
Mative21, #403 #404 Canaill51, #409 suhanoves, #416 shahemtiaj, #411 ayoobekerja8-sys, #412 #413 #414 jonkers71).
Template: `docs/wip/183-release.md` on origin/train-183. No launcher run against goggles in this run.

## Status

- [x] 1. Worktree `train-184` from origin/main 732d3c0f.
- [x] 2. `git merge --no-ff 2f124166` (merge 9cd0b6ca) and `git merge --no-ff f019225c` (merge 76eb838b): both clean,
  no conflicts.
- [x] 3. Version commit: `__version__ = '1.8.4'`; docs/STATUS.md (line 3, `## What 1.8.4 changes`), README.md (status
  line, `## What 1.8.4 changes`), docs/i18n/README.ko.md status line, llms.txt (Version 1.8.4 line), AGENTS.md
  (current version), docs/releases/1.8.4.md (fixes, Thanks with the 12 PRs by login, Not verified, known problems
  carried from 1.8.3), this file. No latency ms numbers added. Checks: test_start_notice 12 passed; `-k "version or
  status or readme or llms or agents or release or docs or links"` 313 passed, 6 skipped, 8978 deselected;
  `gates.py --only LINKS` PASS, 0 missing relative links.
- [x] 4. Push `train-184` (plain), draft PR #424 "Release 1.8.4" (body: lanes, PRs, attribution line; no comment).
  CI poll: `C:/dev/ggl-wt/logs-184/ci_poll.sh` (every 5 min, log `ci.log`, result `ci-result.txt`). Local chain:
  `C:/dev/ggl-wt/logs-184/chain.sh` (waits for the lock, full gates, base gates, G7 after CI green, inventory diff,
  reruns of G4 failures alone, releases the lock; summary `summary-<head>.txt`). No commit in this worktree while
  the chain runs, so gates and build see the same head.
- [x] 5. CI on f8b4511a (workflow `ci`, run 50687064335): `gates (ubuntu-24.04)` success (G4 9061 passed, 241
  skipped), `gates (windows-2022)` success (G4 9126 passed, 155 skipped); `macos` workflow success. The first CI poll
  asked the wrong repository (`gh` without `-R` from a folder outside the repo); killed it (my own process only) and
  restarted with `-R`, no result was written by it.
- [x] 6. Under the lock (23:14:18-00:27:23, holder.txt + owner `holder=train-184-gates`, free when asked, waited 0 s;
  gsfpv runs and other processes left alone), head f8b4511a. Full `gates.py`: G1, G2, G3 (235 s), G5, G6, LINKS PASS;
  G4 FAIL under load: 1 failed, 9134 passed, 162 skipped (1456 subtests passed) in 3839 s. The failure,
  `test_web360_fixd9_player_error::test_page_that_stops_answering_said_once` (the stall line did not come within 16 s),
  touches no file of this train; rerun alone after the build: 1 passed in 40 s, so it fails only under load. The two
  load-only failures of 1.8.3 (`test_simcaps_put_back`, `test_web360_fix20a`) passed in this run. Against 1.8.3 (9068
  passed, 114 skipped, 2 failed = 9184): 9297 collected (+113, the lanes' new tests), 9135 run without skips, 162
  skipped (+48; environment-dependent skips, cause not checked). `--only G1,G5,G6,LINKS --base origin/main`: 4 run,
  0 failed.
- [x] 7. G7: `build_release.sh --check-only` PASS (f8b4511, 1.8.4, origin train-184). Build PASS:
  `C:/dev/ggl-wt/builds/build-f8b4511/ShramkoGogglesLink-Setup-1.8.4.exe`, 63,617,268 bytes, SHA-256
  38627e78379853060f509dc2262619b6d410c840bf40a9ef1c1eb7001988d099; selfcheck PASS (3 PASS lines, bundled ffmpeg with
  h264_nvenc, h264_amf, h264_qsv, libx264). Inventory diff build-4684c0d -> build-f8b4511 on the two `inventory.json`
  files: 25 lines, all changed, nothing added or removed, all explained. Modules: `feedback` (B-083 066a1682,
  f8dbebd3, 3d0d4892, 712931c0), `deploy_goggles3` (B-081 722b4c6a), `gui.stream` (B-075 c245a365, 44816760),
  `instance_guard` (PR #404 cad256a9), `n3_video0` (PRs #418 da61f23e, #419 f392b7e5, #422 8a1ac9ca),
  `shramko_goggles_link` (module and entry: B-075 c245a365 44816760, B-081 722b4c6a 8aa26a68 7cf33050, B-020
  fb41151d, PRs #419 #421 #422, version b13f3884). Entries: the 14 `gui/ui/i18n/*.json` (B-075 c245a365, keys
  `py.stream.step.g3.no_driver`, `py.stream.no_driver_hint`), `gui/ui/shell.html` (c245a365 inline table, B-070
  968e997d), `gui/ui/screens/report.html` (B-070 968e997d, 33602649), PYZ.pyz (holds those modules),
  `base_library.zip` order/metadata only (members identical). `git diff 4684c0db f8b4511a` outside docs and tests:
  these 22 files plus `mac/goggles_link_mac.py` (PR #403) and `mac-app/.../Entry.swift` (PR #409), which are not in
  the Windows installer.
- [x] 8. Lock released by the chain's trap at 00:27:23 (our holder files and folder only; `C:/dev/.goggles-lock`
  absent afterwards). Status updated, pushed. Logs: `C:/dev/ggl-wt/logs-184/`.

## Release run (lead decision after G8 on f8b4511a, release.md §0-§4a; §5 handed out by the lead)

- G8 (`docs/wip/184-g8.md`, copy of the masked local report; rescanned: 0 serial-like tokens, 0 user paths, 0 PC name,
  0 e-mail): no regression against 1.8.3 on Goggles 3. **No Integra A/B for 1.8.4: the Integra was not on USB during
  G8.** F1 (watchdog lost after the survive check, SELinux left permissive, 1 of 30 sessions) is old code, unchanged
  in 1.8.4, not blocking; fix lane 1.8.5. F2 and N1 named as known problems.
- [x] R1. Docs-only commit: `docs/wip/184-g8.md`; Known problems in docs/releases/1.8.4.md (F1 in plain words, F2, N1)
  and a Live check section; docs/releases/1.8.3.md (the "only when it could confirm" claim softened, F1 as a known
  problem); README.md (1.8.4 live check, F1 known problem, three Stop claims softened: the honest-stop line, "returns
  the goggles", "Stop ends with ..."); docs/STATUS.md and llms.txt (G8 facts, known problems). No ms numbers in
  README. Checks: test_start_notice 12 passed; docs tests 313 passed, 6 skipped; `--only G1,G5,G6,LINKS --base
  origin/main` 4 run, 0 failed; `git diff --name-only f8b4511a` outside tests, docs, windows-native, README,
  llms.txt, AGENTS.md: empty.
- [ ] R2. CI on the docs head, both runners green (flaky watchdog test: one rerun of the failed job allowed); PR #424
  ready; `gh pr merge 424 --merge --admin`; code = installer: `git diff --quiet f8b4511a origin/main -- . ':!tests'
  ':!docs' ':!windows-native' ':!README.md' ':!llms.txt' ':!AGENTS.md'`.
- [ ] R3. `build_feed.py --check`; annotated tag v1.8.4 on the merge; GitHub release (notes, no installer, latest).
- [ ] R4. Site: set_release 1.8.4 (exe of build-f8b4511), lacks 1.8.3, check, build, backup, sync-files, sync-api,
  dist; verify-live --only=gate, outside_check, form_health 60; site commit pushed.
- [ ] R5. Update feed serial +1, latest 1.8.4, safety false; community.json rebuilt; both read back.

## Notes

- `scripts/gates.py` line 202: when LINKS fails, `failure_report(..., limit)` raises UnboundLocalError (`limit` is
  set only for the other gates). Seen once here while this file did not exist yet; not fixed in this train.

## Cost notes

- train-184 worker (~45 replies): the most turns went to finding the template's tooling (lock format in
  `lead-tools/goggles_rig.py`, `build_release.sh`, `installer_inventory.py` in lead-tools, not in the repo) and to a
  CI poll that ran `gh` outside the repo without `-R`. One background chain (lock, gates, wait for CI, G7, inventory,
  reruns) plus one CI loop cut the waiting to two notifications. Cheaper: keep the chain and poll scripts in
  `lead-tools/` with the repo passed by `-R`, and name them in the brief.
