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
- an IDR when the queue breaks or the goggles send EP_NEEDKEY, so the pipeline isn't restarted;
- a picture budget derived from EP_CREDIT;
- the head pose in pan mode.

The helper exits when its stdin closes, so it never outlives the sender.

## Run it by hand

```powershell
sgl-capture-win --fps 100 --bitrate 40000000 --adapter 0 --output 0 --keyint 100 --seconds 5 > out.sglf
python macos-native\validate.py out.sglf 400 --sglf --ffmpeg <path\ffmpeg.exe>
```

| Option | Meaning |
|---|---|
| `--fps N` | Picture rate cap. A picture is made only when the desktop changed, a repeat is due, the pan pose moved or an IDR is wanted. |
| `--bitrate BPS` | Average bit rate (capped VBR). |
| `--vbv-frames N` | VBV size in average frames, 1–30 (default 2). Bounds the largest picture, and so the time it takes on the link. |
| `--adapter N --output N` | DXGI adapter and output, numbered as ffmpeg's ddagrab counts them. |
| `--width W --height H` | Encoded size (default 1920x1080). The desktop is scaled and letterboxed into it. |
| `--keyint N` | An IDR every N pictures (0 = only on request). |
| `--ref-every N` | One reference picture in N, 1–16. The others are non-reference pictures that the goggles may drop without breaking the stream. NVENC only; see the note on POC type 2 below. |
| `--repeat-ms MS` / `--no-repeat` | Re-send the last picture after MS without a change (default 100). |
| `--encoder auto\|nvenc\|mf` | `auto` tries NVENC first (in a build with `-Headers`), then a Media Foundation hardware encoder on the same adapter. |
| `--frames N` / `--seconds S` | Stop after N pictures or S seconds. |
| `--probe` | Encode 10 pictures, write nothing to stdout, exit 0 when it worked. |
| `--control` | Commands on stdin (below). |
| `--pan PPD` | Pan mode: crop a window that follows the head pose, at PPD desktop pixels per degree. |
| `--margin WxH` | Pan mode: encode a picture larger than the panel, so the goggles can steer the window themselves (bridge `-X`, EP_VIEW). |
| `--pan-invert-yaw` / `--pan-invert-pitch` | Pan mode: flip the direction of an axis. |
| `--pan-shear-ms MS` | Pan mode: pre-shear the picture horizontally for a rolling scan-out of MS milliseconds while the head turns. |
| `--check-options` | Check the options and exit. |
| `--label TEXT` | Prefix of the RESULT line. |
| `--synthetic` | No screen capture: generated pictures on a fixed clock (see below). 1920x1080 only; not with `--control`, `--pan` or `--margin`. |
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
RESULT out 95.1 fps | screen 11.9 fps | repeats 83.2 fps | compose+encode 2.52 ms | capture->out 3.44 ms (max 16.39) | 24 KB/frame | skipped for credit 0 | encoder nvenc
```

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
| `--synthetic`, 60 fps, 40 Mbit/s asked, 180 warm-up + 1200 measured slots, `synth_check.py`: NVENC | two runs: 1200 of 1200 slots encoded in both, the drain confirmed, every decoded picture is its slot. Submit -> bitstream ready p50 4.3 and 4.4, p95 8.0 and 9.1, p99 10.4 and 11.6 ms. 19.2 Mbit/s real. The PC was in use; in other runs one long encode (20 to 85 ms) cost up to 4 slots, which the trace shows as missed. |
| The same with the Media Foundation encoder (NVIDIA MFT) | two runs: 1196 and 1200 of 1200 slots encoded (in the first run four encodes of 25 to 40 ms cost one slot each, shown as missed), the drain confirmed by `METransformDrainComplete`, every decoded picture is its slot. Submit -> bitstream ready p50 4.9 and 4.3, p95 10.5 and 7.9, p99 15.6 and 10.0 ms. 14.2 Mbit/s real. |
| Sender with `--capture native` against the test stand-in for the goggles | NEEDKEY -> IDR in the same 10 ms; with `--pacing 3`, at most 3 pictures in flight |

The G9 command is `python -X utf8 tools/latprobe/latprobe.py --target fake --seconds 20 --capture native` (leave out `--capture native` for the ffmpeg pipeline). The PC monitor ran at 59 Hz, and the marker strip changed every 16.7 ms. On this screen both paths saw the counter go backwards between consecutive pictures now and then (ffmpeg 72–138 times per run, native 65–75). No capture path can cause that, so the strip is not reliable picture by picture here. The repeat and skip counts of these runs are therefore not compared: the native runs had about 550 repeats, with the counter mostly advancing two counts per new picture. Only A is compared, measured the same way for both paths.

Not measured: AMD and Intel Media Foundation encoders, hybrid laptops (the desktop on another adapter than the encoder), HDR desktops, moving full-screen content at 100 fps, and anything on real goggles.

## Limits

- **Rotated monitors:** the picture is sent as the adapter scans it out, i.e. sideways. The helper logs this.
- **Cursor:** colour and monochrome cursors are drawn exactly. XOR ("invert") pixels are approximated as black.
- **Desktop size change:** the helper exits with code 3. Like any capture that stops by itself, the sender starts it again after a second.
- **Lost duplication:** after a mode change, UAC or a full-screen switch, the helper duplicates the desktop again and sends an IDR.
- **Secure desktop:** while the secure desktop (UAC, Ctrl+Alt+Del) is up, no pictures come. If it stays up for more than 5 s, the helper exits and the sender starts it again.
- **One output per process.**

## License

AGPL-3.0-or-later, like the rest of the repository. `nvEncodeAPI.h` (MIT, NVIDIA Corporation) from nv-codec-headers `n12.1.14.0` is compiled in only in a build with `-Headers`.
