# T3-A L2b: the Annex B splitter hands a picture on when its last byte is in (lane file)

Plan: `t3-a-web360-lat.md`, section "### L2b", budget row 9b. Branch `t3-a-web360-l2b` from `de363de`.
Nothing here ran on goggles: everything is "not confirmed on goggles" until the lead's live run.

## Status
- [x] 1. Paths read: every product path goes through `session()` -> `encoder_reader()` -> `AccessUnitSplitter`
  (desktop, test source, the 360 player's `pipe360`); `-f h264`, `-flush_packets 1`, `-aud 1` / x264 `aud=1`,
  one slice per picture asked for (x264 `threads=1`; NVENC, QSV, AMF default one slice). SPS/PPS(/SEI) sit after
  the AUD inside the IDR packet (x264 `repeat-headers=1`; NVENC no global header). Not on the product path:
  `scripts/roundtrip_frame.py`, `scripts/pipeline_probe.py` (old cut, unchanged), FLV framing (already per tag).
- [x] 2. Signal chosen and wired (see "Signal"), old cut kept where not proven, one log line says so.
- [x] 3. Tests `tests/test_annexb_sized.py` (fake receiver = a queue tap), NEG on `de363de`; measured on this PC.

## Signal (why this one)
ffmpeg prints one stderr line per encoded packet, `-stats_enc_post pipe:2 -stats_enc_post_fmt "SGLAU {n} {size}"`
(FFmpeg 6.1+, asked once per binary by `size_lines_supported`). The size is the encoder's own AVPacket length;
the raw `-f h264` muxer writes exactly those bytes, so "size bytes are here" is a length framing that keeps the
bytes exactly as the encoder wrote them (FLV would rewrite them into AVCC and back, and FLV measured slower in
t2-a 5d). "The pipe looked empty" was rejected: ffmpeg writes a big picture in 32 KB pieces and a Windows read
returns whatever is in the pipe, so an empty pipe proves nothing.
Guards in `AccessUnitSplitter(sized=True)`: the first 30 pictures are cut at the next AUD as before and each
length must equal its announced size (catches any muxer or bitstream-filter change, bytes before the first AUD,
trailing zeros); indices must be 0, 1, 2 ... (a lost or garbled line is caught; lines are matched whole);
every size cut must start with an AUD, hold no other AUD, and be followed by an AUD or by bytes that can still
become one; a cut ending in `00` or `00 00 01` waits for the next bytes. Any miss: back to the next-AUD cut for
the rest of that encoder run, one line `Picture hand-over: back to the next-AUD cut (...)`. A picture whose size
line is late still leaves at the next AUD, so it never waits longer than before. Encoder restart = new ffmpeg,
new `SizeLines`, new splitter, count from 0. Over-limit, IDR cap (1 MiB), filler strip unchanged.
Residual (not provable by bytes): after calibration a size too SMALL whose picture ends exactly at a read
boundary looks right; its guard is that the number is ffmpeg's packet size of that very index.

Per encoder: `h264_nvenc`, `libx264`: sized (checked on this PC, below). `h264_qsv`, `h264_amf`, `h264_vaapi`,
`h264_videotoolbox`: old cut, log line `Picture hand-over: at the next picture (packet sizes not checked for X)`.
ffmpeg without `-stats_enc_post`: old cut, line `... (this ffmpeg has no -stats_enc_post)`. FLV framing: untouched.

## Measured on this PC (ffmpeg N-113238, RTX 4090, test pattern 1920x1080 to a pipe, no goggles, no window)
Script `U:/Temp/goggles-video/main-pc/l2b/l2b_measure.py ENC FPS FRAMES`: per picture the time from the read
that holds its last byte to its hand-over, old cut and sized cut on the same bytes; both give identical pictures.
Results `U:/Temp/goggles-video/main-pc/l2b/measure-3.txt` (pictures after the 30 calibration ones, ms):

| Encoder, fps | old p50 / p95 / max | sized p50 / p95 / max | pictures by size |
|---|---|---|---|
| libx264 30 | 30.25 / 46.44 / 51.86 | 0.0 / 0.0 / 0.0 | 150 of 180 |
| libx264 100 | 8.69 / 13.6 / 27.22 | 0.0 / 0.0 / 0.52 | 570 of 600 |
| h264_nvenc 30 | 30.61 / 46.28 / 47.98 | 0.0 / 0.0 / 0.0 | 150 of 180 |
| h264_nvenc 100 | 2.9 / 25.57 / 29.72 | 0.0 / 0.15 / 0.27 | 570 of 600 |

All runs: pictures byte-identical between the two cuts, mode stayed `sized`, no fallback note, first picture a
keyframe. ("0.0": the size line came before the last byte's read.) The time is from the READ of the last byte,
not from ffmpeg's write; the read thread is idle in these runs, so the two are close.

Tests: `tests/test_annexb_sized.py` 17 passed; NEG on `de363de`: NEG OK (fails on the old code). Stream pipeline
(29 test files that touch session, reader, splitter, command): 362 passed, 2 skipped, 1 failed =
`test_play360_args.py::test_session_feeds_the_encoder_...`: the new `-h full` probe was the first Popen it
recorded; fixed in the test by seeding `_SIZE_SUPPORT` (keeps its assertion); after that file plus 360, x264
stream and splitter tests: 55 passed. `ruff check` on the 4 changed files: clean.

## Not verified
- Goggles: nothing ran on goggles (RULE 2). The live run must show it (see the plan's L2b readiness).
- QSV and AMF: no Intel or AMD adapter on this PC; they keep the old cut.
- latprobe fake A before/after: not run (it starts the sender's session; left to the lead's run).
- Users' bundled ffmpeg builds: only this PC's build was checked; another build without the option keeps the old cut.
- The whole suite and gates: not run (the lead's). The `-h full` probe adds one short ffmpeg start per binary.

## What the live run must show
Sender log has no line `Picture hand-over: back to the next-AUD cut` and no `at the next picture` line for NVENC;
goggles show a clean picture (no smear or grey blocks after the 31st picture), the same shown/late counts as
before, and latprobe A p50 lower by about one capture period (10 ms at 100 fps, 33 ms at 30 fps).

## Cost notes
- Most turns: waiting on the 29-file pipeline run (6 min, mostly `test_watchdog_sh.py`) with blocked sleeps;
  cheaper: run it once in the background with `SHRAMKO_FFMPEG` and PATH set, and exclude `test_watchdog_sh.py`.
