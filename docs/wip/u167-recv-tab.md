# Lane u167-recv-tab: second tab "Goggles -> PC / phone" (research status, no device code)

Brief: `C:/dev/ggl-wt/review-36/brief-u167-recv-tab.md`. Base origin/main 4c22d04. Facts from `docs/goggles-to-device/PLAN.md`
(read from branch docs-recv: PR #227 not merged at the start).

## Status
- [x] worktree and plan file
- [x] community.py: three fixed doors (recv_plan, recv_prompt, recv_issue), `recv` in build_with_us
- [x] shell.html: tab bar on Home (tablist/tab/tabpanel), panel, keys; en.json + sync; ru, uk, pl
- [x] tests/test_gui_u167_recv_tab.py + fake API; negative control
- [x] runs: new test, i18n, u166 analog, shell tests; gates
- [x] push, PR (not merged)

## Decisions
- The tab bar sits on Home only (the main screen); every other screen is untouched. Leaving Home returns to the PC tab.
- The panel hides the Home section only through a wrapper `hidden`; nothing is removed, so a running stream and the
  Start/Stop state stay as they are.
- tr and zh-Hans have no `shell.recv_*` keys: they fall back to English (the existing fallback).
- Issue link: `recv_publish.txt` did not exist at the end, so the door is the issues list filtered by label `research`; swap
  `LINKS['recv_issue']` (and `WANT` in the test) when the issue is posted.
- The PLAN.md / AGENT_PROMPT.md blob links give 404 until PR #227 (branch docs-recv) is merged.
- Existing test_gui_u161_s2 bar contract updated: main now holds topbar, tabbar, two tabpanels (sections inside the PC one).

## Review (PR #228, 08.12)
- Fixed in review: k4 said "no public USB protocol" (PLAN: no public USB *liveview* protocol) -> "USB video protocol" in en/ru/uk/pl;
  off Home `#tp-pc` drops role=tabpanel/aria-labelledby (its tab is hidden there), test + negative control (NEG OK).
- Still open: issue URL (`recv_publish.txt` empty) -> the door is the `research` list; PLAN/AGENT_PROMPT links 404 until #227 merges.

## Cost notes
- Review 228: most turns went to reading the 79 KB shell.html diff (the embedded i18n JSON line); cheaper: `git diff -- shell.html | cut -c1-400`.
- Most turns: finding the template parts of the Analog drawer and the one existing contract test that broke (every button needs an icon; main's children). Cheaper: grep the UI-rule tests for shell structure before editing shell.html.
