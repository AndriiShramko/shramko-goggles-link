# Lane 1104-colour (B-142, issue #199; colour part of PR #502)

Goggles 3 with a 1920x1080 screen on NVIDIA: ddagrab's RGB texture goes straight into `h264_nvenc`, and greens are dark
and strong red clips. Wanted: the right colours for no noticeable delay.

- [x] Cause found: FFmpeg, not the card (below).
- [x] Way found that costs no delay: FFmpeg with one constant changed.
- [x] Colours and delay measured, before and after.
- [x] PR #502: the encoder fix and the usage text taken, with the author's name.
- [x] Lead's decisions of 31.12: ship it in 1.10.4; then, after the review, not in the installer: the program makes the copy on
  the person's PC ("How it ships" below). Done on `release/1104`.
- [x] PR #502: d8d11164 taken as it is (it applied without a conflict; the file was not read or edited here).
- [x] Microsoft Defender: no threat in the changed `ffmpeg.exe` (31.12, signatures 1.469.52.0).
- [x] The whole suite once at the first form of it, the nearest files at the second ("Tests" below).
- [ ] A look at the goggles (list below). Nothing here ran against goggles.
- [ ] The built installer. A small packed program ran instead.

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

A copy of the pinned FFmpeg in which that constant is 1 for H.264. One byte differs (file offset 0x54e56be).
`orchestrator/ffmpeg_copy.py` takes only the pinned file and accepts only the known result:

    pinned  ed8f66cb877087a96f5bbb40a2944f0e764f2ad8870d5cb647360d912e62bc07
    result  94a4a0af4d85a9c92d4c853e08ecde0b4d66b2c18dabb57d9ba6f4e60e6be497

The command line, the chain and its fallbacks stay as they are:

- A driver that ignored the description would give today's colours. Only 616.92 was tried. FFmpeg 9.1 needs 610 or newer.
- AMD and Intel do not use this chain (`GPU_NATIVE` is `h264_nvenc` only).
- Two graphics cards: the chain is still used only when the NVIDIA card owns the screen and the test at the start passes.
- An FFmpeg of one's own (`SHRAMKO_FFMPEG`, another build) keeps today's colours.

## How it ships: the program makes the copy

The installer carries `ffmpeg.exe` as published. The first form had both files in it: 40 MB more to download and 110 MB more to
unpack at every start for everybody, and a PC without that room could not start at all.

**When.** `eyepiece_pc.probe_gpu_path` tests the no-copy chain with the published file, as in 1.10.3. When the NVIDIA card takes it,
`ffmpeg_copy.prepare()` makes the copy, before the picture starts, once per run. A card that does not take the chain, Intel, AMD and
the other goggles never come to that line.

**How.** Read `ffmpeg.exe`, check its SHA-256, change the constant, write `bt709/ffmpeg.exe.<process>-<time>.part` in the unpack
folder, read it back and check the SHA-256, rename it to `bt709/ffmpeg.exe`, start it once with `-version`. A file that lies there
already is used when its SHA-256 is right, and never changed or replaced; two windows at once share one copy. It goes away with the
unpack folder. From source it is `installer-out/ffmpeg-bt709/ffmpeg.exe` and stays.

**What can go wrong.** Each of these ends in the chain of 1.10.3, and the line `colours: BT.601 ...` in the log says why:

| What | What happens |
|---|---|
| no room (less than 221 MB free), no right to write, a scanner takes the file, wrong hash, another file in its place | no copy |
| Windows or a scanner does not let it start | found by the `-version` start |
| slower than 3 s | the picture starts with the published file; the copy goes on being made and serves the next start of the same run |
| it is removed later in the run | the next start does not find it and takes the published file |
| it is refused in the test of a later start, or only its test fails | the same test with the published file |
| it is held in the test of a later start and never answers | after 25 s the same test with the published file, once per run |
| it is held in the test of the even capture (`capture_pace.works`) and does not read | that test is ended after 8 s |
| it passed, and the session cannot start it | the session starts again at once with the published file |
| it starts and gives no picture: ends without a word, ends twice with a message, or stands still for 5 s | the next start takes the published file |
| `SHRAMKO_FFMPEG` names another build | no copy, the colours of that build |

**Why not one changed file for everything.** Other goggles hand RGB to NVENC too: Goggles 2 as goggles-bridge's own users run it
(gfxcapture), Integra with `--experimental-integra-native-capture`, and the spare capture of that path. Which matrix these goggles
show is not known. The code points to BT.601: the ordinary chain of that path says `out_color_matrix=bt601`, and goggles-bridge wrote
it to name what the conversion does, not after a look at the goggles ("These checks do not measure headset color rendering", its
`WINDOWS_QUALITY.md`). So they keep the published file and their colours.

The log of every start says `colours: <matrix>; FFmpeg: <which file>` (Goggles 3, Goggles 2 and Integra, N3), and `--selfcheck` has a
line too. `SHRAMKO_BT709=0` switches the copy off, to compare in the goggles.

### Measured (31.12, this PC, Microsoft Defender on, real-time protection too)

- A small one-file program with the program's own code, in a folder with Cyrillic and Chinese letters on C:, a 1920x1080 part of
  the screen. From the start of the chain's test to the first bytes of the picture, five runs each, in turn: without the copy
  1.90 to 3.43 s (median 2.08), with it 3.47 to 4.07 s (median 3.57): 1.5 s more. The second start in the same run: 1.09 to
  2.59 s and 1.08 to 2.45 s.
- Where the 1.5 s go: reading 0.07, SHA-256 0.25, writing and reading back 0.4, the first start 0.75 (the second takes 0.06: the rest
  is Defender's look at a new program). On U: writing takes 0.9 s more.
- Two such programs at once: each made its own copy with the right SHA-256, 3.78 and 3.84 s. Both unpack folders were gone after.
- Colours through the program's own choice: largest patch error 1.2 with the copy, 38.9 with `SHRAMKO_BT709=0`.
- Refusals by Windows itself (access rules on a test folder), the whole sender against the tests' receiver on this PC: no right to
  write, the copy may not be started, the copy refused after its test. Each time 120 of 120 pictures were sent on the no-copy chain,
  with the reason in the log.

### Licence

We ship the published FFmpeg. `ffmpeg-SOURCE.txt`, `NOTICE` and `THIRD_PARTY.md` (each also in the package) say that the program
changes one constant in its own copy on the person's PC, what, where, when and by whom. The source is named with a patch for it: `packaging/ffmpeg_bt709.patch`, also in the package. It was applied to
the n9.1 `nvenc.c` and gives exactly that line. The licence text and the configure line were in the package already. Still open
from before: the sources of the libraries inside the gyan.dev build (x264, x265 and others) are not mirrored by us, only linked.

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

## PR #502 (head 30ab3f4629cd74d743807f50b9a1a3ced34482aa)

Taken:

- 30ab3f46 as it is: `orchestrator/n3_encode.py` no longer returns an encoder that passed only the test with the black
  picture. That was the open finding of the first report. A side effect: with a locked screen at the start no encoder is
  found, and the person gets the reasons instead of a stream without a picture.
- d8d11164 as it is: `qsv-zc` to `qsv-sys` when the person chose `qsv-zc`, bicubic scaling and BT.709 for `qsv-sys`, with its
  three tests, and the usage text. One of its tests failed on his own commit too (`-fflags` in a command that has no input);
  his correction of that one line is in d1223ad2, and only that line was taken from there (c47f1c9f). Its `qsv-sys/gdi` step names no matrix, so the colours there stay BT.601.

Left out on purpose: d1223ad2 (20 Mbit/s, buffer 2M, GOP 60 for every N3).

## What to look at in the goggles

1. Goggles 3, screen 1920x1080, NVIDIA, the packaged program: green, red and skin like on the monitor, no new delay, the first
   picture a second or two later than before. The log
   has `colours: BT.709 (the graphics card converts); FFmpeg: 9.1, our copy ...`. The same with `SHRAMKO_BT709=0`: today's
   dark green, `colours: BT.601`.
2. Integra or Goggles 2, ordinary start: colours as in 1.10.3, the log says BT.601 (Integra also with the native flag).
3. N3 on a PC with Intel graphics: `qsv-sys`, colours and sharp text (PR #502). His PC is the only one so far.

## Tests

After the change to a copy made on the PC, at 362ad641: the 152 files that touch the sender's start, FFmpeg command lines, the spec,
the licences, the notes and the other changed texts: 3510 passed, 40 skipped, 0 failed (2 processes, Chrome, no real adb, pinned
goggles-bridge). G1, G3, G6 (0 hard, 7 notices), LINKS passed; ruff passed. The whole suite was not run again.
Pieces taken out one at a time in a copy of the tree (16 of them: the call before the picture, both hashes, the rename, the time
limit, the look at the room, each of the four repairs, the spec and others): each one failed at least one of the new tests.

After the review's repair, at e0171cf0: the 62 files that name the copy, `capture_pace`, the report or the notes: 1763 passed, 2 skipped,
0 failed; the three new tests fail on 5f086d88; G1, G6 (0 hard, 7 notices), LINKS, ruff passed. A held program with the real limit: 8.0 s.
The log then says "exit code 1" or "no pictures within 8 s", whichever is noticed first.

The whole suite in parts at 7c06e303 (the first form, both files in the installer) (2 processes, Chrome in place of Edge, no real adb, pinned goggles-bridge, without
`tests/test_gui_i18n.py`): 589 files, 10919 passed, 132 skipped, 2 failed, 40 minutes.

- `test_native_sender.py`, `FrameDiagnosticSession`: mine, the new log line also came with the test picture. Fixed in 5be50261
  (the line is for screens); the files that run a sender session passed after it: 54 files, 1019 passed, 54 skipped.
- `test_native_key_asked_again.py` (one test counts key pictures by the clock): passed four times when repeated.

Negative control for `tests/test_1104_ffmpeg_copy.py` with the old program, build and licence files: 11 of its 18 tests failed.

## Not verified

- The goggles themselves, other NVIDIA cards and drivers, a PC with two graphics cards.
- A whole 1920x1080 desktop at 60 Hz: this screen is 3840x2160 at 30 Hz, a 1920x1080 part was grabbed.
- Delay while a game loads the card.
- Intel and AMD: this PC has neither.
- The built installer: only the small program above ran packed.
- A full disk, a slow PC, a scanner other than Defender: only with made-up faults in the tests. On a PC that needs more than 3 s
  for the copy the first picture of each run of the program has the colours of 1.10.3, the next start in that run the right ones.
- When the program is ended hard (Task Manager), its unpack folder stays, as before; now the copy (110 MB) can be in it.
- The log line on the N3 when OpenN3Display's own sender makes the picture: that way uses no FFmpeg and has no such line.

## Cost notes

Most turns went to finding the bundled FFmpeg (its folder had been moved; it is in
`installer-out/dist/ShramkoGogglesLink/_internal`) and to a C++ compiler for the driver test (`ziglang` from PyPI into a scratch
folder worked at once). Reading `nvenc.c` first would have saved the first delay series.
Second stage (shipping): most turns went to finding every chain that hands RGB to NVENC. `ffmpeg_copy.rgb_to_nvenc` now answers
that for any command line.
Third stage (the copy made on the PC): the numbers of the packed program came late; timing the steps first showed that a scanner
reads the file again at each opening, which cost a second round. The suite took 40 minutes and found one thing the nearest files did not: run every file that
starts `eyepiece_pc.session` before the suite.
Fourth stage (repair after the review): short, because the patch came tried. A test with a program that holds after `-version` in the
third stage would have saved it.
