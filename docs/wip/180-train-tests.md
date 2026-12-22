# Lane 180-train-tests: hermetic tests, DCO in CI, #389, analog plan note (train-180, lead 39, 17.12.2026)

Branch `train-180`, worktree `C:/dev/ggl-wt/train-180`, start head `76b8cf4`. Nothing pushed, nothing written on GitHub.

## Plan

1. Tests do not depend on this PC: the analog panel state (`%LOCALAPPDATA%\ShramkoGogglesLink\analog\panel-state.json`,
   read by `gui/analog_runner.default_base()` and `deploy_goggles3.analog_seen()`) and the registry stand-in of
   `tests/test_selfcheck_env_lines.py` (on main since #319; train-180 had no merge of main after it).
2. DCO job in `.github/workflows/ci.yml` (pull_request only, contents: read, checkout pinned by SHA), CONTRIBUTING line.
3. #389 (underspirit, Web360 mouse drag, flag off by default) merged as is.
4. `docs/wip/train-plan/171-analog-panel.md`: "Try first" superseded by T17-4 (Keep first).

## Status

- [x] full pytest before on 76b8cf4: 118 failed, 7360 passed, 130 skipped, 44 min
      (`U:/Temp/goggles-video/main-pc/pytest-train-180-76b8cf4.log`); all in launcher/window session tests
      (test_gui_clean_stop 21, exit_waits 11, launcher_passes_tuning 6, ...): the Keep gate from the owner's
      panel-state.json
- [x] 2 DCO job + `tests/test_ci_dco.py` (6 tests: job shape, run the step's script on a temp repo); NEG OK (6 failed
      on 76b8cf4 ci.yml + CONTRIBUTING); CONTRIBUTING sentence (DCO was already there under "License of contributions")
- [x] 2b lead's addition: `concurrency` (workflow + PR number or ref, cancel-in-progress) and `push` on main only in
      ci.yml (own commit c9a1541: 96f9c8e was committed before the request, no amend)
- [x] 4 plan note
- [x] merge origin/main a908d8a (616bed8; brings #319 and its `tests/test_selfcheck_env_lines.py`)
- [x] 1 conftest `_program_data_in_tmp` (per-test %LOCALAPPDATA%, %APPDATA% via tmp_path_factory.mktemp); NEG OK on
      the 7 window session files (55 failed with the old conftest, 80 passed with the new); selfcheck stand-in whole
      (OpenKeyEx, OSError for any other name, platform.platform pinned): 3 failed before, 10 passed after
- [x] 3 merge #389 (b4f4a1b, author underspirit kept; conflict only in shell.html inline i18n-en, re-synced from
      en.json); flag off by default (`--web360-drag` default None, window box unticked, Alt+M in the tab);
      web360 + spec + contract + i18n tests: 835 passed, 3 failed: 2 from the fixture's folders inside tmp_path
      (fixed in 204a6db), 1 only from the temp worktree's name containing "tests" (test_web360_lat walk filter)
- [x] gates `--only G1,G2,G5,G6,LINKS` on 204a6db: 5 run, 0 failed, exit 0; G6 notice: ci.yml is an
      agent-steering file, needs the lead's sign-off (`U:/Temp/goggles-video/main-pc/gates-train-180-204a6db.log`)
- [x] full pytest after on 204a6db: 1 failed, 7687 passed, 140 skipped, 48 min
      (`U:/Temp/goggles-video/main-pc/pytest-train-180-204a6db.log`). The one left:
      `test_web360_fixd9_player_error.py::test_page_that_stops_answering_said_once`, a 16 s wait on a headless
      browser page at the loaded end of the run; alone it passed 3 of 3 (33-35 s each): timing under load, not state
      of this PC. Not verified: Linux and macOS CI with the new fixture (LOCALAPPDATA/APPDATA set on every OS).

## Step 2 (lead 39, 17.12): main, three branches, retention text

- [x] merge origin/main 1140ca9 (#388 d7b1ef6, #394 1140ca9, #396 78467d7): 9e5c7f7, no conflict
- [x] merge wip/180-models b3ce704: da473a4; conflict only in shell.html's inline i18n-en (both sides added keys),
      re-synced from the merged en.json (`scripts/sync_shell_i18n.py` logic; the script itself needs Python 3.13
      for `read_text(newline=)`, this PC has 3.11.9, so it was run through open()); models + analog tests: 47 passed,
      1 skipped; i18n + analog: 129 passed
- [x] merge wip/180-report-email 52c492c: 231e68b; shell.html same as above; tests/conftest.py merged with no text
      conflict. Both fixtures kept: `_program_data_in_tmp` covers the console's report-contact.json only on Windows
      (settings.settings_dir() ignores %APPDATA% on macOS/Linux) and does not put it beside the window's temp
      settings file (tmp_path/ggl-settings, `_window_language_is_english`); `_report_contact_in_tmp` now asks for
      `_program_data_in_tmp`, so the %APPDATA% it remembers is the per-test one whatever the autouse order;
      report/feedback/i18n tests: 186 passed, 1 skipped
- [x] merge wip/180-docfix 1bd7df2: c1093de, no conflict
- [x] retention (owner 17.12) d23bd94: no "after the fix"/"12 months" text was in the branch, but every purpose line
      said "only to tell you when ... is fixed" and none said how long or how to ask. Now: answer about this report
      and its fix; kept while Goggles Link is developed; deleted when asked at zmei116@gmail.com (site
      `web/src/i18n/en.ts` safety page part "app-report" + FAQ, `LINKS.email` in `web/src/i18n/index.ts`). Changed:
      `report.email_why` + `py.report.no_contact` in 14 languages, report.html, shell.html inline English,
      `feedback.CONTACT_WHY` (console N), `CONTACT_GIVEN`, `CONTACT_NEEDED`, `gui/report.py` fallback, README and FAQ
      (with basis 6(1)(b)/(f)). New test NEG OK on c1093de; report/feedback/i18n/contract: 333 passed
- [x] gates `--only G1,G2,G5,G6,LINKS` on ab47d9a: 5 run, 0 failed, exit 0; G6 "0 hard, 1 notice" (the notice's
      text is not in the log) (`U:/Temp/goggles-video/main-pc/gates-train-180-ab47d9a.log`)
- [x] full pytest on ab47d9a: 7795 passed, 0 failed, 141 skipped (1456 subtests passed), 51 min, exit 0
      (`U:/Temp/goggles-video/main-pc/pytest-train-180-ab47d9a.log`); the known timing test passed this time.
      Not verified: Linux and macOS CI (the fixture order and the report-contact path on those OSes rest on reading
      settings.settings_dir(), not on a run there); the site's privacy page item "Reports sent from the Shramko
      Goggles Link program" (`web/src/i18n/en.ts`) still says consent (6(1)(a)) and 180 days for a report with its
      e-mail, while the same site's safety page and FAQ say 6(1)(b)/(f) and "while developed": for the site lane

## Step 3 (lead 39, 17.12): main, reconnect, #397, version 1.8.0, notes, Vista author

- [x] merge origin/main f6b1155 (#308, #337, #387): e7657ca; conflict only in shell.html's inline i18n-en, re-synced
      from en.json. `scripts/sync_shell_i18n.py` now reads with open(newline='') and runs on Python 3.11
- [x] merge wip/180-reconnect 60b9854: 6744187; same shell.html block only; reconnect + i18n + contract: 99 passed
- [x] merge origin/intake/pr-155 4c0ba49 (PR #397): 1b86e6b; conflict in eyepiece_pc.py parse_args (train's
      `--source phone` + `--phone-*` vs intake's `--transport`): both kept; `--source phone --transport tinkerglass`
      refused by parse_args (phone_session goes over the Eyepiece TCP only); `tests/test_phone_transport_180.py`
      NEG OK against the intake's file; tg/tinkerglass/phone/i18n/contract: 468 passed, 6 skipped
- [x] `test_tg_coexist_lock_main` (4 failed on 76b8cf4 and on the intake branch 16f3a9ef): the PC's environment,
      not code. With the conftest of 76b8cf4 swapped in (neg_control) the same 4 fail, with the train's conftest all
      23 pass. Cause: this PC's `%LOCALAPPDATA%\ShramkoGogglesLink\analog\panel-state.json` (the Keep gate in the
      launcher's main()); already hermetic through `_program_data_in_tmp` (step 1), no new change needed
- [x] after the #397 merge `test_analog_package::test_review_7m_...data_local_tmp_is_refused` failed: its sweep took
      tinkerglass' sysfs read '%s/trip_point_%d_temp' for a /data/local/tmp name; left out with the reason (caba59f^)
- [x] Vista author: EklavyaSehraway -> EklavyaSehraway in CONTRIBUTORS (name + link), README, docs/ecosystem.md,
      docs/STATUS.md, Polish README (5feb65d); all profile links go to github.com/EklavyaSehraway. NOT changed (outside
      the named files): window text `shell.building_vista` in 14 i18n files + shell.html, `ecosystem.json` x2
      (`author`), gui/community.py comment, tests/test_gui_168_building.py, docs/releases/1.6.8.md (history)
- [x] version 1.8.0 (caba59f): `__version__` (spec, version_info, build_onefile.ps1, pkgmeta read it), README status
      line + "What 1.8.0 changes", docs/STATUS.md, llms.txt, Korean README status. AGENTS.md has no version
- [x] notes draft `docs/releases/1.8.0.md`: What is new, Also in this release, Thanks (11 outside authors), Live check
      `G8: <pending>`, Not verified, Known problems. "Closes on GitHub" not written: the GitHub table
      (checks.md) is the lead's, not read here
- [x] gates `--only G1,G2,G5,G6,LINKS` on caba59f: 5 run, 0 failed, exit 0; G6 2 notices: ci.yml and llms.txt are
      agent-steering files, lead's sign-off (`U:/Temp/goggles-video/main-pc/gates-train-180-caba59f.log`)
- [x] full pytest on caba59f: 7939 passed, 0 failed, 147 skipped (1456 subtests passed), 49 min 53 s, exit 0
      (`U:/Temp/goggles-video/main-pc/pytest-train-180-caba59f.log`); the known timing test passed this time.
      Not verified: Linux and macOS CI; G7 (installer) and G8 (live run) are the lead's

## Step 4 (lead 39, 17.12): adversary 1.8.0 data/network/CI, verdict FIX

Report: vault `01 - Projects/Shramko Goggles Link/lead-reports/review-39/adversary-180-data.md`.

- [x] merge origin/main 9058144 (14 commits, #395 Mac app + `.h264` fixtures made by a script): 4f10ddf, no conflict
- [x] F1 notes + README + FAQ: S in the console needs the e-mail; R before the stream (no N) only with a kept one
- [x] F2 README:281, FAQ:96: 4 never ticked in advance, 5 only with the e-mail given before
- [x] F3 `feedback.scrub_previews` (contact field -> `<email>`, the kept address anywhere in `reports/report-*.txt`,
      mtime kept, queue untouched), called on a cleared field (gui/report.py set_note) and on `-` (console);
      `report.email_why` in 14 languages + shell.html + report.html, `CONTACT_ABOUT`, `CONTACT_DELETED`
- [x] F4 fund read only on Community / Support (shell.html `askFund`), Python `fund_allowed` (About stats switch on,
      no `--no-update-check`), host.build passes argv; README:391, FAQ stats answer, notes
- [x] F5 one comment in ci.yml dco job (workflow edits cut on intake; merge commits are people's GitHub merges)
- [x] (a) gates actions pinned by SHA (`gh api .../git/ref/tags/<tag>`) (b) cancel-in-progress only for PRs
- [x] (c) F8 test with `o'brien` / `a!b` / `user%x` / `first&last` (d) console > 200 refused with
      `CONTACT_TOO_LONG`, `Report.set_note` never cuts (e) report-contact.json 0600 via `_atomic_write(mode=)`
      (f) `--phone-pairing` value -> `<code>` (g) TINKERGLASS.md: not verified on tinkerglass hardware, live runs
      by mulasnet (#155)
- [x] commit dece24a; NEG OK 11 of 11 (old = merge 4f10ddf; F8 on a mutant commit without the contact mask in
      issue_bytes): F8, F3 window, F3 console, F9 console, F9 core, F12 (mode asked), F13, F4 Python, F4 host, F4
      shell.html (static + headless Edge), CI (cancel + pins). The 0600 test itself is skipped on Windows: not run
- [x] affected modules (ci, feedback, report, fund, community, contract, i18n, ui rules, phone, tinkerglass, tg):
      717 passed, 7 skipped, 115 s
- [x] gates `--only G1,G2,G5,G6,LINKS --base origin/main`: 5 run, 0 failed; G6 2 notices (ci.yml, llms.txt:
      agent-steering, the lead's sign-off)
- [x] push train-180 (no force). Not verified: Linux/macOS CI (0600 test), full pytest (after the second adversary)

## Cost notes
- 17.12 lane 180-train-tests: most turns went to waiting on two 45-min full pytest runs in 3-min polls (the 92-100 % web360 browser tail takes ~20 min) and to a temp worktree whose name held "tests" (a walk filter in test_web360_lat); cheaper: one full run after all merges instead of before and after, the before count from the last nightly log, and a worktree name without "tests".
- 17.12 train step 2: most turns went to waiting on the 51-min full run in 3-min sleeps (foreground commands move to
  the background after 3 min) and to a `;` after a failing sync script that staged shell.html with conflict markers
  (caught before the commit); cheaper: run the background job and end polling on its notification, chain with `&&`,
  and make `scripts/sync_shell_i18n.py` work on Python 3.11 (open(newline='') instead of read_text(newline=)).
- 17.12 train step 3: most turns went to collecting facts for the release notes (lane notes, PR authors, en.json texts)
  and to one wait loop that timed out at 10 min; cheaper: a lane note per merged branch with a two-line "for people"
  summary and the PR author, and ending the turn right after starting the background run.
- 17.12 train step 4 (adversary fixes): most turns went to finding where the fund read, the contact clear and the
  console prompt live (shell.html is one 70 KB line block, grep output had to be cut) and to two test fixes (settings
  need `schema: 1`, a test helper's attribute); cheaper: an agent-map row for the report e-mail and the fund read,
  and a test helper that writes a valid settings.json.
