# Train GUI, lane gui-integra-ux (lead 26): the window with a DJI Integra says what to do and shows the picture

Task: `C:/dev/ggl-wt/review-26/gui-integra-ux.md`. Worktree `C:/dev/ggl-wt/gui-integra-ux`, branch `gui-integra-ux`
from `origin/train-gui` 6de0d2b (BASE). No push, no merge; the launcher and the window are never run (tests only).

## Status
- [x] 1 F4: `gui.report`, `gui.update`, `gui.links` in the spec's hiddenimports;
  `tests/test_gui_spec_lane_modules.py` (lane_handler modules of `host.build()` + every gui/*.py listed). NEG OK.
- [ ] 2 F1/U5 Home with a bridge-type device: name, Virtual Flight line, button to the Goggles screen, Start opens it.
- [ ] 3 F3 bridge session steps: waiting hint, picture on READY, fps numbers, Stop, stop lines.
- [ ] 4 console `not_goggles3_text` bridge branch: Virtual Flight line.
- [ ] 5 lane tests, ruff, NEG 1-3.

## Cost notes
