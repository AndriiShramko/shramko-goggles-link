# Lane 1104-colour (B-142, issue #199; colour part of PR #502)

Goggles 3 with a 1920x1080 screen on NVIDIA: ddagrab's RGB texture goes straight into `h264_nvenc`, and greens are dark
and strong red clips. Wanted: the right colours for no noticeable delay.

- [x] Cause found: FFmpeg, not the card (below).
- [x] Way found that costs no delay: FFmpeg with one constant changed. `packaging/ffmpeg_bt709.py` makes that copy.
- [x] Colours and delay measured, before and after.
- [x] PR #502: the encoder fix and the usage text taken, with the author's name.
- [ ] **Lead's decision: ship the changed FFmpeg** (steps below). Until then nothing changes for users: the program's command
  is the same and the installer still bundles the pinned file.
- [ ] A look at Goggles 3 with the changed copy. Nothing here ran against goggles.
- [ ] PR #502's parts in `orchestrator/n3_screen.py` (list below), by the lane that owns that file.

## Cause

NVIDIA's driver takes the matrix for its own RGB to 4:2:0 conversion from the stream's colour description. A small program
that hands NVENC a BGRA D3D11 texture (driver 616.92, RTX 4090) gave:

| `colourMatrix` in the stream's description | Pictures | Largest patch error, read as BT.709 |
|---|---|---|
| none | BT.709 | 1.2 |
| 1 (BT.709) | BT.709 | 1.2 |
| 5 or 6 (BT.601) | BT.601 | 38.9 |

FFmpeg writes 5 for every packed RGB input: `libavcodec/nvenc.c`, n9.1, line 1170,
`vui->colourMatrix = to_nv_color_matrix(AVCOL_SPC_BT470BG)`. No option reaches it: `-colorspace bt709` and `setparams` left
the 5 in the stream. The comment of 17.12 in #199 ("NVENC stays BT.601 whatever the tags say") saw this: the tag never
reached the card.

## The way chosen

`python packaging/ffmpeg_bt709.py <pinned ffmpeg.exe> <new ffmpeg.exe>` writes a copy in which that constant is 1 for H.264.
One byte differs (file offset 0x54e56be). It takes only the pinned file and writes only the known result:

    pinned  ed8f66cb877087a96f5bbb40a2944f0e764f2ad8870d5cb647360d912e62bc07
    result  94a4a0af4d85a9c92d4c853e08ecde0b4d66b2c18dabb57d9ba6f4e60e6be497

The command line, the chain and its fallbacks stay as they are, so there is no new way to fail:

- A driver that ignored the description would give today's colours. Only 616.92 was tried. FFmpeg 9.1 needs 610 or newer.
- AMD and Intel do not use this chain (`GPU_NATIVE` is `h264_nvenc` only).
- Two graphics cards: the chain is still used only when the NVIDIA card owns the screen and the test at the start passes.
- The other user of the same path is `--experimental-integra-native-capture` (off by default): its colours would change too,
  and which matrix an Integra shows was not measured.
- An FFmpeg of one's own (`SHRAMKO_FFMPEG`) keeps today's colours.

## Numbers

RTX 4090, driver 616.92, Windows 10, pinned FFmpeg 9.1, 31.12. Colours: `tools/colour-tests/round_trip.py` (24 patches, four
ramps; error = largest of R, G, B, in steps of 255).

| Chain | Patches max / mean | Red | Green | Blue | Grey and white | Ramps max: grey, red, green, blue |
|---|---|---|---|---|---|---|
| today, no copy | 38.9 / 13.4 | 24.1 | 38.9 | 14.8 | 0.1 | 0.7, 24.6, 39.6, 15.2 |
| changed copy, no copy | 1.2 / 0.5 | 0.6 | 1.1 | 0.7 | 0.1 | 0.7, 1.5, 1.5, 1.5 |
| through CUDA | 1.2 / 0.5 | 0.6 | 1.1 | 0.7 | 0.1 | 0.7, 1.5, 1.5, 1.5 |
| copy chain | 1.2 / 0.5 | 0.6 | 1.1 | 0.7 | 0.1 | 0.7, 1.5, 1.5, 1.6 |

The real screen (one ddagrab picture split to the encoder and to memory, 8x8 blocks of one colour, two places): coloured blocks
up to 20.2 off today, up to 1.2 with the changed copy. Few coloured blocks were on the screen (9 to 150).

Delay: `tools/capture-rate/measure.py`, paced as in the program, a 1920x1080 part of the screen, 48 Mbit/s. From a change on
the screen until the sender holds the whole picture. Five runs of 9 s per cell, the chains in turn. Median (smallest to
largest), ms:

| Chain | 60 fps, p50 | 60 fps, p95 | 100 fps, p50 | 100 fps, p95 | Pictures/s | Processor cores (60 / 100) | GPU % (60 / 100) |
|---|---|---|---|---|---|---|---|
| today | 30.5 (28.6 to 30.8) | 38.7 (36.4 to 39.6) | 18.7 (17.4 to 20.2) | 24.1 (22.0 to 26.9) | 60.0 / 100.0 | 0.2 / 0.2 | 14 / 14 |
| changed copy | 30.3 (28.7 to 30.8) | 38.3 (36.7 to 39.1) | 18.6 (17.2 to 19.5) | 25.1 (21.8 to 26.5) | 60.0 / 100.0 | 0.1 / 0.1 | 13 / 14 |
| through CUDA | 33.9 (32.5 to 34.7) | 42.7 (40.1 to 43.3) | 21.8 (21.6 to 22.0) | 26.4 (26.2 to 26.6) | 60.0 / 100.0 | 0.4 / 0.5 | 24 / 28 |
| copy chain | 35.9 (33.7 to 36.4) | 44.2 (41.6 to 45.6) | 24.4 (23.9 to 25.1) | 30.1 (29.6 to 33.9) | 60.0 / 99.8 | 1.1 / 1.8 | 23 / 34 |

An earlier series of four runs of 12 s gave the same order: CUDA 4.4 (60 fps) and 4.2 ms (100 fps) over today, the copy chain 5.4
and 5.2. One of its 32 runs (today, 60 fps) gave no picture and is counted as a run without a number. The first attempt of the
five-run series gave no picture in any of its 40 runs, on every chain; the cause was not found, the same script worked minutes
later, and that attempt is not in the table. Other programs used the card during all of this.

## Tried and dropped

- **CUDA:** `hwdownload,format=bgra,hwupload_cuda,scale_cuda=format=nv12:out_color_matrix=bt709:out_range=limited`. The best the
  unchanged FFmpeg can do: right colours for about 3 to 4 ms. The second choice if the changed copy is refused.
- **swscale at 1:1 without bicubic and pad:** as slow as the copy chain.
- **`scale_d3d11`:** "Could not create the texture (80070057)", for nv12 and for bgra. It has no matrix option.
- **`hwmap=derive_device=cuda`** from D3D11: -40. **D3D12:** NVENC in FFmpeg takes only CUDA and D3D11 frames.
- **libplacebo, Vulkan:** not in the bundled build.
- **A matrix on the RGB before the encoder:** no filter of this build does it on a D3D11 frame, and pure green would need more
  than 255.
- **The scaled path:** right because it is a copy path (swscale is told BT.709); at 1:1 it is the copy chain of the table.

## To ship it

1. `python packaging/ffmpeg_bt709.py <pinned> <new>`, then `SHRAMKO_FFMPEG=<new>`.
2. `packaging/licenses/ffmpeg-SOURCE.txt`: the new SHA-256 and a notice that we changed the file, with the date and the line of
   `nvenc.c` (GPL version 3, section 5). `REAL_PIN` in `tests/test_ffmpeg_pin.py` and the last test of the first part of
   `tests/test_1104_colour.py` follow.
3. `python tools/colour-tests/round_trip.py --ffmpeg <new> --chain native --max-error 3`, and the tests with
   `SHRAMKO_BT709_FFMPEG=<new>`.
4. The file has a new hash, so virus scanners do not know it: scan the installer before the release.
5. One look at Goggles 3.

Without editing a finished program: build FFmpeg 9.1 with that one line changed, or propose the line to FFmpeg and wait for a
build that has it.

## PR #502 (head 30ab3f4629cd74d743807f50b9a1a3ced34482aa)

Taken:

- 30ab3f46 as it is: `orchestrator/n3_encode.py` no longer returns an encoder that passed only the test with the black
  picture. That was the open finding of the first report. A side effect: with a locked screen at the start no encoder is
  found, and the person gets the reasons instead of a stream without a picture.
- The usage text of d8d11164 (`qsv-sys` as a value of `--n3-encoder`).

Not taken, because it is only in `orchestrator/n3_screen.py`, which this lane must not touch:

- d8d11164: `qsv-zc` to `qsv-sys` when the person chose `qsv-zc`, the bicubic scaling and the BT.709 conversion and tags of
  `qsv-sys`, with their three tests in `tests/test_n3_transport_pc.py`. So the colours of the N3 on Intel are **not** fixed here.
  `git merge-tree` says the commit applies to main without a conflict. Its tests expect 12M / 400K / 120 at that commit.
  Without a chosen encoder main already goes on from `qsv-zc` to `qsv-sys` (`FFMPEG_STEPS`).

Left out on purpose: d1223ad2 (20 Mbit/s, buffer 2M, GOP 60 for every N3).

## Not verified

- The goggles themselves, other NVIDIA cards and drivers, a PC with two graphics cards.
- A whole 1920x1080 desktop at 60 Hz: this screen is 3840x2160 at 30 Hz, a 1920x1080 part was grabbed.
- Delay while a game loads the card.
- Intel and AMD: this PC has neither.

## Cost notes

Most turns went to finding the bundled FFmpeg (its folder had been moved; it is in
`installer-out/dist/ShramkoGogglesLink/_internal`) and to a C++ compiler for the driver test (`ziglang` from PyPI into a scratch
folder worked at once). Reading `nvenc.c` first would have saved the first delay series.
