// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Recording integrity on the production path: loss attribution by stream position (never by
// arrival time), the recording cutoff at a confirmed picture boundary, and truthful outcomes.
// The pipeline tests drive the real `ReceivePipeline` against a supervised fake bridge child
// process that writes length-prefixed frames to stdout and JSON events, with the bridge's
// `units`/`accepted` watermarks, to stderr. Device-free simulation, not hardware evidence.
import Darwin
import Foundation
import XCTest
import GogglesLinkPlayback
import GogglesLinkPlayer
@testable import GogglesLinkReceive

final class RecordingLossAttributionTests: XCTestCase {
    typealias A = RecordingLossAttribution
    private func report(_ written: Int, _ accepted: Int? = nil, dropped: Int = 0, protocolDropped: Int = 0) -> A.Report {
        var tally = A.Tally()
        tally.writerDropped = dropped
        tally.protocolDropped = protocolDropped
        return A.Report(written: written, accepted: accepted ?? written, tally: tally)
    }
    private let W = A.reassemblyWindow

    func testCleanOnlyOnceAReportCoversTheEnd() {
        let span = 200...300
        XCTAssertEqual(A.evaluate(span: span, reports: [report(100), report(300 + 2 * W + 1)],
                                  consumerShed: [], finalStatistics: false), .pending)
        XCTAssertEqual(A.evaluate(span: span, reports: [report(100), report(300 + 2 * W + 2)],
                                  consumerShed: [], finalStatistics: false), .clean)
        XCTAssertEqual(A.evaluate(span: span, reports: [report(100)], consumerShed: [],
                                  finalStatistics: true), .clean, "the bridge's final statistics")
    }

    func testALossReportedLateButPositionedInsideIsLost() {
        // Clean report at 150, then the loss is first reported at 900: it can lie anywhere from
        // 150 - 2W - 1 on, which includes the clip, however late the report arrived.
        let verdict = A.evaluate(span: 200...300, reports: [report(150), report(900, dropped: 1)],
                                 consumerShed: [], finalStatistics: false)
        guard case .lost(let why) = verdict else { return XCTFail("\(verdict)") }
        XCTAssertTrue(why.contains("shed by the bridge writer"), why)
    }

    func testALossPositionedAfterTheCoverageIsNotAttributed() {
        XCTAssertEqual(A.evaluate(span: 200...300,
                                  reports: [report(300 + 2 * W + 2), report(900, dropped: 5)],
                                  consumerShed: [], finalStatistics: false), .clean)
    }

    func testTheReassemblyMarginReachesBackwardsAndForwards() {
        // Before the clip: a loss counted while accepted <= s - W - 3 cannot touch it.
        let s = 500
        XCTAssertEqual(A.evaluate(span: s...600, reports: [report(10, s - W - 3, protocolDropped: 1),
                                                           report(800)],
                                  consumerShed: [], finalStatistics: false), .clean)
        if case .lost = A.evaluate(span: s...600, reports: [report(10, s - W - 2, protocolDropped: 1)],
                                   consumerShed: [], finalStatistics: true) {} else {
            XCTFail("within the window before the clip: lost")
        }
        // After the clip: a loss counted from a previous report at e + 2W + 1 can still reach e.
        if case .lost = A.evaluate(span: 100...200, reports: [report(200 + 2 * W + 1), report(400, protocolDropped: 1)],
                                   consumerShed: [], finalStatistics: true) {} else {
            XCTFail("a lagging reassembly count can still fall at the clip's end")
        }
    }

    func testConsumerShedIsPositionedExactly() {
        XCTAssertEqual(A.evaluate(span: 200...300, reports: [], consumerShed: [100...199, 301...400],
                                  finalStatistics: true), .clean)
        guard case .lostInside(let why) = A.evaluate(span: 200...300, reports: [], consumerShed: [300...300],
                                                     finalStatistics: true) else { return XCTFail() }
        XCTAssertTrue(why.contains("transfer queue"), why)
    }

    /// Certain loss is told apart from possible loss: an interval wholly inside the recording is
    /// loss inside it; one that reaches past an edge is only possible loss.
    func testLossInsideIsToldApartFromPossibleLoss() {
        // Reports at 400 and 410: an increase in the second lies within 335...443.
        guard case .lostInside = A.evaluate(span: 300...500, reports: [report(400), report(410, dropped: 1)],
                                            consumerShed: [], finalStatistics: true) else {
            return XCTFail("an interval wholly inside the recording is certain")
        }
        guard case .lost = A.evaluate(span: 300...420, reports: [report(400), report(410, dropped: 1)],
                                      consumerShed: [], finalStatistics: true) else {
            return XCTFail("an interval reaching past the end is only possible")
        }
    }

    func testUnpositionedLossTaints() {
        guard case .lost = A.evaluate(span: 1...2, reports: [], consumerShed: [],
                                      unpositionedLoss: ["2 unit(s) refused"], finalStatistics: true)
        else { return XCTFail() }
    }
}

final class RecordingIntegrityTests: XCTestCase {
    private static let prelude = #"""
    import json, os, signal, struct, sys, time
    from pathlib import Path
    HERE = Path(__file__).resolve().parent
    (HERE / 'child.pid').write_text(str(os.getpid()))
    n = 0
    tally = dict(dropped=0, protocol_dropped=0, refused_after_error=0,
                 framing_skipped_bytes=0, framing_errors=0, stalls=0)
    def ev(e, **k):
        sys.stderr.write(json.dumps({'event': e, **k}) + '\n'); sys.stderr.flush()
    def put(c):
        global n
        sys.stdout.buffer.write(struct.pack('<I', len(c)) + c); sys.stdout.buffer.flush(); n += 1
    def stream(data, size=CHUNK, pace=0):
        for i in range(0, len(data), size):
            put(data[i:i+size])
            if pace: time.sleep(pace)
    def stats(**k):
        tally.update(k)
        ev('stats', units=n, accepted=n, **tally)
    def wait(name, t=30):
        end = time.monotonic() + t
        while not (HERE / name).exists() and time.monotonic() < end:
            time.sleep(0.005)
    def mark(name):
        (HERE / name).write_text(str(n))
    raw = (HERE / 'sample.h264').read_bytes()
    ev('state', state='streaming')

    """#

    private struct Rig {
        let dir: URL
        let script: URL
        var record: URL { dir.appendingPathComponent("clip.mp4") }
        func signal(_ name: String) throws { try Data().write(to: dir.appendingPathComponent(name)) }
        func marked(_ name: String) -> Int? {
            (try? String(contentsOf: dir.appendingPathComponent(name), encoding: .utf8)).flatMap { Int($0) }
        }
    }

    private func rig(_ tag: String, chunk: Int = 4096, fixture: String = "a_idr_start.h264",
                     body: String) throws -> Rig {
        let dir = try ReceiveTestSupport.scratch(tag)
        try ReceiveTestSupport.fixture(fixture).write(to: dir.appendingPathComponent("sample.h264"))
        let script = dir.appendingPathComponent("fake_bridge.py")
        let prelude = Self.prelude.replacingOccurrences(of: "CHUNK", with: String(chunk))
        try (prelude + body).write(to: script, atomically: true, encoding: .utf8)
        return Rig(dir: dir, script: script)
    }

    private func pipeline(_ rig: Rig, playback: Bool = false,
                          configure: (ReceivePipeline) -> Void = { _ in }) -> ReceivePipeline {
        let config = ReceivePipeline.Configuration(
            timing: .nominal, playbackEnabled: playback, recordingURL: rig.record)
        let p = ReceivePipeline(
            configuration: config,
            source: .usbBridge(UsbBridgeConfiguration(
                pythonPath: "/usr/bin/python3", bridgeScriptPath: rig.script.path, bus: 1, portPath: [1])),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler, onEvent: { event in
                guard ProcessInfo.processInfo.environment["GL_TEST_TRACE"] != nil else { return }
                if case .log(let level, let text) = event { print("[trace] \(level): \(text)") }
                if case .state(let state, let detail) = event { print("[trace] state \(state) \(detail ?? "")") }
            })
        configure(p)
        return p
    }

    private func waitFor(_ p: ReceivePipeline, timeout: TimeInterval,
                         _ condition: (ReceiveSnapshot) -> Bool) -> ReceiveSnapshot {
        let deadline = Date(timeIntervalSinceNow: timeout)
        while Date() < deadline {
            let snap = p.snapshot
            if condition(snap) { return snap }
            Thread.sleep(forTimeInterval: 0.005)
        }
        return p.snapshot
    }

    /// Media evidence for the independent strict decode: kept only when asked.
    private func keep(_ path: String?, as name: String) {
        guard let path, let dir = ProcessInfo.processInfo.environment["GL_INTEGRITY_MEDIA_DIR"] else { return }
        let target = URL(fileURLWithPath: dir).appendingPathComponent(name)
        try? FileManager.default.removeItem(at: target)
        try? FileManager.default.copyItem(at: URL(fileURLWithPath: path), to: target)
    }

    private func outcomePath(_ outcome: RecordingOutcome) -> String? {
        switch outcome {
        case .published(let path): return path
        case .publishedIncomplete(let path, _): return path
        case .failed(_, let retained): return retained
        default: return nil
        }
    }

    /// Streams the fixture once, then waits for the test to stop the recording.
    private func stopAfterFirstPass(_ p: ReceivePipeline, _ rig: Rig) throws {
        _ = waitFor(p, timeout: 10) { _ in rig.marked("sent") != nil }
        _ = waitFor(p, timeout: 10) { $0.recordingPicturesSeen >= 47 }
        p.finishRecording()
        try rig.signal("go")
    }

    // MARK: clean individual completion

    /// The clip is the 48 source pictures, sealed at the next picture boundary, and is published
    /// once the bridge's report covers its end. Chunk sizes vary the frame/picture alignment.
    /// Two sessions in a row: the second is unaffected by the first.
    func testACleanStoppedRecordingIsPublishedWhole() throws {
        for (round, chunk) in [4096, 997, 4096].enumerated() {
            let rig = try rig("clean-\(round)", chunk: chunk, body: #"""
            stream(raw); mark('sent'); wait('go')
            for _ in range(8): stream(raw)
            stats()
            wait('end')
            stats(); ev('ended', reason='duration', code=0)
            """#)
            defer { try? FileManager.default.removeItem(at: rig.dir) }
            let p = pipeline(rig, playback: true)
            try p.start()
            try stopAfterFirstPass(p, rig)
            let done = waitFor(p, timeout: 15) { $0.recordingOutcome != .none }
            XCTAssertEqual(done.recordingOutcome, .published(path: rig.record.path), "chunk \(chunk)")
            XCTAssertEqual(done.picturesWritten, 48, "chunk \(chunk): the whole last picture, nothing after")
            XCTAssertEqual(done.recordingIntervalEnd, "recordingFinished")
            XCTAssertEqual(done.recordingCutoffWithheldPictures, 0)
            XCTAssertNil(done.recordingTransportLoss)
            XCTAssertEqual(done.recordingIntegrity, .verified)
            XCTAssertNotNil(done.recordingFrameSpan)
            keep(outcomePath(done.recordingOutcome), as: "clean-\(chunk)-\(round).mp4")
            try rig.signal("end")
            let snap = runToEnd(p)
            XCTAssertEqual(snap.exitCode, 0, "chunk \(chunk): \(snap.failureReason ?? "none")")
        }
    }

    // MARK: loss inside the recording, reported early or late

    func testLossReportedDuringTheRecordingWithholdsIt() throws {
        let rig = try rig("early", body: #"""
        stream(raw[:20000]); stats(protocol_dropped=1); stream(raw[20000:]); mark('sent'); wait('go')
        for _ in range(8): stream(raw)
        stats(); wait('end'); stats(); ev('ended', reason='duration', code=0)
        """#)
        defer { try? FileManager.default.removeItem(at: rig.dir) }
        let p = pipeline(rig, playback: true)
        try p.start()
        try stopAfterFirstPass(p, rig)
        let done = waitFor(p, timeout: 15) { $0.recordingOutcome != .none }
        assertWithheld(done, rig, phrase: "lost in LiveView reassembly")
        XCTAssertEqual(done.recordingIntegrity, .lossPossible, "a 12-frame clip: the interval reaches an edge")
        keep(outcomePath(done.recordingOutcome), as: "early.mp4")
        try rig.signal("end")
        XCTAssertEqual(runToEnd(p).exitCode, 1)
    }

    /// The earlier defect: a loss inside the clip whose report arrives only after
    /// "stop recording". Position, not arrival, decides: withheld.
    func testALossInsideTheClipReportedAfterTheStopWithholdsIt() throws {
        let rig = try rig("delayed", body: #"""
        stream(raw[:4096]); stats()
        stream(raw[4096:]); mark('sent'); wait('go')
        for _ in range(8): stream(raw)
        stats(protocol_dropped=1)
        wait('end'); stats(); ev('ended', reason='duration', code=0)
        """#)
        defer { try? FileManager.default.removeItem(at: rig.dir) }
        let p = pipeline(rig, playback: true)
        try p.start()
        try stopAfterFirstPass(p, rig)
        let done = waitFor(p, timeout: 15) { $0.recordingOutcome != .none }
        assertWithheld(done, rig, phrase: "lost in LiveView reassembly")
        try rig.signal("end")
        XCTAssertEqual(runToEnd(p).exitCode, 1)
    }

    /// Genuine post-stop loss: a report already covered the clip's end, so a loss counted
    /// after it cannot be inside the clip.
    func testALossAfterTheCoveredEndDoesNotTaintTheClip() throws {
        let rig = try rig("post", body: #"""
        stream(raw); mark('sent'); wait('go')
        for _ in range(8): stream(raw)
        stats()
        for _ in range(2): stream(raw)
        stats(dropped=3)
        wait('end'); stats(); ev('ended', reason='duration', code=0)
        """#)
        defer { try? FileManager.default.removeItem(at: rig.dir) }
        let p = pipeline(rig, playback: true)
        try p.start()
        try stopAfterFirstPass(p, rig)
        let done = waitFor(p, timeout: 15) { $0.recordingOutcome != .none }
        XCTAssertEqual(done.recordingOutcome, .published(path: rig.record.path))
        XCTAssertEqual(done.picturesWritten, 48)
        try rig.signal("end")
        let snap = runToEnd(p)
        XCTAssertEqual(snap.bridgeDropped, 3, "the later loss is still reported")
        XCTAssertNil(snap.recordingTransportLoss, "but not attributed to the finished clip")
        XCTAssertEqual(snap.recordingIntegrity, .verified)
        XCTAssertEqual(snap.exitCode, 0, snap.failureReason ?? "none")
    }

    /// A loss counted while the clip waits for its evidence, from a report that had not yet
    /// covered the clip's end: it can reach back into the clip, so the clip is withheld.
    func testALossOverlappingTheFinalisationWithholdsTheClip() throws {
        let rig = try rig("overlap", body: #"""
        stream(raw); mark('sent'); wait('go')
        stream(raw); stats()
        for _ in range(8): stream(raw)
        stats(dropped=1)
        wait('end'); stats(); ev('ended', reason='duration', code=0)
        """#)
        defer { try? FileManager.default.removeItem(at: rig.dir) }
        let p = pipeline(rig, playback: true)
        try p.start()
        try stopAfterFirstPass(p, rig)
        let done = waitFor(p, timeout: 15) { $0.recordingOutcome != .none }
        assertWithheld(done, rig, phrase: "shed by the bridge writer")
        try rig.signal("end")
        XCTAssertEqual(runToEnd(p).exitCode, 1)
    }

    /// Evidence that never covers the clip's end (the source stalls after the boundary and no
    /// report arrives): after the bound the clip is retained, reported unverified, never Saved.
    func testEvidenceThatNeverCoversTheEndLeavesTheClipUnverified() throws {
        let rig = try rig("stall", body: #"""
        stream(raw); mark('sent'); wait('go')
        stream(raw)
        wait('end'); ev('ended', reason='duration', code=0)
        """#)
        defer { try? FileManager.default.removeItem(at: rig.dir) }
        let p = pipeline(rig, playback: true) { $0.recordingEvidenceWaitMillis = 400 }
        try p.start()
        try stopAfterFirstPass(p, rig)
        let done = waitFor(p, timeout: 15) { $0.recordingOutcome != .none }
        assertWithheld(done, rig, phrase: nil)
        XCTAssertEqual(done.recordingIntegrity, .evidenceUnavailable, "no loss was seen; none can be ruled out")
        if case .failed(let reason, _) = done.recordingOutcome {
            XCTAssertTrue(reason.contains("did not cover the end of the recording"), reason)
        }
        try rig.signal("end")
        XCTAssertEqual(runToEnd(p).exitCode, 1)
    }

    /// The source stalls inside the picture after the stop, so no unit confirms the last
    /// picture: it is withheld and counted after the seal bound, never flushed.
    func testAStallAfterTheStopWithholdsTheUnconfirmedPicture() throws {
        let rig = try rig("seal-stall", body: #"""
        stream(raw); mark('sent'); wait('go')
        wait('end')
        stream(raw); stats(); ev('ended', reason='duration', code=0)
        """#)
        defer { try? FileManager.default.removeItem(at: rig.dir) }
        let p = pipeline(rig, playback: true) { $0.recordingSealWaitMillis = 300 }
        try p.start()
        try stopAfterFirstPass(p, rig)
        _ = waitFor(p, timeout: 5) { $0.recordingCutoffWithheldPictures > 0 }
        try rig.signal("end")
        let snap = runToEnd(p)
        // Picture 46 is complete in the input but unconfirmed: the unit after it (picture 47's
        // only slice) has no following start code. 46 is the open picture withheld; 47's unit
        // was still being received and is withheld as bytes.
        XCTAssertEqual(snap.recordingCutoffWithheldPictures, 1)
        XCTAssertEqual(snap.picturesWritten, 46, "only confirmed pictures are written")
        XCTAssertGreaterThanOrEqual(snap.recordingDiscardedTailBytes, 43733 - 43131,
                                    "the withheld bytes are counted")
        XCTAssertEqual(snap.recordingOutcome, .published(path: rig.record.path),
                       "46 confirmed whole pictures, covered by the final statistics")
        keep(outcomePath(snap.recordingOutcome), as: "seal-stall.mp4")
        XCTAssertEqual(snap.exitCode, 0, snap.failureReason ?? "none")
    }

    // MARK: start boundary

    /// Loss well before the first admitted picture (the join of a stream that starts with
    /// pictures that cannot be decoded alone) is not the recording's loss; a loss within the
    /// reassembly margin of its start is. 64-byte frames: the first IDR is near frame 328.
    func testTheStartBoundaryIsTheFirstAdmittedPicture() throws {
        for (tag, lossAfter, expectClean) in [("before", 8000, true), ("margin", 20500, false)] {
            let rig = try rig("start-\(tag)", chunk: 64, fixture: "c_delayed_idr.h264", body: """
            stream(raw[:\(lossAfter)], pace=0.0005); stats(protocol_dropped=1)
            stream(raw[\(lossAfter):], pace=0.0005)
            put(bytes([0, 0, 0, 1, 9, 0xF0]) + raw[0:8])
            stats(); ev('ended', reason='duration', code=0)
            """)
            defer { try? FileManager.default.removeItem(at: rig.dir) }
            let snap = try ReceiveTestSupport.run(pipeline(rig), timeout: 20)
            XCTAssertEqual(snap.bridgeProtocolDropped, 1)
            if expectClean {
                XCTAssertEqual(snap.recordingOutcome, .published(path: rig.record.path),
                               "\(tag): \(snap.recordingTransportLoss ?? "nil")")
                XCTAssertEqual(snap.exitCode, 0, "\(tag): \(snap.failureReason ?? "none")")
                XCTAssertGreaterThan(snap.recordingFrameSpan?.lowerBound ?? 0, 8000 / 64 + 2 * 32)
            } else {
                assertWithheld(snap, rig, phrase: "lost in LiveView reassembly")
                XCTAssertEqual(snap.exitCode, 1)
            }
        }
    }

    // MARK: whole-session Stop and the final statistics

    /// A graceful Stop: the bridge's final statistics, written before `ended`, decide the
    /// whole-session recording. With loss in them it is withheld; without, its confirmed
    /// pictures are published — and the final picture of a silently
    /// ended live stream is itself unconfirmed (no following unit proved its end), so it is
    /// withheld and accounted and the verified prefix is retained as explicitly incomplete.
    /// A Stop the bridge does not confirm (it dies on the interrupt without its final
    /// statistics) leaves the recording unverified, retained, never Saved.
    func testAWholeSessionStopIsDecidedByTheFinalStatistics() throws {
        let cases: [(String, String, String?, RecordingIntegrity)] = [
            ("final-loss", "stats(dropped=2); ev('ended', reason='stop_requested', code=0)", "shed by the bridge writer", .lossPossible),
            ("final-clean", "stats(); ev('ended', reason='stop_requested', code=0)", nil, .verified),
            ("no-final", "os._exit(130)", "without the bridge's final statistics", .evidenceUnavailable),
        ]
        for (tag, onStop, phrase, integrity) in cases {
            let rig = try rig("stop-\(tag)", body: """
            stopping = []
            signal.signal(signal.SIGINT, lambda *a: stopping.append(1))
            stream(raw); mark('sent')
            while not stopping: time.sleep(0.01)
            \(onStop)
            """)
            defer { try? FileManager.default.removeItem(at: rig.dir) }
            let p = pipeline(rig)
            try p.start()
            _ = waitFor(p, timeout: 10) { _ in rig.marked("sent") != nil }
            _ = waitFor(p, timeout: 10) { $0.recordingPicturesSeen >= 46 }
            p.stop()
            let deadline = Date(timeIntervalSinceNow: 20)
            while p.snapshot.exitCode == nil, Date() < deadline { Thread.sleep(forTimeInterval: 0.01) }
            let snap = p.snapshot
            XCTAssertEqual(snap.recordingIntegrity, integrity, tag)
            if let phrase {
                assertWithheld(snap, rig, phrase: phrase)
                XCTAssertEqual(snap.exitCode, 1, tag)
            } else {
                // final-clean: the verified contiguous prefix, explicitly incomplete.
                // The stream ended silently at the end of picture 48's slice: picture 47 is
                // confirmed by picture 48's start code (emitted by the live-end drain), and
                // picture 48's end was proven by nothing but the end of the stream — it is
                // withheld and accounted, never published as verified.
                XCTAssertEqual(snap.picturesWritten, 47, "\(tag): the confirmed pictures")
                XCTAssertEqual(snap.recordingCutoffWithheldPictures, 1,
                               "\(tag): the unconfirmed final picture is withheld and accounted")
                guard case .publishedIncomplete(let path, let reason) = snap.recordingOutcome else {
                    XCTFail("\(tag): expected the verified prefix as incomplete, got \(snap.recordingOutcome)")
                    continue
                }
                XCTAssertTrue(path.contains(".incomplete-"), path)
                XCTAssertTrue(reason.contains("unconfirmed"), reason)
                XCTAssertFalse(FileManager.default.fileExists(atPath: rig.record.path),
                               "never published under the requested name")
                // a_idr_start.h264 is 43,733 bytes: 11 frames of 4,096. Picture 47's end was
                // confirmed by the start code at 43,127 — inside frame 11 — so the span the
                // verdict was made on must still reach that frame.
                XCTAssertEqual(snap.recordingFrameSpan?.upperBound, (43_733 + 4_095) / 4_096,
                               "\(tag): the span covers the frame that confirmed the last admitted picture")
                XCTAssertEqual(snap.exitCode, 1,
                               "\(tag): an incomplete recording is not a complete success: "
                               + "\(snap.failureReason ?? "none")")
            }
        }
    }

    /// The goggles send one access unit per frame, so at a whole-session Stop the last
    /// picture's slice is alone in the final frame, unterminated at the end of the stream.
    /// The span the verdict is made on must reach the frame holding the position that
    /// confirmed the last ADMITTED picture (frame 48 here: picture 47's end was proven by
    /// picture 48's start code). Read before the recorder's live-end drain, the span stopped
    /// one frame short — the correction 927e6d57 made for the then-flushed picture, now
    /// pinned for the withheld-tail contract: the unconfirmed picture 48
    /// itself is withheld and accounted, and the prefix publishes as incomplete.
    func testAWholeSessionStopSpanReachesTheFrameThatConfirmedTheLastPicture() throws {
        let rig = try rig("stop-span", body: #"""
        stopping = []
        signal.signal(signal.SIGINT, lambda *a: stopping.append(1))
        def units(data):
            marks = [i for i in range(len(data) - 3) if data[i:i+3] == b'\x00\x00\x01']
            starts = []
            for i in marks:
                k = i - 1 if i > 0 and data[i - 1] == 0 else i
                starts.append((k, data[i + 3] & 0x1f))
            out, cur, vcl = [], b'', False
            for n, (pos, t) in enumerate(starts):
                end = starts[n + 1][0] if n + 1 < len(starts) else len(data)
                if vcl:
                    out.append(cur); cur, vcl = b'', False
                cur += data[pos:end]
                vcl = vcl or t in (1, 5)
            out.append(cur)
            return out
        aus = units(raw)
        for au in aus:
            put(au)
        mark('sent')
        while not stopping: time.sleep(0.01)
        stats(); ev('ended', reason='stop_requested', code=0)
        """#)
        defer { try? FileManager.default.removeItem(at: rig.dir) }
        let p = pipeline(rig)
        try p.start()
        _ = waitFor(p, timeout: 10) { _ in rig.marked("sent") != nil }
        _ = waitFor(p, timeout: 10) { $0.recordingPicturesSeen >= 46 }
        p.stop()
        let snap = runToEnd(p)
        guard case .publishedIncomplete(let path, _) = snap.recordingOutcome else {
            return XCTFail("expected the verified prefix as incomplete, got \(snap.recordingOutcome)")
        }
        XCTAssertTrue(path.contains(".incomplete-"), path)
        XCTAssertEqual(snap.picturesWritten, 47)
        XCTAssertEqual(snap.recordingCutoffWithheldPictures, 1)
        XCTAssertEqual(snap.recordingFrameSpan, 1...48,
                       "one picture per frame: the span ends at the frame holding the "
                       + "position that confirmed the last admitted picture")
        XCTAssertEqual(snap.recordingIntegrity, .verified)
        XCTAssertEqual(snap.exitCode, 1, snap.failureReason ?? "none")
    }

    // MARK: Cancel while a stopped clip is being verified

    /// Cancel discards: a stopped clip that is still waiting for its evidence leaves no file at
    /// all, even when a loss report arrives with the interrupt (the fake reports loss on SIGINT).
    /// A consistency check: the race it guards (a loss verdict reached in the instant before the
    /// interrupt is seen) is not forced here; the guarantee is the veto's Cancel check.
    func testCancelWhileTheClipIsVerifiedLeavesNoFile() throws {
        let rig = try rig("cancel-verify", body: #"""
        def on_int(*a):
            stats(dropped=1); os._exit(0)
        signal.signal(signal.SIGINT, on_int)
        stream(raw); mark('sent'); wait('go')
        stream(raw); mark('sealed')
        time.sleep(30)
        """#)
        defer { try? FileManager.default.removeItem(at: rig.dir) }
        let p = pipeline(rig, playback: true)
        try p.start()
        try stopAfterFirstPass(p, rig)
        _ = waitFor(p, timeout: 10) { $0.recordingVerificationPending }
        p.cancel()
        let snap = runToEnd(p)
        XCTAssertEqual(snap.recordingOutcome, .cancelled)
        let left = ((try? FileManager.default.contentsOfDirectory(atPath: rig.dir.path)) ?? [])
            .filter { $0.hasSuffix(".mp4") || $0.contains(".unpublished-") || $0.contains(".incomplete-") }
        XCTAssertEqual(left, [], "a Cancel leaves no recording behind")
        XCTAssertEqual(snap.exitCode, 0, snap.failureReason ?? "none")
    }

    // MARK: continued playback

    /// Playback continues while the stopped clip is sealed and waits for its evidence.
    func testPlaybackContinuesWhileTheClipIsFinalised() throws {
        let rig = try rig("playback", body: #"""
        stream(raw); mark('sent'); wait('go')
        for _ in range(3): stream(raw)
        mark('more')
        wait('cover')
        for _ in range(5): stream(raw)
        stats(); wait('end'); stats(); ev('ended', reason='duration', code=0)
        """#)
        defer { try? FileManager.default.removeItem(at: rig.dir) }
        let p = pipeline(rig, playback: true)
        try p.start()
        try stopAfterFirstPass(p, rig)
        let before = waitFor(p, timeout: 10) { _ in rig.marked("more") != nil }
        let later = waitFor(p, timeout: 10) { $0.samplesDelivered >= 48 * 3 }
        XCTAssertEqual(later.recordingOutcome, .none, "the clip is still waiting for its evidence")
        XCTAssertGreaterThan(later.samplesDelivered, before.picturesWritten, "playback kept going")
        try rig.signal("cover")
        let done = waitFor(p, timeout: 15) { $0.recordingOutcome != .none }
        XCTAssertEqual(done.recordingOutcome, .published(path: rig.record.path))
        XCTAssertEqual(done.picturesWritten, 48)
        try rig.signal("end")
        let snap = runToEnd(p)
        XCTAssertGreaterThanOrEqual(snap.samplesDelivered, 48 * 9 - 1)
        XCTAssertEqual(snap.exitCode, 0, snap.failureReason ?? "none")
    }

    private func runToEnd(_ p: ReceivePipeline, timeout: TimeInterval = 20) -> ReceiveSnapshot {
        let snap = waitFor(p, timeout: timeout) { $0.exitCode != nil }
        if snap.exitCode == nil { p.cancel(); XCTFail("the run did not end") }
        return snap
    }

    private func assertWithheld(_ snap: ReceiveSnapshot, _ rig: Rig, phrase: String?,
                                file: StaticString = #filePath, line: UInt = #line) {
        guard case .failed(let reason, let retained?) = snap.recordingOutcome else {
            return XCTFail("expected a withheld, retained recording, got \(snap.recordingOutcome)",
                           file: file, line: line)
        }
        if let phrase {
            XCTAssertTrue(reason.contains(phrase), reason, file: file, line: line)
        }
        XCTAssertTrue(retained.contains(".unpublished-"), retained, file: file, line: line)
        XCTAssertTrue(FileManager.default.fileExists(atPath: retained), file: file, line: line)
        XCTAssertFalse(FileManager.default.fileExists(atPath: rig.record.path),
                       "never published under the requested name", file: file, line: line)
        XCTAssertNotNil(snap.recordingTransportLoss, file: file, line: line)
    }
}
