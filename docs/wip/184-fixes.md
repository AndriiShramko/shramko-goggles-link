# Lane 184-fixes (train 1.8.4, first lane)

Branch `lane/184-fixes` from origin/main 732d3c0f (release 1.8.3). Five user-reported bugs, one commit each with its
tests. Push of this branch only; no PR, nothing to main.

## Status

- [x] B-083 (high, privacy): report sanitizer masks `<model prefix>-<serial>` (`e3t-<14>`, `DJI Goggles 2-<serial>`,
  `Integra-...`) in `sanitise` and so in `sanitise_argv`; dict keys of `goggles`/`facts`/rows pass `sanitise` too.
  `orchestrator/feedback.py` `_MODEL_SERIAL`; test `tests/test_feedback_b083_serial.py` (5 passed); related report
  tests 317 passed, 1 skipped; negative control NEG OK (4 of 5 fail on 732d3c0f; the "not a serial stays" case passes
  on both by design).
  Server side (not changed): repo `AndriiShramko/shramko-drony-bydgoszcz`, `api/server.py`, `parse_app_report()` and
  `store_app_report()` (POST `/api/app-report`); it stores `diagnostics` as received (json.dumps of the parsed body
  into `reports/app/<id>.json`), no serial masking there. A server-side mask for old clients belongs there.
- [x] B-075: no driver on the goggles (`parent driver=(none) problem=1`, no MI_xx). `reach_service_mode()` branch
  `e.instance_id is None`: Fatal `NO_DRIVER_FATAL_TEXT` after `NO_DRIVER_LIMIT_S` = 90 s (counted from the first round
  without MI_04), own text `NO_DRIVER_TEXT` when `parent_without_driver(nodes)` (another USB port on the PC itself,
  goggles off and on, restart the PC), the old text kept as `NO_INTERFACE_TEXT` for a half-built list, a
  `NO_DRIVER_STILL_TEXT` line every 30 s. Window: step `no_driver` (step 2 of 5) with hint `NO_DRIVER_HINT`
  (`gui/stream.py` `LINE_STEPS`), keys `py.stream.step.g3.no_driver`, `py.stream.no_driver_hint` in all 14 locales,
  shell.html synced. Test `tests/test_b075_no_driver_wait.py` 4 passed, NEG OK on 732d3c0f; related 316 passed.
  NEEDS NATIVE CHECK: the two new keys in cs, de, fr, hu, id, it, nl, pl, pt-BR, ru, tr, uk, zh-Hans are machine
  translations.
- [x] B-081: foreign adb server killed by our client. `deploy_goggles3.Adb._run` keeps adb's first
  "adb server version (N) doesn't match this client (M)" line in `Adb.foreign_server` (`SERVER_MISMATCH`);
  `note_other_adb()` before each adb restart in `reach_service_mode()` sets `adb.other_adb_seen`; `adb_wait_text()`
  reads `foreign_adb_met(adb)` beside `other_adb_running()`, so the verdict says ADB_NOT_SEEN_TEXT; `adb_evidence()`
  logs the line. Test `tests/test_b081_foreign_adb.py` 5 passed, NEG OK on c245a365; related 355 passed.
- [x] B-070: "Ask for analog" went as an error: `anaReport()` in `gui/ui/shell.html` emitted `report_open` with its
  words in `error`, so `gui/ui/screens/report.html` wrote "Last error:" and built with trigger `error`. Now it sends
  `request`; the report screen writes "Request: ...", picks the Idea chip, builds with trigger `user`. The red status
  line keeps `error`. `tests/test_gui_i18n.py` JS_KEEP gets ' Request: ' (English note for the developer). Test
  `tests/test_b070_ask_analog_request.py` 2 passed, NEG OK on 722b4c6a; related GUI tests 140 passed (static source
  checks; the screen was not run in a browser: that is the lead's browser regression).
- [x] B-020: both N3 refusals of a normal start (`not_goggles3_text()` for code zv300, `refuse_service_mode()`)
  keep the 1.4.0 text and end with `N3_BETA_LINE` (`n3_beta_tail()`): `--experimental-n3-stream
  --n3-firmware=NUMBER` (01.00.0900 / 01.00.0400 only) in the words of `usage()`, or the window's experimental N3
  picture card. `tests/test_n3_report.py` 1.4.0 pin now expects the text + that line. Test
  `tests/test_b020_n3_beta_line.py` 7 passed, NEG OK on 968e997d; related refusal tests 453 passed, 1 skipped.

### Review fixes (adversary verdict FIX on 595c72f0, `C:/dev/ggl-wt/184-fixes-review.md`)

- [x] 1 (high) + 2 (medium), `orchestrator/feedback.py`: `_prefixed_serial()` never cuts a PC or user name
  (KOWALSKI-PC2024AB -> `<host>` again); new `_DJI_SERIAL` for known DJI prefixes, 6-32 letters or digits in any
  case, with a digit or all capitals (so goggles2-bridge, integra-measure, Integra-shaped stay). Test
  `tests/test_feedback_b083_review.py` 33 passed, 13 of them fail on 595c72f0 (NEG OK); report tests 384 passed,
  1 skipped.
- [x] Coordinator, same round (the site's mask `app_mask_serials`, live): `_USB_INSTANCE` ends the instance part at
  `( ) , ;` (the "bridge path: device" line keeps its `)`), and `_DJI_SERIAL` is now the site's `APP_DJI_SERIAL_RE`
  word for word (a digit required; prefixes `(DJI )Goggles 2/3/N3/Integra-`, `Integra-`, `N3-`, `WM170-`, `e3t-`);
  1.8.3's `_GOGGLES_SERIAL` (no digit needed) is gone, so Goggles3-Toolkit, N3-Firmware, Integra-shaped stay on
  both sides. Tests in `tests/test_feedback_b083_review.py` (39 passed; 4 fail on f8dbebd3, NEG OK); report tests
  390 passed, 1 skipped.
- [x] 3 (medium) B-070 Idea chip stuck: `report_open` in `gui/ui/screens/report.html` sets the kind on every open
  (error -> Problem, request -> Idea, a plain open takes back an Idea the window chose; one the person clicked stays)
  and syncs the chips. Behaviour test `tests/test_b070_report_kind.py` runs the screen's real script in Node
  (`tests/b070_report_kind.js`, fake page and api; skipped without node): 4 passed, 3 fail on 595c72f0 (NEG OK).
  The source-line check of the report screen is removed; `tests/test_b070_ask_analog_request.py` keeps the panel's
  emit check. GUI tests 120 passed.
- [x] 4 (lead) B-075: `NO_DRIVER_WAIT_TEXT` first (bare parent; a first driver setup can take minutes), the advice
  `NO_DRIVER_TEXT` at `NO_DRIVER_ADVICE_S` = 90 s while the wait goes on, a line every 60 s, the interface appearing
  later continues by itself, `NO_DRIVER_FATAL_TEXT` only at `NO_DRIVER_LIMIT_S` = 300 s ("within 5 min"). Window:
  `STEP_USUAL_S['no_driver']` = 60, so the hint shows at ~90 s. The two i18n keys are unchanged. Test
  `tests/test_b075_no_driver_wait.py` 5 passed, 4 fail on 595c72f0 (NEG OK); related 357 passed.
- [x] 5 (optional) `own_adb_path()`: an adb.exe at the root of a `_MEI<digits>` folder beside ours (an older one-file
  build still running) or inside `%LOCALAPPDATA%\ShramkoGogglesLink` counts as ours in `other_adb_running()`. Test
  `tests/test_b081_own_older_adb.py` 5 passed, 2 fail on 595c72f0 (NEG OK). Limit: the "server version doesn't
  match" line names no path, so an older build's adb of another version still counts as foreign through it.

### Review round 2 (verdict FIX on 031b1878, "Round 2" in the review file)

- [x] R2-1..R2-3, `orchestrator/feedback.py`: `_DJI_SERIAL` prefix `(?:DJI[ _]?)?Goggles[ _]?(?:\d|N3|Integra)?-` (digit
  rule kept; Goggles-6F5E4D, Goggles-1a2b3c4d5e, Goggles4-6F5E4D masked again); the name guard skips a match only
  when a name covers the serial itself (a user named integra keeps nothing); the generic `_MODEL_SERIAL` hashes the
  whole token, as the site does. The site's regexes are copied in the tests and compared word for word (the site
  gets the same R2-1 change from another worker: NOT VERIFIED here that it landed). Test
  `tests/test_feedback_b083_round2.py` 21 passed, 10 fail on 031b1878 (NEG OK); report and adb tests 480 passed,
  1 skipped.
- [x] R2-4 `own_adb_path()`: ours = our adb, anything inside `sys._MEIPASS` or `%LOCALAPPDATA%\ShramkoGogglesLink`;
  a sibling `%TEMP%\_MEI*` folder is foreign again (item 5's older-build case is dropped with it). Test
  `tests/test_b081_own_older_adb.py` 6 passed, 2 fail on 031b1878 (NEG OK).

Not verified: nothing ran against goggles or USB (task rule); the window screens were not run in a browser (lead's
browser regression); the full gates were not run (lead, once per milestone).

## Cost notes

- 184-fixes (one worker, ~50 replies): most turns went to finding the window side of B-075 (step ids, LINE_STEPS,
  14 locale files) and B-070 (the JS is inline in `gui/ui/shell.html`, whose one-line English i18n table blew a plain
  grep up to 82 KB). Cheaper: agent-map rows for `report_open` / `anaReport` (shell.html, screens/report.html) and
  the window step table (`gui/stream.py` STEPS, LINE_STEPS, STEP_HINT), and a note to grep shell.html with
  `-o '.{0,160}word.{0,200}' | grep -v i18n-en`.
- 184-fixes review round (~30 replies): most turns went to the masker (names-first guard, then matching the site's
  pattern after a second coordinator note) and to writing a Node harness for the report screen. Cheaper: give the
  site's live patterns in the first message, and keep a shared Node page-script harness in tests/ (only the
  headless-Edge one existed). Final run: lane tests 71 passed; related files 916 passed, 1 skipped.
- Review round 2 (~12 replies): cheap because the review named exact lines and patterns; the most turns went to
  re-running the 2-minute related set. Cheaper: one shared pattern module (or a test that reads the site's regexes)
  instead of copying the site's patterns into tests by hand. Final run: lane tests 93 passed; related files 971
  passed, 1 skipped.
