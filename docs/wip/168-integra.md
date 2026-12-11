# Lane 168-integra (lead 38): Integra no-resize capture behind a flag, and its live A/B harness

Spec: `U:/documents/Obsidian/AndriiShramko/01 - Projects/Shramko Goggles Link/lead-reports/review-38/integra-measure-plan.md`.
BASE = 836fd75. Branch `wip/168-integra`. Code and tests only; nothing here ran against goggles (not live-verified).

## Status

- [x] 1. Flag `--experimental-integra-native-capture` (off by default; command line only; accepted only next to
  `--experimental-bridge`). `orchestrator/integra_native.py` (`start`, `integra_device`, `NativeCapture`), wired in
  `bridge_goggles2.run_bridge` (after the identity request, before the encoder test), `bridge_command(native=)`,
  `check_settings`, `prewarm_encoder`, `choose_settings`; launcher `check_argv` (`INTEGRA_NATIVE_FLAG`).
  It reuses the Goggles 3 code, no copy: `eyepiece_pc.match_display_switch` with `match_display='auto'` (DisplayHold,
  put back at run end, exit, console close) and the stage L0b graph `ddagrab=...,null[v]` (no hwdownload, no scale).
  Gate: the bus name names the Integra, or names no model (`e3t-...`) and the identity reply was `E3T ZV901`; any bus
  name of another model (Goggles 2/3, N3) never; only the monitor ddagrab grabs (output `display_index` of adapter 0
  = the primary monitor); the native graph only for ddagrab + NVENC at 1920x1080 (AMF, gfxcapture, mode 160 unchanged).
- [x] 3. Tests `tests/test_integra_native.py`: 37 passed; touched bridge suites `tests/test_bridge_*.py`,
  `tests/test_goggles3_hand_over.py`, `tests/test_gui_integra_home.py`: 440 passed. Byte proof: the BASE
  `bridge_goggles2.py` (git show 836fd75) and the new one run on the same inputs (bridge_command x 4 commands x 3
  modes; simulated run_bridge x 5 argv/bus cases, incl. the flag on a non-Integra) -> identical commands, prewarm
  commands, texts and log lines (numbers normalised: times and per-process counters). NEG OK twice: all files at
  BASE (collection error), and old bridge + launcher with the new helper kept (19 failed, 18 passed).
- [x] 2. Harness `tools/integra-measure/measure.py` (NOT run; only `--plan`, which touches nothing). Pure parts tested
  in `tests/test_integra_measure.py` (11 passed): evidence key, lock on a temp path, figures, run validity, decision
  rule, no kill/terminate/timeout in its source. See "Live run (lead)" below.

## Not verified

- Nothing live. Whether NVENC on the Integra path takes the BGRA D3D11 texture with the upstream NVENC options
  (`-tune ull -multipass qres -intra-refresh 1`) is checked only by the run's own encoder test (prewarm) on the live PC.
- Colours: the copy chain converts with `out_color_matrix=bt601`; on the native graph NVENC converts by itself. Look
  at the picture in the goggles in run B (Goggles 3 notes say its colours were checked against a download; Integra not).
- A crash between the switch and the end leaves the monitor at 1920x1080 until the next Goggles 3 start
  (`restore_stale` there) or until the DisplayHold atexit/console belts run; the bridge path has no stale check.

## Cost notes
