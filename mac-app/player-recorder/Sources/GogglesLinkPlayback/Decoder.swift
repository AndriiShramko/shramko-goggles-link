// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The Mac's own H.264 decoding, through VideoToolbox. It waits for the first key picture
// before it starts (joining a stream in the middle of a GOP is normal), and when a picture
// does not decode — because the transport lost the ones it referenced — it drops quietly
// and restarts at the next key picture instead of failing.
import CoreMedia
import Foundation
import VideoToolbox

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

        // The output handler runs wherever VideoToolbox calls it, possibly on this same
        // thread while the lock above is held, so it collects into local storage only and
        // the semaphore hands the result back to this thread.
        var frames: [CMSampleBuffer] = []
        var frameFailure: OSStatus?
        let signal = DispatchSemaphore(value: 0)
        let status = VTDecompressionSessionDecodeFrame(
            session!, sampleBuffer: sample, flags: [], infoFlagsOut: nil) { status, _, imageBuffer, timeStamp, duration in
                if status == noErr, let imageBuffer,
                   let frame = SampleBuilder.decodedFrameSample(
                       from: imageBuffer, presentationTimeStamp: timeStamp, duration: duration) {
                    frames.append(frame)
                } else if status != noErr {
                    frameFailure = status
                }
                signal.signal()
            }
        guard status == noErr else {
            noteDecodeFailure(status)
            throw DecodeError.sampleBuildFailed(status)
        }
        _ = signal.wait(timeout: .now() + .milliseconds(configuration.outputTimeoutMilliseconds))
        if let failure = frameFailure {
            noteDecodeFailure(failure)
            return []
        }
        snapshot.framesDecoded += frames.count
        return frames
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
