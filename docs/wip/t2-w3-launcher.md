# Stage W3 of lane t2-w-wiring: launcher probe mode and spec hiddenimports

Branch `t2-w3-launcher` in worktree `C:/dev/ggl-wt/t2-w3`, cut from `1a55a65`. Requests 8 and 9 of
`C:/dev/ggl-wt/review-t2/wave-bb-cb-result.md`, plus `vr360.player` in hiddenimports.
Files: `shramko_goggles_link.py`, `packaging/ShramkoGogglesLink-Setup.spec`, their tests, this file.
No live run: the launcher and `tools/latprobe/run_goggles.py` were never started; no adb, no USB.

## Status

- [x] 8 launcher probe mode. Already there from t2-b stage 8 (`26612b5`): `--latprobe`/`--latprobe-dir`
      accepted (spaced or `=`), passed to the sender as `--latprobe=N --latprobe-dir=DIR`, help lines, a
      missing value refused; the sender (t2-a) has `latprobe_deadline` (set at pipeline start) and returns
      on 'probe done'. Added: `latprobe_options()` checks right after `stream_options()`, before the
      instance guard, adb, USB or goggles (not a number, <= 0, nan/inf, key without its pair, missing or
      empty folder, key twice, combined with --selfcheck/--restore-usb/--scan-report/--uninstall/
      --list-monitors/--tuning-json); `on_picture` restarts the probe clock once at the confirmed picture
      (N s of picture); a GogglesLost in probe mode ends like `--once` (no second deploy); a log line names
      the session id from `GGL_LATPROBE_SESSION` (the sender runs in-process, so the env reaches it as set).
      `--help` unchanged. Tests `tests/test_launcher_latprobe.py` 18; launcher tests 68 passed; NEG OK vs
      `1a55a65`: 15 failed, 3 passed (pins: missing value, no clock without probe, help line).
      `test_launcher_passes_tuning.py` now creates its run folder (the launcher refuses a missing one).
- [ ] 9 spec hiddenimports + `vr360.player`
- [ ] full suite in background, log `C:/dev/ggl-wt/review-t2/t2-w-W3-pytest.log`

## Requests to other files

(none)

## Cost notes
