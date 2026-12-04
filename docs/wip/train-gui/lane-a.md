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

Ready for the first live check (lead): source `python shramko_goggles_link.py --gui` (or a build) -> window -> Start ->
Stop, and Start -> close window -> stock; Start twice -> `busy`. Fallback host: `SHRAMKO_GUI_HOST=browser`.

Requests to the lead (lead-owned files):
1. Spec: `hiddenimports += ['gui.host', 'gui.stream', 'gui.home']` (today found only through `gui.launch`'s lazy import).
2. Launcher: a hook `main(argv=None, hooks=None)` (checks passed, on_stats/on_picture/on_goggles_log, a stop event at
   the park points) would replace LauncherCore's three swapped module globals.
3. Lanes B/C handler constructor: the host tries `Cls(session=, emit=)`, then `Cls(session=)`, then `Cls()`.
4. The build is `console=True`: under `--gui` the console window stays; closing it = deadman's CTRL_CLOSE (request +
   exit), not S1. A `console=False` GUI build would leave S1 as the only path: lead decides.

Not verified: the real launcher under LauncherCore (only a fake launcher module; the real Ctrl+C injection is
exercised there); SIGTERM/SIGBREAK delivery while the WinForms loop holds the main thread; the frozen window.

## Cost notes
- worker 1 (~40 replies): the A0 build failed twice on missing build inputs (moderngl, goggles-bridge upstream) before it
  measured; and a test hung on `HTTPServer.shutdown()` of a server never started. Cheaper: a "build env" block in
  ENV.md (packages + `SHRAMKO_GOGGLES_BRIDGE`), and run new socket tests under `timeout` from the first run.
