// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The public receive session of issue #264 (MAC264-A): the single deliverable's entry
// point. A caller supplies arbitrary Annex-B chunks, an explicit rational rate and an
// optional exact duration limit, and receives supported compressed CoreMedia samples in
// stream order plus precise input, selection and discontinuity outcomes.
//
// Eligibility is deliberately distinct from raw parsing: AnnexBParser cuts bytes into
// access units without judging them, and this session decides — per picture, in one
// bucket each — whether the picture is a supported progressive I/P picture with a
// stable binding and a validated sync, so exclusions and losses are observable without
// double counting and no dependent picture ever slips out before sync or across a
// known loss. One build failure surfaces to the caller as a thrown error.
//
// Confinement: one session is driven from one thread at a time, like the R7 parser it
// is adapted from (`@unchecked Sendable` states exactly that and nothing more).
import CoreMedia
import Foundation

/// One supported compressed sample together with its stream-order identity.
public struct ReceiveSample {
    /// The compressed CoreMedia sample: AVCC length framing, one explicit size entry,
    /// decode timestamp equal to presentation timestamp, sync attachments set.
    public let sample: CMSampleBuffer
    /// Ordered local AU id. Every picture that reaches selection takes the next id —
    /// emitted or excluded — so exclusions and known losses leave visible holes that
    /// are never renumbered away.
    public let pictureID: Int
    /// Stable format identity of the session's active SPS/PPS pair. Constant for the
    /// whole session: a parameter-set change is rejected, never switched silently.
    public let formatIdentity: UInt64
    /// True when this picture is an IDR (a sync sample).
    public let isSync: Bool
}

/// The parser bounds of one session, stated up front so every retention class has a
/// cap the tests can overflow one at a time.
public struct ParserLimits: Equatable, Sendable {
    public let maxPendingBytes: Int
    public let maxLeadInBytes: Int
    public let maxOpenAUBytes: Int
    public let maxOpenAUSlices: Int
    public let maxParameterSetBytes: Int

    public init(maxPendingBytes: Int = 8 << 20, maxLeadInBytes: Int = 1 << 20,
                maxOpenAUBytes: Int = 4 << 20, maxOpenAUSlices: Int = 64,
                maxParameterSetBytes: Int = 1 << 16) {
        self.maxPendingBytes = maxPendingBytes
        self.maxLeadInBytes = maxLeadInBytes
        self.maxOpenAUBytes = maxOpenAUBytes
        self.maxOpenAUSlices = maxOpenAUSlices
        self.maxParameterSetBytes = maxParameterSetBytes
    }

    public static let `default` = ParserLimits()
}

/// Precise outcomes of one session. Byte events (fed, overflow, discarded, garbage)
/// and picture events (emitted, excluded per reason, build failures) are separate
/// counters on purpose: a byte is never counted as a picture and no counter is
/// accumulated twice. There is no event history — only counters and the end status.
///
/// Invariant results are the returned samples, their presentation times and the
/// terminal state; they do not depend on how the input was chunked. Diagnostic
/// accounting after a terminal point (for example `picturesSeen`,
/// `cutoffPicturesExcluded`, `retainedDiscardedBytes`, `discardedBytes` and the
/// parser counters) reflects how much input had been parsed when the selection ended,
/// so it can differ between chunkings of the same stream.
public struct ReceiveOutcomes: Equatable, Sendable {
    // The parser's own counters (bytes, units, bounds, parameter-set events).
    // Setters are internal: only the session updates outcomes; callers read them.
    public var parser = AnnexBParserStats()
    /// Bytes offered to `feed` after the selection had already ended: refused, never
    /// fed, never counted as fed.
    public var refusedFeedBytes = 0
    /// Bytes the parser still held when the selection ended without a flush (abort, or
    /// a finish after an intentional cutoff): discarded as bytes, never as pictures.
    public var retainedDiscardedBytes = 0
    /// Pictures that were still open (end unconfirmed) when a recording cutoff had to be
    /// sealed without waiting for the next unit (`sealNow`). Their bytes are in
    /// `retainedDiscardedBytes`; they never reached selection, so they are not in
    /// `picturesSeen`. Zero for a cutoff sealed at a confirmed boundary.
    public var cutoffWithheldOpenPictures = 0

    /// Pictures that reached selection, in stream order (the denominator of the
    /// picture accounting; the pictures that never reach selection — abandoned groups,
    /// refused feeds — are byte/group events above, not pictures here).
    public var picturesSeen = 0
    /// Samples **constructed** and selected, not samples delivered. A sample counts here
    /// the moment it is built. If a later picture in the same `feed` or `finish` call then
    /// fails construction, that call throws and returns nothing: the earlier samples were
    /// counted here but are never handed to the caller. A consumer that needs the number
    /// of samples it received, wrote or played must count the arrays it was given; it
    /// must not read this counter as a delivery or success count.
    public var samplesEmitted = 0
    /// Validated pictures excluded because they preceded the selection origin (the
    /// excluded lead-in, reported separately from pre-sync).
    public var leadInPicturesExcluded = 0
    /// Pictures excluded while no sync was available: not validatable before the first
    /// eligible IDR, or dependent pictures after a known discontinuity until the next
    /// eligible IDR.
    public var preSyncPicturesExcluded = 0
    /// Pictures excluded because the selection had already ended (duration limit
    /// reached, aborted, failed, or finished).
    public var cutoffPicturesExcluded = 0
    /// Sample constructions that failed; each failure was also thrown to the caller.
    public var buildFailures = 0
    // Definite rejections, one bucket each (never counted anywhere else).
    public var unsupportedBOrNonIPPictures = 0
    public var unsupportedFieldPictures = 0
    public var unsupportedInconsistentPictures = 0
    public var unsupportedParameterSetChangePictures = 0
    public var unsupportedUncertainPictures = 0
    public var unsupportedProfilePictures = 0

    /// Observed frame_num discontinuities in a gap-forbidden stream. An observation,
    /// never a count of missing frames: a full-modulus loss is invisible to this check
    /// and no clock or integrity claim is ever derived from continuity.
    public var frameNumDiscontinuitiesObserved = 0
    /// Pictures the frame_num check does not cover (non-reference pictures): the
    /// unsupported check is suppressed and the uncertainty is reported here.
    public var frameNumChecksSuppressed = 0
    /// Observed frame_num jumps permitted by the active SPS (gaps allowed): legal
    /// syntax, counted as observations, not as missing pictures.
    public var permittedFrameNumGapsObserved = 0

    /// How the selection ended (exact case; no silent "complete").
    public var end = SelectionEnd.active
    /// True once the first eligible IDR established the selection origin.
    public var syncEstablished = false
    /// True while output is withheld pending sync (after a known discontinuity).
    public var syncRequired = false

    /// All definite rejections together.
    public var unsupportedPicturesTotal: Int {
        unsupportedBOrNonIPPictures + unsupportedFieldPictures
            + unsupportedInconsistentPictures + unsupportedParameterSetChangePictures
            + unsupportedUncertainPictures + unsupportedProfilePictures
    }

    /// Parsed lead-in shed or unused at EOF, abandoned access-unit payload, and
    /// retained input discarded at an end without flush. Byte classes only.
    public var discardedBytes: Int {
        parser.leadInShedBytes + parser.unusedLeadInBytesAtEOF
            + parser.abandonedAUDiscardedBytes + retainedDiscardedBytes
    }

    /// The picture accounting: every picture that reached selection is in exactly one
    /// bucket. Tests assert `picturesAccountedFor == picturesSeen`.
    public var picturesAccountedFor: Int {
        samplesEmitted + leadInPicturesExcluded + preSyncPicturesExcluded
            + cutoffPicturesExcluded + buildFailures + unsupportedPicturesTotal
    }
}

/// The receive session: one explicit rational rate, one optional exact duration limit,
/// arbitrary Annex-B chunks in, supported compressed samples out, with every exclusion
/// and discontinuity observable. No player, writer, decoder, queue or recovery policy
/// lives here; a picture that is not explicitly supported is rejected with a reason
/// and the caller decides what to do about sync.
///
/// Concurrency contract. The session has no internal synchronization. `@unchecked
/// Sendable` only allows the reference to be handed between isolation domains; it does
/// not make concurrent use safe. `feed`, `finish`, `abort` and every read of `outcomes`
/// and `formatIdentity` must be serialized by the caller (one serial queue, actor or
/// lock), and a call must not begin while another is running. To cancel while a feed is
/// in progress, stop feeding from the owning context and call `abort` there; do not call
/// it from another thread. `ReceiveOutcomes` is a value: copy it on the owning context
/// and pass the copy. `ReceiveSample` is not `Sendable` (it holds a `CMSampleBuffer`),
/// so handing samples to another context is the caller's decision.
public final class ReceiveSession: @unchecked Sendable {
    public let rate: VideoRate
    public let limit: ExactDuration?
    public let limits: ParserLimits
    /// Stable format identity of the active SPS/PPS pair; nil until the origin IDR.
    public private(set) var formatIdentity: UInt64?
    public private(set) var outcomes = ReceiveOutcomes()

    private let parser: AnnexBParser
    private var selection = InputSelection()
    private var activeSPS: Data?
    private var activePPS: Data?
    private var activeFormat: CMVideoFormatDescription?
    private var nextPictureID = 0
    /// A recording cutoff waiting for its boundary: the position (bytes fed) of the request.
    /// Every access unit begun before it is admitted once confirmed; the first unit confirmed
    /// at or after it ends the selection.
    private var cutoffOffset: Int?
    /// Where the first admitted picture began, and the position that confirmed the end of the
    /// last admitted one, in absolute bytes fed to this session (chunking-independent).
    public private(set) var firstAdmittedOffset: Int?
    public private(set) var lastAdmittedConfirmedOffset: Int?
    /// Total bytes this session's parser has been fed.
    public var bytesFed: Int { parser.stats.bytesFed }

    public init(rate: VideoRate, limit: ExactDuration? = nil,
                limits: ParserLimits = .default) {
        self.rate = rate
        self.limit = limit
        self.limits = limits
        self.parser = AnnexBParser(
            maxPendingBytes: limits.maxPendingBytes,
            maxLeadInBytes: limits.maxLeadInBytes,
            maxOpenAUBytes: limits.maxOpenAUBytes,
            maxOpenAUSlices: limits.maxOpenAUSlices,
            maxParameterSetBytes: limits.maxParameterSetBytes)
    }

    /// Feeds one arbitrary chunk of Annex-B bytes and returns the supported samples
    /// that became selectable, in stream order. Throws only on a construction failure
    /// (a format description or sample buffer that CoreMedia refused), which ends the
    /// selection with `.failed`; samples built earlier in the same call are reported
    /// in `outcomes.samplesEmitted` but not returned. After the selection has ended,
    /// further bytes are refused and counted in `outcomes.refusedFeedBytes`.
    ///
    /// Overflow is judged as if the bytes had arrived one at a time: a chunk larger than
    /// `limits.maxPendingBytes` is not itself an overflow, and returned samples,
    /// presentation times and terminal state do not depend on the chunk size.
    public func feed(_ chunk: Data) throws -> [ReceiveSample] {
        defer { settleOutcomes() }
        guard case .active = selection.end else {
            outcomes.refusedFeedBytes += chunk.count
            return []
        }
        return try receive { parser.feed(chunk, onAccessUnit: $0) }
    }

    /// Ends a still-open selection at the natural end of the stream: the parser's
    /// pending tail is flushed through the same whole-slot rule as normal feed, so a
    /// final picture is emitted only if its whole slot fits the limit. After an
    /// intentional cutoff, a read error or a failure there is no flush: the retained
    /// bytes are discarded and counted once. EOF while synchronization is still required
    /// (after a known loss, a frame_num discontinuity or any other condition that
    /// requires a new IDR) finishes as `.failed` without a throw and returns any
    /// samples built before it. Calling this twice is safe.
    public func finish() throws -> [ReceiveSample] {
        defer { settleOutcomes() }
        guard case .active = selection.end else { return [] }
        let emitted = try receive { parser.flush(onAccessUnit: $0) }
        if selection.syncRequired {
            selection.close(to: .failed(reason: "input ended with synchronization unresolved: no eligible IDR picture followed the last loss or discontinuity"))
        } else {
            selection.close(to: .endOfStream)
        }
        return emitted
    }

    /// Ends the selection at a LIVE transport end: a whole-session stop, a
    /// duration expiry — an end that is NOT the ordinary file/standalone EOF `finish()` was
    /// defined for. The parser's trailing bytes are drained exactly as at a natural end — the
    /// final unterminated NAL is emitted as it stands, so every picture whose end a REAL
    /// following start code confirmed is emitted as usual — but a picture still open
    /// afterwards is withheld and counted (`cutoffWithheldOpenPictures`): its end is proven
    /// by nothing but the end of the stream, and Annex-B carries no lengths, so a complete
    /// tail and a truncated one are indistinguishable at this point. Its bytes are discarded
    /// and counted (`retainedDiscardedBytes`). The selection ends as `.recordingCutoff` — a
    /// clean, deliberate end, never a flush of an unconfirmed tail. EOF while synchronization
    /// is still required finishes as `.failed`, exactly like `finish()`. Calling this twice is
    /// safe; after an intentional cutoff or a failure there is nothing to drain, as there.
    @discardableResult
    public func finishAtLiveEnd() throws -> [ReceiveSample] {
        defer { settleOutcomes() }
        guard case .active = selection.end else { return [] }
        var withheld = false
        let emitted = try receive { withheld = parser.flushWithholdingFinalPicture(onAccessUnit: $0) }
        if withheld { outcomes.cutoffWithheldOpenPictures += 1 }
        if selection.syncRequired {
            selection.close(to: .failed(reason: "input ended with synchronization unresolved: no eligible IDR picture followed the last loss or discontinuity"))
        } else {
            selection.close(to: .recordingCutoff)
        }
        return emitted
    }

    /// Ends the selection at the next confirmed access-unit boundary, for a recording that is
    /// stopped while its source keeps running. A chunk boundary is not a picture boundary:
    /// the picture still open here may be incomplete, and only the next unit can confirm
    /// its end. With no picture open the selection ends now; otherwise the open picture is
    /// admitted once a following unit confirms it, and the selection then ends as
    /// `.recordingCutoff`. Bytes after the boundary are discarded and counted, never
    /// flushed. Returns true when the selection is already sealed.
    @discardableResult
    public func sealAtNextBoundary() -> Bool {
        defer { settleOutcomes() }
        guard case .active = selection.end else { return true }
        if parser.hasOpenPicture {
            cutoffOffset = parser.stats.bytesFed
            return false
        }
        selection.close(to: .recordingCutoff)
        return true
    }

    /// Seals a pending recording cutoff now, without the confirming unit (its source has
    /// stalled). The open picture's end was never confirmed, so it is withheld: its bytes are
    /// discarded and counted, and `cutoffWithheldOpenPictures` says so.
    public func sealNow() {
        defer { settleOutcomes() }
        guard case .active = selection.end else { return }
        if cutoffOffset != nil, parser.hasOpenPicture { outcomes.cutoffWithheldOpenPictures += 1 }
        cutoffOffset = nil
        selection.close(to: .recordingCutoff)
    }

    /// Reports a read error or an intentional cutoff: nothing is flushed, the bytes
    /// the parser still holds are discarded and counted as bytes, and the selection
    /// ends as `.aborted(reason)` — truncated, never silently complete.
    public func abort(reason: String) {
        defer { settleOutcomes() }
        selection.close(to: .aborted(reason: reason))
    }

    // MARK: classification

    private func receive(_ parse: (AnnexBParser.AccessUnitHandler) -> Void) throws -> [ReceiveSample] {
        var samples: [ReceiveSample] = []
        var failure: Error?
        parse { unit, parameterSets in
            // Keep draining this chunk for parser accounting if construction fails.
            guard failure == nil else { return }
            do {
                if let sample = try process(unit, parameterSets: parameterSets) {
                    samples.append(sample)
                    if let span = parser.lastEmittedSpan {
                        if firstAdmittedOffset == nil { firstAdmittedOffset = span.start }
                        lastAdmittedConfirmedOffset = span.confirmedAt
                    }
                }
            } catch {
                failure = error
            }
            // A recording cutoff ends at the first access unit whose end is confirmed at or
            // after the request: the next unit began after the stop, so the clip holds every
            // picture begun before it, each confirmed whole.
            if let cutoff = cutoffOffset, case .active = selection.end,
               let span = parser.lastEmittedSpan, span.confirmedAt >= cutoff {
                cutoffOffset = nil
                selection.close(to: .recordingCutoff)
            }
        }
        if let failure { throw failure }
        // No next AU is needed to report a loss at the end of this input batch.
        if selection.end == .active, parser.knownLossPending {
            selection.markSyncRequired()
        }
        return samples
    }

    /// Once the origin is known, time selection precedes picture eligibility so an
    /// out-of-range picture receives exactly one disposition regardless of its syntax.
    private func process(_ unit: AccessUnit, parameterSets: ParameterSets) throws -> ReceiveSample? {
        outcomes.picturesSeen += 1
        let pictureID = nextPictureID
        nextPictureID += 1

        // 1. The selection has already ended: excluded beyond the cut.
        guard case .active = selection.end else {
            outcomes.cutoffPicturesExcluded += 1
            return nil
        }

        // From the origin every observed picture occupies exactly one whole slot,
        // so the compressed timeline preserves elapsed source time across known
        // in-range exclusions. Pictures the parser never delivered are never
        // counted here: no missing-picture number, clock or proof of integrity is
        // ever derived from continuity. Before the origin the timeline has not
        // started and no slot is consumed; the origin IDR itself takes slot 0.
        let slot: Int64
        if selection.originEstablished {
            slot = selection.consumeSlot()
            if excludeBeyondLimit(slot: slot) { return nil }
        } else {
            slot = 0
        }

        if unit.followsKnownLoss {
            selection.markSyncRequired()
        }
        let awaitingSync = selection.awaitingSync
        let slices = unit.nalUnits.filter { $0.isPictureSlice }
        guard !slices.isEmpty else {
            // The parser only emits picture access units; defensive, never assumed.
            return exclude(awaitingSync ? .preSync : .uncertain)
        }
        let isIDR = slices.contains { $0.type == 5 }

        // 2. A parameter-set change is a definite rejection from the moment it is
        //    observed: format identity stays stable or output stops.
        if parameterSets.changeObserved {
            outcomes.unsupportedParameterSetChangePictures += 1
            return nil
        }

        // 3. Phase-one header parse: first_mb_in_slice, slice_type, pps_id.
        var prefixes: [(firstMB: Int, sliceType: Int, ppsID: Int)] = []
        for slice in slices {
            guard let prefix = SliceHeader.parsePrefix(slice) else {
                return exclude(awaitingSync ? .preSync : .uncertain)
            }
            prefixes.append(prefix)
        }
        let ppsID = prefixes[0].ppsID
        let referenceIDC = slices[0].referenceIDC
        guard prefixes.allSatisfy({ $0.ppsID == ppsID }),
              slices.allSatisfy({ $0.referenceIDC == referenceIDC }) else {
            // One picture binds one PPS and is either a reference picture or not.
            return exclude(.inconsistent)
        }
        guard prefixes[0].firstMB == 0,
              prefixes.dropFirst().allSatisfy({ $0.firstMB != 0 }) else {
            // The picture must open with first_mb_in_slice 0 and never restart inside
            // one access unit (a mid-picture join or an orphan slice is not guessed at).
            return exclude(.inconsistent)
        }
        guard slices.allSatisfy({ ($0.type == 5) == isIDR }) else {
            // IDR and non-IDR slices may not share one access unit.
            return exclude(.inconsistent)
        }
        if isIDR {
            guard prefixes.allSatisfy({ $0.sliceType % 5 == 2 }),
                  referenceIDC != 0 else {
                // An IDR picture is made of reference I slices (H.264 table 7-1).
                return exclude(.inconsistent)
            }
        }

        // 4. Supported picture types: progressive I and P only. B, SP and SI — and
        //    with them any reordering this library would have to reason about — are
        //    definite rejections.
        if prefixes.contains(where: { ![0, 2].contains($0.sliceType % 5) }) {
            outcomes.unsupportedBOrNonIPPictures += 1
            return nil
        }

        // 5. Binding: slice -> PPS -> SPS, from this session's stream-ordered store.
        guard let ppsBytes = parameterSets.ppsByID[ppsID],
              let pps = ParameterSetSyntax.parsePPS(ppsBytes),
              let spsBytes = parameterSets.spsByID[pps.spsID] else {
            return exclude(awaitingSync ? .preSync : .uncertain)
        }
        let sps: ParsedSPS
        switch ParameterSetSyntax.parseSPS(spsBytes) {
        case .failure(.unsupportedProfile):
            outcomes.unsupportedProfilePictures += 1
            return nil
        case .failure(.malformed):
            return exclude(awaitingSync ? .preSync : .uncertain)
        case .success(let parsed):
            sps = parsed
        }

        // 6. Stable active format identity: after the origin, a picture binding
        //    different bytes (a new id or changed bytes) is rejected, not switched.
        if selection.originEstablished, spsBytes != activeSPS || ppsBytes != activePPS {
            outcomes.unsupportedParameterSetChangePictures += 1
            return nil
        }

        // 7. Field-capable streams are outside the supported progressive subset.
        if !sps.frameMbsOnly {
            outcomes.unsupportedFieldPictures += 1
            return nil
        }

        // 8. Phase-two header parse (frame_num, then idr_pic_id for frame-only IDRs)
        //    and per-picture agreement across slices.
        var headers: [SliceHeader] = []
        for slice in slices {
            guard let header = SliceHeader.parse(slice, sps: sps) else {
                return exclude(awaitingSync ? .preSync : .uncertain)
            }
            headers.append(header)
        }
        let first = headers[0]
        guard headers.allSatisfy({ $0.frameNum == first.frameNum }) else {
            return exclude(.inconsistent)
        }
        if isIDR, first.frameNum != 0 {
            // H.264 requires frame_num == 0 in an IDR picture; a violation is refused
            // as uncertain structure rather than reinterpreted.
            return exclude(.uncertain)
        }

        // 9. Selection origin: the first eligible IDR opens the selection (building
        //    the format from the exact sets it binds); a later eligible IDR re-syncs
        //    after a known loss. Everything else while awaiting sync is excluded and
        //    counted in its own bucket.
        if awaitingSync {
            guard isIDR else {
                if selection.originEstablished {
                    outcomes.preSyncPicturesExcluded += 1
                } else {
                    outcomes.leadInPicturesExcluded += 1
                }
                return nil
            }
            if !selection.originEstablished {
                if excludeBeyondLimit(slot: slot) { return nil }
                let format: CMVideoFormatDescription
                do {
                    format = try SampleBuilder.formatDescription(
                        sps: [spsBytes], pps: [ppsBytes])
                } catch {
                    outcomes.buildFailures += 1
                    selection.close(to: .failed(reason: String(describing: error)))
                    throw error
                }
                activeFormat = format
                activeSPS = spsBytes
                activePPS = ppsBytes
                formatIdentity = Self.formatIdentity(sps: spsBytes, pps: ppsBytes)
            }
            selection.establishOrigin()
        }

        // 10. frame_num continuity: once per picture, reference pictures only, modulo
        //     the active MaxFrameNum, only while synced. An observed discontinuity
        //     signals need for sync — this picture is dependent and is excluded; no
        //     missing-frame count, clock or integrity claim is ever derived.
        let observation = selection.observeFrameNum(
            first.frameNum, maxFrameNum: sps.maxFrameNum, isIDR: isIDR,
            isReference: first.isReference, gapsAllowed: sps.gapsInFrameNumAllowed)
        switch observation {
        case .notApplicableNonReference:
            outcomes.frameNumChecksSuppressed += 1
        case .idrReset, .accepted:
            break
        case .permittedGap:
            outcomes.permittedFrameNumGapsObserved += 1
        case .discontinuity:
            selection.markSyncRequired()
            outcomes.frameNumDiscontinuitiesObserved += 1
            outcomes.preSyncPicturesExcluded += 1
            return nil
        }

        // Build the sample. Any failure surfaces to the caller and ends the
        //     selection as terminal — never swallowed, never retried by guessing.
        guard let format = activeFormat, let identity = formatIdentity else {
            outcomes.buildFailures += 1
            selection.close(to: .failed(reason: "no active format description"))
            throw SampleBuilder.BuildError.noParameterSets
        }
        guard let avcc = SampleBuilder.avccData(from: unit) else {
            outcomes.buildFailures += 1
            selection.close(to: .failed(reason: "no picture content"))
            throw SampleBuilder.BuildError.noPictureContent
        }
        let pts: CMTime
        switch rate.presentationTimeStamp(at: slot) {
        case .failure:
            outcomes.buildFailures += 1
            selection.close(to: .failed(reason: "presentation timestamp overflow"))
            throw SampleBuilder.BuildError.timingOverflow
        case .success(let value):
            pts = value
        }
        let sample: CMSampleBuffer
        do {
            sample = try SampleBuilder.sampleBuffer(
                avcc: avcc, format: format, presentationTimeStamp: pts,
                duration: rate.frameDuration)
        } catch {
            outcomes.buildFailures += 1
            selection.close(to: .failed(reason: String(describing: error)))
            throw error
        }
        outcomes.samplesEmitted += 1
        selection.noteEmitted()
        return ReceiveSample(
            sample: sample, pictureID: pictureID, formatIdentity: identity, isSync: isIDR)
    }

    /// One exclusion, one counter: every rejected picture lands in exactly one bucket.
    private func exclude(_ reason: Exclusion) -> ReceiveSample? {
        switch reason {
        case .leadIn: outcomes.leadInPicturesExcluded += 1
        case .preSync: outcomes.preSyncPicturesExcluded += 1
        case .uncertain: outcomes.unsupportedUncertainPictures += 1
        case .inconsistent: outcomes.unsupportedInconsistentPictures += 1
        }
        return nil
    }

    private enum Exclusion {
        case leadIn, preSync, uncertain, inconsistent
    }

    private func excludeBeyondLimit(slot: Int64) -> Bool {
        guard let limit, !rate.wholeSlotFits(index: slot, limit: limit) else { return false }
        selection.close(to: .durationLimitReached)
        outcomes.cutoffPicturesExcluded += 1
        return true
    }

    private func settleOutcomes() {
        if selection.end != .active {
            outcomes.retainedDiscardedBytes += parser.discardRetainedInput()
        }
        outcomes.parser = parser.stats
        outcomes.end = selection.end
        outcomes.syncEstablished = selection.originEstablished
        outcomes.syncRequired = selection.syncRequired
    }

    /// FNV-1a over the exact active parameter-set bytes: stable, order-sensitive,
    /// and cheap enough to stamp on every sample.
    private static func formatIdentity(sps: Data, pps: Data) -> UInt64 {
        var hash: UInt64 = 0xcbf29ce484222325
        for byte in sps { hash ^= UInt64(byte); hash &*= 0x100000001b3 }
        hash ^= 0xff
        hash &*= 0x100000001b3
        for byte in pps { hash ^= UInt64(byte); hash &*= 0x100000001b3 }
        return hash
    }
}
