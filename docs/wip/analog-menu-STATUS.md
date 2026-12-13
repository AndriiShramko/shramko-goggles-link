# analog-menu status (branch feat/analog-menu-switch)

## Status
- [x] 1 pinned bundle, build.sh, notices, spec datas (commit "analog menu 1")
- [x] 2 orchestrator/analog_menu.py + golden fixtures + tests/test_analog_menu.py (23 tests pass)
- [x] 3 tinkerglass_guard.GUARD_TEXT + its tests
- [x] 4 GUI box with TWO modes (Temporary / Permanent), jsapi, i18n en, tests (brief UPDATE 13.12)
- [x] 5 docs/analog-menu.md (two modes) + README line

Not done by design: no live run, `connect()` calls the program's service-mode path only if the caller passes `enable_service_mode`.

## Cost notes
- Most turns: porting plan.ts and checking ICU localeCompare order (matched with a simple key on first try); tsx needs `.mts` and cli.mjs, not `.bin/tsx`.
- GUI: baseline has 4 failing Edge-headless tests (test_gui_i18n x3, test_gui_168_building x1) on this machine, same on b5b3a90; not mine.
- Next (lead): live run; wire `enable_service_mode` in the window path; swap the Temporary button to `gui.analog` once PR #301 lands.
- Cost: most turns went on the GUI wiring (contract pins in test_gui_contract / test_gui_168 media list) and the Edge-headless baseline failures; reading the contract tests first would have saved ~4 turns.
