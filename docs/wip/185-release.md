# Release 1.8.5 (train-185)

Worktree `C:/dev/ggl-wt/train-185`, branch `train-185` from origin/main 690f4a3f (the 1.8.4 release merge, PR #424).
Contents: `lane/185-safety` head 82189326 (F1: a session never streams once its watchdog is known gone; the PC
restores its own SELinux byte only when no watchdog of this session is confirmed running; honest stop endings; the
flaky harness test fixed; adversary SHIP; facts in `docs/wip/185-safety.md`) and `lane/185-fixes` head c7c8c3bd
(B-082 one capture restart and the encoder log tail in the report; F2 an adb freeze goes to the reconnect loop; B-070
note text; gates LINKS; adversary SHIP, L1-L6 fixed; facts in `docs/wip/185-fixes.md`).
Template: `docs/wip/184-release.md` on origin/main. No launcher run against goggles in this run.

## Status

- [x] 1. Worktree `train-185` from origin/main 690f4a3f7d181d7583da2a74bbb236ec0a3d0752.
- [x] 2. `git merge --no-ff 82189326` (merge d98eb73a) and `git merge --no-ff c7c8c3bd` (merge dcaa9099): both clean,
  no conflicts; the two lanes share no file.
- [x] 3. Version commit: `__version__ = '1.8.5'`; README.md (status line, `## What 1.8.5 changes`, the 1.8.4 known
  problem points to 1.8.5), docs/i18n/README.ko.md status line, AGENTS.md (current version), llms.txt (Version 1.8.5
  line; the 1.8.4 line says fixed in 1.8.5), docs/STATUS.md (line 3, `## What 1.8.5 changes`), SECURITY.md and
  docs/warnings.md ("after 1.8.4" -> "since 1.8.5" on the lane's watchdog paragraph), docs/releases/1.8.4.md (the three
  known problems fixed here point to 1.8.5), docs/releases/1.8.5.md (fixes in plain words, the relaxed-mode fix as the
  program does it now, Not verified, known problems: watchdog checked once per session, `--uninstall`, carried ones).
  No latency ms numbers added (0 added lines with "ms"). Checks: test_start_notice 12 passed; `-k "version or status
  or readme or llms or agents or release or docs or links"` 314 passed, 6 skipped, 9030 deselected; test_bridge_back,
  test_g8r4_review, test_185_safety (read SECURITY.md / warnings.md) 65 passed; `gates.py --only LINKS` PASS, 0
  missing.
- [x] 4. Push `train-185` (plain), draft PR #426 "Release 1.8.5" (body: base, the two lanes with heads, merges and
  verdicts, the release commit, attribution line; no comment). CI poll: `C:/dev/ggl-wt/logs-185/ci_poll.sh` (`gh -R`,
  every 5 min, log `ci.log`, result `ci-result.txt`). Local chain: `C:/dev/ggl-wt/logs-185/chain.sh` (waits for the
  lock, full gates, base gates, G7 after CI green, inventory diff against build-f8b4511, each G4 failure rerun alone,
  releases only its own lock; summary `summary-<head>.txt`). Both run on the head of this commit; no commit in this
  worktree while the chain runs, so gates and build see the same head.
- [x] 4b. Superseded run on 2be0bddc (does not count, lead decision to take 186-connect): CI run 50727771235 green
  (windows-2022 G4 9179 passed, 155 skipped; ubuntu-24.04 G4 9114 passed, 241 skipped); local chain under the lock
  05:23:57-06:36:27: full gates 7 run, 0 failed (G4 9188 passed, 162 skipped, 1456 subtests), base gates 4 run,
  0 failed, G7 check-only PASS; the build was stopped at 06:36 by killing only this chain's processes (chain bash,
  build_release.sh, build_onefile.ps1, its PyInstaller), the lock released by hand after checking our holder mark,
  the partial `builds/.export-2be0bdd-*` and `builds/build-2be0bdd` removed.
- [x] 4c. `git merge --no-ff 6c18c42f` (`lane/186-connect`, B-084, based on 2be0bddc; merge 30931a15): clean. B-084
  added to docs/releases/1.8.5.md (plain words, Not verified, known problem: the two new window texts
  `py.texts.still_starting` and `py.texts.no_answer` are machine translations in 13 of 14 languages), README, STATUS,
  llms.txt. Checks: test_start_notice, test_b084_no_handshake, test_window_texts_170 59 passed; docs tests 314
  passed, 6 skipped, 9048 deselected; LINKS PASS, 0 missing; 0 added lines with "ms". Steps 5-8 run again on the new
  head.
- [x] 5. CI on 0bec30a1 (workflow `ci`, run 50736774762): `gates (windows-2022)` success (G4 9197 passed, 155
  skipped), `gates (ubuntu-24.04)` success (G4 9132 passed, 241 skipped). PR body updated with the third lane (body
  edit, no comment).
- [x] 6. Under the lock (06:38:39-07:49:16, holder.txt + owner `holder=train-185-gates`, free when asked, waited 0 s;
  gsfpv runs, the rig's watchers and other processes left alone), head 0bec30a1. Full `gates.py`: G1, G2, G3 (235 s),
  G4, G5, G6, LINKS PASS, 7 run, 0 failed; G4 9206 passed, 162 skipped (1456 subtests passed) in 3758 s, no failure,
  so nothing to rerun. Against 1.8.4 (9134 passed, 162 skipped, 1 load-only failure = 9297 collected): 9368 collected
  (+71, the new tests of 185-safety, 185-fixes, 186-connect), 162 skipped (same), 0 failed (1.8.4's load-only
  `test_web360_fixd9_player_error::test_page_that_stops_answering_said_once` passed in this run).
  `--only G1,G5,G6,LINKS --base origin/main`: 4 run, 0 failed.
- [x] 7. G7: `build_release.sh --check-only` PASS (0bec30a, 1.8.5, origin train-185). Build PASS:
  `C:/dev/ggl-wt/builds/build-0bec30a/ShramkoGogglesLink-Setup-1.8.5.exe`, 63,627,748 bytes, SHA-256
  5963054e9106b2ee633357b1febefe4759100aab7a01b448b394143fe32e812f; selfcheck PASS (3 PASS lines, bundled ffmpeg with
  h264_nvenc, h264_amf, h264_qsv, libx264). Inventory diff build-f8b4511 -> build-0bec30a: 26 lines, all changed,
  nothing added or removed, all explained. Modules: `deploy_goggles3` (F1 fd3d03c3, 4269b0b2, c8804a86),
  `bridge_goggles2` (B-082 4e8f4f13, 09951fd9), `eyepiece_pc` (F2 6cfdbcbd, 09951fd9), `goggles_usb` (B-084
  4e28e470), `gui.stream` (B-084 5bd86c24), `gui.texts` (B-084 4e28e470, 5bd86c24), `shramko_goggles_link` (module and
  entry: F1 / stop endings fd3d03c3, B-084 4e28e470 5bd86c24, version 83813c74). Entries: the 14 `gui/ui/i18n/*.json`
  (B-084 4e28e470, 5bd86c24: keys `py.texts.no_answer`, `py.texts.still_starting`), `gui/ui/shell.html` (B-084
  a636297b, 5bd86c24), `gui/ui/screens/report.html` (B-070 note a35d4d29), PYZ.pyz (holds those modules),
  `base_library.zip` order/metadata only (members identical). `git diff f8b4511a 0bec30a1` outside docs and tests:
  these files plus `scripts/gates.py` (f117f08b), which is not in the installer.
- [x] 8. Lock released by the chain's trap at 07:49:16 (our holder files and folder only; `C:/dev/.goggles-lock`
  absent afterwards). Status updated, pushed. Logs: `C:/dev/ggl-wt/logs-185/`.

## Round 2 (after the live finding on 0bec30a)

The live check of build-0bec30a on Integra (3+3 against 1.8.4, no regression) found that the B-082 restart was refused
with d6, 2 of 2 times. The build was not released. It never ran on Goggles 3.

- [x] R1. `git merge --no-ff 5e1678ad` (`lane/185-b082-d6`, merge ecb3475c): clean.
- [x] R2. CONTRIBUTORS.md: 9 lines for 1.8.4 (Mative21 4, Canaill51 2, suhanoves, shahemtiaj, ayoobekerja8-sys), all
  with the merge day 2026-12-21; `tools/community/build_feed.py` wrote the ladder (Mative21 Builder, suhanoves First
  PR, the other two Supporter) and `gui/ui/community/snapshot.json` (75 people); `--check` up to date. Not listed, for
  the lead: jonkers71's #412, #413, #414 of 1.8.4.
- [x] R3. docs/releases/1.8.5.md read as a whole: "Not verified" says that this build ran on no goggles and the earlier
  one on Integra only; four new window texts are machine translations; the raw d6 line after another kind of lost link
  is a known problem; "several smaller problems". README and docs/STATUS.md say the same. Checks: community,
  start-notice and B-082 tests 221 passed, 38 skipped (no `_upstream` in this worktree); docs tests 318 passed, 6
  skipped; LINKS PASS, 0 missing.
- [x] R4. Pushed 8fd2f0ca, PR body updated; both CI jobs green on it (`logs-185/ci.log`, 21.12 18:47).
- [x] R4b. Branch `train-185-final` from 8fd2f0ca, `git merge --no-ff 66598af5` (`lane/185-n3-listen`, merge 779848c8),
  clean, both release-note entries kept. From here this file is updated only on `train-185-final`.
- [x] R5. Head c1ffce3d: fast gates 6 run, 0 failed; base gates 4 run, 0 failed; pushed to `train-185`; both CI jobs green.
- [x] R6. G7 of c1ffce3d: `build_release.sh --check-only` PASS, build PASS:
  `C:/dev/ggl-wt/builds/build-c1ffce3/ShramkoGogglesLink-Setup-1.8.5.exe`, 63,635,336 bytes, SHA-256
  89596b0535470b809d88601f584075ae2e515dfb7337ebaa7690cd5d08c60bc5, selfcheck PASS. Inventory diff build-f8b4511 ->
  build-c1ffce3: 29 changed lines, nothing added or removed, all explained: those of step 7 plus `duml` and `n3_adb`
  (`lane/185-n3-listen`), `bridge_goggles2`, `gui.stream`, `shell.html` and the locales again (`lane/185-b082-d6`), and
  `gui/ui/community/snapshot.json` (R2).

## Release run (lead decision after G8 on c1ffce3d, release.md §0-§4a; §5 is the lead's)

- G8: `docs/wip/185-g8.md` (copy of the masked local report): no difference to 1.8.4 on Goggles 3 and Integra beyond the
  spread between runs.
- [x] S1. Docs-only commit: `docs/wip/185-g8.md`; Live check, Not verified and Known problems in docs/releases/1.8.5.md;
  README, llms.txt and docs/STATUS.md where a sentence said "pending". No code, no tests, no texts of the window.
- [x] S2. CI green on the docs head; PR #426 ready and merged; code of `main` = code of c1ffce3d outside tests and docs;
  tag v1.8.5; GitHub release without the installer.
- [x] S3. Site: set_release 1.8.5, lacks 1.8.4, check, build, backup, sync-files, sync-api, dist; verify-live
  --only=gate, outside_check, form_health 60; site commit pushed.
- [x] S4. Update feed serial 25, latest 1.8.5, safety true (lead decision: the relaxed mode after Stop was seen live on
  21.12); community.json rebuilt; both read back.
- S2 to S4 were done after that commit: 1.8.5 is live everywhere since 22.12.2026. Their results are in
  `C:/dev/ggl-wt/logs-185/release-progress.txt`; the boxes were ticked on `train-186`.

## Notes

- The template's note on `scripts/gates.py` line 202 (LINKS failure raised UnboundLocalError) is fixed by
  `lane/185-fixes` f117f08b.
- G7 check-only on 2be0bddc named its origin ref `lane/186-connect` (the same commit was also that branch's head);
  on 0bec30a1 it names `train-185`.

## Cost notes

- train-185 worker (~40 replies): copying the 1.8.4 chain and CI poll from `logs-184/` made steps 4-8 two background
  jobs; the most turns went to the mid-run lead change (finding and killing only this chain's process tree, whose
  build children hang under other Windows parents, then a second full run) and to edits of files never opened with
  Read (a one-shot replace script in the scratchpad instead). Cheaper: a `chain.sh --stop` that kills its own tree
  and releases its lock, and taking late lanes before the gates start.
- 1.8.5 release worker: the most turns went to reading the G8 logs behind the report (how long the freezes were, which
  check noticed them). Cheaper: a G8 report that names, for each fix, whether its own new log line appeared.
