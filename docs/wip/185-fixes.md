# Lane 185-fixes (train 1.8.5)

Branch `lane/185-fixes` from origin/main 690f4a3f (merge of PR #424, release 1.8.4; it holds train-184 62a941c5).
Four fixes, one commit each with its test and a negative control (neg_control.py). Plain push of this branch only;
no PR, nothing to main. No goggles, no launcher runs, no goggles lock.

## Status

- [x] B-082 (bridge): capture ended mid-stream. `orchestrator/bridge_goggles2.py` `run_bridge()`: a
  `Capture ended` RuntimeError after the engine's `streaming` event (picture on), with no Stop, no window close and
  no refusal, builds one new `BridgeEngine` on a fresh jsonl (`capture_restart_log_path`: goggles-bridge's EventLog
  opens with 'x') and runs it; logged (`CAPTURE_RESTART_LOG`, the window line `CAPTURE_RESTART_TEXT`); once per run.
  A second end or a restart without picture: `capture_ended_hint(..., mid_stream=, restarted=)` gives
  `MID_STREAM_END_TEXT` (ddagrab too; without mid_stream the old '' stays, as tests r22 and capture_hint pin).
  `log_encoder_tail()` writes the last 25 lines of the encoder log (progress runs collapsed) into the run log at the
  restart and at the final error, so the report's `runLog` carries it through `feedback.sanitise` (no new
  diagnostics key: the site allowlists keys). Normal path: no added work. Test
  `tests/test_bridge_b082_capture_restart.py` 7 passed; NEG OK on 690f4a3f (5 of 7 fail; the "before any picture"
  and "normal run" cases pass on both by design). Related (bridge_*, r22, gui_bridge_honest, feedback*, u161)
  577 passed, 27 skipped. Not live-checked (no goggles in this lane).
- [x] F2 (eyepiece): a picture-stall retry during an adb freeze goes to the reconnect loop.
  `eyepiece-pc/eyepiece_pc.py` `_stream_one()`: in RETRY, a retry that ends 'lost' by a link timeout (`session`
  now sets `result['lost_timeout']` from the OSError type; text 'timed out' also counts) or raises a timeout
  (GogglesLost of a timed-out connect, a raw socket.timeout) ends the run with GogglesLost after one line
  `LINK_FROZEN_LINE` (`link_timed_out()`, `_link_frozen_in_retry()`), so the launcher's reconnect loop takes it, as
  when the send times out first (Q1-Q4). A receiver that closes the connection (t3-b r1 F1, 'closed'), a refused
  connect and every other end of the retry still end with PictureStopped; NORMAL state unchanged. Test
  `tests/test_f2_retry_link_frozen.py` 6 passed; NEG OK on 690f4a3f (4 of 6 fail; the two "as before" cases pass on
  both by design). Related (45 files that use _stream_one / PictureStopped / GogglesLost / picture_state /
  lost_cause) 698 passed, 30 subtests passed. Not verified: a real send timeout setting `lost_timeout` (no test
  drives a full send buffer; P1's text 'timed out' is covered by the text rule) and the launcher side live.
- [x] B-070 note (G8 1.8.4 N1): `gui/ui/screens/report.html` `report_open` compares the trimmed note with
  `lastAuto.trim()` and cuts by that length, so a request ending in "run_log: " is replaced by the error sentence and
  the person's own words after it stay. Node harness `tests/b070_report_kind.js` got an `append` step; two cases in
  `tests/test_b070_report_kind.py` (6 passed); NEG OK on 690f4a3f (the 2 new fail, the 4 old pass). Related
  (b070_ask_analog_request, gui_180_report_email, gui_u161_s2, gui_ui_rules_c, gui_contract) 126 passed.
- [x] gates.py: `--only LINKS` with a missing link is a failed check, not a crash. `main()` sets `limit = 0.0` beside
  `timed_out` for every gate, so `failure_report()` of a failed LINKS (in-process, no time limit) no longer raises
  UnboundLocalError. Test `tests/test_gates_report.py::test_missing_link_is_a_failed_links_check_not_a_crash`;
  file 6 passed; NEG OK on 690f4a3f. `python scripts/gates.py --only LINKS` on this branch: PASS, 0 missing.

- [x] Adversary review of f117f08b (SHIP, `C:/dev/ggl-wt/185-fixes-review.md`), L1-L6 fixed:
  L1 `encoder_log_tail` no longer cuts lines before the sanitiser (LINE_MAX cuts after masking); L2 a restarted
  engine's 'No video from display' gets `MID_STREAM_END_TEXT` (restarted); L3 a Stop or window close that races a
  capture end gives no mid-stream hint; L4 the restarted engine gets what is left of `--bridge-seconds`
  (`RESTART_MIN_LEFT_S` 1 s: less left, no restart); L5 tests for the `closed` and refusal guards; L6
  `link_timed_out` reads only `lost_cause` / `lost_timeout`, never `err` (ffmpeg's tail). Tests: B-082 file 15 passed
  (8 new), NEG OK on f117f08b (6 fail: L1 x2, L2, L3, L3/L5 close, L4; the L5 refusal test and the "no video without
  restart" test pass on both by design); F2 file 9 passed (3 new), NEG OK on f117f08b (the L6 closed case fails) and
  on 690f4a3f for the `session()` lost_timeout test (both cases fail). Related at 09951fd9: bridge set (bridge_*, r22,
  gui_bridge_honest, feedback*, u161) 585 passed, 27 skipped; eyepiece set (45 files) 701 passed, 30 subtests passed.
  Not mutation-tested: the L5 refusal test passes on f117f08b, where the guard already existed.

Pushed: `lane/185-fixes` (plain push). Not done here by rule: whole suite, all gates, live goggles runs (the lead).

## Cost notes

- 185-fixes: most turns went to item 1 (reading the bridge run loop, the Reporter events and the upstream engine to
  learn that EventLog opens its jsonl with 'x' and READY is the 'streaming' event, and that the site allowlists
  report keys); an agent-map row for "bridge engine events and run loop (`run_bridge` try block, Reporter.on_*)" and
  one for "report diagnostics keys are allowlisted by the site (GROUP_KEYS)" would have saved about 5 turns. The
  related-test run for F2 (45 files, 3.5 min) went to the background; running only the shown_guard files would do.
- 185-fixes review round: the L-fixes were cheap (one test file each); the 4 min eyepiece set again cost the most wall
  time. A smaller related set (shown_guard*, f2, eyepiece retry tests) would do for a change inside link_timed_out.
