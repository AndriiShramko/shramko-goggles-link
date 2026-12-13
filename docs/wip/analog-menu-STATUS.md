# analog-menu status (branch feat/analog-menu-switch)

## Status
- [x] 1 pinned bundle, build.sh, notices, spec datas (commit "analog menu 1")
- [x] 2 orchestrator/analog_menu.py + golden fixtures + tests/test_analog_menu.py (23 tests pass)
- [ ] 3 tinkerglass_guard.GUARD_TEXT + its tests
- [ ] 4 GUI box with TWO modes (Temporary / Permanent), jsapi, i18n en, tests (brief UPDATE 13.12)
- [ ] 5 docs/analog-menu.md (two modes) + README line

Not done by design: no live run, `connect()` calls the program's service-mode path only if the caller passes `enable_service_mode`.

## Cost notes
- Most turns: porting plan.ts and checking ICU localeCompare order (matched with a simple key on first try); tsx needs `.mts` and cli.mjs, not `.bin/tsx`.
