# Train GUI — integration of lanes A, B, C into `train-gui` (lead 25 task, 04.12)

Task: `C:/dev/ggl-wt/review-25/train-gui-merge.md`. Worktree `C:/dev/ggl-wt/train-gui`, BASE d9f7d62 (lead contract).
Nothing here ran the launcher, a window, adb or USB (device rule 2). No push, no tags.

## Status
- [x] 1. merge `gui-a` (fe8057e): clean, no conflicts
- [x] 2. merge `gui-a-ui` (4158966): conflict only in `lane-a.md` (stage 3/3a block vs 3b block, cost notes): both
  kept, 3/3a first; `home.html` auto-merged to gui-a-ui's version (`git diff gui-a-ui -- home.html` empty)
- [x] 3. merge `gui-b` (6617573): clean (spec and launcher auto-merged; lane B's launcher hunk = B0 text in
  `not_goggles3_text` only, apart from lane A's hook)
- [x] 4. merge `gui-c` (b0fbc05): conflict only in `gui/stream.py` `self.stops = 0` comment spacing (lane A's line
  kept); lane C's two `last_options` lines are identical to lane A's 918d84d and merged as one
- [x] 5. lane C switch: `gui/report.py` calls `sl.report_build(..., argv=self._options())` (both the current-run and
  the previous-run build; `_options()` reads lane A's `Session.last_options`, the call lane-a.md "For lanes B and C"
  names); `sys.argv` swap, `_ARGV_LOCK` and `import sys` removed; lane C's own `last_options` code in stream.py
  is gone (merged into lane A's identical lines). Test adapted where it pinned the old mechanism
  (`test_report_records_the_session_options_not_the_window_args`: "restored" -> spy: `sys.argv` stays `--gui`
  during `report_build`, `argv=` = the session's options). `tests/test_gui_report.py` 11 passed; NEG on 0544ce1
  (old report.py): `NEG OK`
- [ ] 6. checks: tests/test_gui_*, test_deadman*, spec/bundle, bridge gate, ruff on changed files
- [ ] 7. this file: heads, conflicts, counts, combined live steps for G8

## Cost notes
