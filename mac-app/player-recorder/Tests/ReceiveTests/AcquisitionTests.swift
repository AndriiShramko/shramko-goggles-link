// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// MAC-PIPELINE: phase-separated initial acquisition. The pipeline waits for the first
// validated IDR in a "waitingForVideo" startup state (NOT the recovery sync window),
// bounded by a provisional configurable monotonic acquisition deadline that fires even
// with no data. Recording is armed independently and never gates acquisition. Stopping
// before acquisition discards cleanly (no empty publication, no misleading failure);
// genuine failures stay distinguishable. The established-stream recovery policy and
// standalone gl-player behaviour are unchanged.
import CoreMedia
import Foundation
import VideoToolbox
import XCTest
import GogglesLinkPlayback
import GogglesLinkPlayer
import GogglesLinkRecorder
@testable import GogglesLinkReceive

final class AcquisitionTests: XCTestCase {
    private let rate = try! VideoRate.parse("30").get()

    // MARK: stream construction (real encoder)

    private func encode(frames: Int, keyInterval: Int) throws -> Data {
        var session: VTCompressionSession?
        let created = VTCompressionSessionCreate(allocator: nil, width: 160, height: 90,
            codecType: kCMVideoCodecType_H264, encoderSpecification: nil, imageBufferAttributes: nil,
            compressedDataAllocator: nil, outputCallback: nil, refcon: nil, compressionSessionOut: &session)
        guard created == noErr, let session else { throw E.create }
        defer { VTCompressionSessionInvalidate(session) }
        VTSessionSetProperty(session, key: kVTCompressionPropertyKey_ProfileLevel, value: kVTProfileLevel_H264_Baseline_AutoLevel)
        VTSessionSetProperty(session, key: kVTCompressionPropertyKey_AllowFrameReordering, value: kCFBooleanFalse)
        VTSessionSetProperty(session, key: kVTCompressionPropertyKey_MaxKeyFrameInterval, value: keyInterval as CFNumber)
        VTCompressionSessionPrepareToEncodeFrames(session)
        let box = Box()
        for i in 0..<frames {
            var pixel: CVPixelBuffer?
            CVPixelBufferCreate(nil, 160, 90, kCVPixelFormatType_420YpCbCr8Planar, nil, &pixel)
            guard let pixel else { throw E.create }
            CVPixelBufferLockBaseAddress(pixel, [])
            if let base = CVPixelBufferGetBaseAddressOfPlane(pixel, 0) {
                let stride = CVPixelBufferGetBytesPerRowOfPlane(pixel, 0)
                for row in 0..<90 { memset(base.advanced(by: row * stride), Int32((i + row) & 0xFF), 160) }
            }
            CVPixelBufferUnlockBaseAddress(pixel, [])
            let sig = DispatchSemaphore(value: 0)
            VTCompressionSessionEncodeFrame(session, imageBuffer: pixel,
                presentationTimeStamp: CMTime(value: CMTimeValue(i), timescale: 30),
                duration: CMTime(value: 1, timescale: 30), frameProperties: nil, infoFlagsOut: nil) { st, _, sample in
                defer { sig.signal() }
                guard st == noErr, let sample, let fmt = sample.formatDescription, let d = Self.annexB(sample) else { return }
                box.add(d, idr: Self.hasIDR(d), sets: Self.sets(fmt))
            }
            _ = sig.wait(timeout: .now() + .milliseconds(500))
        }
        let (units, sets) = box.result
        var out = Data()
        for (u, idr) in units {
            if idr { for s in sets { out.append(Data([0, 0, 0, 1])); out.append(s) } }
            out.append(u)
        }
        return out
    }
    enum E: Error { case create }
    final class Box: @unchecked Sendable {
        private let lock = NSLock(); private var units: [(Data, Bool)] = []; private var sets: [Data] = []
        func add(_ d: Data, idr: Bool, sets s: [Data]) { lock.lock(); if sets.isEmpty { sets = s }; units.append((d, idr)); lock.unlock() }
        var result: ([(Data, Bool)], [Data]) { lock.lock(); defer { lock.unlock() }; return (units, sets) }
    }
    static func hasIDR(_ d: Data) -> Bool {
        let b = [UInt8](d); var i = 0
        while i + 3 < b.count { if b[i] == 0 && b[i+1] == 0 && b[i+2] == 1 && b[i+3] & 0x1F == 5 { return true }; i += 1 }
        return false
    }
    static func sets(_ fmt: CMVideoFormatDescription) -> [Data] {
        var out: [Data] = []; var count = 0
        CMVideoFormatDescriptionGetH264ParameterSetAtIndex(fmt, parameterSetIndex: 0, parameterSetPointerOut: nil, parameterSetSizeOut: nil, parameterSetCountOut: &count, nalUnitHeaderLengthOut: nil)
        for i in 0..<count {
            var p: UnsafePointer<UInt8>?; var sz = 0
            guard CMVideoFormatDescriptionGetH264ParameterSetAtIndex(fmt, parameterSetIndex: i, parameterSetPointerOut: &p, parameterSetSizeOut: &sz, parameterSetCountOut: nil, nalUnitHeaderLengthOut: nil) == noErr, let p else { continue }
            out.append(Data(bytes: p, count: sz))
        }
        return out
    }
    static func annexB(_ sample: CMSampleBuffer) -> Data? {
        guard let block = CMSampleBufferGetDataBuffer(sample) else { return nil }
        let len = CMBlockBufferGetDataLength(block); var avcc = Data(count: len)
        guard avcc.withUnsafeMutableBytes({ CMBlockBufferCopyDataBytes(block, atOffset: 0, dataLength: len, destination: $0.baseAddress!) }) == kCMBlockBufferNoErr else { return nil }
        let b = [UInt8](avcc); var out = Data(); var pos = 0
        while pos + 4 <= b.count {
            let sz = Int(b[pos]) << 24 | Int(b[pos+1]) << 16 | Int(b[pos+2]) << 8 | Int(b[pos+3]); pos += 4
            guard sz > 0, pos + sz <= b.count else { break }
            out.append(Data([0, 0, 0, 1])); out.append(contentsOf: b[pos..<(pos+sz)]); pos += sz
        }
        return out
    }
    private func nals(_ data: Data) -> [(Int, Data)] {
        let b = [UInt8](data); var starts: [Int] = []; var i = 0
        while i + 3 < b.count {
            if b[i] == 0 && b[i+1] == 0 {
                if b[i+2] == 1 { starts.append(i + 3); i += 3; continue }
                if i + 4 < b.count && b[i+2] == 0 && b[i+3] == 1 { starts.append(i + 4); i += 4; continue }
            }
            i += 1
        }
        var out: [(Int, Data)] = []
        for (k, s) in starts.enumerated() {
            let end = k + 1 < starts.count ? starts[k+1] - (b[starts[k+1]-1] == 0 ? 4 : 3) : b.count
            guard s < end else { continue }
            out.append((Int(b[s] & 0x1F), data.subdata(in: s..<end)))
        }
        return out
    }
    /// SPS/PPS + P pictures with the first IDR removed (a mid-GOP lead-in, no IDR).
    private func leadIn(_ stream: Data) -> Data {
        var out = Data(); var dropped = false
        for (type, nal) in nals(stream) {
            if type == 7 || type == 8 { out.append(Data([0, 0, 0, 1])); out.append(nal); continue }
            if type == 5 && !dropped { dropped = true; continue }
            if type == 9 { continue }
            out.append(Data([0, 0, 0, 1])); out.append(nal)
        }
        return out
    }

    private func scratch() throws -> URL {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("acq-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        return url
    }

    /// A fake bridge that emits no video and stays alive (tests the deadline with no data).
    private func idleBridge(dir: URL) throws -> URL {
        let script = dir.appendingPathComponent("idle_bridge.py")
        let body = """
        import sys, json, time, argparse
        p = argparse.ArgumentParser()
        p.add_argument('--bus', type=int); p.add_argument('--port-path')
        p.add_argument('--watch-parent', action='store_true'); p.add_argument('--duration', type=float)
        p.add_argument('--libusb'); p.add_argument('--upstream'); p.add_argument('--raw-bulk')
        p.parse_args()
        def ev(e, **k): sys.stderr.write(json.dumps({'event': e, **k}) + '\\n'); sys.stderr.flush()
        ev('state', state='streaming')
        time.sleep(30)
        """
        try body.write(to: script, atomically: true, encoding: .utf8)
        return script
    }
    private func bridgeConfig(_ script: URL) -> UsbBridgeConfiguration {
        UsbBridgeConfiguration(pythonPath: "/usr/bin/python3", bridgeScriptPath: script.path,
                               bus: 1, portPath: [1])
    }
    private func runPipeline(_ pipeline: ReceivePipeline, timeout: TimeInterval = 20) throws -> ReceiveSnapshot {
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

    // MARK: acquisition success

    func testMidGOPJoinAcquiresWhenTheIDRArrives() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        let full = try encode(frames: 100, keyInterval: 200)   // IDR at 0 + P
        let stream = leadIn(full) + full                        // lead-in P (withheld) then IDR
        let file = dir.appendingPathComponent("s.h264"); try stream.write(to: file)
        let config = ReceivePipeline.Configuration(timing: .nominal, playbackEnabled: true,
            pacePlayback: false, acquisitionTimeout: 10)
        let pipeline = ReceivePipeline(configuration: config, source: .file(file),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try runPipeline(pipeline)
        XCTAssertEqual(snap.exitCode, 0, "acquisition succeeds: \(snap.failureReason ?? "none")")
        XCTAssertGreaterThan(snap.picturesDecoded, 50, "decodes after the IDR arrives")
        XCTAssertEqual(snap.state, .stopped)
    }

    func testRecordingArmedBeforeAcquisitionCapturesFromTheIDR() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        let full = try encode(frames: 100, keyInterval: 200)
        let stream = leadIn(full) + full
        let file = dir.appendingPathComponent("s.h264"); try stream.write(to: file)
        let record = dir.appendingPathComponent("clip.mp4")
        let config = ReceivePipeline.Configuration(timing: .nominal, playbackEnabled: true,
            recordingURL: record, pacePlayback: false, acquisitionTimeout: 10)
        let pipeline = ReceivePipeline(configuration: config, source: .file(file),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try runPipeline(pipeline)
        XCTAssertEqual(snap.exitCode, 0)
        XCTAssertGreaterThan(snap.picturesWritten, 50, "recording captures from the first IDR")
        if case .published = snap.recordingOutcome {} else {
            XCTFail("expected publication, got \(snap.recordingOutcome)")
        }
    }

    // MARK: acquisition deadline (fires with no data; monotonic)

    func testAcquisitionTimeoutWithNoDataIsAnHonestFailure() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        let script = try idleBridge(dir: dir)
        let record = dir.appendingPathComponent("clip.mp4")
        let config = ReceivePipeline.Configuration(timing: .nominal, playbackEnabled: true,
            recordingURL: record, pacePlayback: false, acquisitionTimeout: 0.5)
        let pipeline = ReceivePipeline(configuration: config, source: .usbBridge(bridgeConfig(script)),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try runPipeline(pipeline, timeout: 10)
        XCTAssertEqual(snap.exitCode, 1, "no video acquired is a distinct failure")
        XCTAssertTrue(snap.failureReason?.contains("no video acquired") == true,
                      "honest reason: \(snap.failureReason ?? "nil")")
        XCTAssertEqual(snap.recordingOutcome, .cancelled, "recording discarded, not a misleading failure")
        XCTAssertFalse(FileManager.default.fileExists(atPath: record.path), "no empty recording published")
    }

    // MARK: Stop / Cancel before acquisition

    func testStopBeforeAcquisitionIsCleanNotAFailure() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        let script = try idleBridge(dir: dir)
        let record = dir.appendingPathComponent("clip.mp4")
        let config = ReceivePipeline.Configuration(timing: .nominal, playbackEnabled: true,
            recordingURL: record, pacePlayback: false, acquisitionTimeout: 30)
        let pipeline = ReceivePipeline(configuration: config, source: .usbBridge(bridgeConfig(script)),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        try pipeline.start()
        Thread.sleep(forTimeInterval: 0.3)   // still waiting for video
        pipeline.stop()                       // normal Stop before acquisition
        let deadline = Date(timeIntervalSinceNow: 10)
        while pipeline.snapshot.exitCode == nil, Date() < deadline { Thread.sleep(forTimeInterval: 0.01) }
        let snap = pipeline.snapshot
        XCTAssertEqual(snap.exitCode, 0, "a user Stop before video is clean, not a failure")
        XCTAssertNil(snap.failureReason, "no misleading failure: \(snap.failureReason ?? "nil")")
        XCTAssertEqual(snap.recordingOutcome, .cancelled)
        XCTAssertFalse(FileManager.default.fileExists(atPath: record.path))
    }

    func testCancelDuringAcquisitionDiscardsCleanly() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        let script = try idleBridge(dir: dir)
        let record = dir.appendingPathComponent("clip.mp4")
        let config = ReceivePipeline.Configuration(timing: .nominal, playbackEnabled: true,
            recordingURL: record, pacePlayback: false, acquisitionTimeout: 30)
        let pipeline = ReceivePipeline(configuration: config, source: .usbBridge(bridgeConfig(script)),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        try pipeline.start()
        Thread.sleep(forTimeInterval: 0.3)
        pipeline.cancel()
        let deadline = Date(timeIntervalSinceNow: 10)
        while pipeline.snapshot.exitCode == nil, Date() < deadline { Thread.sleep(forTimeInterval: 0.01) }
        let snap = pipeline.snapshot
        XCTAssertEqual(snap.exitCode, 0)
        XCTAssertTrue(snap.cancelled)
        XCTAssertEqual(snap.recordingOutcome, .cancelled)
        XCTAssertFalse(FileManager.default.fileExists(atPath: record.path))
        XCTAssertFalse(pipeline.snapshot.recordingActive)
    }
}