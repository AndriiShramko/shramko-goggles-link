# T3-A web360 latency (PLAN, lead chat 20): head turn to picture in the eyepiece for DeoVR and YouTube

> 02.12 ~15:00: «укачивание при задержке - Задержка должна быть 30 миллисекунд, но максимум 60 миллисекунд  укачивание при задержкеукачивание при задержке В идеале 15 миллисекунд. 360 видео просмотров, иначе это абсолютно бесполезно.»

Motion sickness from delay: the delay must be 30 ms, at most 60 ms, ideally 15 ms; otherwise 360 viewing is useless.

> 02.12 ~15:05: «Если больше 60 миллисекунд выпускать можно, только нужно сообщить об этом, что есть значительная задержка. И чувствительно. И чувствительным людям лучше это не пробовать. Но не нужно их руки. Не нужно. Их сильно пугать. Все очень спокойно. Просто сказать, что это еще в разработке и возможно значительно улучшит после следующих тестов или вашей помощи.»

Above 60 ms it may ship, saying calmly that the delay is noticeable, sensitive people had better not try, it is in development and may get much better after tests or with people's help; do not frighten anyone.

> 03.12 ~22:45: «У нас было четкое решение воспроизводить видео с DeoVR сайта и с YouTube … Мы делаем стриминг на очки, а очки, когда вращаешь головой, поворачивают видео в этих браузерах. … мне нужно понимать, что наши очки это хороший инструмент смотреть видео на DeoVR платформе.»

The decision is DeoVR and YouTube in the browser, turned by the goggles' head pose; he must know the goggles are a good tool for DeoVR.

> 01.12 ~18:10 (стенд): «Камера должна видеть частично то, что внутри очков происходит, и монитор одновременно.»

The stand camera must see part of the eyepiece and the monitor at the same time.

> 04.12, after he looked at DeoVR in the goggles (text seen unsent in his chat window, retold by the agent, not a message): "very strong delay, 100 or 300 ms".

He saw a very strong delay, 100 to 300 ms, by eye.

Limit 60 ms, goal 30 ms, ideal 15 ms. Today: estimate ~101 ms at 30 Hz, ~84 ms at 60 Hz plus panel (not a measurement).
Code read at `t3-a-web360` `db77e2d`. Nothing here was run on goggles.

## 1. Budget: IMU sample to light in the eyepiece

| # | Hop | Today (ms) | Source | How it will be measured (stage) |
|---|---|---|---|---|
| 1 | goggles IMU sample -> EP_POSE leaves the bridge | unknown | none | L1: PC receive time minus `ClockFit.to_pc(pose['t_dev_us'])`, if `t_dev_us` is the sample time (read in `goggles-mods/` first, read only) |
| 2 | USB read of the pose (bridge -> `reader_loop` `sock.recv`) | unknown, in #1 | the reverse direction B p95 4.88 (G8 latprobe) is the only analogue | L1, inside #1 |
| 3 | `ep.parse_pose` + `stats['pose']` write | < 0.1 | estimate (struct unpack, dict) | not measured, below clock noise |
| 4 | pump wait (`Web360Session._loop`) | 0..15.6, mean ~8 | measured here: `time.get_clock_info('monotonic')` = GetTickCount64, 0.015625 s on Python 3.11.9 (the build's and the live runs' Python); pose 64 Hz in all 5 live runs (live360w) while UDP copy is 100 Hz | L1 stamp `pump` = send time minus `pose_t`, perf_counter |
| 5 | CDP send + `Runtime.evaluate` in the page | in #6 | `adapter.set` is `send_nowait`; `mark(t)` carries the PC send time, so `__gglLat.d` starts at the send | L1 splits it: page time of `mark` minus send time (offset from `_pull`) |
| 6 | browser applies and draws | p95 49 @30 Hz, 32 @60 Hz | measured `__gglLat.d`, live360w p1 / p3 (`session.py` rAF hook) | L1: p50/p95 per status line (already), plus pose seq per rAF |
| 7 | display mode / DWM compose to the screen | 0..33 @30 Hz, 0..17 @60 Hz | estimate; `d` ends at the next rAF, not at the present | L1 GoPro: marker -> monitor picture change |
| 8 | capture (ddagrab waits for the next present) | in A | latprobe A includes it | L1 latprobe per mode |
| 9 | encode + pipe + `FreshQueue` | A present->send p50 35.9, p95 44.4 | measured G8 latprobe 2026-12-03 (`train-2-g8.md:105`), h264_qsv 100 fps; PC refresh of that run not recorded; NOT the web360 config (NVENC on RTX 4090, 30/60 Hz) | L1: `latprobe --target fake` on this PC at 30 and 60 Hz; the session's own `latency.FrameJoin` A when the capture clock is trusted |
| 10 | USB send -> goggles receive (B) | p95 4.88 | measured G8 latprobe | session `FrameJoin` (existing line) |
| 11 | goggles receive -> decode -> display push (C) | p95 4.56 | measured G8 latprobe | same |
| 12 | panel: push -> latch -> scan-out -> OLED light | 0..30 | estimate (t2-c: <= 2 panel periods + ~10 ms) | L1 GoPro: monitor change vs eyepiece change, minus #8-#11 |

Sum (#6 + #8..#11, the report's way): ~101 @30 Hz, ~84 @60 Hz; with #4 (+8) and #12 (0..30): ~92..122 @60 Hz,
~109..139 @30 Hz, + #1 (agrees with "100 or 300 ms"). Largest: draw #6 (49/32), A #8-9 (p95 44), panel #12 (<= 30).

## 2. Stages (one agent each, at most 30 replies)

Order (section 7 says why): L1, L2, L5, L6, L3, L4. No adb or launcher outside a lead's live run (goggles lock).
### L1 measurement instead of the estimate (code with tests, then one live run by the lead)
- Entry: `eyepiece_pc.reader_loop` (receive stamp), `web360/session.py` `_loop`, `_send`, `_pull`, `status_line`,
  the `__gglLat` page script (`L.mark`, rAF `f`), `latency.FrameJoin.stats`, `tools/latprobe/latprobe.py --target fake`.
- Status line: `lat: pose->pc | pump | page | draw p50/p95 | cap->send | send->push` (ms p95, `?` unknown); all
  stamps perf_counter/perf_us, never `time.monotonic`. FS_LEFT line logs `hasFocus`, `visibilityState`, foreground
  window (defect "full screen closed" twice). latprobe fake on this PC at 30 and 60 Hz, NVENC: A per mode.
- GoPro chain, no person: test-only env switch `SHRAMKO_WEB360_POSE_STEP=<deg>` (like `SHRAMKO_RX_METRICS`, absent
  = unchanged): the pump replaces the head pose by a yaw square wave (every 2 s) and at each edge flips a top-most
  marker window (latprobe method, `DwmFlush`). The camera sees marker, monitor and eyepiece at once (owner 01.12);
  a script finds the luminance change per region at 240 fps (4.2 ms): marker->monitor (#5-#7), marker->eyepiece
  (#4-#12), >= 20 edges, p50/p95. Depends on t2-c stage 4 (camera stand: placement, clip to the PC; open). The
  switch can also replay a recorded pose log (a step has infinite speed: L3 is judged only on replayed motion).
- Readiness: tests with fake CDP and pose source (stamps present, `?` when missing, switch absent -> pose
  untouched); NEG on `db77e2d`. Live proof: GoPro marker->eyepiece p95 on DeoVR, with the status hops of the run.
- Unmeasured: #1 if `t_dev_us` is a send stamp; IMU filtering inside the goggles; a real head (synthetic pose).
- Gain 0 ms (replaces the estimate). If the camera analysis fails: hops still print, honest text stays on.
### L2 pose pump at the goggles' rate (code with tests)
- Entry: `session.py` `_loop` (`time.monotonic()`, `period - 0.0005`, `sleep(0.002)`), `read_pose`;
  `eyepiece_pc.reader_loop` (`stats['pose']`, `pose_t`); `Web360Link.pose`.
- Cause: with 15.625 ms ticks `now - last_send >= 0.0095` holds once per tick = 64 Hz. Fix: perf_counter; wake on
  a new pose (seq + `threading.Event` from `reader_loop`); move the 0.5 s `cdp.evaluate(DETECT, timeout=3.0)` off
  the pump thread (it blocks the pump for its round trip). Same file, YouTube double `head tracking on`: after an
  ad on the same page say `head tracking on again after the advertisement` (fixture test).
- Readiness: fake 100 Hz pose + injected 15.625 ms clock -> >= 98 sends/s, pose age at send p95 <= 2 ms; NEG on
  `db77e2d` shows ~64. Live: status `pose 98-100 Hz` on DeoVR and YouTube.
- Gain: mean ~8, worst 15.6 ms of pose age, no 64-of-100 judder. Fail: rate stays 64, seen in the status line.
### L5 display mode of 60 Hz or more for the session (code with tests, live run)
- This PC (EnumDisplaySettingsW, read here): RTX 4090 `\\.\DISPLAY1` now 3840x2160 30 Hz; 60 Hz only at 2560x1440
  and 1920x1080/1200/1440; nothing above 60 Hz.
- Entry: new `web360/display.py` (ChangeDisplaySettingsExW, `CDS_FULLSCREEN`); mode reader `gpu_probe`
  (gpu_probe.py:115); `Web360Link.picture`, `web360_stop`; `parse_args` `--web360-display auto|keep`. Choice: highest
  refresh >= 60, then largest size >= 1920x1080 (2560x1440 here), streamed monitor only, only if refresh < 60.
- Readiness: fake user32 tests (choice, restore on stop and exception, `keep` = no call); live: draw p95 at the new
  mode, restore after stop, Ctrl+C and `taskkill /F` (section 5).
- Gain: draw p95 49 -> 32 (p1 vs p3, -17 ms) + half a compose (~-8). Fail: refused -> one line, current mode.
### L6 capture rate and autotune steps under `--web360` (code with tests, live run)
- Entry: `encoder_command` (`ddagrab=...:framerate=%d`), `_stream_one`, `apply_plan`, `ask_step_up`,
  `autotune.StepPolicy.up/down`, `FreshQueue` (clock `time.monotonic`, `FRESH_PERIODS = 2`).
- Without L4 a frame above the refresh has no new picture: capture = refresh, no step-up above it under
  `--web360`; with L4 capture 100 (new crop per frame).
- 103 drops at 60 Hz came at `send 77.0 fps` in a step-up: limit 2 x 13 = 26 ms judged with a 15.625 ms clock.
  Hypothesis: quantized age; test: `FreshQueue` with an injected coarse clock at 77 fps drops, perf_counter not.
  Start drops 23-50 (browser start, full screen) counted apart as `start`. Encoder by A (NVENC vs QSV, L1 latprobe).
- Readiness: tests with NEG; live 0 late drops after start on DeoVR 60 Hz for 5 min. Gain: no frozen frames;
  A gain unknown until L1. Fail: `--web360-fps` keeps the old rate.
### L3 prediction of the pose ahead (code with tests, live run with the replayed pose)
- Entry: reuse `vr360/pose_predict.PosePredictor` (5-pose slope on `t_dev_us`, low-pass 0.2, dead band 10 deg/s,
  rate clamp 300, tested in t5-a) in `session._send`; `--web360-predict-ms auto|0..80` like `predict360_ms`, auto =
  L1's chain + a constant for #1/#12; web horizon cap 80 ms (error grows with its square); key P toggles (free).
- Readiness: tests: +-0.05 deg noise at rest -> output within 0.01 deg (no jitter); 100 deg/s ramp -> lead =
  horizon +-10 %; stop -> overshoot <= 2 deg, settled in 100 ms; 0 and P = raw pose; NEG. Live: replayed pose
  log, GoPro error at onsets and stops.
- Gain: steady turns lose up to the horizon (<= 80 ms) of felt delay; turn onsets nothing. Fail: overshoot or
  wobble -> P or `0`; status shows `predict N ms` / `predict off`.
### L4 late shift in the sender (spike, then code with tests, live run)
- Idea: the browser draws a wider view; the sender crops 1920x1080 at an offset = newest pose minus the pose the
  frame was drawn with. Removes #4-#7 for yaw/pitch within the margin; a new view per captured frame even at 30 Hz.
- Pose of a captured frame: the page logs (pose seq, rAF time) per frame in `__gglLat`; the sender maps the capture
  time (trusted capture clock, `stats['capture_clock']`) to the last frame presented before it.
- Blocker first (spike, no goggles): the crop offset must change at runtime inside ffmpeg. `crop` takes commands
  (flag `C` in this PC's Shutter Encoder ffmpeg) but `zmq` is MISSING there (checked `-filters`); `sendcmd` reads
  ahead. Try the CLI stdin command `c` with `testsrc`, measure command->frame delay; installer ffmpeg not checked.
  No channel under 5 ms -> L4 blocked.
- Geometry: 2560x1440 gives 320/180 px margin (~+-11 deg yaw at a 70 deg view); 1920x1080 none (L4 off). Roll
  only if the spike finds it cheap. Planar-shift error checked against the site's render at the offset pose.
- Readiness: tests of offset math and frame-pose mapping, NEG; live GoPro marker->eyepiece with and without.
- Gain: #4-#7 for small turns (~40 @60 Hz). Fail: the crop clamps at the edge (lags again, no black);
  `--web360-late-shift off`.

## 3. What the chain can reach on the PC side alone
Floor with L2+L5+L6 and a perfect L4: #1 + A (p95 44, incl. capture wait) + B 5 + C 5 + #12 (0..30) = 54..84 + #1.
Raw under 60 only if #12 + #1 <= ~6 and A holds: not expected. Without L4: 84..114 @60 Hz. No stage brings the RAW
chain under 60 PC-side; L3 (with L4) can bring the FELT delay of smooth turns under 60, not turn onsets.

## 4. Device safety
Default kept: nothing on the goggles changes (no receiver change, no new write; L1 reads `goggles-mods/` source and
uses existing `EP_POSE`/`EP_PONG`/`EP_FRAME`). Raw under 60 needs the crop next to the panel: "late crop on the
goggles" is a later, separate plan with a device-safety adversary (section 3 arithmetic). Not designed here.

## 5. Owner's PC safety
- Display mode (L5): `CDS_FULLSCREEN` (not saved); restored by `ChangeDisplaySettingsExW(name, NULL)` on stop,
  in `finally` and `atexit` (`_web360_close_all` exists). Kill or interpreter crash: Windows should drop a
  `CDS_FULLSCREEN` mode when the process ends: NOT verified, L5's live run uses `taskkill /F` and reads the mode.
  If not: state file `%LOCALAPPDATA%/ShramkoGogglesLink/display-mode.json` written before the change and read at
  every start (restore, one line), plus `--restore-display`. The live tool's `modeset.ps1` covers live runs only.
- Browser profile: own, unchanged. Pose-step switch: env variable for tests and live runs only. No
  `timeBeginPeriod` (perf_counter makes it unnecessary).

## 6. Honest text
While the camera-measured p95 is above 60 ms or unmeasured (this train), once at `head tracking on`: `web360: the
picture follows your head with a noticeable delay for now. If you easily get motion sick, better not to try it yet.
This part is still in development and may get much better after the next tests or with your help: <issues link>`.
No number, no warning heading. Off only by a constant the lead sets after a GoPro p95 <= 60, never by the estimate.

## 7. Challenges to the lead's defaults
1. L2 is the clock, not the goggles: `time.monotonic` = 15.625 ms on Python 3.11.9 (build Python,
   `scripts/build_onefile.ps1:6`; venv313 QPC 1e-7). The same clock runs `FreshQueue` and `StepPolicy`: L6's drops
   may share the cause. L1 stamps with perf_counter from day one.
2. L5 before L3/L4: measured -17 ms, small, and L4 needs its mode (margin). L4 last: unresolved blocker (no runtime
   crop channel; `zmq` missing) and the most code.
3. A (p95 44, from a QSV 100 fps run of another config) had no stage: added to L1 (measure) and L6 (encoder by A).
4. Auto horizon: the in-process number misses #1 and #12; a constant stands in until the camera number.
5. 60 ms raw is not reachable PC-side (section 3); the later receiver plan is the only path to 30.

## Status
- [x] Plan written (this file), code read at `db77e2d`; mode list and clock resolution read on this PC
- [ ] L1 measurement: stamps, FS_LEFT details, latprobe fake 30/60 Hz, pose-step switch, GoPro analysis
- [ ] L2 pump at 100 Hz (perf_counter, event wake, DETECT off the pump), YouTube double line
- [ ] L5 display mode >= 60 Hz, restore incl. kill, `keep`
- [ ] L6 capture = refresh, no step-up above it, FreshQueue clock, start drops counted apart, encoder by A
- [ ] L3 prediction (PosePredictor, auto horizon, P, 0)
- [ ] L4 spike (runtime crop channel), then late shift
- [ ] Live: L1 GoPro baseline; after L2+L5+L6; after L3; after L4

## Not verified
- Hops other than #4 (clock read here), #6 (live360w), #9-#11 (G8, other config): not run (planning; RULE 2).
- `t_dev_us` = IMU sample time (not read in `goggles-mods/`); `CDS_FULLSCREEN` revert on kill; ffmpeg stdin `c`
  latency; installer ffmpeg filters; FreshQueue quantization as the 103-drop cause; `full screen closed` in p1.

## Cost notes
- Planning: ~24 replies; most to find pump/FreshQueue/autotune slices, 6 to cut the file to 170 lines. Cheaper: an
  agent-map row "web360 pose path" (reader_loop -> Web360Link.pose -> session._send -> __gglLat); write short first.
