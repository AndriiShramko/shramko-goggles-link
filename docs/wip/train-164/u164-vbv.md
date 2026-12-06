# u164-vbv: picture buffer 250 ms of the bitrate by default, never over 1 MiB (lead 34, 06.12)

Base `train-164` 7a8552b, branch `u164-vbv`, worktree `C:/dev/ggl-wt/u164-vbv`. Commit after every step, no push.
Device-safety rules: `docs/wip/train-plan/00-common.md` "## Device-safety rules" (this lane changes how big a picture
can be on the way to the goggles: the 1 MiB rule is a goggles rule).

## Why (measured on the owner's hybrid laptop by camera, vault b98bec3, lead 34 decision (a))
Desk latency screen->eyepiece p50/p95 ms and 1 Hz pulse dips per second (keyframe every 1 s squeezed by a tight buffer):
QSV default 44.2/53.2, dips 16/s; QSV `--vbv-ms=250` 44.6/54.1, dips 7/s; NVENC default 45.0/69.5 (max 154);
NVENC `--vbv-ms=250` 39.6/61.0. Same latency, half the pulse. Owner: latency first, then smoothness; the pulse was his
"compression problem every second". Keyframe interval STAYS 1 s (goggles cannot ask for a keyframe); bitrate stays 30.

## Steps
1. **V1 default.** Not given `--vbv-ms` -> the encoder's buffer = 250 ms of the CURRENT bitrate (`_encoder_args` in
   `eyepiece-pc/eyepiece_pc.py` ~176, `encoder_command` ~486; `VBV_MS_RANGE` ~1105; the tester's `--vbv-ms` still wins).
   Every encoder the plan has (nvenc, qsv, amf, x264 software, and whatever else `_encoder_args` builds); every restart
   of the encoder (autotune bitrate/fps steps) recomputes it from the new bitrate.
2. **V2 cap.** The buffer never exceeds the existing 1 MiB rule (`autotune.MAX_IDR_BYTES`, the note at autotune.py ~90:
   "Mbit/s x buffer / fps over 1 MiB makes keyframes the goggles drop"): read how that rule is computed today and make
   the 250 ms default obey it with margin (e.g. at 50 Mbit -> ~140 ms). One rule, not two copies of the number.
3. **V3 visible.** The existing encoder/start log line shows the buffer in ms and bytes and "(default)" or "(--vbv-ms)".
   The Mac native path (`macos-native/`) logs a buffer it does not apply: leave it, write one line in Status.
4. **Tests.** (a) defaults: the buffer is 250 ms of the bitrate for each encoder at 30 Mbit; (b) property over a grid of
   bitrates 5..120 Mbit x fps 30..120 x encoders x `--vbv-ms` given/not: the buffer bytes never exceed the rule's limit;
   (c) `--vbv-ms` given wins (in range); (d) autotune step recomputes. NEG for (a) and (b) against 7a8552b
   (`C:/Users/andri/.claude/skills/limit-safe-work/scripts/neg_control.py`). Then every test that reads
   `_encoder_args`/`encoder_command`/`vbv` (`git grep -l -e vbv -e encoder_command -e _encoder_args tests/`), ruff.
   Existing tests that pinned the old 2-picture default: update them to the new default only where the default is
   what they test; say which in Status.
5. **Self-test** of the real encoders on this PC (main PC: NVIDIA + whatever `--selftest`/the encoder self-test tool
   in the repo runs — find it via `docs/agent-map.md`; it must NOT open USB or goggles): nvenc and x264 IDR sizes at
   30 Mbit with the new default vs 7a8552b; QSV/AMF only unit-tested here (say so).

Python: `C:/dev/ggl-wt/venv313/Scripts/python.exe`. Never run the program/launcher against goggles or USB.

## Status
- [x] V1 (one commit with V2: a 250 ms default without the cap is 1.56 MB at 50 Mbit, an unsafe state). `vbv_size()`
  in `eyepiece_pc.py` is the one sizing rule, called by `_encoder_args` on every encoder start (steps re-size it).
  Default 250 ms (`VBV_DEFAULT_MS`) for nvenc, qsv, amf, x264, videotoolbox (vaapi has no buffer: CQP). The preset's
  `vbv_frames` (1/2 pictures) no longer sizes the buffer; pictures only when the user chose them: new
  `autotune.Plan.vbv_frames_set` (= `bool(o.vbv_frames)` after settings.json merge), read by `plan_encoder_numbers`.
  Follow-up (gui lane, not done here): the window in Auto still shows the preset's "buffer N pictures"
  (`gui/stream.py` `plan_settings`, `gui/home.py` 496) while the encoder uses 250 ms.
- [x] V2 cap = `vbv_cap_bytes()` = `IDR_CAP_BYTES` (eyepiece_pc.py, R22 guard, == `autotune.MAX_IDR_BYTES`) x
  `VBV_CAP_SHARE` 0.9 = 943718 bytes; applies to default, `--vbv-ms` and pictures. 0.9 not the lead's "~140 ms at 50":
  that needs 0.83 and cuts 30 Mbit to 233 ms, against test (a) and the measured 250 ms. Now 50 Mbit -> 151 ms,
  60 -> 126 ms, 120 -> 63 ms. `autotune.limits()` (pictures at 50 fps, no margin) left as is.
- [x] V3 `encoder_buffer_line()`: "encoder buffer 250 ms = 937500 bytes (7500000 bits) at 30 Mbit/s (default)" /
  "(--vbv-ms)" / "(N pictures chosen in the settings)" + ", cut to 943718 bytes: ..." when the rule cut it; said in
  `session()` `command()` at every encoder start where it changed (a step logs the new size). The tester line no
  longer prints bits (points to this line). Mac: `native_sck` path returns before it (VideoToolbox native command
  takes no buffer, so no line); `macos-native/` left untouched as the plan says.
- [ ] V4 tests + NEG
- [ ] V5 encoder self-test

## Review + goggles-safety adversary (one agent, after V5): verdict first line SHIP/HOLD
## Cost notes
