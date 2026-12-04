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

Sum today, the report's way (#6 + #8..#11): ~101 @30 Hz, ~84 @60 Hz; with #4 mean (+8) and #12 (0..30):
~92..122 @60 Hz, ~109..139 @30 Hz, plus #1 unknown. This agrees with the owner's "100 or 300 ms".
Three largest hops: browser draw (#6, 49/32), capture+encode A (#8-9, p95 44), panel (#12, up to 30, unknown);
next is the pump (#4, up to 15.6).

## 2. Stages (one agent each, at most 30 replies)

Order proposed (section 7 says why it differs): L1, L2, L5, L6, L3, L4. Device rule for all: no adb, no launcher
start outside a live run the lead names; live runs are the lead's, under `C:/dev/.goggles-lock`.

### L1 measurement instead of the estimate (code with tests, then one live run by the lead)
- Entry: `eyepiece_pc.reader_loop` (pose receive stamp, perf_us), `web360/session.py` `_loop`, `_send`, `_pull`,
  `status_line`, the `__gglLat` script (`ENGAGE`-time JS, `L.mark`, rAF `f`), `latency.FrameJoin.stats`,
  tool `tools/latprobe/latprobe.py --target fake`.
- Status line gets `lat: pose->pc a | pump b | page c | draw p50/p95 d | cap->send e | send->push f` (ms, p95; `?`
  when unknown). Every time used is `time.perf_counter`/`perf_us`, never `time.monotonic` (15.6 ms on 3.11).
- FS_LEFT line also logs `hasFocus`, `visibilityState`, foreground-window title (for the "full screen closed
  twice" defect).
- latprobe fake on this PC (no goggles, no browser): 30 Hz and 60 Hz modes, NVENC; A p50/p95 per mode.
- GoPro chain, no person: test-only env switch `SHRAMKO_WEB360_POSE_STEP=<deg>` (like `SHRAMKO_RX_METRICS`, not
  a user option, absent = unchanged): the pump replaces the head pose by a yaw square wave (+deg / 0, every 2 s)
  and at each edge flips a small top-most marker window (latprobe marker method, `DwmFlush`). The camera sees
  marker, monitor and eyepiece in one frame (owner 01.12). Analysis script: luminance change per region at
  240 fps (4.2 ms) -> marker->monitor (#5-#7) and marker->eyepiece (#4-#12); >= 20 edges, p50/p95.
  Depends on the t2-c stage 4 camera stand (open): GoPro placement and how the clip reaches the PC.
- Optional realistic motion: the same switch replays a recorded pose log (from a person's run) instead of steps;
  needed to judge L3, since a step has infinite speed and prediction cannot help it.
- Readiness: tests with a fake CDP and a fake pose source (stamps present, `?` when missing, switch absent ->
  pose untouched); NEG on `db77e2d`. Live number that proves it: GoPro marker->eyepiece p95 on DeoVR at the
  current mode, plus the status hops of the same run.
- Stays unmeasured: #1 if `t_dev_us` is a send stamp and not the IMU sample time; IMU filtering inside the
  goggles; a person's head motion (GoPro sees a synthetic pose, not a head).
- Gain 0 ms; it replaces the estimate. If the camera analysis fails: the in-process hops still print; the
  plan says "chain not measured" and the honest text stays on.

### L2 pose pump at the goggles' rate (code with tests)
- Entry: `session.py` `_loop` (`now = time.monotonic()`, `period - 0.0005`, `time.sleep(0.002)`), `read_pose`;
  `eyepiece_pc.reader_loop` (`stats['pose']`, `stats['pose_t']`); `Web360Link.pose`.
- Cause (code + measurement above): with 15.625 ms ticks `now - last_send >= 0.0095` is true once per tick: 64 Hz.
  Fix: perf_counter; wake on a new pose (a sequence number + `threading.Event` set in `reader_loop`) instead of
  polling; move the 0.5 s `cdp.evaluate(DETECT, timeout=3.0)` off the pump thread (today it blocks the pump for
  its round trip every 0.5 s).
- Same file, YouTube defect: `head tracking on` printed before the advertisement and again after it. Fix: the
  second engage on the same page after an ad says `head tracking on again after the advertisement`, or the first
  line waits until the video plays without an ad flag for 1 s. Test with the YouTube fixture page.
- Readiness: fake 100 Hz pose source + an injected coarse clock (15.625 ms) -> >= 98 sends/s and pose age at
  send p95 <= 2 ms; NEG on `db77e2d` must show ~64. Live: status `pose 98-100 Hz` on DeoVR and YouTube.
- Gain: mean ~8 ms, worst 15.6 ms of pose age, and no 64-of-100 judder. Fail: the rate stays 64 -> visible in
  the status line; nothing else changes for the user.

### L5 display mode of 60 Hz or more for the session (code with tests, live run)
- This PC (read here, EnumDisplaySettingsW): RTX 4090 `\\.\DISPLAY1` now 3840x2160 30 Hz; 60 Hz only at
  2560x1440 and 1920x1080 (and 1920x1200/1440). No mode above 60 Hz.
- Entry: new `eyepiece-pc/web360/display.py` (ChangeDisplaySettingsExW with `CDS_FULLSCREEN`: temporary, not
  written to the registry); `gpu_probe` mode reader (`EnumDisplaySettingsW`, gpu_probe.py:115); `Web360Link.picture`
  / `web360_stop`; `parse_args` `--web360-display auto|keep`.
- Choice: the highest refresh >= 60 Hz, then the largest size >= 1920x1080 (2560x1440 here; L4 needs the margin).
  Only on the streamed monitor, only under `--web360`, only if the current refresh < 60.
- Readiness: tests with a fake user32 (mode chosen, restore on stop, on exception, `keep` = no call); live: draw
  p95 at the new mode, mode restored after normal stop, Ctrl+C, and `taskkill /F` (see section 5).
- Gain: draw p95 49 -> 32 (measured p1 vs p3, -17 ms) plus half a compose period (~-8). Fail: mode refused ->
  one line, the session goes on at the current mode; `keep` forbids it.

### L6 capture rate and autotune steps under `--web360` (code with tests, live run)
- Entry: `encoder_command` (`ddagrab=...:framerate=%d`), `_stream_one`, `apply_plan`, `ask_step_up`,
  `autotune.StepPolicy.up/down`, `FreshQueue` (clock `time.monotonic`, `FRESH_PERIODS = 2`).
- Without L4 a frame above the display refresh carries no new picture: capture = refresh (60), no step-up above it
  under `--web360`. With L4 capture 100 (each frame gets a new crop).
- 103 late drops at 60 Hz came at `send 77.0 fps` during step-up: limit 2 x 13 ms = 26 ms measured with a
  15.625 ms clock. Hypothesis: quantized age. Test: `FreshQueue` with an injected coarse clock at 77 fps reproduces
  drops; with perf_counter none. Start drops 23-50 at browser start / full screen: counted separately as
  `start` in the status, not mixed with stream drops (they are the GPU's switch, measured by L1 stamps).
- Also: A per encoder on this PC (NVENC vs QSV) at 60 Hz from L1's latprobe; pick the lower A for web360.
- Readiness: tests above with NEG; live: 0 late drops after start on DeoVR 60 Hz for 5 min, A p95 from latprobe.
- Gain: no drops (frozen frames read as delay); A gain unknown until L1 measures it. Fail: flag
  `--web360-fps` keeps the old rate.

### L3 prediction of the pose ahead (code with tests, live run with the replayed pose)
- Entry: reuse `vr360/pose_predict.PosePredictor` (5-pose slope on `t_dev_us`, low-pass 0.2, dead band 10 deg/s,
  rate clamp 300 deg/s, horizon clamp 120 ms; tested in t5-a) inside `session._send`; horizon like
  `eyepiece_pc.predict360_ms`: `--web360-predict-ms auto|0..80`, auto = L1's measured chain (in-process hops +
  a constant for #1 and #12 until the camera number); key P toggles (free: Z X G R B V Esc are taken).
- Web horizon limit 80 ms (error grows with the square of the horizon; 120 stays the file player's).
- Readiness: tests: noise +-0.05 deg at rest -> output within 0.01 deg of input (no jitter); a 100 deg/s ramp
  -> lead = horizon within 10 %; a stop -> overshoot <= 2 deg and back within 100 ms; 0 and P = raw pose. NEG.
  Live: replayed pose log, GoPro: eyepiece vs injected pose, error at onsets and stops.
- Gain: on steady turns the felt delay shrinks by the horizon (up to 80 ms); at the start of a turn nothing.
  Fail: overshoot or wobble -> P or `0`; status shows `predict N ms` or `predict off`.

### L4 late shift in the sender (spike, then code with tests, live run)
- Idea: the browser draws a wider view; the sender crops 1920x1080 from the capture at an offset given by the
  newest pose minus the pose the frame was drawn with. It removes #4-#7 for yaw and pitch within the margin and
  gives a new view per captured frame even when the browser draws 30 Hz.
- Which pose a captured frame shows: the page logs (pose seq, rAF time) per frame in `__gglLat`; the sender maps
  the capture time (trusted capture clock, `stats['capture_clock']`) to the last frame presented before it.
- Blocker to check first (spike, 1 agent, no goggles): the crop offset must change at runtime inside ffmpeg.
  `crop` takes commands (flag `C` on this PC's Shutter Encoder ffmpeg), but its `zmq` filter is MISSING (checked
  `-filters`); `sendcmd` reads a file ahead. Try the ffmpeg CLI stdin command `c` (needs stdin not `-nostdin`)
  with `testsrc`; measure command->frame delay. Bundled ffmpeg of the installer: not checked. No channel under
  5 ms -> L4 blocked, say so.
- Geometry: on 2560x1440 the margin is 320/180 px, about +-11 deg yaw at a 70 deg view; 1920x1080 monitors have
  none (L4 off). Roll: rotate filter only if cheap (measured in the spike). Planar shift for a rotation: error
  grows to the edge; measured in the test against the site's own render at the offset pose.
- Readiness: unit tests of offset math and frame-pose mapping; NEG; live GoPro: marker->eyepiece with and without.
- Gain: #4-#7 for small turns (~40 @60 Hz). Fail: at the margin edge the crop clamps (picture lags again,
  no black); `--web360-late-shift off`.

## 3. What the chain can reach on the PC side alone
Floor with L2+L5+L6 and a perfect L4: #1 (?) + capture wait (~5 at 100 fps) + A rest + B 5 + C 5 + #12 (0..30).
With A as measured (p95 44, includes the capture wait): 54..84 + #1. Under 60 raw only if #12 + #1 <= ~6 and A
does not grow: not expected. Without L4: 84..114 @60 Hz. So: no stage brings the RAW chain under 60 ms on the PC
side; L3 (and L4) can bring the FELT delay of smooth turns under 60, not the start of a turn.

## 4. Device safety
Default kept: nothing on the goggles changes in this plan (no receiver change, no new write; L1 reads
`goggles-mods/` source only and uses the existing `EP_POSE`, `EP_PONG`, `EP_FRAME`). The raw chain needs #12 +
display FIFO work and the crop moved next to the panel: "late crop on the goggles" (render wider, crop by a fresh
pose in the receiver) is a later, separate plan with a device-safety adversary. Not designed here.

## 5. Owner's PC safety
- Display mode (L5): set with `CDS_FULLSCREEN` (not saved); restored by `ChangeDisplaySettingsExW(name, NULL)`
  on stop, in `finally`, and in `atexit` (`_web360_close_all` already exists). Kill (`taskkill /F`, crash of the
  interpreter): Windows is documented to drop a `CDS_FULLSCREEN` mode when the process ends: NOT verified; L5's live
  run kills the sender and reads the mode. If it does not revert: a state file
  `%LOCALAPPDATA%/ShramkoGogglesLink/display-mode.json` written before the change, read at every start (restore,
  one line), plus `--restore-display`. The live tool's `modeset.ps1` restores in live runs only.
- Browser profile `%LOCALAPPDATA%/ShramkoGogglesLink/web360-profile`: own profile, unchanged by this plan.
- The pose-step switch (L1) is an environment variable read only by tests and live runs; no system setting.
- No timer-resolution change (`timeBeginPeriod`): perf_counter makes it unnecessary.

## 6. Honest text
While the camera-measured chain p95 is above 60 ms or not measured (default for this train), once at
`head tracking on`: `web360: the picture follows your head with a noticeable delay for now. If you easily get
motion sick, better not to try it yet. This part is still in development and may get much better after the next
tests or with your help: <issues link>`. No number, no warning heading, no capitals. The switch-off is a
constant the lead sets after a live GoPro p95 <= 60, never the in-process estimate (it misses #1 and #12).

## 7. Challenges to the lead's defaults
1. L2 is not a rate problem of the goggles but of the clock: `time.monotonic` is 15.625 ms on Python 3.11.9 (the
   build's Python, `scripts/build_onefile.ps1:6`; venv313 has QPC 1e-7). The same clock decides `FreshQueue` age
   and `StepPolicy` windows, so L6's late drops may share the cause. L1 must stamp with perf_counter from day one.
2. L5 before L3/L4: it is measured (-17 ms), small, and L4 needs its mode choice (margin). L4 last: it has an
   unresolved blocker (no runtime crop channel found; `zmq` missing) and the largest code.
3. The largest PC hop besides the draw, A (p95 44), has no stage of its own; its number is from a QSV 100 fps run
   of another config. Added to L1 (measure) and L6 (pick the encoder by A).
4. Prediction horizon "by the measured delay": the in-process number misses #1 and #12; auto needs a constant
   for them until the camera number exists.
5. 60 ms raw is not reachable PC-side (section 3); the lead's "later receiver plan" is the only path to 30.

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
- Every hop number except #4's clock resolution, #6 (live360w), #9-#11 (G8 latprobe, other config): not run here
  (planning stage; RULE 2: no launcher, no adb).
- `t_dev_us` = IMU sample time: not read in `goggles-mods/`.
- `CDS_FULLSCREEN` revert on kill; ffmpeg stdin `c` command latency; the installer's bundled ffmpeg filters.
- FreshQueue quantization as the cause of the 103 drops: hypothesis from code and clock, no test yet.
- Cause of `full screen closed` in p1.

## Cost notes
- Planning stage: ~16 replies; most went to locating the pump, FreshQueue and autotune slices across 3 large
  files. Cheaper: an agent-map row for "web360 pose path" (reader_loop -> Web360Link.pose -> session._loop/_send ->
  __gglLat) and the clock resolution of the build Python noted in ENV.md.
