// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The USB bridge supervision and the pipeline-over-bridge path, exercised
// against a FAKE bridge script (no hardware, no libusb). The fake speaks the bridge's
// documented channel contract — length-prefixed binary units on stdout, JSON events on
// stderr, parent-watch stdin — so these tests pin the Swift supervisor's deframing, event
// parsing, cancellation and child reaping, and the complete receive→record path over a
// supervised transport source. The real USB path is qualified by the transport
// tests and a separate physical-hardware procedure.
import Foundation
import XCTest
import GogglesLinkPlayback
import GogglesLinkPlayer
import GogglesLinkRecorder
@testable import GogglesLinkReceive

final class BridgeProcessTests: XCTestCase {
    /// Writes a fake bridge script that emits `stream` as length-prefixed frames on stdout
    /// and JSON events on stderr. `exitAfter` makes it exit once the frames are written
    /// (natural EOF); otherwise it waits for SIGINT / stdin close (the parent-watch stop).
    private func fakeBridge(dir: URL, stream: URL, exitAfter: Bool) throws -> URL {
        let script = dir.appendingPathComponent("fake_bridge.py")
        let body = """
        import sys, os, struct, json, signal, time, threading, argparse
        p = argparse.ArgumentParser()
        p.add_argument('--bus', type=int); p.add_argument('--port-path')
        p.add_argument('--watch-parent', action='store_true'); p.add_argument('--duration', type=float)
        p.add_argument('--libusb'); p.add_argument('--upstream')
        p.parse_args()
        def ev(e, **k):
            sys.stderr.write(json.dumps({'event': e, **k}) + '\\n'); sys.stderr.flush()
        # The SIGINT handler is installed BEFORE streaming, as in the production bridge. The
        # stdin watcher is started only when the bridge will wait for a stop: a daemon thread
        # blocked in `read()` at interpreter shutdown makes `Py_FinalizeEx` abort (SIGABRT).
        stop = threading.Event()
        def onsig(*a): stop.set()
        signal.signal(signal.SIGINT, onsig)
        ev('state', state='starting')
        data = open('\(stream.path)', 'rb').read()
        ev('state', state='streaming')
        n = 0
        for i in range(0, len(data), 4096):
            chunk = data[i:i+4096]
            sys.stdout.buffer.write(struct.pack('<I', len(chunk)) + chunk)
            sys.stdout.buffer.flush(); n += 1
        ev('stats', units=n, accepted=n, bytes=len(data), dropped=0,
           protocol_dropped=0, refused_after_error=0, framing_skipped_bytes=0, framing_errors=0, stalls=0)
        \(exitAfter ? "ev('state', state='stopped'); ev('ended', reason='duration', code=0); ev('exit', code=0); sys.exit(0)" : "")
        def watch():
            try:
                while sys.stdin.buffer.read(4096): pass
            except Exception: pass
            stop.set()
        threading.Thread(target=watch, daemon=True).start()
        while not stop.is_set(): time.sleep(0.02)
        ev('state', state='stopped'); ev('ended', reason='stop_requested', code=0); ev('exit', code=0)
        """
        try body.write(to: script, atomically: true, encoding: .utf8)
        return script
    }

    private func python() -> String {
        // The system python3 (stdlib only); the fake bridge needs no dependencies.
        "/usr/bin/python3"
    }

    func testBridgeDeframesUnitsAndParsesEvents() throws {
        let dir = try ReceiveTestSupport.scratch("bridge-deframe")
        defer { try? FileManager.default.removeItem(at: dir) }
        let stream = dir.appendingPathComponent("s.h264")
        try ReceiveTestSupport.fixture("a_idr_start.h264").write(to: stream)
        let script = try fakeBridge(dir: dir, stream: stream, exitAfter: true)
        let queue = UnitTransferQueue()
        let events = ReceiveTestSupport.EventBox()
        let ended = DispatchSemaphore(value: 0)
        let endCode = ReceiveTestSupport.IntBox(-1)
        let bridge = UsbBridgeProcess(
            configuration: UsbBridgeConfiguration(pythonPath: python(), bridgeScriptPath: script.path,
                                                  bus: 1, portPath: [1]),
            queue: queue,
            onEvent: { event in events.add(.log(level: "info", text: event.event)) },
            onEnd: { code in endCode.set(code); ended.signal() })
        try bridge.start()
        var units: [Data] = []
        let deadline = Date(timeIntervalSinceNow: 10)
        while Date() < deadline {
            if let unit = queue.pop(milliseconds: 50) { units.append(unit) }
            else if !bridge.isRunning { break }
        }
        _ = ended.wait(timeout: .now() + 5)
        let reassembled = units.reduce(Data(), +)
        XCTAssertEqual(reassembled, try ReceiveTestSupport.fixture("a_idr_start.h264"),
                       "the deframed units reassemble to the exact stream")
        XCTAssertEqual(endCode.current, 0, "the fake bridge exits cleanly")
        XCTAssertFalse(bridge.isRunning, "the child is reaped")
    }

    func testPipelineOverBridgeRecordsTheStream() throws {
        let dir = try ReceiveTestSupport.scratch("bridge-pipeline")
        defer { try? FileManager.default.removeItem(at: dir) }
        let stream = dir.appendingPathComponent("s.h264")
        try ReceiveTestSupport.fixture("a_idr_start.h264").write(to: stream)
        let script = try fakeBridge(dir: dir, stream: stream, exitAfter: true)
        let record = dir.appendingPathComponent("clip.mp4")
        let config = ReceivePipeline.Configuration(
            timing: .nominal, playbackEnabled: false, recordingURL: record,
            allowSoftwareFallback: true, pacePlayback: false)
        let pipeline = ReceivePipeline(
            configuration: config,
            source: .usbBridge(UsbBridgeConfiguration(pythonPath: python(), bridgeScriptPath: script.path,
                                                      bus: 1, portPath: [1])),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler,
            onEvent: { _ in })
        let snap = try ReceiveTestSupport.run(pipeline)
        // The live transport ended with its final access unit unconfirmed —
        // no following unit proved picture 48's end, so it is withheld and accounted and the
        // verified 47-picture prefix is retained as explicitly incomplete (the incomplete-prefix policy). The
        // bridge path itself recorded every confirmed picture of the delivered stream.
        XCTAssertEqual(snap.exitCode, 1,
                       "an incomplete recording is not a complete success: "
                       + "\(snap.failureReason ?? "none")")
        XCTAssertEqual(snap.picturesWritten, 47,
                       "every confirmed picture of the bridge-delivered fixture is recorded")
        XCTAssertEqual(snap.recordingCutoffWithheldPictures, 1,
                       "the unconfirmed final picture is withheld and accounted")
        XCTAssertGreaterThan(snap.bridgeUnits, 0, "bridge unit counters are observed")
        if case .publishedIncomplete = snap.recordingOutcome {} else {
            XCTFail("expected the verified prefix retained as incomplete, got \(snap.recordingOutcome)")
        }
    }

    func testBridgeCancelStopsAndReapsTheChild() throws {
        let dir = try ReceiveTestSupport.scratch("bridge-cancel")
        defer { try? FileManager.default.removeItem(at: dir) }
        let stream = dir.appendingPathComponent("s.h264")
        try ReceiveTestSupport.fixture("a_idr_start.h264").write(to: stream)
        let script = try fakeBridge(dir: dir, stream: stream, exitAfter: false)  // waits for stop
        let queue = UnitTransferQueue()
        let ended = DispatchSemaphore(value: 0)
        let bridge = UsbBridgeProcess(
            configuration: UsbBridgeConfiguration(pythonPath: python(), bridgeScriptPath: script.path,
                                                  bus: 1, portPath: [1]),
            queue: queue, onEvent: { _ in }, onEnd: { _ in ended.signal() })
        try bridge.start()
        // Wait until the bridge is streaming (some frames arrived), then cancel.
        let deadline = Date(timeIntervalSinceNow: 10)
        while queue.pop(milliseconds: 50) == nil, Date() < deadline {}
        XCTAssertTrue(bridge.isRunning)
        bridge.cancel()
        XCTAssertEqual(ended.wait(timeout: .now() + 5), .success, "the cancelled child is reaped")
        XCTAssertFalse(bridge.isRunning, "no child left running after cancel")
    }
}