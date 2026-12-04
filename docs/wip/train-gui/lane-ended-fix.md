# Lane `gui-ended-fix` (lead 26, 04.12): after Stop Home never showed the result sentence

Task: `C:/dev/ggl-wt/review-26/gui-ended-fix.md`. Branch `gui-ended-fix` from `origin/train-gui` `34af1f2` (BASE).
No push, no merge, no tags; tests only (no launcher, no window, no goggles).

## Status
- [x] Cause: `gui/stream.py:311` (`Session._stop`) emitted `'idle'` after a clean Stop; `home.DeviceWatch` treats
  `idle` as idle-like and replaced it with `ready` within 2 s. Live timeline `progress-A-s1.json`: stopping 33.7 s ->
  ready 39.0 s (`ended` never emitted). The self-ended path (`_ended`) already emitted `ended`.
- [x] Failing test `tests/test_gui_ended_result.py` (fake core + DeviceWatch every 10 ms): on BASE `['idle', 'ready']`
  after the stop.
- [ ] Fix: clean Stop emits `ended` (STOPPED_TEXT); update `tests/test_gui_u4_steps.py` (asserted the old `idle`).
- [ ] pytest tests/test_gui_*.py, ruff, NEG against BASE.

## Cost notes
