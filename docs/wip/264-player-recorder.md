# Issue #264 — native macOS player and recorder: engineering report

Branch history: `mac-app` at `48cb6a2` (2026-12-10) was the base of the r1 candidate;
r2 fixed the recorder, r3 fixed the player's presentation path. This report is the r5
revision (final publication corrections): it documents the current implementation and keeps
the r1 failure investigation as clearly labelled historical evidence. Candidate package:
`mac-app/player-recorder/` (new files only; no change to the app, the backend or
`GogglesLinkCore`). Signed-off commits: see `git log` for `candidate/264-r5-publication-corrections`
(r5) and its ancestors `candidate/264-r4-publication-corrections` (r4),
`candidate/264-r3-presentation` (r3), `candidate/264-recorder-fix` (r2)
and `candidate/264-player-recorder` (r1).

## Attribution (r5, corrected — F-4)

Attribution for this line of work, as recorded in the evidence packages and the commit
trailers:

- **r4 (publication corrections, commit `3238e8d`)**: implemented by **MiMo V2.6 Pro**
  (provider `opencode-go`, model `mimo-v2.6-pro`) in an OpenCode coding-agent session.
  **Historical trailer discrepancy, recorded explicitly:** that commit's trailer reads
  `Co-developed-with: Claude (OpenCode coding agent, model mimo-v2.6-pro / MiMo-V2.6-Pro,
  provider opencode-go)` — it names "Claude" although the model identity of the run was
  MiMo V2.6 Pro. The trailer is preserved exactly as committed; no commit is rewritten,
  and this note is the correction of record for the contribution documentation.
- **r5 (final publication corrections, this revision)**: implemented by **MiMo V2.6 Flash**
  (provider `opencode-go`, model `mimo-v2.6-flash`) in an OpenCode coding-agent session.
- The identities behind the r1/r2-era commits are not claimed here: commit evidence for
  `6f0510d` and `c39378f` carries only `Signed-off-by: jonkers71`, so their model is
  **not recorded in commit evidence** (the owner may qualify this with recovered session
  metadata). The r3-era commit's recorded identity is unchanged from the r3 receipt
  (DeepSeek V4 Pro). Independent acceptance reviews were separate agent sessions
  (the r4 acceptance: Claude Code, Sonnet 5.5).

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
  counters are public and pinned by tests. r4: a decode call whose VideoToolbox output
  callback does not return within the bounded wait is counted (`callbackTimeouts`) and
  recovered the same way, instead of being silently read as a clean empty call.
- **Bounded in two places and not a third, stated exactly.** The parser's *unparsed* bytes are capped
  (`maxPendingBytes`, overflow dropped and counted); its *parsed* lead-in (SPS/PPS/SEI
  waiting for the next picture) is capped since r4 (`maxLeadInBytes`, oldest dropped and
  counted) except that the newest unit is always kept, so one unit above the cap is
  retained, uncounted, and is itself limited by `maxPendingBytes`; the one open picture holds one picture's slices — bounded by the stream's
  slice count, which is a residual assumption about the goggles' stream, not a parser
  bound. The player drops when the display layer is not ready (no fixed cap; the layer's
  own readiness signal is the cap); the recorder caps pending picture bytes and drops the
  *incoming* picture beyond it (pictures already queued are kept, so the newest picture
  is the one lost). All drops are counted, none are silent.
- **Timestamps.** The stream clock is assigned by picture order at the offered frame rate
  (30 by default): PTS = order/fps, duration 1/fps; decode order equals presentation order
  (no B-frames in the goggles' stream and in the test file), so DTS = PTS — the MP4 muxer
  requires it. A dropped picture leaves a hole in the timeline rather than shifting the
  rest. The player rewrites display PTS onto the host clock for live scheduling.
- **Start codes own their leading zeros.** With `00 00 00 01`, the byte run before the
  prefix is consumed as framing (counted as zero padding), which also drops the spec's
  cabac_zero_words — the same normalisation ffmpeg's mov muxer applies.
- **Output-file safety (r4, corrected in r5).** A recording refuses an existing
  destination unless `Options.allowOverwrite` (CLI `--overwrite`) is given, and it never
  deletes a file it did not itself create. r5 (F-3): the recording is staged in an owned
  sibling temporary file and the destination is replaced only after a successful
  finalisation that wrote at least one picture — an explicitly authorised overwrite can
  therefore no longer destroy an existing file when the recording fails or records
  zero pictures, and a zero-picture recording exits non-zero (`noPicturesRecorded`)
  instead of reporting success. r5 (F-5): a dangling symlink at the destination is
  refused like any existing entry (never written through); with `--overwrite` a symlink
  at the destination is replaced *as a link* and its target is never written to or
  deleted, and a directory is never deleted.
- **Acceptance-script publication (r6, C4).** `scripts/acceptance_run.sh` no longer checks
  and then moves. Without `ALLOW_OVERWRITE=1` it publishes with `link(2)` (create-only,
  atomic: refused for a file, a live or dangling symlink or a directory that exists or
  appeared during the run, which is left untouched); with it, `rename(2)` (atomic, replaces
  a symlink as a link without following it, refuses a directory). A symlink that appears
  mid-run is therefore refused, which the r5 script did not do. Not covered: a filesystem
  without hard links refuses the create-only path (no non-atomic fallback).
- **Filesystem compatibility (r7).** Create-only publication needs hard links; `--overwrite`
  uses `rename(2)`, which does not. Qualified means run on a real volume here (APFS, macOS
  27, 13 Dec 2026), simulated means a fault was injected.

  | Filesystem | Create-only (`link`) | Overwrite (`rename`) | Status |
  |---|---|---|---|
  | APFS (internal and an external APFS volume) | works; every existing-entry type refused | works | supported, tested |
  | Staging and destination on different filesystems | refused (`crossDevice`), both intact | same | tested (R7-14, second APFS volume) |
  | A filesystem without hard links (FAT, exFAT expected) | refuses loudly (`unsupported`), no fallback, recording kept | expected to work | create-only unsupported; refusal simulated only (`link(2)` made to fail), not on a real volume |
  | HFS+ | expected to work | expected to work | unqualified, not tested |
  | SMB, NFS, other network filesystems, nullfs | unknown | unknown | unqualified |

  A read-only capability query (`getattrlist`) reported hard links and exclusive rename on
  every APFS volume here, and hard links but no exclusive rename on nullfs, which is why
  `link(2)` rather than `renameatx_np(RENAME_EXCL)` is the create-only primitive.
- **Recorder publication (r7).** `gl-player record`'s own publication is now atomic too,
  through `DestinationPublisher` (`Sources/GogglesLinkPlayback/DestinationPublisher.swift`):
  `link(2)` create-only, `rename(2)` under an authorised overwrite — the same primitive
  pair as the acceptance script, so the two refuse and replace identically. There is no
  check-then-act window: the destination is never absent, a symlink is replaced as a link,
  a directory is refused, and a filesystem that cannot hard-link refuses with no non-atomic
  fallback. The staged file is fsynced before publication and the destination directory
  after it, as best-effort crash durability: `fsync`, not `F_FULLFSYNC`, so there is no
  power-loss guarantee. Atomic visibility of the destination is the guarantee; durability
  is not. A failed directory flush or staging removal after the destination holds the
  recording is reported as a warning, never as a failed publication. The publisher
  assumes an application-owned staging path (a hidden sibling of the destination) that
  nobody else replaces while it runs; it protects the destination name, not the staging
  path or its parent directories. When publication of a *finished*
  recording fails, the recording is kept under a visible sibling name
  (`<stem>.unpublished-<id>.<ext>`), the error reports the exact path, and cleanup of that
  file is the caller's — `acceptance_run.sh` keeps its recording and everything the
  recorder stages or retains for it inside a private directory that the script creates
  next to the destination (`.acceptance-run.XXXXXX`, made with `mktemp -d`), and its exit
  trap removes that one directory and nothing else; no pattern is matched against the
  user's directory, so look-alike files and a directory left by an interrupted earlier run
  are never touched. A run killed with SIGKILL leaves its own directory behind. Regression checks R7-01…R7-28 cover the publisher and the recorder's path,
  including synchronised concurrent publishers (create-only, overwrite, symlink and
  directory races), controlled fault injections (cross-device EXDEV, read-only
  directory) and the lifecycle of the race watchers. The 29 new checks come from 28 check ids: R7-09 reports two.
- **Failure exits (r4).** `gl-player` exits non-zero on an unreadable input, an invalid
  argument (frame rate non-finite, zero, negative or unparseable; non-positive
  `--max-seconds`), a recording that cannot be started or finalised **or that wrote no
  pictures**, and a playback run that decodes nothing although the stream held key
  pictures. Recoverable picture loss — waiting for a key picture, resynchronisation after
  a decode error or a callback timeout, backpressure drops, display-layer refusals —
  stays non-fatal and is counted.
- **ue(v) decoding (r5, F-1).** The Exp-Golomb reader computes
  `(2^zeros - 1) + readBits(zeros)` exactly as H.264 defines it. The predecessor started
  at `(2^zeros - 1)` and shifted *that base* `zeros` times, misreading every value ≥ 1
  (latent: only parameter-set dictionary keys and `first_mb_in_slice ≠ 0` were affected;
  the latest SPS/PPS feeding decoder and recorder were not). A table-driven regression
  (0–39, larger values, malformed and truncated inputs) pins the correction and
  demonstrates the predecessor defect in-test (39/40 mismatches).

## Verification (r5, executed on this machine)

Toolchain: Apple Swift 5.10 (Command Line Tools, `swiftlang-5.10.0.13`), macOS (arm64);
ffmpeg/ffprobe 9.1 (Homebrew) for fixture generation and decode validation — **this is not
the pinned FFmpeg 6.0 Shramko baseline**; this candidate does not touch the eyepiece-pc
regression suite, and the assignment forbids private workspace access, so the Homebrew
tool was used and is named here. Exact logs are in the r5 evidence package.

```bash
cd mac-app/player-recorder
swift run gl-player selftest                       # 87/87 checks pass (58 predecessor + 29 new in r7)
scripts/acceptance_negative_controls.sh            # 27 controls behave as required (24 earlier + 3 r7 ownership controls)
scripts/acceptance_run.sh work/fixtures/test-1080p30-10s.h264 out.mp4 samples.csv
                                                   # 120/120 pictures in the r5 short run, decode exit 0
```

The selftest makes its own real H.264 in-process (VideoToolbox encoder, 320x180, keyframe
every 30, no AUDs — the same shape as the goggles' stream) so it needs no fixtures. The
10 r5 checks cover: ue(v) table 0–39, larger values, malformed/truncated refusal and
parameter-set ids ≥ 1 (F-1, including an in-test demonstration that the regression
detects the predecessor's 39/40 defect); the C8 temp-file cleanup itself (F-2);
zero-picture authorised overwrite failure with the existing file preserved (F-3);
dangling-symlink refusal, never-written-through overwrite, and live-link replacement
with the target untouched (F-5). Resource lifecycle: repeated selftest runs under
isolated owned TMPDIRs leave zero files, failure executions leave zero files, and the
historical `gl-player-*` temp files in the real TMPDIR are untouched (identical list
before and after).

### Playback evidence, with the terms kept apart

- **Decoded / enqueued** (machine counters, headless): the 1080p30 fixture parses, 300/300
  pictures hardware-decode and 300/300 are enqueued to the display layer, zero backpressure
  drops (r3 presentation-fix candidate; re-observed in the r4 short runs). *Enqueued* means
  handed to `AVSampleBufferDisplayLayer`; it is not proof a picture reached a screen.
- **Physically displayed** (owner physical test, r3): the owner observed the moving coloured
  test pattern in a windowed run for approximately ten seconds. That is the only physical
  display observation, it was made on the r3 candidate, and no r4 physical or graphical run
  was performed (the assignment forbids launching graphical windows).
- The independent headless 300-frame result (300 decoded, 300 enqueued, zero backpressure
  drops, zero layer failures) and the owner's windowed observation are different kinds of
  evidence and are not interchangeable.

### Recording evidence, with attribution

- **Independent (r3 acceptance):** a 300-frame recording and a combined playback/recording
  verification passed, including read-back.
- **Implementer's earlier long run (historical):** a ten-minute recording at real-time
  pacing — 18,000/18,000 pictures, 600 s duration, full ffmpeg decode exit 0 — was
  performed by the implementer during r2-era work. It is historical evidence for the
  candidate it was run on, not a fresh r4 measurement. The r4 production changes (see
  below) do not touch sample construction, timestamps or the writer pipeline; the only
  recorder change is the output-destination contract. The long-duration evidence therefore
  remains applicable to the recorder's core behaviour, and no new ten-minute run is
  strictly necessary; one short r4 run (300/300 pictures, 10 s, decode exit 0) re-checked
  the recorder end to end after the corrections.
- The recorder defect of r1 and its root cause are preserved below as historical record.

## Historical record (r1 investigation, superseded — kept verbatim as evidence)

> Everything in this section describes the **r1 candidate** and is **no longer current**.
> The recorder has worked since r2 (the fix: every sample carries an explicit size entry;
> decode timestamps and sync sample attachments set; the muxer's -12780 failure is gone).
> The r1 counters ("24/27 checks", "recorder not working") are preserved here because the
> failure investigation is engineering evidence, not because the defect is open.

### The r1 defect: AVAssetWriter refused the hand-built samples

Symptom: passthrough appends succeed for a handful of samples, then the writer fails with
AVFoundation -11800 over OSStatus -12780; on a failed writer `finishWriting` never calls
back (the recorder's finish timeout catches this and cancels).

Isolation, all reproducible via `GL_CONTROL=1 swift run gl-player selftest` (r1-era):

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

The r2 root cause, found after this investigation: `CMSampleBufferCreateReady` was called
without a sample-size entry, so `CMSampleBufferGetSampleSizeArray` answered
`kCMSampleBufferError_RequiredParameterMissing` (-12735) and the MP4 muxer failed when it
built the sample-size table. The `experiment` matrix (`gl-player experiment`) pins it:
size entry alone fixes the write. This is the mechanism the r1 "remaining suspects" text
was reaching for; the fallback ideas (AVAssetReader ingestion, ffmpeg `-c copy`) were not
needed.

### r1 verification summary (superseded)

At r1 the suite was 24/27 with the recorder checks failing on the one root cause above;
visual playback was not verified in the unattended session (the r3 candidate later fixed
the presentation path — frames were decoded and enqueued but never presented while the
main thread slept — and the owner then physically observed the pattern in a window).
The r1 acceptance matrix and remaining-work list were superseded by r2/r3/r4; the current
acceptance matrix follows.

## Acceptance matrix (issue #264), current

| Requirement | State | Evidence |
|---|---|---|
| Take the stream from a file or a pipe | done | `play <file>` / `play -` (stdin); chunk-shape agnosticism pinned by A9 |
| Show it live, decoded by the Mac's own hardware | decode done and tested; physically displayed: owner's ~10 s windowed observation on r3 | B-suite; 1080p30 runs; D-suite; owner physical test (r3) |
| Record to MP4/MOV without re-encoding | done since r2 | C-suite green; byte-identity C4; 300/300 and the implementer's 18,000/18,000 historical run |
| Survive a mid-stream start | done | A4, B4 (15 pictures dropped, then 30 decoded) |
| Survive a missing piece | done | A6, B5 (corrupt picture + discontinuity: resynchronised, 61 frames decoded), D3 |
| SPS/PPS handling and decoder configuration | done | A1 (ids), B1, E1 (r4 round-trip), R5-F1 (ue(v) table and ids ≥ 1) |
| Correct timestamps, finalisation, error handling | done | C3–C7; r4: finalisation failure exits non-zero; r5: a zero-picture recording exits non-zero (F-3) |
| Bounded buffering, resource cleanup | done | A8, E14 (r4 lead-in bound), C8 + its r5 cleanup check (F-2), player readiness cap (D5/D6), decoder invalidate on stop (B6), recorder cancel-on-timeout, r4/r5 acceptance-script trap and owned-partial cleanup (F-5) |
| The test file plays | headless decode: yes; physically: owner's r3 observation | 1080p30 fixture runs |
| Ten minutes record | done (historical, implementer's run) | 18,000/18,000, 600 s, decode exit 0 |
| CPU usage report | historical for the ten-minute run only; r4 short-run numbers in the evidence package | `scripts/acceptance_run.sh` sampling |
| Existing-output protection (r4 addition, r5 corrected) | done | E8/E9, R5-F3/R5-F5, negative controls C4/C5 + the r5 controls (zero-picture overwrite, dangling symlink) |
| Main Swift 6 app integration | not done, not verified | `mac-app/app` untouched; future work below |

## Remaining work, in order

1. Wire `Player.swift`'s display layer into the app's view and a record button to
   `Recorder.swift` in the main Swift 6 application (`mac-app/app`) — **not done, not
   verified**; the sources avoid anything that should not survive the language-mode
   change, but the move must be compiled under the app's Swift 6 toolchain (this machine
   has only Swift 5.10 CLT).
2. The USB transport (#262) then replaces the file/pipe source. **No goggles or live USB
   input has been tested at any point in this line of work**; the stream assumptions below
   are untested against real hardware.
3. If the owner wants fresh long-duration numbers on the r4 tree, rerun
   `scripts/acceptance_run.sh` at `-t 600`; the current assessment is that the r4 changes
   do not materially weaken the existing ten-minute evidence (see "Recording evidence").

## Residual assumptions about the expected goggles stream

- 1080p H.264, about 30 pictures a second, no B-frames (decode order = presentation order;
  the MP4 mux's DTS = PTS choice depends on it).
- One picture's slices are few (the encoder allows up to 17 for 1080p): the one open
  access unit's size is bounded by that, not by a parser limit.
- Stream ends on complete NAL units: a final run of ≥2 bytes is emitted as the last unit
  even when truncated mid-payload (undetectable in Annex-B); callers must withhold such a
  tail themselves if unacceptable. A 1-byte tail is withheld and counted.
- Parameter sets recur in the stream (x264 writes them before key pictures; the goggles'
  encoder does similarly), so a mid-stream join finds them before the next IDR.
- Everything above is synthetic-input evidence: no real goggles, no live USB.
