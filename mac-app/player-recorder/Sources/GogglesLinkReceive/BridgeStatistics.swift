// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
import Foundation

/// Statistics carried by gl_usb_bridge._emit_stats. A report must stand on its own:
/// inheriting a missing loss counter from an earlier report could hide a final drop.
struct BridgeStatistics {
    struct Invalid: Error {
        let reason: String
        init(_ reason: String) { self.reason = reason }
    }

    private static let required = ["units", "accepted", "dropped", "refused_after_error",
                                   "protocol_dropped", "framing_skipped_bytes", "framing_errors", "stalls"]
    private static let auxiliary = ["bytes", "write_timeouts", "dropped_at_close",
                                    "framing_resyncs", "handshakes"]
    private let counts: [String: Int]
    let report: RecordingLossAttribution.Report

    // JSONSerialization bridges both JSON booleans and whole-valued doubles to NSNumber.
    // An Int cast alone would silently accept false as a clean zero.
    static func counter(_ value: Any?) -> Int? {
        guard let number = value as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID(),
              !["f", "d"].contains(String(cString: number.objCType)),
              let count = number as? Int, count >= 0 else { return nil }
        return count
    }

    init(_ fields: [String: Any], previous: BridgeStatistics? = nil) throws {
        var values: [String: Int] = [:]
        for key in Self.required + Self.auxiliary {
            guard let value = fields[key] else {
                if Self.required.contains(key) || previous?.counts[key] != nil {
                    throw Invalid("its \(key) counter is missing")
                }
                continue
            }
            guard let count = Self.counter(value) else {
                throw Invalid("its \(key) field is not an integer in the nonnegative counter range")
            }
            if let old = previous?.counts[key], count < old {
                throw Invalid("its cumulative \(key) decreased from \(old) to \(count)")
            }
            values[key] = count
        }
        for key in ["output_failed", "write_bound_enforced", "confirmed"] {
            guard let value = fields[key] else { continue }
            guard let flag = value as? NSNumber, CFGetTypeID(flag) == CFBooleanGetTypeID() else {
                throw Invalid("its \(key) field is not a boolean")
            }
            if (key == "output_failed" && flag.boolValue) || (key == "write_bound_enforced" && !flag.boolValue) {
                throw Invalid("its \(key) flag indicates an unsafe writer")
            }
        }

        // All required keys were checked above. Bound positional arithmetic too.
        let written = values["units"]!, accepted = values["accepted"]!
        guard accepted >= written else {
            throw Invalid("its accepted count \(accepted) is below its written count \(written)")
        }
        guard accepted <= Int.max - RecordingLossAttribution.reassemblyWindow - 1 else {
            throw Invalid("its accepted count exceeds the loss interval range")
        }
        let outstanding = accepted - written
        let timeouts = values["write_timeouts"] ?? 0
        let abandoned = values["dropped_at_close"] ?? 0
        // A periodic sample may include the queue and the unit in the writer's hands.
        // Subtraction after bounds checks avoids overflow even for malformed counters.
        guard timeouts <= outstanding, abandoned <= outstanding - timeouts,
              outstanding - timeouts - abandoned <= ReceivePipeline.bridgeWriterQueueBound + 1 else {
            throw Invalid("its accepted, written and writer discard counts are inconsistent")
        }

        var tally = RecordingLossAttribution.Tally()
        tally.writerDropped = values["dropped"]!
        tally.writerRefusedAfterError = values["refused_after_error"]!
        tally.protocolDropped = values["protocol_dropped"]!
        tally.framingSkippedBytes = values["framing_skipped_bytes"]!
        tally.framingErrors = values["framing_errors"]!
        tally.stalls = values["stalls"]!
        counts = values
        report = .init(written: written, accepted: accepted, tally: tally)
    }

    /// The writer has joined. Queue-full drops precede acceptance. Only a write timeout
    /// before a header or a discard at close can explain an accepted but unwritten unit.
    /// Both are included in dropped. A transfer shed happens after writing and counts
    /// towards both delivered totals.
    func terminalDefect(delivered: Int, bytes: Int) -> String? {
        if report.written != delivered {
            return "they reported \(report.written) written unit(s) while \(delivered) frame(s) were delivered"
        }
        if let reported = counts["bytes"], reported != bytes {
            return "they reported \(reported) payload bytes while \(bytes) were delivered"
        }
        let discarded = report.accepted - report.written
        if discarded - (counts["write_timeouts"] ?? 0) != (counts["dropped_at_close"] ?? 0)
            || discarded > report.tally.writerDropped {
            return "its accepted count \(report.accepted) does not reconcile with \(report.written) written units and writer drops"
        }
        return nil
    }
}
