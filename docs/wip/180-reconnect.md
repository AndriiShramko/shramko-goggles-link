# 180-reconnect: B-001, reconnects after short connections (1.8.0)

Branch `wip/180-reconnect` from `train-180` `e6ea3f6`, worktree `C:/dev/ggl-wt/180-reconnect`. Not pushed. No goggles,
no launcher or bridge run, nothing written to any goggles.

## Bug

B-001, 10 reports, latest 17.12 on 1.7.3: Goggles 3 fw 01.00.1600, RTX 5060, ddagrab + NVENC 100 fps. The picture is
confirmed, 10-26 s later the receiver logs `push_frame vop#0: -1001`, the goggles leave ADB and show their home screen,
the program reconnects again and again, on every start.

## Where the loop is

- `shramko_goggles_link.py` `stream_rounds()`: `except eyepiece_pc.GogglesLost` -> pause -> next round
  (`reach_service_mode` -> `deploy` -> `eyepiece_pc.run`). Console and window run the same function (the window through
  `Hooks.stream`, `gui/stream.py`), so one change covers both.
- At `e6ea3f6` this loop was already bounded for this case: I1 (1.7.0) counts connections under `LINK_DROP_S` = 120 s,
  hints at the 2nd, stops after the 5th at the start of the next round, after `reach_service_mode` (ADB up, so
  `stop_once` reaches the goggles). What it lacked: a fixed 3 s pause, no "try again", nothing in the report.
- The second loop (lead's decision, 2nd round): `reach_service_mode()` re-sent the service-mode command (0x64) every
  ~2 s with no count while the goggles stayed in their stock USB mode (home screen). t2-s-report finding 3: a fw 1600
  unit needed 7 and 3 such commands. Most likely what people see as "a loop without a limit". Now bounded in the
  reconnect path only, see below.

## What changed

- `RECONNECT_PAUSES_S = (3, 10, 20, 30)`: pause before the 1st..4th reconnect after short connections in a row. The 1st
  is 1.7.0's 3 s, so a single drop reconnects as before (same lines, same wait). The reasons are in the comment above the
  constant; an estimate, not a measurement. `LINK_DROP_MAX` stays 5. From the 2nd in a row the console says
  `Connecting again in N s (short connections in a row: K of 5).`
- Reach after a stream: `stream_rounds()` calls `reach_within()`, which sets `REACH_DEADLINE` for the reach of every
  round after a stream (`deploy_goggles3.REACH_AGAIN_S = 3 * WD_FINISH_S` = 90 s, an estimate, reasons next to
  `WD_FINISH_S`). Round 3 (review-39 F1, lead): the clock (`reach_clock()`) runs only while the goggles answer on USB in
  their stock mode: it starts at the first service-mode command of such a stretch and is checked before every later
  one (never a 0x64 past it). Gone from USB (`absent`) or on USB but silent (switched off, only charging) stops it: no
  limit, no count, 1.7.3's wait; when they answer again it starts from zero. The stop round after `LINK_DROP_LAST` has
  no limit (the promised stop over ADB holds). Past the limit: `ServiceModeTimeout`, said as `The goggles are on USB
  but did not go into service mode within 90 s.`, counted with the short connections (same pauses; no cable hint);
  if it is the 5th in a row the stop says `SERVICE_MODE_STOP_TEXT` (power cycle, no cable), window end code
  `service_mode_limit` with its own dialog words and the same Try again, console R + Enter; report code
  `service_mode_timeout` only for this case. The limit is cleared in a `finally`; the first start, `--uninstall`,
  `--scan-report` and Analog FPV never set it. The busy (150 rounds) and ADB-attach (150 s) waits keep their own limits
  and words: the clock is not checked there.
- The stop: unchanged text `LINK_DROP_TEXT` (all 14 languages had it). The window's end carries code `reconnect_limit`
  (`gui/stream.py end_extra`); `shell.html` asks a dialog: title, what happened, the I1 advice (USB port on the PC itself,
  another USB-C cable, power cycle; the hint's first sentence left out, coordinator), "Then press Try again", "If it
  repeats, send us a report with Report a problem"; buttons Try again (play icon, as the card's Start again; the bar's
  Start, same settings) and Close. Console: `run()` offers `R` + Enter after that stop
  only (`ask_retry`), main() runs again; `take_instance_guard` keeps the guard this process holds (`HELD_GUARD`).
- Report: `report_build` adds `reconnects`, `reconnectsInRow`, `reconnectLastCode` to the technical facts (group 2) when
  the run reconnected. The code is the receiver's last `dispout ... -NNNN` code of that connection, else the connection's
  cause in plain lower-case words; anything else (paths, adb ids) is dropped.
- The advice names only what the repo already says (I1's texts). No fps, bitrate or encoder advice: docs give none for
  this drop (t2-s-report excludes them, E2 and E3).

## Hypothesis on -1001 (not verified)

docs/wip/t2-s-report.md Q1: `push_frame vop#0: -1001` is printed by our receiver (`dispout.c`) when DJI's
`duss_hal_display_push_frame` says the display queue (6) is full; the frame is dropped, nothing else happens, and the
same burst shows in healthy runs. E2 there excludes -1001 as the cause, E3 excludes stream load, bitrate and fps (drops
also without a stream). So -1001 is most likely a symptom near the drop, not its cause; the open causes are H1-H4 there
(another program on the DJI interfaces, USB resets on the host, fw 1600 leaving service mode, our hooked dji_glasses on
1600). A higher queue load at 100 fps (hwdec.c comment "bursts at 100 fps", 171-native #310: `--fps 100` on a 60 Hz
screen gives -1001 lines) is possible but has no evidence as the trigger; defaults were not changed.

## Checks

- [x] `tests/test_reconnect_limit_180.py`: 30 passed (pauses, single drop as before, reset by a long connection, wait
  line, report facts and the plain code, `report_build`, window end code, page handler, 14 locales, English advice
  only from the repo, headless Edge dialog with Try again -> `home.start`, console R / Enter / other stops, guard).
- [x] Negative control on `e6ea3f6` (launcher, `gui/stream.py`, `shell.html`, `en.json` swapped back): `NEG OK`,
  15 failed, 15 passed (the passing ones are the as-before guards and the 13 locales the swap left new).
- [x] Affected tests (`-k` link_drop, screen_held, gui, window, reconnect, feedback, report, notices, launcher, i18n,
  locale, instance, analog_runner): 1896 passed, 8 skipped, 0 failed.
- [x] `scripts/gates.py --only G1,G2,G5,G6,LINKS`: all five PASS (G6: 0 hard, 1 notice).
- [x] Screenshot (headless Edge, fake API, no goggles): `U:/Temp/goggles-video/180/reconnect/reconnect-limit-dialog-en.png`.
- [x] Round 2 (lead: reach limit; coordinator: dialog text and icon), head before it `cee79159`:
  `tests/test_reconnect_reach_180.py` 8 passed (reach limit after a stream, each timeout counted up to the stop,
  report code `service_mode_timeout`, same dialog, the stop round after five streams ends, first start waits 600 s as
  before, deadline cleared, the real `reach_service_mode` checks it before any USB, 90 = 3 x `WD_FINISH_S`);
  `tests/test_reconnect_limit_180.py` 30 passed (no repeated sentence in 14 languages, play icon in headless Edge).
  NEG on `cee79159` (launcher and `deploy_goggles3.py` swapped): `NEG OK`, 7 failed, 1 passed (the first-start guard
  passes on old code, as it should); with `shell.html`, `en.json`, `zh-Hans.json` too: 13 failed, 25 passed.
  Affected tests (`-k` as above plus deploy, watchdog, service_mode, assistant): 2360 passed, 8 skipped, 0 failed
  (884 s, gates ran at the same time). Gates G1, G2, G5, G6 (0 hard, 1 notice), LINKS: PASS. Screenshot taken again.
- [x] Round 3 (review-39 F1, lead), head before it `60b9854d`: `tests/test_reconnect_clock_180.py` (the real
  `reach_service_mode` on fakes of USB, adb and clock): gone 10 min then home screen (90 s counted from the return, no
  0x64 past it), gone or silent 10 min then service mode (no timeout), a short absence or silence starts the clock from
  zero, no limit = waits as before; after a stream: switched off or unplugged 10 min (absent and silent, short and long
  stream) is no short connection and no `service_mode_timeout`, gone 50 min never stops; the stop round after five
  short streams waits 600 s with no clock and ends with ADB up; goggles answering but never in service mode stop with
  `SERVICE_MODE_STOP_TEXT`, no cable hint, code `service_mode_timeout`, window code `service_mode_limit`; 14 languages;
  ru end text; headless Edge dialog; console R. The three reconnect files: 66 passed. NEG on `60b9854d`
  (`neg_control.py`): launcher alone, 6 behaviour tests failed (`NEG OK`); all 20 changed files, 29 failed, 1 passed
  (no limit = as before). Mutations, one protection put back at a time (scratchpad `mutate.py`, files restored and
  checked): P1a round-2 clock, P1b absent does not stop it, P1c silent does not, P2 stop round with the limit, P3a
  `LINK_DROP_TEXT`, P3b cable hint, P3c window code, P3d shell.html words, P3e console R, P3f translation: all 10
  caught. 172 test files that touch the changed code: 3091 passed, 8 skipped, 1 failed (`test_window_texts_170` key
  list, updated: 29 passed). Gates G1, G2, G5, G6 (0 hard, 1 notice), LINKS: PASS. Screenshot:
  `U:/Temp/goggles-video/180/reconnect/service-mode-limit-dialog-en.png`.
- [ ] Not verified: a live run with goggles (forbidden here); whether goggles on their home screen after a drop really
  answer the handshake (the clock relies on it; silent ones are treated as switched off); the console R + Enter in a real console window (only
  with fakes; after Try again the d1.3 key thread is not restarted unless main() starts it); the dialog in the other 13
  languages on screen (texts checked by test only); the other platforms (Mac app, Linux launcher do not use this code
  path's dialog).
- [ ] For the lead: README/STATUS/release notes lines for 1.8.0; whether 90 s fits real goggles (only a live run tells).

## Cost notes

- Most turns went to finding which existing tests pin the launcher (top-level imports in `test_analog_runner`, a guard
  call per `main()` in `test_launcher_131`): a broad `-k` run after the first commit found them. A list of "tests that
  pin shramko_goggles_link's module shape" in `docs/agent-map.md` would have saved two rounds.
- Round 2: the most turns went to waiting for the long `-k` run (14 min, gates at the same time). Running the gates
  after the tests, and a narrower `-k`, would have been cheaper.
- Round 3: the most turns went to waiting on the 11.5 min run of 172 files (the tool moves waits over 180 s to the
  background) and a first try with `--timeout` (no pytest-timeout here). A short list of the test files that pin
  `stream_rounds` and the window texts in `docs/agent-map.md` would cut that run to a minute.
