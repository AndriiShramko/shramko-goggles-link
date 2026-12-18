// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// MAC264-C test support: one real VideoToolbox stream (Apple's own encoder, so the
// decode path is exercised with genuine pictures), scripted fake decode sessions for the
// deterministic timeout/late-callback/refusal cases, a manual display scheduler and a
// recording display sink. No network, no media binaries, no fixtures required.
//
// Everything a fake session drives is labelled simulated where it is used: the fake
// reproduces state transitions, never a real VideoToolbox timeout or hardware failure.
import CoreMedia
import Foundation
import VideoToolbox
import XCTest
import GogglesLinkPlayback
@testable import GogglesLinkPlayer

// MARK: real stream

enum RealStream {
    /// A real H.264 stream from Apple's encoder: 160x90 by default, 30 fps, one reference
    /// picture, no B-frames, a key picture every `keyframeInterval` pictures — the shape the
    /// goggles send, small enough to run the suite fast. Parameter sets are written in
    /// front of every key picture; no access unit delimiters are emitted. `width`/`height`
    /// let a test build a second stream of different dimensions (a parameter-set change).
    static func encode(frames: Int = 90, keyframeInterval: Int = 30,
                       width: Int = 160, height: Int = 90) throws -> Data {
        var session: VTCompressionSession?
        let created = VTCompressionSessionCreate(
            allocator: nil, width: Int32(width), height: Int32(height), codecType: kCMVideoCodecType_H264,
            encoderSpecification: nil, imageBufferAttributes: nil,
            compressedDataAllocator: nil, outputCallback: nil, refcon: nil,
            compressionSessionOut: &session)
        guard created == noErr, let session else { throw StreamError.encoder(created) }
        defer { VTCompressionSessionInvalidate(session) }
        let required: [(CFString, CFTypeRef)] = [
            (kVTCompressionPropertyKey_ProfileLevel, kVTProfileLevel_H264_Baseline_AutoLevel),
            (kVTCompressionPropertyKey_AllowFrameReordering, kCFBooleanFalse),
            (kVTCompressionPropertyKey_MaxKeyFrameInterval, keyframeInterval as CFNumber),
            (kVTCompressionPropertyKey_ExpectedFrameRate, 30 as CFNumber),
        ]
        for (key, value) in required {
            guard VTSessionSetProperty(session, key: key, value: value) == noErr else {
                throw StreamError.encoderProperty(key as String)
            }
        }
        guard VTCompressionSessionPrepareToEncodeFrames(session) == noErr else {
            throw StreamError.encoderPrepare
        }
        let collected = EncodedUnits()
        for index in 0..<frames {
            var pixel: CVPixelBuffer?
            CVPixelBufferCreate(nil, width, height, kCVPixelFormatType_420YpCbCr8Planar, nil, &pixel)
            guard let pixel else { throw StreamError.pixelBuffer }
            CVPixelBufferLockBaseAddress(pixel, [])
            if let base = CVPixelBufferGetBaseAddressOfPlane(pixel, 0) {
                let stride = CVPixelBufferGetBytesPerRowOfPlane(pixel, 0)
                for row in 0..<height {
                    memset(base.advanced(by: row * stride), Int32((index * 7 + row) & 0xFF), width)
                }
            }
            CVPixelBufferUnlockBaseAddress(pixel, [])
            let signalled = DispatchSemaphore(value: 0)
            let status = VTCompressionSessionEncodeFrame(
                session, imageBuffer: pixel,
                presentationTimeStamp: CMTime(value: CMTimeValue(index), timescale: 30),
                duration: CMTime(value: 1, timescale: 30), frameProperties: nil,
                infoFlagsOut: nil) { status, _, sample in
                defer { signalled.signal() }
                guard status == noErr, let sample, let format = sample.formatDescription,
                      let data = annexB(from: sample) else { return }
                collected.add(data, idr: containsIDR(data), sets: { sets(from: format) })
            }
            guard status == noErr else { throw StreamError.encoderFrame(status) }
            _ = signalled.wait(timeout: .now() + .milliseconds(500))
        }
        let (units, parameterSets) = collected.result
        guard units.count == frames else { throw StreamError.shortStream(units.count, frames) }
        var stream = Data()
        for (unit, idr) in units {
            if idr {
                for set in parameterSets {
                    stream.append(Data([0, 0, 0, 1]))
                    stream.append(set)
                }
            }
            stream.append(unit)
        }
        return stream
    }

    /// The encoder's callback results, behind a lock: the callback runs on another thread.
    private final class EncodedUnits: @unchecked Sendable {
        private let lock = NSLock()
        private var units: [(data: Data, idr: Bool)] = []
        private var parameterSets: [Data] = []
        func add(_ data: Data, idr: Bool, sets: () -> [Data]) {
            lock.lock(); defer { lock.unlock() }
            if parameterSets.isEmpty { parameterSets = sets() }
            units.append((data, idr))
        }
        var result: ([(data: Data, idr: Bool)], [Data]) {
            lock.lock(); defer { lock.unlock() }
            return (units, parameterSets)
        }
    }

    enum StreamError: Error {
        case encoder(OSStatus), encoderProperty(String), encoderPrepare
        case pixelBuffer, encoderFrame(OSStatus), shortStream(Int, Int)
    }

    private static func sets(from format: CMVideoFormatDescription) -> [Data] {
        var count = 0
        var headerLength: Int32 = 0
        guard CMVideoFormatDescriptionGetH264ParameterSetAtIndex(
            format, parameterSetIndex: 0, parameterSetPointerOut: nil,
            parameterSetSizeOut: nil, parameterSetCountOut: &count,
            nalUnitHeaderLengthOut: &headerLength) == noErr else { return [] }
        var out: [Data] = []
        for index in 0..<count {
            var pointer: UnsafePointer<UInt8>?
            var size = 0
            guard CMVideoFormatDescriptionGetH264ParameterSetAtIndex(
                format, parameterSetIndex: index, parameterSetPointerOut: &pointer,
                parameterSetSizeOut: &size, parameterSetCountOut: nil,
                nalUnitHeaderLengthOut: nil) == noErr, let pointer else { continue }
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
        while position + 4 <= avcc.count {
            let size = (Int(avcc[position]) << 24) | (Int(avcc[position + 1]) << 16)
                     | (Int(avcc[position + 2]) << 8) | Int(avcc[position + 3])
            guard size > 0, position + 4 + size <= avcc.count else { break }
            out.append(Data([0, 0, 0, 1]))
            out.append(avcc[(position + 4)..<(position + 4 + size)])
            position += 4 + size
        }
        return out
    }

    private static func containsIDR(_ unit: Data) -> Bool {
        let bytes = [UInt8](unit)
        var position = 0
        while position + 4 < bytes.count {
            if bytes[position] == 0, bytes[position + 1] == 0,
               bytes[position + 2] == 0, bytes[position + 3] == 1 {
                if (bytes[position + 4] & 0x1F) == 5 { return true }
                position += 4
            } else {
                position += 1
            }
        }
        return false
    }
}

/// The A session's view of a stream: every supported compressed sample, in stream order.
func receiveSamples(from stream: Data, rate: VideoRate = try! VideoRate.parse("30").get())
    throws -> (samples: [ReceiveSample], outcomes: ReceiveOutcomes) {
    let session = ReceiveSession(rate: rate)
    var samples = try session.feed(stream)
    samples += try session.finish()
    return (samples, session.outcomes)
}

/// Rebuilds a stream from A's own access units, dropping every IDR picture (the optional
/// parameter sets are kept once): the "no later key picture" control.
func streamWithoutIDRs(_ stream: Data) -> Data {
    let parser = AnnexBParser()
    let units = parser.feed(stream) + parser.flush()
    var out = Data()
    var wroteSets = false
    for unit in units {
        if !wroteSets, unit.nalUnits.contains(where: { $0.isSPS || $0.isPPS }) {
            for nal in unit.nalUnits where nal.isSPS || nal.isPPS {
                out.append(Data([0, 0, 0, 1]))
                out.append(nal.bytes)
            }
            wroteSets = true
        }
        guard !unit.isIDR else { continue }
        for nal in unit.nalUnits where nal.isPictureSlice {
            out.append(Data([0, 0, 0, 1]))
            out.append(nal.bytes)
        }
    }
    return out
}

/// Removes one picture from a real stream so A observes a frame_num discontinuity and
/// withholds the dependent pictures until the next IDR (a loss and recovery in one feed).
func streamDroppingPicture(at pictureIndex: Int, from stream: Data) -> Data {
    let parser = AnnexBParser()
    let units = parser.feed(stream) + parser.flush()
    var out = Data()
    var seen = -1
    for unit in units {
        if unit.hasPicture {
            seen += 1
            if seen == pictureIndex { continue }
        }
        for nal in unit.nalUnits {
            out.append(Data([0, 0, 0, 1]))
            out.append(nal.bytes)
        }
    }
    return out
}

// MARK: one real test frame

enum TestFrame {
    /// One real image-buffer sample: what a VideoToolbox output handler delivers.
    static func make(_ width: Int = 16, _ height: Int = 16) -> CMSampleBuffer? {
        var pixel: CVPixelBuffer?
        CVPixelBufferCreate(nil, width, height, kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange,
                            nil, &pixel)
        guard let pixel else { return nil }
        var format: CMVideoFormatDescription?
        CMVideoFormatDescriptionCreateForImageBuffer(allocator: nil, imageBuffer: pixel,
                                                    formatDescriptionOut: &format)
        guard let format else { return nil }
        var timing = CMSampleTimingInfo(duration: CMTime(value: 1, timescale: 30),
                                        presentationTimeStamp: .zero,
                                        decodeTimeStamp: .invalid)
        var sample: CMSampleBuffer?
        CMSampleBufferCreateReadyWithImageBuffer(allocator: nil, imageBuffer: pixel,
                                                 formatDescription: format,
                                                 sampleTiming: &timing,
                                                 sampleBufferOut: &sample)
        return sample
    }
}

// MARK: fake decode session (simulated timeouts, late callbacks and refusals)

final class FakeSessionDriver: DecodeSessionDriver, @unchecked Sendable {
    typealias Handler = @Sendable (OSStatus, VTDecodeInfoFlags, CVImageBuffer?, CMTime, CMTime) -> Void

    private let lock = NSLock()
    private var handlers: [Handler] = []
    private var currentPolicy: ((Int, Handler) -> OSStatus)?
    private var submitCount = 0
    private var invalidationCount = 0
    /// Read under the same lock `submit` writes under: the polling loops in
    /// DecoderRecoveryTests read these while another thread decodes (F2).
    var submits: Int { lock.lock(); defer { lock.unlock() }; return submitCount }
    var invalidations: Int { lock.lock(); defer { lock.unlock() }; return invalidationCount }
    var usesHardwareAcceleratedDecoder: Bool? = true
    var accelerationPropertyStatus: OSStatus = noErr
    var realTimePropertyStatus: OSStatus = noErr

    /// What the (simulated) session does with each submit. The index is the zero-based
    /// submit number on this driver, so a test can refuse exactly one picture.
    var policy: ((Int, Handler) -> OSStatus)? {
        get { lock.lock(); defer { lock.unlock() }; return currentPolicy }
        set { lock.lock(); currentPolicy = newValue; lock.unlock() }
    }

    /// Deliver one real frame, then complete: the healthy path.
    static func deliver(_ handler: Handler) {
        if let frame = TestFrame.make(), let image = CMSampleBufferGetImageBuffer(frame) {
            handler(noErr, [], image, .zero, .invalid)
        }
    }

    /// The output handler of the call with this index, so a test can deliver it late.
    func handler(at index: Int) -> Handler? {
        lock.lock(); defer { lock.unlock() }
        return index < handlers.count ? handlers[index] : nil
    }

    func submit(_ sample: CMSampleBuffer, outputHandler: @escaping Handler) -> OSStatus {
        lock.lock()
        let index = submitCount
        submitCount += 1
        handlers.append(outputHandler)
        let policy = currentPolicy
        lock.unlock()
        guard let policy else { return noErr }   // no policy: a call that never answers
        return policy(index, outputHandler)
    }

    func invalidate() {
        lock.lock(); invalidationCount += 1; lock.unlock()
    }
}

final class FakeSessionFactory: DecodeSessionFactory, @unchecked Sendable {
    let driver: FakeSessionDriver
    var acceleration: HardwareAcceleration
    var failure: Error?

    init(driver: FakeSessionDriver = FakeSessionDriver(),
         acceleration: HardwareAcceleration = .hardware, failure: Error? = nil) {
        self.driver = driver
        self.acceleration = acceleration
        self.failure = failure
    }

    func makeSession(format: CMVideoFormatDescription,
                     configuration: H264SampleDecoder.Configuration) throws -> DecodeSessionSetup {
        if let failure { throw failure }
        return DecodeSessionSetup(driver: driver, acceleration: acceleration)
    }
}

enum FakeFailure: Error, Equatable {
    case hardwareRequiredButRefused
    case unknown
}

// MARK: display doubles

/// A display sink that records what it was given and can be made to stall or fail.
final class TestDisplaySink: DisplaySink, @unchecked Sendable {
    private let lock = NSLock()
    private var ready = true
    private var state = DisplayStatus.unknown
    private var failure: String?
    private var enqueuedCount = 0
    private var flushCount = 0
    /// Read under the lock the writes use: assertions read these while the display
    /// scheduler may still be running (the same access pattern as F2).
    var enqueued: Int { lock.lock(); defer { lock.unlock() }; return enqueuedCount }
    var flushes: Int { lock.lock(); defer { lock.unlock() }; return flushCount }

    var isReadyForMoreMediaData: Bool {
        get { lock.lock(); defer { lock.unlock() }; return ready }
        set { lock.lock(); ready = newValue; lock.unlock() }
    }
    var status: DisplayStatus {
        get { lock.lock(); defer { lock.unlock() }; return state }
        set { lock.lock(); state = newValue; lock.unlock() }
    }
    var failureDescription: String? {
        get { lock.lock(); defer { lock.unlock() }; return failure }
        set { lock.lock(); failure = newValue; lock.unlock() }
    }

    func enqueue(_ frame: CMSampleBuffer) {
        lock.lock(); enqueuedCount += 1; lock.unlock()
    }
    func flush() {
        lock.lock(); flushCount += 1; lock.unlock()
    }
}

/// A display scheduler the test drives by hand: display work runs only on `runAll`.
final class ManualScheduler: @unchecked Sendable {
    private let lock = NSLock()
    private var blocks: [@Sendable () -> Void] = []

    func schedule(_ block: @escaping @Sendable () -> Void) {
        lock.lock(); blocks.append(block); lock.unlock()
    }
    var pending: Int {
        lock.lock(); defer { lock.unlock() }; return blocks.count
    }
    func runAll() {
        while true {
            lock.lock()
            let next = blocks.isEmpty ? nil : blocks.removeFirst()
            lock.unlock()
            guard let next else { return }
            next()
        }
    }
}
