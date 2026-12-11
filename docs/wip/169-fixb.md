# Lane B (fixb), train 1.6.9: two goggles-path messages

Lanes prompt: `C:/dev/ggl-wt/workflows/prompts/t169-lanes.md` (Lane B). Base `train-169`, branch `wip/169-fixb`.
Hard limit: nothing new is sent to the goggles; parsing, logging and texts only. Not live-verified (no goggles in lanes).

## Status
- [x] C3: `deploy_goggles3.parse_device_row` (serial "(no serial number)" kept whole, state words incl. "no permissions");
  `Adb.devices` uses it; `find_goggles` still never asks a no-serial row (it never was: its state read "serial").
  Launcher: `other_adb_running()` (this PC's process list, read-only), `ADB_OFFLINE_TEXT` / `ADB_OFFLINE_STEPS` when
  every adb row is offline and only our adb runs (both branches of `adb_wait_text`); the evidence log names the row
  whole. Window: `gui/texts.ADB_OFFLINE_TEXT`, key `py.texts.adb_offline` in all 7 languages, shell.html synced.
  Tests `tests/test_adb_not_seen.py` (new C3 section): 70 passed with test_gui_i18n; NEG OK; ruff clean.
- [ ] C5: last raw SELinux answer logged; empty/None answer after the write -> "The goggles stopped answering during
  setup..." instead of NOT_SUPPORTED / the reflash list; real Enforcing unchanged. Tests with fakes.
- [ ] scan_injection on the diff, final cost note.

## Cost notes
