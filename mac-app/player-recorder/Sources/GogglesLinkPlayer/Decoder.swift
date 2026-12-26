// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The decode half of the receive direction. The receive session hands over validated
// compressed samples; this decoder submits them to VideoToolbox one at a time, with a
// bounded wait per call. An invalid session, a broken reference or a missed callback marks
// the decoder degraded, drops the session and waits for a validated IDR (the sample's `isSync`).
// Health is a state, never an error count, and a callback belonging to an older call or
// an older session is discarded instead of being attributed to the current picture.
//
// Adapted from an earlier candidate (PR #327, reference only): the lock-protected collector,
// the bounded wait and the key-picture resynchronisation; the state is generation-tagged.
import CoreMedia
import Foundation
import GogglesLinkPlayback
import VideoToolbox

/// What VideoToolbox granted, not what was asked for.
public enum HardwareAcceleration: Equatable, Sendable {
    case hardware
    /// Needed and explicitly allowed by the caller.
    case softwareFallback
    /// Asked for and refused with no fallback allowed: an explicit skip.
    case requiredButRefused
}

/// One decode call's callback state. `beginCall` opens it; anything delivered for another
/// generation or after it closed is counted as discarded, never converted.
final class DecodeOutputCollector: @unchecked Sendable {
    struct CallOutcome {
        let frames: [CMSampleBuffer]
        let failure: OSStatus?
        let conversionFailures: Int
        let completed: Bool
        let abandoned: Bool
    }

    private let lock = NSLock()
    private var frames: [CMSampleBuffer] = []
    private var failure: OSStatus?
    private var conversionFailures = 0
    private var completed = false
    private var open = false
    private var openGeneration: UInt64 = 0
    private var stale = 0
    private var abandoned = 0

    init() {}

    var discardedStaleCallbacks: Int { lock.lock(); defer { lock.unlock() }; return stale }
    var abandonedCalls: Int { lock.lock(); defer { lock.unlock() }; return abandoned }

    func beginCall(generation: UInt64) {
        lock.lock(); defer { lock.unlock() }
        if open { abandoned += 1 }
        frames = []; failure = nil; conversionFailures = 0; completed = false
        open = true; openGeneration = generation
    }

    func record(frame: CMSampleBuffer, generation: UInt64) {
        lock.lock(); defer { lock.unlock() }
        guard open, generation == openGeneration, !completed else { stale += 1; return }
        frames.append(frame)
    }

    func record(failure: OSStatus, generation: UInt64) {
        lock.lock(); defer { lock.unlock() }
        guard open, generation == openGeneration, !completed else { stale += 1; return }
        self.failure = failure
    }

    /// An image buffer the callback delivered but that could not become a sample.
    func record(conversionFailure: Int, generation: UInt64) {
        lock.lock(); defer { lock.unlock() }
        guard open, generation == openGeneration, !completed else { stale += 1; return }
        conversionFailures += 1
    }

    func markCompleted(generation: UInt64) {
        lock.lock(); defer { lock.unlock() }
        guard open, generation == openGeneration else { stale += 1; return }
        completed = true
    }

    func finish(generation: UInt64) -> CallOutcome {
        lock.lock(); defer { lock.unlock() }
        guard open, generation == openGeneration else {
            // A finish for an abandoned call must not close a newer call that is still open.
            return CallOutcome(frames: [], failure: nil, conversionFailures: 0,
                               completed: false, abandoned: true)
        }
        open = false
        return CallOutcome(frames: frames, failure: failure,
                           conversionFailures: conversionFailures, completed: completed,
                           abandoned: false)
    }
}

/// One decoder session as the decoder uses it. The real one wraps VTDecompressionSession;
/// tests use a scripted double. Internal on purpose: the seam exists for deterministic
/// tests, not as a public extension point.
protocol DecodeSessionDriver: AnyObject {
    var usesHardwareAcceleratedDecoder: Bool? { get }
    var accelerationPropertyStatus: OSStatus { get }
    var realTimePropertyStatus: OSStatus { get }
    func submit(_ sample: CMSampleBuffer,
                outputHandler: @escaping @Sendable (OSStatus, VTDecodeInfoFlags, CVImageBuffer?, CMTime, CMTime) -> Void) -> OSStatus
    func invalidate()
}

struct DecodeSessionSetup {
    let driver: any DecodeSessionDriver
    let acceleration: HardwareAcceleration
}

protocol DecodeSessionFactory: AnyObject {
    func makeSession(format: CMVideoFormatDescription,
                     configuration: H264SampleDecoder.Configuration) throws -> DecodeSessionSetup
}

/// Decodes validated samples one at a time with a bounded wait per call.
///
/// Threading: `decode` and `flush` belong to the one thread that feeds the decoder and are
/// serialized against each other. `snapshot` and `stop` may be called from any thread and
/// never wait for a decode: the state lock is not held while VideoToolbox is submitted to
/// or awaited, and `stop` wakes a call in flight, which then tears the session down itself.
public final class H264SampleDecoder: @unchecked Sendable {
    public struct Configuration: Sendable {
        /// No invented fallback: software only when the caller says so.
        public var allowSoftwareFallback: Bool
        public var outputTimeoutMilliseconds: Int
        public init(allowSoftwareFallback: Bool = false, outputTimeoutMilliseconds: Int = 250) {
            self.allowSoftwareFallback = allowSoftwareFallback
            self.outputTimeoutMilliseconds = outputTimeoutMilliseconds
        }
    }

    public enum State: Equatable, Sendable {
        case idle
        /// No validated IDR yet, or the session was dropped: dependent pictures wait.
        case awaitingValidatedIDR(reason: String)
        case active
        /// Hardware required, software not allowed, session refused: explicit skip.
        case unavailable(reason: String)
        case stopped
    }

    public enum Disposition: Equatable, Sendable {
        case awaitingSync      // not submitted: no validated IDR
        case decoded
        case noOutput          // the callback completed with no picture; not a failure
        case failed            // refused or callback failure: the session is degraded
        case unavailable
        case stopped
    }

    public struct DecodeResult {
        public let frames: [CMSampleBuffer]
        public let disposition: Disposition
    }

    /// Accepted, callback, nil, converted and stale are separate, and `state` is the
    /// health signal: `degradations` is a diagnostic, not a verdict.
    public struct Snapshot: Equatable, Sendable {
        public var state = State.idle
        public var generation: UInt64 = 0
        public var submits = 0
        public var callbacks = 0
        public var nilCallbacks = 0
        public var framesDelivered = 0
        public var conversionFailures = 0
        public var refusedSubmits = 0
        public var callbackFailures = 0
        public var missedCallbacks = 0
        public var discardedStaleCallbacks = 0
        public var picturesDroppedAwaitingIDR = 0
        public var degradations = 0
        public var recoveries = 0
        public var degradedReason: String?
        public var lastFailure: String?
        /// The path that produced the session (hardware required, or the allowed fallback).
        public var acceleration: HardwareAcceleration?
        /// What the session itself reported for UsingHardwareAcceleratedVideoDecoder: nil when
        /// the property could not be read. Reported beside `acceleration`, never merged into it.
        public var hardwareDecoderReported: Bool?
        public var accelerationPropertyStatus: OSStatus?
        public var realTimePropertyStatus: OSStatus?
    }

    public enum DecodeError: Error, Equatable {
        case hardwareUnavailable(status: OSStatus)
        case sessionCreationFailed(status: OSStatus)
    }

    /// Serializes `decode` and `flush`. Never taken by `snapshot` or `stop`.
    private let gate = NSLock()
    /// Guards `state`, `driver` and `inFlight`. Never held across a VideoToolbox call or wait.
    private let lock = NSLock()
    private let configuration: Configuration
    private let factory: any DecodeSessionFactory
    private let collector = DecodeOutputCollector()
    private var state = Snapshot()
    private var driver: (any DecodeSessionDriver)?
    private var inFlight: CompletionSignal?

    public convenience init(configuration: Configuration = Configuration()) {
        self.init(configuration: configuration, factory: VideoToolboxSessionFactory())
    }

    init(configuration: Configuration, factory: any DecodeSessionFactory) {
        self.configuration = configuration
        self.factory = factory
    }

    public var snapshot: Snapshot {
        lock.lock()
        var copy = state
        lock.unlock()
        // Late callbacks from an abandoned or stopped call update the collector only;
        // report them without nesting the collector lock under the state lock.
        let stale = collector.discardedStaleCallbacks
        if stale > copy.discardedStaleCallbacks { copy.discardedStaleCallbacks = stale }
        return copy
    }

    /// Decodes one validated sample. Recoverable conditions are dispositions, never throws.
    public func decode(_ sample: ReceiveSample) -> DecodeResult {
        gate.lock(); defer { gate.unlock() }
        lock.lock()
        switch state.state {
        case .stopped: lock.unlock(); return DecodeResult(frames: [], disposition: .stopped)
        case .unavailable: lock.unlock(); return DecodeResult(frames: [], disposition: .unavailable)
        case .idle, .awaitingValidatedIDR, .active: break
        }
        if driver == nil {
            guard sample.isSync else {
                state.picturesDroppedAwaitingIDR += 1
                if case .idle = state.state {
                    state.state = .awaitingValidatedIDR(reason: "joining the stream")
                }
                lock.unlock()
                return DecodeResult(frames: [], disposition: .awaitingSync)
            }
            guard let format = CMSampleBufferGetFormatDescription(sample.sample) else {
                state.state = .unavailable(reason: "the validated IDR carries no format description")
                state.lastFailure = "no format description"
                lock.unlock()
                return DecodeResult(frames: [], disposition: .unavailable)
            }
            // Session creation can take a while: not under the state lock.
            lock.unlock()
            let made = Result { try factory.makeSession(format: format, configuration: configuration) }
            lock.lock()
            if case .stopped = state.state {
                lock.unlock()
                if case .success(let setup) = made { setup.driver.invalidate() }
                return DecodeResult(frames: [], disposition: .stopped)
            }
            switch made {
            case .failure(let error):
                let reason = "decode session unavailable: \(error)"
                state.state = .unavailable(reason: reason)
                state.lastFailure = reason
                state.acceleration = nil
                lock.unlock()
                return DecodeResult(frames: [], disposition: .unavailable)
            case .success(let setup):
                install(setup)
            }
        }
        guard let driver else {
            lock.unlock()
            return DecodeResult(frames: [], disposition: .awaitingSync)
        }

        let generation = state.generation
        let signal = CompletionSignal()
        inFlight = signal
        collector.beginCall(generation: generation)
        state.submits += 1
        lock.unlock()

        let collector = self.collector
        let status = driver.submit(sample.sample) { status, _, image, timeStamp, duration in
            if status == noErr, let image {
                if let frame = Self.decodedFrame(from: image, presentationTimeStamp: timeStamp,
                                                 duration: duration) {
                    collector.record(frame: frame, generation: generation)
                } else {
                    collector.record(conversionFailure: 1, generation: generation)
                }
            } else if status != noErr {
                collector.record(failure: status, generation: generation)
            }
            collector.markCompleted(generation: generation)
            signal.semaphore.signal()
        }
        let timedOut = status == noErr
            && signal.semaphore.wait(timeout: .now() + .milliseconds(configuration.outputTimeoutMilliseconds))
                == .timedOut

        lock.lock(); defer { lock.unlock() }
        inFlight = nil
        if case .stopped = state.state {
            // `stop` ran during the call: this thread owns the teardown.
            _ = collector.finish(generation: generation)
            endSession()
            return DecodeResult(frames: [], disposition: .stopped)
        }
        if status != noErr {
            state.refusedSubmits += 1
            return finishCall(generation: generation, degradeReason:
                "the decoder refused the sample (OSStatus \(status))")
        }
        if timedOut {
            state.missedCallbacks += 1
            return finishCall(generation: generation, degradeReason:
                "the decode output callback did not return within \(configuration.outputTimeoutMilliseconds) ms")
        }
        let outcome = collector.finish(generation: generation)
        state.discardedStaleCallbacks = collector.discardedStaleCallbacks
        if outcome.completed { state.callbacks += 1 }
        if let failure = outcome.failure {
            state.callbackFailures += 1
            return degradeAndReturn("the decode output callback reported OSStatus \(failure)")
        }
        if outcome.conversionFailures > 0 {
            state.conversionFailures += outcome.conversionFailures
            return degradeAndReturn("a decoded image buffer could not become a sample")
        }
        guard outcome.completed else {
            state.missedCallbacks += 1
            return degradeAndReturn("the decode call ended without a completed output callback")
        }
        guard !outcome.frames.isEmpty else {
            // A completed callback with no picture is neither success nor failure: the
            // terminal zero-output gate belongs to the caller.
            state.nilCallbacks += 1
            return DecodeResult(frames: [], disposition: .noOutput)
        }
        state.framesDelivered += outcome.frames.count
        return DecodeResult(frames: outcome.frames, disposition: .decoded)
    }

    /// A known loss: drop the session and wait for a validated IDR. Not a decoder fault.
    public func flush(reason: String) {
        gate.lock(); defer { gate.unlock() }
        lock.lock(); defer { lock.unlock() }
        switch state.state {
        case .stopped, .unavailable: return
        case .idle, .awaitingValidatedIDR, .active: break
        }
        endSession()
        state.state = .awaitingValidatedIDR(reason: reason)
    }

    /// Callable from any thread; returns without waiting for a decode in flight.
    public func stop() {
        lock.lock(); defer { lock.unlock() }
        guard state.state != .stopped else { return }
        state.state = .stopped
        if let inFlight {
            // The decoding thread wakes, sees `.stopped` and invalidates the session itself:
            // the session is never invalidated under a thread that is submitting to it, and
            // the thread that owns the teardown also owns the single generation advance.
            inFlight.semaphore.signal()
        } else {
            endSession()
        }
    }

    // MARK: session life (state lock held)

    private func install(_ setup: DecodeSessionSetup) {
        driver = setup.driver
        state.acceleration = setup.acceleration
        state.hardwareDecoderReported = setup.driver.usesHardwareAcceleratedDecoder
        state.accelerationPropertyStatus = setup.driver.accelerationPropertyStatus
        state.realTimePropertyStatus = setup.driver.realTimePropertyStatus
        state.generation &+= 1
        state.state = .active
        if state.degradedReason != nil {
            state.recoveries += 1
            state.degradedReason = nil
        }
    }

    private func finishCall(generation: UInt64, degradeReason: String) -> DecodeResult {
        _ = collector.finish(generation: generation)
        state.discardedStaleCallbacks = collector.discardedStaleCallbacks
        return degradeAndReturn(degradeReason)
    }

    private func degradeAndReturn(_ reason: String) -> DecodeResult {
        state.degradations += 1
        state.degradedReason = reason
        state.lastFailure = reason
        endSession()
        state.state = .awaitingValidatedIDR(reason: reason)
        return DecodeResult(frames: [], disposition: .failed)
    }

    /// The generation moves on with every session end, so an in-flight callback from the
    /// old session can never be attributed to the new one.
    private func endSession() {
        state.generation &+= 1
        driver?.invalidate()
        driver = nil
    }

    static func decodedFrame(from imageBuffer: CVImageBuffer,
                             presentationTimeStamp: CMTime,
                             duration: CMTime) -> CMSampleBuffer? {
        var format: CMVideoFormatDescription?
        guard CMVideoFormatDescriptionCreateForImageBuffer(
            allocator: nil, imageBuffer: imageBuffer, formatDescriptionOut: &format) == noErr,
            let format else { return nil }
        var timing = CMSampleTimingInfo(duration: duration,
                                        presentationTimeStamp: presentationTimeStamp,
                                        decodeTimeStamp: CMTime.invalid)
        var sample: CMSampleBuffer?
        guard CMSampleBufferCreateReadyWithImageBuffer(
            allocator: nil, imageBuffer: imageBuffer, formatDescription: format,
            sampleTiming: &timing, sampleBufferOut: &sample) == noErr else { return nil }
        return sample
    }
}

/// A completion signal the output handler may signal from any thread.
private final class CompletionSignal: @unchecked Sendable {
    let semaphore = DispatchSemaphore(value: 0)
}

/// The real session: hardware first, software only when explicitly allowed, and the
/// granted acceleration read back from the session property.
final class VideoToolboxSessionFactory: DecodeSessionFactory {
    init() {}

    func makeSession(format: CMVideoFormatDescription,
                            configuration: H264SampleDecoder.Configuration) throws -> DecodeSessionSetup {
        var hardwareStatus: OSStatus = -1
        if let driver = Self.create(format: format, specification: [
            kVTVideoDecoderSpecification_RequireHardwareAcceleratedVideoDecoder: kCFBooleanTrue,
        ] as CFDictionary, status: &hardwareStatus) {
            return DecodeSessionSetup(driver: driver, acceleration: .hardware)
        }
        guard configuration.allowSoftwareFallback else {
            throw H264SampleDecoder.DecodeError.hardwareUnavailable(status: hardwareStatus)
        }
        var softwareStatus: OSStatus = -1
        guard let driver = Self.create(format: format, specification: nil,
                                       status: &softwareStatus) else {
            throw H264SampleDecoder.DecodeError.sessionCreationFailed(status: softwareStatus)
        }
        return DecodeSessionSetup(driver: driver, acceleration: .softwareFallback)
    }

    private static func create(format: CMVideoFormatDescription, specification: CFDictionary?,
                               status: inout OSStatus) -> VideoToolboxDriver? {
        var session: VTDecompressionSession?
        status = VTDecompressionSessionCreate(
            allocator: nil, formatDescription: format, decoderSpecification: specification,
            imageBufferAttributes: nil, outputCallback: nil, decompressionSessionOut: &session)
        guard status == noErr, let session else { return nil }
        return VideoToolboxDriver(session: session)
    }
}

private final class VideoToolboxDriver: DecodeSessionDriver {
    private let session: VTDecompressionSession
    let usesHardwareAcceleratedDecoder: Bool?
    let accelerationPropertyStatus: OSStatus
    let realTimePropertyStatus: OSStatus

    init(session: VTDecompressionSession) {
        self.session = session
        var value: CFTypeRef?
        accelerationPropertyStatus = withUnsafeMutablePointer(to: &value) { pointer in
            VTSessionCopyProperty(
                session, key: kVTDecompressionPropertyKey_UsingHardwareAcceleratedVideoDecoder,
                allocator: kCFAllocatorDefault, valueOut: UnsafeMutableRawPointer(pointer))
        }
        usesHardwareAcceleratedDecoder = (value as? NSNumber)?.boolValue
        realTimePropertyStatus = VTSessionSetProperty(
            session, key: kVTDecompressionPropertyKey_RealTime, value: kCFBooleanTrue)
    }

    func submit(_ sample: CMSampleBuffer,
                outputHandler: @escaping @Sendable (OSStatus, VTDecodeInfoFlags, CVImageBuffer?, CMTime, CMTime) -> Void) -> OSStatus {
        VTDecompressionSessionDecodeFrame(session, sampleBuffer: sample, flags: [],
                                          infoFlagsOut: nil, outputHandler: outputHandler)
    }

    func invalidate() { VTDecompressionSessionInvalidate(session) }
}
