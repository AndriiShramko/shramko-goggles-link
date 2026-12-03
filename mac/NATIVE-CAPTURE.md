# Native ScreenCaptureKit sender

## Scope

`--capture sck` connects the existing `macos-native/sgl-capture` helper to the
sender. It is offered only on macOS and paired only with `h264_videotoolbox`.
It remains opt-in; existing automatic capture selection is unchanged.
`SHRAMKO_SCK` overrides the path to the locally built helper.

Each complete SGLF record goes directly through `NativeDemuxer` to the existing
encoder reader queue, without waiting for the next Annex-B delimiter. The upstream
FreshQueue, PileUpGuard, filler stripping, keyframe callback, health/idle handling
and capture-stall cleanup remain in place. The FFmpeg path preserves 1.3.1's
`x264_threads`, Linux region and pan arguments. Window selection and native zoom are separate follow-up
work; this path currently requires zoom 1.

Before a connection, the native probe captures six records and uses FFmpeg
`trace_headers` and `framehash` to parse and decode the stream independently.
It checks complete records, AUDs, keyframe parameter sets, one reference frame,
I/P slices and exactly six decoded 1920x1080 frames. Recorded Mac samples from
both FFmpeg and the helper use five-bit frame numbers; the probe accepts four
or five bits. This is not evidence of compatibility with every firmware.

## Build and product-path use

Requirements: macOS 13+, Xcode Command Line Tools or Xcode, Python, FFmpeg, and
the normal Mac launcher's documented dependencies and receiver setup. Build
the helper from this checkout:

```sh
bash macos-native/build.sh
```

Use the normal Mac launcher so deployment, keep-alive and recovery remain on
the product path. These are the commands planned for live validation:

```sh
python mac/goggles_link_mac.py --capture sck --encoder h264_videotoolbox \
  --fps 50 --mbit 20 --display 0

python mac/goggles_link_mac.py --capture sck --encoder h264_videotoolbox \
  --fps 100 --mbit 20 --display 0
```

Run one session at a time. Stop with Ctrl+C and verify the stock goggles view
before starting the next session. Screen Recording permission must belong to the
application hosting the process, for example Terminal. These commands have not
yet been live-tested on this rebased branch. No alternative receiver launcher,
deployment script or uninstall change is included in this contribution.

## Prior observations

Earlier live work used an M4 Max MacBook Pro, macOS 26.7.3, Goggles 3 firmware
01.00.1500 / Android build 35808, and the pre-1.3.0 checkout `d62aec0`.

- AVFoundation fullscreen motion jumped severely at 100 fps and at 60 fps.
- The user confirmed a generated moving pattern at 60 fps was smooth.
- Receiver callback intervals during desktop motion reached approximately
  90 ms p95 and 150 ms maximum in some windows; pattern intervals were mostly
  10–20 ms. These are not end-to-end latency measurements.
- A recorded native sample independently decoded all 120 frames at 1920x1080.
- Native live frames reached the receiver with improved timing and lower sampled
  capture CPU, but final fullscreen usability was not confirmed.

Receiver “shown” acknowledgements indicate display submissions, not proven
scan-out or smoothness. Prior 60 fps results do not validate this branch's
50/100 fps behavior. No new headset runs were performed locally for this revision.

## Freeze investigation: limits and evidence

Current main (`ae539e7`, including the Linux port) is merged while preserving the
original SCK commit. The helper itself is unchanged. Two external testers report
different outcomes on `cbd700e` / Goggles 3 firmware 01.00.1600:

- [deanpayne-rgb](https://github.com/AndriiShramko/shramko-goggles-link/pull/64#issuecomment-7375020291)
  reports a repeatable freeze after approximately 20 seconds, rising decoder drops,
  and 12–36 Mbit/s on a nearly still desktop; the FFmpeg control held for 75 seconds.
- [shkurdado-a](https://github.com/AndriiShramko/shramko-goggles-link/pull/64#issuecomment-7376038218)
  reports no freeze during 70 seconds of animated content at 18–33 Mbit/s, and
  2–3 Mbit/s on a still desktop. Their earlier report includes Stop and display checks.

These are contributor reports, not local reproductions. Similar aggregate bitrate
does not establish similar frame-size peaks or decode workload. Lowering the target
is a useful controlled comparison; success alone would not isolate the root cause.
The freeze remains unexplained and SCK remains opt-in.

### What the helper actually limits

`macos-native/sgl-capture.swift` requests `AverageBitRate = --mbit * 1,000,000`,
`ExpectedFrameRate`, a keyframe interval, real-time encoding and no frame reordering.
The sender defaults to 40 Mbit/s; its six-frame validation probe separately uses
20 Mbit/s. That short probe is not a sustained rate-control or freeze test.

- Apple's [rate-control documentation](https://developer.apple.com/library/archive/qa/qa1958/_index.html)
  defines `AverageBitRate` as a soft target that may be overshot or undershot. It
  specifies neither a maximum individual frame size nor a minimum still-screen rate.
- The helper does not set `DataRateLimits` (a byte budget over a time window), a
  per-frame byte cap, or `MaxH264SliceBytes` (which would limit slices, not whole frames).
  Most `VTSessionSetProperty` return values, including the bitrate setting, are
  discarded. The code therefore does not verify that the target was accepted.
- Low-latency rate control is off by default and is not enabled by this sender.
  The helper repeats the last picture after at least two nominal frame intervals
  without an encode; it uses frame-index/fps PTS by default. Neither that repeat
  policy nor `ExpectedFrameRate` guarantees fixed output cadence. Any connection to
  the differing low-motion results still needs measurement.
- `NativeDemuxer` rejects records larger than **8 MiB**. This is a parsing limit,
  not encoder rate control. EP allows **4 MiB of payload including 12 bytes of video
  metadata**, so the largest legal Annex-B AU is **4,194,292 bytes**. The sender now
  rejects larger payloads before a socket write and stops through the normal cleanup
  path. It never truncates or partially sends an oversized AU. There is no evidence
  yet that either reported freeze involved a frame this large.

### Per-frame sender log

Add `--log-frames` to the normal launcher command. Logging is off by default and
adds synchronous log I/O when enabled; compare both backends with the same setting.
For a future controlled run, for example:

```sh
python -u mac/goggles_link_mac.py --capture sck --encoder h264_videotoolbox \
  --fps 100 --mbit 40 --display 0 --log-frames > sck-100-40.log 2>&1
```

Repeat with the same content, duration and display at `--mbit 8`, then with
`--capture avfoundation`. Stop each session normally and verify stock view before
the next. Record the exact commit, helper SHA-256, OS, firmware and complete command.
These commands have not been run locally for this revision.

Each `video_tx` line records `state`, host `mono_us`, sender `pts_us`, `kind`, `key`,
`au_bytes`, `payload_bytes` and `wire_bytes`. AU bytes are the exact picture selected for sending; capture AUs have passed filler
removal, while health/idle AUs are prebuilt. Payload adds 12 bytes; wire size adds
another 8-byte EP header.
The shared send path logs capture, health and idle pictures. Queue-discarded frames
are not logged because they are not selected for sending.

`state=attempt` is flushed by the CLI before `sendall`, so a blocked or failed write
still has a size line. It does **not** prove delivery, decoding or display. The PTS
is the sender's timestamp, not the helper's capture time; `mono_us` is the host's
send-attempt clock. `state=rejected` means an oversized frame was not written.
Use the existing sent/shown/dropped/decode summaries and goggles messages alongside
these lines. No screen image or video bytes are included in the frame log.

## Pending local live validation

| Test through normal Mac launcher | Evidence to record | Status |
| --- | --- | --- |
| SCK fullscreen, 50 fps | Exact commit/helper hash, duration, sent/shown counts, visible motion | Pending |
| Stop after 50 fps | Stop output and visual return to stock DJI view | Pending |
| SCK fullscreen, 100 fps | Same content/duration, sent/shown counts, visible motion | Pending |
| Stop after 100 fps | Stop output and visual return to stock DJI view | Pending |
| Two displays, each valid index | Physical screen shown by `sck` versus `avfoundation` | Pending |

The helper indexes `SCShareableContent.displays`; FFmpeg uses AVFoundation's
`Capture screen N` names. There is no mapping between the backends in this
change, so equal indices are not yet claimed to select the same physical screen.
Record the helper's display ID and visibly identify both screens when testing.
