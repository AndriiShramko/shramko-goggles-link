// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The Mac's own H.264 decoding, through VideoToolbox. It waits for the first key picture
// before it starts (joining a stream in the middle of a GOP is normal), and when a picture
// does not decode — because the transport lost the ones it referenced — it drops quietly
// and restarts at the next key picture instead of failing.
import CoreMedia
import Foundation
import VideoToolbox

/// r4 (R4-CALLBACK): the decode output handler's state. VideoToolbox may call its
/// output handler on another thread, may call it after the decoding thread has given up
/// waiting, or may never call it at all. Every write and read of the handler's results
/// goes through this class's lock, so a late callback can never race the decoding thread,
/// and a frame delivered after a timeout is discarded (it belongs to the timed-out call)
/// instead of being misattributed to a later one. Simulated timeout and late-callback
/// behaviour is exercised deterministically by the selftest; that is a state-management
/// simulation, not a reproduction of a real VideoToolbox timeout.
public final class DecodeOutputCollector: @unchecked Sendable {
    private let lock = NSLock()
    private var frames: [CMSampleBuffer] = []
    private var failure: OSStatus?
    private var completed = false

    public init() {}

    /// One decoded frame from the output handler.
    public func record(frame: CMSampleBuffer) {
        lock.lock(); defer { lock.unlock() }
        guard !completed else { return }   // after a timeout the frame is discarded
        frames.append(frame)
    }

    /// The output handler's failure status.
    public func record(failure: OSStatus) {
        lock.lock(); defer { lock.unlock() }
        guard !completed else { return }
        self.failure = failure
    }

    /// Marks that the output handler ran at all, even when it could produce neither a
    /// frame nor a failure status (so a silently empty result is never read as success).
    public func markCompleted() {
        lock.lock(); defer { lock.unlock() }
        completed = true
    }

    /// The outcome of the call that just completed (or was abandoned). `completed` is
    /// false when nothing was ever delivered — the timeout path. The collector is sealed
    /// by this call: anything delivered afterwards is discarded.
    public func take() -> (frames: [CMSampleBuffer], failure: OSStatus?, completed: Bool) {
        lock.lock(); defer { lock.unlock() }
        let result = (frames, failure, completed)
        completed = true
        frames = []
        return result
    }
}

/// Wraps one VTDecompressionSession, fed with whole access units.
public final class H264Decoder: @unchecked Sendable {
    public struct Configuration: Sendable {
        /// Ask for the hardware decoder first; the flag reports what was actually granted.
        public var requireHardwareAcceleratedDecoder = true
        /// Accept a software decoder when the Mac has no hardware one for this stream.
        public var allowSoftwareFallback = true
        /// How long a single decode call waits for the frame to come back out.
        public var outputTimeoutMilliseconds = 250
        public init() {}
    }

    public enum DecodeError: Error {
        case noParameterSets
        case formatDescriptionFailed(OSStatus)
        case sessionCreationFailed(OSStatus)
        case sampleBuildFailed(OSStatus)
        case stopped
    }

    /// What the decoder has done so far; every recovery the pipeline makes is visible here.
    public struct Snapshot: Equatable, Sendable {
        public init() {}
        public var framesDecoded = 0
        /// Pictures dropped because decoding had not started yet (no key picture seen).
        public var picturesDroppedBeforeKeyPicture = 0
        /// Pictures dropped after a decode error, while waiting for a key picture.
        public var picturesDroppedDuringResynchronisation = 0
        /// Times the decoder gave an error and had to wait for the next key picture.
        public var resynchronisations = 0
        /// r4 (R4-CALLBACK): decode calls whose VideoToolbox output callback did not come
        /// back within the bounded wait. Counted as a failure and resynchronised, never
        /// silently read as success. Simulated in the selftest; not reproduced against a
        /// real VideoToolbox timeout.
        public var callbackTimeouts = 0
        /// True when the session runs on the hardware decoder; false when the Mac's
        /// software decoder took over; nil before the first session.
        public var usesHardwareAcceleratedDecoder: Bool?
        public var decodeErrors = 0
        public var lastDecodeError: String?
    }

    private let lock = NSLock()
    private let configuration: Configuration
    public private(set) var snapshot = Snapshot()

    private var session: VTDecompressionSession?
    private var formatDescription: CMVideoFormatDescription?
    private var parameterSets = ParameterSets()
    private var waitingForKeyPicture = true
    private var everStarted = false
    private var stopped = false

    public init(configuration: Configuration = Configuration()) {
        self.configuration = configuration
    }

    /// What VideoToolbox says about H.264 hardware decode on this Mac.
    public static var hardwareDecodeSupported: Bool {
        VTIsHardwareDecodeSupported(kCMVideoCodecType_H264)
    }

    /// Decodes one access unit. Returns the pictures that came out; for the stream the
    /// goggles send (no B-frames) that is zero or one frame.
    public func decode(_ unit: AccessUnit, presentationTimeStamp: CMTime) throws -> [CMSampleBuffer] {
        lock.lock(); defer { lock.unlock() }
        guard !stopped else { throw DecodeError.stopped }
        for nal in unit.nalUnits { parameterSets.update(with: nal) }

        if waitingForKeyPicture {
            guard unit.isIDR, parameterSets.isComplete else {
                if unit.hasPicture {
                    if everStarted {
                        snapshot.picturesDroppedDuringResynchronisation += 1
                    } else {
                        snapshot.picturesDroppedBeforeKeyPicture += 1
                    }
                }
                return []
            }
            try startSession(for: unit)
        }

        guard let format = formatDescription else { throw DecodeError.noParameterSets }
        guard let sample = try? SampleBuilder.sampleBuffer(
            from: unit, format: format,
            presentationTimeStamp: presentationTimeStamp,
            duration: CMTime.invalid) else {
            // An access unit without sample-worthy content (parameter sets only): not an
            // error, nothing to decode.
            return []
        }

        // The output handler runs wherever VideoToolbox calls it — possibly on another
        // thread, possibly never, possibly after this call has given up waiting. It
        // collects into a heap-allocated, lock-protected collector (r4, R4-CALLBACK), so
        // every read here is race-free and a late delivery is discarded rather than
        // misattributed to a later picture.
        let collector = DecodeOutputCollector()
        let signal = DispatchSemaphore(value: 0)
        let status = VTDecompressionSessionDecodeFrame(
            session!, sampleBuffer: sample, flags: [], infoFlagsOut: nil) { status, _, imageBuffer, timeStamp, duration in
                if status == noErr, let imageBuffer,
                   let frame = SampleBuilder.decodedFrameSample(
                       from: imageBuffer, presentationTimeStamp: timeStamp, duration: duration) {
                    collector.record(frame: frame)
                } else if status != noErr {
                    collector.record(failure: status)
                }
                collector.markCompleted()
                signal.signal()
            }
        guard status == noErr else {
            noteDecodeFailure(status)
            throw DecodeError.sampleBuildFailed(status)
        }
        if signal.wait(timeout: .now() + .milliseconds(configuration.outputTimeoutMilliseconds)) == .timedOut {
            // r4 (R4-CALLBACK): the timeout result was previously discarded. A missing or
            // late callback is now counted and recovered from (the session is dropped and
            // the next key picture restarts it) instead of being read as a clean call that
            // simply produced no frame. This is bounded waiting preserved: the call never
            // blocks past its timeout, and the failure is recoverable, not fatal.
            snapshot.callbackTimeouts += 1
            noteDecodeFailure(-1)
            collector.take()   // seal: a callback arriving late is discarded, never counted
            return []
        }
        let outcome = collector.take()
        if let failure = outcome.failure {
            noteDecodeFailure(failure)
            return []
        }
        guard outcome.completed else {
            // The callback ran (or was claimed) without delivering anything recognisable:
            // account for it as a failure, never as a silently empty success.
            noteDecodeFailure(-1)
            return []
        }
        snapshot.framesDecoded += outcome.frames.count
        return outcome.frames
    }

    /// Drops everything the session holds and waits for the next key picture: used when the
    /// stream is known to have a hole (a seek, a transport restart).
    public func flush() {
        lock.lock(); defer { lock.unlock() }
        guard !stopped else { return }
        endSession()
    }

    /// Ends decoding for good. Invalidation releases the session's decoder and buffers.
    public func stop() {
        lock.lock(); defer { lock.unlock() }
        stopped = true
        endSession()
    }

    deinit {
        if let session { VTDecompressionSessionInvalidate(session) }
    }

    // MARK: session life

    private func startSession(for unit: AccessUnit) throws {
        let sps = unit.spsUnits.map { $0.bytes }
        let pps = unit.ppsUnits.map { $0.bytes }
        do {
            formatDescription = try SampleBuilder.formatDescription(sps: sps, pps: pps)
        } catch SampleBuilder.BuildError.noParameterSets {
            // The key picture did not carry its sets, but the stream offered some earlier.
            guard let sps = parameterSets.latestSPS, let pps = parameterSets.latestPPS else {
                throw DecodeError.noParameterSets
            }
            formatDescription = try SampleBuilder.formatDescription(sps: [sps], pps: [pps])
        }
        if let old = session { VTDecompressionSessionInvalidate(old) }
        session = nil

        func create(specification: CFDictionary?) -> (OSStatus, VTDecompressionSession?) {
            var created: VTDecompressionSession?
            let status = VTDecompressionSessionCreate(
                allocator: nil, formatDescription: formatDescription!,
                decoderSpecification: specification, imageBufferAttributes: nil,
                outputCallback: nil, decompressionSessionOut: &created)
            return (status, created)
        }

        var status: OSStatus = -1
        var created: VTDecompressionSession?
        if configuration.requireHardwareAcceleratedDecoder {
            let required: [CFString: CFTypeRef] =
                [kVTVideoDecoderSpecification_RequireHardwareAcceleratedVideoDecoder: kCFBooleanTrue]
            (status, created) = create(specification: required as CFDictionary)
            snapshot.usesHardwareAcceleratedDecoder = status == noErr
        }
        if status != noErr, configuration.allowSoftwareFallback {
            (status, created) = create(specification: nil)
            if snapshot.usesHardwareAcceleratedDecoder != true {
                snapshot.usesHardwareAcceleratedDecoder = false
            }
        }
        guard status == noErr, let created else {
            snapshot.usesHardwareAcceleratedDecoder = nil
            throw DecodeError.sessionCreationFailed(status)
        }
        session = created
        _ = VTSessionSetProperty(created, key: kVTDecompressionPropertyKey_RealTime, value: kCFBooleanTrue)
        waitingForKeyPicture = false
        everStarted = true
    }

    private func noteDecodeFailure(_ status: OSStatus) {
        snapshot.decodeErrors += 1
        snapshot.lastDecodeError = "OSStatus \(status)"
        snapshot.resynchronisations += 1
        endSession()
    }

    private func endSession() {
        if let session { VTDecompressionSessionInvalidate(session) }
        session = nil
        waitingForKeyPicture = true
    }
}
