import Foundation

/// Decides whether transport loss can have fallen inside a recording, from positions in the
/// bridge's frame stream, never from when a report happened to arrive.
///
/// The bridge's statistics are cumulative counters with no record of where each loss occurred.
/// Comparing two such snapshots says only that something was lost between them; whether it was
/// before or after a recording boundary depends on where in the stream it happened. Every
/// statistics report therefore carries two watermarks:
///
/// - `written`: frames the bridge had completely written to stdout;
/// - `accepted`: frames it had accepted for writing (written, queued or being written).
///
/// The supervisor numbers frames as it reads them, so frame N on this side is the bridge's Nth
/// written frame. A loss the bridge counted between two reports lies, in stream order, between
/// `previous.written - 2 × window` and `current.accepted + window` (plus one frame of slack each
/// side):
///
/// - A unit shed by the writer, at its queue or on a write timeout, sits exactly between written
///   frames, inside those watermarks.
/// - A LiveView unit lost in reassembly is counted only when it is evicted from the reassembly
///   window (`reassemblyWindow` units). Up to that many later units can be accepted before the
///   count, and up to that many earlier units can still complete after it.
/// - RNDIS framing loss loses data inside the same window. A stall with re-subscription is, on
///   its own, only POSSIBLE loss: the picture stopped and was asked for
///   again; the units a stall actually cost are counted separately, as protocol drops.
///
/// The window is the bridge's reassembly bound. It assumes the goggles send a unit's datagrams
/// in sequence order, so reassembly reorders within that bound and no further.
///
/// A recording spans frames `s...e`:
/// - `s` holds the start code of its first admitted picture;
/// - `e` holds the position that confirmed the end of its last admitted picture.
///
/// It is clean only when both of these hold:
/// 1. No loss interval overlaps `s - 1 ... e`.
/// 2. The loss evidence is complete for it: a report with `written >= e + 2 × window + 2`
///    exists. By then every loss positioned at or before `e` has been counted. Alternatively, the
///    run has ended with the bridge's checked close, whose final statistics are the last word:
///    the close counts the units left unfinished behind a completed one, which would otherwise
///    be forgotten inside the window. The bridge reports at least every 32 written units, so a
///    covering report normally follows within that many units of the threshold.
///
/// Until then the verdict is `pending`. A cumulative delta that cannot be placed is never
/// guessed at.
public enum RecordingLossAttribution {
    /// The bridge's LiveView reassembly bound (`live_protocol.LiveProtocol._MAX_UNITS`).
    public static let reassemblyWindow = 32

    /// One bridge statistics report with its stream watermarks.
    public struct Report: Equatable, Sendable {
        public var written: Int
        public var accepted: Int
        public var tally: Tally
        /// Whether this report may serve as evidence at all. False when the
        /// report arrived after the bridge's end announcement (observable ordering), failed
        /// field-type or consistency validation (a string counter is not a zero; `accepted`
        /// below `written` is a contradiction, never clamped), or carries a written watermark
        /// the delivered frame stream never supported. An unusable report establishes no
        /// coverage, provides no terminal guarantee, and its untrusted contents are never
        /// reinterpreted as clean: evaluation stops at it as `pending`.
        public var usable: Bool
        public init(written: Int, accepted: Int, tally: Tally, usable: Bool = true) {
            self.written = written
            self.accepted = accepted
            self.tally = tally
            self.usable = usable
        }
        /// The state before the bridge wrote anything: nothing written, nothing lost.
        public static let origin = Report(written: 0, accepted: 0, tally: Tally())
    }

    /// The bridge-side loss counters a report carries. They count transport units, bytes and
    /// interruptions, never pictures.
    public struct Tally: Equatable, Sendable {
        public var writerDropped = 0
        public var writerRefusedAfterError = 0
        public var protocolDropped = 0
        public var framingSkippedBytes = 0
        public var framingErrors = 0
        public var stalls = 0
        public init() {}

        /// The counters that rose since `baseline`, described with their stage.
        public func increases(since baseline: Tally) -> [String] {
            var out: [String] = []
            func note(_ now: Int, _ then: Int, _ what: String) {
                if now > then { out.append("\(now - then) \(what)") }
            }
            note(writerDropped, baseline.writerDropped, "unit(s) shed by the bridge writer")
            note(writerRefusedAfterError, baseline.writerRefusedAfterError,
                 "unit(s) refused after a bridge output error")
            note(protocolDropped, baseline.protocolDropped, "unit(s) lost in LiveView reassembly")
            note(framingSkippedBytes, baseline.framingSkippedBytes, "byte(s) skipped by RNDIS framing")
            note(framingErrors, baseline.framingErrors, "RNDIS framing error(s)")
            note(stalls, baseline.stalls, "picture stall(s) with re-subscription")
            return out
        }

        /// True when a counter that DEMONSTRATES actual loss rose since `baseline`.
        /// A stall alone is not demonstrated loss: the picture stopped and was asked for
        /// again — possible loss, whose cost, when it had one, the bridge counts separately
        /// (units a stall left unfinished are abandoned into `protocolDropped`; sheds, refusals
        /// and framing loss carry their own counters). Only demonstrated loss may ever be
        /// classified as confirmed loss inside a recording.
        public func demonstratesLoss(since baseline: Tally) -> Bool {
            writerDropped > baseline.writerDropped
                || writerRefusedAfterError > baseline.writerRefusedAfterError
                || protocolDropped > baseline.protocolDropped
                || framingSkippedBytes > baseline.framingSkippedBytes
                || framingErrors > baseline.framingErrors
        }
    }

    public enum Verdict: Equatable, Sendable {
        /// No loss can have fallen inside the recording, and the evidence covers its end.
        case clean
        /// Loss lies inside the recording: a transfer-queue shed within it, or a DEMONSTRATED
        /// counted loss (a shed, a reassembly drop, a refusal, a framing loss — never a stall
        /// alone) whose whole interval lies strictly within it. The reason
        /// says what and where.
        case lostInside(String)
        /// Loss can have fallen inside the recording but its interval reaches past an edge, or
        /// it cannot be positioned, or it is a stall with re-subscription without demonstrated
        /// loss (possible loss, never confirmed): the margin is conservative. The reason says
        /// what and where.
        case lost(String)
        /// The evidence does not yet cover the recording's end.
        case pending
    }

    /// The frames a counted loss can occupy, given the report before it and the report
    /// that first included it.
    public static func lossInterval(previous: Report, current: Report) -> ClosedRange<Int> {
        let low = previous.written - 2 * reassemblyWindow - 1
        let high = max(low, current.accepted + reassemblyWindow + 1)
        return low...high
    }

    /// - Parameters:
    ///   - span: the recording's frames, `s...e` (see above).
    ///   - reports: the bridge's reports in arrival order (stderr is ordered).
    ///     `Report.origin` is assumed before the first. A report marked unusable
    ///     (bad ordering, field types, consistency, or an unsupported watermark) ends the
    ///     evidence: evaluation returns `.pending` from it on, preserving only coverage that
    ///     EARLIER valid reports had already established.
    ///   - consumerShed: frames the supervisor's own transfer queue shed. These are exact
    ///     positions.
    ///   - unpositionedLoss: loss that cannot be placed in the stream at all; it taints any
    ///     recording still undecided.
    ///   - finalStatistics: the run has ended and the bridge's checked close delivered USABLE
    ///     final statistics (the caller validated parse status, ordering, counter types,
    ///     consistency and watermark support), so no further loss can be reported.
    public static func evaluate(span: ClosedRange<Int>, reports: [Report],
                                consumerShed: [ClosedRange<Int>], unpositionedLoss: [String] = [],
                                finalStatistics: Bool) -> Verdict {
        let guarded = (span.lowerBound - 1)...span.upperBound
        let shedInside = consumerShed.reduce(0) { total, range in
            let low = max(range.lowerBound, span.lowerBound)
            let high = min(range.upperBound, span.upperBound)
            return total + max(0, high - low + 1)
        }
        if shedInside > 0 {
            return .lostInside("\(shedInside) unit(s) shed by the transfer queue inside the recording "
                + "(frames \(span.lowerBound)…\(span.upperBound))")
        }
        if !unpositionedLoss.isEmpty {
            return .lost(unpositionedLoss.joined(separator: ", "))
        }
        var previous = Report.origin
        for report in reports {
            guard report.usable else {
                // Untrusted evidence ends every coverage and terminal guarantee from here on.
                // Coverage legitimately established by EARLIER valid
                // reports already returned `.clean` above and is preserved; what remains
                // undecided stays pending — an invalid report is never laundered into a
                // clean verdict, and its untrusted counters are never attributed either.
                return .pending
            }
            let increases = report.tally.increases(since: previous.tally)
            if !increases.isEmpty {
                let interval = lossInterval(previous: previous, current: report)
                // A stall alone indicates POSSIBLE loss, never confirmed loss:
                // only a demonstrated loss (a shed, a reassembly drop, a refusal, a
                // framing loss) whose whole interval lies strictly inside the recording is
                // loss inside it. The conservative veto is unchanged: a stalls-only interval
                // that reaches the recording still returns `.lost` and still withholds.
                if report.tally.demonstratesLoss(since: previous.tally),
                   interval.lowerBound > span.lowerBound, interval.upperBound < span.upperBound {
                    return .lostInside(increases.joined(separator: ", ")
                        + " between stream frames \(interval.lowerBound) and \(interval.upperBound), "
                        + "inside the recording (frames \(span.lowerBound)…\(span.upperBound))")
                }
                if interval.overlaps(guarded) {
                    return .lost(increases.joined(separator: ", ")
                        + " between stream frames \(max(0, interval.lowerBound)) and "
                        + "\(interval.upperBound), which overlaps the recording "
                        + "(frames \(span.lowerBound)…\(span.upperBound))")
                }
            }
            if report.written >= span.upperBound + 2 * reassemblyWindow + 2 { return .clean }
            previous = report
        }
        return finalStatistics ? .clean : .pending
    }
}
