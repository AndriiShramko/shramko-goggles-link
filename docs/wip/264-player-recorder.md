# Issue #264 — native macOS player and recorder: engineering report

Branch: `mac-app`, checkout at `48cb6a2` (2026-12-10, "mac-app: CI proves the helper ends
when the window is gone, and that a second copy is refused"). Candidate package:
`mac-app/player-recorder/` (new files only; no change to the app, the backend or
`GogglesLinkCore`). Signed-off commit: see `git log` for `candidate/264-player-recorder`.

## What was asked

Issue #264: the goggles send plain Annex-B H.264 (1080p, ~30 fps); take it from a file or a
pipe, show it live decoded by the Mac's own hardware, record it to MP4/MOV without
re-encoding, and survive a mid-stream start and a missing piece now and then. The test file:

```
ffmpeg -f lavfi -i testsrc2=size=1920x1080:rate=30 -t 60 -c:v libx264 -bf 0 -g 30 -pix_fmt yuv420p test.h264
```

The maintainer asked to reuse `GogglesLinkCore/AnnexB.swift` "where appropriate", to keep
the player in its own files, and to start from `mac-app`.

## Architecture

```
bytes (file or pipe, any chunking)
  │  AnnexBParser.swift  — incremental; start codes; AU assembly without AUDs;
  │                        SPS/PPS capture by id; garbage/padding accounting; bounded
  ├─► AccessUnit stream
  │       ├─► Decoder.swift → VTDecompressionSession → CMSampleBuffer (decoded)
  │       │        └─► Player.swift → AVSampleBufferDisplayLayer (live clock, bounded queue)
  │       └─► Recorder.swift → AVAssetWriterInput (passthrough: no output settings)
  │                └─► MP4/MOV — samples as they arrived, never decoded, never re-encoded
  └─► SampleBuilder.swift — AVCC conversion, CMFormatDescription from SPS/PPS,
                            CMSampleBuffer construction shared by both paths
```

Player and recorder are separate files (`Player.swift`, `Recorder.swift`) with no dependency
between them; both consume the same parser output, so a recording and a live view of the
same stream is one pipeline. `gl-player` is the CLI composition of the two and doubles as
the reproducible test driver.

### Reuse of the existing AnnexB implementation

`GogglesLinkCore/AnnexB.swift` is the *send* direction (Apple's AVCC encoder output →
Annex-B bytes for the goggles). The receive direction needed here is the inverse problem
(split an arbitrary byte stream at start codes, assemble pictures without AUDs), so nothing
could be imported as-is. What was reused: the conventions — the 4-byte start code constant,
the "AUD before each picture" knowledge (accepted but never required here), and the
repository's strict encoder constraints (no B-frames, 4-bit frame_num) which shaped the
sample timing decisions. The file header says so. Linking was also impossible on this
machine: `mac-app/app` declares `swift-tools-version 6.0`, and only Swift 5.10 Command Line
Tools are installed (no Xcode; installation is out of bounds for this task), so the
candidate lives in its own small package with the same platform (macOS 14+).

### Design decisions worth reviewing

- **Access-unit boundaries without AUDs.** The maintainer's ffmpeg command emits no access
  unit delimiters. A new picture is detected at its first slice: `first_mb_in_slice == 0`
  (a ue code parsed from the slice header, emulation prevention removed first). Later
  slices of the same picture join the open access unit, so multi-slice frames (the goggles'
  own encoder allows them) stay whole.
- **Recovery model, identical in decoder and recorder:** nothing is decoded or recorded
  before the first key picture (a mid-GOP join drops pictures and says how many); after a
  decode error the session is invalidated and the next IDR restarts it. The recovery
  counters are public and pinned by tests.
- **Bounded everywhere.** The parser's unparsed bytes are capped (`maxPendingBytes`,
  overflow dropped and counted); the player drops when the display layer is not ready or
  its queue is full; the recorder caps pending picture bytes and drops the *incoming*
  picture (freshest wins) beyond it. All drops are counted, none are silent.
- **Timestamps.** The stream clock is assigned by picture order at the offered frame rate
  (30 by default): PTS = order/fps, duration 1/fps; decode order equals presentation order
  (no B-frames in the goggles' stream and in the test file), so DTS = PTS — the MP4 muxer
  requires it. A dropped picture leaves a hole in the timeline rather than shifting the
  rest. The player rewrites display PTS onto the host clock for live scheduling.
- **Start codes own their leading zeros.** With `00 00 00 01`, the byte run before the
  prefix is consumed as framing (counted as zero padding), which also drops the spec's
  cabac_zero_words — the same normalisation ffmpeg's mov muxer applies.

## Verification

All commands run on the isolated checkout, on the machine described in HANDOVER.md.
Toolchain: Swift 5.10 (CLT), macOS 27.0.1. ffmpeg/ffprobe 9.1 (Homebrew) for the fixture;
**this is not the pinned FFmpeg 6.0 Shramko baseline** — the assignment forbids private
workspace access, and this candidate does not touch the eyepiece-pc regression suite, so
the Homebrew tool was used and is named here.

```bash
cd mac-app/player-recorder
swift run gl-player selftest                     # 24/27 checks pass (see below)
ffmpeg -y -f lavfi -i testsrc2=size=1920x1080:rate=30 -t 10 \
       -c:v libx264 -bf 0 -g 30 -pix_fmt yuv420p work/fixtures/test-1080p30.h264
swift run gl-player play work/fixtures/test-1080p30.h264
```

The selftest makes its own real H.264 in-process (VideoToolbox encoder, 320x180, keyframe
every 30, no AUDs — the same shape as the goggles' stream) so it needs no fixtures; the
1080p30 fixture is the maintainer's command at `-t 10` for the run above. Logs:
`work/selftest.log`, `work/play-1080p30.log` (both `work/` is git-ignored).

### What the suite pins (executed, not claimed)

- **Parser (11 checks, all pass):** split without AUDs; parameter sets kept by id;
  multi-slice pictures; AUD-delimited streams; mid-GOP join; missing chunk; leading
  garbage and zero padding skipped and counted; truncated tail withheld; garbage flood
  bounded (1 MiB dropped, no growth); byte-at-a-time feeding equals blob feeding.
- **Decoder (6 checks, all pass):** 90/90 pictures from the VT fixture; whole-stream decode
  90 frames; **hardware decode established** (see below); mid-GOP join drops exactly the
  15 pre-IDR pictures then decodes 30; a corrupt picture plus a forced discontinuity
  resynchronise and decode 61 frames; stop refuses more work.
- **Player (4 checks, all pass):** headless run decodes the full stream through the display
  path (90 frames, layer enqueue bounded at 8, the rest counted as backpressure drops);
  headless limits stated honestly; a lost picture does not end playback; clean stop.
- **Recorder (5 of 8 fail):** garbage input records nothing and leaves no half file (pass);
  finishing twice errors and post-finish work is counted (pass); the overflow bound drops
  within its cap (pass); full-file recording, read-back, timestamps, byte-identity and the
  ten-minute path **fail on one root cause** (below).
- **1080p30 fixture run:** 300 pictures from 121 chunks, 300 frames decoded, hardware yes,
  10.0 s wall at real-time pacing (the counters above, in `work/play-1080p30.log`).

### Hardware acceleration evidence

Not assumed from the API being VideoToolbox: `VTIsHardwareDecodeSupported(kCMVideoCodecType_H264)`
reports true on this Mac (printed by the suite), and the decode session is created with
`kVTVideoDecoderSpecification_RequireHardwareAcceleratedVideoDecoder = true` — creation
succeeds, so the frames in every B-check were decoded by the hardware decoder. The suite
also implements and reports the software fallback path for machines without one; it was
not exercised here.

### Visual playback — explicitly not verified

The session is unattended/headless. "The test file plays" is therefore claimed only as:
the exact 1080p30 test stream parses, hardware-decodes frame-for-frame, and its frames are
scheduled on the display layer with bounded queues. No window was shown to a person and no
screen was recorded. The `--window` path exists for the interactive follow-up.

## The open defect: AVAssetWriter refuses the hand-built samples

Symptom: passthrough appends succeed for a handful of samples, then the writer fails with
AVFoundation -11800 over OSStatus -12780; on a failed writer `finishWriting` never calls
back (the recorder's finish timeout catches this and cancels).

Isolation, all reproducible via `GL_CONTROL=1 swift run gl-player selftest`:

- **Control A:** the VideoToolbox encoder's *own* CMSampleBuffers appended through the same
  `AVAssetWriterInput(mediaType: .video, outputSettings: nil, sourceFormatHint:)` —
  **90/90 appended, writer status .completed**. The environment, the writer setup, the
  queue discipline and the finalisation logic are all sound.
- **Control B:** this pipeline's rebuilt samples carrying *the encoder's own format
  description* — still fails at ~8 appends. So the format description is not the culprit.
- Without the source format hint the writer accepts no data at all (passthrough requires it).
- Tried and ruled out: decode timestamps (invalid vs PTS), `kCMSampleAttachmentKey_NotSync`
  on non-keyframes, single-queue writer discipline, contiguous block-buffer copies,
  malloc-owned block buffers (`kCFAllocatorMalloc`; `kCFAllocatorDefault` was found to be
  NULL and was a leak — fixed).

Remaining suspects for the next session: the CMSampleBuffer construction
(`CMSampleBufferCreateReady` sample-size entries vs the encoder's buffer-backed layout), and
the block-buffer provenance. One known-good comparison to chase: feed AVAssetReader-produced
samples (copy from an existing MP4) through this writer, then diff every sample attribute
against the rebuilt ones — `CMGetAttachment`/`CMSampleBufferGetAudioBufferList`-style
walkthrough of both. A fallback implementation path also exists if the muxer keeps
refusing hand-made samples on this OS build: write the samples into an elementary stream
exactly as received and let `AVAssetWriter` ingest them via a reader, or shell out to
ffmpeg `-c copy` (still no re-encoding), keeping the AVAssetWriter path for the app once the
sample layout is pinned down.

## Acceptance matrix (issue #264)

| Requirement | State | Evidence |
|---|---|---|
| Take the stream from a file or a pipe | done | `play <file>` / `play -` (stdin); chunk-shape agnosticism pinned by A9 |
| Show it live, decoded by the Mac's own hardware | decode done and tested; visual presentation not verified | B-suite; 1080p30 run; D-suite; no window shown, stated plainly |
| Record to MP4/MOV without re-encoding | blocked by the open defect; all surrounding machinery written and tested | C-suite failures; controls A/B; `work/play-1080p30.log` shows the pipeline surviving the writer failure |
| Survive a mid-stream start | done | A4, B4 (15 pictures dropped, then 30 decoded) |
| Survive a missing piece | done | A6, B5 (corrupt picture + discontinuity: resynchronised, 61 frames decoded), D3 |
| SPS/PPS handling and decoder configuration | done | A1 (ids), B1; reused-format-description path in both decoder and recorder |
| Correct timestamps, finalisation, error handling | implemented; finalisation verified only for the empty/garbage paths | C6, C7; timing checks C3–C5 blocked by the open defect |
| Bounded buffering, resource cleanup | done | A8, C8, player queue bound (8, drops counted), decoder invalidate on stop (B6), recorder cancel-on-timeout |
| The test file plays | headless decode: yes; visually: not claimed | 1080p30 fixture run |
| Ten minutes record | not attempted | recorder open; disk also constrained (21 GB free) |
| CPU usage report | not reported | no successful ten-minute recording ran; a CPU number without the run would be invented |

## Remaining work, in order

1. Pin the AVAssetWriter sample-layout difference (the diff plan above); turn C1–C5 green.
2. Re-run the suite, then the ten-minute acceptance at real-time pacing with CPU sampling
   (`ps -o %cpu=` around the process), which the assignment asks to attempt.
3. Move the four library files into `mac-app/app` (Swift 6 package) behind the same public
   API; the sources avoid anything that should not survive the language mode unchanged, but
   the move must still be compiled there (Xcode toolchain) — this machine cannot.
4. Wire `Player.swift`'s display layer into the app's view and a record button to
   `Recorder.swift`; the USB transport (#262) then replaces the file/pipe source.
