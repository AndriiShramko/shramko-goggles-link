# Lane t2-w-wiring: the sender calls the autotune of t2-b and the probe of t2-c

Branch `t2-w-wiring` in worktree `C:/dev/ggl-wt/t2-w`, cut from `train-2` `4f1cadc`.
Requests: `C:/dev/ggl-wt/review-t2/wave-bb-cb-result.md` (numbers 1-9 below are its numbers).
Lane files: `eyepiece-pc/eyepiece_pc.py`, `eyepiece-pc/selftest.py`, their tests, this file.
W3 alone touches `shramko_goggles_link.py` and `packaging/ShramkoGogglesLink-Setup.spec`.
t2-b / t2-c modules (`autotune.py`, `gpu_probe.py`, `settings.py`, `latency.py`, `tools/latprobe/`) are not
edited here; a missing API is written below under "Requests to other files".

No live run in this lane: no adb, no USB, no launcher start, no connection to 127.0.0.1:42420.
The sender runs only as `eyepiece-pc/selftest.py --source test` (fake receiver).

## Status

- [x] W0 plan (this file)
- [ ] W1 requests 1-4 and G2
- [ ] W2 requests 5-7
- [ ] W3 requests 8-9 and `vr360.player` in hiddenimports

## Items

| # | Stage | What | Entry point | Ready when (test) |
|---|---|---|---|---|
| 1 | W1 | `--monitor` resolves through `autotune.resolve_monitor` (labels, `DISPLAY2`); unknown name = monitor list + exit 2; no `--monitor` = primary monitor | `eyepiece_pc.resolve_monitor`, `_run` | `tests/test_sender_wiring.py`: unknown name raises `SystemExit(2)` with the list, nothing started; no `--monitor` gives the primary's output_idx, not 0 |
| 2 | W1 | captured index = `ddagrab_target(m)['output_idx']`; `device_args` before the `-filter_complex` ddagrab graph | `resolve_monitor`, `encoder_command`, `plan_display` | monitor on adapter 1: command has `-init_hw_device d3d11va=dda:1 -filter_hw_device dda` before `-filter_complex` and `output_idx=0` |
| 3 | W1 | `--list-monitors` prints `autotune.monitor_lines`, needs no `autotune.plan`; `explain(...)` messages printed | `tuning_report` | autotune without `plan`: `--list-monitors` rc 0 with the lines; `--tuning-json` carries explain messages |
| 4 | W1 | `autotune.plan(..., ffmpeg=<resolved ffmpeg>)`; `fps=None` without `--fps`; an explicit `--fps` wins over the plan | `load_plan`, `apply_plan` | plan sees the sender's ffmpeg path; `--fps 100` keeps 100 when the plan says 50 |
| G2 | W1 | self-test checks the STREAM fps against the fps the sender chose and reported; an explicit `--fps` is checked equal | `selftest.py main/checks`, `_stream_one` (`total['fps']`) | gate command rc 0 on this laptop (plan picks 50); `checks()` unit test: header != reported fails, explicit fps mismatch fails |
| 5 | W2 | apply `plan.encoder_preset[encoder]` (nvenc p4 / p1 ull, qsv low_delay_brc) and `plan.vbv_frames` | `encoder_command`, `_encoder_args`, `session.command` | command for nvenc under latency preset has `-preset p1 -tune ull`; vbv size = vbv_frames x mbit / fps |
| 6 | W2 | when `plan.step_down` returns None, `plan.step_up(stats)` in the same `PLAN_CHECK_S` tick, log "autotune step-up" | `session` loop near `ask_step_down` | fake plan whose step_up returns 100 fps: session restarts at 100 and logs "autotune step-up" |
| 7 | W2 | `meta.json` has `pid` and `session_id` (env `GGL_LATPROBE_SESSION`); `frames.csv` flushed after the first row; optional `sent.h264` | `RunDirWriter` | run dir test: meta keys present; frames.csv readable before close |
| 8 | W3 | launcher accepts `--latprobe N --latprobe-dir DIR` as a normal session, ends N s after picture, passes `GGL_LATPROBE_SESSION` | `shramko_goggles_link.py` (check stage 8 of t2-b first) | parse test + fake-adb session test, never a real start |
| 9 | W3 | spec `hiddenimports` += autotune, gpu_probe, settings, capture_base, capture_win, latency, ... and `vr360.player` | `packaging/ShramkoGogglesLink-Setup.spec` | spec text test; `--selfcheck` of the build is the lead's G7 |

## Requests to other files

(none yet)

## Notes for the next stage

(filled at the end of each stage)

## Cost notes

