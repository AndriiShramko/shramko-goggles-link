// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Transport termination.
//
// Graceful Stop, Cancel, natural end, failed startup and bounded shutdown over the
// supervised bridge process.
//
// Deterministic and offline: a real VideoToolbox-encoded stream, the real receiver, player
// and AVAssetWriter, and a fake bridge process that speaks the documented channel
// contract. No hardware, no network, no libusb.
import AVFoundation
import CoreMedia
import Foundation
import XCTest
import GogglesLinkPlayback
import GogglesLinkPlayer
import GogglesLinkRecorder
@testable import GogglesLinkReceive

// MARK: - transport termination

final class ReceiveTerminationTests: XCTestCase {
    private func python() -> String { "/usr/bin/python3" }

    /// Scratch directories this test created, checked for orphaned bridge children at the end.
    private var scratches: [URL] = []

    private func scratch(_ tag: String) throws -> URL {
        let dir = try ReceiveTestSupport.scratch(tag)
        scratches.append(dir)
        return dir
    }

    override func tearDown() {
        super.tearDown()
        // A bridge child that outlives its test is a supervisor defect. Checked here so a
        // recurrence names the test instead of leaving a stray process behind silently.
        // Bounded: a graceful stop and a cancel both ask the child to stop, and a child that
        // needs a moment after the pipeline reports its exit is not a leak.
        for dir in scratches {
            var found = ""
            let deadline = Date(timeIntervalSinceNow: 10)
            while Date() < deadline {
                found = Self.pgrep(dir.path)
                if found.isEmpty { break }
                Thread.sleep(forTimeInterval: 0.05)
            }
            XCTAssertTrue(found.isEmpty, "a bridge child outlived the test: \(found)")
            try? FileManager.default.removeItem(at: dir)
        }
        scratches.removeAll()
    }

    private static func pgrep(_ pattern: String) -> String {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/pgrep")
        process.arguments = ["-f", pattern]
        let out = Pipe()
        process.standardOutput = out
        do { try process.run() } catch { return "" }
        let data = out.fileHandleForReading.readDataToEndOfFile()
        process.waitUntilExit()
        return String(decoding: data, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
    }

    /// A fake bridge speaking the documented channel contract. It writes `units` length-prefixed
    /// frames taken from `stream`, then either exits at once (`exitImmediately`, the natural-EOF
    /// shape) or waits for SIGINT / stdin close and marks `<dir>/bridge-stopped`. With
    /// `writeMarker` it marks `<dir>/bridge-written` after the last frame, so a test can be sure
    /// everything the bridge produced already exists before it asks the pipeline to stop.
    /// With `tailAud` it appends one unit holding the next access unit's
    /// delimiter plus the first bytes of the following parameter set, so the stream's last
    /// picture is confirmed by real following bytes — a proven complete tail at a live end —
    /// and its truthful statistics count that unit.
    private func fakeBridge(in dir: URL, stream: URL, units: Int,
                            exitImmediately: Bool, writeMarker: Bool,
                            stopMarker: Bool, tailAud: Bool = false) throws -> URL {
        let script = dir.appendingPathComponent("fake_bridge.py")
        let writtenPath = dir.appendingPathComponent("bridge-written").path
        let stoppedPath = dir.appendingPathComponent("bridge-stopped").path
        let markWritten = writeMarker ? "open(\(py(writtenPath)), 'w').close()" : "pass"
        let exitLine = exitImmediately
            ? "sys.stdout.buffer.flush(); ev('ended', reason='stop_requested', code=0); os._exit(0)" : "pass"
        let markStopped = stopMarker ? "open(\(py(stoppedPath)), 'w').close()" : "pass"
        let tailLine = tailAud
            ? "sys.stdout.buffer.write(struct.pack('<I', 14) + bytes([0, 0, 0, 1, 9, 0xF0]) + data[0:8]); sys.stdout.buffer.flush(); written += 1"
            : "pass"
        let body = """
        import sys, os, struct, json, signal, threading, argparse
        p = argparse.ArgumentParser()
        p.add_argument('--bus', type=int); p.add_argument('--port-path')
        p.add_argument('--watch-parent', action='store_true'); p.add_argument('--duration', type=float)
        p.add_argument('--libusb'); p.add_argument('--upstream'); p.add_argument('--raw-bulk')
        args = p.parse_args()
        def ev(e, **k):
            sys.stderr.write(json.dumps({'event': e, **k}) + '\\n'); sys.stderr.flush()
        # The SIGINT handler is installed BEFORE writing frames, so a Stop that arrives while
        # the bridge is still producing its stream is never missed, as in the production
        # bridge. The stdin watcher is started only when the bridge will actually wait for a
        # stop: it blocks in `read()`, and `Py_FinalizeEx` aborts (SIGABRT) if a daemon thread
        # is still in that call at interpreter shutdown.
        stop = threading.Event()
        def onsig(*a): stop.set()
        signal.signal(signal.SIGINT, onsig)
        data = open(\(py(stream.path)), 'rb').read()
        n = \(units)
        step = max(1, (len(data) + n - 1) // n)
        ev('state', state='starting')
        ev('state', state='streaming')
        written = 0
        for i in range(0, len(data), step):
            chunk = data[i:i+step]
            sys.stdout.buffer.write(struct.pack('<I', len(chunk)) + chunk)
            sys.stdout.buffer.flush(); written += 1
        \(tailLine)
        \(markWritten)
        ev('stats', units=written, accepted=written, bytes=len(data) + \(tailAud ? 14 : 0), dropped=0,
           protocol_dropped=0, refused_after_error=0, framing_skipped_bytes=0, framing_errors=0, stalls=0)
        \(exitLine)
        def watch():
            try:
                while sys.stdin.buffer.read(4096): pass
            except Exception: pass
            stop.set()
        threading.Thread(target=watch, daemon=True).start()
        while not stop.is_set():
            stop.wait(0.02)
        \(markStopped)
        ev('ended', reason='stop_requested', code=0)
        ev('state', state='stopped'); ev('exit', code=0)
        """
        try body.write(to: script, atomically: true, encoding: .utf8)
        return script
    }

    /// A Python string literal for a path (single quoted, escaped) — kept out of the Swift
    /// multi-line string so an apostrophe in a temporary path can never break the script.
    private func py(_ path: String) -> String {
        "'" + path.replacingOccurrences(of: "\\", with: "\\\\")
                 .replacingOccurrences(of: "'", with: "\\'") + "'"
    }

    private func configuration(_ record: URL?, playback: Bool = true,
                               pace: Bool = true) -> ReceivePipeline.Configuration {
        ReceivePipeline.Configuration(timing: .nominal, playbackEnabled: playback,
                                      recordingURL: record, allowSoftwareFallback: true,
                                      pacePlayback: pace)
    }

    private func waitForFile(_ url: URL, timeout: TimeInterval = 10) -> Bool {
        let deadline = Date(timeIntervalSinceNow: timeout)
        while Date() < deadline {
            if FileManager.default.fileExists(atPath: url.path) { return true }
            Thread.sleep(forTimeInterval: 0.01)
        }
        return false
    }

    private func waitForExit(_ pipeline: ReceivePipeline, timeout: TimeInterval = 30) throws -> ReceiveSnapshot {
        let deadline = Date(timeIntervalSinceNow: timeout)
        while Date() < deadline {
            let snap = pipeline.snapshot
            if snap.exitCode != nil { return snap }
            Thread.sleep(forTimeInterval: 0.01)
        }
        // Never a silent give-up: cancel and report what the run was doing when the bound
        // passed, so an instrumented (ThreadSanitizer) build that is merely very slow is
        // distinguishable from a pipeline that stopped making progress.
        let stuck = pipeline.snapshot
        pipeline.cancel()
        throw ReceiveTestSupport.RunError.stuck(state: String(describing: stuck.state),
                                                written: stuck.picturesWritten,
                                                delivered: stuck.samplesDelivered,
                                                failure: stuck.failureReason)
    }

    // MARK: graceful stop drains the transport's delivered work

    /// A graceful Stop is not a transport abort. The bridge had already produced every unit
    /// before the Stop was asked for; the pipeline asks it to stop producing and keeps reading
    /// stdout to EOF, so the recording contains every picture that arrived inside its interval.
    /// Aborting the read at the Stop instead published a silently short clip as complete.
    func testGracefulStopRecordsEverythingTheTransportDelivered() throws {
        let dir = try scratch("stop-drains")
        defer { try? FileManager.default.removeItem(at: dir) }
        let pictures = 90
        let stream = dir.appendingPathComponent("s.h264")
        try ReceiveTestSupport.encode(frames: pictures, keyframeInterval: 30).write(to: stream)
        // tailAud: the stream's last picture is confirmed by following
        // bytes, so this stays a complete-publication story about the DRAIN, not about the
        // unconfirmed-tail rule the graceful stop now also enforces.
        let script = try fakeBridge(in: dir, stream: stream, units: pictures,
                                    exitImmediately: false, writeMarker: true, stopMarker: true,
                                    tailAud: true)
        let record = dir.appendingPathComponent("clip.mp4")
        let pipeline = ReceivePipeline(
            configuration: configuration(record, playback: true, pace: true),
            source: .usbBridge(UsbBridgeConfiguration(pythonPath: python(),
                                                      bridgeScriptPath: script.path,
                                                      bus: 1, portPath: [1])),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler,
            onEvent: { _ in })
        try pipeline.start()
        XCTAssertTrue(waitForFile(dir.appendingPathComponent("bridge-written")),
                      "the fake bridge produced every unit before the stop")
        // Let the pipeline consume at least one picture, so the run is streaming when it stops.
        let firstPicture = Date(timeIntervalSinceNow: 10)
        while pipeline.snapshot.picturesWritten < 1, Date() < firstPicture {
            Thread.sleep(forTimeInterval: 0.01)
        }
        pipeline.stop()                                  // the normal Stop
        let snap = try waitForExit(pipeline)
        XCTAssertEqual(snap.exitCode, 0, "failure: \(snap.failureReason ?? "none")")
        XCTAssertFalse(snap.cancelled, "a graceful Stop is not a cancellation")
        XCTAssertEqual(snap.recordingIntervalEnd, "gracefulStop")
        XCTAssertEqual(snap.picturesWritten, pictures,
                       "the transport's already-delivered pictures were recorded, not dropped")
        XCTAssertEqual(snap.transferPendingAtEnd, 0, "the transfer queue was drained")
        XCTAssertNil(snap.sessionPictureParityMismatch)
        if case .published(let path) = snap.recordingOutcome {
            XCTAssertEqual(path, record.path)
        } else {
            XCTFail("a graceful Stop publishes, got \(snap.recordingOutcome)")
        }
        XCTAssertTrue(waitForFile(dir.appendingPathComponent("bridge-stopped")),
                      "the bridge child observed the stop and finished independently")
    }

    /// The stop grace bounds the transport, not the pipeline's own drain. Here the bridge has
    /// written every unit and exited before the Stop, so the transport has already ended, while
    /// paced playback has left most of the delivered pictures in the transfer queue. Even with
    /// no grace at all, draining that queue is not "a transport that did not stop": every
    /// picture is recorded and the run ends clean. (Counting the drain against the grace failed
    /// this run and discarded the queued pictures.)
    func testTheStopGraceDoesNotCountTheDrainOfATransportThatHasEnded() throws {
        let dir = try scratch("grace-ended")
        defer { try? FileManager.default.removeItem(at: dir) }
        let pictures = 90
        let stream = dir.appendingPathComponent("s.h264")
        try ReceiveTestSupport.encode(frames: pictures, keyframeInterval: 30).write(to: stream)
        // tailAud: the confirmed tail keeps this test about the grace
        // boundary, not about the unconfirmed-tail rule.
        let script = try fakeBridge(in: dir, stream: stream, units: pictures,
                                    exitImmediately: true, writeMarker: false, stopMarker: false,
                                    tailAud: true)
        let record = dir.appendingPathComponent("clip.mp4")
        let pipeline = ReceivePipeline(
            configuration: configuration(record, playback: true, pace: true),
            source: .usbBridge(UsbBridgeConfiguration(pythonPath: python(),
                                                      bridgeScriptPath: script.path,
                                                      bus: 1, portPath: [1])),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler,
            onEvent: { _ in })
        pipeline.bridgeStopGraceMillis = 0
        try pipeline.start()
        // The bridge's exit is reported only after its stdout has been read to the end, so
        // from here the transport has ended and the transfer queue is closed.
        let exited = Date(timeIntervalSinceNow: 10)
        while pipeline.snapshot.bridgeExitCode == nil, Date() < exited {
            Thread.sleep(forTimeInterval: 0.01)
        }
        XCTAssertEqual(pipeline.snapshot.bridgeExitCode, 0, "the bridge wrote everything and exited")
        XCTAssertLessThan(pipeline.snapshot.picturesWritten, pictures,
                          "paced playback left delivered pictures queued at the Stop")
        pipeline.stop()
        let snap = try waitForExit(pipeline)
        XCTAssertEqual(snap.exitCode, 0, "failure: \(snap.failureReason ?? "none")")
        XCTAssertNil(snap.failureReason)
        XCTAssertEqual(snap.recordingIntervalEnd, "gracefulStop")
        XCTAssertEqual(snap.picturesWritten, pictures, "every delivered picture was recorded")
        XCTAssertEqual(snap.transferPendingAtEnd, 0)
        if case .published(let path) = snap.recordingOutcome {
            XCTAssertEqual(path, record.path)
        } else {
            XCTFail("a graceful Stop of an ended transport publishes, got \(snap.recordingOutcome)")
        }
    }

    /// The grace still holds for a transport that keeps running: a bridge that ignores the
    /// Stop (it ignores SIGINT and never reads its parent-watch stdin) is abandoned once the
    /// grace has passed, with an explicit reason, exit 1 and only the validated prefix kept;
    /// the cancel that follows ends and reaps the child.
    func testAGracefulStopAbandonsATransportThatKeepsRunning() throws {
        let dir = try scratch("grace-running")
        defer { try? FileManager.default.removeItem(at: dir) }
        let pictures = 60
        let stream = dir.appendingPathComponent("s.h264")
        try ReceiveTestSupport.encode(frames: pictures, keyframeInterval: 30).write(to: stream)
        let script = dir.appendingPathComponent("stubborn_bridge.py")
        let body = """
        import json, signal, struct, sys, time
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        def ev(e, **k):
            sys.stderr.write(json.dumps({'event': e, **k}) + '\\n'); sys.stderr.flush()
        ev('state', state='streaming')
        data = open(\(py(stream.path)), 'rb').read()
        step = max(1, (len(data) + \(pictures) - 1) // \(pictures))
        for i in range(0, len(data), step):
            chunk = data[i:i+step]
            sys.stdout.buffer.write(struct.pack('<I', len(chunk)) + chunk)
            sys.stdout.buffer.flush()
        while True:
            time.sleep(0.05)
        """
        try body.write(to: script, atomically: true, encoding: .utf8)
        let record = dir.appendingPathComponent("clip.mp4")
        let pipeline = ReceivePipeline(
            configuration: configuration(record, playback: true, pace: true),
            source: .usbBridge(UsbBridgeConfiguration(pythonPath: python(),
                                                      bridgeScriptPath: script.path,
                                                      bus: 1, portPath: [1])),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler,
            onEvent: { _ in })
        pipeline.bridgeStopGraceMillis = 300
        try pipeline.start()
        let firstPicture = Date(timeIntervalSinceNow: 10)
        while pipeline.snapshot.picturesWritten < 1, Date() < firstPicture {
            Thread.sleep(forTimeInterval: 0.01)
        }
        let stopped = Date()
        pipeline.stop()
        let snap = try waitForExit(pipeline)
        XCTAssertLessThan(Date().timeIntervalSince(stopped), 15, "the abandonment is bounded")
        XCTAssertEqual(snap.exitCode, 1)
        XCTAssertTrue((snap.failureReason ?? "").contains("did not stop within 300 ms"),
                      "failure: \(snap.failureReason ?? "none")")
        XCTAssertEqual(snap.recordingIntervalEnd, "failure")
        if case .published = snap.recordingOutcome {
            XCTFail("an abandoned transport never publishes a complete recording")
        }
        XCTAssertFalse(FileManager.default.fileExists(atPath: record.path),
                       "nothing is published under the requested name")
    }

    /// Cancel stays destructive: nothing is published and no recording is finalised, even
    /// though the transport had produced units. The drain belongs to the graceful Stop only.
    func testCancelRecordsNothingEvenWithDeliveredTransportWork() throws {
        let dir = try scratch("cancel-no-drain")
        defer { try? FileManager.default.removeItem(at: dir) }
        let stream = dir.appendingPathComponent("s.h264")
        try ReceiveTestSupport.encode(frames: 60, keyframeInterval: 30).write(to: stream)
        let script = try fakeBridge(in: dir, stream: stream, units: 60,
                                    exitImmediately: false, writeMarker: true, stopMarker: true)
        let record = dir.appendingPathComponent("clip.mp4")
        let pipeline = ReceivePipeline(
            configuration: configuration(record, playback: true, pace: true),
            source: .usbBridge(UsbBridgeConfiguration(pythonPath: python(),
                                                      bridgeScriptPath: script.path,
                                                      bus: 1, portPath: [1])),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler,
            onEvent: { _ in })
        try pipeline.start()
        XCTAssertTrue(waitForFile(dir.appendingPathComponent("bridge-written")))
        let firstPicture = Date(timeIntervalSinceNow: 10)
        while pipeline.snapshot.picturesWritten < 1, Date() < firstPicture {
            Thread.sleep(forTimeInterval: 0.01)
        }
        pipeline.cancel()
        let snap = try waitForExit(pipeline)
        XCTAssertTrue(snap.cancelled)
        XCTAssertEqual(snap.recordingIntervalEnd, "cancelled")
        XCTAssertEqual(snap.recordingOutcome, .cancelled, "a cancel converts nothing into publication")
        XCTAssertFalse(FileManager.default.fileExists(atPath: record.path))
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: dir.path)
            .filter { $0.hasPrefix(".clip.mp4.gl-player-partial") }, [],
                       "the owned staging file is removed on cancel")
    }

    /// A start that cannot succeed (the create-only raw path is taken) is refused before the
    /// bridge child is spawned, so no child, descriptor or file is left behind. The child that a
    /// later failure would have to reap is never created.
    func testFailedStartupStopsAndReapsTheBridgeChild() throws {
        let dir = try scratch("failed-start")
        defer { try? FileManager.default.removeItem(at: dir) }
        let stream = dir.appendingPathComponent("s.h264")
        try ReceiveTestSupport.encode(frames: 30, keyframeInterval: 30).write(to: stream)
        let script = try fakeBridge(in: dir, stream: stream, units: 30,
                                    exitImmediately: false, writeMarker: false, stopMarker: true)
        let record = dir.appendingPathComponent("clip.mp4")
        let raw = dir.appendingPathComponent("capture.h264")
        try Data("occupied".utf8).write(to: raw)          // the create-only path is taken
        var config = configuration(record)
        config.rawCaptureURL = raw
        let pipeline = ReceivePipeline(
            configuration: config,
            source: .usbBridge(UsbBridgeConfiguration(pythonPath: python(),
                                                      bridgeScriptPath: script.path,
                                                      bus: 1, portPath: [1])),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler,
            onEvent: { _ in })
        XCTAssertThrowsError(try pipeline.start(), "the occupied raw path refuses the start")
        XCTAssertNil(pipeline.snapshot.bridgeExitCode, "no bridge child was spawned")
        XCTAssertEqual(pipeline.snapshot.exitCode, 1)
        XCTAssertEqual(try Data(contentsOf: raw), Data("occupied".utf8), "create-only: untouched")
        XCTAssertFalse(FileManager.default.fileExists(atPath: record.path))
    }

    /// A Cancel is bounded even when the child cooperates with nothing: it ignores SIGINT and
    /// never reads its parent-watch stdin. The supervisor escalates (SIGTERM, then SIGKILL) and
    /// reports the child's end, so no cancelled run can leave a bridge process behind.
    func testCancelEscalatesWhenTheChildIgnoresItsStopSignals() throws {
        let dir = try scratch("stubborn-child")
        defer { try? FileManager.default.removeItem(at: dir) }
        let script = dir.appendingPathComponent("stubborn.py")
        let body = """
        import signal, sys, time
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        sys.stderr.write('{"event":"state","state":"streaming"}\\n'); sys.stderr.flush()
        while True:
            time.sleep(0.05)
        """
        try body.write(to: script, atomically: true, encoding: .utf8)
        let queue = UnitTransferQueue()
        let events = ReceiveTestSupport.EventBox()
        let ended = DispatchSemaphore(value: 0)
        let endCode = ReceiveTestSupport.IntBox(-1)
        let bridge = UsbBridgeProcess(
            configuration: UsbBridgeConfiguration(pythonPath: python(),
                                                  bridgeScriptPath: script.path,
                                                  bus: 1, portPath: [1]),
            queue: queue, onEvent: { events.add(.log(level: "info", text: $0.event)) },
            onEnd: { code in endCode.set(code); ended.signal() })
        try bridge.start()
        // The child announces itself only after it has installed both ignores, so this is the
        // deterministic point at which a stop signal provably cannot end it.
        let announced = Date(timeIntervalSinceNow: 10)
        while events.events.isEmpty, Date() < announced {
            Thread.sleep(forTimeInterval: 0.01)
        }
        XCTAssertFalse(events.events.isEmpty, "the child started and ignores its stop signals")
        XCTAssertTrue(bridge.isRunning, "the child is running and refusing its stop signals")
        bridge.cancel()
        XCTAssertEqual(ended.wait(timeout: .now() + 10), .success,
                       "the escalation ends a child that ignores SIGINT and SIGTERM")
        XCTAssertFalse(bridge.isRunning, "the cancelled child is reaped")
        XCTAssertEqual(Self.pgrep(dir.path), "", "no child process outlives the cancel")
    }

    // MARK: natural EOF keeps the tail

    /// The child's exit must never overtake the last unit it wrote. The reader thread is the
    /// only producer of the transfer queue and the only place that ends it, and the exit code
    /// is reported only after the reader has drained stdout. The child here writes a burst that
    /// fits in the pipe buffer and exits immediately, which is exactly the shape in which the
    /// old termination handler closed the queue underneath the reader.
    func testNaturalEOFNeverLosesTheTailOfAChildThatExitsAtOnce() throws {
        for attempt in 0..<20 {
            let dir = try scratch("eof-tail-\(attempt)")
            defer { try? FileManager.default.removeItem(at: dir) }
            let stream = dir.appendingPathComponent("s.h264")
            let payload = try ReceiveTestSupport.fixture("a_idr_start.h264")
            try payload.write(to: stream)
            let script = try fakeBridge(in: dir, stream: stream, units: 40,
                                        exitImmediately: true, writeMarker: false, stopMarker: false)
            let queue = UnitTransferQueue()
            let ended = DispatchSemaphore(value: 0)
            let endCode = ReceiveTestSupport.IntBox(-1)
            let bridge = UsbBridgeProcess(
                configuration: UsbBridgeConfiguration(pythonPath: python(),
                                                      bridgeScriptPath: script.path,
                                                      bus: 1, portPath: [1]),
                queue: queue, onEvent: { _ in },
                onEnd: { code in endCode.set(code); ended.signal() })
            try bridge.start()
            XCTAssertEqual(ended.wait(timeout: .now() + 15), .success,
                           "attempt \(attempt): the child is reaped and reported")
            // After `onEnd` the queue holds everything the child wrote: none of it was refused.
            var units: [Data] = []
            while let unit = queue.pop(milliseconds: 0) { units.append(unit) }
            XCTAssertEqual(queue.refusedAfterEndUnits, 0,
                           "attempt \(attempt): no unit was offered after the queue ended")
            XCTAssertTrue(queue.isEndedAndDrained)
            XCTAssertEqual(endCode.current, 0, "attempt \(attempt): the child exits cleanly")
            XCTAssertEqual(units.reduce(0) { $0 + $1.count }, payload.count,
                           "attempt \(attempt): every byte the child wrote was delivered")
            XCTAssertEqual(units.reduce(Data(), +), payload,
                           "attempt \(attempt): the units reassemble to the exact stream")
        }
    }
}
