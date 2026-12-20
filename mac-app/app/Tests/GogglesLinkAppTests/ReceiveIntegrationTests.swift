// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The app's receive session exercised end-to-end on its offline path (a file
// source, no hardware). Proves the in-process pipeline the app runs — receive → VideoToolbox
// playback → AVFoundation recording — drives the observable model state and publishes a
// verified recording. The USB source is qualified by the bridge tests and the physical
// procedure; here the model is driven with a development file source.
import AppKit
import AVFoundation
import CoreMedia
import Foundation
import Testing
import VideoToolbox
@testable import GogglesLink
import GogglesLinkPlayback
import GogglesLinkReceive

@MainActor
@Suite("Receive session (offline)")
struct ReceiveIntegrationTests {
    private func scratch() throws -> URL {
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("app-receive-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        return url
    }

    /// A short real H.264 stream from Apple's encoder (genuine pictures for the decode path).
    private nonisolated func encode(frames: Int) throws -> Data {
        var session: VTCompressionSession?
        let created = VTCompressionSessionCreate(
            allocator: nil, width: 160, height: 90, codecType: kCMVideoCodecType_H264,
            encoderSpecification: nil, imageBufferAttributes: nil,
            compressedDataAllocator: nil, outputCallback: nil, refcon: nil,
            compressionSessionOut: &session)
        guard created == noErr, let session else { throw EncodeError.create }
        defer { VTCompressionSessionInvalidate(session) }
        VTSessionSetProperty(session, key: kVTCompressionPropertyKey_ProfileLevel,
                             value: kVTProfileLevel_H264_Baseline_AutoLevel)
        VTSessionSetProperty(session, key: kVTCompressionPropertyKey_AllowFrameReordering, value: kCFBooleanFalse)
        VTSessionSetProperty(session, key: kVTCompressionPropertyKey_MaxKeyFrameInterval, value: 30 as CFNumber)
        VTCompressionSessionPrepareToEncodeFrames(session)
        let box = Box()
        for index in 0..<frames {
            var pixel: CVPixelBuffer?
            CVPixelBufferCreate(nil, 160, 90, kCVPixelFormatType_420YpCbCr8Planar, nil, &pixel)
            guard let pixel else { throw EncodeError.create }
            CVPixelBufferLockBaseAddress(pixel, [])
            if let base = CVPixelBufferGetBaseAddressOfPlane(pixel, 0) {
                let stride = CVPixelBufferGetBytesPerRowOfPlane(pixel, 0)
                for row in 0..<90 { memset(base.advanced(by: row * stride), Int32((index + row) & 0xFF), 160) }
            }
            CVPixelBufferUnlockBaseAddress(pixel, [])
            let signal = DispatchSemaphore(value: 0)
            VTCompressionSessionEncodeFrame(
                session, imageBuffer: pixel,
                presentationTimeStamp: CMTime(value: CMTimeValue(index), timescale: 30),
                duration: CMTime(value: 1, timescale: 30), frameProperties: nil,
                infoFlagsOut: nil) { status, _, sample in
                defer { signal.signal() }
                guard status == noErr, let sample, let format = sample.formatDescription,
                      let data = Self.annexB(from: sample) else { return }
                box.add(data, idr: Self.containsIDR(data), sets: Self.sets(from: format))
            }
            _ = signal.wait(timeout: .now() + .milliseconds(500))
        }
        let (units, sets) = box.result
        var stream = Data()
        for (unit, idr) in units {
            if idr { for set in sets { stream.append(Data([0, 0, 0, 1])); stream.append(set) } }
            stream.append(unit)
        }
        return stream
    }

    enum EncodeError: Error { case create }

    final class Box: @unchecked Sendable {
        private let lock = NSLock()
        private var units: [(Data, Bool)] = []
        private var sets: [Data] = []
        func add(_ d: Data, idr: Bool, sets s: [Data]) {
            lock.lock(); defer { lock.unlock() }
            if sets.isEmpty { sets = s }
            units.append((d, idr))
        }
        var result: ([(Data, Bool)], [Data]) { lock.lock(); defer { lock.unlock() }; return (units, sets) }
    }

    private nonisolated static func containsIDR(_ data: Data) -> Bool {
        let bytes = [UInt8](data)
        var i = 0
        while i + 3 < bytes.count {
            if bytes[i] == 0, bytes[i + 1] == 0, bytes[i + 2] == 1, bytes[i + 3] & 0x1F == 5 { return true }
            i += 1
        }
        return false
    }

    private nonisolated static func sets(from format: CMVideoFormatDescription) -> [Data] {
        var out: [Data] = []
        var count = 0
        CMVideoFormatDescriptionGetH264ParameterSetAtIndex(format, parameterSetIndex: 0,
            parameterSetPointerOut: nil, parameterSetSizeOut: nil, parameterSetCountOut: &count, nalUnitHeaderLengthOut: nil)
        for index in 0..<count {
            var pointer: UnsafePointer<UInt8>?
            var size = 0
            guard CMVideoFormatDescriptionGetH264ParameterSetAtIndex(format, parameterSetIndex: index,
                parameterSetPointerOut: &pointer, parameterSetSizeOut: &size,
                parameterSetCountOut: nil, nalUnitHeaderLengthOut: nil) == noErr, let pointer else { continue }
            out.append(Data(bytes: pointer, count: size))
        }
        return out
    }

    private nonisolated static func annexB(from sample: CMSampleBuffer) -> Data? {
        guard let block = CMSampleBufferGetDataBuffer(sample) else { return nil }
        let length = CMBlockBufferGetDataLength(block)
        var avcc = Data(count: length)
        guard avcc.withUnsafeMutableBytes({ raw in
            CMBlockBufferCopyDataBytes(block, atOffset: 0, dataLength: length, destination: raw.baseAddress!)
        }) == kCMBlockBufferNoErr else { return nil }
        let bytes = [UInt8](avcc)
        var out = Data()
        var pos = 0
        while pos + 4 <= bytes.count {
            let size = Int(bytes[pos]) << 24 | Int(bytes[pos + 1]) << 16 | Int(bytes[pos + 2]) << 8 | Int(bytes[pos + 3])
            pos += 4
            guard size > 0, pos + size <= bytes.count else { break }
            out.append(Data([0, 0, 0, 1]))
            out.append(contentsOf: bytes[pos..<(pos + size)])
            pos += size
        }
        return out
    }

    @Test("The app's receive session plays and records a file source end-to-end")
    func fileSourcePlaysAndRecords() async throws {
        let dir = try scratch()
        defer { try? FileManager.default.removeItem(at: dir) }
        let stream = dir.appendingPathComponent("s.h264")
        try encode(frames: 60).write(to: stream)
        let record = dir.appendingPathComponent("clip.mp4")

        let model = ReceiveSessionModel()
        model.devFileURL = stream
        model.useNominal = true
        model.recordEnabled = true
        model.recordPath = record.path
        model.start()
        #expect(model.isRunning)

        // Yield the main actor so the display scheduler (main queue) can run while we wait.
        let deadline = ContinuousClock.now + .seconds(30)
        while model.snapshot.exitCode == nil, ContinuousClock.now < deadline {
            try await Task.sleep(for: .milliseconds(20))
        }
        let snap = model.snapshot
        #expect(snap.exitCode == 0, "failure: \(snap.failureReason ?? "none")")
        #expect(snap.samplesDelivered >= 50)
        #expect(snap.picturesDecoded == snap.samplesDelivered)
        #expect(snap.picturesWritten == snap.samplesDelivered)
        #expect(snap.picturesEnqueued == snap.presentationUnknown, "enqueue is never presentation")
        if case .published(let path) = snap.recordingOutcome {
            #expect(path == record.path)
        } else {
            Issue.record("expected a published recording, got \(snap.recordingOutcome)")
        }
        #expect(!model.isRunning)
    }

    @Test("A cancelled receive session publishes nothing")
    func cancelPublishesNothing() async throws {
        let dir = try scratch()
        defer { try? FileManager.default.removeItem(at: dir) }
        let stream = dir.appendingPathComponent("s.h264")
        try encode(frames: 600).write(to: stream)
        let record = dir.appendingPathComponent("clip.mp4")

        let model = ReceiveSessionModel()
        model.devFileURL = stream
        model.rateMode = .nominal
        model.recordEnabled = true
        model.recordPath = record.path
        model.start()
        let deadline = ContinuousClock.now + .seconds(10)
        while model.snapshot.picturesWritten < 5, ContinuousClock.now < deadline {
            try await Task.sleep(for: .milliseconds(20))
        }
        model.cancel()   // the destructive Cancel discards
        let exitDeadline = ContinuousClock.now + .seconds(10)
        while model.snapshot.exitCode == nil, ContinuousClock.now < exitDeadline {
            try await Task.sleep(for: .milliseconds(20))
        }
        #expect(model.snapshot.cancelled)
        #expect(model.snapshot.recordingOutcome == .cancelled)
        #expect(!FileManager.default.fileExists(atPath: record.path))
    }

    @Test("A normal Stop finalises and publishes the recording")
    func stopPublishesTheRecording() async throws {
        let dir = try scratch()
        defer { try? FileManager.default.removeItem(at: dir) }
        let stream = dir.appendingPathComponent("s.h264")
        try encode(frames: 600).write(to: stream)
        let record = dir.appendingPathComponent("clip.mp4")

        let model = ReceiveSessionModel()
        model.devFileURL = stream
        model.rateMode = .nominal
        model.recordEnabled = true
        model.recordPath = record.path
        model.start()
        let deadline = ContinuousClock.now + .seconds(10)
        while model.snapshot.picturesWritten < 5, ContinuousClock.now < deadline {
            try await Task.sleep(for: .milliseconds(20))
        }
        model.stop()   // the normal Stop finalises and publishes
        let exitDeadline = ContinuousClock.now + .seconds(15)
        while model.snapshot.exitCode == nil, ContinuousClock.now < exitDeadline {
            try await Task.sleep(for: .milliseconds(20))
        }
        #expect(model.snapshot.exitCode == 0)
        #expect(!model.snapshot.cancelled)
        if case .published(let path) = model.snapshot.recordingOutcome {
            #expect(path == record.path)
        } else {
            Issue.record("a normal Stop must publish, got \(model.snapshot.recordingOutcome)")
        }
        #expect(FileManager.default.fileExists(atPath: record.path))
    }

    /// A VUI-bearing SPS (id 31, nominal 30: time_scale=60, num_units_in_tick=1, fixed=0),
    /// crafted so the automatic path has deterministic timing evidence (Apple's encoder emits
    /// no VUI). Prepending it lets the probe resolve the rate; the receiver decodes the real
    /// encoder pictures with their own SPS/PPS.
    private nonisolated static var vuiSPS: Data {
        Data([0x00, 0x00, 0x00, 0x01, 0x67, 0x42, 0x00, 0x1e, 0x04, 0x1d, 0x05, 0x1b,
              0x42, 0x00, 0x00, 0x03, 0x00, 0x02, 0x00, 0x00, 0x03, 0x00, 0x78])
    }

    @Test("Automatic timing resolves the rate from the stream's VUI")
    func automaticResolvesVUIFromStream() async throws {
        let dir = try scratch()
        defer { try? FileManager.default.removeItem(at: dir) }
        let stream = dir.appendingPathComponent("s.h264")
        try (Self.vuiSPS + encode(frames: 60)).write(to: stream)
        let record = dir.appendingPathComponent("clip.mp4")

        let model = ReceiveSessionModel()
        model.devFileURL = stream
        model.rateMode = .automatic
        model.recordEnabled = true
        model.recordPath = record.path
        model.start()
        let deadline = ContinuousClock.now + .seconds(30)
        while model.snapshot.exitCode == nil, ContinuousClock.now < deadline {
            try await Task.sleep(for: .milliseconds(20))
        }
        let snap = model.snapshot
        #expect(snap.exitCode == 0, "failure: \(snap.failureReason ?? "none")")
        #expect(snap.rateSource == .vuiNominal)
        #expect(snap.rate == (try! VideoRate.parse("30").get()))
        #expect(snap.videoAcquired)
        if case .published = snap.recordingOutcome {} else {
            Issue.record("expected publication, got \(snap.recordingOutcome)")
        }
    }

    @Test("Automatic timing without VUI fails honestly asking for a rate")
    func automaticWithoutVUIFailsHonestly() async throws {
        let dir = try scratch()
        defer { try? FileManager.default.removeItem(at: dir) }
        let stream = dir.appendingPathComponent("s.h264")
        try encode(frames: 60).write(to: stream)   // Apple's encoder emits no VUI
        let record = dir.appendingPathComponent("clip.mp4")

        let model = ReceiveSessionModel()
        model.devFileURL = stream
        model.rateMode = .automatic
        model.recordEnabled = true
        model.recordPath = record.path
        model.start()
        let deadline = ContinuousClock.now + .seconds(30)
        while model.snapshot.exitCode == nil, ContinuousClock.now < deadline {
            try await Task.sleep(for: .milliseconds(20))
        }
        let snap = model.snapshot
        #expect(snap.exitCode == 1)
        #expect(snap.failureReason?.contains("--fps") == true,
                "asks for an explicit rate: \(snap.failureReason ?? "nil")")
        #expect(!FileManager.default.fileExists(atPath: record.path))
    }
}
// Lifecycle and event-order rules of the app's receive model (offline, file source).
extension ReceiveIntegrationTests {
    private func runningModel(frames: Int, in dir: URL) throws -> ReceiveSessionModel {
        let stream = dir.appendingPathComponent("s-\(UUID().uuidString).h264")
        try encode(frames: frames).write(to: stream)
        let model = ReceiveSessionModel()
        model.devFileURL = stream
        model.useNominal = true
        model.start()
        return model
    }

    private func waitForEnd(_ model: ReceiveSessionModel) async throws {
        let deadline = ContinuousClock.now + .seconds(30)
        while model.isRunning, ContinuousClock.now < deadline {
            try await Task.sleep(for: .milliseconds(20))
        }
    }

    @Test("A failed state event does not release the Start guard before the terminal snapshot")
    func failedStateKeepsTheGuardUntilTerminal() async throws {
        let dir = try scratch()
        defer { try? FileManager.default.removeItem(at: dir) }
        let model = try runningModel(frames: 600, in: dir)
        #expect(model.isRunning)
        model.handle(.state(.failed, detail: nil), generation: model.runGeneration)
        #expect(model.isRunning, "the run is over only with its terminal snapshot")
        #expect(!model.canStart)
        model.cancel()
        try await waitForEnd(model)
        #expect(!model.isRunning)
        #expect(model.snapshot.exitCode != nil)
    }

    @Test("An older snapshot never overwrites a newer one")
    func staleSnapshotIsIgnored() async throws {
        let dir = try scratch()
        defer { try? FileManager.default.removeItem(at: dir) }
        let model = try runningModel(frames: 30, in: dir)
        try await waitForEnd(model)
        let terminal = model.snapshot
        #expect(terminal.exitCode != nil)
        var stale = ReceiveSnapshot()
        stale.sequence = 1
        model.handle(.snapshot(stale), generation: model.runGeneration)
        #expect(model.snapshot == terminal, "the terminal snapshot stays")
    }

    @Test("Events of an earlier run never change the run that replaced it")
    func earlierRunEventsAreIgnored() async throws {
        let dir = try scratch()
        defer { try? FileManager.default.removeItem(at: dir) }
        let model = try runningModel(frames: 30, in: dir)
        try await waitForEnd(model)
        let firstGeneration = model.runGeneration
        let firstTerminal = model.snapshot
        let stream = dir.appendingPathComponent("second.h264")
        try encode(frames: 600).write(to: stream)
        model.devFileURL = stream
        model.start()
        #expect(model.isRunning)
        var late = firstTerminal
        late.sequence = Int.max
        model.handle(.snapshot(late), generation: firstGeneration)
        #expect(model.isRunning, "a late terminal snapshot of the first run is ignored")
        model.cancel()
        try await waitForEnd(model)
        #expect(!model.isRunning)
    }
}
