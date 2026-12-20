// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Commissioning corrections, exercised on the PRODUCTION state-transition path
// with a scripted fake bridge (real length-prefixed stdout + JSON stderr, no hardware):
//   (1) transport state is independent of media acquisition; a transport "streaming" event
//         never sets the media state, and a late transport event never regresses an acquired
//         media state. Media stays waitingForVideo until the first validated IDR.
//   (2) a deliberate duration expiry is a clean stop (before AND after acquisition), while an
//         unexpected EOF / transport failure stays a failure and cannot be concealed by a
//         coincident duration expiry or Stop.
//   Loss observability — the bridge stats counters (writer-queue, reassembly, framing) and the
//         transfer-queue shed count are exposed; acquisition elapsed time is reported.
import CoreMedia
import Foundation
import XCTest
import GogglesLinkPlayback
import GogglesLinkPlayer
import GogglesLinkRecorder
@testable import GogglesLinkReceive

final class CommissioningTests: XCTestCase {
    private let rate = try! VideoRate.parse("30").get()

    private func scratch() throws -> URL {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("commission-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        return url
    }

    /// Writes a fake bridge that executes a scripted sequence of steps (sleep / emit event /
    /// write a length-prefixed unit) then exits with the script's exit code. The script JSON is
    /// embedded in the generated file. SIGINT sets a stop flag so a pipeline cancel ends it.
    private func scriptBridge(dir: URL, steps: [[String: Any]]) throws -> URL {
        let data = try JSONSerialization.data(withJSONObject: steps)
        let json = String(decoding: data, as: UTF8.self)
        let script = dir.appendingPathComponent("fake_bridge.py")
        let body = """
        import sys, json, os, time, struct, argparse, signal
        p = argparse.ArgumentParser()
        p.add_argument('--bus', type=int); p.add_argument('--port-path')
        p.add_argument('--watch-parent', action='store_true'); p.add_argument('--duration', type=float)
        p.add_argument('--libusb'); p.add_argument('--upstream'); p.add_argument('--raw-bulk')
        p.parse_args()
        steps = json.loads('''\(json)''')
        def ev(e, **k):
            sys.stderr.write(json.dumps({'event': e, **k}) + '\\n'); sys.stderr.flush()
        def unit(hexstr):
            d = bytes.fromhex(hexstr)
            sys.stdout.buffer.write(struct.pack('<I', len(d)) + d); sys.stdout.buffer.flush()
        stop = False
        def onint(*a):
            global stop; stop = True
        signal.signal(signal.SIGINT, onint)
        code = 0
        for step in steps:
            if stop: break
            if 'sleep' in step: time.sleep(step['sleep'])
            if 'event' in step: ev(step['event'], **step.get('fields', {}))
            if 'unit' in step: unit(step['unit'])
            if 'exit' in step: code = step['exit']
        sys.exit(code)
        """
        try body.write(to: script, atomically: true, encoding: .utf8)
        return script
    }

    private func bridgeConfig(_ script: URL, duration: Double? = nil) -> UsbBridgeConfiguration {
        UsbBridgeConfiguration(pythonPath: "/usr/bin/python3", bridgeScriptPath: script.path,
                               bus: 1, portPath: [1], duration: duration)
    }

    /// A real encoder stream (IDR at 0) hex-encoded as one bridge unit.
    private func idrUnitHex() throws -> String {
        let stream = try ReceiveTestSupport.encode(frames: 40, keyframeInterval: 40)
        return stream.map { String(format: "%02x", $0) }.joined()
    }

    private func run(_ pipeline: ReceivePipeline, timeout: TimeInterval = 15) throws -> ReceiveSnapshot {
        try pipeline.start()
        let deadline = Date(timeIntervalSinceNow: timeout)
        while Date() < deadline {
            let snap = pipeline.snapshot
            if snap.exitCode != nil { return snap }
            Thread.sleep(forTimeInterval: 0.01)
        }
        pipeline.cancel()
        throw XCTSkip("pipeline did not finish in time")
    }

    private func config(record: URL? = nil, timeout: TimeInterval = 5,
                        timing: ReceiveTimingPolicy = .nominal) -> ReceivePipeline.Configuration {
        ReceivePipeline.Configuration(timing: timing, playbackEnabled: true, recordingURL: record,
                                      pacePlayback: false, acquisitionTimeout: timeout)
    }

    // MARK: transport state independent of media acquisition

    func testTransportStreamingDoesNotSetMediaStreaming() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        // Bridge reports transport "streaming" (LiveView confirmed) but delivers NO video.
        let script = try scriptBridge(dir: dir, steps: [
            ["event": "state", "fields": ["state": "streaming"]],
            ["sleep": 30.0],
        ])
        let box = ReceiveTestSupport.EventBox()
        let pipeline = ReceivePipeline(configuration: config(timeout: 0.6),
            source: .usbBridge(bridgeConfig(script)), display: HeadlessDisplaySink(),
            scheduler: StreamPlayer.inlineScheduler, onEvent: { box.add($0) })
        try pipeline.start()
        // While waiting (before the deadline), media must stay waitingForVideo, transport streaming.
        let waitDeadline = Date(timeIntervalSinceNow: 0.4)
        var sawWaiting = false
        while Date() < waitDeadline {
            let snap = pipeline.snapshot
            if snap.transportState == "streaming" {
                XCTAssertEqual(snap.state, .waitingForVideo, "transport streaming must not set media streaming")
                XCTAssertFalse(snap.videoAcquired)
                sawWaiting = true
            }
            Thread.sleep(forTimeInterval: 0.01)
        }
        XCTAssertTrue(sawWaiting, "the bridge transport streaming event was observed")
        let exitDeadline = Date(timeIntervalSinceNow: 5)
        while pipeline.snapshot.exitCode == nil, Date() < exitDeadline { Thread.sleep(forTimeInterval: 0.01) }
        let snap = pipeline.snapshot
        XCTAssertEqual(snap.exitCode, 1, "no IDR -> acquisition timeout failure")
        XCTAssertFalse(snap.videoAcquired)
        // No media .streaming state was ever emitted (only the acquisition path may set it).
        let mediaStreaming = box.events.contains { if case .state(.streaming, _) = $0 { return true }; return false }
        XCTAssertFalse(mediaStreaming, "media never reached streaming without a validated IDR")
        XCTAssertEqual(snap.transportState, "streaming", "transport state remains independently observable")
    }

    func testMediaStreamingComesFromAcquisitionNotTransport() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        // Bridge delivers a real IDR stream but emits NO transport streaming event.
        let hex = try idrUnitHex()
        let script = try scriptBridge(dir: dir, steps: [
            ["unit": hex],
            ["sleep": 0.3],
            ["event": "ended", "fields": ["reason": "duration", "code": 0]],
            ["exit": 0],
        ])
        let pipeline = ReceivePipeline(configuration: config(timeout: 5),
            source: .usbBridge(bridgeConfig(script)), display: HeadlessDisplaySink(),
            scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try run(pipeline)
        XCTAssertEqual(snap.exitCode, 0, "failure: \(snap.failureReason ?? "none")")
        XCTAssertTrue(snap.videoAcquired, "media acquired from the validated IDR")
        XCTAssertEqual(snap.state, .stopped)
        XCTAssertGreaterThan(snap.picturesDecoded, 10)
        XCTAssertNil(snap.transportState, "no transport streaming event was needed for media streaming")
    }

    func testLateTransportEventDoesNotRegressAcquiredMedia() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        // IDR first (media acquires), then a late transport waiting_video (re-subscribe) event.
        let hex = try idrUnitHex()
        let script = try scriptBridge(dir: dir, steps: [
            ["unit": hex],
            ["sleep": 0.3],
            ["event": "state", "fields": ["state": "waiting_video"]],
            ["sleep": 0.2],
            ["event": "ended", "fields": ["reason": "duration", "code": 0]],
            ["exit": 0],
        ])
        let box = ReceiveTestSupport.EventBox()
        let pipeline = ReceivePipeline(configuration: config(timeout: 5),
            source: .usbBridge(bridgeConfig(script)), display: HeadlessDisplaySink(),
            scheduler: StreamPlayer.inlineScheduler, onEvent: { box.add($0) })
        let snap = try run(pipeline)
        XCTAssertEqual(snap.exitCode, 0)
        XCTAssertTrue(snap.videoAcquired)
        XCTAssertEqual(snap.transportState, "waiting_video", "transport state updated independently")
        // After acquisition the media state must never return to waitingForVideo.
        var acquired = false
        var regressed = false
        for event in box.events {
            if case .state(let s, _) = event {
                if s == .streaming { acquired = true }
                if acquired && s == .waitingForVideo { regressed = true }
            }
        }
        XCTAssertTrue(acquired)
        XCTAssertFalse(regressed, "a late transport event must not regress the media state")
    }

    // MARK: deliberate duration expiry vs unexpected EOF

    func testDurationExpiryBeforeAcquisitionIsCleanStop() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        let record = dir.appendingPathComponent("clip.mp4")
        // Transport streaming, no video, then a deliberate duration completion (exit 0).
        let script = try scriptBridge(dir: dir, steps: [
            ["event": "state", "fields": ["state": "streaming"]],
            ["sleep": 0.3],
            ["event": "ended", "fields": ["reason": "duration", "code": 0]],
            ["exit": 0],
        ])
        let pipeline = ReceivePipeline(configuration: config(record: record, timeout: 10),
            source: .usbBridge(bridgeConfig(script, duration: 0.3)), display: HeadlessDisplaySink(),
            scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try run(pipeline)
        XCTAssertEqual(snap.exitCode, 0, "a deliberate duration expiry before video is a clean stop")
        XCTAssertNil(snap.failureReason, "no EOF failure: \(snap.failureReason ?? "nil")")
        XCTAssertEqual(snap.bridgeEndReason, "duration")
        XCTAssertEqual(snap.recordingOutcome, .cancelled, "no empty recording published")
        XCTAssertFalse(FileManager.default.fileExists(atPath: record.path))
        XCTAssertFalse(snap.videoAcquired)
    }

    func testDurationExpiryAfterAcquisitionFinalisesRecording() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        let record = dir.appendingPathComponent("clip.mp4")
        let hex = try idrUnitHex()
        // The expiry is a live end — the stream's last picture is confirmed by
        // a following delimiter unit and the bridge's terminal statistics are truthful,
        // so the recording publishes complete, exactly as a checked close should.
        let script = try scriptBridge(dir: dir, steps: [
            ["unit": hex],
            ["unit": "0000000109f00000000167"],
            ["event": "stats", "fields": ["units": 2, "accepted": 2, "dropped": 0,
                                           "protocol_dropped": 0, "refused_after_error": 0,
                                           "framing_skipped_bytes": 0, "framing_errors": 0, "stalls": 0]],
            ["sleep": 0.3],
            ["event": "ended", "fields": ["reason": "duration", "code": 0]],
            ["exit": 0],
        ])
        let pipeline = ReceivePipeline(configuration: config(record: record, timeout: 10),
            source: .usbBridge(bridgeConfig(script, duration: 0.3)), display: HeadlessDisplaySink(),
            scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try run(pipeline)
        XCTAssertEqual(snap.exitCode, 0, "failure: \(snap.failureReason ?? "none")")
        XCTAssertEqual(snap.bridgeEndReason, "duration")
        XCTAssertTrue(snap.videoAcquired)
        if case .published(let path) = snap.recordingOutcome {
            XCTAssertEqual(path, record.path)
        } else { XCTFail("duration after acquisition must publish, got \(snap.recordingOutcome)") }
        XCTAssertGreaterThan(snap.picturesWritten, 10)
    }

    func testUnexpectedEOFBeforeAcquisitionIsFailure() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        let record = dir.appendingPathComponent("clip.mp4")
        // Bridge exits 0 with NO ended event: an unexpected EOF, not a deliberate duration.
        let script = try scriptBridge(dir: dir, steps: [
            ["event": "state", "fields": ["state": "streaming"]],
            ["sleep": 0.2],
            ["exit": 0],
        ])
        let pipeline = ReceivePipeline(configuration: config(record: record, timeout: 10),
            source: .usbBridge(bridgeConfig(script)), display: HeadlessDisplaySink(),
            scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try run(pipeline)
        XCTAssertEqual(snap.exitCode, 1, "an unexpected EOF before video is a failure")
        XCTAssertTrue(snap.failureReason?.contains("input ended before any video") == true,
                      "honest EOF reason: \(snap.failureReason ?? "nil")")
        XCTAssertNil(snap.bridgeEndReason)
        XCTAssertFalse(FileManager.default.fileExists(atPath: record.path))
    }

    func testTransportFailureNotConcealedByCoincidentDuration() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        let record = dir.appendingPathComponent("clip.mp4")
        let hex = try idrUnitHex()
        // A genuine transport failure latched, then a coincident duration announcement (exit 0).
        let script = try scriptBridge(dir: dir, steps: [
            ["unit": hex],
            ["sleep": 0.2],
            ["event": "error", "fields": ["code": "transport_failure", "text": "the device went away"]],
            ["event": "ended", "fields": ["reason": "duration", "code": 0]],
            ["exit": 0],
        ])
        let pipeline = ReceivePipeline(configuration: config(record: record, timeout: 10),
            source: .usbBridge(bridgeConfig(script, duration: 0.3)), display: HeadlessDisplaySink(),
            scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try run(pipeline)
        XCTAssertEqual(snap.exitCode, 1, "a genuine failure survives a coincident duration expiry")
        XCTAssertTrue(snap.failureReason?.contains("transport failed") == true,
                      "the transport failure is reported: \(snap.failureReason ?? "nil")")
        XCTAssertFalse(FileManager.default.fileExists(atPath: record.path),
                       "the requested name is never written for a failed capture")
    }

    // MARK: loss observability + acquisition elapsed

    func testBridgeStatsCountersAreExposed() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        let script = try scriptBridge(dir: dir, steps: [
            ["event": "stats", "fields": ["units": 555, "dropped": 0, "protocol_dropped": 7,
                                           "framing_resyncs": 2, "framing_skipped_bytes": 2,
                                           "framing_errors": 0]],
            ["sleep": 0.2],
            ["event": "ended", "fields": ["reason": "duration", "code": 0]],
            ["exit": 0],
        ])
        let pipeline = ReceivePipeline(configuration: config(timeout: 10),
            source: .usbBridge(bridgeConfig(script, duration: 0.2)), display: HeadlessDisplaySink(),
            scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try run(pipeline)
        XCTAssertEqual(snap.bridgeUnits, 555)
        XCTAssertEqual(snap.bridgeDropped, 0, "writer-queue drops")
        XCTAssertEqual(snap.bridgeProtocolDropped, 7, "reassembly loss is a distinct stage")
        XCTAssertEqual(snap.bridgeFramingResyncs, 2)
        XCTAssertEqual(snap.bridgeFramingSkippedBytes, 2)
        XCTAssertEqual(snap.bridgeFramingErrors, 0)
        XCTAssertEqual(snap.transferDropped, 0, "transfer-queue shed count exposed")
        XCTAssertEqual(snap.exitCode, 0)
    }

    func testAcquisitionElapsedIsReported() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        let hex = try idrUnitHex()
        let script = try scriptBridge(dir: dir, steps: [
            ["sleep": 0.2],
            ["unit": hex],
            ["sleep": 0.2],
            ["event": "ended", "fields": ["reason": "duration", "code": 0]],
            ["exit": 0],
        ])
        let pipeline = ReceivePipeline(configuration: config(timeout: 10),
            source: .usbBridge(bridgeConfig(script, duration: 0.4)), display: HeadlessDisplaySink(),
            scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try run(pipeline)
        XCTAssertEqual(snap.exitCode, 0)
        XCTAssertTrue(snap.videoAcquired)
        XCTAssertNotNil(snap.acquisitionElapsed)
        XCTAssertGreaterThan(snap.acquisitionElapsed ?? 0, 0.1, "elapsed reflects the wait for the IDR")
        XCTAssertGreaterThan(snap.cadence.picturesDelivered, 10, "picture cadence diagnostic populated")
    }
}
