// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The selection state machine of the receive direction (issue #264, MAC264-A): where
// the selection starts (the first eligible IDR), whether output may continue (no
// dependent picture before sync or across a known loss), how the exact whole-slot rule
// ends a selection, and how the selection ended. Pure value logic — no parsing, no
// CoreMedia — so every rule is testable on its own.
import Foundation

/// How a selection ended. There is no boolean that could quietly call a cut selection
/// "complete": the caller reads the exact case.
public enum SelectionEnd: Equatable, Sendable {
    /// The selection is still open (the normal state while feeding).
    case active
    /// `finish()` ran the stream to its natural end inside the caller's limits.
    case endOfStream
    /// The whole-slot rule reached the exact duration limit; the stream was cut on
    /// purpose, not consumed to its end.
    case durationLimitReached
    /// An intentional recording cutoff sealed at a confirmed access-unit boundary: the last
    /// picture was admitted only once the next unit confirmed its end, and whatever the
    /// parser still held after that boundary was discarded and counted. A clean, deliberate
    /// end — never a natural end of the stream, never a flush of an unconfirmed tail.
    case recordingCutoff
    /// The caller reported a read error or an intentional cutoff (`abort`). The pending
    /// tail was discarded, never flushed, and the selection is truncated.
    case aborted(reason: String)
    /// The selection ended on a construction error, or reached EOF while synchronization
    /// was still required (a known loss, a frame_num discontinuity or any other
    /// condition that needs a new IDR). Only construction errors also throw from feed
    /// or finish; an EOF failure does not.
    case failed(reason: String)

    /// True for a natural end inside the limits and without an unresolved loss.
    /// Earlier loss and exclusion counters still apply.
    public var isComplete: Bool { self == .endOfStream }

    /// True when the selection was cut by an error or an abort rather than by its own
    /// end or its own limit.
    public var isTruncated: Bool {
        switch self {
        case .aborted, .failed: return true
        case .active, .endOfStream, .durationLimitReached, .recordingCutoff: return false
        }
    }
}

/// What one picture's `frame_num` observation meant for the validated subset.
public enum FrameNumObservation: Equatable, Sendable {
    /// Non-reference picture: the check does not apply and is suppressed, reported.
    case notApplicableNonReference
    /// An IDR arrived: `frame_num` resets the reference chain to zero.
    case idrReset
    /// The value is exactly (previous reference + 1) modulo the active MaxFrameNum.
    case accepted
    /// The value jumped, but the active SPS permits gaps in frame_num: legal syntax,
    /// counted as an observed permitted gap — not as missing pictures.
    case permittedGap
    /// The value jumped and the active SPS forbids gaps: an observed discontinuity.
    /// The caller must signal need for sync; no count of missing frames is ever derived.
    case discontinuity
}

/// The selection state of one receive session: origin, sync, frame_num continuity,
/// emitted-slot count and end status. `frame_num` is checked once per picture, only
/// for reference pictures, only while synced, and always modulo the active MaxFrameNum.
public struct InputSelection: Equatable, Sendable {
    public private(set) var originEstablished = false
    /// True after a known discontinuity until the next eligible IDR: no dependent
    /// output is allowed in this state (need for sync, not a recovery policy).
    public private(set) var syncRequired = false
    /// Zero-based index of the next sample to emit: how many samples this
    /// selection has emitted. The *timeline* slot is `nextSlotIndex` (R2-F1);
    /// neither is ever renumbered by exclusions or losses.
    public private(set) var emittedCount = 0
    /// R2-F1: the slot the next *observed* picture occupies, counted from the
    /// selection origin. Every observed picture — emitted or excluded — takes
    /// exactly one slot, so the compressed timeline preserves elapsed source
    /// time; pictures the parser never delivered are never counted here.
    public private(set) var nextSlotIndex = 0
    public private(set) var end = SelectionEnd.active
    /// `frame_num` of the last checked reference picture; nil until the origin IDR.
    public private(set) var prevRefFrameNum: Int?

    public init() {}

    /// True while no eligible output may flow: before the first eligible IDR, or after
    /// a known discontinuity until the next eligible IDR.
    public var awaitingSync: Bool { !originEstablished || syncRequired }

    /// The first eligible IDR opens the selection: the timeline starts here and the
    /// excluded lead-in before it is reported separately by the caller.
    mutating func establishOrigin() {
        if !originEstablished {
            // The origin IDR itself occupies slot 0; a later re-sync never
            // rewinds or renumbers the timeline (R2-F1).
            nextSlotIndex = 1
        }
        originEstablished = true
        syncRequired = false
        prevRefFrameNum = 0
    }

    /// R2-F1: the slot of the picture currently reaching selection, advancing the
    /// timeline by exactly one whole slot. Called only after the origin, so the
    /// excluded lead-in before it consumes nothing.
    mutating func consumeSlot() -> Int64 {
        let slot = Int64(nextSlotIndex)
        nextSlotIndex += 1
        return slot
    }

    /// A known loss was observed: dependent output stops until the next eligible IDR.
    mutating func markSyncRequired() {
        syncRequired = true
    }

    /// One picture's `frame_num` observation, modulo the active MaxFrameNum.
    mutating func observeFrameNum(_ actual: Int, maxFrameNum: Int, isIDR: Bool,
                                 isReference: Bool, gapsAllowed: Bool) -> FrameNumObservation {
        if isIDR {
            prevRefFrameNum = 0
            return .idrReset
        }
        guard isReference else { return .notApplicableNonReference }
        guard maxFrameNum > 0 else { return .discontinuity }
        guard let previous = prevRefFrameNum else {
            // Defensive: no reference seen yet (the caller establishes the origin with
            // an IDR first, so this should not occur). Take the value as found.
            prevRefFrameNum = actual
            return .accepted
        }
        let expected = (previous + 1) % maxFrameNum
        if actual == expected {
            prevRefFrameNum = actual
            return .accepted
        }
        prevRefFrameNum = actual
        return gapsAllowed ? .permittedGap : .discontinuity
    }

    mutating func noteEmitted() {
        emittedCount += 1
    }

    /// Ends the selection if it is still open; an already-set end is never overwritten.
    mutating func close(to newEnd: SelectionEnd) {
        guard case .active = end else { return }
        end = newEnd
    }
}
