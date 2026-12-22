# Lane 180-keep: Keep (permanent install) is the default offer of the Analog FPV panel (T17-4, owner 17.12)

Owner's words (ТЗ 17.12, Т17-4): the analog panel offers the temporary version first; offer the permanent one right away,
in as few presses as possible, and keep the temporary one as a choice for people who are not sure yet.

## Plan

1. `gui/analog.py` `_choose_row`: row `ready` lists `install` first, and `install` is the primary whenever Keep is open
   (after the try_only filter); with Keep not allowed (offline, `install_allowed` false) Try stays the one offer.
2. `gui/ui/shell.html`: the Keep card first under "Your goggles" (consent, battery line, Install as `barbtn run`),
   the Try card second with class `anacard alt` (dashed border, muted title), its Start a plain button.
3. Texts: `analog.keep_t` "Keep it: install once, stays until you press Remove", `analog.try_t` "Not sure yet? Try it
   without installing: gone after power-off", in all 14 languages; inline English synced (`scripts/sync_shell_i18n.py`).
4. Tests: fixture `a2_rows.json` (ready: primary install), `test_analog_read.py` (keep_first), `test_analog_panel.py`
   (static order + gate test; headless Edge at 1100x680: Keep first, Install primary and whole in view unscrolled;
   the A2 run checks Keep first where both cards show). Harness `analog_panel_fake_api.js` records `order`, `inview`.
5. Unchanged on purpose: consent per card (Install sends `ana-keep-consent`), status checks, Remove, the PC-screen pause,
   the texts that Keep stays until Remove; nothing new goes to the goggles. No "bench only / never fly" text.

## Status

- [x] 1-4 code, texts, tests (commit aa30dc9)
- [x] affected tests: 666 passed, 0 skipped, exit 0 (all `tests/test_analog*.py`, `test_gui_i18n.py`, `test_gui_ui_rules.py`;
      log `U:/Temp/goggles-video/180/keep/tests-1.log`)
- [x] negative control: NEG OK, the 3 new/changed tests fail on origin/main `gui/ui/shell.html` + `gui/analog.py` (`neg.log`)
- [x] gates G1 PASS rc=0, G2 PASS rc=0, `gates.py` exit 0 (`gates-g1g2.log`); G3-G8 left to the lead
- [x] snapshot through the test stand, headless Edge 1100x680: `U:/Temp/goggles-video/180/keep/analog-panel-keep-first-1100x680.png`
- [x] vault: «Поправка 17.12 (Т17-4): Keep по умолчанию» appended to the analog contract (13.12), vault commit 13da72e
- Not done: `docs/wip/train-plan/171-analog-panel.md` (old 1.7.1 plan, still says "Try first") is left as history; the
  vault amendment marks that point as superseded. Mac app (`mac-app/`) not looked at. No live check (none needed: window and texts only).

## Cost notes
- 17.12 lane 180-keep: most turns went to finding where the order lives (row primary in `gui/analog.py`, cards in
  `shell.html`, A2 fixture, two tests); an agent-map line "analog panel: shell.html #analog + gui/analog.py choose_row +
  tests/fixtures/analog/a2_rows.json" would have saved about four turns.
