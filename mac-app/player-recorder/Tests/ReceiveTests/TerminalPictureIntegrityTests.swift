// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// An unconfirmed final picture at session termination.
//
// Reproduced with a producer
// (Harness/boundary.py, byte-identical copy): a whole-session Stop — or a combined
// "stop recording" + immediate session Stop — while the delivered stream ends inside a
// picture published that half-received picture as a verified recording (the run: paused at
// byte 23,990 of the 43,733-byte A fixture, halfway through picture 25; six complete
// transport units, zero reported loss, a positive stop; 25 pictures published "verified",
// exit 0; strict decoding failed and only 24 pictures matched the reference).
//
// A live transport end is not the ordinary file EOF the recorder's flush contract was
// defined for: complete transport framing and balanced accounting say nothing about H.264
// picture completeness, so the final access unit must be CONFIRMED — its end proven by a
// following unit — before the recording may be reported complete and verified. Where it
// cannot be confirmed it is withheld and accounted (`recordingCutoffWithheldPictures`,
// `recordingDiscardedTailBytes`), and only the verified contiguous prefix is retained, as
// explicitly incomplete with a truthful reason (the incomplete-prefix policy). A proven complete tail (the
// confirming bytes of the next access unit arrived) and natural file EOF keep their
// complete-publication behaviour; the final picture is never deleted blindly.
//
// Media evidence: every retained file is verified by strict decoding and per-frame comparison
// against the reference decode of the fixture (ffmpeg), not only by container structure or
// frame count. Device-free simulation; no hardware, no network.
import Foundation
import XCTest
import GogglesLinkPlayback
import GogglesLinkPlayer
@testable import GogglesLinkReceive

final class TerminalPictureIntegrityTests: XCTestCase {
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

    private func fake(_ tag: String, body: String) throws -> TerminalIntegritySupport.FakeRig {
        let rig = try TerminalIntegritySupport.fakeRig(tag, body: body)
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

    /// Strict-decode + reference-compare evidence for a retained file (the media
    /// check). Reports unavailability of the authorised tool by name; never claims a check
    /// that did not run.
    private func assertDecodedPrefix(_ mediaFile: URL, matches expected: Int,
                                     file: StaticString = #filePath, line: UInt = #line) throws {
        guard let evidence = try TerminalIntegritySupport.decodeEvidence(mediaFile) else {
            return XCTFail("ffmpeg is not available on this machine: the decoded-frame "
                + "comparison for \(mediaFile.lastPathComponent) could NOT be executed",
                file: file, line: line)
        }
        let reference = try XCTUnwrap(TerminalIntegritySupport.referenceFrames(),
                                      "the reference decode must be available",
                                      file: file, line: line)
        XCTAssertTrue(evidence.strictDecodeSucceeded,
                      "strict decoding of the retained prefix must succeed: \(evidence.errors)",
                      file: file, line: line)
        XCTAssertEqual(evidence.frameMD5s.count, expected,
                       "the retained file holds exactly the confirmed pictures",
                       file: file, line: line)
        XCTAssertEqual(evidence.matchingPrefix(reference), expected,
                       "every retained picture matches the reference decode",
                       file: file, line: line)
    }

    // MARK: the finding — whole-session Stop inside a picture

    /// The wholePartial case: the producer pauses at byte 23,990 of the 43,733-byte
    /// A fixture — halfway through picture 25 — reports six complete transport units, zero
    /// loss and a positive stop. The unconfirmed picture 25 must never be published as
    /// verified: it is withheld and accounted, and the 24-picture verified prefix is retained
    /// as explicitly incomplete.
    func testWholeSessionStopInsideAPictureWithholdsTheUnconfirmedFinalPicture() throws {
        let rig = try rig(tag: "wholePartial", case: "wholePartial")
        let p = TerminalIntegritySupport.pipeline(script: rig.script, record: rig.record)
        try p.start()
        XCTAssertTrue(waitMarker(rig, "sent"), "the producer delivered the cut stream")
        let streamed = TerminalIntegritySupport.waitFor(p, timeout: 10) {
            $0.recordingPicturesSeen >= 23
        }
        XCTAssertEqual(streamed.recordingPicturesSeen, 23,
                       "a picture is emitted once the NEXT slice NAL is parsed, so at the cut "
                       + "23 are confirmed; picture 24's group is open and picture 25's slice "
                       + "is still being received")
        p.stop()
        let snap = TerminalIntegritySupport.runToEnd(p)

        XCTAssertEqual(snap.picturesWritten, 24,
                       "the drain confirms picture 24 (picture 25's start code arrived); "
                       + "the truncated picture 25 is never written")
        XCTAssertEqual(snap.recordingCutoffWithheldPictures, 1,
                       "the unconfirmed final picture is withheld and accounted")
        XCTAssertGreaterThan(snap.recordingDiscardedTailBytes, 500,
                             "the withheld picture's bytes are counted (the cut is ~552 bytes "
                             + "into picture 25's slice), got \(snap.recordingDiscardedTailBytes)")
        XCTAssertEqual(snap.recordingIntegrity, .verified,
                       "the retained prefix itself carries no transport loss")
        XCTAssertNil(snap.recordingTransportLoss)
        XCTAssertEqual(snap.recordingIntervalEnd, "gracefulStop")
        XCTAssertEqual(snap.bridgeUnits, 6, "six complete transport units were delivered")
        XCTAssertEqual(snap.recordingFrameSpan, 1...6)
        XCTAssertNil(snap.pictureAccountingMismatch,
                     "the ledger reconciles: \(snap.pictureAccountingMismatch ?? "")")
        XCTAssertEqual(snap.exitCode, 1,
                       "an incomplete recording is never a complete success: "
                       + "\(snap.failureReason ?? "none")")
        XCTAssertFalse(FileManager.default.fileExists(atPath: rig.record.path),
                       "never published under the requested name")
        guard case .publishedIncomplete(let path, let reason) = snap.recordingOutcome else {
            return XCTFail("expected the verified prefix retained as incomplete, "
                + "got \(snap.recordingOutcome)")
        }
        XCTAssertTrue(path.contains(".incomplete-"), path)
        XCTAssertTrue(FileManager.default.fileExists(atPath: path))
        XCTAssertTrue(reason.contains("unconfirmed"), "a truthful reason: \(reason)")
        try assertDecodedPrefix(URL(fileURLWithPath: path), matches: 24)
    }

    /// The bothStops case: "stop recording" immediately followed by a whole-session
    /// Stop. The pending individual cutoff must not be bypassed by the end-of-stream flush:
    /// the unconfirmed picture is withheld exactly as at a plain whole-session Stop. The seal
    /// bound is raised so the run-end seal (not the in-loop seal deadline) decides — the
    /// producer is silent after its cut delivery, so no confirming unit can arrive.
    func testCombinedRecordingStopAndSessionStopNeverPublishesTheCorruptPicture() throws {
        let rig = try rig(tag: "bothStops", case: "bothStops")
        let p = TerminalIntegritySupport.pipeline(script: rig.script, record: rig.record) {
            $0.recordingSealWaitMillis = 5_000
        }
        try p.start()
        XCTAssertTrue(waitMarker(rig, "sent"), "the producer delivered the cut stream")
        _ = TerminalIntegritySupport.waitFor(p, timeout: 10) { $0.recordingPicturesSeen >= 23 }
        p.finishRecording()
        p.stop()
        let snap = TerminalIntegritySupport.runToEnd(p)

        XCTAssertEqual(snap.picturesWritten, 24, "the corrupt picture 25 is never written")
        XCTAssertEqual(snap.recordingCutoffWithheldPictures, 1,
                       "the unconfirmed picture at the pending cutoff is withheld and accounted")
        XCTAssertEqual(snap.recordingIntegrity, .verified)
        XCTAssertEqual(snap.exitCode, 1, snap.failureReason ?? "none")
        XCTAssertFalse(FileManager.default.fileExists(atPath: rig.record.path))
        guard case .publishedIncomplete(let path, _) = snap.recordingOutcome else {
            return XCTFail("expected the verified prefix retained as incomplete, "
                + "got \(snap.recordingOutcome)")
        }
        XCTAssertTrue(FileManager.default.fileExists(atPath: path))
        try assertDecodedPrefix(URL(fileURLWithPath: path), matches: 24)
    }

    // MARK: the intact controls — no blind deletion, no over-withholding

    /// Intact whole-session termination (the `whole` control): the producer
    /// delivered the complete fixture and stopped positively. The final picture's end was
    /// never confirmed by a following unit — it is withheld and accounted like any
    /// unconfirmed tail, and the 47-picture verified prefix is retained as incomplete. Not
    /// more than the one unconfirmed picture may be withheld, and every retained picture must
    /// match the reference decode.
    func testIntactWholeSessionTerminationWithholdsOnlyTheUnconfirmedTail() throws {
        let rig = try rig(tag: "whole", case: "whole")
        let p = TerminalIntegritySupport.pipeline(script: rig.script, record: rig.record)
        try p.start()
        XCTAssertTrue(waitMarker(rig, "sent"), "the producer delivered the whole fixture")
        _ = TerminalIntegritySupport.waitFor(p, timeout: 10) { $0.recordingPicturesSeen >= 46 }
        p.stop()
        let snap = TerminalIntegritySupport.runToEnd(p)

        XCTAssertEqual(snap.picturesWritten, 47,
                       "every picture a real following start code confirmed (the drain "
                       + "confirms picture 47; only picture 48's end was never proven)")
        XCTAssertEqual(snap.recordingCutoffWithheldPictures, 1,
                       "the final picture's end was never confirmed: withheld, accounted")
        XCTAssertEqual(snap.recordingIntegrity, .verified)
        XCTAssertNil(snap.recordingTransportLoss)
        XCTAssertEqual(snap.bridgeUnits, 11)
        XCTAssertEqual(snap.exitCode, 1, snap.failureReason ?? "none")
        guard case .publishedIncomplete(let path, _) = snap.recordingOutcome else {
            return XCTFail("expected the verified prefix retained as incomplete, "
                + "got \(snap.recordingOutcome)")
        }
        try assertDecodedPrefix(URL(fileURLWithPath: path), matches: 47)
    }

    /// A proven complete tail is preserved: when the confirming bytes of the next access
    /// units arrived before the end (here the delimiter that closes picture 48, itself
    /// terminated by the start of the next parameter set), the whole-session Stop publishes
    /// the complete, verified recording — the final picture is NOT deleted blindly.
    func testAProvenCompleteTailIsPreservedAtAWholeSessionStop() throws {
        let rig = try fake("proven-tail", body: #"""
        stopping = []
        signal.signal(signal.SIGINT, lambda *a: stopping.append(1))
        for i in range(0, len(raw), 4096):
            put(raw[i:i+4096])
        # The delimiter closes picture 48; the first bytes of the next parameter set
        # terminate the delimiter, so picture 48 is confirmed DURING the feed.
        put(bytes([0, 0, 0, 1, 9, 0xF0]) + raw[0:8])
        stats()
        while not stopping: time.sleep(0.01)
        stats(); ev('ended', reason='stop_requested', code=0)
        """#)
        let p = TerminalIntegritySupport.pipeline(script: rig.script, record: rig.record)
        try p.start()
        let streamed = TerminalIntegritySupport.waitFor(p, timeout: 10) {
            $0.recordingPicturesSeen >= 48
        }
        XCTAssertEqual(streamed.recordingPicturesSeen, 48,
                       "the delimiter confirmed the last picture during the feed")
        p.stop()
        let snap = TerminalIntegritySupport.runToEnd(p)
        XCTAssertEqual(snap.picturesWritten, 48)
        XCTAssertEqual(snap.recordingCutoffWithheldPictures, 0,
                       "a confirmed tail withholds nothing")
        XCTAssertEqual(snap.recordingOutcome, .published(path: rig.record.path))
        XCTAssertEqual(snap.recordingIntegrity, .verified)
        XCTAssertEqual(snap.exitCode, 0, snap.failureReason ?? "none")
        try assertDecodedPrefix(rig.record, matches: 48)
    }

    /// Natural file EOF keeps the ordinary flush contract (the standalone recorder's
    /// behaviour): a file's end IS the end of the stream, so the complete fixture publishes
    /// complete and verified.
    func testNaturalFileEOFPublishesTheWholeStream() throws {
        let dir = try ReceiveTestSupport.scratch("terminal-file-eof")
        scratches.append(dir)
        let stream = dir.appendingPathComponent("stream.h264")
        try ReceiveTestSupport.fixture("a_idr_start.h264").write(to: stream)
        let record = dir.appendingPathComponent("clip.mp4")
        let config = ReceivePipeline.Configuration(
            timing: .nominal, playbackEnabled: false, recordingURL: record)
        let p = ReceivePipeline(configuration: config, source: .file(stream),
                                display: HeadlessDisplaySink(),
                                scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try ReceiveTestSupport.run(p)
        XCTAssertEqual(snap.exitCode, 0, snap.failureReason ?? "none")
        XCTAssertEqual(snap.picturesWritten, 48)
        XCTAssertEqual(snap.recordingCutoffWithheldPictures, 0)
        XCTAssertEqual(snap.recordingOutcome, .published(path: record.path))
        try assertDecodedPrefix(record, matches: 48)
    }

    // MARK: the preserved individual recording Stop (producer continues)

    /// "Stopping only the recording while the producer continues now works. Preserve this
    /// behaviour." — the default `middle` case: the cutoff seals at the next
    /// confirmed boundary (picture 25 admitted whole, confirmed by picture 26's start), the
    /// clip publishes complete under the requested name, and the run ends clean.
    func testIndividualRecordingStopWithAContinuingProducerKeepsWorking() throws {
        let rig = try rig(tag: "middle", case: "middle")
        // Playback on: the established harness shape for an individual stop — playback keeps
        // the read loop alive while the sealed clip finalises off the loop (the producer's
        // 10-copy stream keeps flowing; the run ends on the producer's own duration).
        let p = TerminalIntegritySupport.pipeline(script: rig.script, record: rig.record,
                                                  playback: true)
        try p.start()
        XCTAssertTrue(waitMarker(rig, "sent"))
        _ = TerminalIntegritySupport.waitFor(p, timeout: 10) { $0.recordingPicturesSeen >= 23 }
        p.finishRecording()
        try rig.signal("go")
        let done = TerminalIntegritySupport.waitFor(p, timeout: 20) { $0.recordingOutcome != .none }
        XCTAssertEqual(done.recordingOutcome, .published(path: rig.record.path))
        XCTAssertEqual(done.picturesWritten, 25, "picture 25 was confirmed by the next unit")
        XCTAssertEqual(done.recordingCutoffWithheldPictures, 0)
        XCTAssertEqual(done.recordingIntegrity, .verified)
        XCTAssertEqual(done.recordingIntervalEnd, "recordingFinished")
        try assertDecodedPrefix(rig.record, matches: 25)
        try rig.signal("done")
        let snap = TerminalIntegritySupport.runToEnd(p)
        XCTAssertEqual(snap.exitCode, 0, snap.failureReason ?? "none")
        XCTAssertFalse(snap.cancelled)
    }

    /// The existing cutoff shapes from the producer — a cut inside a start code,
    /// one byte before a picture boundary, and one inside the parameter sets of the stream's
    /// second copy — keep their established sealed-at-confirmation behaviour: complete
    /// publication of the confirmed clip, nothing withheld, exit 0. (A picture is admitted
    /// once the NEXT slice NAL is parsed, so the clip ends at the first access unit confirmed
    /// at or after the cutoff — and that unit is itself admitted. The transfer-queue bound is
    /// raised so the producer's 10-copy burst is a race the consumer cannot lose: these cases
    /// pin the cutoff mechanism, not consumer-shed attribution.)
    func testExistingStartCodeBoundaryAndParameterSetCutoffsArePreserved() throws {
        // Gate each case at the EXACT pictures-seen its full prefix delivers, so the cutoff
        // offset is the producer's cut position (waiting for less races the fast feed):
        // startcode/boundary prefixes end with slice 23's NAL unterminated (21 seen);
        // multinal's prefix holds all of copy 1 with copy 2's SPS still partial (47 seen).
        // Clip sizes follow the seal rule — the first access unit confirmed at or after the
        // cutoff ends the selection and is itself admitted: startcode's cut leaves picture
        // 23's confirmation (the incomplete code's position) before the cutoff, so picture 24
        // seals it (24 pictures); boundary's cut is one byte lower, so picture 23's own
        // confirmation already lands at the cutoff (23 pictures); multinal admits copy 1's 48
        // pictures plus copy 2's first IDR, confirmed by its second slice (49 pictures).
        for (name, seenAtCut, pictures) in [("startcode", 21, 24), ("boundary", 21, 23),
                                            ("multinal", 47, 49)] {
            let rig = try rig(tag: "cutoff-\(name)", case: name)
            let p = TerminalIntegritySupport.pipeline(script: rig.script, record: rig.record,
                                                      playback: true) {
                $0.transferQueueBound = 1024
            }
            try p.start()
            XCTAssertTrue(waitMarker(rig, "sent"), "\(name): the producer delivered the cut")
            let atCut = TerminalIntegritySupport.waitFor(p, timeout: 15) {
                $0.recordingPicturesSeen >= seenAtCut
            }
            XCTAssertEqual(atCut.recordingPicturesSeen, seenAtCut,
                           "\(name): the prefix's own picture count")
            p.finishRecording()
            try rig.signal("go")
            let done = TerminalIntegritySupport.waitFor(p, timeout: 25) {
                $0.recordingOutcome != .none
            }
            XCTAssertEqual(done.recordingOutcome, .published(path: rig.record.path), name)
            XCTAssertEqual(done.picturesWritten, pictures, name)
            XCTAssertEqual(done.recordingCutoffWithheldPictures, 0, name)
            XCTAssertEqual(done.recordingIntegrity, .verified, name)
            XCTAssertNil(done.pictureAccountingMismatch, name)
            try rig.signal("done")
            let snap = TerminalIntegritySupport.runToEnd(p)
            XCTAssertEqual(snap.exitCode, 0, "\(name): \(snap.failureReason ?? "none")")
        }
    }
}
