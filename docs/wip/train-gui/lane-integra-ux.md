# Train GUI, lane gui-integra-ux (lead 26): the window with a DJI Integra says what to do and shows the picture

Task: `C:/dev/ggl-wt/review-26/gui-integra-ux.md`. Worktree `C:/dev/ggl-wt/gui-integra-ux`, branch `gui-integra-ux`
from `origin/train-gui` 6de0d2b (BASE). No push, no merge; the launcher and the window are never run (tests only).

## Status
- [x] 1 F4: `gui.report`, `gui.update`, `gui.links` in the spec's hiddenimports;
  `tests/test_gui_spec_lane_modules.py` (lane_handler modules of `host.build()` + every gui/*.py listed). NEG OK.
- [x] 2 F1/U5 Home: `goggles_on_usb()` classifies with the PnP layout (`iface_tag`) and `dispatch(..., experimental=True)`
  like `gui/goggles.py`; a bridge device -> status `ready` + `path: 'bridge'`, device `BRIDGE_DEVICE`, text
  `BRIDGE_HINT`; home.html shows the hint + "Open the Goggles screen" (data-nav), hides Start; `HomeApi.start` with
  the watch's last listing = bridge returns `fail('bridge', BRIDGE_HINT)` + `screen: 'goggles'` (nothing started),
  JS goes there. Goggles 3 alone / two Goggles 3 unchanged; Goggles 3 + Integra: `pick_device` keeps the Goggles 3
  (unchanged, not TWO_TEXT: that is only for two Goggles 3). `tests/test_gui_integra_home.py`, NEG OK (6 of 7 fail
  on BASE, the 7th is the unchanged-Goggles-3 guard). `test_gui_ui_rules.py` ready buttons: + `home-goggles`.
- [ ] 3 F3 bridge session steps: waiting hint, picture on READY, fps numbers, Stop, stop lines.
- [ ] 4 console `not_goggles3_text` bridge branch: Virtual Flight line.
- [ ] 5 lane tests, ruff, NEG 1-3.

## Cost notes
