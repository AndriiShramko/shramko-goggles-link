// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Production-path regressions for bounded bridge termination and reaping, stdout
// EOF versus completion, known in-interval transport loss, the bridge-end synchronisation and
// the discovery deadline. Each test drives the real `ReceivePipeline` (or the built `gl-receive`
// executable) against a supervised fake bridge CHILD PROCESS that speaks the documented channel
// contract. No USB, no libusb, no device: the fake is a Python script that writes frames to
// stdout and JSON events to stderr. Results are device-free simulation, not hardware evidence.
import Darwin
import Foundation
import XCTest
import GogglesLinkPlayback
import GogglesLinkPlayer
@testable import GogglesLinkReceive

final class ProductionCompletionTests: XCTestCase {
    // MARK: harness

    /// Common prelude of every fake bridge: records its pid, `ev` writes one JSON event line,
    /// `frames` writes the fixture as length-prefixed units. argv is ignored on purpose.
    private static let prelude = #"""
    import json, os, signal, struct, sys, time
    from pathlib import Path
    HERE = Path(__file__).resolve().parent
    (HERE / 'child.pid').write_text(str(os.getpid()))
    def ev(e, **k):
        sys.stderr.write(json.dumps({'event': e, **k}) + '\n'); sys.stderr.flush()
    def frames(data, size=4096):
        for i in range(0, len(data), size):
            c = data[i:i+size]
            sys.stdout.buffer.write(struct.pack('<I', len(c)) + c)
        sys.stdout.buffer.flush()
    raw = (HERE / 'sample.h264').read_bytes()

    """#

    private struct Rig {
        let dir: URL
        let script: URL
        var record: URL { dir.appendingPathComponent("clip.mp4") }
        var pidFile: URL { dir.appendingPathComponent("child.pid") }

        func childPID(timeout: TimeInterval = 5) -> pid_t? {
            let deadline = Date(timeIntervalSinceNow: timeout)
            while Date() < deadline {
                if let text = try? String(contentsOf: pidFile, encoding: .utf8),
                   let pid = pid_t(text.trimmingCharacters(in: .whitespacesAndNewlines)) { return pid }
                Thread.sleep(forTimeInterval: 0.01)
            }
            return nil
        }
    }

    private func rig(_ tag: String, body: String, fixture: String = "a_idr_start.h264") throws -> Rig {
        let dir = try ReceiveTestSupport.scratch(tag)
        try ReceiveTestSupport.fixture(fixture).write(to: dir.appendingPathComponent("sample.h264"))
        let script = dir.appendingPathComponent("fake_bridge.py")
        try (Self.prelude + body).write(to: script, atomically: true, encoding: .utf8)
        return Rig(dir: dir, script: script)
    }

    private func pipeline(_ rig: Rig, record: Bool,
                          configure: (inout ReceivePipeline.Configuration) -> Void = { _ in })
        -> ReceivePipeline {
        var config = ReceivePipeline.Configuration(
            timing: .nominal, playbackEnabled: false,
            recordingURL: record ? rig.record : nil)
        configure(&config)
        return ReceivePipeline(
            configuration: config,
            source: .usbBridge(UsbBridgeConfiguration(
                pythonPath: "/usr/bin/python3", bridgeScriptPath: rig.script.path, bus: 1, portPath: [1])),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
    }

    private func waitFor(_ pipeline: ReceivePipeline, timeout: TimeInterval,
                       _ condition: (ReceiveSnapshot) -> Bool) -> ReceiveSnapshot {
        let deadline = Date(timeIntervalSinceNow: timeout)
        while Date() < deadline {
            let snap = pipeline.snapshot
            if condition(snap) { return snap }
            Thread.sleep(forTimeInterval: 0.005)
        }
        return pipeline.snapshot
    }

    /// True when no process with this pid exists any more (reaped; not even a zombie of ours).
    private func isGone(_ pid: pid_t) -> Bool {
        kill(pid, 0) == -1 && errno == ESRCH
    }

    private func files(in dir: URL) -> [String] {
        (try? FileManager.default.contentsOfDirectory(atPath: dir.path)) ?? []
    }

    // MARK: bounded termination and reaping

    /// A child that ignores SIGINT and SIGTERM. Cancel must not report
    /// a terminal result until the escalation has reaped it (SIGKILL at +4 s); the terminal
    /// snapshot itself carries the exit status, and the pid is gone.
    func testCancelReportsOnlyAfterAStubbornChildIsReaped() throws {
        let rig = try rig("x2-cancel", body: #"""
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        ev('state', state='streaming')
        time.sleep(30)
        """#)
        defer { TerminalCleanup.removeRig(rig.dir) }
        let p = pipeline(rig, record: false)
        try p.start()
        let pid = rig.childPID()
        defer { if p.snapshot.exitCode == nil { p.cancel() } }
        _ = waitFor(p, timeout: 5) { $0.transportState == "streaming" }
        let started = Date()
        p.cancel()
        let terminal = waitFor(p, timeout: 12) { $0.exitCode != nil }
        let elapsed = Date().timeIntervalSince(started)
        XCTAssertEqual(terminal.exitCode, 0, "a clean Cancel: \(terminal.failureReason ?? "none")")
        XCTAssertTrue(terminal.cancelled)
        XCTAssertEqual(terminal.bridgeExitCode, SIGKILL,
                       "the terminal result already carries the reaped child's status")
        XCTAssertGreaterThanOrEqual(elapsed, 3.5, "the escalation reached SIGKILL before the result")
        XCTAssertLessThan(elapsed, 9, "bounded by the reap bound")
        if let pid { XCTAssertTrue(isGone(pid), "no unaccounted child after the terminal result") }
        else { XCTFail("the fake bridge never recorded its pid") }
    }

    /// The bounded failure disposition: when even the reap bound elapses, the run is reported as
    /// a failure naming the child — never as a clean Cancel while the child may still be running.
    func testACancelWhoseChildIsNotReapedInTheBoundIsAFailure() throws {
        let rig = try rig("x2-unreaped", body: #"""
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        ev('state', state='streaming')
        time.sleep(30)
        """#)
        defer { TerminalCleanup.removeRig(rig.dir) }
        let p = pipeline(rig, record: false)
        p.bridgeReapBoundMillis = 300   // shorter than the SIGKILL step on purpose
        try p.start()
        let pid = rig.childPID()
        defer { if p.snapshot.exitCode == nil { p.cancel() } }
        _ = waitFor(p, timeout: 5) { $0.transportState == "streaming" }
        p.cancel()
        let terminal = waitFor(p, timeout: 5) { $0.exitCode != nil }
        XCTAssertEqual(terminal.exitCode, 1, "an unconfirmed reap is not a clean Cancel")
        XCTAssertNil(terminal.bridgeExitCode)
        XCTAssertTrue(terminal.failureReason?.contains("not confirmed reaped") == true,
                      "reason: \(terminal.failureReason ?? "nil")")
        if let pid { XCTAssertTrue(terminal.failureReason?.contains("pid \(pid)") == true) }
        // The supervisor still completes its escalation and reaps the child afterwards.
        let later = waitFor(p, timeout: 8) { $0.bridgeExitCode != nil }
        XCTAssertEqual(later.bridgeExitCode, SIGKILL)
    }

    /// An unusable output destination (an occupied raw-capture path) refuses the start before
    /// any child is spawned: nothing is left running, the occupied file is untouched, and the
    /// snapshot is terminal.
    func testAnUnusableDestinationRefusesTheStartBeforeTheChildIsSpawned() throws {
        let rig = try rig("x2-startup", body: #"""
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        time.sleep(30)
        """#)
        defer { TerminalCleanup.removeRig(rig.dir) }
        let occupied = rig.dir.appendingPathComponent("raw.h264")
        try Data([1]).write(to: occupied)
        let p = pipeline(rig, record: false) { $0.rawCaptureURL = occupied }
        XCTAssertThrowsError(try p.start())
        let snap = p.snapshot
        XCTAssertEqual(snap.exitCode, 1, "a failed start is terminal")
        XCTAssertTrue(snap.failureReason?.contains("already exists") == true, snap.failureReason ?? "nil")
        XCTAssertNil(snap.bridgeExitCode, "no child was started")
        if rig.childPID(timeout: 0.5) != nil {
            p.cancel()
            XCTFail("a child was spawned for a start that could not succeed")
        }
        XCTAssertEqual(try Data(contentsOf: occupied), Data([1]), "create-only: untouched")
    }

    /// Automatic timing creates the recorder only once the stream's timing resolves; the
    /// occupied recording destination must still refuse the start up front.
    func testAnOccupiedRecordingDestinationRefusesAnAutomaticTimingStart() throws {
        let rig = try rig("auto-occupied", body: #"""
        frames(raw)
        time.sleep(5)
        """#)
        defer { try? FileManager.default.removeItem(at: rig.dir) }
        try Data([7]).write(to: rig.record)
        let p = pipeline(rig, record: true) { $0.timing = .automatic }
        XCTAssertThrowsError(try p.start())
        XCTAssertNil(p.snapshot.bridgeExitCode)
        XCTAssertNil(rig.childPID(timeout: 0.5), "no child was started")
        XCTAssertEqual(try Data(contentsOf: rig.record), Data([7]))
    }

    /// The raw capture is created exclusively: a link at its path is refused, and a missing
    /// folder is a startup failure. A start that fails after creating it removes the empty file.
    func testTheRawCaptureIsCreatedExclusively() throws {
        let rig = try rig("raw-excl", body: "time.sleep(1)\n")
        defer { try? FileManager.default.removeItem(at: rig.dir) }
        let target = rig.dir.appendingPathComponent("target.bin")
        try Data([9]).write(to: target)
        let link = rig.dir.appendingPathComponent("link.h264")
        try FileManager.default.createSymbolicLink(at: link, withDestinationURL: target)
        XCTAssertThrowsError(try pipeline(rig, record: false) { $0.rawCaptureURL = link }.start())
        XCTAssertEqual(try Data(contentsOf: target), Data([9]), "the link's target is untouched")
        let missing = rig.dir.appendingPathComponent("absent/raw.h264")
        let p = pipeline(rig, record: false) { $0.rawCaptureURL = missing }
        XCTAssertThrowsError(try p.start())
        XCTAssertTrue(p.snapshot.failureReason?.contains("does not exist") == true)
        // A spawn failure after the capture was created: the empty capture does not survive.
        let raw = rig.dir.appendingPathComponent("raw.h264")
        var config = ReceivePipeline.Configuration(timing: .nominal, playbackEnabled: false)
        config.rawCaptureURL = raw
        let broken = ReceivePipeline(
            configuration: config,
            source: .usbBridge(UsbBridgeConfiguration(
                pythonPath: rig.dir.appendingPathComponent("no-such-python").path,
                bridgeScriptPath: rig.script.path, bus: 1, portPath: [1])),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        XCTAssertThrowsError(try broken.start())
        XCTAssertFalse(FileManager.default.fileExists(atPath: raw.path), "no empty capture left behind")
    }

    /// A later session is unaffected by an earlier, stubborn one.
    func testALaterSessionIsUnaffectedByAnEarlierStubbornCancel() throws {
        let first = try rig("fa08-first", body: #"""
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        ev('state', state='streaming')
        frames(raw)
        time.sleep(30)
        """#)
        defer { TerminalCleanup.removeRig(first.dir) }
        let a = pipeline(first, record: true)
        try a.start()
        let pidA = first.childPID()
        defer { if a.snapshot.exitCode == nil { a.cancel() } }
        // The snapshot's written count refreshes per received chunk; once streaming, give the
        // recorder a moment to have work in flight, then Cancel.
        _ = waitFor(a, timeout: 5) { $0.transportState == "streaming" }
        Thread.sleep(forTimeInterval: 0.5)
        a.cancel()
        let endA = waitFor(a, timeout: 12) { $0.exitCode != nil }
        XCTAssertEqual(endA.exitCode, 0)
        XCTAssertEqual(endA.recordingOutcome, .cancelled)
        if let pidA { XCTAssertTrue(isGone(pidA), "the first child is gone before the next session") }
        XCTAssertFalse(files(in: first.dir).contains { $0.hasPrefix("clip") }, "Cancel leaves no file")

        let second = try rig("fa08-second", body: #"""
        ev('state', state='streaming')
        frames(raw)
        # A proven complete tail and truthful terminal statistics, as the
        # production bridge delivers them.
        sys.stdout.buffer.write(struct.pack('<I', 14) + bytes([0, 0, 0, 1, 9, 0xF0]) + raw[0:8])
        sys.stdout.buffer.flush()
        ev('stats', units=12, accepted=12, dropped=0,
           protocol_dropped=0, refused_after_error=0, framing_skipped_bytes=0, framing_errors=0, stalls=0)
        ev('ended', reason='duration', code=0)
        """#)
        defer { try? FileManager.default.removeItem(at: second.dir) }
        let endB = try ReceiveTestSupport.run(pipeline(second, record: true), timeout: 20)
        XCTAssertEqual(endB.exitCode, 0, "failure: \(endB.failureReason ?? "none")")
        XCTAssertNil(endB.failureReason)
        XCTAssertEqual(endB.recordingOutcome, .published(path: second.record.path))
        XCTAssertEqual(endB.picturesWritten, 48)
    }

    // MARK: stdout EOF is not completion

    /// On Stop the child closes stdout but keeps running. The run must
    /// not publish complete; the verified prefix is kept as incomplete; the child is reaped
    /// before the terminal result.
    func testStdoutClosedWithoutTheChildExitingIsNotComplete() throws {
        let rig = try rig("x3-eof", body: #"""
        stopped = False
        def request_stop(*_):
            global stopped
            stopped = True
        signal.signal(signal.SIGINT, request_stop)
        ev('state', state='streaming')
        frames(raw, 256)
        end = time.monotonic() + 20
        while not stopped and time.monotonic() < end:
            time.sleep(0.01)
        os.close(sys.stdout.fileno())
        while time.monotonic() < end:
            time.sleep(0.01)
        os._exit(17)
        """#)
        defer { TerminalCleanup.removeRig(rig.dir) }
        let p = pipeline(rig, record: true)
        try p.start()
        let pid = rig.childPID()
        defer { if p.snapshot.exitCode == nil { p.cancel() } }
        _ = waitFor(p, timeout: 5) { $0.picturesWritten > 0 }
        p.stop()
        let terminal = waitFor(p, timeout: 15) { $0.exitCode != nil }
        XCTAssertEqual(terminal.exitCode, 1)
        XCTAssertNotNil(terminal.bridgeExitCode, "reaped before the terminal result")
        XCTAssertTrue(terminal.failureReason?.contains("did not exit") == true,
                      "reason: \(terminal.failureReason ?? "nil")")
        // The child never delivered its final statistics, so loss inside the received prefix
        // cannot be ruled out: the prefix is kept, but retained as unverified, not published.
        guard case .failed(let reason, let path?) = terminal.recordingOutcome else {
            return XCTFail("expected the prefix retained as unverified, got \(terminal.recordingOutcome)")
        }
        XCTAssertTrue(reason.contains("final statistics"), reason)
        XCTAssertTrue(path.contains(".unpublished-"))
        XCTAssertTrue(FileManager.default.fileExists(atPath: path))
        XCTAssertFalse(FileManager.default.fileExists(atPath: rig.record.path), "never the requested name")
        if let pid { XCTAssertTrue(isGone(pid)) }
    }

    /// An exit 0 after video with no `ended` announcement is an unexpected end, not completion.
    func testAnUnannouncedExitAfterVideoIsNotComplete() throws {
        let rig = try rig("x3-unannounced", body: #"""
        ev('state', state='streaming')
        frames(raw)
        ev('stats', units=1, dropped=0)
        """#)
        defer { try? FileManager.default.removeItem(at: rig.dir) }
        let snap = try ReceiveTestSupport.run(pipeline(rig, record: true), timeout: 20)
        XCTAssertEqual(snap.exitCode, 1)
        XCTAssertEqual(snap.bridgeExitCode, 0)
        XCTAssertNil(snap.bridgeEndReason)
        XCTAssertTrue(snap.failureReason?.contains("did not confirm completion") == true,
                      "reason: \(snap.failureReason ?? "nil")")
        if case .published = snap.recordingOutcome { XCTFail("stdout EOF + exit 0 is not completion") }
        XCTAssertFalse(FileManager.default.fileExists(atPath: rig.record.path))
    }

    /// Clean control: the same stream with the bridge's positive announcement and no
    /// loss publishes complete under the requested name. The fake speaks
    /// the protocol truthfully on both sides of the contract: its terminal statistics carry
    /// the real written-unit count, and the stream's last picture is confirmed by a
    /// following access-unit delimiter before the end — a proven complete tail.
    func testAnAnnouncedLossFreeEndPublishesComplete() throws {
        let rig = try rig("clean", body: #"""
        ev('state', state='streaming')
        frames(raw)
        # The delimiter closes picture 48; the first bytes of the next parameter set
        # terminate the delimiter, so the tail is confirmed during the feed.
        sys.stdout.buffer.write(struct.pack('<I', 14) + bytes([0, 0, 0, 1, 9, 0xF0]) + raw[0:8])
        sys.stdout.buffer.flush()
        ev('stats', units=12, accepted=12, bytes=len(raw) + 14, dropped=0, refused_after_error=0,
           protocol_dropped=0, framing_skipped_bytes=0, framing_errors=0, stalls=0)
        ev('ended', reason='duration', code=0)
        """#)
        defer { try? FileManager.default.removeItem(at: rig.dir) }
        let snap = try ReceiveTestSupport.run(pipeline(rig, record: true), timeout: 20)
        XCTAssertEqual(snap.exitCode, 0, "failure: \(snap.failureReason ?? "none")")
        XCTAssertNil(snap.failureReason)
        XCTAssertNil(snap.recordingTransportLoss)
        XCTAssertEqual(snap.recordingOutcome, .published(path: rig.record.path))
        XCTAssertEqual(snap.picturesWritten, 48)
        XCTAssertEqual(snap.bridgeExitCode, 0)
    }

    // MARK: known transport loss inside the recording interval

    /// Every transport-loss class the bridge reports withholds publication under any name: the
    /// finalised file is retained under the visible unpublished name and reported. Units are not
    /// pictures, so no prefix is claimed verified.
    func testEachReportedTransportLossClassWithholdsPublication() throws {
        let classes: [(String, String)] = [
            ("dropped", "shed by the bridge writer"),
            ("refused_after_error", "refused after a bridge output error"),
            ("protocol_dropped", "lost in LiveView reassembly"),
            ("framing_skipped_bytes", "skipped by RNDIS framing"),
            ("framing_errors", "RNDIS framing error"),
            ("stalls", "picture stall"),
        ]
        for (field, phrase) in classes {
            let rig = try rig("x4-\(field)", body: """
            ev('state', state='streaming')
            frames(raw)
            time.sleep(0.2)
            loss = dict(dropped=0, protocol_dropped=0, refused_after_error=0,
                        framing_skipped_bytes=0, framing_errors=0, stalls=0)
            loss['\(field)'] = 2
            n = (len(raw) + 4095) // 4096
            ev('stats', units=n, accepted=n, **loss)
            ev('ended', reason='duration', code=0)
            """)
            defer { try? FileManager.default.removeItem(at: rig.dir) }
            let snap = try ReceiveTestSupport.run(pipeline(rig, record: true), timeout: 20)
            XCTAssertEqual(snap.exitCode, 1, "\(field): a withheld recording is exit 1")
            XCTAssertTrue(snap.recordingTransportLoss?.contains(phrase) == true,
                          "\(field): \(snap.recordingTransportLoss ?? "nil")")
            guard case .failed(let reason, let retained?) = snap.recordingOutcome else {
                XCTFail("\(field): expected a withheld, retained recording, got \(snap.recordingOutcome)")
                continue
            }
            XCTAssertTrue(reason.contains("transport reported loss"), "\(field): \(reason)")
            XCTAssertTrue(retained.contains(".unpublished-"), "\(field): \(retained)")
            XCTAssertTrue(FileManager.default.fileExists(atPath: retained), "\(field): retained file named")
            XCTAssertFalse(FileManager.default.fileExists(atPath: rig.record.path), "\(field): never published")
            XCTAssertFalse(files(in: rig.dir).contains { $0.contains(".incomplete-") },
                           "\(field): not claimed as a verified prefix either")
        }
    }

    /// The final source picture is dropped by the bridge writer. The
    /// supervisor's pictures look like a clean clip; the reported loss must still block it.
    /// (With the live-end tail rule the count is 46: the dropped unit carried the start code that
    /// would have confirmed picture 46's successor chain — slice 47's NAL reaches the end
    /// unterminated, so the live-end drain confirms picture 46 and withholds picture 47,
    /// whose end nothing proved, on top of the reported loss of picture 48.)
    func testAKnownDropOfTheFinalPictureCannotPublishComplete() throws {
        let rig = try rig("x4-final", body: #"""
        import re
        nals = list(re.finditer(b'\x00\x00(?:\x00)?\x01', raw))
        last = nals[-1]
        assert raw[last.end()] & 31 == 1
        prefix = raw[:last.start()]
        ev('state', state='streaming')
        sys.stdout.buffer.write(struct.pack('<I', len(prefix)) + prefix)
        sys.stdout.buffer.flush()
        time.sleep(0.5)
        ev('stats', units=1, accepted=2, dropped=1, write_timeouts=1, write_bound_enforced=True,
           output_failed=False, protocol_dropped=0, refused_after_error=0, framing_skipped_bytes=0, framing_errors=0, stalls=0)
        ev('ended', reason='duration', code=0)
        """#)
        defer { try? FileManager.default.removeItem(at: rig.dir) }
        let snap = try ReceiveTestSupport.run(pipeline(rig, record: true), timeout: 20)
        XCTAssertEqual(snap.bridgeDropped, 1)
        XCTAssertEqual(snap.picturesWritten, 46)
        XCTAssertEqual(snap.recordingCutoffWithheldPictures, 1,
                       "the picture whose end the dropped unit never confirmed is withheld")
        if case .published = snap.recordingOutcome {
            XCTFail("the transport reported loss of the final source picture")
        }
        if case .publishedIncomplete = snap.recordingOutcome {
            XCTFail("the loss position is unknown: no prefix is verified")
        }
        XCTAssertEqual(snap.exitCode, 1)
    }

    // Loss reported after an intentional "stop recording" is attributed by its position in
    // the frame stream, not by when the report arrives: see `RecordingIntegrityTests`
    // (`testALossAfterTheCoveredEndDoesNotTaintTheClip` and the delayed-report case).

    func testTheLossTallyReportsOnlyIncreasesSinceTheBaseline() {
        typealias Tally = RecordingLossAttribution.Tally
        var base = Tally()
        base.writerDropped = 2
        base.framingSkippedBytes = 10
        var now = base
        XCTAssertEqual(now.increases(since: base), [], "unchanged counters are no loss")
        now.writerDropped = 5
        now.stalls = 1
        XCTAssertEqual(now.increases(since: base), [
            "3 unit(s) shed by the bridge writer",
            "1 picture stall(s) with re-subscription",
        ])
    }

    // MARK: synchronisation — exit code and failure classification

    /// A consistency check of the single critical section in `noteBridgeEnd`: no snapshot shows a
    /// non-zero bridge exit without the failure it implies. (A passing run is not a proof of the
    /// absence of a race; the guarantee is structural — both are written under one lock.)
    func testANonZeroBridgeExitIsNeverVisibleWithoutItsFailure() throws {
        let rig = try rig("sync-exit", body: #"""
        ev('state', state='streaming')
        frames(raw)
        os._exit(3)
        """#)
        defer { try? FileManager.default.removeItem(at: rig.dir) }
        let p = pipeline(rig, record: true)
        try p.start()
        var inconsistent = 0
        var observed = 0
        let deadline = Date(timeIntervalSinceNow: 20)
        while Date() < deadline {
            let snap = p.snapshot
            if let code = snap.bridgeExitCode {
                observed += 1
                if code != 0 && snap.failureReason == nil { inconsistent += 1 }
            }
            if snap.exitCode != nil { break }
        }
        XCTAssertGreaterThan(observed, 0)
        XCTAssertEqual(inconsistent, 0)
        XCTAssertEqual(p.snapshot.exitCode, 1)
    }

    /// Every event the child wrote reaches the owner before `onEnd`: the `ended` announcement that
    /// completion now depends on can never be parsed after the exit is reported. The child floods
    /// stderr and exits immediately after its last line, 25 times. (A consistency check of the
    /// ordered stderr drain; the guarantee is that the exit is recorded after stderr EOF.)
    func testTheEndedAnnouncementIsDeliveredBeforeTheExitIsReported() throws {
        let rig = try rig("stderr-order", body: #"""
        for i in range(400):
            ev('log', text='filler %d %s' % (i, 'x' * 200))
        ev('ended', reason='duration', code=0)
        os._exit(0)
        """#)
        defer { try? FileManager.default.removeItem(at: rig.dir) }
        final class Box: @unchecked Sendable {
            private let lock = NSLock()
            private var ended = false
            private var seenAtEnd: Bool?
            func sawEnded() { lock.lock(); ended = true; lock.unlock() }
            func atEnd() { lock.lock(); seenAtEnd = ended; lock.unlock() }
            var result: Bool? { lock.lock(); defer { lock.unlock() }; return seenAtEnd }
        }
        var late = 0
        for _ in 0..<25 {
            let box = Box()
            let done = DispatchSemaphore(value: 0)
            let bridge = UsbBridgeProcess(
                configuration: UsbBridgeConfiguration(pythonPath: "/usr/bin/python3",
                                                      bridgeScriptPath: rig.script.path,
                                                      bus: 1, portPath: [1]),
                queue: UnitTransferQueue(),
                onEvent: { event in if event.event == "ended" { box.sawEnded() } },
                onEnd: { _ in box.atEnd(); done.signal() })
            try bridge.start()
            XCTAssertEqual(done.wait(timeout: .now() + 10), .success)
            if box.result != true { late += 1 }
        }
        XCTAssertEqual(late, 0, "an `ended` line was delivered after the exit was reported")
    }

    // MARK: discovery deadline

    /// The child answers and closes both pipes, then keeps
    /// running. The deadline covers the child's exit, so it enters timeout handling and is
    /// stopped, well before its own 1.2 s sleep ends.
    func testTheDiscoveryDeadlineIncludesTheChildExit() throws {
        let dir = try ReceiveTestSupport.scratch("discovery-exit")
        defer { try? FileManager.default.removeItem(at: dir) }
        let script = dir.appendingPathComponent("fake-list.py")
        try #"""
        import os, time
        os.write(1, b'[]\n')
        os.close(1)
        os.close(2)
        time.sleep(1.2)
        os._exit(0)
        """#.write(to: script, atomically: true, encoding: .utf8)
        let started = Date()
        let result = BridgeDiscovery.discover(
            configuration: BridgeDiscoveryConfiguration(pythonPath: "/usr/bin/python3",
                                                        bridgeScriptPath: script.path),
            timeout: 0.25)
        let elapsed = Date().timeIntervalSince(started)
        XCTAssertTrue(result.diagnostic?.contains("did not answer") == true,
                      "diagnostic: \(result.diagnostic ?? "nil")")
        XCTAssertLessThan(elapsed, 1.0, "stopped at the deadline, not after the child's own exit")
    }

    /// Clean control: a discovery child that answers and exits promptly is not stopped.
    func testAPromptDiscoveryIsNotStopped() throws {
        let dir = try ReceiveTestSupport.scratch("discovery-prompt")
        defer { try? FileManager.default.removeItem(at: dir) }
        let script = dir.appendingPathComponent("fake-list.py")
        try #"""
        import sys
        sys.stdout.write('[{"bus": 2, "port_path": [1, 3]}]\n')
        """#.write(to: script, atomically: true, encoding: .utf8)
        let result = BridgeDiscovery.discover(
            configuration: BridgeDiscoveryConfiguration(pythonPath: "/usr/bin/python3",
                                                        bridgeScriptPath: script.path),
            timeout: 10)
        XCTAssertNil(result.diagnostic)
        XCTAssertEqual(result.candidates, [BridgeDeviceCandidate(bus: 2, portPath: [1, 3])])
    }

    // MARK: the gl-receive production entry point

    private final class Token {}
    private var glReceive: URL {
        Bundle(for: Token.self).bundleURL.deletingLastPathComponent().appendingPathComponent("gl-receive")
    }

    private struct CommandRun {
        let process: Process
        let out: URL
        var stdout: String { (try? String(contentsOf: out, encoding: .utf8)) ?? "" }
    }

    private func launch(_ rig: Rig, extra: [String] = []) throws -> CommandRun {
        guard FileManager.default.isExecutableFile(atPath: glReceive.path) else {
            throw XCTSkip("gl-receive executable not built beside the XCTest bundle")
        }
        let process = Process()
        process.executableURL = glReceive
        process.arguments = ["--usb", "--bus", "1", "--port-path", "1", "--python", "/usr/bin/python3",
                             "--bridge", rig.script.path, "--nominal"] + extra
        let out = rig.dir.appendingPathComponent("out.log")
        FileManager.default.createFile(atPath: out.path, contents: Data())
        let handle = try FileHandle(forWritingTo: out)
        process.standardOutput = handle
        process.standardError = FileHandle.nullDevice
        process.standardInput = FileHandle.nullDevice
        defer { try? handle.close() }
        try process.run()
        return CommandRun(process: process, out: out)
    }

    private func waitForExit(_ process: Process, timeout: TimeInterval) -> Bool {
        let deadline = Date(timeIntervalSinceNow: timeout)
        while process.isRunning, Date() < deadline { Thread.sleep(forTimeInterval: 0.01) }
        return !process.isRunning
    }

    /// The command exits on the pipeline's terminal result; with a stubborn child that result now
    /// waits for the reap, so after a Ctrl-C (Cancel) the command never leaves its child behind.
    func testTheCommandsCancelNeverLeavesItsChildBehind() throws {
        let rig = try rig("cmd-cancel", body: #"""
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        ev('state', state='streaming')
        time.sleep(30)
        """#)
        defer { TerminalCleanup.removeRig(rig.dir) }
        let run = try launch(rig)
        let pid = rig.childPID()
        defer { TerminalCleanup.settleOwned(run.process) }
        let ready = Date(timeIntervalSinceNow: 5)
        while !run.stdout.contains("streaming"), Date() < ready { Thread.sleep(forTimeInterval: 0.01) }
        run.process.interrupt()
        guard waitForExit(run.process, timeout: 12) else { return XCTFail("CLI timed out") }
        XCTAssertEqual(run.process.terminationStatus, 0, "a clean Cancel")
        XCTAssertTrue(run.stdout.contains("\"bridgeExitCode\":9"), "the terminal snapshot names the reap")
        if let pid { XCTAssertTrue(isGone(pid), "the command exited with its child still running") }
        else { XCTFail("the fake bridge never recorded its pid") }
    }

    /// The command does not report success when the child closed stdout but did not exit: it is
    /// a failure (exit 1), the child is reaped first, and the received prefix is kept — retained
    /// as unverified, because the child never delivered the statistics that could rule out loss.
    func testTheCommandReportsAnUnfinishedChildAsAFailure() throws {
        let rig = try rig("cmd-eof", body: #"""
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        ev('state', state='streaming')
        frames(raw)
        os.close(sys.stdout.fileno())
        time.sleep(30)
        """#)
        defer { TerminalCleanup.removeRig(rig.dir) }
        let run = try launch(rig, extra: ["--record", rig.record.path])
        let pid = rig.childPID()
        defer { TerminalCleanup.settleOwned(run.process) }
        guard waitForExit(run.process, timeout: 20) else { return XCTFail("CLI timed out") }
        XCTAssertEqual(run.process.terminationStatus, 1)
        XCTAssertTrue(run.stdout.contains("did not exit"), String(run.stdout.suffix(600)))
        XCTAssertFalse(FileManager.default.fileExists(atPath: rig.record.path), "never the requested name")
        XCTAssertTrue(files(in: rig.dir).contains { $0.contains(".unpublished-") }, "the prefix is kept, unverified")
        XCTAssertFalse(files(in: rig.dir).contains { $0.contains(".incomplete-") }, "not claimed verified")
        if let pid { XCTAssertTrue(isGone(pid)) }
    }
}
