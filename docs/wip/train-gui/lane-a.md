# Train GUI, lane A — window host, Home, Start/Stop, clean stop

Branch from `train-gui` (contract commit). Contracts: `gui/jsapi.py` (frozen: `Session`, `HomeApi`, `Desktop`,
`EVENTS`), `gui/ui/shell.html` + `gui/ui/manifest.json` (frozen), plan `review-24/gui-train-plan.md` sections 1, 3,
5 and 11. Device-safety rules: `docs/wip/train-plan/00-common.md`. Lane A touches the goggles only through the
launcher's own path; its live checks are G8 items 1-4 run by the lead.

## Entry points (v1.5.0)
- Launcher: `shramko_goggles_link.py: main()` (the `--gui` dispatch calls `gui.launch` → your `gui/host.py: main(argv)`),
  `take_instance_guard()`, `start_log()`, `stream_options()`, `sender_args()`, `monitor_option()`.
- Stream callbacks in `main()`: `on_stats`, `on_picture`, `args.on_goggles_log`, `stop_once` (`args.on_stop`),
  `args.health_probe`; `stream_rounds()`; web360 stop `eyepiece_pc.web360_stop(args)`; `park_if_deadman_stopping()`.
- Clean stop: `orchestrator/deadman.py: install()`, `Deadman.on_ctrl()`, `KeepAlive`; `deploy_goggles3.request_stop`,
  `stop_receiver`.
- Diagnostics: `shramko_goggles_link.environment_report()`; monitors: `--list-monitors` (`eyepiece_pc.tuning_report`).
- About: `notices.ABOUT`, `CONTRIBUTORS.md`. Settings folder: `feedback.base_dir()`.

## Owned files
`gui/host.py`, `gui/stream.py`, `gui/home.py`, `gui/settings.py`; `gui/ui/screens/home.html`, `picture.html`,
`diagnostics.html`, `faq.html`, `about.html`; `tests/test_gui_host.py`, `tests/test_gui_stream.py`,
`tests/test_gui_settings.py`, `tests/test_gui_clean_stop.py`. Spec / installer / launcher entries: request to the
lead in `## Status`.

## Stages (one kind of work each)
- **A0 measure** — onefile with pywebview (`requirements-gui.txt`) and a host that opens `shell.html` only; record
  MB added and cold-start ms (3 runs) in `## Status`. Done: G7 build passes, the two numbers written; lead decides
  webview vs fallback-only.
- **A1 host** — `gui/host.py`: pywebview window (`js_api=Desktop(...)`, `closing` → `Desktop.closing`), fallback
  `127.0.0.1:<random port>` + random token in the default browser when WebView2 is missing; serves `gui/ui/`.
  Done: `test_gui_host.py` (no token → 403, wrong token → 403, shell served, manifest served).
- **A2 session + S1** — `gui/stream.py: Session`: `run_session(kind, options)` runs the launcher's own path in one
  worker thread with the callbacks replaced by `ggl.emit` pushes; one session at a time (`busy`); instance guard as
  the console; `clean_stop(reason)` = deadman stop request → `stop_once()` → `web360_stop` → join; bound to Stop,
  window close, window-thread exception, SIGTERM, atexit. Done: `test_gui_clean_stop.py` — each exit path calls the
  stop request, `on_stop` exactly once, `web360_stop` for web360; a second start → `busy`, nothing started (mocked
  core, no USB).
- **A3 Home + live numbers** — `home.html` + `HomeApi.start/stop/status/stats`; one Start/Stop button; numbers
  shown, dropped, decode, latency p95, send fps, temperature, battery; four checks; preset chips. Done:
  `test_gui_stream.py` — synthetic stats in → exact `stats` / `picture` / `health` payloads; `start({...})` builds
  the same options as the console for `--preset fps --monitor 2 --goggles X`.
- **A4 Picture / Diagnostics / FAQ / About / settings** — `monitors()`, linked sliders within what the sender
  accepts, `environment()`, `open_logs()`, `about()`, `uninstall()`, `restore_usb()`, settings JSON. Done:
  `test_gui_settings.py` (round trip, unknown keys dropped, a CLI option overrides a stored value).
- **A5 default switch** (last, after G8 1-4 pass) — lead decides whether a double-click opens the window; until then
  `--gui` stays opt-in.

## Live checks (lead, G8)
1. Start → picture, Home numbers match the log; Stop → goggles stock.
2. Start, close the window → stock; start again → no stale receiver.
3. Start, `taskkill /F` → the goggles' watchdog / keep-alive stop the receiver; next start clean.
4. Second Start while running → refused, first session unharmed.
After each: SELinux Enforcing, `/vendor` ro, none of our processes.

## Status

Checklist (worker 1, 2026-12-04; stopped for the lead's first live check, as the task says):
- [x] **A0 measured** (no launcher run, device rule 2). Venv `C:/dev/ggl-wt/venv-a0` (Python 3.13.3, PyInstaller 6.22.3 =
  the 3.11 release env's version, moderngl 5.13.0, pyusb 1.2.1, Pillow 12.0.0), spec unchanged, goggles-bridge from
  `train-3/_upstream`. Onefile without pywebview **52,116,783 B**, with `pywebview==6.2.1` **56,056,742 B**: **+3,939,959 B
  (+3.76 MiB)**. Both builds rc 0 (logs `U:/Temp/goggles-video/gui-a/a0/build-base.log`, `build-gui.log`). Cold start of a
  probe onefile (not the launcher: pywebview + `gui/ui` + ffmpeg + adb, 51.2 MB, opens `shell.html`, closes on `loaded`),
  launch to window `loaded`: **4.74 s, 2.74 s, 2.77 s** (Python up after 1.61 / 1.26 / 1.43 s = extraction; `import webview`
  +0.04 s). NOT measured: the launcher exe itself with `--gui` (rule 2: only the lead, in a live run); G7 gate not run here.
- [x] **A1 host** `gui/host.py`: pywebview window when pywebview + WebView2 are there (`_is_chromium`), else (or
  `SHRAMKO_GUI_HOST=browser`) the default browser on `http://127.0.0.1:<random port>/<token>/`. One local server for both;
  127.0.0.1 only, 403 without / with a wrong token or a foreign Host header; fallback = API shim (POST `/api/<ns>/<m>`, only
  contract names, no `closing`) + long-poll events + `pagehide` beacon / 60 s no-poll = the window close.
- [x] **A2 session + S1** `gui/stream.py`: `Session` (one session, `busy`, refusal before the guard = `refused` with the
  launcher's text) + `LauncherCore` (launcher `main()` in one thread; for the run it swaps `take_instance_guard` (reuse the
  window's guard, taken in `host.main` before any window), `stream_rounds` (keep args/adb/deploy, chain the console
  callbacks + pushes) and `park_if_deadman_stopping` (after Stop: no new round, no adb query); all restored after).
  `clean_stop`: begin_stop -> dead-man `request_stop` (only while ours runs, bounded 2.7 s) -> KeyboardInterrupt into the
  session thread (= console Ctrl+C; never once main()'s finally may have begun: phase lock + flush) -> join 25 s -> belt
  `stop_once` (no-op after main() returned) + `web360_stop`. Exits bound: Stop, window `closing` (window stays open with
  "Stopping...", closes after the stop), exception from the window loop, SIGTERM/SIGBREAK/SIGHUP, atexit.
- [~] **A3** Home: one Start/Stop, state, live numbers (shown, dropped, latency p95, send fps, decode) from on_stats /
  on_picture, preset chips. Left: temperature / battery (`health` event: where `read_health` values land in the stats
  dict is not traced; tiles fill only if `stats['health']` has `temp_c` / `battery_pct`), the four checks, `pose` event.
- [ ] **A4** monitors / settings / Picture, Diagnostics, FAQ, About screens (`environment()`, `about()`, `open_logs()` done
  in `home.py`; `monitors`, `get_settings`, `set_settings` answer `not_ready`).
- Tests (venv313): `test_gui_clean_stop.py` + `test_gui_host.py` + `test_gui_stream.py` + `test_gui_contract.py`:
  **59 passed** x3 runs (8.8-8.9 s); ruff clean. NEG on origin/train-gui: `NEG OK` (collection fails, the modules absent).

Stage-1 requests to the lead, and the lead's decisions (lead 24, 04.12; also `review-24/gui-train-plan.md` section 11
item 5):
1. Launcher hook -> **a real entry `main(argv, hooks)` with an explicit hook object replaces the swap of three launcher
   functions; ownership of this hook in `shramko_goggles_link.py` goes to lane A** (minimal diff, console unchanged with
   no args and with `--cli`).
2. Console vs window -> **ONE exe, windowed (`console=False`) once the GUI is the default; `--cli` must AllocConsole so
   the console's Ctrl+C / close handler (deadman path) works exactly as today.** This stage keeps the default = console
   (the switch happens at train merge); the AllocConsole path is implemented and tested behind `--cli` with fakes.
3. Spec -> **only a marked `# --- lane A: gui modules ---` hiddenimports block** for gui.host, gui.stream, gui.home
   (lane B adds its own marked block later; nothing else in the spec is touched).
4. Lanes B / C -> **screens are constructed as `(session, emit)`**; exposed in the Session/emit API, see below.

Stage 2 (worker 2, 2026-12-04):
- [x] **D1 hook.** `shramko_goggles_link.py`: `class Hooks` (the console's own three steps: `instance_guard(argv)`,
  `stream(argv, adb, args, deploy, eyepiece_pc)`, `park()`), `main(argv=None, hooks=None)` (argv None = the command
  line, as `run()` calls it), `stream_rounds(..., hooks=None)` (its three park points call `hooks.park` when given).
  With hooks None every call is the one before. `gui/stream.py`: `WindowHooks` (checks passed + reuse of the window's
  guard; keeps args/adb/deploy, chains the pushes, phase lock + flush; park after Stop = KeyboardInterrupt);
  `LauncherCore.run` = `sl.main(options, WindowHooks(...))`: no launcher function and no `sys.argv` is swapped.
- [x] **D2 `--cli`.** `cli_console()` right after the `--bind-winusb` line, before `check_argv`, `start_log` and
  `deadman.install`: `GetConsoleWindow()` != 0 -> `'had'` (the console build, a terminal: nothing done, so today's
  build is unchanged); else `AllocConsole()`, `SetConsoleCtrlHandler(NULL, FALSE)` (Ctrl+C not ignored), then only
  the std streams that are None get `CONIN$` / `CONOUT$` (utf-8, line-buffered); a redirected stream stays; a failure
  = `'failed'` and the run goes on. Spec stays `console=True` (default switch at train merge, lead).
- [x] **D3 spec.** Marked block `# --- lane A: gui modules ---` / `# --- end lane A ---` after the contract's
  `['gui', 'gui.jsapi']` line; nothing else in the spec changed.
- [x] **D4 `(session, emit)`.** `host.lane_handler` calls `cls(session, bus.emit)` positionally; any failure there =
  the contract class (`not_ready`), the window still opens. `Session.emit(name, payload)` is now public.
- Tests (venv313, fakes only): new `tests/test_gui_launcher_hook.py` (the REAL `main()` through `LauncherCore` +
  `WindowHooks` with every goggles/USB/adb step faked: options reach `main` as argv, window guard reused, no launcher
  function or `sys.argv` changed during the run, deadman install < deploy < dead-man request < `stop_receiver` once <
  `web360_stop`; `stream_rounds` park points go to the hooks; console `Hooks` = the console steps; `--cli`
  AllocConsole / had / failed / redirected stream with `ctypes.windll` mocked; no flag and `--preset fps` = console
  start without `cli_console`, `--cli` = `cli_console` before `start_log`; explicit argv wins over `sys.argv`; spec
  block; `(session, emit)`); `test_gui_clean_stop.py` fake launcher moved to `main(argv, hooks)`.
  GUI + contract + spec files: **76 passed** (10.0 s). Launcher regression files touching `main`/`stream_rounds`
  (buttons_flag, deploy_callers_keepalive, feedback_offer, launcher_131, launcher_picture_stopped,
  launcher_tmp_refused, launcher_tmp_refused_rounds, watchdog_retry, web360_fixd6c_launcher_gates, ctrl_c_console):
  **87 passed**. ruff clean. **NEG on 1bad910: `NEG OK`** (14 failed + 4 errors of 19; the one pass is the stage-1
  refusal test, behaviour unchanged). Full gates.py not run (lead).
- Not verified: AllocConsole for real (ctypes mocked; no windowed build made), Ctrl+C / CTRL_CLOSE in an allocated
  console; the real launcher against goggles; SIGTERM/SIGBREAK while the WinForms loop holds the main thread.
- Findings for the lead (read from code, not run): (a) every Start in one window process calls `start_log()` again: a
  new `run-*.log`, and `sys.stdout` becomes `Tee(Tee(...))`, so the earlier run's log keeps receiving later sessions'
  printed lines (and `console_status` lines through `LOG['console']`); `start_log` is lead-owned. (b)
  `feedback.collect(argv=sys.argv[1:])` now records the window process's argv (`--gui ...`), not the session options
  (lane C).

Stage 3b (UI, worker 3b-1, 2026-12-04; worktree `gui-a-ui`, branch `gui-a-ui` from bd261bc; owner's rules U1-U4,
plan §13; no Python edited, no launcher, no window, no adb, no USB):
- [x] **U2** icon sprite `gui/ui/icons.svg` (own stroke drawing, 24 px grid, currentColor, nothing external); names
  and usage below in "For lanes B and C".
- [x] **U1** sidebar logo `shramko-goggles-link.png` (relative to the shell; a build without it shows the old mark, no
  broken image) + `<link rel="icon">` (fallback page). **U3** `body[data-state]` from `status` (one source: the pill,
  Home and every screen read the shell's `state` event); nav = Home, Goggles, 360 video, Report a problem + More
  (Picture, Diagnostics, FAQ, About); Home = one block per state. **U4** `ggl.act` / `ggl.progress` in the shell.
  The fragment loader parses with DOMParser (no HTML string assignment left in `gui/ui`).
- [x] Texts (English, short, no unmeasured numbers); minimal lane-A screens `picture.html` (preset for the next
  Start, `ggl.prefs.preset`), `diagnostics.html` (environment, Copy, Open log folder), `faq.html`, `about.html`.
  Decision: the mock-up's three key buttons on Home (§12 item 4) are dropped: U3 (owner, later) says ready = device
  + one Start, and the nav already shows Goggles, 360 video, Report a problem with icons. Preset chips moved from
  Home to Picture (U3: nothing but Start on Home).
- [x] Tests (venv313, static, no browser, no window): new `tests/test_gui_ui_rules.py` (sprite names + 24 px +
  currentColor; every `<use>` names a symbol; every nav item / button / summary / tile of lane A has an icon and a
  label; logo + favicon; CSS rule per state; nav 4 + More = manifest `nav`; every Home block `data-when` with known
  states; Home's buttons per state exactly; number tiles only in `picture`, 3 key tiles outside Details; no
  external URL; no HTML string injection; loader; `ggl.act` / `ggl.progress` contract). NEG on bd261bc: `NEG OK`
  (25 failed, 5 passed of the first 30; the loader test added after it reads the new loader). `tests/test_gui_*.py`: **103 passed** (9.5 s, 31 of them new); ruff clean. JS syntax of
  every `<script>` checked with `node --check` (v20.10.0).
- Not verified: nothing was rendered (venv313 has no headless browser; playwright is not installed there), so the
  look, `<use href="icons.svg#...">` from the external sprite in WebView2 / the default browser, the DOMParser
  loader and `ggl.act` timing are read, not seen. The logo shows the old mark until the host serves the png.
- Requests (lead / stage 3a): (1) host serves `packaging/icon/shramko-goggles-link.png` as
  `<ui>/shramko-goggles-link.png` under the token (source and frozen); the shell and About ask for exactly that
  name. (2) `status` for the device check: `state` `nogoggles` / `ready` (or `idle` + `devices: []` / `[...]`),
  `device` = the model text shown on Home; session steps `step`, `step_n`, `steps_total`, `since`; optional
  `now` (same clock as `since`, so the seconds go on after a reload), `usual_s` and `hint` per step. (3) The gui-a
  worktree has an uncommitted 3a edit of `gui/ui/screens/home.html` (key buttons, goggles choice, numbers cleared):
  3b's file supersedes it (it keeps the `goggles.devices().selected` choice and clears numbers) - take 3b's at merge.
  (4) B and C: add their screen files to `LANE_A`-style lists in `test_gui_ui_rules.py` in their stage 2.

### For lanes B and C
- Icons (U2): `<svg class="i" aria-hidden="true"><use href="icons.svg#NAME"/></svg>` next to a short word; an
  icon-only control gets `title` + `aria-label`. `class="i lg"` = 22 px. NAMEs: home, goggles, video360, report, more,
  chevron, play, stop, cancel, check, warn, error, info, usb, monitor, latency, fps, dropped, temp, battery, logs,
  help, external, settings, refresh, pulse, copy, auto. A missing name fails `tests/test_gui_ui_rules.py`.
- State (U3): `document.body.dataset.state` is one of `checking` (before the first status), `nogoggles`, `ready`,
  `starting`, `waiting`, `picture`, `stopping`, `ended`, `error` (status `idle` = `ready`, or `nogoggles` when the
  status says `devices: []`). Put `data-when="ready ended"` (space-separated) on any block: the shell's CSS hides it
  in every other state, no JS. Read the state as `ggl.state`; `ggl.on('state', fn, true)` gets `{state, status}`
  (true = replay the last one at once). `ggl.on(name, fn, true)` replays any event; `ggl.last(name)`. Local event
  `screen` (id) fires when a screen is shown (load data then, not at start). `ggl.prefs.preset` = Picture's choice.
- Progress (U4): `ggl.act(button, () => api.ns.method(...), {progress: el, text: 'Building the report'})` returns
  the call's promise; the button is pressed and disabled in the same click, after 0.5 s it shows a spinner and `el`
  (optional, any empty `<div hidden>`) shows the spinner, `text` and the seconds; all reset when it settles
  (`keep: true` leaves the button disabled). Lower level: `ggl.progress(el).show({text, step_n, steps_total, since,
  now, usual_s, hint})` / `.hide()`; after `usual_s` (default 20 s) a calm hint shows. `<div data-progress="status">`
  inside a `data-when="starting waiting stopping"` block is filled by the shell from the `status` event.
- Constructor: `class GogglesApi` / `class ReportApi` in `gui/goggles.py` / `gui/report.py`:
  `__init__(self, session, emit)`, called positionally by `gui/host.py: lane_handler`. If the module is missing or
  the constructor raises, the contract class from `gui/jsapi.py` is used (answers `not_ready`).
- `session` = `gui.stream.Session`: `busy()`; `run_session(kind, options)` (kind in `jsapi.SESSION_KINDS`; options =
  launcher options without `--gui` / `--cli`; returns `ok(kind=)` once the launcher's own checks passed, or
  `fail('busy' | 'refused' | 'unknown_kind', text)`; runs the launcher's `main(options, hooks)` in one thread);
  `clean_stop(reason)` (S1, idempotent, `ok(clean=, text=)`); `emit(name, payload)`.
- `emit(name, payload)` = `host.Bus.emit`: pushes a `jsapi.EVENTS` event to the window (pywebview or the fallback's
  long poll), keeps the last payload per event, never raises. The session itself emits `status`, `stats`, `picture`,
  `goggles_log`, `session_end`.
- One session per process: a second `run_session` while one runs or stops returns `busy` and starts nothing; lanes do
  not stop the goggles themselves, they call `session.clean_stop(reason)`.

### Live-check script (lead, G8 1-4; nothing of this was run by lane A)
Setup (lead's live rules: lock, one Goggles 3 on USB, nothing else of ours running). From `C:/dev/ggl-wt/gui-a`:
`SHRAMKO_FFMPEG=C:\Users\andri\bin\ffmpeg.exe C:/dev/ggl-wt/venv313/Scripts/python.exe -X utf8 shramko_goggles_link.py --gui`
(pywebview is in venv313: the window; `SHRAMKO_GUI_HOST=browser` = the fallback host, it prints its token URL).
Log: the newest `%LOCALAPPDATA%\ShramkoGogglesLink\logs\run-*.log` (one per Start, finding a).
1. **Start, Stop.** Click Start on Home -> Starting -> Waiting for the goggles -> picture, numbers move. Log:
   `Service mode is on. Installing the receiver...`, `Receiver is running. Starting the picture...`, `picture
   confirmed: <capture> + <encoder> at <fps> fps`, stats lines; click Stop -> `window stop: dead-man stop request
   sent`, then the stop's own lines as after a console Ctrl+C (`bridge stopped`, SELinux back), no `Traceback`, no
   `receiver not stopped`. Window: "Stopped. The goggles are back to their own state." Goggles: own screen.
2. **Start, close the window.** Start -> picture -> click the window's X. The window stays with "Stopping: ..." and
   then closes; the process exits (rc 0). Log: `window stop: dead-man stop request sent`, `bridge stopped`. Start
   `--gui` again -> Start: the new log has no `an earlier receiver still runs; stopping it first`, picture comes; Stop.
3. **Start twice.** (a) While a session runs, start a second `... shramko_goggles_link.py --gui`: it exits rc 3 with
   the already-running text before any window; the first picture keeps going. (b) In-window: run with
   `SHRAMKO_GUI_HOST=browser`, Start in the page, then
   `curl -s -X POST -d "{\"args\":[{}]}" <printed URL>api/home/start` -> `"busy"` ("A session is already running. Stop
   it first."), the log shows no second `Service mode is on`, picture unharmed; then Stop.
4. After EACH check, goggles' state, read-only only (00-common rule 10), `C:\dev\_tools\platform-tools\adb.exe -s
   <serial> shell <cmd>` with: `getprop ro.product.device` (= e3t_zv902), `getprop init.svc.dji_glasses` (= running),
   `getenforce` (Enforcing, or `Permission denied` = enforcing for the root shell), `cat
   /data/local/tmp/natartos_watchdog.state`, `mount` (the `/vendor` line shows `ro`), `pidof eyepiece_bridge` (empty),
   `tail -n 50 /data/local/tmp/natartos_watchdog.log`. Same set as `orchestrator/feedback.py READ_COMMANDS` and
   `train-2/tools/run_live.py state_goggles()`. Stock = Enforcing AND `/vendor` ro AND none of our processes.

## Cost notes
- worker 1 (~40 replies): the A0 build failed twice on missing build inputs (moderngl, goggles-bridge upstream) before it
  measured; and a test hung on `HTTPServer.shutdown()` of a server never started. Cheaper: a "build env" block in
  ENV.md (packages + `SHRAMKO_GOGGLES_BRIDGE`), and run new socket tests under `timeout` from the first run.
- worker 2 (~25 replies): most turns went to locating the live-check facts (log folder, stop log lines, the read-only
  state commands spread over feedback.py, 00-common.md and train-2 tools). Cheaper: one "goggles state after a run"
  entry in docs/agent-map.md naming READ_COMMANDS, the adb path and the expected values.
- worker 3b-1 (~20 replies): most turns went to reading the plan, mock-up, shell and the parallel 3a diff to guess the
  coming `status` keys; one test bug (regex caught STATES as pill icons). Cheaper: 3a writes the `status`/device-check
  payload into "For lanes B and C" before 3b starts, and a headless browser in venv313 would let the look be checked.
