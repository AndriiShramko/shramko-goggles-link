# Lane 187-small (version 1.8.7)

Branch `lane/187-small` from `origin/train-187` (be91bd65). Small fixes that already work for other projects: items 6, 8,
9, 11 and 14 of the vault note "чужие доработки для очков (2026-12-23)". No goggles, no adb, no installer, no PR.
This PC has one video card, an RTX 4090: no Intel and no AMD encoder, no Mac. What that leaves open is under "Not proven".

## Status

- [x] Item 8: two more key pictures at 0.5 s and 1.5 s on the Integra route (NVENC)
- [x] Item 9: Mac, minimumFrameInterval shorter than 1/fps, with a limit at the asked rate
- [x] Item 14: N3 on 01.00.1000 and newer, what is known about the way back, with its limit
- [x] Item 11: older AMD cards, N3 route and Goggles 3 route; gdigrab when ddagrab refuses (N3)
- [x] Item 6: Intel, N3 route (needs the commit of item 11: the encoder test and its steps)
- [x] Item 6: Intel, Goggles 2 / Integra route, only where it is not slower than the processor
- [x] Fast gates (G5 ruff, G6 scan, LINKS: 0 failed), 1027 related tests passed, every item with a negative control (NEG OK), push
- [x] adversary-small findings 1 (MAJOR) and 2 (MINOR) fixed; both attack tests pass; equivalent lane tests added; related 0 failed (NEG OK)

## adversary-small findings 1 and 2 (fixed 23.12)

- **Finding 1 (MAJOR), `bridge_goggles2.py`.** An Intel (qsv) session that passed every test and then failed in the
  session was an error loop: the next Start took Intel again, where 1.8.6 streamed with the processor. Now a genuine
  Intel session failure (size limit, lost session, oversize frame) records the run's log directory in the in-memory
  `_INTEL_FELL_BACK` (`note_intel_fell_back`, called in the `FrameTooLarge` / `SessionError` / `RuntimeError` handlers of
  `run_bridge`); `choose_settings` then gets `intel=None` for that directory (`intel_fell_back(log_dir)`), so the next
  Start goes straight to the processor. A PC where Intel works is unchanged, and a fresh launch tries Intel once more.
  `--encoder=libx264` / `--encoder=x264` is now accepted (`ENCODERS`, `make_settings` -> `x264_settings`, the no-card
  refusal and `settle`'s Intel comparison skip it): the way back by hand. The ladder order is untouched.
- **Finding 2 (MINOR), `eyepiece_pc.probe_amf`.** On a card that refused `ultralowlatency` and encodes with
  `lowlatency`, the 60 s background re-test of ddagrab (which fails) wrote `ultralowlatency` back over the running
  session's word, so a restart asked for the refused word before falling to the processor ~4 s later. `probe_amf` now
  starts from, and on a full failure restores, the word already in `AMF_USAGE` (`was`), so once the session settled on
  `lowlatency` the re-test keeps it; a card where no word works still leaves the usual `ultralowlatency`.
- Tests: `tests/test_187_intel_fallback.py` (finding 1, 5 tests) and `tests/test_187_amf_sticky_usage.py` (finding 2).
  Both adversary attack tests pass against the fix; negative control on each new test is NEG OK on head c77cb62e.

## Item 8

- `bridge_goggles2.keyframe_expr`: IDRs at 0, 0.1, 0.2 s as before, then at 0.5 s and 1.5 s, then every 30 s.
- The engine starts the encoder when the session is up (`_session`: state `ready` -> `start_encoder`), so picture n is about
  n / fps after the session opened. Every new encoder of a session gets the same start.
- Goggles 2 (mode 160) is not changed: goggles-bridge's own command already sends an IDR every 0.1 s for 3 s.
  libx264 has one IDR a second, AMF one every 3 s: neither waits 30 s.
- Frame limit (56,000 bytes), NVENC on the RTX 4090, 4 s of made pictures each, old against new rule
  (`C:/dev/ggl-wt/logs-187/small-kf.txt`): scrolling text 100 fps, largest frame 43,154 -> 45,351 bytes; 60 fps 47,265 -> 47,265;
  testsrc2 43,392 and 47,216 with the new rule. Pure noise is over the limit with both rules in the same way
  (130 KB, no key picture needed).
- First seconds: the pictures right after 0.5 s are larger on text (mean of 0.5-1 s 15.7 -> 18.2 KB at 100 fps, 16.2 -> 22.4 KB at
  60 fps) and stay inside the buffer.

## Item 9

- `minimumFrameInterval` = 1/(1.2 x fps) in `mac-app/.../ScreenSource.swift` and `macos-native/sgl-capture.swift`. The value is the
  proposal of eyepiece-pc issue #11: its author measured `--fps 120` on a 100 Hz screen, 94-100 pictures a second instead of 86-90.
- A shorter interval alone would send 120 a second on a 120 Hz Mac asked for 100: neither file limits the rate. `CapturePace`
  (one period of credit, nothing saved up in a pause) is in front of the encoder in both. A picture over the rate is kept
  for the timer that repeats the last one on a still screen.
- `mac/mac_capture.swift` was right already with its usual `--capture-fps 240` and has its own limiter; only `--capture-fps` at
  or just over `--fps` gave the bad interval, that is closed.
- Not changed: `macos-native/vtbench.swift` (a bench, not in the program).

## Item 14

- The sentence is in `n3_firmware.DOWNGRADE_TEXT` (every console refusal on 01.00.1000 and newer), in the window's refusal of the
  one-button analog (14 languages; the 13 others are machine translations) and in `docs/n3-firmware.md`.
- It says: known from an analysis of the firmware files only, nobody reported doing it. No advice, no promise.

## Item 11

- Goggles 3 route (`eyepiece_pc.probe`, `probe_amf`): h264_amf refused with `ultralowlatency` is tested once more with `lowlatency`; the
  session and the window use the word that encoded. NV12 on the processor, `-bf 0` and gdigrab after ddagrab were there already.
- N3 route: `n3_video0.choose_encoder` tests the stream's own command (3 pictures, thrown away) before the root channel is opened,
  so a PC that cannot encode changes nothing on the goggles. Steps: `LADDERS`. The first step is the command of 1.8.6. No
  `--n3-encoder`: NVIDIA first, then AMD, then Intel (a PC without NVIDIA had no picture from the window before). A chosen encoder
  stays with its own card. All of it is behind `--experimental-n3-stream`, as today.
- Goggles 2 / Integra: goggles-bridge's AMF command uses `-usage transcoding`, the refusal of `ultralowlatency` cannot happen there.
- On this PC (RTX 4090, FFmpeg 9.1) the first step passes in 1.2 s, nvenc-cpu with gdigrab in 0.9 s; AMF is refused (no amfrt64.dll).

## Item 6, N3

- `qsv-zc` (zero copy, vpp_qsv) stays the first Intel step; where it fails (UHD 620, HD 520: 80070057) `qsv-sys` copies the picture to
  memory and encodes with the same h264_qsv settings, in one `-filter_complex` graph; then gdigrab.
- There is no processor step on this route, so there is nothing to compare the delay with.
- Checked here with NVENC in the place of the missing Intel encoder: the same graph gives 120 of 120 pictures.

## Item 6, Goggles 2 / Integra

- When: no NVIDIA and no AMD encoder of the PC works, the processor passed its test (the exact place where 1.8.6 would start with
  libx264), and the PC has an Intel card. A PC with a working card never meets the Intel test; its command is unchanged.
- Decision (`bridge_goggles2.intel_instead`, `bridge_intel.better`), all measured on the PC before the goggles get a picture:
  1. one picture of this screen through the Intel command; 2. the timing test of 1.8.6 (`x264_speed`, `x264_rate`) with the Intel
  encoder: at least the processor's rate; 3. the delay: 75 made pictures handed over one by one at the stream's rate, time until
  the last byte is out, for both encoders: Intel's usual AND worst delay at most the processor's, no picture over 56,000 bytes.
  Any test without a result keeps the processor. The run log says the numbers and why Intel is not used.
- Extra time at Start on such a PC, measured here with libx264 in both places: two delay tests of 1.5 s, one timing test 0.8 s, the
  made pictures 0.2 s, plus one capture test (about 1 s). Other PCs: none.
- The delay test was checked with real encoders here (RTX 4090, FFmpeg 9.1, 60 fps): libx264 13.8 / worst 14.6 ms, again 13.4 /
  14.4; NVENC 4.9 ms; NVENC told to keep pictures back (`-delay 4`) 35.9 / 36.4 ms. So it shows a held picture, a rate test does not.
- What it cannot show: a queue between the capture and the encoder, which is what gave 300 ms in goggles-bridge #63. That is
  closed by the command: capture and download are one graph in both modes (`check_settings` refuses anything else), as in the
  author's fix. Both graphs ran here with libx264 in the encoder's place: 180 of 180 pictures, ddagrab and gfxcapture.
- Settings: those of the Goggles 3 route's h264_qsv (ran on an Intel laptop), 60 fps, 16 Mbps, buffer 384,000 bits, one IDR a second.
- `--encoder=qsv` (console) takes Intel without the comparison, for a live run or a person's own choice.
- Window: the line "The Intel graphics of this PC encode the picture (60 fps, 16 Mbps)." is English only and has no notice on Home.

## Not proven

- Item 6: no Intel graphics here. Not known: whether h264_qsv takes these settings on a given Intel generation, its largest picture on
  hard content, its real delay. If a picture is over the limit on the noisy test content, the processor stays.
- Item 6 on goggles: nothing. No report of Quick Sync on Goggles 2 after goggles-bridge's queue fix.

- Item 11: no AMD card here. The words and the order come from people's tests on their PCs (issues #13, #20, #34 of OpenN3Display);
  nobody reported a picture in the goggles with `lowlatency`. olezkas had one with gdigrab and Intel.

- Item 9: nothing was compiled or run (no Mac here). The formulas are run from the Swift text in Python
  (`tests/test_187_mac_frame_interval.py`); the Swift tests `CapturePaceTests.swift` run in the macOS CI of the train's pull request.

- Item 8 on goggles: whether an Integra ever ignores the three first key pictures. The source saw it on Goggles 2.

## Live scenario (Integra)

1. Goggles on, More > DJI Virtual Flight open, this PC (RTX 4090), the build of the train.
2. Start. Pass: the picture is there within 2 s of "READY". Write down the time.
3. Stop, Start again, five times in a row, without leaving Virtual Flight. Pass: no Start stays black; no "oversize" line in
   the run log.

4. Item 6 needs a PC with Intel graphics whose NVIDIA or AMD encoder does not work (or none). This PC has none, so it cannot be
   run here. On such a PC: `--experimental-bridge --encoder=qsv --bridge-seconds=60`, Virtual Flight open. Pass: a picture, no
   "oversize", the mouse follows the hand. Then the same without `--encoder`: the run log has the line "from picture to encoded
   picture" with both numbers, and the encoder named after "picture at" is the quicker one.

## Cost notes
- Most turns: reading the encoder choice of `bridge_goggles2.py` (choose_settings, settle, run_bridge) in slices, and tests that pin
  the whole ffmpeg command in three files. Cheaper: a map row that names those functions and those tests before the first edit.
- adversary-small fixes: most turns went to tracing where a session failure is caught in `run_bridge` and how the `intel=` callback
  flows through `settle`, and to picking a persistence that does not leak across tests. Cheaper: the map row above plus a note that
  per-run state keyed by `log_dir` is the test-safe way to persist a decision across Starts (the `AMF_USAGE` entry-word trick avoided a
  new global for finding 2).
