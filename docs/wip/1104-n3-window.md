# Lane 1104-n3-window: the N3 in the window, honest texts, one file of versions

Base: train/1104 (ea6cf6ae). Branch `lane/1104-n3-window`, not pushed.

## Status
- [x] 7: page tests open Chrome (`tests/page_browser.py`), Edge only with `GGL_TEST_BROWSER=edge`
- [x] 4: `--tinkerglass` and a tinkerglass with control protocol 2: one clear sentence
- [x] 2: N3 on a Mac: "from Windows today", where to follow (B-096)
- [x] 5: Mac documents: the setting on the goggles (#154), removing our files (#436)
- [x] 1: B-130, the window's steps of an N3 session
- [x] 3: N3 firmware 01.00.0500 in the record, the page, the refusal; the gate stays shut
- [x] 6: `gui/ui/goggles_versions.json`, About, `docs/goggles-versions.md`, the OpenN3Display pin

## Not checked
- No goggles, no Mac: an N3 session on real goggles, the N3 on a Mac, the removal in the Mac app, tinkerglass main on goggles.
- The Swift part was not compiled here (Windows); CI does it.
- 14 languages of the new strings: no native speaker has read them.

## Decisions
- As on the bridge path the PC knows that it sends, not what the goggles show, so the text says "this PC sends its screen".
- The FFmpeg route of the N3 chain says nothing between its plan line and the end. A timer in the window would guess, so the
  launcher wraps the picture's socket and says it once when the first picture was handed over.
- Integra has its own line in the versions file ("checked on goggles"): the live checks of 1.8.x and 1.10.1 ran the same
  goggles-bridge 0.3.2 on our Integra. Goggles 2: "compared by code".

## Cost notes
- Most turns went to finding the N3 chain's real lines without reading `n3_screen.py`; a list of them in the brief, or in the
  agent map (now there: `N3_LINES`), would have saved about five turns.
- 15 language files: one script with all strings at the end of the code work was cheaper than one item at a time.
