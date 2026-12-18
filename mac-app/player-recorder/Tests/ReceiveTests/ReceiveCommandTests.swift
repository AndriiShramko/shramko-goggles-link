// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// MAC-PIPELINE: command-level contract of gl-receive (the built executable). Pins the automatic
// timing default for the supported --usb live path, the --auto choice for file sources, the
// preserved explicit-rate requirement for file/pipe, and the deliberate-duration clean stop
// (N13) end-to-end through the command's exit code and JSON events.
import Foundation
import XCTest
import GogglesLinkPlayback
@testable import GogglesLinkReceive

final class ReceiveCommandTests: XCTestCase {
    private final class Token {}
    private var glReceive: URL {
        Bundle(for: Token.self).bundleURL.deletingLastPathComponent().appendingPathComponent("gl-receive")
    }

    private func scratch() throws -> URL {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("gl-receive-cmd-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        return url
    }

    private func run(_ args: [String], dir: URL) throws -> (status: Int32, stdout: String, stderr: String) {
        guard FileManager.default.isExecutableFile(atPath: glReceive.path) else {
            throw XCTSkip("gl-receive executable not built beside the XCTest bundle")
        }
        let process = Process()
        process.executableURL = glReceive
        process.arguments = args
        let out = dir.appendingPathComponent("out.log")
        let err = dir.appendingPathComponent("err.log")
        FileManager.default.createFile(atPath: out.path, contents: Data())
        FileManager.default.createFile(atPath: err.path, contents: Data())
        let outHandle = try FileHandle(forWritingTo: out)
        let errHandle = try FileHandle(forWritingTo: err)
        process.standardOutput = outHandle
        process.standardError = errHandle
        process.standardInput = FileHandle.nullDevice
        try process.run()
        process.waitUntilExit()
        try? outHandle.close()
        try? errHandle.close()
        return (process.terminationStatus,
                String(decoding: try Data(contentsOf: out), as: UTF8.self),
                String(decoding: try Data(contentsOf: err), as: UTF8.self))
    }

    private func scriptBridge(dir: URL, steps: [[String: Any]]) throws -> URL {
        let data = try JSONSerialization.data(withJSONObject: steps)
        let json = String(decoding: data, as: UTF8.self)
        let script = dir.appendingPathComponent("fake_bridge.py")
        let body = """
        import sys, json, time, struct, argparse, signal
        p = argparse.ArgumentParser()
        p.add_argument('--bus', type=int); p.add_argument('--port-path')
        p.add_argument('--watch-parent', action='store_true'); p.add_argument('--duration', type=float)
        p.add_argument('--libusb'); p.add_argument('--upstream'); p.add_argument('--raw-bulk')
        p.parse_args()
        steps = json.loads('''\(json)''')
        def ev(e, **k):
            sys.stderr.write(json.dumps({'event': e, **k}) + '\\n'); sys.stderr.flush()
        def unit(h):
            d = bytes.fromhex(h); sys.stdout.buffer.write(struct.pack('<I', len(d)) + d); sys.stdout.buffer.flush()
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

    private func usbArgs(_ bridge: URL, extra: [String] = []) -> [String] {
        ["--usb", "--bus", "1", "--port-path", "1", "--python", "/usr/bin/python3",
         "--bridge", bridge.path] + extra
    }

    func testFileSourceWithoutARateIsAUsageError() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        let stream = dir.appendingPathComponent("s.h264")
        try ReceiveTestSupport.encode(frames: 30).write(to: stream)
        let result = try run([stream.path], dir: dir)
        XCTAssertEqual(result.status, 2, "a file source still requires an explicit timing choice")
        XCTAssertTrue(result.stderr.contains("--fps") || result.stderr.contains("--auto"))
    }

    func testAutoFileSourceResolvesVUIAndExitsZero() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        let sps = TestSPS.make(spsID: 31, numUnitsInTick: 1, timeScale: 60, fixed: false)
        let stream = dir.appendingPathComponent("s.h264")
        try (sps + ReceiveTestSupport.encode(frames: 60, keyframeInterval: 30)).write(to: stream)
        let record = dir.appendingPathComponent("clip.mp4")
        let result = try run(["--auto", "--no-pace", "--record", record.path, stream.path], dir: dir)
        XCTAssertEqual(result.status, 0, "failure: \(result.stderr)")
        XCTAssertTrue(result.stdout.contains("\"rateSource\":\"vuiNominal\""),
                      "the resolved rate source is reported: \(result.stdout.suffix(400))")
        XCTAssertTrue(FileManager.default.fileExists(atPath: record.path))
    }

    func testAutoFileSourceWithoutVUIFailsAskingForRate() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        let stream = dir.appendingPathComponent("s.h264")
        try (TestSPS.make(spsID: 0, vui: false) + Data([0, 0, 0, 1, 0x09, 0xF0])).write(to: stream)
        let result = try run(["--auto", "--no-pace", stream.path], dir: dir)
        XCTAssertEqual(result.status, 1)
        XCTAssertTrue(result.stdout.contains("--fps"), "asks for an explicit rate: \(result.stdout.suffix(400))")
    }

    func testUSBDefaultsToAutomaticTiming() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        // No --fps/--nominal/--auto: --usb defaults to automatic. The bridge delivers a VUI SPS
        // (rate resolves) then a deliberate duration completion (clean stop, no IDR needed).
        let sps = TestSPS.make(spsID: 0, numUnitsInTick: 1, timeScale: 60, fixed: false)
            + Data([0, 0, 0, 1, 0x09, 0xF0])   // trailing AUD closes the SPS NAL for the probe
        let hex = sps.map { String(format: "%02x", $0) }.joined()
        let bridge = try scriptBridge(dir: dir, steps: [
            ["unit": hex],
            ["sleep": 0.2],
            ["event": "ended", "fields": ["reason": "duration", "code": 0]],
            ["exit": 0],
        ])
        let result = try run(usbArgs(bridge, extra: ["--duration", "0.2"]), dir: dir)
        XCTAssertEqual(result.status, 0, "a deliberate USB duration expiry is a clean stop: \(result.stderr)")
        XCTAssertTrue(result.stdout.contains("\"rateSource\":\"vuiNominal\""),
                      "automatic timing resolved from the stream: \(result.stdout.suffix(400))")
        XCTAssertTrue(result.stdout.contains("\"bridgeEndReason\":\"duration\""))
    }

    func testUSBDurationBeforeAcquisitionIsCleanNotEOF() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        let record = dir.appendingPathComponent("clip.mp4")
        // Transport streaming, no video, deliberate duration completion.
        let bridge = try scriptBridge(dir: dir, steps: [
            ["event": "state", "fields": ["state": "streaming"]],
            ["sleep": 0.2],
            ["event": "ended", "fields": ["reason": "duration", "code": 0]],
            ["exit": 0],
        ])
        let result = try run(usbArgs(bridge, extra: ["--duration", "0.2", "--record", record.path]), dir: dir)
        XCTAssertEqual(result.status, 0, "deliberate duration before video is clean, not EOF failure")
        XCTAssertFalse(result.stdout.contains("input ended before any video"),
                       "not misclassified as unexpected EOF: \(result.stdout.suffix(400))")
        XCTAssertFalse(FileManager.default.fileExists(atPath: record.path), "no empty recording")
    }

    func testUSBUnexpectedEOFIsFailure() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        // Timing resolves (a VUI SPS arrives), then the bridge exits 0 with NO ended event and
        // no IDR: an unexpected EOF, distinct from a deliberate duration completion.
        let sps = TestSPS.make(spsID: 0, numUnitsInTick: 1, timeScale: 60, fixed: false)
            + Data([0, 0, 0, 1, 0x09, 0xF0])
        let hex = sps.map { String(format: "%02x", $0) }.joined()
        let bridge = try scriptBridge(dir: dir, steps: [
            ["unit": hex],
            ["event": "state", "fields": ["state": "streaming"]],
            ["sleep": 0.2],
            ["exit": 0],   // no ended event: unexpected EOF
        ])
        let result = try run(usbArgs(bridge), dir: dir)
        XCTAssertEqual(result.status, 1)
        XCTAssertTrue(result.stdout.contains("input ended before any video"),
                      "unexpected EOF after timing resolution: \(result.stdout.suffix(400))")
    }
}
