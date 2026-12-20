# GogglesLinkPlayback

The receive library for issue #264 was adapted from PR #327. A caller
supplies arbitrary Annex-B H.264 chunks, an explicit rational rate and an
optional exact duration limit; the library returns supported **compressed
CoreMedia samples in stream order** plus precise input, selection and
discontinuity outcomes.

The receive library handles parsing, sample ownership and the explicit clock.
The package also provides:

- `GogglesLinkPlayer` and the `gl-player` executable — VideoToolbox playback with
  a bounded display queue and explicit run gates. See
  [Playback recovery](PLAYBACK-RECOVERY.md).
- `GogglesLinkRecorder` and the `gl-record` executable — AVFoundation MP4/MOV
  recording without re-encoding, structurally verified and atomically published.
  See [Native H.264 recording](RECORDER.md).
- `GogglesLinkReceive` and the `gl-receive` executable — the integrated receive
  pipeline that supervises one transport source (a file, a pipe or the USB/RNDIS
  bridge `mac-app/backend/gl_usb_bridge.py`) and fans the stream to playback and
  recording independently and simultaneously. It derives the picture rate from
  the stream's SPS/VUI timing (failing honestly when timing is absent), keeps
  transport health separate from media acquisition, and reports an explicit
  terminal reason on stop, duration or failure. The native app (`mac-app/app`)
  runs this pipeline in-process.

## Termination and recording accounting (integrated pipeline)

The pipeline keeps the termination cases distinct: **graceful Stop** (finalise
and publish), **duration expiry** (the bridge or the CLI timer ends the run
cleanly), **Cancel** (destructive: nothing is published), **unexpected
disconnect / transport failure** (a latched material failure; only the validated
contiguous prefix is published), **recording failure** (its own outcome and exit
code) and **application shutdown** (the app asks for a graceful Stop and waits,
bounded, for it).

A graceful Stop of the transport source asks the bridge to stop producing
(stdin close + SIGINT) and keeps reading its stdout to EOF, so every picture
that arrived before the Stop is recorded instead of being dropped at the
transport boundary. The wait is bounded (`ReceivePipeline`'s bridge stop
timeout): a transport that does not stop latches an explicit failure instead of
hanging or publishing a short clip as complete. Cancel never drains.

The bridge child is accounted for before any terminal result (the snapshot's
`exitCode`, the `exit` event, the command's exit status) is reported. After the
frame stream ends the child has 3 s to exit on its own. If it has not, and
always on Cancel, failure or a failed start, it is escalated (SIGINT, SIGTERM
at +2 s, SIGKILL at +4 s) and reaped within 6 s. A child that is not confirmed
reaped in that bound makes the run a named failure (exit 1), never a clean
finish or a clean Cancel. These bounds cover child termination only. The
recording has its own bounds (up to 5 s of backpressure wait per feed, 15 s for
the writer to finish), and the 5 s Stop grace applies only while the transport
is still producing. There is no single end-to-end Stop deadline: an owner who
needs the equipment down at once uses the physical power-down, not the app.

Stdout EOF is not completion. Once video has been acquired, a run is complete
only when the child exits 0 after announcing `ended` (`duration` or
`stop_requested`), or dies from the SIGINT of a Stop this pipeline requested.
An unannounced end, a non-zero exit or an unknown exit is a failure: the
received contiguous prefix is published under the incomplete name only when
the bridge's statistics show no loss inside it (see below); otherwise it is
kept as `<stem>.unpublished-<id>.<ext>` and reported unverified. A run whose
child did not deliver its final statistics (for example a child that died on
the Stop's SIGINT without announcing `ended`, or whose event channel did not
close within 1 s of its exit) cannot rule out loss at the end of the stream,
so its recording is kept unverified, never Saved. The bridge itself refuses an
output that is not a pipe or a socket before it opens the device, and
announces every terminal path, including a stop that arrives during startup.
A framing failure the supervisor detects on stdout is always delivered before
the end of the frame stream is reported, so a clean exit can never overtake it.

Transport loss is attributed by stream position, never by when it is reported.
The bridge's loss counters are cumulative and say nothing about where a loss
happened, and a report can arrive at any time after it. Every bridge `stats`
event therefore carries two watermarks: `units` (frames written to stdout) and
`accepted` (frames handed to its writer). The supervisor numbers frames as it
reads them, and the recording knows the frames its first and last admitted
pictures came from. A counted loss lies between the previous report's `units`
and this report's `accepted`, widened by the LiveView reassembly window (32
units; this assumes the goggles send a unit's datagrams in order, so
reassembly reorders only within that window). The losses counted are writer
sheds (including units dropped at close), refusals after an output error,
LiveView reassembly loss, RNDIS framing skips or errors, stalls, and
transfer-queue sheds (positioned exactly) or refusals (not positioned: they
taint any undecided recording).

A recording is Saved (published under its requested name) only when the
evidence covers it: a report whose `units` passed the recording's last frame by
twice the reassembly window plus two (66 units), or the bridge's final
statistics, with no loss interval reaching the recording. The bridge reports
at least every 32 written units, promptly when a loss counter changes (at most
every 0.1 s) and on a nominal 2 s timer; attribution relies on none of these
intervals, only on the watermarks. Its checked close, like a stall's
re-subscription, counts the units left unfinished behind a completed one, so
the final statistics include loss in the last reassembly window. A stopped
recording is therefore normally decided 66 to 98 units after its end: about
2.2 to 3.3 s at the nominal 30 pictures/s (2.4 s in a device-free simulation of
the bridge), less at higher rates. Until then the outcome is pending: playback
continues, the snapshot shows `recordingVerificationPending`, and the app says
it is verifying. Stopping the session decides it at once from the final
statistics. A usable close needs a readable event channel, the report before
the end announcement and matching deframed totals (including transfer sheds).
A report must supply both watermarks and all six loss counters. All counters
are nonnegative, cumulative JSON integers. Booleans, strings, floating-point
values and decreasing counts invalidate the evidence. If supplied, the
terminal payload byte count must also match.

During streaming the writer may hold a unit plus its bounded queue. At a
checked close, every accepted unit must have been written, shed on a write
timeout or discarded at close. Both discard counts are included in writer
drops. A queue-full drop happened before acceptance and cannot explain a
missing accepted unit. The supervisor waits for stdout to support a reported
watermark before using it for coverage. A rejected report cannot establish
coverage or promote a previous periodic report to final evidence. Earlier
independently verified recordings keep their verdict. The snapshot reports
the rejection in `bridgeTerminalStatsDefect`.

A clip with loss that can fall inside it is not published under any name. The
finalised file is kept as `<stem>.unpublished-<id>.<ext>`, and the run reports
outcome `failed` with that path, `recordingTransportLoss`, and exit 1. The
snapshot's `recordingIntegrity` tells confirmed loss from missing evidence:
`verified` (the only state that is Saved), `loss-inside` (DEMONSTRATED loss —
a shed, a reassembly drop, a refusal, a framing loss — whose possible positions
all lie within the recording; a picture stall alone is possible loss, never
confirmed), `loss-possible` (the positions reach past an edge, the loss cannot
be positioned, or only a stall was observed) or `evidence-unavailable` (no
usable final statistics, an incomplete event channel, or no covering report in
time).

The margin is conservative, so a clip with no loss inside it is withheld when
a counted loss can reach it:
- a LiveView reassembly loss up to about 66 units before its first picture, or
  one counted before the covering report up to about 66 units after its end
  (in the simulation at 30 pictures/s, a loss 40 units after the end withheld
  the clip and one 60 units after did not);
- a bridge writer shed, by the same margin plus any backlog between the bridge
  and the supervisor;
- a picture stall while the clip is still pending.

A unit whose every datagram was lost never reaches the bridge's reassembly, so
no counter sees it. For reference pictures in a stream whose SPS forbids
`frame_num` gaps, the stream's own `frame_num` check ends the recording before
the gap, and that recording is published only as incomplete. A lost
non-reference picture is not detected (counted as `frameNumChecksSuppressed`).

Evidence that does not cover a stopped recording within 10 s leaves it kept as
unverified in the same way. This is a liveness bound with a truthful outcome,
not a delay that stands in for evidence. It is about three times the normal
3.3 s at 30 pictures/s. A stream that stops for 3 s is a counted stall, which
withholds the clip sooner. The bound is reached only if pictures keep arriving
at well under 10 a second without stalling, or the bridge's events stop. The
snapshot's `recordingFrameSpan` names the frames the decision was made on.

"Stop recording" while playback continues ends the clip at the next confirmed
picture boundary, never at the read boundary: the picture still being received
is admitted only once the next unit confirms its end, every picture whose
access unit began before the stop is kept whole, and the bytes after the
boundary are discarded and counted (`recordingDiscardedTailBytes`). If no
unit follows within 1 s, the unconfirmed picture is withheld and counted
(`recordingCutoffWithheldPictures`) instead of being written incomplete.

At the end of a FILE or pipe input (the standalone recorder's contract) the
end of the input IS the end of the stream: the last picture is still flushed,
as before. A LIVE transport end — a whole-session Stop, a duration expiry, the
bridge's own announced end, including a still-pending individual recording
cutoff — proves nothing about the final access unit: complete transport
framing and balanced accounting never establish H.264 picture completeness,
and Annex-B carries no lengths, so a stream cut inside a picture is
indistinguishable, at its end, from one cut at a picture's end. At such an end
the final picture is therefore admitted only when a following unit confirmed
its end; an unconfirmed one is withheld and counted
(`recordingCutoffWithheldPictures`, `recordingDiscardedTailBytes`), and the
recording publishes only as the verified contiguous prefix under the
incomplete name, with a truthful reason (exit 1). A tail whose last picture
WAS confirmed by following bytes (for example the next access unit's
delimiter) publishes complete, exactly as before: the final picture is never
deleted blindly. Since a picture is confirmed only by the units that follow
it, a live end withholds exactly the picture that was in flight — a whole
live session therefore normally ends as a verified, explicitly incomplete
prefix (the incomplete-prefix policy), while a complete verified recording stays
the outcome of a confirmed tail, a file end, or an individual "stop recording"
sealed at a confirmed boundary.

Output destinations are checked before any source is opened or child spawned,
in every timing mode: the recording destination must be free (unless overwrite
is allowed) in an existing, writable folder, and the raw capture is created
exclusively (create-only, never an existing file or link). An unusable
destination is a startup failure. A raw-capture write failure ends the capture,
is reported (`rawCaptureFailure`) and fails the run (exit 1).

The app never chooses between devices for the user: with several candidates and
no valid remembered choice nothing is selected and Start stays disabled until
the user picks one.

The snapshot separates the stages, so "written fewer than the playback path saw"
is explainable rather than ambiguous: `receivePicturesSeen` and
`recordingPicturesSeen` (per session parse counts, which must agree while both
are fed), `offeredToRecorder` (eligible pictures), `acceptedByRecorder`
(queued), `written`, the exclusion buckets (`offeredBeforeRecordingStart`,
`offeredAfterRecordingEnd`, `suppressedAfterLoss`, `suppressedAfterFailure`,
`droppedForOverflow`, `discardedOnLoss`, `cancelledAtTermination`),
`pendingAtTermination`, `recordingIntervalEnd`, `recorderLossReason`, and the
presentation-only counters (`decoded`, `enqueued`, `shed`, `presentationUnknown`)
which never describe recording. `pictureAccountingMismatch` and
`sessionPictureParityMismatch` are reported when an invariant does not hold.
Every offered sample is in exactly one offer bucket; every queued sample ends in
exactly one write bucket; every picture that reached either receive session is
in exactly one receiver bucket.

- macOS 14+, Swift tools 5.10, strict concurrency diagnostics.
- Separate XCTest targets cover the receive library, player, recorder and the
  integrated pipeline; all of them cross-check against the same tracked
  encoder-output vectors (see below).
- AGPL-3.0-or-later, built on Shramko Goggles Link.

## Public usage

```swift
import GogglesLinkPlayback

let rate = try VideoRate.parse("30000/1001").get()          // or "30", "29.97", …
let limit = try ExactDuration.parse("0.2").get()            // optional, exact
let session = ReceiveSession(rate: rate, limit: limit)

var samples: [ReceiveSample] = []
for chunk in arbitraryAnnexBChunks {
    samples += try session.feed(chunk)      // throws only on build failure
}
samples += try session.finish()             // natural end; applies the same slot rule
// session.abort(reason: "input read failed")   // read error: no flush, bytes discarded

for sample in samples {
    let pts = CMSampleBufferGetPresentationTimeStamp(sample.sample)
    _ = (sample.pictureID, sample.formatIdentity, sample.isSync)
}
let outcomes = session.outcomes             // counters + exact end status
```

**Concurrency.** A `ReceiveSession` (and the `AnnexBParser` inside it) has no
internal synchronization. `@unchecked Sendable` lets the reference move between
isolation domains; it does not make concurrent calls safe. Serialize every
`feed`, `finish`, `abort` and every read of `outcomes` / `formatIdentity` on one
serial queue, actor or lock, and never call `abort` from another thread while a
`feed` is running. Copy `outcomes` (a value) on the owning context before sharing
it. `ReceiveSample` is not `Sendable`; moving samples to another context is the
caller's decision.

`ReceiveSample` carries the `CMSampleBuffer` (AVCC length framing, exactly one
explicit size entry, decode timestamp equal to presentation timestamp, sync
attachments set), the ordered local AU id (`pictureID`), the stable format
identity and the IDR flag.

## Time semantics (exact, no floating point)

- Rates parse as integer, exact decimal or fraction in **1–240 inclusive**,
  reduced: `"30"` → 30/1, `"29.97"` → 2997/100, `"30000/1001"` stays.
  Every rejection carries a `RationalReject` reason: `absent`, `malformed`,
  `nonFinite`, `outOfRange`, `unrepresentable`. There is no default rate.
- Every **observed** picture from the selection origin occupies exactly one
  source slot `i` (zero-based): emitted or excluded, that slot is taken, so the
  compressed timeline **preserves elapsed source time** across known in-range
  picture exclusions. Pictures the parser never delivered — bytes dropped or
  discarded before they became access units — are never counted here, so no
  missing-picture number is ever invented. The excluded lead-in before the
  origin consumes no slot; the origin IDR is slot 0 and a later re-sync never
  renumbers the timeline.
- The picture at slot `i` gets PTS `i*q/p` and duration `q/p` as exact `CMTime`
  values; an index whose product overflows is rejected (`unrepresentable`),
  never clamped.
- **Whole-slot rule:** the observed picture at slot `i` fits an exact limit only
  when `(i+1)*q*limitTimescale <= limitValue*p`, compared as exact 128-bit
  integer products. Once the origin is known, the first out-of-range picture
  closes the selection even if its syntax or sync state would also exclude it.
  It counts only toward the cutoff. The same rule applies during feed and EOF.

## Selection, sync and discontinuity

- The selection **origin is the first eligible IDR**; validated pictures before
  it are excluded and counted separately (`leadInPicturesExcluded`), pictures
  that could not be validated are `preSyncPicturesExcluded`.
- **No dependent output before sync or across a known loss.** For the validated
  gap-forbidden reference-only subset, `frame_num` is checked once per picture
  modulo the active MaxFrameNum; a jump signals need for sync
  (`frameNumDiscontinuitiesObserved`, output withheld until the next eligible
  IDR). Non-reference pictures suppress the check
  (`frameNumChecksSuppressed`, uncertainty reported). A gap permitted by the
  active SPS is counted as `permittedFrameNumGapsObserved`, not as loss.
- **Known parser-side losses are handled the same way.** Bytes dropped by
  `maxPendingBytes` and access-unit groups abandoned by `maxOpenAUBytes` /
  `maxOpenAUSlices` are observable losses. Pending overflow abandons any open
  picture because the discarded bytes could include its continuation. A new
  eligible IDR must start after the loss. The parser marks the next access unit
  in stream order with `AccessUnit.followsKnownLoss`. A trailing loss also sets
  `syncRequired` even when no access unit follows. Byte and group outcomes
  carry no missing-picture count or time estimate.
- **A loss of exactly the full modulus (MaxFrameNum) is invisible to this
  check** — a stated limitation. No missing-frame count, clock or integrity
  claim is ever derived from continuity.
- Picture ids are never renumbered across exclusions or losses: holes stay
  visible in `pictureID` sequences.

## Support boundaries (not a complete AVC validator)

Supported output is limited to **progressive I/P pictures in decode order,
stable active SPS/PPS, validated IDR opening**, with slice→PPS→SPS binding
checked per picture. Explicitly rejected (each with its own counter):

- B, SP and SI slices (`unsupportedBOrNonIPPictures`) and any reordering they imply;
- field-capable streams / field pictures (`unsupportedFieldPictures`);
- inconsistent slices: mixed pps_id/frame_num/reference-ness inside one access
  unit, a picture not opening with `first_mb_in_slice == 0`, an IDR mixing
  non-IDR slices, an IDR with `frame_num != 0`
  (`unsupportedInconsistentPictures`, `unsupportedUncertainPictures`);
- parameter-set changes: same id with different bytes, or binding to bytes other
  than the active pair (`unsupportedParameterSetChangePictures`). A picture
  uses the parameter store at its own boundary. Lead-in eviction cannot hide
  a known replacement, and a replacement refused by the store budget still
  prevents output under the old binding;
- unsupported SPS profiles (supported: 66, 77, 88 and the High family 100, 110,
  122, 244, 44, 83, 86, 118, 128, 138, 139, 134, 135)
  (`unsupportedProfilePictures`);
- malformed or truncated headers (`unsupportedUncertainPictures`).

Not parsed or checked (outside the boundary): slice-header fields after
`idr_pic_id`, FMO/ASO, weighted prediction, reference-list modification,
adaptive reference-picture marking, VUI/HRD, High-profile scaling matrices are
parsed only to reach the required fields. Nothing here implies complete AVC
validation.

## Outcomes and counters (`session.outcomes`)

- **Byte events:** `parser.bytesFed`, `overflowDroppedBytes`,
  `pendingHighWaterBytes`, `garbageBytes`, `zeroPaddingBytes`,
  `truncatedTailBytes`, `leadInShedBytes`, `unusedLeadInBytesAtEOF`,
  `abandonedAUDiscardedBytes`, `retainedDiscardedBytes` and
  `refusedFeedBytes`. The computed `discardedBytes` sums shed and unused
  lead-in, abandoned AU payload and input released without a flush. Pending
  overflow and the other byte classes have their own counters.
- **Unit/group events:** `leadInOverflowDroppedUnits`, `unknownUnitCount`,
  `abandonedGroups`, `parameterSetStoreRefusals`, `parameterSetChangesObserved`.
- **Picture events (exactly one bucket per picture):** `picturesSeen` ==
  `samplesEmitted + leadIn + preSync + cutoff + buildFailures +
  unsupportedPicturesTotal` — the invariant `picturesAccountedFor ==
  picturesSeen` is asserted by every integration test. Byte events are never
  counted as pictures.
- **Discontinuity events:** the three frame_num counters above.
- **State:** `end` (`SelectionEnd`: `active`, `endOfStream`,
  `durationLimitReached`, `aborted(reason)`, `failed(reason)`),
  `syncEstablished`, `syncRequired`. `end.isComplete` means natural EOF
  inside the limits with synchronization resolved. Check the individual
  counters for earlier losses and exclusions.
- **Invariant results versus diagnostic accounting.** The returned samples,
  their presentation times and the terminal state do not depend on how the
  input was chunked, including a chunk larger than the parser's pending cap:
  overflow is judged as if the bytes had arrived one at a time, so a large chunk
  of valid units is never mistaken for an overflow. After the selection has ended, counters such as
  `picturesSeen`, `cutoffPicturesExcluded`, `retainedDiscardedBytes`,
  `discardedBytes` and the parser's own counters describe how much input had
  been parsed at that point, so they can differ between chunkings of the same
  stream. Treat them as diagnostics, never as a count of source pictures or a
  proof of integrity.

## Bounds (every retention class is capped and observable)

Configured through `ParserLimits` (defaults in parentheses):

| Bound | Default | On exceed |
|---|---|---|
| `maxPendingBytes` unparsed | 8 MiB | oldest dropped, `overflowDroppedBytes`; any open AU is accounted separately as abandoned |
| `maxLeadInBytes` lead-in (hard) | 1 MiB | oldest unit dropped — including a single unit larger than the cap, `leadInOverflowDroppedUnits`/`leadInShedBytes` |
| `maxOpenAUBytes` open AU | 4 MiB | whole group abandoned, `abandonedGroups`/`abandonedAUDiscardedBytes` |
| `maxOpenAUSlices` open AU | 64 | whole group abandoned, same counters |
| `maxParameterSetBytes` store | 64 KiB | insert refused, `parameterSetStoreRefusals`; spec id ranges (SPS 0–31, PPS 0–255) also enforced |

The parser maintains one bounded parameter store. The session holds the
active pair used to build its format, which can pin up to one additional
store budget's worth of parameter payload.

## Termination semantics

- `finish()` flushes active input through the whole-slot rule. EOF while
  synchronization is still required (after a known loss, a frame_num
  discontinuity or any other condition that needs a new IDR) yields
  `failed(reason:)` **without a throw** and preserves any samples already built
  by the call. Read `outcomes.end` after `finish()`; a throw is reserved for
  construction errors. Terminal selections release retained input
  once and account for those bytes without a flush.
- `abort(reason:)`: no flush; pending bytes discarded and counted; `end` becomes
  `aborted` (truncated, never silently complete).
- A construction failure (format description or sample buffer CoreMedia
  refused) **throws** from `feed`/`finish`, increments `buildFailures` and sets
  `end = failed`. Terminal; never swallowed, never retried by guessing. The
  throwing call returns no samples, including any it had already built:
  `outcomes.samplesEmitted` counts samples **constructed**, so it can exceed the
  number of samples a caller received. Count delivery from the arrays returned,
  never from `samplesEmitted`.
- Bytes offered after the selection ended are refused and counted
  (`refusedFeedBytes`), never fed.

## Building and testing

```bash
swift build -j 1
swift build -j 1 -Xswiftc -strict-concurrency=complete
swift test -j 1
```

Use a macOS toolchain with XCTest to compile and run the test target. The
Command Line Tools environment used for offline verification supported direct
library compilation with `swiftc`. SwiftPM could not locate XCTest on that
host. The supplementary test runs used a scratch harness and real CoreMedia.

The seven encoder-output vectors cross-checked by `FixtureTests` live in
`Tests/GogglesLinkPlaybackTests/Fixtures/` and are bundled as SwiftPM resources
(`.copy("Fixtures")`, loaded via `Bundle.module`); their provenance, identities
and reproducibility limits are documented in that directory's `README.md`.
Four are tracked; the three splices of `a_idr_start.h264` (`b`, `e`, `g`) are
written by `python3 scripts/make_fixtures.py`, which checks each against the
SHA-256 of the supplied file. Run it once before `swift test` on a clean
checkout (CI does); a missing or unreadable vector fails the fixture tests
instead of skipping them.

## Limitations and reconsideration triggers

- Full-modulus frame_num losses are undetectable by design (see above).
- The frame_num check runs on reference pictures; a loss directly after a
  reference picture is detected at the next reference picture — pictures in
  between may already have been output.
- Annex-B cannot distinguish a complete tail from a truncated one: a final run
  of at least two bytes is emitted as the last unit as it stands; shorter tails
  are withheld and counted (`truncatedTailBytes`). Unobservable tail loss is
  reported only as bytes, never as pictures.
- A parameter-set change ends output for the session; a caller that needs a new
  format starts a new session (no silent reconfiguration).
- Reconsider the profile list if upstream starts emitting profiles outside the
  supported set; reconsider the field/B exclusions only with an explicit
  scope change.
