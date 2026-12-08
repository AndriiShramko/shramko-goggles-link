# Lane u166-analog (1.6.6): "Analog FPV in your goggles" button and its right-side drawer

Brief: `C:/dev/ggl-wt/review-36/brief-u166-analog.md` (owner 08.12, lead's honesty rule). Branch `u166-analog` on
`origin/u166-community` (PR #214 still open on 08.12). Nothing touches the goggles.

## Status

- [x] 1. Button: side navigation (`nav#side`, direct child under More, before the language picker), on every screen
  and in every window state (no `data-when`); in a narrow window (< 720 px, side hidden) the script copies it into the
  top row like the nav buttons. Accent frame + gradient, a still yellow "NEW" badge (no animation), new icon
  `antenna` in `icons.svg`; `type=button`, `aria-label` (keyed), `aria-haspopup=dialog`, `aria-controls=analog`.
- [x] 2. Drawer `#analog` (`aside.anapanel`, `role=dialog`, `aria-modal`), docked right, 460 px, slides in 0.22 s
  (none with reduced motion). Escape, close button, backdrop close it; Tab wraps inside; focus goes back to the
  button. Content from the analog repo's README, ROADMAP, CONTRIBUTING (read 08.12): status "Early research"; the
  lead's line verbatim; "does not show analog in the goggles yet"; the three routes; the line we do not cross (no
  firmware-signature / secure-boot bypass); how to help by what you have (no code / coding agent / Goggles 3 + PC /
  RF-SDR); doors: Open the project on GitHub, How to contribute, Roadmap, Issues, I want to contribute (issue #2).
- [x] Links: `gui/community.py` `LINKS` + `ANALOG_DOORS` (exact URLs, so `open()` allows exactly these and nothing
  else of that repo); `build_with_us` returns them as `analog` (no new API method: the contract stays frozen; the
  docstring in `gui/jsapi.py` says so). The window asks once and opens each door through `community.open`.
- [x] 3. i18n: 31 new `shell.analog_*` keys in `en.json`, inline table synced (`scripts/sync_shell_i18n.py`). Other
  languages have no keys yet and fall back to English per key (the i18n tests allow missing keys).
  `tests/test_gui_i18n.py` JS_KEEP + `'Tab'` (a key name, like `'Escape'`).
- [x] 4. Tests `tests/test_gui_u166_analog.py` (6) + harness `tests/u166_analog_fake_api.js` (real shell.html in
  headless Edge): button on every screen and state, drawer opens/closes (Escape, close, backdrop), focus, Tab wrap,
  right-docked rect, every door -> its exact URL through `community.open`, foreign URLs refused (also after `feed`),
  no promise words / dates in the panel's English (with its own control). NEG OK: URL test with old
  `gui/community.py`; all 6 with the old four UI/Python files. Related GUI tests 205 passed; ruff clean.
- [ ] 5. Screenshots 1280x800 closed / open in `C:/dev/ggl-wt/review-36/u166-analog-shots/`, looked at.
- [ ] 6. Final commit; no push, no PR (the lead merges).

## Not verified

- Gates G1-G7 and the whole suite: the lead's, once per milestone.
- The real pywebview window (WebView2): only headless Edge; the slide-in animation does not advance under headless
  virtual time, so the harness finishes it before measuring.

## Cost notes
