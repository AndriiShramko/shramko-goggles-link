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
