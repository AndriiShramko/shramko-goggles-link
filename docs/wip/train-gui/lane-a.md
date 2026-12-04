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

## Cost notes
