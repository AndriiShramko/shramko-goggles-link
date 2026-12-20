// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Receive integrity:
//
//   completion   end-of-stream is "the producer finished AND everything it delivered has
//                been consumed", never "the child process is dead".
//   protocol     a malformed or truncated frame stream is an explicit, classified failure, not a
//                silent clean end; the narrow USB-layer recovery is untouched.
//   output       a terminal bridge output failure fails the run (reason, exit code, counted
//                discards); a truncated recording can never publish as complete.
//
// Deterministic and offline: a fake bridge process speaking the documented channel contract, a
// real VideoToolbox-encoded stream and the real recorder/player.
import AVFoundation
import CoreMedia
import Foundation
import XCTest
import GogglesLinkPlayback
import GogglesLinkPlayer
import GogglesLinkRecorder
@testable import GogglesLinkReceive

final class ReceiveCompletionTests: XCTestCase {
    private func python() -> String { "/usr/bin/python3" }

    private var scratches: [URL] = []

    private func scratch(_ tag: String) throws -> URL {
        let dir = try ReceiveTestSupport.scratch(tag)
        scratches.append(dir)
        return dir
    }

    override func tearDown() {
        super.tearDown()
        for dir in scratches {
            var left = Self.pgrep(dir.path)
            let deadline = Date(timeIntervalSinceNow: 10)
            while !left.isEmpty, Date() < deadline {
                Thread.sleep(forTimeInterval: 0.05)
                left = Self.pgrep(dir.path)
            }
            XCTAssertTrue(left.isEmpty, "a bridge child outlived the test: \(left)")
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

    /// Writes a fake bridge from a Python body. The body receives `data` (the stream bytes) and
    /// `emit(name, **fields)`; it must never parse our arguments differently from the contract.
    private func fakeBridge(in dir: URL, body: String) throws -> URL {
        let script = dir.appendingPathComponent("fake_bridge.py")
        let header = """
        import sys, os, struct, json, signal, threading, time, argparse
        p = argparse.ArgumentParser()
        p.add_argument('--bus', type=int); p.add_argument('--port-path')
        p.add_argument('--watch-parent', action='store_true'); p.add_argument('--duration', type=float)
        p.add_argument('--libusb'); p.add_argument('--upstream'); p.add_argument('--raw-bulk')
        p.add_argument('--list', action='store_true')
        args = p.parse_args()
        try:
            data = open(sys.argv[0].rsplit('/', 1)[0] + '/stream.h264', 'rb').read()
        except OSError:
            data = b''
        def emit(name, **fields):
            sys.stderr.write(json.dumps({'event': name, **fields}) + '\\n'); sys.stderr.flush()
        def send(unit):
            # One length-prefixed frame, written completely (os.write may be short on a pipe).
            view = memoryview(struct.pack('<I', len(unit)) + unit)
            while view:
                view = view[os.write(1, view):]

        """
        try (header + body).write(to: script, atomically: true, encoding: .utf8)
        return script
    }

    private func configuration(_ record: URL?, playback: Bool = false,
                               pace: Bool = false) -> ReceivePipeline.Configuration {
        ReceivePipeline.Configuration(timing: .nominal, playbackEnabled: playback,
                                      recordingURL: record, allowSoftwareFallback: true,
                                      pacePlayback: pace)
    }

    private func waitForExit(_ pipeline: ReceivePipeline, timeout: TimeInterval = 40) throws -> ReceiveSnapshot {
        let deadline = Date(timeIntervalSinceNow: timeout)
        while Date() < deadline {
            let snap = pipeline.snapshot
            if snap.exitCode != nil { return snap }
            Thread.sleep(forTimeInterval: 0.01)
        }
        let stuck = pipeline.snapshot
        pipeline.cancel()
        throw ReceiveTestSupport.RunError.stuck(state: String(describing: stuck.state),
                                                written: stuck.picturesWritten,
                                                delivered: stuck.samplesDelivered,
                                                failure: stuck.failureReason)
    }

    // MARK: completion ownership

    /// A child that writes a whole valid stream and exits at once must be recorded completely:
    /// its death is a fact about the process, not about stdout consumption. Repeated so a
    /// scheduling-dependent regression has a chance to show, and asserted on the *contract*
    /// (`transferPendingAtEnd == 0`, written == the stream's pictures) rather than on timing.
    func testAChildThatWritesAndExitsAtOnceIsConsumedCompletely() throws {
        // The tracked encoder-output vector: byte-identical on every run and independent of
        // whatever VideoToolbox does under instrumentation, so this test measures the
        // completion contract and nothing else.
        let stream = try ReceiveTestSupport.fixture("a_idr_start.h264")
        let pictures = 48
        for attempt in 0..<6 {
            let dir = try scratch("eof-ownership-\(attempt)")
            try stream.write(to: dir.appendingPathComponent("stream.h264"))
            let script = try fakeBridge(in: dir, body: """
            emit('state', state='streaming')
            step = 4096                    # deliberately not an access-unit boundary
            n = 0
            for i in range(0, len(data), step):
                send(data[i:i+step]); n += 1
            # Truthful terminal statistics, and a proven complete tail —
            # the delimiter plus the next parameter set's first bytes confirm the last
            # picture during the feed, so the complete stream still publishes complete.
            send(bytes([0, 0, 0, 1, 9, 0xF0]) + data[0:8]); n += 1
            emit('stats', units=n, accepted=n, bytes=len(data) + 14, dropped=0,
               protocol_dropped=0, refused_after_error=0, framing_skipped_bytes=0, framing_errors=0, stalls=0)
            emit('ended', reason='stop_requested', code=0)
            os._exit(0)
            """)
            let record = dir.appendingPathComponent("clip.mp4")
            let pipeline = ReceivePipeline(
                configuration: configuration(record),
                source: .usbBridge(UsbBridgeConfiguration(pythonPath: python(),
                                                          bridgeScriptPath: script.path,
                                                          bus: 1, portPath: [1])),
                display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler,
                onEvent: { _ in })
            try pipeline.start()
            let snap = try waitForExit(pipeline)
            XCTAssertEqual(snap.exitCode, 0, "attempt \(attempt): \(snap.failureReason ?? "none")")
            XCTAssertEqual(snap.picturesWritten, pictures,
                           "attempt \(attempt): every picture was consumed after the child exited "
                           + "loss=\(snap.recorderLossReason ?? "nil") outcome=\(snap.recordingOutcome) "
                           + "seen=\(snap.recordingPicturesSeen) offered=\(snap.picturesOfferedToRecorder) "
                           + "leadIn=\(snap.recordingLeadInPicturesExcluded) preSync=\(snap.recordingPreSyncPicturesExcluded) "
                           + "unsupported=\(snap.recordingPicturesRejectedUnsupported) "
                           + "frameNumDisc=\(snap.frameNumDiscontinuities)")
            XCTAssertEqual(snap.transferPendingAtEnd, 0,
                           "attempt \(attempt): no delivered unit was left unconsumed")
            XCTAssertEqual(snap.transferRefusedAfterEnd, 0,
                           "attempt \(attempt): the queue was never closed under its producer")
            XCTAssertEqual(snap.recordingIntervalEnd, "naturalEnd")
        }
    }

    /// The queue contract the pipeline now relies on: `end()` means "no more will be produced",
    /// not "stop consuming". Queued units are still delivered, in order, before end-of-stream.
    func testEndingTheQueueKeepsItsQueuedUnits() {
        let queue = UnitTransferQueue()
        queue.push(Data([1]))
        queue.push(Data([2]))
        queue.end()
        XCTAssertFalse(queue.isEndedAndDrained, "queued work is not 'drained'")
        XCTAssertEqual(queue.pop(milliseconds: 0), Data([1]))
        XCTAssertEqual(queue.pop(milliseconds: 0), Data([2]))
        XCTAssertNil(queue.pop(milliseconds: 0))
        XCTAssertTrue(queue.isEndedAndDrained)
        XCTAssertEqual(queue.refusedAfterEndUnits, 0)
    }

    // MARK: protocol failures are classified, never silent

    func testAnOversizedFrameLengthIsATerminalProtocolFailure() throws {
        let dir = try scratch("protocol-oversize")
        try ReceiveTestSupport.encode(frames: 60, keyframeInterval: 30)
            .write(to: dir.appendingPathComponent("stream.h264"))
        let script = try fakeBridge(in: dir, body: """
        emit('state', state='streaming')
        first = data[:2048]
        send(first)
        view = memoryview(struct.pack('<I', 32 << 20) + b'x' * 16)   # a length it cannot trust
        while view:
            written = os.write(1, view); view = view[written:]
        time.sleep(0.2)
        os._exit(0)
        """)
        let record = dir.appendingPathComponent("clip.mp4")
        let pipeline = ReceivePipeline(
            configuration: configuration(record),
            source: .usbBridge(UsbBridgeConfiguration(pythonPath: python(),
                                                      bridgeScriptPath: script.path,
                                                      bus: 1, portPath: [1])),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler,
            onEvent: { _ in })
        try pipeline.start()
        let snap = try waitForExit(pipeline)
        XCTAssertEqual(snap.exitCode, 1, "a malformed frame stream is a failure")
        XCTAssertTrue(snap.failureReason?.contains("malformed") == true,
                      "reason: \(snap.failureReason ?? "nil")")
        XCTAssertEqual(snap.recordingIntervalEnd, "failure")
        // Honest dispositions, depending on whether the prefix acquired a picture before the
        // corrupt frame and whether the bridge's statistics cover it: a validated prefix
        // published as incomplete, the prefix retained as unverified, or nothing at all (the
        // pre-acquisition discard). What must never happen is a complete publication.
        switch snap.recordingOutcome {
        case .publishedIncomplete, .cancelled:
            break
        case .failed(_, let retained?) where retained.contains(".unpublished-"):
            break
        default:
            XCTFail("a corrupt stream never publishes a complete recording, got \(snap.recordingOutcome)")
        }
        XCTAssertFalse(FileManager.default.fileExists(atPath: record.path),
                       "the requested name is never written for a corrupt stream")
    }

    func testATruncatedFinalFrameIsATerminalProtocolFailure() throws {
        let dir = try scratch("protocol-truncated")
        try ReceiveTestSupport.encode(frames: 60, keyframeInterval: 30)
            .write(to: dir.appendingPathComponent("stream.h264"))
        let script = try fakeBridge(in: dir, body: """
        emit('state', state='streaming')
        first = data[:4096]
        send(first)
        view = memoryview(struct.pack('<I', 9000) + b'y' * 100)   # declares 9000, stops after 100
        while view:
            written = os.write(1, view); view = view[written:]
        os._exit(0)
        """)
        let record = dir.appendingPathComponent("clip.mp4")
        let pipeline = ReceivePipeline(
            configuration: configuration(record),
            source: .usbBridge(UsbBridgeConfiguration(pythonPath: python(),
                                                      bridgeScriptPath: script.path,
                                                      bus: 1, portPath: [1])),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler,
            onEvent: { _ in })
        try pipeline.start()
        let snap = try waitForExit(pipeline)
        XCTAssertEqual(snap.exitCode, 1, "an incomplete frame at EOF is a failure")
        XCTAssertTrue(snap.failureReason?.contains("incomplete frame") == true,
                      "reason: \(snap.failureReason ?? "nil")")
        XCTAssertEqual(snap.recordingIntervalEnd, "failure")
    }

    /// A clean end of the frame stream is **not** a protocol failure: the same child, writing
    /// whole frames and exiting, records completely (the control for the two tests above).
    /// The stream's tail is confirmed by a following delimiter and the
    /// terminal statistics are truthful, as the production bridge delivers both.
    func testACleanFrameStreamIsNotAProtocolFailure() throws {
        let dir = try scratch("protocol-clean")
        let pictures = 60
        try ReceiveTestSupport.encode(frames: pictures, keyframeInterval: 30)
            .write(to: dir.appendingPathComponent("stream.h264"))
        let script = try fakeBridge(in: dir, body: """
        emit('state', state='streaming')
        send(data)
        send(bytes([0, 0, 0, 1, 9, 0xF0]) + data[0:8])
        emit('stats', units=2, accepted=2, bytes=len(data) + 14, dropped=0,
               protocol_dropped=0, refused_after_error=0, framing_skipped_bytes=0, framing_errors=0, stalls=0)
        emit('ended', reason='stop_requested', code=0)
        os._exit(0)
        """)
        let record = dir.appendingPathComponent("clip.mp4")
        let pipeline = ReceivePipeline(
            configuration: configuration(record),
            source: .usbBridge(UsbBridgeConfiguration(pythonPath: python(),
                                                      bridgeScriptPath: script.path,
                                                      bus: 1, portPath: [1])),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler,
            onEvent: { _ in })
        try pipeline.start()
        let snap = try waitForExit(pipeline)
        XCTAssertEqual(snap.exitCode, 0)
        XCTAssertEqual(snap.picturesWritten, pictures)
        XCTAssertNil(snap.failureReason)
    }

    // MARK: a wedged display scheduler cannot hang the shutdown

    /// A scheduler that never runs the stop block used to wedge the read loop for ever after the
    /// recording was published. The wait is bounded now, the run still completes, and the
    /// timeout is reported in the snapshot — it is not turned into a recording failure, because
    /// the recording was already finalised and display teardown is not part of its integrity.
    func testAWedgedDisplaySchedulerCannotHangTheShutdown() throws {
        let dir = try scratch("wedged-display")
        let pictures = 60
        try ReceiveTestSupport.encode(frames: pictures, keyframeInterval: 30)
            .write(to: dir.appendingPathComponent("stream.h264"))
        let script = try fakeBridge(in: dir, body: """
        emit('state', state='streaming')
        send(data)
        send(bytes([0, 0, 0, 1, 9, 0xF0]) + data[0:8])
        emit('stats', units=2, accepted=2, bytes=len(data) + 14, dropped=0,
               protocol_dropped=0, refused_after_error=0, framing_skipped_bytes=0, framing_errors=0, stalls=0)
        emit('ended', reason='stop_requested', code=0)
        os._exit(0)
        """)
        let record = dir.appendingPathComponent("clip.mp4")
        // A scheduler that accepts the work and never runs it: the wedged-UI-thread case.
        let wedged: StreamPlayer.Scheduler = { _ in }
        let pipeline = ReceivePipeline(
            configuration: configuration(record, playback: true),
            source: .usbBridge(UsbBridgeConfiguration(pythonPath: python(),
                                                      bridgeScriptPath: script.path,
                                                      bus: 1, portPath: [1])),
            display: HeadlessDisplaySink(), scheduler: wedged,
            onEvent: { _ in })
        let started = Date()
        try pipeline.start()
        let snap = try waitForExit(pipeline, timeout: 30)
        let elapsed = Date().timeIntervalSince(started)
        XCTAssertEqual(snap.exitCode, 0, "the recording is unaffected: \(snap.failureReason ?? "none")")
        XCTAssertTrue(snap.displayTeardownTimedOut, "the bounded stop is reported")
        XCTAssertEqual(snap.picturesWritten, pictures)
        XCTAssertNil(snap.failureReason, "display teardown is not a recording failure")
        XCTAssertLessThan(elapsed, 20, "the shutdown is bounded, not wedged")
    }

    // MARK: a terminal output failure fails the run

    func testABridgeOutputFailureFailsTheRunAndNeverPublishesComplete() throws {
        for shape in ["announced", "unannounced"] {
            let dir = try scratch("bridge-output-\(shape)")
            try ReceiveTestSupport.encode(frames: 90, keyframeInterval: 30)
                .write(to: dir.appendingPathComponent("stream.h264"))
            let announcement = shape == "announced"
                ? "emit('error', code='bridge_output', text='stdout stopped taking the picture')"
                : "pass"
            let script = try fakeBridge(in: dir, body: """
            emit('state', state='streaming')
            first = data[:6000]          # a partial prefix of the stream, then stdout dies
            send(first)
            \(announcement)
            emit('ended', reason='failure', code=1)
            os._exit(1)
            """)
            let record = dir.appendingPathComponent("clip.mp4")
            let pipeline = ReceivePipeline(
                configuration: configuration(record),
                source: .usbBridge(UsbBridgeConfiguration(pythonPath: python(),
                                                          bridgeScriptPath: script.path,
                                                          bus: 1, portPath: [1])),
                display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler,
                onEvent: { _ in })
            try pipeline.start()
            let snap = try waitForExit(pipeline)
            XCTAssertEqual(snap.exitCode, 1, "\(shape): a terminal output failure is a failure")
            XCTAssertEqual(snap.recordingIntervalEnd, "failure", shape)
            XCTAssertFalse(FileManager.default.fileExists(atPath: record.path),
                           "\(shape): the requested name is never written for a failed bridge")
            switch snap.recordingOutcome {
            case .publishedIncomplete, .failed:
                break                       // only the validated prefix, or nothing validated
            case .cancelled where !snap.videoAcquired:
                break                       // the failure landed before the first picture
            default:
                XCTFail("\(shape): a failed bridge never publishes a complete recording, got "
                        + "\(snap.recordingOutcome) (videoAcquired=\(snap.videoAcquired))")
            }
            XCTAssertNotNil(snap.failureReason, "\(shape): the reason reaches the snapshot")
        }
    }
}