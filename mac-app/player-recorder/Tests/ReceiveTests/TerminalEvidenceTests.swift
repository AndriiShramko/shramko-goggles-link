// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Missing, stale, inconsistent or unreadable terminal statistics must
// never permit a verified recording.
//
// Reproduced with a producer
// (Harness/boundary.py, byte-identical copy): three substitute bridges each delivered 11
// complete transport units and 48 pictures, then a valid stop announcement and a normal pipe
// closure — and each was incorrectly reported as a verified successful save, exit 0, span
// 1–11, bridgeUnits 0:
//
//   onlyEnd  — no statistics at all (only the `ended` announcement);
//   stale    — a single report at zero, emitted before any video was delivered;
//   badStats — an unreadable final statistics line carrying a drop indication.
//
// A valid end announcement or a clean process exit is not a substitute for usable terminal
// statistics. When the recording's verification depends on the session's closure, the
// terminal counters and watermarks must be consistent with the delivered frame stream
// (including accounted sheds); otherwise the outcome is evidence-unavailable: the recording
// is retained unpublished, never Saved. A recording whose coverage was independently
// established before a later failure keeps its verified decision (the preserved-verdict rule), and a run
// reports its recording and session outcomes separately.
//
// Device-free simulation; no hardware, no network.
import Foundation
import XCTest
import GogglesLinkPlayback
import GogglesLinkPlayer
@testable import GogglesLinkReceive

final class TerminalEvidenceTests: XCTestCase {
    private var scratches: [URL] = []

    override func tearDown() {
        defer { super.tearDown() }
        scratches.forEach(TerminalCleanup.removeRig)
        scratches.removeAll()
    }

    private func rig(tag: String, case name: String) throws -> TerminalIntegritySupport.BoundaryRig {
        let rig = try TerminalIntegritySupport.boundaryRig(tag: tag, case: name)
        scratches.append(rig.dir)
        return rig
    }

    private func fake(_ tag: String, body: String,
                      fixture: String = "a_idr_start.h264") throws -> TerminalIntegritySupport.FakeRig {
        let rig = try TerminalIntegritySupport.fakeRig(tag, body: body, fixture: fixture)
        scratches.append(rig.dir)
        return rig
    }

    private func waitMarker(_ rig: TerminalIntegritySupport.BoundaryRig, _ name: String,
                            timeout: TimeInterval = 15) -> Bool {
        let deadline = Date(timeIntervalSinceNow: timeout)
        while Date() < deadline {
            if rig.markerExists(name) { return true }
            Thread.sleep(forTimeInterval: 0.005)
        }
        return false
    }

    /// Runs one of the whole-session substitute bridges to its terminal result:
    /// the producer delivers the complete fixture, the test stops the session, the producer
    /// answers the SIGINT in the case's own way.
    private func runWholeSessionStop(_ name: String,
                                     configure: (ReceivePipeline) -> Void = { _ in }
    ) throws -> (ReceiveSnapshot, TerminalIntegritySupport.BoundaryRig) {
        let rig = try rig(tag: name, case: name)
        let p = TerminalIntegritySupport.pipeline(script: rig.script, record: rig.record,
                                                  configure: configure)
        try p.start()
        XCTAssertTrue(waitMarker(rig, "sent"), "\(name): the producer delivered the fixture")
        _ = TerminalIntegritySupport.waitFor(p, timeout: 10) { $0.recordingPicturesSeen >= 46 }
        p.stop()
        let snap = TerminalIntegritySupport.runToEnd(p)
        return (snap, rig)
    }

    /// The shared disposition every unusable-evidence case must produce: an
    /// evidence-unavailable recording, retained unpublished (never Saved, never claimed as a
    /// verified prefix), exit 1, with the session's own classification kept separate.
    private func assertEvidenceUnavailable(_ snap: ReceiveSnapshot, dir: URL, record: URL,
                                           reasonPhrase: String,
                                           file: StaticString = #filePath, line: UInt = #line) {
        XCTAssertEqual(snap.recordingIntegrity, .evidenceUnavailable,
                       "unsupported verification is evidence-unavailable", file: file, line: line)
        guard case .failed(let reason, let retained?) = snap.recordingOutcome else {
            XCTFail("expected the recording retained unpublished, got \(snap.recordingOutcome)",
                    file: file, line: line)
            return
        }
        XCTAssertTrue(reason.contains(reasonPhrase), "reason: \(reason)", file: file, line: line)
        XCTAssertTrue(retained.contains(".unpublished-"), retained, file: file, line: line)
        XCTAssertTrue(FileManager.default.fileExists(atPath: retained), file: file, line: line)
        XCTAssertFalse(FileManager.default.fileExists(atPath: record.path),
                       "never published under the requested name", file: file, line: line)
        let incomplete = ((try? FileManager.default.contentsOfDirectory(atPath: dir.path)) ?? [])
            .filter { $0.contains(".incomplete-") }
        XCTAssertEqual(incomplete, [],
                       "never claimed as a verified prefix either", file: file, line: line)
        XCTAssertEqual(snap.exitCode, 1, file: file, line: line)
    }

    // MARK: the finding — substitute bridges that never delivered usable statistics

    /// The control for this finding: a valid terminal report whose watermarks match
    /// the delivered stream, and a normal close. The recording's integrity is verified — the
    /// corrections below must never starve a truthful bridge of its verdict. (The tail
    /// picture's own disposition is the subject of the live-end tail tests, asserted there.)
    func testAValidTerminalReportWithANormalCloseSupportsVerification() throws {
        let (snap, _) = try runWholeSessionStop("whole")
        XCTAssertEqual(snap.bridgeUnits, 11, "the terminal report's own watermark")
        XCTAssertEqual(snap.recordingIntegrity, .verified,
                       "usable terminal statistics support the verdict")
        XCTAssertNil(snap.recordingTransportLoss)
        XCTAssertEqual(snap.bridgeEndReason, "stop_requested")
        XCTAssertEqual(snap.bridgeExitCode, 0)
        XCTAssertNil(snap.failureReason, snap.failureReason ?? "none")
    }

    /// onlyEnd: no statistics at all — only the `ended` announcement and a clean exit. The
    /// announcement is not evidence: without counters covering the delivered stream, loss
    /// inside the recording cannot be ruled out.
    func testMissingTerminalStatisticsNeverVerifyTheRecording() throws {
        let (snap, rig) = try runWholeSessionStop("onlyEnd")
        XCTAssertEqual(snap.bridgeUnits, 0, "no statistics ever arrived")
        XCTAssertEqual(snap.bridgeEndReason, "stop_requested",
                       "a valid end announcement was delivered — and is not a substitute")
        XCTAssertEqual(snap.bridgeExitCode, 0)
        assertEvidenceUnavailable(snap, dir: rig.dir, record: rig.record, reasonPhrase: "final statistics")
    }

    /// stale: a single report at zero, emitted before any video was delivered. Its watermarks
    /// never reach the delivered stream, so it cannot decide anything about it.
    func testAStaleTerminalReportNeverVerifiesTheRecording() throws {
        let (snap, rig) = try runWholeSessionStop("stale")
        XCTAssertEqual(snap.bridgeUnits, 0, "the only report predates the delivery")
        assertEvidenceUnavailable(snap, dir: rig.dir, record: rig.record, reasonPhrase: "final statistics")
    }

    /// badStats: an unreadable final statistics line (malformed JSON carrying a drop
    /// indication). An unreadable report is not a report: the drop indication it carried can
    /// never be ruled out.
    func testAnUnreadableTerminalReportNeverVerifiesTheRecording() throws {
        let (snap, rig) = try runWholeSessionStop("badStats")
        XCTAssertEqual(snap.bridgeUnits, 0, "the malformed line was never parsed as statistics")
        assertEvidenceUnavailable(snap, dir: rig.dir, record: rig.record, reasonPhrase: "final statistics")
    }

    /// Inconsistent terminal counters: the bridge's final report contradicts the frame stream
    /// the supervisor actually deframed (under- and over-reporting). Neither may verify.
    func testInconsistentTerminalCountersNeverVerifyTheRecording() throws {
        for (tag, units) in [("under", 5), ("over", 20)] {
            let rig = try fake("inconsistent-\(tag)", body: """
            for i in range(0, len(raw), 4096):
                put(raw[i:i+4096])
            ev('stats', units=\(units), accepted=\(units), dropped=0, protocol_dropped=0,
               refused_after_error=0, framing_skipped_bytes=0, framing_errors=0, stalls=0)
            ev('ended', reason='duration', code=0)
            """)
            let p = TerminalIntegritySupport.pipeline(script: rig.script, record: rig.record)
            let snap = try ReceiveTestSupport.run(p)
            assertEvidenceUnavailable(snap, dir: rig.dir, record: rig.record, reasonPhrase: "final statistics")
        }
    }

    /// An actual SIGINT child termination (the `death` case: the producer restores
    /// the default handler and dies on the very signal of the requested stop). The stop itself
    /// is classified as requested — but with no announcement and no statistics the recording
    /// stays unverified and retained.
    func testAnActualSIGINTTerminationLeavesTheRecordingUnverified() throws {
        let (snap, rig) = try runWholeSessionStop("death")
        XCTAssertNil(snap.bridgeEndReason, "the child died on the signal: no announcement")
        XCTAssertNil(snap.failureReason,
                     "a death by the very SIGINT of a requested stop is not a bridge failure: "
                     + "\(snap.failureReason ?? "none")")
        assertEvidenceUnavailable(snap, dir: rig.dir, record: rig.record, reasonPhrase: "final statistics")
    }

    /// A positive stop answered by a terminal transport failure — after the producer delivered
    /// everything with truthful final statistics (the `prefix` case). The failure
    /// is reported, the run fails, and the recording keeps its VERIFIED contiguous prefix as
    /// explicitly incomplete (the incomplete-prefix policy): the usable statistics established the prefix's
    /// coverage, so this is not an evidence-unavailable retention. Where prefix coverage
    /// cannot be established (no usable statistics), the retention is unverified instead —
    /// the dispositions the two tests above and below pin.
    func testAFinalTransportFailureWithUsableStatisticsRetainsTheVerifiedPrefix() throws {
        let (snap, rig) = try runWholeSessionStop("prefix")
        XCTAssertTrue(snap.failureReason?.contains("transport failed") == true,
                      "the session failure is reported: \(snap.failureReason ?? "nil")")
        XCTAssertEqual(snap.recordingIntervalEnd, "failure")
        XCTAssertEqual(snap.recordingIntegrity, .verified,
                       "the prefix's coverage was established by usable statistics")
        guard case .publishedIncomplete(let path, _) = snap.recordingOutcome else {
            return XCTFail("expected the verified prefix retained as incomplete, "
                + "got \(snap.recordingOutcome)")
        }
        XCTAssertTrue(path.contains(".incomplete-"), path)
        XCTAssertTrue(FileManager.default.fileExists(atPath: path))
        XCTAssertFalse(FileManager.default.fileExists(atPath: rig.record.path),
                       "never published under the requested name")
        XCTAssertEqual(snap.exitCode, 1, "the failed session is never a complete success")
    }

    /// A corrupt frame after an otherwise positive stop stays a terminal protocol failure,
    /// never a clean end (the `badFrame` shape).
    func testACorruptFrameAfterAPositiveStopIsAFailure() throws {
        let (snap, rig) = try runWholeSessionStop("badFrame")
        XCTAssertEqual(snap.exitCode, 1)
        XCTAssertTrue(snap.failureReason?.contains("frame") == true,
                      "the framing failure is reported: \(snap.failureReason ?? "nil")")
        XCTAssertFalse(FileManager.default.fileExists(atPath: rig.record.path),
                       "never published under the requested name")
        if case .published = snap.recordingOutcome {
            XCTFail("a corrupt frame stream never publishes a complete recording")
        }
    }

    // MARK: preserved verdicts (the preserved-verdict rule and the established evidence paths)

    /// A recording whose coverage was independently established before a later transport
    /// failure keeps its verified decision; the session's failure is reported separately
    /// (the `postFailure` case; the preserved-verdict rule).
    func testAPreviouslyVerifiedRecordingSurvivesALaterTransportFailure() throws {
        let rig = try rig(tag: "postFailure", case: "postFailure")
        let p = TerminalIntegritySupport.pipeline(script: rig.script, record: rig.record,
                                                  playback: true)
        try p.start()
        XCTAssertTrue(waitMarker(rig, "sent"))
        _ = TerminalIntegritySupport.waitFor(p, timeout: 10) { $0.recordingPicturesSeen >= 23 }
        p.finishRecording()
        try rig.signal("go")
        _ = TerminalIntegritySupport.waitFor(p, timeout: 20) { $0.recordingVerificationPending }
        try rig.signal("report")
        let done = TerminalIntegritySupport.waitFor(p, timeout: 20) { $0.recordingOutcome != .none }
        XCTAssertEqual(done.recordingOutcome, .published(path: rig.record.path),
                       "the coverage was established: verified while the session was healthy")
        XCTAssertEqual(done.recordingIntegrity, .verified)
        try rig.signal("done")
        let snap = TerminalIntegritySupport.runToEnd(p)
        XCTAssertTrue(snap.failureReason?.contains("transport failed") == true,
                      "the later failure is reported: \(snap.failureReason ?? "nil")")
        XCTAssertEqual(snap.exitCode, 1, "the session failed — reported separately")
        XCTAssertEqual(snap.recordingOutcome, .published(path: rig.record.path),
                       "the verified recording keeps its decision")
        XCTAssertEqual(snap.recordingIntegrity, .verified)
        XCTAssertTrue(FileManager.default.fileExists(atPath: rig.record.path))
    }

    /// Delayed loss with valid evidence: a loss first reported after the individual stop,
    /// positioned by its watermarks inside the clip's reach, still withholds it (the
    /// `late` case; the established position-not-arrival rule).
    func testDelayedLossWithValidEvidenceStillWithholdsTheClip() throws {
        let rig = try rig(tag: "late", case: "late")
        let p = TerminalIntegritySupport.pipeline(script: rig.script, record: rig.record,
                                                  playback: true)
        try p.start()
        XCTAssertTrue(waitMarker(rig, "sent"))
        _ = TerminalIntegritySupport.waitFor(p, timeout: 10) { $0.recordingPicturesSeen >= 23 }
        p.finishRecording()
        try rig.signal("go")
        _ = TerminalIntegritySupport.waitFor(p, timeout: 20) { $0.recordingVerificationPending }
        try rig.signal("report")
        let done = TerminalIntegritySupport.waitFor(p, timeout: 20) { $0.recordingOutcome != .none }
        guard case .failed(let reason, let retained?) = done.recordingOutcome else {
            return XCTFail("the delayed loss withholds the clip, got \(done.recordingOutcome)")
        }
        XCTAssertTrue(reason.contains("shed by the bridge writer"), reason)
        XCTAssertTrue(retained.contains(".unpublished-"), retained)
        XCTAssertEqual(done.recordingIntegrity, .lossPossible,
                       "a 6-frame span: the interval reaches an edge")
        try rig.signal("done")
        XCTAssertEqual(TerminalIntegritySupport.runToEnd(p).exitCode, 1)
    }

    /// Evidence that never covers the clip's end times out to an unverified retention (the
    /// `uncovered` case; the established liveness bound with a truthful outcome).
    func testEvidenceThatNeverCoversTheEndTimesOutToUnverified() throws {
        let rig = try rig(tag: "uncovered", case: "uncovered")
        let p = TerminalIntegritySupport.pipeline(script: rig.script, record: rig.record,
                                                  playback: true) {
            $0.recordingEvidenceWaitMillis = 400
        }
        try p.start()
        XCTAssertTrue(waitMarker(rig, "sent"))
        _ = TerminalIntegritySupport.waitFor(p, timeout: 10) { $0.recordingPicturesSeen >= 23 }
        p.finishRecording()
        try rig.signal("go")
        try rig.signal("report")
        let done = TerminalIntegritySupport.waitFor(p, timeout: 20) { $0.recordingOutcome != .none }
        guard case .failed(let reason, let retained?) = done.recordingOutcome else {
            return XCTFail("uncovered evidence retains the clip unverified, "
                + "got \(done.recordingOutcome)")
        }
        XCTAssertTrue(reason.contains("did not cover the end of the recording"), reason)
        XCTAssertTrue(retained.contains(".unpublished-"), retained)
        XCTAssertEqual(done.recordingIntegrity, .evidenceUnavailable)
        try rig.signal("done")
        XCTAssertEqual(TerminalIntegritySupport.runToEnd(p).exitCode, 1)
    }

    /// Accounted sheds stay consistent with the terminal statistics, and genuine interior
    /// sheds keep vetoing publication as confirmed interior loss.
    func testAccountedShedsAreDeliveredFramesAndStayAttributed() throws {
        // Queue level: the established accounting semantics, per category.
        let queue = UnitTransferQueue(bound: 2, maxBytes: 64 << 20)
        for index in 1...5 { queue.push(Data([UInt8(index)])) }
        XCTAssertEqual(queue.droppedUnits, 3, "transfer sheds: the queue shed its oldest three")
        XCTAssertEqual(queue.shedFrames, [1...3], "the sheds are accounted at exact positions")
        XCTAssertEqual(queue.framesDelivered, 5,
                       "deframed units offered to the queue, shed or not")
        queue.end()
        queue.push(Data([6]))
        XCTAssertEqual(queue.refusedAfterEndUnits, 1,
                       "refused pushes: offered after the end, counted, never queued")
        XCTAssertEqual(queue.framesDelivered, 6,
                       "even the refused push was offered and numbered")
        var kept: [Data] = []
        while let unit = queue.pop(milliseconds: 0) { kept.append(unit) }
        XCTAssertEqual(kept, [Data([4]), Data([5])], "the surviving frames are intact")
        guard case .lostInside = RecordingLossAttribution.evaluate(
            span: 1...5, reports: [], consumerShed: [1...3], finalStatistics: true) else {
            return XCTFail("an accounted shed inside the recording is confirmed interior loss")
        }

        try checkAnchoredShed(count: 128)
    }

    func testMatchingTerminalWatermarkWithoutShedsPublishes() throws {
        try checkAnchoredShed(count: 0)
    }

    /// The streaming callback runs synchronously on the consumer after it admits frame 1.
    /// Hold it there until the supervisor reports exit (stdout completely deframed). The
    /// single queue slot then contains exactly the confirming tail. No pacing assumptions.
    private func checkAnchoredShed(count: Int) throws {
        let rig = try fake("anchored-\(count)", body: """
        put(raw[:23990])
        wait('acquired', 15)
        assert (HERE / 'acquired').exists()
        for _ in range(\(count)):
            put(raw[:128])
        put(raw[23990:] + bytes.fromhex('0000000109f0') + raw[:8])
        stats()
        ev('ended', reason='duration', code=0)
        """)
        let acquired = DispatchSemaphore(value: 0)
        let resume = DispatchSemaphore(value: 0)
        let p = TerminalIntegritySupport.pipeline(script: rig.script, record: rig.record,
                                                  configure: { $0.transferQueueBound = 1 },
                                                  onEvent: { event in
            if case .state(.streaming, _) = event {
                acquired.signal()
                XCTAssertEqual(resume.wait(timeout: .now() + 20), .success)
            }
        })
        try p.start()
        defer {
            if p.snapshot.exitCode == nil {
                p.cancel()
                resume.signal()
                _ = TerminalIntegritySupport.runToEnd(p)
            }
        }
        guard acquired.wait(timeout: .now() + 10) == .success else {
            return XCTFail("the first unit was never acquired")
        }
        try Data().write(to: rig.dir.appendingPathComponent("acquired"))
        let drained = TerminalIntegritySupport.waitFor(p, timeout: 10) { $0.bridgeExitCode != nil }
        XCTAssertEqual(drained.bridgeExitCode, 0)
        resume.signal()
        let snap = TerminalIntegritySupport.runToEnd(p)
        let last = count + 2
        let mirror = Mirror(reflecting: p)
        let queue = try XCTUnwrap(mirror.descendant("bridgeQueue") as? UnitTransferQueue)
        XCTAssertEqual(queue.framesDelivered, last)
        XCTAssertEqual(snap.bridgeUnits, last)
        XCTAssertEqual(snap.transferDropped, count)
        XCTAssertEqual(snap.transferRefusedAfterEnd, 0)
        XCTAssertEqual(snap.bridgeDropped, 0)
        XCTAssertEqual(snap.picturesDecoded, 0)
        XCTAssertEqual(snap.picturesWritten, 48)
        XCTAssertEqual(snap.transferPendingAtEnd, 0)
        XCTAssertNil(snap.bridgeTerminalStatsDefect)
        XCTAssertEqual(mirror.descendant("evidenceFinalStatistics") as? Bool, true)
        let span = try XCTUnwrap(snap.recordingFrameSpan)
        XCTAssertEqual(span, 1...last)
        print("Anchored span \(span), delivered \(last), sheds \(queue.shedFrames), integrity \(snap.recordingIntegrity)")
        if count == 0 {
            XCTAssertEqual(queue.shedFrames, [])
            XCTAssertEqual(snap.recordingOutcome, .published(path: rig.record.path))
            XCTAssertEqual(snap.recordingIntegrity, .verified)
            XCTAssertEqual(snap.exitCode, 0)
            return
        }
        XCTAssertEqual(queue.shedFrames, [2...(last - 1)])
        XCTAssertTrue(queue.shedFrames.contains { span.overlaps($0) })
        // The strong interior-loss assertion: positioned sheds inside the recording are
        // confirmed interior loss and veto publication under any name.
        XCTAssertEqual(snap.recordingIntegrity, .lossInside)
        guard case .failed(let reason, let retained?) = snap.recordingOutcome else {
            return XCTFail("expected the recording withheld and retained, got \(snap.recordingOutcome)")
        }
        XCTAssertTrue(reason.contains("shed by the transfer queue"), reason)
        XCTAssertTrue(retained.contains(".unpublished-"), retained)
        XCTAssertTrue(FileManager.default.fileExists(atPath: retained))
        XCTAssertFalse(FileManager.default.fileExists(atPath: rig.record.path),
                       "never published under the requested name")
        let incomplete = ((try? FileManager.default.contentsOfDirectory(atPath: rig.dir.path)) ?? [])
            .filter { $0.contains(".incomplete-") }
        XCTAssertEqual(incomplete, [], "never claimed as a verified prefix either")
        XCTAssertEqual(snap.exitCode, 1, snap.failureReason ?? "none")
    }
}
