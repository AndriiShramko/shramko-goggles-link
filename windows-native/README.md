# sgl-capture-win: native Windows capture helper

`sgl-capture-win.exe` captures one monitor and encodes it to H.264 in a single process. It is the Windows counterpart of `macos-native/sgl-capture` and writes the same records. The sender runs it as a pipeline when you pass `--capture native`. Without the helper, or without that option, the sender uses its ffmpeg pipelines as before.

```
DXGI Desktop Duplication (event driven, newest desktop wins, LastPresentTime = capture time)
  -> cursor drawn on a copy; in pan mode a crop window with margin (and optional shear)
  -> D3D11 video processor: scale + letterbox, BGRA -> NV12, BT.709 limited range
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
- an IDR when the queue breaks, when the goggles send EP_NEEDKEY, when the receiver says it dropped pictures (its `dropped` counter rises, or its log says "waiting for next keyframe") and when it confirms no shown picture for 0.3 s while pictures go out; at most one request a second, so the pipeline isn't restarted;
- a picture budget derived from EP_CREDIT;
- the head pose in pan mode.

The sender starts the helper with `--keyint 0 --key-ms 60000`: no key picture every second, one on request (above) and one a minute. With the latency plan (a one-picture VBV) it also passes `--key-bytes`: 450000 at 50 fps, 225000 at 100 fps. A picture that is late goes out all the same when nothing newer is queued, and "late" counts with the screen's refresh rate when that is below the stream's rate.

The helper exits when its stdin closes, so it never outlives the sender.

### The picture rate, the log and automatic tuning

The helper makes a picture when the desktop changes, at most `--fps` a second. On a still desktop it repeats the last picture every 100 ms. So the send rate of a native session follows the screen: about 10 a second on a still desktop, and the screen's rate of change (under the cap) otherwise. The ffmpeg pipelines grab on a fixed clock, so their rate does not depend on the screen. The two rates do not measure the same thing.

The session log has the helper's own lines:
- **Its start line,** once for each helper start (an autotune step starts a new helper): `sgl-capture-win: capture output 0 of <adapter>, 3840x2160 -> 1920x1080, nvenc, 100 fps cap, 30.0 Mbit/s, keyint 0, ref every 1, screen 60 Hz` (`screen 0 Hz` = the refresh rate is not known or `--no-screen-rate`).
- **Its RESULT line** when it stops (below). The sender tells the helper to quit and waits up to 1 s for the line before it kills the process. `screen` near 0 with `repeats` near 10 means that the desktop it captured did not change.
- **Its last counters,** if it stopped without a RESULT line: `sgl-capture-win: no RESULT line; last counters, ...`.

Automatic tuning reads a send rate under 95 % of the target as load, and steps down after two such windows (`autotune.StepPolicy`). For a native session the rate alone says nothing, so there a window is low only when both are true:
- the send rate is under 95 % of the target;
- the helper was busy: it spent 85 % or more of the window making pictures (`busy` in its STAT lines, below). Then it cannot make more pictures than it does, so the PC is the limit.

A still desktop is not load, and it does not block a step back up. Without a reading (no STAT line in the window) a window is not low. The heat rule and the rule for pictures over 1 MiB are unchanged. A slow link is not in this signal: its pictures count as `late-dropped`, as before.

## Run it by hand

```powershell
sgl-capture-win --fps 100 --bitrate 40000000 --adapter 0 --output 0 --keyint 100 --seconds 5 > out.sglf
python macos-native\validate.py out.sglf 400 --sglf --ffmpeg <path\ffmpeg.exe>
```

| Option | Meaning |
|---|---|
| `--fps N` | Picture rate cap, on a fixed time grid (a late wake-up does not delay the pictures after it). A picture is made only when the desktop changed, a repeat is due, the pan pose moved or an IDR is wanted. |
| `--bitrate BPS` | Average bit rate (capped VBR). |
| `--vbv-frames N` | VBV size in average frames, 1–30 (default 2). Bounds the largest picture, and so the time it takes on the link. |
| `--adapter N --output N` | DXGI adapter and output, numbered as ffmpeg's ddagrab counts them. |
| `--width W --height H` | Encoded size (default 1920x1080). The desktop is scaled and letterboxed into it. |
| `--keyint N` | An IDR every N pictures (0 = only on request). |
| `--key-ms MS` | An IDR when MS have passed since the last one (0 = never by time, the default). With `--keyint 0` the stream has IDRs on request and this one by time; the sender uses 60000. |
| `--key-bytes N` | NVENC with `--vbv-frames 1`: a key picture may take up to about N bytes, 0–1048576 (0 = as any picture, the default). Without it NVENC's ultra-low-latency tuning gives a key picture the bytes of one ordinary picture, and on a still screen each key picture looks coarser than the pictures before it. The other pictures keep the one-frame VBV. It is a ratio the rate control aims at, not a hard limit: about 300 KB was seen with 225000. Not used by the Media Foundation encoder. |
| `--no-screen-rate` | Switches off what the helper does when the screen's refresh rate is below `--fps`: the rate control counts with the screen's rate (a picture gets the bytes of the rate the screen can give), and at most one picture goes out per refresh of the screen: a change that comes sooner than 0.9 refresh periods after the last picture goes out with the next change, or one period after the last picture. Windows reports more changes than the screen shows (pointer moves, overlay planes: 69–79 a second on a 60 Hz screen with a game and a video), at uneven times. Not in pan mode. |
| `--ref-every N` | One reference picture in N, 1–16. The others are non-reference pictures that the goggles may drop without breaking the stream. NVENC only; see the note on POC type 2 below. |
| `--repeat-ms MS` / `--no-repeat` | Re-send the last picture after MS without a change (default 100). |
| `--encoder auto\|nvenc\|mf` | `auto` tries NVENC first (in a build with `-Headers`), then a Media Foundation hardware encoder on the same adapter. |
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
- flag bit 1 against the slice's `nal_ref_idc`;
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
- **Display off:** while the display is off or asleep, Windows presents nothing. Desktop Duplication then gives no new frame, and the helper only repeats the last picture: 10 a second, with `screen 0` in its STAT and RESULT lines. The sender keeps the display awake while it streams (`KeepAwake`), but that call does not switch on a display that is already off (tested on the PC of the section above: `SetThreadExecutionState` with `ES_DISPLAY_REQUIRED`, 3 s after `SC_MONITORPOWER` switched the display off, changed nothing in 8 s).
- **One output per process.**

## License

AGPL-3.0-or-later, like the rest of the repository. `nvEncodeAPI.h` (MIT, NVIDIA Corporation) from nv-codec-headers `n12.1.14.0` is compiled in only in a build with `-Headers`.
