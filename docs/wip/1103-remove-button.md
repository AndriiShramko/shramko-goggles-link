# 1103-remove-button: take the program off the goggles and give the USB driver back, with buttons

Branch `lane/1103-remove-button`, base `96ac35d6` (origin/main, "Merge pull request #511"). Window only. Nothing was run
against goggles, no driver and no screen mode was changed, `n3_*` was not opened.

## Status

- [x] No button existed: `git log -S uninstall` / `-S restore_usb` over `gui/ui` is empty. Not taken out on purpose:
  `docs/wip/train-gui/lane-b.md` item 7 says only that the mockup's "Remove the receiver" card was lane A's method
  (`home.uninstall`), so lane B did not put it on its Goggles screen; lane A never did either.
- [ ] A1 backend: steps, results and stop words of the two sessions (`gui/stream.py`, `gui/texts.py`), the chosen goggles
  (`gui/home.py`), who uses the goggles and Windows or not (`gui/goggles.py`)
- [ ] A2 page: the card on the Goggles screen, the question, 15 languages, inline English
- [ ] A3 tests with a negative control
- [ ] A4 `docs/FAQ.md`
- [ ] B: B-113 answer below

## Cost notes

