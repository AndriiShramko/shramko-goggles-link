// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// A transport stall alone indicates POSSIBLE loss, never confirmed loss.
//
// Sampling the synthetic trace (Harness/h1/stall-04.json,
// SHA-256 b2e8510762d9e5e777a4dea8d3ebc9e154dc60e2dfe73ddf4b7b8fd56bf9f8d2)
// with check_stalls.py finds six clean sampled intervals overlapping one
// stall that the attribution classified as confirmed loss INSIDE the recording (loss-inside)
// although only the `stalls` counter rose: frames 2167–2271 and five wider samplings, all
// corresponding to consecutive source units, both watermarks at 2233, the attributed interval
// 2168–2266 strictly inside the clip.
//
// The scan below is a faithful Swift port of check_stalls.py: it resamples the trace with the
// same strides and reports every span whose first overlapping counter change is stalls-only and
// strictly inside — for each, `RecordingLossAttribution.evaluate` must say POSSIBLE loss
// (`.lost`), never confirmed interior loss (`.lostInside`). The conservative retention veto is
// unchanged: both verdicts withhold publication; only the classification (and with it the
// snapshot's `recordingIntegrity`) differs. Demonstrated loss — a shed, a reassembly drop, a
// framing loss — keeps its confirmed-interior classification.
import Foundation
import XCTest
@testable import GogglesLinkReceive

final class StallAttributionTests: XCTestCase {
    typealias A = RecordingLossAttribution

    // MARK: harness (the supplied trace, loaded byte-for-byte from the checked-in copy)

    private static func harnessFile(_ components: [String]) throws -> URL {
        var url = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
        for component in components { url.appendPathComponent(component) }
        guard FileManager.default.fileExists(atPath: url.path) else {
            throw CocoaError(.fileReadNoSuchFile)
        }
        return url
    }

    private struct Trace {
        let frames: [Int]
        let reports: [A.Report]
        let rawReports: [[String: Int]]
    }

    private func loadTrace() throws -> Trace {
        let url = try Self.harnessFile(["Harness", "h1", "stall-04.json"])
        let data = try Data(contentsOf: url)
        let object = try JSONSerialization.jsonObject(with: data) as? [String: Any]
        let frames = try XCTUnwrap(object?["frames"] as? [Int], "the trace carries its frame list")
        let raw = try XCTUnwrap(object?["reports"] as? [[String: Any]], "the trace carries its reports")
        var reports: [A.Report] = []
        var rawReports: [[String: Int]] = []
        for entry in raw {
            func int(_ key: String) -> Int { (entry[key] as? Int) ?? 0 }
            var tally = A.Tally()
            tally.writerDropped = int("dropped")
            tally.writerRefusedAfterError = int("refused_after_error")
            tally.protocolDropped = int("protocol_dropped")
            tally.framingSkippedBytes = int("framing_skipped_bytes")
            tally.framingErrors = int("framing_errors")
            tally.stalls = int("stalls")
            let written = int("written")
            reports.append(A.Report(written: written, accepted: max(int("accepted"), written),
                                    tally: tally))
            rawReports.append(["written": written, "accepted": int("accepted"),
                               "dropped": int("dropped"),
                               "refused_after_error": int("refused_after_error"),
                               "protocol_dropped": int("protocol_dropped"),
                               "framing_skipped_bytes": int("framing_skipped_bytes"),
                               "framing_errors": int("framing_errors"),
                               "stalls": int("stalls")])
        }
        return Trace(frames: frames, reports: reports, rawReports: rawReports)
    }

    /// The check_stalls.py scan, ported line for line: every sampled contiguous span whose
    /// first overlapping counter change is strictly inside it. The `stallsOnly` flag marks the
    /// spans where only the stalls counter rose.
    private func sampledInteriorChanges(_ trace: Trace) -> [(span: ClosedRange<Int>, stallsOnly: Bool)] {
        let keys = ["stalls", "dropped", "protocol_dropped", "refused_after_error",
                    "framing_skipped_bytes", "framing_errors"]
        var out: [(ClosedRange<Int>, Bool)] = []
        let frames = trace.frames
        var start = 0
        while start < frames.count - 1 {
            var end = start
            let limit = min(start + 901, frames.count)
            while end < limit {
                if frames[end] - frames[start] == end - start {
                    var previous = ["written": 0, "accepted": 0]
                    for key in keys { previous[key] = 0 }
                    for current in trace.rawReports {
                        let increases = keys.filter { (current[$0] ?? 0) > (previous[$0] ?? 0) }
                        let low = (previous["written"] ?? 0) - 65
                        let high = (current["accepted"] ?? 0) + 33
                        if !increases.isEmpty && low <= end + 1 && high >= start {
                            if low > start + 1 && high < end + 1 {
                                out.append(((start + 1)...(end + 1), increases == ["stalls"]))
                            }
                            break
                        }
                        if (current["written"] ?? 0) >= end + 67 { break }
                        previous = current
                    }
                }
                end += 13
            }
            start += 19
        }
        return out
    }

    // MARK: the supplied trace: six false confirmed-loss intervals

    /// The exact finding, as a permanent regression: check_stalls.py prints six
    /// sampled clean intervals (2167–2271, –2284, –2297, –2310, –2323, –2336) overlapping one
    /// stall where only the stalls counter rose and the attributed interval 2168–2266 lies
    /// strictly inside. A stall is a picture interruption with a re-subscription — possible
    /// loss — and possible loss is never confirmed interior loss.
    func testTheSuppliedTraceClassifiesStallOnlyIntervalsAsPossibleLoss() throws {
        let trace = try loadTrace()
        let sampled = sampledInteriorChanges(trace)
        let stallsOnly = sampled.filter { $0.stallsOnly }.map { $0.span }
        XCTAssertEqual(Set(stallsOnly), Set([2167...2271, 2167...2284, 2167...2297,
                                             2167...2310, 2167...2323, 2167...2336]),
                       "the ported scan finds exactly the six intervals check_stalls.py prints")
        for span in stallsOnly {
            let verdict = A.evaluate(span: span, reports: trace.reports,
                                     consumerShed: [], finalStatistics: true)
            guard case .lost(let why) = verdict else {
                XCTFail("span \(span): a stall-only change is possible loss, got \(verdict)")
                continue
            }
            XCTAssertTrue(why.contains("stall"), "span \(span): the reason names the stall: \(why)")
        }
        // The conservative veto is preserved: possible loss still withholds publication.
        for span in stallsOnly {
            let verdict = A.evaluate(span: span, reports: trace.reports,
                                     consumerShed: [], finalStatistics: true)
            XCTAssertNotEqual(verdict, .clean, "span \(span): a stall inside reach is never clean")
        }
    }

    // MARK: synthetic cases

    private func report(_ written: Int, _ accepted: Int? = nil, dropped: Int = 0,
                        protocolDropped: Int = 0, stalls: Int = 0) -> A.Report {
        var tally = A.Tally()
        tally.writerDropped = dropped
        tally.protocolDropped = protocolDropped
        tally.stalls = stalls
        return A.Report(written: written, accepted: accepted ?? written, tally: tally)
    }

    /// A stall whose whole attributed interval lies strictly inside the recording is possible
    /// loss (the interval says where the interruption CAN sit, not that a unit was lost there).
    func testAStallOnlyChangeStrictlyInsideIsPossibleLossNotConfirmed() {
        let verdict = A.evaluate(span: 100...300,
                                 reports: [report(200), report(200, stalls: 1)],
                                 consumerShed: [], finalStatistics: true)
        guard case .lost(let why) = verdict else {
            return XCTFail("a stall alone is possible loss, got \(verdict)")
        }
        XCTAssertTrue(why.contains("stall"), why)
    }

    /// The stall-only interruption with consecutive source units, in attribution terms: the
    /// written watermark stands still (both reports at 2233, exactly like the supplied trace:
    /// nothing was written between them) while the stalls counter rises — still only
    /// possible loss, and the interval 2168…2266 lies strictly inside the clip.
    func testAStallWithUnmovedWatermarksAndNoDemonstratedLossIsPossibleLoss() {
        let verdict = A.evaluate(span: 2167...2271,
                                 reports: [report(2233), report(2233, stalls: 1)],
                                 consumerShed: [], finalStatistics: true)
        guard case .lost = verdict else {
            return XCTFail("stalls-only between watermarks 2233 and 2233: got \(verdict)")
        }
    }

    /// A genuine interior shed stays CONFIRMED interior loss: independently demonstrated, exact
    /// position, strictly inside. The stall correction never weakens this classification.
    func testAGenuineInteriorShedStaysConfirmedInteriorLoss() {
        guard case .lostInside = A.evaluate(span: 100...300, reports: [],
                                            consumerShed: [150...160], finalStatistics: true) else {
            return XCTFail("an interior transfer-queue shed is confirmed interior loss")
        }
    }

    /// Demonstrated loss strictly inside stays confirmed, with or without a coincident stall.
    func testDemonstratedInteriorLossStaysConfirmedEvenWithAStall() {
        for (tag, reports) in [
            ("drop only", [report(200), report(210, dropped: 1)]),
            ("drop with stall", [report(200), report(210, dropped: 1, stalls: 1)]),
            ("reassembly only", [report(200), report(210, protocolDropped: 1)]),
        ] {
            guard case .lostInside = A.evaluate(span: 100...300, reports: reports,
                                                consumerShed: [], finalStatistics: true) else {
                XCTFail("\(tag): demonstrated interior loss stays confirmed")
                continue
            }
        }
    }

    /// A stall whose interval does not reach the recording taints nothing (unchanged), and one
    /// reaching an edge stays possible loss (unchanged).
    func testStallOutsideAndStallOverlappingAnEdgeKeepTheirExistingVerdicts() {
        XCTAssertEqual(A.evaluate(span: 100...300,
                                  reports: [report(10, stalls: 1), report(400)],
                                  consumerShed: [], finalStatistics: true), .clean,
                       "a stall long before the recording, covered afterwards, is clean")
        guard case .lost = A.evaluate(span: 300...420,
                                      reports: [report(400), report(410, stalls: 1)],
                                      consumerShed: [], finalStatistics: true) else {
            return XCTFail("a stall interval reaching past the end is possible loss")
        }
    }
}
