# Lane 186-bridge-x264 (version 1.8.6)

Branch `lane/186-bridge-x264` from 5e1678ad (head of `lane/185-b082-d6`). Goggles 2 / Integra route: a PC whose graphics
card cannot encode with our FFmpeg 9.1 (GTX 900/10: no NVIDIA driver 610; Intel only) got no picture (B-003, B-008).
First step of the analysis `b003-analysis.md`: libx264 as the last step of the encoder test ladder. Unit tests and
offline encodes only: no goggles, no launcher, no USB.

## Status

- [x] Ladder: libx264 last; Intel-only and other cards without an encoder go there; gfxcapture -> ddagrab retry
- [x] Run log keeps the first and the last lines of FFmpeg's output, masked
- [x] Window: one plain line, 14 languages
- [x] Tests with negative controls
- [x] Measurement: slices, largest frame on hard content, time per picture and CPU, ladder with the old-driver stand-in
- [x] Setting chosen by the numbers: ultrafast, one thread, 8x8dct=1
- [x] Independent review (FIX, 22.12, `186-bridge-x264-review.md`): H1, H2, M1, H3, L1-L3 closed, see "Review fixes"
- [x] Superfast against ultrafast in the lead's quiet minute (22.12): ultrafast stays, see "Preset comparison"
- [x] Delta review (FIX, 1c50245f): D1-D5 closed by the lead's turned sorting, see "Delta fixes"
- [x] CLOSE IT (22.12): the processor's rate from its own timing test (x264_speed, x264_rate, x264_capture_rate); 15 tests
- [ ] CLOSE IT: NOT FINISHED. Left: the proof on a half-speed processor, item 3 (a bound that holds when the load rises later), a way for the live run to force 45 and 30 fps. See "CLOSE IT (22.12)"
- [x] Lead 22.12 decisions: X264Watch (step 60 -> 45 -> 30 in the same session), switch SHRAMKO_BRIDGE_X264, window sentence at 30 (14 languages); 20 tests
- [x] Lead 22.12: double-work table, step-down measurement, the three live commands (below)
- [x] The watch removed again (review Delta 3, lead 22.12); E4 fixed: the start line and Home name the rate that is sent
- [ ] Second delta review
- [ ] Live run on Integra (the lead): see "Live check"

## What was built

- `choose_settings()`: the tests on the graphics card keep their order and settings. A card that encodes gets one test and
  the same command as before. When none passes, `x264_candidates()` follows: ddagrab, then gfxcapture (a capture whose last
  test gave no picture goes second; `--capture` of the person is kept; none with `--encoder`, which is not replaced).
- No NVENC and no AMF on the PC: libx264 at once, no test of a card first.
- NVENC that refuses the frames of gfxcapture: the same card with ddagrab, then the rest.
- goggles-bridge accepts only `nvenc` and `amf`, so the libx264 settings are built as `amf` (that command copies the
  picture off the card) and `bridge_command()` replaces the encoder part in every mode. `check_settings()` checks it.
  goggles-bridge's "Check the AMD AMF driver" for a failed test is replaced (`X264_PROBLEM_WORDS`).
- Window: "The graphics card could not encode the picture, so the processor does it now (...). The picture may be slower
  and the game may lose frames." A driver is named only for a card that can get it, never for GTX 900/10.
- Run log: first 12 and last lines of each failed encoder test, first 25 and last lines for the session, whole lines. The
  report masks them before it cuts.

## Review fixes (22.12)

The rule: libx264 only for a PC whose card really cannot encode with our FFmpeg; a capture failure is never a reason, and
a short failure keeps no healthy card on the processor. `card_failure()` sorts each failed card test by FFmpeg's own
error: `cannot` (old driver, an encoder error), `fix`, `capture`, `busy`.

- H1 (fixed): `fix` = the error names the remedy (FFmpeg without ddagrab: NO_CAPTURE_TEXT; without h264_nvenc:
  NO_ENCODER_TEXT; NVENC refusing the person's --capture=gfxcapture: HYBRID_GPU_TEXT). Such a run ends with that error as
  on 5e1678ad, no libx264: the card encodes once the one fix is made (one start option or our own FFmpeg, which every
  installed build carries); the processor would hide it behind a slower picture on every start. The two `r4` tests of
  test_u161_f1_r2 pass unchanged.
- H2 (fixed): `capture` = no picture came and the encoder never spoke, or the test timed out. After the processor's test
  passed, the card is tested once more with the capture the processor just proved; it passes -> the card's settings, no
  processor line. Only a card that fails again with a working capture leaves the work to the processor.
- M1 (fixed): `busy` = "out of memory (10)" from OpenEncodeSessionEx (session limit, full video memory); checked before the
  hybrid hint, whose words it shares. 2 s wait (BUSY_WAIT_S), then the card once more; still busy -> libx264 and the window
  adds "The graphics card's encoder was busy (another program may be using it); the next Start tries the graphics card
  again." (`home.bridge_processor_busy`, 14 languages).
- H3: `test_bt709_goggles3_only` was right (the bridge must not name the sender's module): the comment was reworded.
  `test_d1...` counts encoder tests; the processor's two are real tests that need the close handler too: 5 -> 7, the
  assertion that each had the handler stays. The `r4` tests were right: H1 restores their behaviour. They were missed
  because my test selection was by file name (`bridge`, `integra`, ...) instead of by import; this time every test file
  that imports bridge_goggles2 or reads its source ran (46 files) plus the 58 that read the window files.
- L1 (fixed): test_a_restart_of_the_capture_stays_on_the_processor; the reviewer's mutation now fails it.
- L2 (fixed): oversized frames on libx264 ask for a report (X264_SIZE_TEXT), not a lower bitrate: libx264's buffer is
  the same at every bitrate.
- L3 (fixed): with --encoder the text says "The processor can still encode on this PC: start again without --encoder."
- A PC whose first test passes: one test, the same command (test_a_card_that_encodes_gets_one_test_and_its_own_command,
  NVENC and AMF, fake and goggles-bridge's own command).

## Delta fixes (22.12 evening, lead's decision)

`cannot` only for words that prove the card cannot encode with this FFmpeg (CARD_CANNOT: the old-driver line, no
CUDA(-capable) device, "not supported", "does not support NVENC", unsupported device (2) / param (12), invalid version
(15), unimplemented (22), Cannot load nvcuda.dll / nvEncodeAPI64.dll, amfrt64.dll missing), read only in the encoder's
own lines, or a failure of NVENC / AMF on a PC without a card of that maker (a left-over DLL, absent_encoders).
Everything else proves nothing: the processor may start the session after its test passed, the card is tested again
first, and the next Start begins with the card again.

- D1: busy = incompatible client key (21) (the real session limit, reviewer's text), out of memory (10), encoder busy
  (18), lock busy (13), CUDA_ERROR_OUT_OF_MEMORY: 2 s wait, then the card again. Generic error (20), invalid param (8),
  unknown words, a crash without text: the card again without a wait. All are test data (NOT_PROOF).
- D2: no picture in a later card test: up to CARD_RETESTS = 3 card tests after the processor's passed, CAPTURE_WAIT_S
  = 1 s apart; then "The graphics card did not pass its test this time; the next Start tries the graphics card again."
  (new `home.bridge_processor_again`: no sentence in the 14 languages said this; the busy one names a cause that is not
  true here).
- D3: no NVIDIA card + left-over driver + saved gfxcapture: the failure is proof (no card), the processor encodes. Also:
  a gfxcapture refusal whose remedy (ddagrab) the ladder already tried no longer blocks the processor.
- D4: "Start again without --encoder: the program then picks the encoder itself."
- D5: test_a_busy_card_on_a_saved_gfxcapture_is_busy_not_a_hybrid_laptop; the mutation "hint before busy" fails it.
- Unchanged: a PC whose first test passes: 1 test, the same command; the old driver: 2 tests, no further card test,
  no wait (rig through run_bridge).

Longest start per kind (test_the_longest_start_of_each_kind; each test may take PREWARM_TIMEOUT_S = 20 s):
first test passes 1 test (20 s); cannot (old driver) 2 tests (40 s); unknown 6 tests (120 s); busy 6 tests + 2 s
(122 s); capture, every test to its time limit, 9 tests + 2 x 1 s (182 s). Real FFmpeg on this PC (reviewer's
delta_real.py on a3830a6c, lock held 35 s): healthy 1 test 0.6-0.9 s; screen lost in tests 1-5: NVENC after 7 tests,
3.3 s (Goggles 2: 3.4 s); lost again in test 7: NVENC after 8 tests, 4.7 s; old-driver stand-in: libx264 after 5 tests,
2.4 s (in this direct call the real 616.92 driver keeps the old-driver hint off, so the base's cut of lower rates does not
apply; no further card test, no wait); CUDA hidden (CUDA_VISIBLE_DEVICES=-1): libx264 after 5 tests, 2.7 s.
Session limit: my hold was too short, not the limit absent. FFmpeg opens about one NVENC session every 0.17 s (7 after
1.5 s, 9-10 after 2 s, as I counted, all 12 after about 2.6 s), so my ladders ran while sessions were still free. The
reviewer reproduced it with a 3.2 s wait (delta 2): all 12 held -> libx264 after 6 tests with the busy sentence (3 tests
with a saved gfxcapture, no wrong advice); sessions free again before the card's next test -> NVENC at 100 fps.

Review N1 (delta 2, fixed): proof is per card. An old NVIDIA card or a left-over NVIDIA DLL beside a healthy AMD card
whose one test failed: the AMD card gets the same further test and window line as NVENC (unproved() per card,
card_again() builds each card's test with the processor's capture); the mirror case (AMD proven, NVIDIA not) too.
Tests (a1e037a0): lane file 79 passed; the N1 tests fail on ae6d863f (NEG OK); 4 mutations (unknown card as proof, proof
for every card, only the own card again, the other card not awaited) each caught; the 46 files that import
bridge_goggles2: 1,138 passed, 2 skipped, 0 failed (before the last test was added; the lane file passed after it).

### Preset comparison (22.12, the lead's quiet minute)

Lock held 73 s; 1080p, 60 fps, 16 Mbps, one thread, 4 cores, 180 pictures measured per run after the first second;
alternating ultrafast / superfast, pass A then pass B in the other order. Other processes, sampled (about every 22 s,
not every 3 s as planned): about 0.4 cores (browser, Creative Cloud) during pass A; 2.8 to 3.5 cores (two node
processes of another worker) during pass B, so pass B is thrown away (its superfast text median jumped to 151 ms).

Pass A (median / p95 / max ms from picture in to frame out, late pictures of 180, CPU ms per picture):

| Preset | Text, idle | Noise, idle | Text, 4 busy loops | Noise, 4 busy loops |
|---|---|---|---|---|
| ultrafast | 10.6/11.8/13.4, 0, 11.5 | 12.6/14.9/15.7, 0, 14.1 | 11.4/16.0/17.0, 0, 13.5 | 13.3/19.7/21.2, 0, 16.9 |
| superfast | 16.8/22.7/25.0, 0, 18.0 | 189.1/205.9/207.9, 139, 20.5 | 17.1/35.2/38.0, 0, 18.1 | 205.1/246.8/261.7, 140, 21.7 |

The same numbers as the disturbed 16:00 run (ultrafast text 10.4/11.6/13.3, superfast noise 181.9 ms with 537 of 1800
late), so the result holds. Superfast on noise needs 20.5 ms of one thread per picture, more than the 16.7 ms a picture
has at 60 fps: it cannot keep up even on this PC, and the queue grows to about 200 ms.

Picture quality, the lane's exact arguments, the same 60 pictures (PSNR / SSIM in dB, bytes): text ultrafast 32.71 /
18.59 / 1,007,026, superfast 33.90 / 19.96 / 876,509 (better by about 1.2 dB with 13 % fewer bytes); noise 18.86 / 0.43
/ 1,239,748 against 18.90 / 0.47 / 1,295,633 (no difference). Superfast is better only on text, and fails the lane's
limit on hard content: **ultrafast stays** (X264_PRESET unchanged).

A processor about half as fast per core (many PCs with an old card): estimated, not measured, by doubling the CPU time,
since one thread is bound by one core: ultrafast about 23 ms per picture on text and 28 to 34 ms on noise, so about 30
to 43 fps instead of 60 on hard content: late pictures and growing delay at 60 fps. Superfast would need about 36 to
43 ms (23 to 28 fps). "Next": for such PCs a second thread (2 slices per frame, measured earlier: see the threads table)
or 30 fps when the processor's test shows it cannot keep up; this needs a timing check in the test encode.

### CLOSE IT (22.12, the lead): where the delay sits, and the processor's rate. NOT FINISHED

**Cause (measured).** Probe (scratchpad probe.py): pictures from a file at the stream's rate, the wall clock stamped at
capture (setpts RTCTIME), showinfo after the capture and after the session's conversion chain, frames read out of the
AVI pipe; 4 s runs under C:/dev/.goggles-lock.
- Capture to the end of the conversion chain: 4.2-4.4 ms (p50) in every run.
- End of the chain to the frame out of the pipe, when x264 keeps up: 7.8-13.6 ms (about 1.3 pictures).
- When x264 needs longer than the period: 3.6-3.85 pictures. Superfast, noise, 60 fps, Integra form: 32-34 pictures/s,
  delay p50 114-125 ms, p95 129-137 ms. Ultrafast, noise, 60 fps, with other workers' load on the PC: 51-52
  pictures/s, p50 74-75 ms, p95 80-82 ms. Goggles 2 form (`-f lavfi -i`, mode 160), superfast noise: 258 / 300 ms
  (an input queue on top).
- Where: FFmpeg's own frame queues between the filter thread and the encoder thread (about 2 queued, 1 waiting in the
  filter thread, 1 in the encoder). They are fixed inside FFmpeg; no command-line option sizes them
  (`-thread_queue_size` sizes only the muxer's packet queue, already 1; the `-filter_complex` form against `-vf`, and
  `-fps_mode passthrough`, changed nothing). ddagrab does not queue: the filter thread asks for a picture only after
  the encoder took one, so the queue never grows past those 4 pictures, but 4 pictures of a slow encoder are 75-125 ms.

**Rule (bd62d058).** When the processor is chosen (never on a PC whose card encodes, and not when the card passes its
further test), `x264_speed()` times 60 pictures of X264_TEST_SOURCE (testsrc2 with noise, 20 pictures made once so
their making costs nothing; 9.9 ms against 10.6 ms for noise from a file here) in the session's x264 settings, from
ffmpeg's `-benchmark`. `x264_rate()`: the highest of 60, 45, 30 at which that time is at most 64 % of the picture
period: 60 up to 10.6 ms, 45 up to 14.2 ms, else 30; an unknown time gives 30; a rate the person set is an upper bound.
Basis of the 64 %: noise at 64 % of the period (10.6 of 16.7 ms) held 59.5-60 pictures/s with 16-26 ms delay; at 83 %
(13.9 ms, under other workers' load) it fell to 51 pictures/s and 75 ms. `x264_capture_rate()` sets ddagrab's
framerate (gfxcapture: its pacing and -r) to that rate, so pictures the encoder has no time for are never taken; the
bitrate follows the rate (16 / 12 / 8 Mbps: a frame keeps its 60 fps size, VBV 384,000 bits). The window line is the
existing X264_TEXT with the rate (all 14 languages already carry it); the run log says the time and the rate.
This PC at full speed sits on the 60/45 border (timing 9.9-11.2 ms between runs).

**Before / after on this PC at full speed, quiet (two passes, ultrafast; timing 11.2 ms, so the rule chose 45).**
Delay p50 / p95 ms, pictures/s:

| content | before 60 fps (pass 1; pass 2) | after 45 fps (pass 1; pass 2) |
|---|---|---|
| text | 13.5 / 18.2, 59.8; 13.0 / 17.4, 60.1 | 13.2 / 15.9, 45.0; 12.4 / 13.6, 45.1 |
| noise | 16.6 / 23.2, 60.1; 17.4 / 28.2, 59.8 | 14.8 / 17.0, 44.9; 14.6 / 16.2, 45.0 |
| moving (testsrc2) | 11.8 / 15.3, 60.2; 12.3 / 16.1, 60.3 | 11.7 / 12.4, 45.0; 12.0 / 13.8, 45.2 |
| noise, Goggles 2 form | 15.3 / 23.2, 60.1; 16.2 / 23.1, 59.9 | 14.8 / 16.7, 45.1; 15.2 / 16.5, 45.2 |

Largest frame in these runs: 46,743 bytes (noise, 30 fps); 46,407 at 45 fps; limit 56,000.

**Not done: the proof on a half-speed processor.** Two ways failed:
- Job object, hard CPU cap 140 of 10,000 (about half a logical processor of 36 for the whole ffmpeg): the timing test
  went from 11.2 to 19.1 ms a picture (1.7x), but in a session the cap also starves the conversion thread and the
  source: 7-12 pictures/s and 1.1-2.4 s delay at 60 and at 30 fps alike. That is not a half-speed multi-core PC.
- 8 busy loops at HIGH priority, each on one of ffmpeg's logical processors 0-7, all busy in the same 2 of every 4 ms:
  10.4 ms became 10.7-11.0 ms, no slowdown. The return values of SetProcessAffinityMask / SetPriorityClass were not
  checked; that is the first thing to check.
- Left: a method that halves every thread but keeps the parallelism (check those calls; or the processor's maximum
  state via powercfg, which is system-wide on a shared PC and needs the lead), checked with ultrafast noise at about
  2x 10.5 ms; then before (60) and after (the rule) on text, noise and moving, and one pass while the PC is disturbed.

**Item 3, open.** Within one FFmpeg command no bound in milliseconds holds by itself: past the reserve the delay grows
to about 4 encode times (at 30 fps up to about 130 ms). Proposal, not built and its cost not measured: our process
watches the encoder's packet rate (below 90 % of the rate for 2 s) and restarts the encoder at the next lower rate
through goggles-bridge's existing encoder restart (same connection, the new encoder starts with an IDR).

**Item 4: no second thread.** threads=2 gives 2 slices a picture (measured earlier: 1/2/3/4 threads, 1/2/3/4 slices),
the goggles get one slice from NVENC today; frame threads would add a picture of delay.

**Live run, added.** 45 and 30 fps have never gone to the goggles (FPS_CHOICES 60, 100 is what ran live on Goggles 2).
The Integra run must show a processor stream at 45 and at 30 fps; there is no switch to force a rate yet (left).

**Tests.** Lane file 94 passed (79 + 15 new). Negative control against e45d7ba6: NEG OK, 12 of the 15 new tests fail on
the old code; the 3 that pass there guard what must not change (a card that encodes is never timed). The 46 files that
import bridge_goggles2: 1,138 passed, 2 skipped, 0 failed.

### Lead 22.12 decisions: twice the work, the watch, the live switch

**Twice the pixels = a processor half as fast for x264.** The encoder gets 1920x2160 (the picture twice, one above the
other; the timing test's own source at 1920x2160). CPU ms a picture, 1080p -> 2160 (pass 1; pass 2): noise 11.8 -> 22.4
(1.9x); 10.9 -> 21.4 (2.0x). Text 9.0 -> 18.2 (2.0x); 9.2 -> 17.0 (1.8x). Moving 8.3 -> 16.8 (2.0x); 8.3 -> 16.5 (2.0x).
Timing test 11.6 -> 20.1 ms; 11.3 -> 20.2 ms: the rule picks 30. The conversion (capture to the end of the chain, p50)
goes from 3.6-3.9 to 7.5-7.8 ms, so it is twice as dear too (+3.9 ms).

| content (2160) | always 60: pictures/s, delay p50 / p95 ms (p1; p2) | the rule, 30: pictures/s, p50 / p95 (p1; p2) |
|---|---|---|
| text | 48.4, 80.1 / 87.5; 49.5, 77.8 / 87.2 | 30.0, 22.6 / 24.4; 30.0, 22.9 / 25.7 |
| noise | 42.0, 93.1 / 98.9; 42.8, 90.8 / 97.8 | 29.9, 26.5 / 28.1; 30.0, 26.5 / 28.0 |
| moving | 53.0, 72.6 / 78.7; 50.7, 75.1 / 86.7 | 30.0, 22.2 / 23.6; 30.0, 22.3 / 23.9 |

For comparison 1080p at 60: text 59.9, 12.8 / 14.3; noise 60.0, 15.6 / 19.0; moving 59.9, 11.8 / 12.5 ms.

**The watch (cdd1b5ed, 7b1e9c4d, 341f2d0b; REMOVED in 9fa18c58, see "The watch: removed" below).** X264Watch, libx264 on ddagrab only (a card that encodes builds none,
gfxcapture sends nothing on a still screen so it gets none): the frames going out counted per whole second after an
encoder's first 2 s; 3 seconds in a row under 90 % of the rate end the ffmpeg, and the engine starts it again in the
same USB session through B-082's held capture restart, its silence shortened from 5 to 0.3 s for that once. The new rate
is the highest lower one that 90 % of the measured pace holds (60 -> 45 or 30, 45 -> 30), never up again; at 30 the
window line once more with "Even at 30 fps the processor cannot keep up..." (home.bridge_processor_slow, 14 languages,
NEEDS NATIVE CHECK) and no more restarts. The window shows the line again at each new rate (notice key with the rate).
Measured with scratchpad step.py (the engine's encoder loop in small with the lane's X264Watch and HeldEncoder; noise,
1080p, ffmpeg on logical processors 0-3, at 6 s one busy loop on each of them):
- Pass 1 (code of cdd1b5ed: next lower rate): 0-5 s at 60: 57-61 a second, delay p50 18.9-23.9 ms. Load at 6.0 s:
  43-45 a second, p50 82-90 ms (p95 93-102). Step at 9.0 s ("46, 44, 43 of 60"), the picture stood still 399 ms, then
  45 fps: 43-46 a second but p50 83-89 ms (p95 90-103) for the remaining 14 s, because that pace sat at the edge of 45
  and the queues stayed full. Hence 7b1e9c4d: the step goes to the rate the measured pace holds with reserve (44.3 ->
  30). That case is a unit test; it was not run again live.
- Passes 2, 3, 4 (disturbed repeats, final code in 3 and 4): the same load took less: 56-60 a second at 60, p50 64-68 ms
  (p95 67-82). No step: within 10 % of the rate.
- Still screen, real ddagrab on this desktop (mostly still), 8 s: at 60: 58, 58, 59, 58, 55, 58, 59 a second; at 45:
  45, 44, 45, 45, 46, 44, 46; at 30: 30 each. 95 % (tried in 7b1e9c4d) would sit 2 % from a still screen, so 90 %.
- Limit: the frame rate cannot tell queues full at the edge (98-99 % of the rate) from a still screen (97 %). There
  the delay stays at about 4 pictures: 64-68 ms measured at 60, 83-89 ms at 45; about 130 ms at 30 (estimated).
  Under 60 ms only with a sign of the queue itself, which the AVI pipe does not carry (no timestamps).

**Live switch (developer option, not in the window).** `SHRAMKO_BRIDGE_X264=60|45|30`: the processor at once at that
rate, no card test, no timing test; the watch stays on. PowerShell, from the root of this branch, as in Live check
step 1 (entry point assumed from the root file, not started here):

    $env:SHRAMKO_BRIDGE_X264='60'; python -X utf8 shramko_goggles_link.py
    $env:SHRAMKO_BRIDGE_X264='45'; python -X utf8 shramko_goggles_link.py
    $env:SHRAMKO_BRIDGE_X264='30'; python -X utf8 shramko_goggles_link.py

then `Remove-Item Env:SHRAMKO_BRIDGE_X264`. Expected: the window line "(45 fps, 12 Mbps)" (30: 8 Mbps), the run log
"timing test took not measured (SHRAMKO_BRIDGE_X264): it encodes at 45 fps". In the goggles at 45 and 30: a moving
picture, no freeze for 2 minutes each (these rates never went to the goggles before).

**Tests.** Lane file 115 passed. Negative controls: against 53479df6 NEG OK (20 of the new tests fail on the old code);
against cdd1b5ed NEG OK (the pace test fails). 149 files that import bridge_goggles2 or the window (stream, i18n,
home.html, shell.html), at cdd1b5ed: 3,267 passed, 3 skipped, 0 failed; after it only the lane file was run again.

### The watch: removed (22.12, review Delta 3, the lead's decision). Do not build it again

What it was: X264Watch counted the frames going out; 3 seconds under 90 % of the rate ended the ffmpeg, and the engine
started it again at a lower rate in the same USB session (B-082's held capture restart, silence 0.3 s). Built in
cdd1b5ed, 7b1e9c4d and 341f2d0b; taken out completely in 9fa18c58: code, the window sentence "Even at 30 fps..." in 14
languages, the notice key with the rate, the packet counting, its tests. No option is left.

Why (C:/dev/ggl-wt/186-bridge-x264-review.md, "Delta 3", the real run_bridge and engine with real FFmpeg and ddagrab):
- E1: a step while the processor is full froze the picture for 6.9 s (8 loops on 8 processors) and 12.5 to 13.4 s
  (8 or 16 loops, 4 runs), in 9 of 9 runs with 8 or more loops; the same load without the watch kept 36 to 42 pictures
  a second, then 50 to 52. Cause: NVIDIA's nvwgf2umx.dll starts 36 threads at priority 1 in every ffmpeg that uses
  ddagrab; a terminated ffmpeg is gone only after they ran, which they cannot while every processor is full (7.5 s
  until the pipe closed, 0.02 s with testsrc2). The engine's thread waited all that time: no heartbeat for 6.4 s.
  My own 399 ms came from a file source without ddagrab.
- E2: 3 s of load (a game's loading screen) left 30 for the whole session, although the PC held 50 to 52 again.
- E3: on a 4K desktop with 8 processors the capture chain alone gives 49 to 52 pictures a second at 60: steps to 45
  (and to 30 on 4 processors) with nothing to gain (delay 24.5 / 24.9 / 27.9 ms at 60 / 45 / 30).
- E5: the "cannot keep up" sentence stayed for the session, also after a link pause of 3.2 s. E6: the step's notice
  replaced the driver advice on Home. Both went with the window files back at 53479df6; a test keeps the advice.
- My own measurement: the frame rate cannot tell queues full at the edge (98-99 % of the rate) from a still screen
  with ddagrab (55-59 a second at 60, 97 %), so a watch on it misses the very case it was for.

Kept: the rate from the timing test at the start (60 / 45 / 30, 64 % of the period, unknown time 30, a rate the person
set as the upper bound), the bitrate that follows it, the further test per card, SHRAMKO_BRIDGE_X264.

E4 fixed (9fa18c58): the start line ("picture at 45 fps, 12 Mbps, ddagrab + libx264.") and so Home and the window's
numbers name the rate that is sent (stream_rate()), for the timing test, an unknown time, a rate the person set and
the switch; the libx264 command check uses the same rate.

**Known limit, in plain words.** The rate is chosen once, at the start. When a game takes the processor later in the
session, the processor can fall behind; FFmpeg then holds about 4 pictures and the delay rises to about 65 ms at 60 fps
and about 90 ms at 45 (measured), until the load ends. Nothing in the session lowers the rate; the next Start measures
again and picks the rate that then fits.

**Tests.** Lane file 112 passed. E4: negative control against 341f2d0b NEG OK (8 of 10 cases fail there; the 2 at 60
fps pass, as they should). The command list of a PC whose card encodes (NVENC, AMF, QSV; ddagrab and gfxcapture; 60
and 100 fps; modes new, 160, new60; native on and off; test and session commands: 200 entries, 8 refused by
goggles-bridge in both) equals origin/main e32c4fe1 entry for entry. The 149 files that import bridge_goggles2 or read the window (stream, i18n, home.html, shell.html), at 9fa18c58: 3,265 passed, 3 skipped, 0 failed.
Program change of the lane against ae6d863f: orchestrator/bridge_goggles2.py +113 / -21; the window files unchanged.

### Repeating the preset measurement

On a quiet PC, holding C:/dev/.goggles-lock, about a minute in all (400 pictures per content, 1080p, 60 fps, 4 cores):

    B="python -X utf8 scripts/bridge_x264_bench.py --ffmpeg C:/dev/_tools/ffmpeg-9.1-essentials/bin/ffmpeg.exe --folder <tmp>"
    $B --preset superfast --threads 1 --content text noise --pictures 400 --load 0 time    # then --load 4
    $B --preset ultrafast --threads 1 --more 8x8dct=1 --content text noise --pictures 400 --load 0 time    # then --load 4

Rule (lead): superfast only if it keeps up (0 late pictures) both idle and with 4 busy loops; otherwise ultrafast stays.
The 22.12 16:00-16:10 run (overlapping another worker's file search from 16:07) gave superfast t1 noise 181.9 ms median
with 537 late pictures idle; that one run is the only basis for keeping ultrafast now.

## Chosen setting and why

`-c:v libx264 -preset ultrafast -tune zerolatency -profile:v high`, 60 fps, 16 Mbps, buffer 384,000 bits (the NVENC
path's at 60 fps), no B-frames, one reference, IDRs at pictures 0, 6, 12, then one a second, `-x264-params
aud=1:repeat-headers=1:scenecut=0:threads=1:8x8dct=1`.

- One thread, because zerolatency gives one slice per thread in **every** frame (measured: threads 1/2/3/4 -> 1/2/3/4
  slices in keyframes and in all other frames). NVENC as the Integra path runs it sends **1 slice in keyframes** and 1 to 3
  in other frames (measured 21.12 on testsrc2: new/100 fps 169x1, 124x3, 2x2 slices; 160/100 fps all 1). Only one thread
  matches its keyframes; the Goggles 3 route uses one thread for the same reason ("the goggles' decoder wants one slice
  per frame"). Every libx264 frame then has fewer or as many slices as NVENC's frames of the same kind.
- ultrafast, because superfast with one thread misses the frame time: on noise it fell behind at once (537 of 600
  pictures late, median 182 ms). ultrafast with one thread kept up on all content, idle and loaded.
- 8x8dct=1: ultrafast turns it off and the stream drops to Constrained Baseline (eyepiece_pc's note); the Goggles 3 route
  sets it too. Live Goggles 2 test 4 (ultrafast, 8 Mbps, without it) left trails; test 4b (superfast 20 Mbps) did not.
  Whether ultrafast at 16 Mbps with 8x8dct leaves trails is for the live run.

## Measured (22.12, this PC: i9-7980XE, RTX 4090, monitor 3840x2160 at 30 Hz; FFmpeg 9.1 essentials)

Script `scripts/bridge_x264_bench.py` (raw logs were in the scratchpad). 1080p, 60 fps, pinned to 4 cores (8 logical
processors); "load 4" = four busy loops on the same cores as a stand-in for a simulator (estimate of a simulator, not one).

| libx264 | content | median / p95 / max ms per picture | late | CPU ms per picture | cores |
|---|---|---|---|---|---|
| ultrafast, 1 thread (chosen) | text, idle | 10.4 / 11.6 / 13.3 | 0 | 11.4 | 0.68 |
| ultrafast, 1 thread (chosen) | noise, idle | 12.5 / 14.7 / 21.7 | 0 | 13.7 | 0.82 |
| ultrafast, 1 thread (chosen) | text, load 4 | 10.4 / 11.7 / 15.4 | 0 | 11.6 | 0.70 |
| ultrafast, 1 thread (chosen) | noise, load 4 | 12.6 / 14.5 / 22.3 | 0 | 14.4 | 0.87 |
| superfast, 1 thread | text / noise, idle | 15.8 / 20.5 / 25.5 and 181.9 / 201.4 / 209.6 | 0 / 537 | 17.3 / 19.9 | 1.04 / 1.09 |
| superfast, 3 threads | text / noise, idle | 8.2 / 11.0 / 17.0 and 9.8 / 13.3 / 19.4 | 0 | 18.4 / 24.1 | 1.10 / 1.45 |
| superfast, 4 threads | text / noise, idle | 7.8 / 9.7 / 14.0 and 9.7 / 12.3 / 17.3 | 0 | 21.3 / 29.0 | 1.28 / 1.74 |
| NVENC, Integra command, 60 fps | text / noise, idle | 4.6 / 5.0 / 5.5 and 5.4 / 9.2 / 15.8 | - | 4.4 / 3.7 | 0.26 / 0.22 |
| NVENC, Integra command, 100 fps | text / noise, idle | 4.6 / 5.1 / 5.6 and 5.1 / 5.4 / 5.9 | - | 4.7 / 4.0 | 0.47 / 0.40 |

Largest frame, 1800 pictures (30 s) each, limit 56,000 bytes, none over: chosen setting text 44,629, noise 43,887,
cuts (text and noise every other picture) **45,898**; superfast 1 thread 45,596 / 45,888 / 44,861; superfast 4 threads
44,505 / 39,480 / 44,370.

Colour conversion of the session's command (scale + pad + bgra -> nv12) on the processor: **4.9 ms CPU per picture at
1080p**, 18.6 ms from a 4K screen (ffmpeg -benchmark, 600 pictures, minus the source alone).

The session's whole command (ddagrab of this 4K screen, download, scaling, encode), 600 pictures: 36.4 pictures a second
(the monitor refreshes 30 times a second), 41.5 ms CPU per picture, 1.51 cores for the chosen setting. Not a 1080p number:
there is no 1080p monitor here.

The ladder with real FFmpeg and goggles-bridge and the old-driver stand-in (`nvEncodeAPI64.dll` answering NVENC 13.0
beside a copy of ffmpeg.exe; source in the analysis, section 5): ddagrab -> NVENC refused ("Driver does not support the
required nvenc API version"), libx264 passed, the window's reader gave the notice `bridge_processor` (60 fps): **1.42 s,
2 tests**. With gfxcapture (Goggles 2): 1.02 s, 2 tests. No NVIDIA/AMD encoder: 0.47 s, 1 test. The same PC without the
stand-in: NVENC passed in 0.80 s, 1 test, no notice (unchanged).

## Latency against the owner's 60 ms

What libx264 adds against NVENC on the same content, both at 60 fps: encode median **+5.8 ms** (text) and **+7.1 ms**
(noise), p95 +6.6 and +5.5 ms [measured]. The picture is also copied off the card and converted on the processor
(4.9 ms CPU per picture at 1080p [measured]; it runs in slices on several threads, so its share of the latency is up to
about 5 ms [estimate]). Against NVENC at its usual 100 fps, waiting for the next capture adds about 3.3 ms on average
[estimate, half the difference of the picture intervals]. Together about **+10 to +16 ms** [estimate]. The only camera
number of this route (Integra, NVENC, 1.6.0: 84 to 88 ms median, docs/research/pc-to-goggles-latency.md) is already above
60 ms, so the processor step cannot meet it either; it is the last step, with the line in the window.

## Live check (Integra, the lead)

1. Source run of this branch, the stand-in `nvEncodeAPI64.dll` beside a copy of ffmpeg.exe, `SHRAMKO_FFMPEG` pointing at
   that copy, a simulator running.
2. Window: the line "The graphics card could not encode the picture, so the processor does it now (60 fps, 16 Mbps)...",
   the plan line ending "ddagrab + libx264."; run log: "encoder test 1 FAILED ... NVIDIA NVENC" with the two driver lines,
   "encoder test 2 passed ... with the processor and ddagrab".
3. In the goggles: a picture (one slice per frame), no trails when windows move, no freeze for 10 minutes; the run log's
   largest frame under 56,000 bytes and no oversize stop.
4. Also with Goggles 2 if at hand (gfxcapture: test 2 "with the processor and gfxcapture").

NEEDS NATIVE CHECK: `home.bridge_processor`, `home.bridge_processor_driver`, `home.bridge_processor_amd`,
`home.bridge_processor_busy`, `home.bridge_processor_again` in cs, de, fr, hu,
id, it, nl, pl, pt-BR, ru, tr, uk, zh-Hans are machine translations; `py.texts.no_nvidia_amd_model` was only shortened.

## Tests

22.12 after the delta review (a3830a6c): tests/test_bridge_186_x264.py 75 passed; the new tests fail on 1c50245f
(neg_control NEG OK); 21 single mutations, each caught (unknown as proof, hint before busy, proof words ignored, absent
card ignored, fix gate, tried remedy, capture retests none / one too many, second test off / ignored / own capture, busy
wait, busy and again texts, size text, restart uses the card, the window's busy and again reading, last step, log ends,
ddagrab retry). 104 test files (all that import bridge_goggles2 or read its source, and all that read the window files),
four parallel parts: 2,338 passed, 3 skipped, 0 failed.

22.12 after the review: tests/test_bridge_186_x264.py 53 tests; 14 single mutations of the new logic (fix gate, second
card test and its capture, its result, busy wait, busy text, busy and capture sorting, size text, the reviewer's restart
mutation, the window's busy reading, the last step, both log ends, the ddagrab retry) each make at least one test fail.
104 test files (all that import bridge_goggles2 or read its source, and all that read the window files) in four
parallel parts: 2,315 passed, 3 skipped, 0 failed, on the merge with origin/train-185 (631f1db9).

Before the review:

`tests/test_bridge_186_x264.py`, 42 tests: 36 of the first 40 failed on 5e1678ad (NEG OK); 18 single mutations of the new
code each made at least one test fail; the command test fails on the superfast/4-thread commit (NEG OK, 22.12). Older
tests changed only where the ladder now goes on: test_bridge_161_f1c, test_bridge_second_try, test_bridge_163_f4,
test_bridge_170_qsv, test_bridge_identity_first, test_window_texts_170, test_nvenc_old_driver, test_goggles3_hand_over.
Not run: tests/test_web360_selftest.py (over 40 s, matched only the word 'notice', uses none of the changed files).

## Next (not in this lane)

- gdigrab for a PC where neither ddagrab nor gfxcapture gives a picture: its own capture graph (no hwdownload), a contract
  entry, and a latency run; about one screen refresh more is expected (estimate).
- A second FFmpeg with NVENC headers 11.1 for GTX 900/10: a pinned build, its licence files, a choice by driver, a tester
  with such a card.
- QSV for Intel: the largest frame on hard content under 56,000 bytes must be shown first, on a PC with Intel graphics.
- Seen while measuring, not this lane: NVENC with the Integra command fed pure noise from system memory gave frames of
  130,359 (100 fps) and 138,499 bytes (60 fps), over the guard's limit; which frames (first IDR or later) was not checked.
- README.md lines 55 and 395 say "NVIDIA or AMD graphics" for this route: change after the live run.

## Cost notes

- 21.12: the release gates held the lock for hours; queued measurement jobs had to be stopped twice and requeued. The
  scrolling-text content drew the whole source file each picture (7.6 pictures a second); drawing it once and cropping
  made 1800 pictures take 17 to 25 s. Cheaper: write the measurement as one self-contained queued script from the start,
  with its own lock handling and a time cap, and test the content generator's speed before the first long run.
- 22.12 review: four red tests were missed because tests were picked by file name; select by `grep -l bridge_goggles2`
  from the start. The mutation script copies HEAD, so commit before mutating. Most waiting: the one-minute measurement
  never found a quiet PC in 86 min; cheaper would be a slot from the lead (all other runs paused for that minute).
- 22.12 delta: most turns went to the longest-start counts (one dry run per kind) and to the session limit, which this
  PC did not reproduce; cheaper: print the rig's test lists once for all kinds, and ask the reviewer for the exact hold.
- 22.12 delta 2: a test whose fake gave the AMD card the NVIDIA text cost a debug run; write each card's answer
  explicitly in multi-card tests.
- 22.12 quiet minute: the CPU sampler took about 22 s per round instead of 3 s (Get-Process over every process); a
  sampler that reads only the total CPU counter would have shown when the disturbance began.
- 22.12 CLOSE IT: most turns went to a slower processor that was not one (a job cap starves the whole process; busy loops had no effect) and to fixing the probe (showinfo names, the source as the bottleneck). Cheaper: try each slow-down method with one timing run and check the Windows calls' return values before building before/after scripts.
- 22.12 lead decisions: most turns went to the step-down proof: the same 4 busy loops slowed ffmpeg to 43-46 a second once and to 56-60 three times, so the final step was not seen live. Cheaper: a load whose effect is measured first, for example a fixed share of a single pinned logical processor.
- 22.12 after Delta 3: the removal was cheap because the window files could go back to 53479df6 whole and the switch was re-applied on the bridge file of that commit; most turns went to the E4 test through the window.
