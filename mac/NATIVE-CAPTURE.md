# Native ScreenCaptureKit sender

## Scope

`--capture sck` connects the existing `macos-native/sgl-capture` helper to the
sender. It is offered only on macOS and paired only with `h264_videotoolbox`.
It remains opt-in; existing automatic capture selection is unchanged.
`SHRAMKO_SCK` overrides the path to the locally built helper.

Each complete SGLF record goes directly through `NativeDemuxer` to the existing
encoder reader queue, without waiting for the next Annex-B delimiter. The 1.3.1
FreshQueue, PileUpGuard, filler stripping, keyframe callback, health/idle handling
and capture-stall cleanup remain in place. The FFmpeg path preserves 1.3.1's
`x264_threads` argument. Window selection and native zoom are separate follow-up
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
scan-out or smoothness. Prior 60 fps results do not validate this 1.3.1 branch's
50/100 fps behavior. No new headset runs were performed for this revision.

## Pending live validation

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
