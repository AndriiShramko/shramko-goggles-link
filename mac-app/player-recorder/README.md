# Goggles Link for Mac — player and recorder (issue #264)

A native macOS player and recorder for the goggles' H.264 picture, built against the
maintainer's synthetic Annex-B test stream — no goggles, no USB, no ADB. AGPL-3.0-or-later,
built on Shramko Goggles Link.

Issue #264: "Take that from a file or a pipe, then: show it live, decoded by the Mac's own
hardware (VideoToolbox); record it to MP4 or MOV without re-encoding; survive a start in the
middle of the stream and a missing piece now and then."

## Status, honestly

| Part | State |
|---|---|
| Incremental Annex-B parsing and access-unit assembly | done, regression-tested (no AUDs required, multi-slice pictures, mid-stream join, holes, garbage, truncated tail, bounded buffer) |
| SPS/PPS capture, decoder configuration | done |
| VideoToolbox decode | done, hardware decoder established (`VTIsHardwareDecodeSupported` true + a require-hardware session created; software fallback implemented and reported, not reached on this M1) |
| Mid-GOP join and corrupt-picture recovery | done, regression-tested |
| Player (AVSampleBufferDisplayLayer, bounded queue) | implemented and headless-tested: the 1080p30 test file decodes end to end. **Visual playback was not verified** (headless session, no screen recording) |
| Recorder (AVAssetWriter passthrough, no re-encoding) | **not working yet**: the writer accepts the encoder's own samples in a control experiment but refuses this pipeline's hand-built samples late in the write with OSStatus -12780. Isolated, documented, tests pin the failure. See `docs/wip/264-player-recorder.md` |
| Ten-minute recording acceptance | not attempted (recorder open) |

## Run it

```bash
cd mac-app/player-recorder
swift run gl-player selftest                                  # the whole regression suite
ffmpeg -f lavfi -i testsrc2=size=1920x1080:rate=30 -t 10 \
       -c:v libx264 -bf 0 -g 30 -pix_fmt yuv420p test.h264   # the maintainer's fixture (shortened)
swift run gl-player play test.h264                            # headless decode of the 1080p30 stream
swift run gl-player play test.h264 --record out.mp4          # play and record (recorder open, see status)
cat stream.h264 | swift run gl-player play -                  # a pipe instead of a file
```

The player can also open a real window (`--window`) when a screen is available; in an
unattended session keep it headless and treat "displayed" counters as decode-path evidence
only. Toolchain: Swift 5.10 Command Line Tools were used (no Xcode on the development
machine); the main app package needs Swift 6, so this is a separate small package by
necessity — moving the files into `mac-app/app` later is mechanical (see the report).

## Layout

- `Sources/GogglesLinkPlayback/AnnexBParser.swift` — the receive direction of the byte
  stream (the send direction is `GogglesLinkCore/AnnexB.swift`): incremental, chunk-shape
  agnostic, bounded.
- `Sources/GogglesLinkPlayback/Decoder.swift` — VideoToolbox wrapper with key-picture sync
  and resynchronisation.
- `Sources/GogglesLinkPlayback/Player.swift` — the live player, in its own file as the
  maintainer asked. Attaches its `AVSampleBufferDisplayLayer` to a view in the app.
- `Sources/GogglesLinkPlayback/Recorder.swift` — the recorder, in its own file. AVAssetWriter
  passthrough (no output settings = no re-encoding), bounded pending buffer, clean
  finalisation and error surfaces.
- `Sources/GogglesLinkPlayback/SampleBuilder.swift` — the AVCC/format-description/sample
  plumbing shared by decoder and recorder.
- `Sources/gl-player/main.swift` — the CLI: `play`, `record`, pipe input, real-time pacing.
- `Sources/gl-player/SelfTest.swift` — the regression suite (`selftest`), VideoToolbox-made
  fixtures, no network, no goggles, no ffmpeg needed.

No changes were made to the existing app, backend or GogglesLinkCore.
