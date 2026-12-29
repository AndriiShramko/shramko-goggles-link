# Lane 1103-intel-size (B-139)

Branch `lane/1103-intel-size` from `origin/main` (release 1.10.2). A laptop with Intel HD Graphics 620 only, Goggles 2: the
program tests Intel Quick Sync, refuses it for one picture of 64,119 bytes (the goggles take 56,000), and the processor
encodes at 30 fps, 8 Mbps with a CPU load of about 85 %. Its worst delay (p95) was 134 and 183 ms, the processor's 42 and 23 ms.
This PC has no Intel graphics. No goggles, no adb, no installer, no PR.

## Status

- [x] One second try (`bridge_intel.second_try`, `encoder_args(held=True)`, `bridge_goggles2.intel_instead`)
- [x] The arguments that passed are the ones the goggles get: `is_held(settings)`, `settings.tested`, `check_settings()`
- [x] The run log: which pictures were the largest and the latest, for both encoders, and which of them were key pictures
- [x] The settings line of the run log names the encoder and the rate that run (`settings_words`)
- [x] Tests: `tests/test_b139_intel_second_try.py`; the adversary's breaks that no test noticed (29.12) got one
- [x] Adversary, 29.12: no blocker; no second try for the worst delay alone, the reason of the large picture corrected
- [ ] A report from a PC with Intel graphics only (below)

## What was chosen

One variant: `-b:v` three quarters of the peak, `-maxrate` and `-bufsize` as before, `-max_frame_size` 48000.

- `-max_frame_size` is the only option of `h264_qsv` that is about a single picture, the first one included. Intel's
  documentation has it for the VBR kinds of rate control only, and FFmpeg picks CBR when `-b:v` equals `-maxrate` (the first try).
- The lower average (6 of 8 Mbps, 12 of 16) makes it VBR, and it should also make the first picture smaller on a driver that
  ignores the size: Intel's public encoder source raises a buffer under two average pictures to two of them and 1 KB, which is
  67 KB at the first try's rates (64,119 bytes fit) and 51 KB at these. The closed Windows driver may differ.
  `-low_delay_brc`, already in the command, counts in VBR only as well: key pictures may pulse once a second.
- 48,000 is the buffer in bytes, not the goggles' limit: the documentation allows small overshoots.
- Not chosen: only a lower bitrate (the encoder stays in CBR and nothing holds one picture); only a smaller buffer (FFmpeg gives the encoder
  an output packet of the buffer size the driver reports back, `qsvenc.c` `packet_size`, so a picture of 64,119 bytes means that the
  driver had already raised our 48,000: a conclusion from the source, not seen in a log); `-extbrc`, look-ahead (they keep pictures back).
- Sources: oneVPL "Encode structures" (`mfxExtCodingOption2::MaxFrameSize`: "used in VBR based bitrate control modes and ignored in
  others", "minor overshoots are possible"; `LowDelayBRC`) and FFmpeg `libavcodec/qsvenc.c` (the choice of CBR or VBR), read 29.12.

Rules: `better()` and `MAX_FRAME_BYTES` are unchanged. The second try comes only when the size of a picture refused Intel;
not when the worst delay alone did (a second throw of the dice: in the adversary's simulation 49 % of bad PCs instead of 28 % passed), when the rate is too low, a test has no result, the usual delay is over the processor's, or the person named an encoder.
It costs one delay test (75 pictures: 2.5 s at 30 fps, 1.25 s at 60), and one picture of the session's command when it passed.

The window's start line says the average, for example 6 Mbps, where the first try would say 8.

## Not proven

- The effect: no Intel graphics here. Not known: how large the HD 620's largest picture is with these arguments, whether its driver
  (27.20.100.9664) obeys the size, whether the late pictures come from the size at all. If not, the processor stays, as today.
- FFmpeg 9.1 of the installer knows the option (`-h encoder=h264_qsv`, and it gets past the argument check here); the encoder
  itself could not open here.
- The picture's quality with the lower average.
- "worst" is the 95th percentile of 60 pictures, so three pictures are later than it. They are the three the log now names.

## Left open

- A PC where Intel passes the first try (as in 1.10.2) runs with the 67 KB buffer: later pictures can be over 56,000 bytes;
  goggles-bridge drops them, three in short order end the run. Whether the held arguments should be the first ones is for a measurement on real Intel graphics.
- The refusal is not remembered: every Start of such a PC takes about 2.5 s more.

## What to look at in the next report

`pictures of that test, counted from 0`: three latest numbers in a row (31, 32, 33) are one stall of the PC; every 30th (30, 60; at
60 fps only 60) are key pictures. The first try's line and the second one's are both there.

## Cost notes

Most turns went to reading `bridge_goggles2.py` in slices and to a search over whole folders that the slow disk never finished:
`git grep` answers the same in a second. The path of the pinned FFmpeg (`C:/dev/_tools/ffmpeg-9.1-essentials`) and a checkout of goggles-bridge
(`SHRAMKO_GOGGLES_BRIDGE=<another worktree>/_upstream/goggles-bridge`) in the task would have saved three of them.
