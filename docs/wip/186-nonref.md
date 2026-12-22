# Trial 186-nonref: `-nonref_p 1` of h264_nvenc

Branch `lane/186-nonref` from bb6fb7e8 (lane 186-queue-freeze). Question: does NVENC give pictures nothing refers to, so that
a burst can be thinned without waiting for a key? **Answer: no. The option does nothing here. No code was written.**

RTX 4090, driver 616.92 (NVENC API 13.1), the shipped FFmpeg 9.1 essentials. 22.12.2026. No goggles, no timing run.

## Results

1. **Not one non-reference P picture.** The stream was read itself (`nal_ref_idc`, slice type, `frame_num`).
   - Our arguments (`_encoder_args`: p1, ull, CBR, 30 Mbit/s, 250 ms buffer, `-bf 0 -refs 1`) with and without the option: three
     clips (moving camera; hard pan with noise; still with a small moving part), 60 and 100 fps, 1800 pictures each. The files
     are byte for byte the same in all six pairs.
   - D3D11 pictures, as on the real path: also none.
   - Each setting changed alone or together: refs, zerolatency, delay, B, key expression, tune ll / hq / lossless, preset p2 / p4 / p7,
     VBR, constant QP, lookahead 1 to 32: none. HEVC: none. With B pictures allowed all 90 non-reference pictures are B, which
     need a picture of delay.
2. **Leaving them out and decoding the rest:** nothing to leave out, not run.
3. **Price:** none, the stream is the same. Encode time not measured, the lock was not taken.
4. **Support:** FFmpeg (`nvenc.c:1137`) sets `rcParams.enableNonRefP` and asks for no capability; the NVENC header 13.1 has none
   for it among 61. So FFmpeg cannot say that a card does not do it. Here it is ignored without a message. Older cards and
   other drivers: not tried.
5. **Replay with the real pattern (none)** is that of bb6fb7e8: the limits do not hold at 43 or 193 holes and 100 fps.
6. **Receiver:** `eyepiece_bridge.c` and `hwdec.c` never read `nal_ref_idc` or `frame_num`. A picture goes to the decoder as it came; only
   the key flag of our own header, the queue of 16 and the 1 MiB limit decide. By the standard a left-out non-reference
   picture leaves no hole in `frame_num`. What DJI's decoder itself does is closed code: only the goggles can show it.

## What would give such pictures

The card offers temporal layers for H.264 (`NV_ENC_CAPS_SUPPORT_TEMPORAL_SVC` = 1, at most 4 layers, asked from the driver). With two layers
every second picture should be one nothing refers to. FFmpeg 9.1 has no option for it, so it needs a patched FFmpeg or a helper of our
own that calls NVENC. Not tried: whether it works with ull and CBR, and what it costs.

Replay with that pattern assumed, read to panel, 100 fps, holes of 64 ms, 3 seeds of 5 minutes, median / p95 / p99 ms; still a
minute; longest still:

| Holes a minute | now | layers, budget 2 % | layers, no budget |
|---|---|---|---|
| 43 | 10 / 15 / 58; 14.7 s; 979 | 11 / 19 / 41; 5.9 s; 979 | 12 / 20 / 42; 0.1 s; 959 |
| 193 | 11 / 28 / 57; 39.5 s; 1029 | 12 / 27 / 43; 37.0 s; 1029 | 14 / 42 / 51; 0; 90 |

So even perfect layers would not hold all three limits: at 43 holes one long still picture is left, at 193 p95 is 42 ms. The statement
in `186-queue-freeze.md` that the option met all three was from one seed and an assumed pattern; it is corrected there.

## Recommendation

Drop the option. The way that closes the case is in the receiver: show the newest decoded picture when more than one or two wait.
It needs no special stream, works with every encoder and card, and costs no quality. Not simulated here.

## Cost notes

- One wrong turn: the stream reader stopped on streams without access unit delimiters in the middle of the sweep. The first check (are
  the two files the same?) answered the question in a minute; do that before writing a reader.
