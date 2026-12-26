# Lane 186-connect (train 1.8.5)

Branch `lane/186-connect` from origin/train-185 2be0bddc. One fix (B-084), its test and a negative control
(neg_control.py). Plain push of this branch only; no PR, nothing to main. No goggles, no launcher runs, no goggles lock.

## Status

- [x] B-084 (connect): the goggles answer `detect()` but not `enable()`'s service-mode handshake.
  `orchestrator/goggles_usb.py`: new `NoHandshake(RuntimeError)`, raised by `Goggles.enable()` only when a Goggles 3
  link (zv902) got no answer to the handshake or went away during it, and no link answered as another model, named a
  refused model, or failed the hand-over identity rule (`ask_every_open` with no zv902 code); every other end keeps the
  plain `RuntimeError` with the same words. `shramko_goggles_link.py` `reach_service_mode()`: catches it (by
  `getattr`, so fakes without it are unchanged), logs `no answer to the service-mode handshake (try n of 5)`, says the
  existing "connected but not answering yet ... Waiting" line on the first try (the window's switch_on hint), sleeps 2 s
  and runs the round again (reach_clock, reach_total, Stop, tinkerglass guard apply as for every round); the 5th
  (`NO_ANSWER_TRIES`) ends with `Fatal(NO_ANSWER_TEXT)`: switch the goggles off and on, a USB port on the PC itself
  (not a hub or the front panel). A Fatal goes through `gui/stream.py`'s `sl.Fatal` branch: the window's end text and
  `_problem_line` (report `problem` and `events`); the console says `Problem: ...`. `UsbBusy` in `enable()` still
  `continue`s with no count.
  Window texts: `gui/texts.py` `NO_ANSWER_TEXT` in `FORMS` as `py.texts.no_answer`, the key in all 14
  `gui/ui/i18n/*.json` (after `py.texts.service_mode_stop`), `gui/ui/shell.html`'s inline English table by
  `scripts/sync_shell_i18n.py`; `tests/test_window_texts_170.py` `FORM_KEYS` got it.
  Test `tests/test_b084_no_handshake.py` 12 passed; NEG OK on origin/train-185 with goggles_usb.py,
  shramko_goggles_link.py, gui/texts.py and en.json old (11 of 12 fail; the UsbBusy case passes on both by design)
  and NEG OK with only the launcher old (the 4 launcher/window/report tests fail, the 8 goggles_usb ones pass).
  NEEDS NATIVE CHECK: `py.texts.no_answer` in cs, de, fr, hu, id, it, nl, pl, pt-BR, ru, tr, uk, zh-Hans is a machine
  translation (13 of 14 languages; for the 1.8.5 release notes' known limits).
- [x] Related tests: the 164 test files that name reach_service_mode, goggles_usb, i18n, texts' tables, enable( or
  Fatal: 3292 passed, 12 skipped, 2 failed (both: shell.html's inline English lacked the new key); after the sync
  the two files plus test_gui_contract and the new test: 118 passed. The first run also caught
  `test_goggles3_hand_over` (an unproven hand-over device must stay a plain RuntimeError): fixed in goggles_usb
  before the commit, 150 passed with test_libusb0_device and test_window_texts_170.

- [x] Review of a636297b (SHIP; lead decisions, C:/dev/ggl-wt/186-connect-review.md):
  - `NO_ANSWER_TRIES` 5 -> 3. Worst case COMPUTED, NOT MEASURED: a silent handshake is 28 packets (init_count 4) with
    HS_MS 300 plus 20 reads = 4x0.35 + 24x0.36 + 20x0.3 = 16.0 s, plus 0.2 s drain = about 16.2 s per Goggles 3 link;
    a round adds Goggles.open + an answered detect() (not computed, about 1-2 s) and 2 s sleep (none after the last
    try). 3 tries: one link about 3x16.2 + 2x2 + 3x(1-2) = 55-60 s; two links about 3x32.4 + 4 + 3x(1-2) = 105-110 s.
    (5 tries were about 90-100 s and 170-180 s.)
  - The first unanswered try says `NO_ANSWER_WAIT_TEXT` ("The goggles answered but are still starting (no answer to
    the USB handshake yet). Waiting..."), no longer the switch-on line; `gui/texts.py` `STEP_HINT_LINES` +
    `gui/stream.py` `Events.line` map it to step 'service' with `STILL_STARTING_HINT` (`py.texts.still_starting`, 14
    languages, FORMS), never "Switch the goggles on". AT_THE_MOMENT unchanged.
  - `NO_ANSWER_TEXT` says "did not answer the USB handshake" (advice unchanged), 14 languages updated.
  - `no_answer` resets in the absent branch: goggles that leave the bus and come back get all 3 tries again (each such
    stretch needs a real absence, so the call still ends while they stay on USB).
  - Test for `bool(code)` (goggles_usb.py:788): 'another model beside a silent Goggles 3 link'.
  Tests: `tests/test_b084_no_handshake.py` 18 passed. NEG OK against a636297b (launcher, texts, stream, en/de/zh-Hans
  json old): 7 failed (tries, text, reset, the hint in 3 languages; the UsbBusy case only by the new constant).
  Mutation NEG OK: a local-only commit without `bool(code)` makes exactly the new case fail (1 failed, 17 passed).
  NEEDS NATIVE CHECK: `py.texts.no_answer` and `py.texts.still_starting` in the 13 non-English languages are machine
  translations.
  Related on 5bd86c24: the 272 test files matching goggles_usb, shramko_goggles_link, reach_service_mode, i18n,
  gui imports, .enable( or Fatal: 5275 passed, 30 skipped, 0 failed (14 min).

## Not done / not verified

- Not live-checked: no goggles in this lane; the round times above are computed from the code, not measured.
- The Mac (`orchestrator/service_mode.py`, `mac-app/backend/gl_session.py`) and Linux reach loops still treat the
  error as before (a RuntimeError); the report was Windows/libusb0.
- `gui/stream.py`'s generic "Unexpected problem" branch still writes no `Problem:` line for other unexpected errors
  (left as before: out of this bug's scope).

## Cost notes

- 186-connect: most turns went to finding how window texts are keyed (texts.FORMS, 14 locales, shell.html's inline
  English via scripts/sync_shell_i18n.py, FORM_KEYS in test_window_texts_170) and to the 6-min related run that found
  the shell.html sync; an agent-map row "new window text: texts.py FORMS + 14 json + sync_shell_i18n.py + FORM_KEYS"
  would have saved about 5 turns and one long run.
- 186-connect review round: the 14-min related run polled from the foreground (three sleeps moved to background) cost
  the most turns; starting it in the background right after the commit and doing the status edit meanwhile is cheaper.
  A mutation NEG needs a throwaway commit; a `--patch` option in neg_control.py would save the temp worktree.
