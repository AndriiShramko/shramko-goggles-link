// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Test support: a real VideoToolbox encoder stream (genuine pictures for the
// decode path), owned scratch directories, and a synchronous driver that runs the pipeline
// to completion and collects its events. No network, no hardware, no media binaries.
import CoreMedia
import Foundation
import VideoToolbox
import XCTest
import GogglesLinkPlayback
import GogglesLinkPlayer
import GogglesLinkRecorder
@testable import GogglesLinkReceive

enum ReceiveTestSupport {
    /// An owned scratch directory, removed by the caller's defer.
    static func scratch(_ tag: String) throws -> URL {
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("receive-tests-\(tag)-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        return url
    }

    /// The receiver's tracked encoder-output vectors (shared with the receiver and
    /// recorder tests), resolved relative to the compiled source file so a moved or
    /// renamed tree fails visibly rather than skipping. Same approach as the recorder
    /// tests' `RecorderFixtures`; no in-memory fixture replacement is involved.
    static func fixture(_ name: String) throws -> Data {
        let url = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("GogglesLinkPlaybackTests/Fixtures")
            .appendingPathComponent(name)
        return try Data(contentsOf: url)
    }

    /// A real H.264 stream from Apple's encoder: one reference picture, no B-frames, a key
    /// picture every `keyframeInterval`, parameter sets before every key picture.
    static func encode(frames: Int, keyframeInterval: Int = 30,
                       width: Int = 160, height: Int = 90) throws -> Data {
        var session: VTCompressionSession?
        let created = VTCompressionSessionCreate(
            allocator: nil, width: Int32(width), height: Int32(height),
            codecType: kCMVideoCodecType_H264, encoderSpecification: nil,
            imageBufferAttributes: nil, compressedDataAllocator: nil,
            outputCallback: nil, refcon: nil, compressionSessionOut: &session)
        guard created == noErr, let session else { throw EncodeError.create(created) }
        defer { VTCompressionSessionInvalidate(session) }
        let props: [(CFString, CFTypeRef)] = [
            (kVTCompressionPropertyKey_ProfileLevel, kVTProfileLevel_H264_Baseline_AutoLevel),
            (kVTCompressionPropertyKey_AllowFrameReordering, kCFBooleanFalse),
            (kVTCompressionPropertyKey_MaxKeyFrameInterval, keyframeInterval as CFNumber),
            (kVTCompressionPropertyKey_ExpectedFrameRate, 30 as CFNumber),
        ]
        for (key, value) in props {
            guard VTSessionSetProperty(session, key: key, value: value) == noErr else {
                throw EncodeError.property(key as String)
            }
        }
        guard VTCompressionSessionPrepareToEncodeFrames(session) == noErr else { throw EncodeError.prepare }
        let box = UnitBox()
        for index in 0..<frames {
            var pixel: CVPixelBuffer?
            CVPixelBufferCreate(nil, width, height, kCVPixelFormatType_420YpCbCr8Planar, nil, &pixel)
            guard let pixel else { throw EncodeError.pixel }
            CVPixelBufferLockBaseAddress(pixel, [])
            if let base = CVPixelBufferGetBaseAddressOfPlane(pixel, 0) {
                let stride = CVPixelBufferGetBytesPerRowOfPlane(pixel, 0)
                for row in 0..<height {
                    memset(base.advanced(by: row * stride), Int32((index * 7 + row) & 0xFF), width)
                }
            }
            CVPixelBufferUnlockBaseAddress(pixel, [])
            let signal = DispatchSemaphore(value: 0)
            let status = VTCompressionSessionEncodeFrame(
                session, imageBuffer: pixel,
                presentationTimeStamp: CMTime(value: CMTimeValue(index), timescale: 30),
                duration: CMTime(value: 1, timescale: 30), frameProperties: nil,
                infoFlagsOut: nil) { status, _, sample in
                defer { signal.signal() }
                guard status == noErr, let sample, let format = sample.formatDescription,
                      let data = annexB(from: sample) else { return }
                box.add(data, idr: containsIDR(data), sets: parameterSets(from: format))
            }
            guard status == noErr else { throw EncodeError.frame(status) }
            _ = signal.wait(timeout: .now() + .milliseconds(500))
        }
        let (units, sets) = box.result
        guard units.count == frames else { throw EncodeError.short(units.count, frames) }
        var stream = Data()
        for (unit, idr) in units {
            if idr {
                for set in sets { stream.append(Data([0, 0, 0, 1])); stream.append(set) }
            }
            stream.append(unit)
        }
        return stream
    }

    enum EncodeError: Error {
        case create(OSStatus), property(String), prepare, pixel, frame(OSStatus), short(Int, Int)
    }

    private final class UnitBox: @unchecked Sendable {
        private let lock = NSLock()
        private var units: [(Data, Bool)] = []
        private var sets: [Data] = []
        func add(_ data: Data, idr: Bool, sets newSets: [Data]) {
            lock.lock(); defer { lock.unlock() }
            if sets.isEmpty { sets = newSets }
            units.append((data, idr))
        }
        var result: ([(Data, Bool)], [Data]) {
            lock.lock(); defer { lock.unlock() }; return (units, sets)
        }
    }

    private static func containsIDR(_ data: Data) -> Bool {
        var index = 0
        let bytes = [UInt8](data)
        while index + 3 < bytes.count {
            if bytes[index] == 0, bytes[index + 1] == 0,
               (bytes[index + 2] == 1 || (bytes[index + 2] == 0 && index + 3 < bytes.count && bytes[index + 3] == 1)) {
                let nalStart = bytes[index + 2] == 1 ? index + 3 : index + 4
                if nalStart < bytes.count, bytes[nalStart] & 0x1F == 5 { return true }
            }
            index += 1
        }
        return false
    }

    private static func parameterSets(from format: CMVideoFormatDescription) -> [Data] {
        var out: [Data] = []
        var count = 0
        CMVideoFormatDescriptionGetH264ParameterSetAtIndex(format, parameterSetIndex: 0,
            parameterSetPointerOut: nil, parameterSetSizeOut: nil, parameterSetCountOut: &count,
            nalUnitHeaderLengthOut: nil)
        for index in 0..<count {
            var pointer: UnsafePointer<UInt8>?
            var size = 0
            guard CMVideoFormatDescriptionGetH264ParameterSetAtIndex(format, parameterSetIndex: index,
                parameterSetPointerOut: &pointer, parameterSetSizeOut: &size,
                parameterSetCountOut: nil, nalUnitHeaderLengthOut: nil) == noErr,
                let pointer else { continue }
            out.append(Data(bytes: pointer, count: size))
        }
        return out
    }

    private static func annexB(from sample: CMSampleBuffer) -> Data? {
        guard let block = CMSampleBufferGetDataBuffer(sample) else { return nil }
        let length = CMBlockBufferGetDataLength(block)
        var avcc = Data(count: length)
        let status = avcc.withUnsafeMutableBytes { raw in
            CMBlockBufferCopyDataBytes(block, atOffset: 0, dataLength: length,
                                       destination: raw.baseAddress!)
        }
        guard status == kCMBlockBufferNoErr else { return nil }
        var out = Data()
        var position = 0
        let bytes = [UInt8](avcc)
        while position + 4 <= bytes.count {
            let size = Int(bytes[position]) << 24 | Int(bytes[position + 1]) << 16
                | Int(bytes[position + 2]) << 8 | Int(bytes[position + 3])
            position += 4
            guard size > 0, position + size <= bytes.count else { break }
            out.append(Data([0, 0, 0, 1]))
            out.append(contentsOf: bytes[position..<(position + size)])
            position += size
        }
        return out
    }

    /// Runs a pipeline to completion (bounded), polling its snapshot. Headless + inline
    /// scheduler for determinism. Returns the final snapshot. Tests that need the event
    /// stream install their own collector in the pipeline's onEvent at construction.
    static func run(_ pipeline: ReceivePipeline, timeout: TimeInterval = 30) throws -> ReceiveSnapshot {
        try pipeline.start()
        let deadline = Date(timeIntervalSinceNow: timeout)
        while Date() < deadline {
            let snap = pipeline.snapshot
            if snap.exitCode != nil { return snap }
            Thread.sleep(forTimeInterval: 0.01)
        }
        pipeline.cancel()
        throw RunError.timedOut
    }

    enum RunError: Error {
        case timedOut
        /// The run did not report an exit code inside the harness bound. Carries what the
        /// snapshot said at that moment, so a failed run explains itself.
        case stuck(state: String, written: Int, delivered: Int, failure: String?)
    }

    final class EventBox: @unchecked Sendable {
        private let lock = NSLock()
        private var storage: [ReceiveEvent] = []
        func add(_ event: ReceiveEvent) { lock.lock(); storage.append(event); lock.unlock() }
        var events: [ReceiveEvent] { lock.lock(); defer { lock.unlock() }; return storage }
    }

    /// A locked Int32 holder for a value written on a callback thread and read after a wait.
    final class IntBox: @unchecked Sendable {
        private let lock = NSLock()
        private var value: Int32
        init(_ value: Int32) { self.value = value }
        func set(_ newValue: Int32) { lock.lock(); value = newValue; lock.unlock() }
        var current: Int32 { lock.lock(); defer { lock.unlock() }; return value }
    }
}