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
- [ ] 5. lane C switch to the explicit options call (gui/report.py), swap and lane C's `last_options` code removed
- [ ] 6. checks: tests/test_gui_*, test_deadman*, spec/bundle, bridge gate, ruff on changed files
- [ ] 7. this file: heads, conflicts, counts, combined live steps for G8

## Cost notes
