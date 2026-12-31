# Lane 1103-wtfos-words (B-135, second part)

Report A-20261229-0004 (1.10.2, Goggles 3, fw 01.00.1600; the same person as A-20261227-0006): wtfosG3 runs on the goggles,
they leave the PC again and again (setup lost twice, connections of 27.0 s and 13.0 s, setup lost once more), and the last
words spoke of the cable and the port. wtfosG3 was not named.

- [x] Log lines of `foreign_mods.wtfos_in_memory`: a missing or cut-off answer has its own words; the second finding within a
  day says "in another power-on" only when both ids were read, else that it is not known; the uptime of the same `TG_STATE`
  answer stands beside it. No new command to the goggles. What is refused and what goes on is the same as in 1.10.2.
- [x] `SESSION['wtfos_seen']` (the gate; `new_run()` clears it) and `MODS_SEEN['wtfos']` (the look beside the picture;
  `main()` makes a new one) -> `wtfos_seen()` in the launcher.
- [x] With it seen: setup lost at the end -> `WTFOS_LINK_LOST_TEXT` and the count line; the 2nd short connection in a row is
  the last one (`WTFOS_DROP_MAX`), by the path of the 5th: `LINK_DROP_LAST`, the next round only reaches the goggles,
  `stop_once`. At the hint the wtfosG3 note comes first and the cable is not named. Without it: word for word as before.
- [x] Text in 15 languages (`py.texts.wtfos_link_lost`). The 14 translations are machine translations.
- [x] Tests: `tests/test_b135_wtfos_link_lost.py` (the report's order over the real gate, the same without wtfosG3, two
  starts in one process), `tests/test_window_texts_170.py`.

## Decided here

- Goggles that stay out of service mode (B-001) keep their limit of 5 and their own words: that stop does not reach the
  goggles over ADB, so ending it earlier would make the clean stop rarer. Such rounds still count, as before.
- No "Try again" question (window) and no "R" (console) after this stop: that dialog speaks of the cable, and the other
  program has to be closed first. The text names Start.
- Mac app: `mac-app/backend/gl_session.py` ends a run by its own path at the first lost connection. The large text of its
  card comes from `Guidance.swift` by error code, in its own translations; these words would only be the small English line
  under "connect the goggles, switch them on and start again". It needs a new error code in `gl_events.py`, `Guidance.swift`
  and the app's translations: not done here. The gate already sets `SESSION['wtfos_seen']` there.

## Not proven

- That wtfosG3 cuts the connection, and how it gets onto the goggles: one person, two reports, no measurement.
- "Seen in this run" stays true until the next Start. A person who ends wtfosG3 in the middle of a run (the program reconnects
  by itself) and then has two short connections in a row still reads that it runs.
- wtfosG3 that is installed on the goggles and runs gets the same words; closing programs on the PC does not end it there. No
  report shows this. So the text says "close other programs for the goggles", not that one of them puts it there.
- Nothing here ran against goggles.

## What was run

- `tests/test_b135_wtfos_link_lost.py`: 25 passed; on the launcher, `foreign_mods.py` and `deploy_goggles3.py` of 96ac35d6 18 of them
  fail and the runs without wtfosG3 pass. 26 mutations: 25 noticed. The other one kept the old memo but cleared its state, so the
  next look wrote the flag anew; keeping the memo whole is noticed.
- The 88 test files that name LINK_DROP, SETUP_LINK_LOST, foreign_mods or i18n, with the window tests in Chrome: 2437 passed,
  59 skipped, 4 failed (`tests/test_gui_u162_res.py`, "no harness output"; the same 4 fail on 96ac35d6 on this PC). The cause is
  local: Edge does not start headless there, and the Chrome stand-in reaches that file only when
  `tests/test_gui_u161_quality_page.py` runs with it; together 35 passed.
- The 4 other window test files: 42 passed. 90 files around the coexist gate, SESSION and the rounds: 1627 passed, 22 skipped.
- Gate LINKS: passed. The whole suite was not run (CI).

## Cost notes

Most turns went to reading the launcher's rounds and the fakes of four test files. The negative control passed at first only
because the new test file could not be collected on the old code; constants that both versions have made it judge behaviour.
