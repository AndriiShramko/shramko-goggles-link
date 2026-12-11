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

- [x] 4. Review 38 + goggles-safety adversary (C:/dev/ggl-wt/review-38/integra-review.md, SHIP for the live run):
  majors fixed with NEG OK tests. M1 native grab pinned `ddagrab=…:video_size=1920x1080,null[v]` (7344de7). M2 a
  "not used" line when the settled settings lack the native graph; the harness judges B by the last flag line and
  needs prewarm `ok` (7344de7, dac1add). M3 Ctrl+C keeps the lock until the launcher's own end (dac1add). M4 no A/B
  unless the before-probe answered E3T ZV901 (9c32161). Open minors: m3 console-close order, m4 crop after a mid-run
  mode change, m5 switch even with --capture=gfxcapture. Tests: test_integra_native 44, test_integra_measure 19,
  with test_bridge_*.py 408 passed.

## Live run (lead; under the lock, the Integra alone on USB, powered, on the cable)

1. Andrey's hands, one request: Integra on this PC's cable, powered. Check the bus read-only (vault
   `.claude/skills/goggles/scripts/dji_usb.ps1`: one DJI device, VID:PID 2ca3:0020, bus name `e3t-...` or naming the
   Integra); the lock `C:/dev/.goggles-lock` free; GoPro stand (G9) filming the goggles if latency is wanted.
2. From the worktree root, Git Bash, with the ENV of `l38-common.md` (`SHRAMKO_GOGGLES_BRIDGE`, `SHRAMKO_FFMPEG`):
   `C:/dev/ggl-wt/venv313/Scripts/python.exe -X utf8 tools/integra-measure/measure.py --seconds 120 --pairs 2 --python C:/dev/ggl-wt/venv313/Scripts/python.exe`
   (`--plan` first prints the same plan and the key and touches nothing). About 10-12 min: probe, A1 B1 A2 B2
   (120 s each + encoder test), probe. It takes and releases the lock itself; every run ends by `--bridge-seconds`;
   a run that does not end is waited for (message every 60 s: stop it with Ctrl+C in its console), never killed.
3. Read `U:/Temp/goggles-video/main-pc/integra-measure/<commit12>-<sha10>/summary.md`: every B row must show the
   flag applied (else verdict `invalid`, the reason is in the row); `monitor_restored` true; verdict per the plan.
   Look at the picture in the goggles during B (colours, no black) and note it; latency only from the GoPro video.

## Not verified

- Nothing live. Whether NVENC on the Integra path takes the BGRA D3D11 texture with the upstream NVENC options
  (`-tune ull -multipass qres -intra-refresh 1`) is checked only by the run's own encoder test (prewarm) on the live PC.
- Colours: the copy chain converts with `out_color_matrix=bt601`; on the native graph NVENC converts by itself. Look
  at the picture in the goggles in run B (Goggles 3 notes say its colours were checked against a download; Integra not).
- A crash between the switch and the end leaves the monitor at 1920x1080 until the next Goggles 3 start
  (`restore_stale` there) or until the DisplayHold atexit/console belts run; the bridge path has no stale check.
- The real Integra's bus name: if it names no model and the identity request before the encoder test gets no reply
  (it is not retried), B is not applied and the harness marks it invalid (safe direction, but a wasted run).
- Harness, never executed beyond `--plan`: the launcher's exit code of `--bridge-probe` on success (assumed 0;
  otherwise the harness stops before A1 with verdict `not run`), that the launcher exits by itself after
  `--bridge-seconds` with stdin closed, the run-*.log / bridge-*.jsonl names it collects, psutil CPU readings
  (psutil 7.2.2 is in venv313). The queue/send p95 are PC-side engine times, not glass latency.
- Full gate run (`scripts/gates.py`) not run: lead's job.

## Cost notes

- Most turns: finding where the Goggles 3 no-resize chain and the bridge command meet (eyepiece_pc 4k lines,
  bridge 2k lines, upstream engine) and the lock/log conventions of older harnesses. Cheaper: agent-map rows for
  "no-resize chain" (`native_chain_on`, `encoder_command` L0b, `match_display_switch`) and for the live lock format
  (`C:/dev/.goggles-lock` = directory + owner.txt, see train-2 `run_live.py`).
- Review 38: most turns went to tracing the monitor-restore and console-handler order across run_bridge, DisplayHold
  (web360/display.py) and the launcher's hand-over; cheaper with an agent-map row "who restores the monitor on which
  exit (finally / atexit / console / deadman) per path".

## Live A/B on our Integra (lead 38, 11.12.2026 17:25-17:34)
Harness `tools/integra-measure/measure.py --seconds 120 --pairs 2` at aa7686f, key `aa7686f7f7d1-e5fdbfdb85`, evidence
`U:/Temp/goggles-video/main-pc/integra-measure/aa7686f7f7d1-e5fdbfdb85/`. Verdict **better with the flag**:

| run | flag | fps | fps p10 | ffmpeg CPU % |
|---|---|---|---|---|
| A1 | off | 43.37 | 27.37 | 146.0 |
| B1 | on | 68.02 | 61.79 | 6.3 |
| A2 | off | 51.47 | 32.41 | 147.8 |
| B2 | on | 63.82 | 61.78 | 5.4 |

Queue and send p95 within noise. Identity before: E3T ZV901; both B runs logged the native-capture bridge path and the
monitor switch 3840x2160@30 -> 1920x1080@60; `monitor_restored: true`; lock free after. Not seen: the picture in the
goggles (no camera on the bench), latency to the goggles' screen (G9). Next (1.6.9): ship the flag off by default; make
it the Integra default only after a second live run filmed by the camera (colours, whole desktop, monitor back).
