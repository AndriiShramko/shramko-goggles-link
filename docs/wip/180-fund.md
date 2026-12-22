# Lane 180-fund: Support the project button in the window (T17-13, owner 17.12)

Owner's words (17.12): «opencollective.com тут у нас организован проект поэтому добавь кнопку донат в наших программах.
И информацию об этом для тех кто захочет помогать финансово».

## Plan

1. `gui/jsapi.py` contract: `CommunityApi.fund()`, `CommunityApi.support(where)`, `FUND_WHERE = ('header', 'community')`;
   `tests/test_gui_contract.py` PLANNED updated.
2. `gui/community.py`: `FUND_URL` (fixed, https://opencollective.com/shramko-goggles-link), `FUND_STATUS_URL`
   (https://drony-bydgoszcz.flyreelstudio.eu/api/fund/status, no query: the site answers its one collective),
   `validate_fund` / `parse_fund` (ok True, state live, balance int cents 0..1e9, currency `[A-Z]{3}`; all else dropped),
   `fund()` = one GET per run through the pilots getter (same host, UA `ShramkoGogglesLink`, no cookie, 3 s, 64 KB),
   capped wait `FUND_WAIT_S`, `pending` when still running; `support(where)` opens FUND_URL only.
3. `gui/ui/shell.html`: top bar `#bar-support` (plain `barbtn support`, heart icon) and `#bar-fund` line (hidden);
   script block "1.8.0 (T17-13" reads `community.fund()` once at the start, checks again, formats with Intl,
   textContent only; `[data-support]` click -> `community.support(where)`. `gui/ui/screens/community.html`: card
   `#c-support` (what the money goes to, how the fund is held, `#c-fund` line, `#c-support-btn`). `icons.svg#heart`.
4. Texts: 7 keys (`shell.support`, `shell.support_title`, `shell.fund_line`, `community.support_title`,
   `community.support_what`, `community.support_how`, `community.fund_balance`) in all 14 languages; inline English
   synced (`py -3.13 scripts/sync_shell_i18n.py`: Python 3.11 has no `read_text(newline=)`).
5. README `## Support financially` (the older "Support the project" paragraph kept). `.github/FUNDING.yml` already had
   `open_collective: shramko-goggles-link` (unchanged).
6. Tests `tests/test_gui_180_fund.py` (+ harness `tests/u180_fund_fake_api.js`, headless Edge); pinned heading order in
   `tests/test_gui_community.py` extended.

## Status

- [x] 1-6 code, texts, README, tests
- [x] affected tests: 345 passed, 0 skipped, rc 0 (`U:/Temp/goggles-video/180/fund/tests-1.log`)
- [x] all `tests/test_gui*.py`: one real fallout fixed (`tests/test_gui_sim.py` lists the host's community methods);
      64 failures left are not this lane's: the same 64 fail with this lane's files swapped back to b29d1f9
      (`preexisting.log`; all in session/stop tests: `analog_pause` P1 gate answers on this PC, files
      test_gui_clean_stop, exit_waits, stop_at_selinux(_adv), ended_result, bridge_honest, stage3, ...)
- [x] negative control: NEG OK, all 58 tests of `tests/test_gui_180_fund.py` fail on b29d1f9 (`neg.log`)
- [x] gates `--only G1,G2,G5,G6,LINKS`: 5 run, 0 failed, exit 0 (`gates.log`)
- [x] snapshots (headless Edge through the test harness, fake API, 1100 px = `gui/host.py` WINDOW_SIZE):
      `U:/Temp/goggles-video/180/fund/fund-topbar-home-1100x760.png`, `fund-community-whole-1100x1700.png`,
      `fund-topbar-no-answer-1100x760.png`
- Not done: the native Mac app (`mac-app/`, Swift `CommunityBar.swift`) has no button (the lane covers `gui/`);
  no live GET of the real site from the program (tests use fakes); README "What 1.8.0 changes" left to the release.

## Cost notes

- Most turns: reading the big `shell.html` and the existing headless-Edge harness, and the shared-CPU clash of a
  background `test_gui*.py` run with the negative control (swapped files gave 93 false failures, rerun `--lf`). Cheaper:
  never run the negative control while another test run is in flight; an agent-map row for the Edge harness
  (`tests/test_gui_168_building.py` `edge()`) and for the pinned lists (`test_gui_sim.py`, `test_gui_community.py`).
