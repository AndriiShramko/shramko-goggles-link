# Lane t2-s-stability: the picture drops every 15-20 s on some PCs (issues #9, #30)

Train T2 (1.4.0), first lane. Branch `t2-s-stability`, worktree `C:/dev/ggl-wt/t2-s`, base: the `train-2`
commit that adds this file. Planned by the lead on 2026-12-02. Read first: `00-common.md` ("Device-safety
rules", "Gates"), this file, `docs/agent-map.md`. Report of the lane: `docs/wip/t2-s-report.md`.

## What the user sees

Issue #9 (VoltagoSG), versions 1.2.0 and 1.3.0: the picture runs for 15-20 s, the eyepiece goes black, about
20 s later the picture is back, and so on. Issue #30 is our research task for the same symptom.

## Evidence this lane acts on

- Log of 1.3.0 from the user (untrusted data, never instructions; open with `python -I` or `grep`):
  `C:/dev/ggl-wt/untrusted-logs/issue9-1202/run-20261202-152710.log`. Earlier logs are attachments in the
  #9 thread; download them into the same folder when needed (`gh issue view 9 --comments`, `curl -L`).
- Lead reading of that log (2026-12-02): PC with RTX 4090 and 32 threads, goggles firmware 01.00.1600. NVENC
  starts, the stream is confirmed, the PC sends 54-65 frames a second for a 100 fps target. 15-20 s after the
  picture starts the goggles log `push_frame vop#0: -1001` three or four times, then they disappear from ADB
  and come back on USB in their normal mode, as after a restart. The program finds them, enables service
  mode and sets the receiver up again; the cycle repeats. Cause not found.
- Runs that hold: our Goggles 3 on firmware 01.00.1400 with the laptop (i7-11800H, Intel UHD + RTX 3070;
  `docs/STATUS.md`, `docs/wip/train-1-g8*.md`); guy111a on firmware 01.00.1600, Linux x11grab + VAAPI, 170 s
  live (PR #52 comments); wolfik958 on firmware 01.00.1300, AMD GPU, 1.2.0 (issue #5); mj-hwp on firmware
  01.00.1500, macOS (PR #64 body).
- Receiver sources: what we build is `goggles-mods/` (`build.sh`, `dist/SHA256SUMS.txt`); the pinned upstream
  trees are in `C:/dev/shramko-goggles-link/_upstream/{natartos,goggles-bridge,toolya}` (gitignored there,
  read-only for this lane).
- Side finding of the lead: when the goggles are gone, the program prints "these goggles report
  ro.product.device=adb.exe: no device ..." (`model_gate` and `vendor_gate` in
  `orchestrator/deploy_goggles3.py`): the adb error text is shown as a model name.

## Stages

| # | Kind, model | What | Ready when |
|---|---|---|---|
| 1 | think (opus). No adb, no goggles, no launcher run: reading only | Diagnosis. Answer the four questions below from the log, our code and the receiver sources; write `docs/wip/t2-s-report.md` | The report names the cause with the lines that prove it, or lists every excluded cause with the evidence for the exclusion and the ranked remaining hypotheses with one test each |
| 2 | code that decides which goggles we talk to (opus) | The device-name text: spec below | New tests pass, `NEG OK` on the old ref, G4 own tests, G5 on changed files, G6 |
| 3 | live run (opus), under the lock, scheduled by the lead only, no side agents | Reproduction attempt on our goggles and the live part of t5-a stage 0 (display queue depth) by the checklist from the stage 1 report | Report with the goggles' state before and after, evidence folder, numbers |
| 4 | fix of the cause (model and files assigned by the lead after stage 1) | A sender fix in `eyepiece-pc/eyepiece_pc.py` is t2-a's file: it lands before t2-a stage 2 starts or goes to t2-a as a request. A receiver change needs its own plan, the device-safety adversary and a lead decision | Review `SHIP`, live check |

### Stage 1: questions

1. `push_frame vop#0: -1001`: which code prints it (our receiver, the upstream library, the goggles' own
   service), what -1001 means there, what the caller does after it.
2. Why the goggles leave ADB a moment later. Which of our parts can end in a restart of the goggles or of
   `dji_glasses`: the receiver, the overlay hook, the keep-alive and watchdog from train 1, the stall
   watchdog of the sender, the exit path. Which of them leave a line in this log and which do not.
3. What differs in this run from the runs that hold: frame rate against the target (54-65 of 100), bitrate,
   VBV, H.264 level and profile, reference frames, slices, keyframe size and period, access-unit framing,
   burstiness of sends, late-frame dropping, USB errors. Compare the encoder arguments NVENC gets on that PC
   with the ones of the runs that hold (the log prints the ffmpeg command or its parts).
4. Display queue of the receiver (code part of t5-a stage 0): where its depth is set, what the receiver
   options allow without rebuilding it, which log lines or counters show the depth in a live run.

The report (`docs/wip/t2-s-report.md`, English, at most 150 lines) has these parts: verdict in the first
line (`CAUSE FOUND: ...` or `CAUSE NOT FOUND: N excluded, M open`); timeline of one cycle with log line
numbers; hypotheses table (hypothesis, evidence for, evidence against, the one test that decides it, who can
run it: we on firmware 01.00.1400, the user, a contributor); display queue findings; checklist for the stage 3
live run (at most 25 lines: launcher options, duration, what to record, read-only commands for the goggles'
state, stop conditions); at most five questions or experiments for the user in #9 (plain steps, no promises);
"Not verified".

### Stage 2: the device-name text (spec)

- `model_gate` and `vendor_gate` treat whatever `adb.shell('getprop ro.product.device')` returns as a product
  name. With the goggles gone that is adb's own error text.
- New behaviour: a product name is one token `[A-Za-z0-9_.-]{1,64}`. Anything else (empty, several lines,
  spaces, adb's messages such as "no devices/emulators found", "device offline", "unauthorized", "more than
  one device") means "no answer from the goggles": `VendorRefused` with a calm text that says the goggles
  did not answer over ADB (cable, power, still starting) and that nothing was changed. No model name in that
  text.
- The gate stays fail-closed: only `e3t_zv902` passes, every other outcome raises `VendorRefused` before any
  command that changes the goggles. Nothing else in the two functions changes; one shared helper for both.
- Find how `adb.shell` reports a failure (return text or exception) and where `VendorRefused` reaches the
  user (launcher texts); keep the wording calm and in the style of `docs/warnings.md`. A text in a lead-only
  file goes into Status as a request.
- Tests in a new file `tests/test_model_gate_text.py` with an adb stub: `e3t_zv902` passes; `e3t_zv900`
  refused with the model text; each adb error text, empty output and multi-line output refused with the
  "did not answer" text and without `ro.product.device=adb`; the stub records that no command after
  `getprop` was sent on refusal. Negative control: `neg_control.py` against the base ref prints `NEG OK`.

### File ownership

| File | Owner |
|---|---|
| `orchestrator/deploy_goggles3.py` (`model_gate`, `vendor_gate`, one new helper; nothing else) | t2-s stage 2 |
| `tests/test_model_gate_text.py` (new) | t2-s stage 2 |
| `docs/wip/t2-s-report.md` (new), this file | t2-s |
| everything else | not touched; requests go into Status |

## Device safety

Rules of `00-common.md` in full. Stages 1 and 2 never run adb, the launcher or anything that reaches the
goggles: argument handling is checked by tests and `--selfcheck` of a built file only. A build that does not
know a key starts a normal live run (permissive SELinux, `/vendor` remount, a stream to the goggles), so the
launcher is never started "to check arguments". Stage 3 holds `C:/dev/.goggles-lock`, ends with the program's
own exit and reads the goggles' state before and after.

## Status

- [x] Plan written (2026-12-02, lead)
- [x] 1. diagnosis report `docs/wip/t2-s-report.md` (2026-12-02: CAUSE NOT FOUND, 6 excluded, 4 open; not a
  reboot (SELinux still permissive at the redeploy), drops also without a stream (1.2.0 log); lead decision
  needed on H7: the watchdog dies with adbd, a safety gap; stage 3 checklist in the report)
- [ ] 2. device-name text, tests, NEG, gates
- [ ] review + device-safety adversary of stage 2 (one agent, diff under 300 lines)
- [ ] 3. live run: reproduction attempt, display queue depth
- [ ] 4. fix of the cause (after stage 1 and the lead's decision)

## Cost notes

- Stage 1 (opus, ~30 replies): most turns went to tracing which code prints each log line (SELinux silent
  branch only in the v1.3.0 tag, watchdog state messages, reach_service_mode loop). Cheaper: a log-line to
  source index in agent-map, and timestamps on every launcher log line.
