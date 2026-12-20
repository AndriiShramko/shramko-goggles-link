// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Terminal-evidence validation on the observable evidence itself.
//
// Terminal evidence is isolated from video completeness with a dedicated
// producer (Harness/producer.py, byte-identical copy of the diagnostic): every case
// streams the SAME 12-unit deliver — 11 frames of the A fixture plus a positively delimited
// tail (the next access unit's delimiter, terminated by the following parameter set's start)
// — so the recording always holds 48 pictures matching the reference, and ONLY the terminal
// stderr evidence varies. Before this validation was added, five invalid evidence shapes still
// produced published, verified, exit-zero recordings:
//
//   prior_bad — valid periodic statistics, then a MALFORMED replacement final report
//               (carrying a drop) before `ended`: the earlier statistics incorrectly survived;
//   after     — the only statistics report follows the `ended` announcement;
//   less      — accepted 11 below written 12 (the clamp laundered the contradiction);
//   type      — protocol_dropped supplied as the string "1" (read as an inherited zero);
//   over      — 78 reported written/accepted for 12 deframed units (reaching the independent
//               coverage threshold through an unsupported watermark).
//
// All five must produce evidence-unavailable, retained unpublished, exit 1, with a truthful
// `bridgeTerminalStatsDefect`; no earlier report in these cases independently covers the
// final recorded picture. The ordered valid report still publishes, the missing-statistics
// rejection and the terminal-stall (loss-possible) classification are preserved as controls.
// The `recovery` producer (Harness/sequence.py) pins the preserved-verdict rule against a later
// PLAYBACK failure: a clip whose coverage was established mid-session keeps its verified
// decision while the session failure is reported separately.
//
// Adaptation note: producer.py reads CASE / GL_SIM_CTRL /
// GL_SIM_FIXTURE from its environment; the tests pin that environment through a generated
// wrapper script and run the producer byte-identically via runpy. The original
// probes drove the gl-receive CLI; these regressions drive the same ReceivePipeline in
// process for full snapshot assertions (the CLI path is covered by
// SplitBridgeDurationExpiryTests). Failure conditions are unchanged.
import Foundation
import XCTest
import GogglesLinkPlayback
import GogglesLinkPlayer
@testable import GogglesLinkReceive

final class TerminalEvidenceValidationTests: XCTestCase {
    private var scratches: [URL] = []

    override func tearDown() {
        defer { super.tearDown() }
        scratches.forEach(TerminalCleanup.removeRig)
        scratches.removeAll()
    }

    private func producerRig(tag: String, case name: String) throws
        -> TerminalIntegritySupport.ProducerRig {
        let rig = try TerminalIntegritySupport.producerRig(tag: tag, case: name)
        scratches.append(rig.dir)
        return rig
    }

    private func runProducer(case name: String) throws
        -> (ReceiveSnapshot, TerminalIntegritySupport.ProducerRig) {
        let rig = try producerRig(tag: name, case: name)
        let p = TerminalIntegritySupport.pipeline(script: rig.script, record: rig.record)
        let snap = try ReceiveTestSupport.run(p, timeout: 60)
        return (snap, rig)
    }

    /// Asserts the media truth shared by every producer case: the delivered stream is the
    /// complete, confirmed 48-picture fixture — the defect (or its correction) is about the
    /// EVIDENCE, never about damaged media. Strict decode + per-frame reference comparison
    /// run when ffmpeg is available; unavailability fails loudly, never silently.
    private func assertCompleteMedia(_ snap: ReceiveSnapshot,
                                     file: StaticString = #filePath, line: UInt = #line) throws {
        XCTAssertEqual(snap.picturesWritten, 48, file: file, line: line)
        XCTAssertEqual(snap.recordingCutoffWithheldPictures, 0,
                       "the positively delimited tail confirms every picture",
                       file: file, line: line)
        guard let evidence = try TerminalIntegritySupport.evidence(forSnapshot: snap) else {
            return XCTFail("ffmpeg is not available on this machine: the decoded-frame "
                + "comparison could NOT be executed", file: file, line: line)
        }
        let reference = try XCTUnwrap(TerminalIntegritySupport.referenceFrames(),
                                      file: file, line: line)
        XCTAssertTrue(evidence.strictDecodeSucceeded,
                      "strict decoding must succeed: \(evidence.errors)", file: file, line: line)
        XCTAssertEqual(evidence.frameMD5s.count, 48, file: file, line: line)
        XCTAssertEqual(evidence.matchingPrefix(reference), 48, file: file, line: line)
    }

    // MARK: the five demonstrated false-success cases

    /// The five invalid terminal-evidence shapes, each asserted automatically on outcome,
    /// classification, exit status, retention, truthful defect wording and media integrity.
    func testTheFiveInvalidTerminalEvidenceShapesAreRejected() throws {
        let cases: [(String, String)] = [
            ("prior_bad", "unreadable event line"),
            ("after", "after the bridge's end announcement"),
            ("less", "below its written count"),
            ("type", "not an integer"),
            ("over", "frame(s) were delivered"),
        ]
        for (name, defectPhrase) in cases {
            let (snap, rig) = try runProducer(case: name)
            // The invalid evidence never verifies the recording.
            XCTAssertEqual(snap.recordingIntegrity, .evidenceUnavailable,
                           "\(name): unsupported verification is evidence-unavailable")
            guard case .failed(let reason, let retained?) = snap.recordingOutcome else {
                XCTFail("\(name): expected the recording retained unpublished, "
                    + "got \(snap.recordingOutcome)")
                continue
            }
            XCTAssertTrue(reason.contains("final statistics"), "\(name): \(reason)")
            XCTAssertTrue(retained.contains(".unpublished-"), "\(name): \(retained)")
            XCTAssertTrue(FileManager.default.fileExists(atPath: retained), name)
            XCTAssertFalse(FileManager.default.fileExists(atPath: rig.record.path),
                           "\(name): never published under the requested name")
            let incomplete = ((try? FileManager.default.contentsOfDirectory(atPath: rig.dir.path)) ?? [])
                .filter { $0.contains(".incomplete-") }
            XCTAssertEqual(incomplete, [],
                           "\(name): never claimed as a verified prefix either")
            XCTAssertEqual(snap.exitCode, 1, "\(name): \(snap.failureReason ?? "none")")
            // The rejection is truthful and specific — observable in the snapshot.
            let defect = try XCTUnwrap(snap.bridgeTerminalStatsDefect,
                                       "\(name): the rejection names its cause")
            XCTAssertTrue(defect.contains(defectPhrase), "\(name): \(defect)")
            // The media itself is complete: only the evidence was invalid.
            try assertCompleteMedia(snap)
            XCTAssertNil(snap.pictureAccountingMismatch, name)
        }
    }

    /// prior_bad in detail: the valid periodic report (units 12, matching the delivered
    /// frames) must NOT survive as terminal evidence when an unreadable line followed it —
    /// that line could have been the final report (it carried a drop indication).
    func testAPriorValidReportDoesNotSurviveAnUnreadableReplacement() throws {
        let (snap, _) = try runProducer(case: "prior_bad")
        XCTAssertEqual(snap.bridgeUnits, 12, "the valid periodic report was parsed")
        XCTAssertEqual(snap.recordingIntegrity, .evidenceUnavailable)
        let defect = try XCTUnwrap(snap.bridgeTerminalStatsDefect)
        XCTAssertTrue(defect.contains("1 unreadable event line"), defect)
        XCTAssertTrue(defect.contains("cannot be trusted"), defect)
    }

    /// over in detail: the unsupported watermark must not reach the independent coverage
    /// threshold — an earlier implementation returned clean through `written(78) >= end + 2W + 2`
    /// before ever consulting the terminal statistics.
    func testAnUnsupportedWatermarkEstablishesNoCoverage() throws {
        let (snap, _) = try runProducer(case: "over")
        XCTAssertEqual(snap.bridgeUnits, 78, "the lying watermark is reported as received")
        XCTAssertEqual(snap.recordingFrameSpan, 1...12, "the span the decision needed")
        XCTAssertEqual(snap.recordingIntegrity, .evidenceUnavailable)
        let defect = try XCTUnwrap(snap.bridgeTerminalStatsDefect)
        XCTAssertTrue(defect.contains("78"), defect)
        XCTAssertTrue(defect.contains("12"), defect)
    }

    /// Same confirmed media as the CLI probes. Change only the final report.
    func testMalformedCountersCannotVerifyOrReplaceEarlierStatistics() throws {
        let changes = [
            "report.update(protocol_dropped=False)",
            "report.update(accepted=78)",
            "report.update(bytes=len(raw))",
            "report.update(accepted=13, dropped=1)", // queue rejection is before acceptance
            "report.update(write_timeouts=1, dropped=1)",
            "report.update(dropped_at_close=1, accepted=13)",
            "report.update(stalls=-1)",
            "report.update(units=12.0)",
            "del report['accepted']",
            "del report['protocol_dropped']",
            "report.update(output_failed=True)",
        ]
        for (index, change) in changes.enumerated() {
            let rig = try TerminalIntegritySupport.fakeRig("invalid-\(index)", body: """
            for i in range(0,len(raw),4096):
                put(raw[i:i+4096])
            put(bytes.fromhex('0000000109f0') + raw[:8])
            stats()
            ev('state', state='stopped')
            report = dict(units=n, accepted=n, bytes=len(raw)+14, dropped=0,
                          protocol_dropped=0, refused_after_error=0, framing_skipped_bytes=0,
                          framing_errors=0, stalls=0, write_timeouts=0, dropped_at_close=0)
            \(change)
            ev('stats', **report)
            ev('ended', reason='duration', code=0)
            """)
            scratches.append(rig.dir)
            let p = TerminalIntegritySupport.pipeline(script: rig.script, record: rig.record)
            let s = try ReceiveTestSupport.run(p)
            XCTAssertEqual(s.exitCode, 1, change)
            XCTAssertEqual(s.recordingIntegrity, .evidenceUnavailable, change)
            XCTAssertNotNil(s.bridgeTerminalStatsDefect, change)
            XCTAssertFalse(FileManager.default.fileExists(atPath: rig.record.path), change)
            guard case .failed(_, let path?) = s.recordingOutcome else {
                XCTFail("expected an unpublished file for \(change)")
                continue
            }
            XCTAssertTrue(path.contains(".unpublished-") && FileManager.default.fileExists(atPath: path))
            try assertCompleteMedia(s)
        }
    }

    func testCounterDomainsAndWriterConservation() throws {
        let base: [String: Any] = [
            "units": 12, "accepted": 12, "dropped": 0, "refused_after_error": 0,
            "protocol_dropped": 0, "framing_skipped_bytes": 0, "framing_errors": 0,
            "stalls": 0, "write_timeouts": 0, "dropped_at_close": 0,
            "framing_resyncs": 0, "handshakes": 1, "bytes": 100,
        ]
        func sample(_ updates: [String: Any], previous: BridgeStatistics? = nil) throws -> BridgeStatistics {
            let data = try JSONSerialization.data(withJSONObject: base.merging(updates) { _, new in new })
            let fields = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
            return try BridgeStatistics(fields, previous: previous)
        }
        for key in base.keys {
            for bad in [false, true, -1, "0", NSNull(), 0.5] as [Any] {
                XCTAssertThrowsError(try sample([key: bad]), "\(key) = \(bad)")
            }
        }
        XCTAssertThrowsError(try sample(["accepted": Int.max]))
        XCTAssertThrowsError(try sample(["accepted": 134])) // more than 120 queued + one in flight
        let pending = try sample(["accepted": 15])
        XCTAssertNotNil(pending.terminalDefect(delivered: 12, bytes: 100))
        XCTAssertThrowsError(try sample([:], previous: pending))
        let complete = try sample(["units": 15, "accepted": 15, "bytes": 110], previous: pending)
        XCTAssertNil(complete.terminalDefect(delivered: 15, bytes: 110))
        let shed = try sample(["accepted": 15, "write_timeouts": 1, "dropped_at_close": 2,
                               "dropped": 4], previous: pending)
        XCTAssertNil(shed.terminalDefect(delivered: 12, bytes: 100))
        XCTAssertEqual(shed.report.tally.writerDropped, 4) // includes one pre-acceptance drop
        XCTAssertThrowsError(try sample(["units": 15, "accepted": 15], previous: shed))
    }

    // MARK: preserved controls

    /// The ordered, valid, matching report still publishes: usable terminal statistics are
    /// never starved by the hardening (the `valid` case).
    func testTheOrderedValidMatchingReportStillPublishes() throws {
        let (snap, rig) = try runProducer(case: "valid")
        XCTAssertEqual(snap.exitCode, 0, snap.failureReason ?? "none")
        XCTAssertEqual(snap.recordingOutcome, .published(path: rig.record.path))
        XCTAssertEqual(snap.recordingIntegrity, .verified)
        XCTAssertNil(snap.bridgeTerminalStatsDefect)
        XCTAssertEqual(snap.bridgeUnits, 12)
        XCTAssertEqual(snap.recordingIntervalEnd, "duration")
        try assertCompleteMedia(snap)
    }

    /// The missing-statistics rejection stays as established: no defect wording is invented
    /// (the report never existed), the established reason stands.
    func testMissingStatisticsStayRejectedWithTheEstablishedWording() throws {
        let (snap, _) = try runProducer(case: "missing")
        XCTAssertEqual(snap.recordingIntegrity, .evidenceUnavailable)
        XCTAssertNil(snap.bridgeTerminalStatsDefect,
                     "nothing arrived to reject: the missing-statistics wording covers it")
        guard case .failed(let reason, let retained?) = snap.recordingOutcome else {
            return XCTFail("got \(snap.recordingOutcome)")
        }
        XCTAssertTrue(reason.contains("without the bridge's final statistics"), reason)
        XCTAssertTrue(retained.contains(".unpublished-"), retained)
        XCTAssertEqual(snap.exitCode, 1)
    }

    /// A terminal stall with otherwise valid evidence stays loss-possible (the stall rule preserved at
    /// the terminal boundary): the veto holds, and the statistics are NOT rejected — the
    /// verdict comes from the positioned stall, not from an evidence defect.
    func testATerminalStallStaysLossPossibleWithUsableStatistics() throws {
        let (snap, _) = try runProducer(case: "stall")
        XCTAssertEqual(snap.recordingIntegrity, .lossPossible)
        XCTAssertNil(snap.bridgeTerminalStatsDefect,
                     "the statistics were usable; the stall itself withholds the clip")
        guard case .failed(let reason, let retained?) = snap.recordingOutcome else {
            return XCTFail("got \(snap.recordingOutcome)")
        }
        XCTAssertTrue(reason.contains("stall"), reason)
        XCTAssertTrue(retained.contains(".unpublished-"), retained)
        XCTAssertEqual(snap.exitCode, 1)
    }

    // MARK: the preserved-verdict rule against a later PLAYBACK failure (the `recovery` producer)

    /// A clip whose coverage was independently established mid-session keeps its verified
    /// decision when the session later fails in PLAYBACK (a dependency hole and streams with
    /// no IDR): the recording and the session are reported separately.
    func testAPreviouslyVerifiedRecordingSurvivesALaterPlaybackFailure() throws {
        let rig = try TerminalIntegritySupport.sequenceRig(
            tag: "recovery", case: "recovery", fixture: "a_idr_start.h264",
            extraFixtures: ["g_missing_reference", "b_mid_gop_no_idr"])
        scratches.append(rig.dir)
        let p = TerminalIntegritySupport.pipeline(script: rig.script, record: rig.record,
                                                  playback: true)
        try p.start()
        let sentDeadline = Date(timeIntervalSinceNow: 15)
        while !rig.markerExists("sent"), Date() < sentDeadline { Thread.sleep(forTimeInterval: 0.005) }
        XCTAssertTrue(rig.markerExists("sent"), "the producer delivered the cut prefix")
        _ = TerminalIntegritySupport.waitFor(p, timeout: 15) { $0.recordingPicturesSeen >= 23 }
        p.finishRecording()
        try rig.signal("go")
        let done = TerminalIntegritySupport.waitFor(p, timeout: 25) { $0.recordingOutcome != .none }
        XCTAssertEqual(done.recordingOutcome, .published(path: rig.record.path),
                       "coverage established while the session was healthy")
        XCTAssertEqual(done.recordingIntegrity, .verified)
        XCTAssertEqual(done.picturesWritten, 25)
        XCTAssertTrue(FileManager.default.fileExists(atPath: rig.record.path))
        try rig.signal("done")
        let snap = TerminalIntegritySupport.runToEnd(p, timeout: 60)
        XCTAssertEqual(snap.exitCode, 1, "the later playback failure is reported")
        XCTAssertNotNil(snap.failureReason, "the session failure has its own reason")
        XCTAssertEqual(snap.recordingOutcome, .published(path: rig.record.path),
                       "the verified recording keeps its decision")
        XCTAssertEqual(snap.recordingIntegrity, .verified)
        XCTAssertTrue(FileManager.default.fileExists(atPath: rig.record.path),
                      "the published file survives the session failure")
        XCTAssertNil(snap.bridgeTerminalStatsDefect)
    }
}

/// Shared hardened cleanup for the terminal-integrity tests:
/// a pgrep inspection error is never reported as an empty result, waits are bounded, and a
/// directory whose cleanup could not be verified is retained for diagnosis.
enum TerminalCleanup {
    /// Only a Process launched and retained by this test can be settled here.
    static func settleOwned(_ child: Process) {
        func wait(_ seconds: Double) {
            let end = DispatchTime.now() + seconds
            while child.isRunning && DispatchTime.now() < end { Thread.sleep(forTimeInterval: 0.01) }
        }
        if child.isRunning {
            child.terminate()
            wait(5)
        }
        if child.isRunning {
            kill(child.processIdentifier, SIGKILL)
            wait(5)
        }
        guard !child.isRunning else { return XCTFail("owned process did not settle") }
        child.waitUntilExit()
    }

    /// Simulation children belong to the pipeline or CLI. Only observe their unique
    /// script path. A pid file or a process-name match never selects a signal target.
    static func removeRig(_ dir: URL) {
        if let problem = strayProblem(pattern: dir.path) {
            XCTFail("\(problem); retained for diagnosis: \(dir.path)")
        } else {
            XCTAssertNoThrow(try FileManager.default.removeItem(at: dir))
        }
    }

    /// Inspects stray processes matching `pattern`, waiting bounded for them to end.
    /// Returns nil when clean (the inspection succeeded and found nothing); otherwise a
    /// truthful reason — an inspection error or the surviving strays.
    static func strayProblem(pattern: String, bound: TimeInterval = 10) -> String? {
        let deadline = Date(timeIntervalSinceNow: bound)
        while true {
            switch inspect(pattern) {
            case .inspectionFailed(let why):
                return why
            case .found(let matches) where matches.isEmpty:
                return nil
            case .found(let matches):
                if Date() >= deadline {
                    return "a producer child outlived the test: \(matches)"
                }
                Thread.sleep(forTimeInterval: 0.05)
            }
        }
    }

    private enum Inspection {
        case found(String)
        case inspectionFailed(String)
    }

    private static func inspect(_ pattern: String) -> Inspection {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/pgrep")
        process.arguments = ["-f", pattern]
        // Only the presence of a match matters. Neither pipe may block the deadline.
        process.standardOutput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        do { try process.run() } catch {
            return .inspectionFailed("pgrep could not be started: \(error)")
        }
        let deadline = DispatchTime.now() + 2
        while process.isRunning && DispatchTime.now() < deadline {
            Thread.sleep(forTimeInterval: 0.01)
        }
        if process.isRunning {
            settleOwned(process)
            return .inspectionFailed("pgrep timed out, still running: \(process.isRunning)")
        }
        process.waitUntilExit()
        guard process.terminationReason == .exit else {
            return .inspectionFailed("pgrep terminated by signal \(process.terminationStatus)")
        }
        switch process.terminationStatus {
        case 0:
            return .found(pattern)
        case 1:
            return .found("")            // pgrep's documented "no matching process"
        default:
            return .inspectionFailed("pgrep exited with status \(process.terminationStatus)")
        }
    }
}
