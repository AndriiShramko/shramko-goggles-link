# sgl-capture-win: native Windows capture helper

`sgl-capture-win.exe` captures one monitor and encodes it to H.264 in a single process. It is the Windows counterpart of `macos-native/sgl-capture` and writes the same records. The sender runs it as a pipeline when you pass `--capture native`. Without the helper, or without that option, the sender uses its ffmpeg pipelines as before.

```
DXGI Desktop Duplication (event driven, newest desktop wins, LastPresentTime = capture time)
  -> cursor drawn on a copy; in pan mode a crop window with margin (and optional shear)
  -> D3D11 video processor: scale + letterbox (only when the sizes differ)
  -> a shader writes NV12: BT.709 limited range, each colour sample taken from where the display draws it
  -> NVENC on the same D3D11 device (no copy to the CPU; only in a build with -Headers),
     else a Media Foundation hardware H.264 encoder
  -> stdout: one record per access unit
```

Nothing in the helper talks to the goggles, and nothing here changes the goggles.

## Build

You need Visual Studio 2022 or newer with **Desktop development with C++**. Nothing here downloads anything.

```powershell
powershell -ExecutionPolicy Bypass -File windows-native\build.ps1
# with NVENC: windows-native\build.ps1 -Headers <folder with nvEncodeAPI.h> [-Out <path\sgl-capture-win.exe>]
```

- **Without `-Headers`:** the helper encodes with a Media Foundation hardware H.264 encoder only (AMD, Intel, and NVIDIA's own MFT). It needs nothing from outside this repository.
- **With `-Headers`:** NVENC is compiled in as well, and `--encoder auto` tries it first. You need `nvEncodeAPI.h` from FFmpeg's [nv-codec-headers](https://github.com/FFmpeg/nv-codec-headers) (MIT), tag `n12.1.14.0`, which you get yourself; pass its `include\ffnvcodec` folder. That is NVENC API 12.1, which needs NVIDIA driver 531.61 or newer at run time. The NVENC library comes with the driver and is loaded at run time; without it, the helper falls back to Media Foundation.
- Only NVENC makes non-reference pictures, so `--ref-every` needs the NVENC build.

The build uses `/W4 /WX` (a warning is an error) and `/MT`, so no Visual C++ runtime has to be installed. The output, `windows-native/sgl-capture-win.exe`, is gitignored. The installer does not bundle it; `packaging/` is unchanged. `--capture native` takes the helper from `$SHRAMKO_NATIVE_HELPER` (a full path), else from `windows-native/` in this checkout.

## Use it from the sender

```powershell
python eyepiece-pc\eyepiece_pc.py --capture native ...            # opt in
python eyepiece-pc\eyepiece_pc.py --capture native --pacing 3 ... # credit pacing (bridge with EP_OP_PACING)
```

`--capture native` is explicit, like any other `--capture` value. If the helper is missing or its probe fails, the log says why and the run stops. Leave the option out to use the ffmpeg pipelines.

The sender looks for the helper in this order:
1. `%SHRAMKO_NATIVE_HELPER%` (`0`, `off` or `no` turns the native path off);
2. next to the frozen app;
3. `windows-native\sgl-capture-win.exe` in the repository.

Before the session starts, the sender probes the helper on the chosen display: 10 pictures with `--probe`. With `--control`, the helper also takes commands from the sender:
- an IDR when the queue breaks or the goggles send EP_NEEDKEY, so the pipeline isn't restarted, and one more when the IDR the sender waits for is dropped as late itself;
- a picture budget derived from EP_CREDIT;
- the head pose in pan mode.

The helper exits when its stdin closes, so it never outlives the sender.

The sender passes `--chroma-shift 2.25,0.5` to the helper: Goggles 3 draw the colour 2.25 px and 0.5 px away from the brightness (see [Colours](#colours)). The numbers belong to Goggles 3 (`native_sender.CHROMA_SHIFTS`); a model that is not in that table gets no shift. `%SHRAMKO_NATIVE_CHROMA_SHIFT%` is a tester's switch: `off` for none, or other numbers as `X,Y`. The helper's start line in the session log ends with `, colour shift 2.25,0.5` when a shift is in use.

Strong red and strong blue are off by default: `%SHRAMKO_NATIVE_RED_KNEE%` and `%SHRAMKO_NATIVE_BLUE_KNEE%` are testers' switches for the helper's `--red-knee` and `--blue-knee` (see [Strong red and blue](#strong-red-and-blue)). `on` gives the numbers measured on Goggles 3 (`native_sender.RED_KNEES` and `BLUE_KNEES`: `0.15,0.29` each; a model that is not in those tables gets none), other numbers go as `K,C`, and `off` or nothing means no knee. The start line then also ends with `, red knee 0.15,0.29, blue knee 0.15,0.29`.

### The picture rate, the log and automatic tuning

The helper makes a picture when the desktop changes, at most `--fps` a second. On a still desktop it repeats the last picture every 100 ms. So the send rate of a native session follows the screen: about 10 a second on a still desktop, and the screen's rate of change (under the cap) otherwise. The ffmpeg pipelines grab on a fixed clock, so their rate does not depend on the screen. The two rates do not measure the same thing.

Two rules set when a picture goes:
- **The `--fps` cap is a fixed grid:** picture k may go at the start + k / fps, so one late wake-up does not delay every picture after it. Counted from the last picture's own start, the cap gave 48.2 to 49.6 pictures a second at `--fps 50` on a 60 Hz screen; on the grid 50.00.
- **One picture per refresh of the screen,** when the screen's refresh rate is below `--fps`. Windows reports more changes than the screen shows (pointer moves, overlay planes), at uneven times. A change that comes sooner than 0.9 refresh periods after the last picture waits: it goes out with the next change after that, or one period after the last picture. The rate control then counts with the screen's rate, so each picture gets the bytes of the pictures the screen can really give (62.5 KB instead of 37.5 KB at 30 Mbit/s, `--fps 100`, 60 Hz). Not in pan mode; `--no-screen-rate` switches it off. After a mode change during the stream (a game that switches the refresh rate) the helper reads the rate again and says `screen now N Hz`. The sender counts its freshness limit (older than two frame periods is late) with the rate at the start of the session (`native_sender.fresh_fps`).

| `--fps 100`, a 60 Hz screen with a 60 fps video and the pointer moving | Pictures a second | Gaps p05 / p50 / p95 | Bytes a picture | Capture to out |
|---|---|---|---|---|
| before | 98.3 | 8.9 / 10.1 / 11.5 ms | 16 KB | 6.0 ms |
| one picture per refresh | 60.5 | 14.8 / 16.6 / 18.0 ms | 39 KB | 6.1 ms |

(PC only, RTX 2060 SUPER, 2026-12-12.) Live on Goggles 3 (2026-12-06, a game and a video on a 60 Hz screen, the goggles in their 100 Hz mode): 62 to 81 pictures a second while the pointer moved, 10 late pictures and 4 `push_frame vop#0: -1001` in 100 s before; a steady 58.6 to 59.6 a second after, with 11 late pictures in 100 s while the sender still counted 10 ms periods, and 0 once it counted with the screen's 16.7 ms.

The session log has the helper's own lines:
- **Its start line,** once for each helper start (an autotune step starts a new helper): `sgl-capture-win: capture output 0 of <adapter>, 3840x2160 -> 1920x1080, nvenc, 100 fps cap, 30.0 Mbit/s, keyint 100, ref every 1, screen 60 Hz`. `screen 0 Hz`: the rate is not known (or `--no-screen-rate`), so the screen rule is off.
- **Its RESULT line** when it stops (below). The sender tells the helper to quit and waits up to 1 s for the line before it kills the process. `screen` near 0 with `repeats` near 10 means that the desktop it captured did not change.
- **Its last counters,** if it stopped without a RESULT line: `sgl-capture-win: no RESULT line; last counters, ...`.

Automatic tuning reads a send rate under 95 % of the target as load, and steps down after two such windows (`autotune.StepPolicy`). For a native session the rate alone says nothing, so there a window is low only when both are true:
- the send rate is under 95 % of the target;
- the helper was busy: it spent 85 % or more of the window making pictures (`busy` in its STAT lines, below). Then it cannot make more pictures than it does, so the PC is the limit.

A still desktop is not load, and it does not block a step back up. Nor is a screen slower than the stream: a 100 fps stream on a 60 Hz screen sends about 60 pictures a second, and the helper waits for the screen, it is not busy (24 % in the measurement above). Without a reading (no STAT line in the window) a window is not low. The heat rule and the rule for pictures over 1 MiB are unchanged. A slow link is not in this signal: its pictures count as `late-dropped`, as before.

### Key pictures

A native session has no key picture every second: on a still screen each one was a twitch in the goggles. The sender starts the helper with `--keyint 0 --key-ms 60000` and asks it for a key picture (`idr` on its stdin) when the goggles need one:
- its own late drop and the end of a pause, and EP_NEEDKEY, as before;
- a rise of the receiver's `dropped` counter in EP_FRAME;
- the stock receiver's log line `waiting for next keyframe`;
- no shown picture (EP_FRAME) for 0.3 s while pictures go out.

At most one request a second (`native_sender.KeyRequests`): at the start the receiver says `waiting for next keyframe` several times in a row, and four large key pictures one after another made the pictures behind them late. `--keyframe-seconds` and `--keyframe-interval` do not apply to the native path (the log says so for `--keyframe-interval`).

With a one-picture buffer (`--vbv-frames 1`, the window's manual buffer of 1 picture), NVENC's ultra-low-latency tuning gives a key picture the bytes of one ordinary picture, so it looks coarser than the pictures before it. The sender then passes `--key-bytes`: 450 KB at 50 fps, in proportion to the frame period at another rate, never over the 1 MiB rule of the encoder buffers. The helper sets NVENC's ratio of a key picture to an ordinary one from it (1 to 15; the driver ignores more). A ratio, not a hard limit. The Media Foundation encoder ignores it.

| 50 fps, 30 Mbit/s, a 60 fps video on the screen (PC only, RTX 2060 SUPER, 2026-12-12) | Key pictures | Other pictures, median |
|---|---|---|
| `--keyint 50 --vbv-frames 1` | 70 KB, every second | 67 KB |
| `--keyint 0 --key-ms 2000 --vbv-frames 1 --key-bytes 450000` | 278-280 KB, every 2 s | 52 KB |
| the same with `--vbv-frames 2` (no budget) | 128 KB, every 2 s | 60 KB |

Live on Goggles 3 (2026-12-06, on the base of #160 then, the goggles in their 100 Hz mode, a game and a video on a 60 Hz screen): 54 to 59 key pictures in 100 s before, 2 in the last run; with a fake receiver that injects the faults, a key picture 19 ms after the log line, 270 to 330 ms into a silence and 18 to 22 ms after the counter. The owner, wearing the goggles: no twitch each second.

A picture that waited in the sender longer than two frame periods is late. On the ffmpeg pipelines it is dropped, and the pictures after it up to the next key picture with it (a late key picture still goes out when nothing newer is queued). With the native helper a late picture of any kind goes out when nothing newer is queued: it is the freshest picture there is, and dropping it would only break the chain and cost a key picture. Live on Goggles 3 this took the late drops from 11 in 100 s, each followed by a key picture, to 0.

## Run it by hand

```powershell
sgl-capture-win --fps 100 --bitrate 40000000 --adapter 0 --output 0 --keyint 100 --seconds 5 > out.sglf
python macos-native\validate.py out.sglf 400 --sglf --win-helper --ffmpeg <path\ffmpeg.exe>
```

| Option | Meaning |
|---|---|
| `--fps N` | Picture rate cap. A picture is made only when the desktop changed, a repeat is due, the pan pose moved or an IDR is wanted. |
| `--bitrate BPS` | Average bit rate (capped VBR). |
| `--vbv-frames N` | VBV size in average frames, 1–30 (default 2). Bounds the largest picture, and so the time it takes on the link. |
| `--adapter N --output N` | DXGI adapter and output, numbered as ffmpeg's ddagrab counts them. |
| `--width W --height H` | Encoded size (default 1920x1080). The desktop is scaled and letterboxed into it. |
| `--keyint N` | An IDR every N pictures (0 = only on request). |
| `--key-ms MS` | An IDR when MS have passed since the last one (0 = never by time, the default). With `--keyint 0`: IDRs on request and this one. Not with `--synthetic`. |
| `--key-bytes N` | NVENC with `--vbv-frames 1`: a key picture may take about N bytes (NVENC's ratio of a key picture to an ordinary one, 1 to 15), 0 to 1048576. 0 (default): the driver's ratio. |
| `--ref-every N` | One reference picture in N, 1–16. The others are non-reference pictures that the goggles may drop without breaking the stream. NVENC only; see the note on POC type 2 below. |
| `--repeat-ms MS` / `--no-repeat` | Re-send the last picture after MS without a change (default 100). |
| `--no-screen-rate` | Off: at most one picture per refresh of the screen, and the rate control counting with the screen's rate, when that is below `--fps` (see [The picture rate](#the-picture-rate-the-log-and-automatic-tuning)). Not with `--synthetic`. |
| `--encoder auto\|nvenc\|mf` | `auto` tries NVENC first (in a build with `-Headers`), then a Media Foundation hardware encoder on the same adapter. |
| `--chroma-shift X,Y` | For a display that draws the colour X px left and Y px up of the brightness: each colour sample is taken from where it will be drawn. Each number within -8 to 8, fractions allowed. Default `0,0`: the 4:2:0 position of H.264. See [Colours](#colours). |
| `--red-knee K,C` | For a display that boosts colour and clips strong red: Cr above K is pressed linearly into K to C, so pure red (Cr 0.5) goes out as C. 0 < K < C <= 0.5. Off unless given. Shader only; not with `--synthetic`. See [Strong red and blue](#strong-red-and-blue). |
| `--blue-knee K,C` | The same for Cb: for a display that clips strong blue. Pure blue (Cb 0.5) goes out as C. |
| `--convert auto\|shader\|vp` | Who writes NV12. `shader`: the helper's shader (needed for `--chroma-shift` and the knees). `vp`: the D3D11 video processor, as before the shader. `auto` (default): the shader, and the video processor on an adapter that gives no views of an NV12 picture's planes. |
| `--frames N` / `--seconds S` | Stop after N pictures or S seconds. |
| `--probe` | Encode 10 pictures, write nothing to stdout, exit 0 when it worked. |
| `--control` | Commands on stdin (below). |
| `--stats-ms MS` | A STAT line on stderr every MS, 100–60000 (0 = none, the default): the counters since the start, for the program that started the helper (below). |
| `--pan PPD` | Pan mode: crop a window that follows the head pose, at PPD desktop pixels per degree. |
| `--margin WxH` | Pan mode: encode a picture larger than the panel, so the goggles can steer the window themselves (bridge `-X`, EP_VIEW). |
| `--pan-invert-yaw` / `--pan-invert-pitch` | Pan mode: flip the direction of an axis. |
| `--pan-shear-ms MS` | Pan mode: pre-shear the picture horizontally for a rolling scan-out of MS milliseconds while the head turns. |
| `--check-options` | Check the options and exit. |
| `--label TEXT` | Prefix of the RESULT line. |
| `--synthetic` | No screen capture: generated pictures on a fixed clock (see below). 1920x1080 only; not with `--control`, `--pan` or `--margin`, nor with `--chroma-shift`, `--convert` or `--stats-ms`, which it would not use (its pictures are made as NV12, its times go to `--trace`). |
| `--trace FILE` | With `--synthetic`: one JSON line per slot, and a summary. |
| `--warmup-slots N` | With `--synthetic`: the trace names the first N slots as warm-up. The helper treats every slot the same; the check leaves the warm-up out of its times and bit rate. |

Exit codes:

| Code | Meaning |
|---|---|
| 0 | At least one picture was written. |
| 1 | An error, logged on stderr, or no picture was written. |
| 2 | Bad options. |
| 3 | The desktop changed size. The sender restarts the pipeline. |

The last line on stderr is a summary:

```
RESULT out 15.7 fps | screen 11.2 fps | repeats 4.5 fps | compose+encode 2.39 ms | capture->out 3.42 ms (max 25.70) | 12 KB/frame | skipped for credit 0 | busy 4 % | encoder nvenc
```

- `out`: pictures written a second. `screen`: new desktop frames taken a second. `repeats`: pictures made without a change of the desktop.
- `busy`: the share of the run that the helper spent making pictures, from the start of a compose to its records written.

With `--stats-ms MS`, the helper also writes its counters every MS. They are totals since the start, with the times in microseconds:

```
STAT t=3002892 out=48 screen=37 repeats=11 skipped=0 busy=110888
```

| Field | Meaning |
|---|---|
| `t` | Time since the start. |
| `out` | Pictures written. |
| `screen` | New desktop frames taken. |
| `repeats` | Pictures made without a change of the desktop. |
| `skipped` | Desktop frames that replaced an unsent one while there was no credit (`budget`). |
| `busy` | Time spent making pictures. With `busy / t` near 1, the helper cannot make more pictures than it does. A still desktop keeps it low, whatever `out` is. |

The sender asks for a line every second. The difference between two lines is one window (`native_sender.HelperLines`); the lines do not go to the session log.

## Colours

The helper converts the BGRA picture to NV12 itself, in a shader:
- **Matrix and range:** BT.709, limited range, and the stream's VUI says so (1 / 1 / 1). Goggles 3 convert with BT.709 whatever the stream's tag says (sessions 1 to 6 below).
- **Position of the colour samples:** H.264 puts colour sample (cx, cy) at x = 2cx + 0.5 and y = 2cy + 1 of the picture (on the left pixel, between the two rows; pixel n covers n to n+1). With `--chroma-shift X,Y` the sample is taken X px to the left and Y px above that point, with a 2 x 2 px footprint. A display that draws the colour X px left and Y px up then shows it in place.
- **The video processor** only scales and letterboxes (BGRA to BGRA). When the screen has the stream's size it is not used.
- **Without the shader:** the shader draws into views of the NV12 texture's two planes (R8 and R8G8). On an adapter that gives no such views, and with `--convert vp`, the video processor scales and writes NV12 itself, as it did before: BT.709 limited range, the colour sample is the mean of 2 x 2 px, and `--chroma-shift` is not applied (the helper says so). The start line then ends with `, colours by the video processor`.

**On the PC** (the stream decoded to its planes; a green bar with the luma of its grey background, so it is in the colour planes only; its true centre is x = 506.00, y = 806.00):

| Conversion | Centre of the bar in the Cb plane, x / y | Ramps of pure green, red and grey 185 to 255 |
|---|---|---|
| before: the video processor | 505.50 / 806.00 (half a pixel left: its colour sample is the mean of 2 x 2 px) | BT.709, exact to 1 of 255 |
| the shader, `0,0` | 505.99 / 806.00 | BT.709, exact to 1 of 255 |
| the shader, `3,0.5` | 509.01 / 806.49 | |
| the shader, `2.5,0.5`, Media Foundation encoder | 508.50 / 806.49 | |

Also tried on the PC: a 1600x1080 and a 1280x720 stream from the 1920x1080 screen (scaled, letterbox bars black), and the normal desktop with the mouse pointer moving (the pointer is drawn into the picture before the conversion).

**On real Goggles 3** (firmware 01.00.1400, stock receiver of 1.6.3, RTX 5060 Ti, screen 1920x1080 at 60 Hz). The owner looked into the goggles; there was no camera. Each test picture gives a one-glance answer and was first decoded on the PC to know what each answer means.

| Session | Stream | Test picture | Seen in the goggles |
|---|---|---|---|
| 1 | BT.709 pictures, tag BT.709 | green field (0,225,0) with a digit (0,255,0): a BT.601 display clips both to 255 | digit readable |
| 2 | BT.709 pictures, tag forced to BT.601 (test build) | the same | digit readable: the tag is not read |
| 3 | BT.601 pictures, tag BT.601 | the same | digit readable (as expected for either matrix) |
| 4 | BT.709 pictures | field (0,236,0), digit (0,255,0) | digit readable |
| 5 | BT.709 pictures written full range into the limited-range stream (test build) | the same: both overflow 255 | digit gone: the display clips, so 1, 2 and 4 exclude BT.601 |
| 6 | 1.6.3 unchanged, `ddagrab` + `h264_nvenc` (BT.601 pictures) | the same | digit readable |
| 7 | the video processor's conversion | white bar, under it a green bar (0,179,0) on grey (128,128,128), drawn K px to the right, K = -2 to 4 | straight at K = 3, at one place; up and down straight at K = 0 |
| 9 | the same | K = 2, 3, 4 at nine places from corner to corner | K = 3 at all nine; the lying bars "half a pixel up" |
| 10 | the shader, `2.5,0.5` | K = -1 to 1 in half pixels at five places; lying bars -0.5, 0, 0.5 | between K = -0.5 and 0 at all five; lying bars straight at 0 |
| 11 | the shader, `2.25,0.5` | thin lines and small text, their colour moved against their brightness by -0.75 to 0.75 px in quarter pixels | cleanest at -0.25 and 0 |
| own content | the shader, `2.25,0.5` | a game and the desktop, 58 pictures a second | "now it looks good" |

- Sessions 7 and 9 read 3 px with a conversion that was itself half a pixel left, so 2.5 px; session 10 took a quarter off. The value in use is 2.25 px and 0.5 px. It is one person's reading, good to about a quarter pixel.
- Before the shift, the owner saw a white stripe on the right edge of a green field on black (grey on a red one), thin coloured lines as double lines, and small coloured text hard to read, on every path including 1.6.3 unchanged. Session 8 (not in the table: the ffmpeg copy chain with BT.709 and the colour planes moved 3 px by `chromashift`) gave K = 0 straight and those marks "far less noticeable".
- A red digit (255,0,0) on (236,0,0) was readable in no session, also not with the matching matrix: red is not part of the evidence.
- Not known: other firmware, other goggles, and whether the shift comes from the goggles' display for every video or from how the receiver hands the pictures over.

### Strong red and blue

The same Goggles 3 show every red above about R 180 as the same red, in every chain ([#199](https://github.com/AndriiShramko/shramko-goggles-link/issues/199)): six red fields (G = B = 0) at R 40 to 230, each with a digit 25 brighter, and the digits in the fields from R 200 up were read in no session, while every stream still carried them (decoded on the PC). Grey and green do not do this. A colour boost of about 1.5 times on R - Y followed by a clip fits what was seen; that model is ours.

`--red-knee K,C` trades some red saturation for those steps: the shader presses Cr above K linearly into K to C. Brightness (Y), Cb and every Cr up to K stay as they are: grey, green, blue and weak red do not change, while strong red, orange and magenta lose some saturation. With `0.25,0.33`, pure red (255,0,0) goes out as about (187,20,0); with `0.15,0.29` (the numbers of `on` since the scale below), pure red (255,0,0) goes out as about (171,25,0), just under where the goggles cut it.

`--blue-knee K,C` does the same for Cb: blue, violet and magenta lose some saturation, everything with Cb up to K stays. With `0.15,0.29`, pure blue (0,0,255) as about (0,10,156).

Blind sessions on the goggles (2026-12-08, firmware 01.00.1400, the native helper with `--chroma-shift 2.25,0.5`, the owner reading digits without knowing the knee):

| Knee | Red fields R 40 to 230, digit +25: digits read | Fine fields R 150 to 200, digit +20: digits read |
|---|---|---|
| none | 4 of 6 (up to field R 160, digit 185) | 3 of 6 (up to field R 170, digit 190) |
| `0.25,0.33` | 6 of 6 | 6 of 6 |
| `0.15,0.33` | 6 of 6, the brightest faint | 6 of 6 |

Then in moving pictures and on a scale (2026-12-12, the same pair and firmware, blind, the owner not knowing which session had the knee):

- A film-like test, one colour per 8 s scene (a lit sphere moving in a circle, moving cloth folds, shaded from dark to full colour): without a knee the owner called red flat (orange slightly), with `0.25,0.33` not. Magenta, blue and a fire scene were flat both ways.
- A scale of ten touching patches per colour, 10 % to 100 % of the colour, four sessions in the order none, knee, knee, none, 40 s each. The answer is the patch from which a row looks the same. Before the sessions the helper's own stream of the chart was decoded both ways: every patch differs from its neighbour by at least 23 code values without a knee and 10 with it, so a merge is the goggles' display.

| Row | none | `0.25,0.33` | `0.25,0.33` | none |
|---|---|---|---|---|
| red (255,0,0) | 7 | about 9.5 | about 9.5 | 7 |
| magenta (255,0,153) | 7.5 | about 9.5 | about 9.5 | 7.5 |
| blue (0,51,255) | 7.5 | 8 | 8 | 7.5 |
| orange, green, yellow, cyan, skin, grey | all ten differ | all ten differ | all ten differ | all ten differ |

Blue and the other rows below red get the same stream values both ways, so their answers show how much the answers move (half a patch). What fits all readings: the display cuts Cr and Cb above about 0.31 (red patch 7 and blue patch 8 are the first above it), and leaves negative Cb and Cr alone (green, yellow and cyan keep their steps up to 255). Hence C 0.29, for red and blue. K 0.15 is just above skin (Cr 0.13), which stays as it is; from there the knee keeps 0.4 of each step, so on the scale every patch still differs from its neighbour by about 10 code values or more (9 to 10 in deep blue). With K 0.25 deep blue kept steps of 4 and red of 6.

Last, both knees at `0.15,0.29` against none, on twelve rows: `scale` of `tools/colour-tests` (red, orange, yellow, green, cyan, blue (0,51,255), deep blue (0,0,255), violet (128,0,255), magenta (255,0,255), pink (255,0,128), skin, grey). Four blind sessions in the order knees, none, none, knees, 2026-12-12. First on the PC (`tools/colour-tests/check_scale.py`, the helper's own stream): without the knees Cb or Cr passes 0.305 from patch 7 in red, deep blue, violet, magenta and pink and from patch 8 in blue; with them no patch passes it, and every patch differs from its neighbour by 10 code values or more. In the goggles:

| Row | knees | none | none | knees |
|---|---|---|---|---|
| red | all ten differ | 7.5 | 8 | all ten differ |
| blue | all ten differ | 7.5 | 7.5 | all ten differ |
| deep blue | all ten differ | 7 | 7 | all ten differ |
| violet | all ten differ | 8.5 | 8.5 | all ten differ |
| magenta | all ten differ | 8 | 8 | all ten differ |
| pink | all ten differ | 8 | 8 | all ten differ |
| orange, yellow, green, cyan, skin, grey | all ten differ | all ten differ | all ten differ | all ten differ |

The sessions of 2026-12-08 ran on an RTX 5060 Ti, those of 2026-12-12 on an RTX 2060 SUPER; red was cut at the same place on both, as expected of a cut in the goggles (the knees are in the helper's shader, the same arithmetic on any card).

The knees are off by default because they are one pair's reading on one firmware. Not measured: other goggles and firmware.

## Synthetic input: checking the encoder's output

`--synthetic` replaces the screen capture with generated pictures, so that a run can be repeated and checked picture by picture. Everything after the picture is the code a session runs: the same encoder set-up, the same access units, the same SGLF records. Only the end differs: a synthetic run drains the encoder.

```powershell
sgl-capture-win --synthetic --fps 60 --bitrate 40000000 --frames 1380 --warmup-slots 180 --trace run.jsonl > run.sglf
python windows-native\synth_check.py run.sglf run.jsonl --ffmpeg <path\ffmpeg.exe>
```

- **The pictures** are the `moving` workload of `macos-native/vtbench.swift`, written out again in the helper: the same seeded texture, pan, moving rectangle and slot marker (40 blocks of 32x32 luma at (0,16): `1010`, the slot as 32 bits, `0101`). They are made on the CPU as NV12 (BT.709, limited range) and copied to the encoder's input texture, so the video processor is not in the path.
- **The clock:** slot k is due at start + k / fps (a high-resolution timer, then a short spin). Its picture is ready before that time and is given to the encoder at it. A slot is missed when the next one is already due before it could be given to the encoder (the rule of `vtbench.swift`); a missed slot is counted and not encoded later. `--frames N` is the number of slots; without `--frames` or `--seconds` the run goes on until Ctrl+C, with the same memory use throughout.
- **The two times** of a picture, on the QueryPerformanceCounter clock in microseconds:

  | | submit | bitstream ready |
  |---|---|---|
  | NVENC (synchronous) | right before `nvEncEncodePicture` | `nvEncLockBitstream` returned |
  | Media Foundation (asynchronous MFT) | right before the `ProcessInput` call that was accepted | `ProcessOutput` returned the sample |

  A Media Foundation encoder may hand a picture out later than the next input. An output is paired with its input by the sample time, and only by an exact match: nothing is guessed.
- **The end of the run:** the helper tells the encoder that the input has ended and collects what it still holds.

  | | drain | confirmed when |
  |---|---|---|
  | NVENC (synchronous) | the end-of-stream notice (`NV_ENC_PIC_FLAG_EOS`); every access unit was already locked in its own encode call | the encoder takes the notice |
  | Media Foundation | `MFT_MESSAGE_COMMAND_DRAIN`, then every output | `METransformDrainComplete` (a synchronous MFT: `MF_E_TRANSFORM_NEED_MORE_INPUT`) |

  Nothing is decided about a picture before that. Only a confirmed drain, with every access unit paired, lets the trace say of an accepted picture that it never came out. A run also ends when more than 256 accepted pictures wait for their access unit, so a run of any length uses the same memory.
- **The records** are the usual SGLF records; a record's time is the picture's submit time. `validate.py --sglf` reads them as it reads a session's.
- **The trace** (`--trace FILE`, JSON lines, `sgl_synthetic_trace` 2):
  - the first line names the workload, the settings, `warmup_slots`, `scheduled_slots` (the planned number of slots; `null` for a run until Ctrl+C), the encoder, the adapter, the two endpoints and the drain;
  - one line per slot, with `slot`, `scheduled_us` and `accepted` (did the encoder's input call take the picture?), and then:
    - its access unit was written: `au_index`, `submit_us`, `ready_us`, `bytes`, `idr`, `nonref`, `during_drain`;
    - it was missed (never given to the encoder): `accepted` is false, and `missed`;
    - the encoder refused it: `accepted` is false, and `failed`;
    - it never came out, and the drain is confirmed: `encode_call_us` and `no_output`;
    - it is undecided (the drain is not confirmed, or an access unit has no slot): `encode_call_us` only;
  - the access unit lines are in the order the records were written. `au_index` counts them from 0 and is given after the whole record is written. `during_drain` is true for an access unit that came out in the drain. The lines of accepted pictures without an access unit come last;
  - an access unit that could not be paired with its input is written all the same. Its line has `"slot": null` and no submit time, and its record carries the ready time;
  - the last line is a summary: `scheduled` (the slots visited), `submitted` (accepted), `encoded`, `missed`, `failed`, `no_output`, `pending` (undecided), `unpaired`, `drain_complete`, `stop_reason` (`planned_end`, `interrupted`, `waiting_bound` or `write_error`), and the bytes of all access units and their SHA-256, in the order written. `scheduled` = `missed` + `failed` + `submitted`, and `submitted` = `encoded` + `no_output` + `pending`.

`synth_check.py` then checks the run:
1. every slot is in the trace once, every line is one of the kinds above, and the records match the access unit lines: number, order, length, flags, time, total length and SHA-256;
2. FFmpeg decodes the access units, and the marker of every decoded picture gives the slot of its line, in order. `[150, 150, 152]` for `[150, 151, 152]` fails although the counts agree;
3. the run is whole: the drain is confirmed, every access unit has its slot, no picture is undecided, and a run with `--frames` or `--seconds` reached its end;
4. it prints the counts, the submit -> bitstream-ready times and the real bit rate of the slots after the warm-up, as one line or with `--json` as a whole result. An access unit counts in the part of its slot, also when it came out in the drain; the times of the paced output and of the drain output are also given apart.

It exits with 1 and says the first difference when a check fails. Its marker reading is the one of `macos-native/bench-vt.py` (the same FFmpeg filter and threshold), so one shared check can replace it later.

The times are of the encoder only. A session adds the capture, the compositor and the video processor before the submit, and the sender after the ready; those are measured by latprobe (below).

## Records on stdout

All integers are little-endian.

| Record | Layout |
|---|---|
| `SGLF` | `u32 length`, `u8 flags`, `u64 capture time (us)`, then `length` bytes of one Annex-B access unit |
| `SGLV` | `u32 16`, `u8 0`, `u64 time (us)`, then `f32 yaw`, `f32 pitch`, `f32 px_per_deg_x`, `f32 px_per_deg_y` |

**SGLF** carries one Annex-B access unit:
- The unit starts with an AUD. Keyframes carry SPS and PPS; slices follow.
- `flags` bit 0: keyframe (IDR). Bit 1: non-reference picture (`nal_ref_idc` 0).
- The capture time is on the QueryPerformanceCounter clock. That is the clock of Python's `time.perf_counter()` on Windows, so the sender compares it with its own clock directly.
- For a repeat or a pan move, the capture time is the compose time. Times never go backwards.

**SGLV** is written in pan mode only, just before the SGLF record with the same time:
- It holds the head pose that picture was made for.
- Each px/deg carries its sign (`sy * PPD`, `sp * PPD`). The sender sends it to the goggles as EP_VIEW.

`eyepiece-pc/flvdemux.py` (`NativeDemuxer`) reads these records. `macos-native/validate.py --sglf` checks them independently:
- flag bit 1 against the slice's `nal_ref_idc` (a non-reference picture without bit 1 fails only with
  `--win-helper`, since `macos-native/sgl-capture` never sets the bit);
- SGLV size and time;
- POC type 2 order (see the note below);
- FFmpeg decode.

## Commands on stdin (`--control`)

One command per line:

| Command | Effect |
|---|---|
| `idr` | The next picture is an IDR. |
| `bitrate BPS` | Reconfigures the encoder without a reset. |
| `fps N` | Reconfigures the encoder without a reset. |
| `budget N` | Encode only while fewer than N pictures have been written in total. Captures without credit are skipped; an encoded picture is never dropped here. |
| `budget off` | Remove the limit. |
| `pose YAW PITCH` | Head pose in degrees, pan mode. |
| `recenter` | The next pose becomes the centre. |
| `quit` | Exit. Closing stdin does the same. |

The sender works out the budget from the goggles' EP_CREDIT with `native_sender.CreditFlow`: `max(written, done + window - (sent - consumed))`. No timing moves either way; only counts do.

## Note: POC type 2 and non-reference pictures

NVENC, and the NVIDIA Media Foundation encoder, write `pic_order_cnt_type = 2`. With that type, the picture order comes from `frame_num`. Two non-reference pictures in a row would then get the same order count, which H.264 7.4.2.1.1 forbids. NVENC has no setting for the type, so the helper reads it from the first SPS. With type 2, it uses at most `--ref-every 2`: one non-reference picture between references. It logs that. `validate.py` rejects a stream that breaks the rule.

## Measured (this PC only)

These numbers come from one PC:
- RTX 5060 Ti, driver 621.47, Windows 11;
- 3840x2160 desktop at 59 Hz to 1920x1080, 40 Mbit/s, 100 fps cap;
- for the rows after the G9 row: a mostly static desktop, 12–15 desktop updates a second (G9 changes its marker strip on every refresh).

No goggles were connected. The goggles' side was a test stand-in.

| What | Result |
|---|---|
| G9 latprobe segment A, marker present -> send, p50 / p95, two 20 s runs each, alternating | `--capture native`: 17.8 / 41.2 and 18.8 / 41.6 ms. Default ffmpeg pipeline on the same PC (ddagrab copy path, h264_nvenc): 61.5 / 87.0 and 62.4 / 92.3 ms |
| Compose + convert + encode (NVENC) | 2.4–2.8 ms a picture on average |
| Desktop present -> record on stdout, no repeats | 3.4 ms average, 16.4 ms max |
| Pan: `pose` command -> SGLV record out, poses at 250 Hz, 100 fps cap | p50 5.4 ms, p95 8.1 ms. Includes the wait for the next 10 ms slot. |
| Media Foundation path (NVIDIA MFT, async) | 2.6 ms compose + encode, 4.2 ms capture -> out average |
| `validate.py --sglf` with FFmpeg decode | passed: NVENC with `--ref-every` 1 and 2, MF; the build without `-Headers` (MF only) too |
| `--synthetic`, 60 fps, 40 Mbit/s asked, 180 warm-up + 1200 measured slots, `synth_check.py`: NVENC | two runs: 1200 of 1200 slots encoded in both, the drain confirmed, every decoded picture is its slot. Submit -> bitstream ready p50 4.3 and 4.4, p95 8.0 and 9.1, p99 10.4 and 11.6 ms. 19.2 Mbit/s real. The PC was in use; in other runs one long encode (20 to 85 ms) cost up to 4 slots, which the trace shows as missed. |
| The same with the Media Foundation encoder (NVIDIA MFT) | two runs: 1196 and 1200 of 1200 slots encoded (in the first run four encodes of 25 to 40 ms cost one slot each, shown as missed), the drain confirmed by `METransformDrainComplete`, every decoded picture is its slot. Submit -> bitstream ready p50 4.9 and 4.3, p95 10.5 and 7.9, p99 15.6 and 10.0 ms. 14.2 Mbit/s real. |
| Sender with `--capture native` against the test stand-in for the goggles | NEEDKEY -> IDR in the same 10 ms; with `--pacing 3`, at most 3 pictures in flight |
| Step policy, 14 s session against the stand-in, mostly still desktop, target 100 fps and 30 Mbit/s | 12–14 pictures a second sent, helper busy 9 %: no step. The same session before the `busy` rule (15–17 a second): 100 -> 50 fps after two windows |

The G9 command is `python -X utf8 tools/latprobe/latprobe.py --target fake --seconds 20 --capture native` (leave out `--capture native` for the ffmpeg pipeline). The PC monitor ran at 59 Hz, and the marker strip changed every 16.7 ms. On this screen both paths saw the counter go backwards between consecutive pictures now and then (ffmpeg 72–138 times per run, native 65–75). No capture path can cause that, so the strip is not reliable picture by picture here. The repeat and skip counts of these runs are therefore not compared: the native runs had about 550 repeats, with the counter mostly advancing two counts per new picture. Only A is compared, measured the same way for both paths.

Not measured: AMD and Intel Media Foundation encoders, hybrid laptops (the desktop on another adapter than the encoder), HDR desktops, moving full-screen content at 100 fps, and anything on real goggles.

## Limits

- **Rotated monitors:** the picture is sent as the adapter scans it out, i.e. sideways. The helper logs this.
- **Cursor:** colour and monochrome cursors are drawn exactly. XOR ("invert") pixels are approximated as black.
- **Desktop size change:** the helper exits with code 3. Like any capture that stops by itself, the sender starts it again after a second.
- **Lost duplication:** after a mode change, UAC or a full-screen switch, the helper duplicates the desktop again and sends an IDR.
- **Secure desktop:** while the secure desktop (UAC, Ctrl+Alt+Del) is up, no pictures come. If it stays up for more than 5 s, the helper exits and the sender starts it again.
- **Display off:** while the display is off or asleep, Windows presents nothing. Desktop Duplication then gives no new frame, and the helper only repeats the last picture: 10 a second, with `screen 0` in its STAT and RESULT lines. The sender keeps the display awake while it streams (`KeepAwake`), but that call does not switch on a display that is already off (tested on the PC of the section above: `SetThreadExecutionState` with `ES_DISPLAY_REQUIRED`, 3 s after `SC_MONITORPOWER` switched the display off, changed nothing in 8 s). After 10 s without a new desktop frame the sender says so in the log (`native capture: no new desktop frame for 10 s ...`), once for each quiet stretch and at most once in 10 minutes: it cannot tell a still screen from a display that is off.
- **One output per process.**

## License

AGPL-3.0-or-later, like the rest of the repository. `nvEncodeAPI.h` (MIT, NVIDIA Corporation) from nv-codec-headers `n12.1.14.0` is compiled in only in a build with `-Headers`.
