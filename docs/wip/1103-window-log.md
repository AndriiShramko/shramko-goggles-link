# Lane 1103-window-log (for 1.10.3)

Base: `origin/main` 1d3a583b (v1.10.2). Two pieces: A, the window warns while the analog package writes to the goggles'
system memory; B, the PC log can answer "did the PC stall before the disconnect".

## Status

- [x] B. `eyepiece-pc/eyepiece_pc.py` `LoopTurns`: `picture flow 3 s: at 183.2 s | frame bytes ...` (one monotonic clock for
  the whole run, `args.loop_t0`, it goes on over reconnects) and one line for a time over 2 s between two turns of the send
  loop. Tests: `tests/test_1103_pc_stall_line.py`.
- [x] A. `gui/analog_runner.py` reads the package's three lines from `run.log` (`stay_line`, event `stay`); `gui/analog.py`
  gives them to the page (snapshot `stay_on`, `charge_first`); `gui/ui/shell.html` shows them in the panel and in the bar of
  every screen; `gui/host.py` asks before the window closes (event `close_ask`, answer `analog.close_window`). 9 texts in 15
  languages. Tests: `tests/test_1103_stay_on.py`, `tests/u1103_stay_fake_api.js`.

Round 2, after an independent reader (his findings by number; each one was seen to fail on e1b9c2b7 first):

- [x] 1. The window never closes while a run writes or the last minute runs. `AnalogApi.wait_over` is the last step of X, "Close
  when it is over", a page that is gone and a signal: this window's runner is idle, no run of another window lives, `stay_on()`
  is None. `closing()` lets nothing new start, and an Update ends after its first step.
- [x] 4. The page asks for the snapshot every 2 s also while a run of another window lives, from the page load on, so the second
  KEEP of an Install shows too.
- [x] 5. A second X leaves the question open, and another open question is answered first. No "no" goes out by itself.
- [x] 7. The stall line of a write names no side: "the send loop stood still for N s ..., in a write to the goggles or in other
  work: the PC or the goggles can be the cause". "The PC did not answer" stays for a wait that a running PC ends in 0.5 s.
- [x] Tests for `wire_analog_close` in `build()`, the question at page load and `turns.skip()` in a real step-down.
- [x] 6. A window opened within a minute of a run that died with the last one says "one more minute".
- [x] 8. An answer older than an `analog` event is dropped.
- [x] 9. The last stall line is written after the encoder has ended.
- [x] 11, two of three: "switch them off and on" of an Update shows only after the minute; "even if another line here says
  otherwise" is in `analog.stay.on` too, 15 languages. Not done: see "Left".
- [ ] 10: see "Left".

## Conditions for offering analog v0.8.0

Not part of this lane, and nothing here covers them. Until each is done, a version of `STAY_FROM` (0.8.0) or later must not be
offered on that path:

- **Mac app** (finding 2): its window gets `stay_on` and `charge_first` in the snapshot and shows neither, and Quit asks nothing
  (`mac-app/app/Sources/GogglesLink/GogglesLinkApp.swift`). Either the Swift window gets the warning, the battery line and the
  question, or the Mac backend holds back these versions.
- **N3 with one button** (finding 3): `gui/analog.py` `n3_package()` has no upper limit of the version, and that path runs the
  package outside this runner, so there is no warning, no held Stop and no held close; its text `goggles.n3_analog_what` says that
  nothing is written to the system area. Either it goes through the same warning, or it takes versions before 0.8.0 only.

## Left

- 10. Windows shuts down during a write: the window only puts its question, behind the shutdown screen, and does not go on by
  itself after OVER. The reason text of the shutdown block is there. More than two lines, and pywebview does not say who closes the
  window; it needs a try on a real shutdown.
- 11, last part. The "Goggles -> PC" tab always says how to unplug the goggles, and its Start is not refused while analog
  writes (`gui/recv/api.py`, as in 1.10.2). A refusal belongs into two starts and `can_start` of that module, with its own tests.
  The warning in the bar stands on that screen too and says that it comes first.
- 6, rest. A run that died in the write more than a minute ago: the package's `status` can tell whether the system area is
  still open (`result.tgd.vendor_ro`), and nothing in `gui/` reads that.

## Decisions

- 1: with nothing known to write there is an end to the wait: `STAY_MORE_S` (60 s) after the last sign of a write. That is a run
  of another window whose log says nothing or OVER (an older package never says it), or a step of the panel that hangs.
  While the last line is KEEP and the process lives there is no end to it: that is the rule itself.
- 1: the second step of an Install (`usb-off`) still runs when the window closes: without it the goggles stay in the analog's own
  USB mode. Everything else gets the answer `busy`.
- 1: X in the minute after NOT SURE does not ask, it waits for the rest of the minute.
- 1: when a step of the stop raises, the wait still comes before the window goes.
- 1: the program's update only opens the download page: no close path of its own. The exits without a window (an exception of
  the window's loop, `atexit`) wait for this window's own run only, as before: nobody sees a message there.
- 5: a second X is not taken as a yes: a double click would then close a window whose person answers "keep it open". When the
  page does not answer at all, X closes as ever once the writing is over.
- 6: a record of a run that is over counts only when its log is younger than a minute. An older one needs a Check.

- A: `needs_risk` was NOT shown before the person agrees, and is not now: the program always passes `--accept-risk` after its
  own consent box (and always for Stop and Remove), so the package never answers with that text. The package that
  holds it is often not downloaded yet when the person agrees. So the panel says the same in its own words
  (`analog.charge_first`) above the buttons, for analog v0.8.0 and later only (`STAY_FROM`). Other versions look as before.
- A: a Stop, or the end of the window, during a write waits: `stop.request` is written after OVER or NOT SURE. The run's log is
  read at that moment too, because the window looks at it every 0.2 s.
- A: a run that ends without OVER counts as NOT SURE, also a run of a window that was ended by force (its log is read).
- A: the PC does not go to sleep while a Try or its End writes. The other verbs had this already.
- A: after "Close when it is over" and a NOT SURE the window stays for that minute, then it closes.
- A: a closed browser tab cannot be asked by Python: there the browser asks (`beforeunload`).
- B: the stall line starts with `Low picture rate:` like the "picture frozen" lines of 1.8.6. So the launcher always logs it,
  the watchdog never takes it for progress, the Mac backend knows it, and no prefix list changes.
- B: the wait for a picture ends after 0.5 s by itself. A longer wait is the PC. A gap in the loop's own work can also be a
  write that the goggles do not take, and the line then names both.
- B: a restart of the encoder inside the loop is no stall: it has its own lines.

## What was run

- B, 29.12, `venv313`, only the files that cover the change: `test_1103_pc_stall_line` 10 passed; with it `test_b006_low_fps_182`,
  `test_186_queue_freeze`, `test_shown_guard`, `test_sender_stall`, `test_f2_retry_link_frozen`, `test_idr_wait_slow_capture`,
  `test_resume_after_pause`, `test_deadman_progress`, `test_187_capture_pace`: 259 passed, 1 failed in 181 s
  (`test_no_keyframe_after_a_pause_still_restarts`, a test on real time; alone it passed 3 of 3 with the change and 1 of 1
  without it). `mac-app/backend/tests/test_gl_session.py` 50 passed, 1 skipped.
- B, negative control: with the old `eyepiece_pc.py` 9 of the 10 fail (`neg_control.py`: NEG OK). The tenth is the short write
  that must give no line.

- A, 29.12, `venv313`: `test_1103_stay_on` 38 passed (the page in headless Chrome: Edge gives no output on this PC).
  With Chrome put in the place of Edge: `test_gui_clean_stop`, `test_gui_exit_waits`, `test_gui_adversary`,
  `test_gui_stop_at_selinux`, `test_gui_ui_rules`, `test_gui_i18n`, `test_i18n_all_keys`, `test_n3_onebutton` 218 passed.
  As they are, with Edge: 3 of `test_gui_i18n` and 2 of `test_analog_panel` fail with "no harness output"; the two of
  `test_analog_panel` failed the same way before the change.
- A: `test_analog*`, `test_171*`, `test_172*` (without the files with `adb` or `tg_` in the name) and `test_1103_stay_on`:
  636 passed, 4 skipped in 127 s, with Chrome in the place of Edge.
- A, negative control: `neg_control.py` with the old `shell.html` alone: NEG OK (the page test fails). With all five old files:
  NEG OK too, but there the test file cannot even be loaded, so the next line is the real proof for Python.
- A, the tests see the old behaviour: with one line of the change taken out at a time (8 places: Stop at once, no NOT SURE at
  the end of a run, no look at the whole log, no question, no last minute, no end of the minute, no message in the page, the
  message scrolls away) 1 to 3 tests fail each time.
- `mac-app/backend/tests/test_gl_analog.py`, `test_mac_analog_bundle` 30 passed.
- The looks: screenshots of the panel open and closed, the question and the battery line (headless Chrome, 1100 x 760).

- Round 2, 29.12, `venv313`, Chrome in the place of Edge: `test_1103_stay_on` 60 and `test_1103_pc_stall_line` 13 passed.
  - The same B neighbours as above with `test_step_down`: 266 passed in 181 s. `test_analog*`, `test_171*`, `test_172*` (same
    choice) with `test_1103_stay_on`: 656 passed, 4 skipped. `test_gui_i18n`, `test_i18n_all_keys`, `test_gui_ui_rules`,
    `test_analog_panel`, `test_analog_texts_1412b`, `test_n3_onebutton`, `test_gui_clean_stop`, `test_gui_exit_waits`: 218 passed.
    `test_gui_adversary`, `test_gui_exit_receive_close`, `test_analog_release` with the close tests, on the last state: 146 passed.
    Mac `test_gl_analog`, `test_gl_session`: 75 passed, 1 skipped.
  - The reader's claims about the close and the restart: 14 of the new tests fail on e1b9c2b7.
  - 20 single pieces taken out, one at a time, on a copy: 1 to 11 tests fail each time. Among them the four that no test saw in
    round 1: `wire_analog_close` in `build()`, the question at page load, `turns.skip()`, the early end of the sleep block.

## Not verified

- Round 2: no real shutdown of Windows, no real second window: the run of another window is a log file and a journal record.
- Nothing was run against goggles, adb or USB, and no package that prints the three lines was here: the lines are the ones of
  its contract.
- The real program window (WebView2) was not opened. The page was checked in headless Chrome, the close in `Program`'s tests.
- The Mac window (`mac-app/`, Swift) gets `stay_on` in its snapshot but does not show it: not part of this lane.
- The one-button N3 path runs the package by itself (`orchestrator/n3_onebutton.py`): not read, by the lane's limits.
- The texts in the 13 languages other than English and Russian have no native reader yet.

## Cost notes

- Round 2: the most turns went into reading the same three files again after the context was cut. The probes of the reader, kept as
  files, saved writing them: his four sequences became tests at once.
- Most turns went into reading: `gui/analog.py`, the runner, the host and the shell script came whole, and `docs/agent-map.md` has
  no row for the analog panel. A row "runner event -> `AnalogApi._on_event` -> snapshot -> `anaRender`" would save about four.
- Edge gives no headless output on this PC, Chrome does: a shared "first browser that answers" helper for the page tests would
  make the known failures here pass.
