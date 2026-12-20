// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Integration behaviour: delayed/bursty transport arrival, a transport failure
// mid-stream, and a slow display consumer. These exercise the bounded buffering and
// backpressure of the integrated pipeline with controlled offline producers and a fake
// bridge — no hardware. The recorder's own writer-backpressure and cross-filesystem cases
// are in RecorderTests; here the pipeline-level behaviour is pinned.
import CoreMedia
import Foundation
import XCTest
import GogglesLinkPlayback
import GogglesLinkPlayer
import GogglesLinkRecorder
@testable import GogglesLinkReceive

/// A display sink that is never ready: the player's display queue fills and sheds its
/// oldest, but decoding is never skipped for display backpressure.
final class StallDisplaySink: DisplaySink, @unchecked Sendable {
    private let lock = NSLock()
    private var count = 0
    var status: DisplayStatus { .rendering }
    var failureDescription: String? { nil }
    var isReadyForMoreMediaData: Bool { false }
    func enqueue(_ frame: CMSampleBuffer) { lock.lock(); count += 1; lock.unlock() }
    func flush() {}
    var enqueued: Int { lock.lock(); defer { lock.unlock() }; return count }
}

final class IntegrationBehaviorTests: XCTestCase {
    private func python() -> String { "/usr/bin/python3" }

    /// A fake bridge that emits the stream in bursts with delays between them, then exits.
    private func burstyBridge(dir: URL, stream: URL, bursts: Int, delay: Double) throws -> URL {
        let script = dir.appendingPathComponent("bursty_bridge.py")
        let body = """
        import sys, os, struct, json, time, argparse
        p = argparse.ArgumentParser()
        p.add_argument('--bus', type=int); p.add_argument('--port-path')
        p.add_argument('--watch-parent', action='store_true'); p.add_argument('--duration', type=float)
        p.add_argument('--libusb'); p.add_argument('--upstream')
        p.parse_args()
        def ev(e, **k):
            sys.stderr.write(json.dumps({'event': e, **k}) + '\\n'); sys.stderr.flush()
        ev('state', state='streaming')
        data = open('\(stream.path)', 'rb').read()
        step = max(1, len(data) // \(bursts))
        n = 0
        for i in range(0, len(data), step):
            chunk = data[i:i+step]
            sys.stdout.buffer.write(struct.pack('<I', len(chunk)) + chunk)
            sys.stdout.buffer.flush(); n += 1
            time.sleep(\(delay))
        ev('stats', units=n, accepted=n, bytes=len(data), dropped=0,
           protocol_dropped=0, refused_after_error=0, framing_skipped_bytes=0, framing_errors=0, stalls=0)
        ev('state', state='stopped'); ev('ended', reason='duration', code=0); ev('exit', code=0)
        """
        try body.write(to: script, atomically: true, encoding: .utf8)
        return script
    }

    func testBurstyDelayedArrivalRecordsEveryConfirmedPicture() throws {
        let dir = try ReceiveTestSupport.scratch("bursty")
        defer { try? FileManager.default.removeItem(at: dir) }
        let stream = dir.appendingPathComponent("s.h264")
        try ReceiveTestSupport.fixture("a_idr_start.h264").write(to: stream)
        let script = try burstyBridge(dir: dir, stream: stream, bursts: 6, delay: 0.05)
        let record = dir.appendingPathComponent("clip.mp4")
        let config = ReceivePipeline.Configuration(
            timing: .nominal, playbackEnabled: false, recordingURL: record, pacePlayback: false)
        let pipeline = ReceivePipeline(
            configuration: config,
            source: .usbBridge(UsbBridgeConfiguration(pythonPath: python(), bridgeScriptPath: script.path,
                                                      bus: 1, portPath: [1])),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try ReceiveTestSupport.run(pipeline)
        // Bursty arrival stays healthy; the duration end is a live end, so
        // the one unconfirmed final picture is withheld and accounted and the verified
        // prefix is retained as incomplete — never published as complete.
        XCTAssertEqual(snap.exitCode, 1,
                       "an incomplete recording is not a complete success: "
                       + "\(snap.failureReason ?? "none")")
        XCTAssertEqual(snap.picturesWritten, 47,
                       "every confirmed picture of the bursty stream is recorded")
        XCTAssertEqual(snap.recordingCutoffWithheldPictures, 1,
                       "the unconfirmed final picture is withheld and accounted")
        XCTAssertGreaterThan(snap.arrival.maxInterval, 0.04, "the delayed bursts are observed in arrival diagnostics")
        if case .publishedIncomplete = snap.recordingOutcome {} else {
            XCTFail("expected the verified prefix retained as incomplete, got \(snap.recordingOutcome)")
        }
    }

    /// A fake bridge that emits part of the stream then reports a transport failure.
    private func failingBridge(dir: URL, stream: URL) throws -> URL {
        let script = dir.appendingPathComponent("failing_bridge.py")
        let body = """
        import sys, os, struct, json, argparse
        p = argparse.ArgumentParser()
        p.add_argument('--bus', type=int); p.add_argument('--port-path')
        p.add_argument('--watch-parent', action='store_true'); p.add_argument('--duration', type=float)
        p.add_argument('--libusb'); p.add_argument('--upstream')
        p.parse_args()
        def ev(e, **k):
            sys.stderr.write(json.dumps({'event': e, **k}) + '\\n'); sys.stderr.flush()
        ev('state', state='streaming')
        data = open('\(stream.path)', 'rb').read()
        half = len(data) // 2
        sys.stdout.buffer.write(struct.pack('<I', half) + data[:half]); sys.stdout.buffer.flush()
        ev('error', code='transport_failure', text='the device went away')
        ev('state', state='stopped'); ev('exit', code=1)
        """
        try body.write(to: script, atomically: true, encoding: .utf8)
        return script
    }

    func testTransportFailureMidStreamIsReportedAndRecordingIsNotClean() throws {
        let dir = try ReceiveTestSupport.scratch("bridge-fail")
        defer { try? FileManager.default.removeItem(at: dir) }
        let stream = dir.appendingPathComponent("s.h264")
        try ReceiveTestSupport.fixture("a_idr_start.h264").write(to: stream)
        let script = try failingBridge(dir: dir, stream: stream)
        let record = dir.appendingPathComponent("clip.mp4")
        let config = ReceivePipeline.Configuration(
            timing: .nominal, playbackEnabled: false, recordingURL: record, pacePlayback: false)
        let pipeline = ReceivePipeline(
            configuration: config,
            source: .usbBridge(UsbBridgeConfiguration(pythonPath: python(), bridgeScriptPath: script.path,
                                                      bus: 1, portPath: [1])),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try ReceiveTestSupport.run(pipeline)
        XCTAssertEqual(snap.exitCode, 1, "a transport failure is a material failure")
        XCTAssertTrue(snap.failureReason?.contains("transport") == true,
                      "the transport reason reaches the supervisor: \(snap.failureReason ?? "nil")")
        // The requested destination is never written by a failed run.
        XCTAssertFalse(FileManager.default.fileExists(atPath: record.path),
                       "a failed transport never publishes under the requested name")
    }

    func testSlowDisplayShedsButNeverSkipsDecode() throws {
        let dir = try ReceiveTestSupport.scratch("slow-display")
        defer { try? FileManager.default.removeItem(at: dir) }
        let stream = dir.appendingPathComponent("s.h264")
        try ReceiveTestSupport.encode(frames: 90, keyframeInterval: 30).write(to: stream)
        let sink = StallDisplaySink()
        let config = ReceivePipeline.Configuration(
            timing: .nominal, playbackEnabled: true, recordingURL: nil,
            allowSoftwareFallback: true, pacePlayback: false)
        let pipeline = ReceivePipeline(configuration: config, source: .file(stream),
                                       display: sink, scheduler: StreamPlayer.inlineScheduler,
                                       onEvent: { _ in })
        let snap = try ReceiveTestSupport.run(pipeline)
        XCTAssertEqual(snap.exitCode, 0, "a slow display is recoverable backpressure, not a failure")
        XCTAssertGreaterThan(snap.samplesDelivered, 0)
        XCTAssertEqual(snap.picturesDecoded, snap.samplesDelivered,
                       "decoding is never skipped for display backpressure")
        XCTAssertEqual(snap.picturesEnqueued, 0, "a never-ready sink enqueues nothing")
        XCTAssertGreaterThan(snap.picturesShed, 0, "the bounded display queue sheds its oldest")
        XCTAssertEqual(snap.picturesDecoded,
                       snap.picturesEnqueued + snap.picturesRefused + snap.picturesShed
                           + snap.picturesDiscardedStale + snap.picturesDiscardedAtStop,
                       "every decoded picture is accounted for exactly once")
    }
}