# Lane u167-recv-tab: second tab "Goggles -> PC / phone" (research status, no device code)

Brief: `C:/dev/ggl-wt/review-36/brief-u167-recv-tab.md`. Base origin/main 4c22d04. Facts from `docs/goggles-to-device/PLAN.md`
(read from branch docs-recv: PR #227 not merged at the start).

## Status
- [x] worktree and plan file
- [ ] community.py: three fixed doors (recv_plan, recv_prompt, recv_issue), `recv` in build_with_us
- [ ] shell.html: tab bar on Home (tablist/tab/tabpanel), panel, keys; en.json + sync; ru, uk, pl
- [ ] tests/test_gui_u167_recv_tab.py + fake API; negative control
- [ ] runs: new test, i18n, u166 analog, shell tests; gates
- [ ] push, PR (not merged)

## Decisions
- The tab bar sits on Home only (the main screen); every other screen is untouched. Leaving Home returns to the PC tab.
- The panel hides the Home section only through a wrapper `hidden`; nothing is removed, so a running stream and the
  Start/Stop state stay as they are.
- tr and zh-Hans have no `shell.recv_*` keys: they fall back to English (the existing fallback).
- Issue link: see the PR body (research issue URL when posted, else the issues list filtered by label `research`).

## Cost notes
