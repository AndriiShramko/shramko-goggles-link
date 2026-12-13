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
| Incremental Annex-B parsing and access-unit assembly | done, regression-tested (no AUDs required, multi-slice pictures, mid-stream join, holes, garbage). Buffering, exactly: unparsed bytes are capped (`maxPendingBytes`) and the lead-in is capped (`maxLeadInBytes`) except that its newest unit is always kept, so one oversized unit is retained; the picture being assembled is not capped, which is a residual assumption about the goggles' stream. r4: the truncation contract is documented exactly (see `docs/wip/264-player-recorder.md`). r5: the ue(v) (Exp-Golomb) reader is corrected and table-tested — the predecessor misread every value ≥ 1 (F-1, latent) |
| SPS/PPS capture, decoder configuration | done. r4: the format description's parameter-set pointers now live in one owned buffer spanning the CoreMedia call (R4-PTR). r5: parameter-set ids ≥ 1 now decode into the correct dictionary keys (F-1) |
| VideoToolbox decode | done, hardware decoder established (`VTIsHardwareDecodeSupported` true + a require-hardware session created; software fallback implemented and reported). r4: a missing or late decode callback is counted as a timeout and resynchronised, never read as success (R4-CALLBACK) |
| Mid-GOP join and corrupt-picture recovery | done, regression-tested |
| Player (AVSampleBufferDisplayLayer) | implemented and regression-tested headlessly; **the owner has physically seen the moving test pattern in a window for about ten seconds** (owner physical test, r3 presentation fix). What the counters call "enqueued" is enqueue to the display layer — not proof of a picture reaching a screen |
| Recorder (AVAssetWriter passthrough, no re-encoding) | **working since r2** (the sample-construction defect is fixed and pinned: every sample carries a size entry, decode timestamps and sync attachments are set). r4: an existing destination file is refused unless `--overwrite` is given. r5: the recording is staged in an owned sibling temporary file and the destination is replaced only after a successful finalisation that wrote pictures — an authorised overwrite cannot destroy an existing file when the recording fails or records nothing, a zero-picture recording exits non-zero, a dangling destination symlink is never written through, and a symlink's target is never touched. r7: destination publication is atomic (`DestinationPublisher`: `link(2)` create-only, `rename(2)` under `--overwrite`, best-effort fsync around it, not a power-loss guarantee); a failed publication keeps the finished recording under a visible `*.unpublished-*` name and reports the path |
| Regression suite | **87/87 checks pass (r7)**; r5 passed 58/58, the r4 candidate 48/48 and r3 33/33 (see `docs/wip/264-player-recorder.md` for what changed) |
| Ten-minute recording acceptance | **done (historical, implementer's run): 18,000/18,000 pictures, 600 s, full ffmpeg decode exit 0**; an independent 300-frame recording and a combined playback/recording run also passed acceptance. r4 re-verified 300/300 pictures at 1080p30 in short runs (see the evidence package) |
| Main Swift 6 application integration | **not done, not verified**: `mac-app/app` is untouched; moving these files behind the app's Swift 6 build remains future work |

## Run it

```bash
cd mac-app/player-recorder
swift run gl-player selftest                                  # the whole regression suite
ffmpeg -f lavfi -i testsrc2=size=1920x1080:rate=30 -t 10 \
       -c:v libx264 -bf 0 -g 30 -pix_fmt yuv420p test.h264   # the maintainer's fixture (shortened)
swift run gl-player play test.h264                            # headless decode of the 1080p30 stream
swift run gl-player play test.h264 --record out.mp4          # play and record at the same time
cat stream.h264 | swift run gl-player play -                  # a pipe instead of a file
scripts/acceptance_run.sh test.h264 out.mp4 samples.csv       # recording acceptance + external validation
scripts/acceptance_negative_controls.sh                       # failure paths must fail
```

An existing output file is never replaced unless `--overwrite` is given (and
`acceptance_run.sh` needs `ALLOW_OVERWRITE=1`); a dangling symlink at the destination
counts as existing too and is never written through. `acceptance_run.sh` publishes with
one atomic call (create-only `link(2)`, or `rename(2)` under `ALLOW_OVERWRITE=1`), so an
entry that appears at the destination during the run is refused or replaced as an entry,
never written through; it stages in a private directory it creates beside the
destination and removes only that directory on exit, never files matched by name;
`gl-player record`'s own publication is atomic in the same way
(r7: `DestinationPublisher`, the same `link(2)`/`rename(2)` pair, with the staged file
fsynced before publication). A failed input read, a recording
that cannot be started or finalised, a recording that wrote no pictures, an invalid
frame rate, or a playback run that decodes nothing although the stream held key
pictures all exit non-zero; recoverable picture loss (waiting for a key picture,
resynchronisation, backpressure drops) is counted and does not fail the run. When
publication of a finished recording fails, the recording is kept as a visible sibling
file (`<stem>.unpublished-<id>.<ext>`), the error names it, and it is yours to keep or
delete — the recorder never removes a retained file itself.

Filesystems: create-only publication needs hard links. APFS is supported and was tested
(including a second APFS volume for the cross-device refusal). On a filesystem without
hard links (FAT and exFAT are expected to be such) the recorder refuses, keeps the finished
recording and exits non-zero; that refusal was only simulated, and HFS+, SMB, NFS and other
network filesystems are unqualified. `--overwrite` uses `rename(2)` and does not need hard
links. Details: `docs/wip/264-player-recorder.md`.

The player can also open a real window (`--window`) when a screen is available; in an
unattended session keep it headless and treat "enqueued" counters as decode-path
evidence only. Toolchain: Swift 5.10 Command Line Tools were used (no Xcode on the
development machine); the main app package needs Swift 6, so this is a separate small
package by necessity — moving the files into `mac-app/app` later is mechanical
(see the report).

## Layout

- `Sources/GogglesLinkPlayback/AnnexBParser.swift` — the receive direction of the byte
  stream (the send direction is `GogglesLinkCore/AnnexB.swift`): incremental, chunk-shape
  agnostic, bounded unparsed bytes and bounded lead-in retention.
- `Sources/GogglesLinkPlayback/Decoder.swift` — VideoToolbox wrapper with key-picture sync,
  resynchronisation and a race-free, timeout-accounted decode output path.
- `Sources/GogglesLinkPlayback/Player.swift` — the live player, in its own file as the
  maintainer asked. Attaches its `AVSampleBufferDisplayLayer` to a view in the app.
- `Sources/GogglesLinkPlayback/Recorder.swift` — the recorder, in its own file. AVAssetWriter
  passthrough (no output settings = no re-encoding), bounded pending buffer, clean
  finalisation and error surfaces. Refuses to replace an existing file unless told to.
- `Sources/GogglesLinkPlayback/DestinationPublisher.swift` — the publication step (r7):
  one atomic system call (`link(2)` create-only, `rename(2)` under authorised overwrite)
  with best-effort fsync around it (no power-loss guarantee), and a failure surface that says exactly what stood in the way.
  It assumes an application-owned staging path nobody else replaces while it runs; it
  protects the destination name, not the staging path or its parent directories.
  The acceptance script publishes with the same primitives.
- `Sources/GogglesLinkPlayback/SampleBuilder.swift` — the AVCC/format-description/sample
  plumbing shared by decoder and recorder.
- `Sources/gl-player/main.swift` — the CLI: `play`, `record`, pipe input, real-time pacing,
  failure exit statuses.
- `Sources/gl-player/SelfTest.swift` — the regression suite (`selftest`), VideoToolbox-made
  fixtures, no network, no goggles, no ffmpeg needed.

No changes were made to the existing app, backend or GogglesLinkCore.
