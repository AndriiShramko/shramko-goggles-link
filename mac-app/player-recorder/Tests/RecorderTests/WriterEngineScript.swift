// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The writer-engine test seam for MAC264-D. `ScriptedEngine` wraps the production
// AVAssetWriter engine and scripts the conditions the acceptance list requires but a
// healthy writer never produces on its own: transient and permanent append
// rejection, a forced build failure at a chosen picture, a delayed finish and a
// start failure. Every script still drives a REAL AVAssetWriter, so the files under
// test are real movies and the structural verifier runs against real bytes.
import AVFoundation
import CoreMedia
import Foundation
import GogglesLinkPlayback
@testable import GogglesLinkRecorder

/// The injected build failure: surfaces from the engine's append step the way a
/// construction error surfaces from A's sample builder (terminal, never swallowed).
struct InjectedBuildFailure: Error, CustomStringConvertible {
    let index: Int
    var description: String { "injected build failure at append index \(index)" }
}

/// Holds the engine a recorder created, so a test can inspect the script's
/// counters after the run. Sendable because the recorder's engine factory runs on
/// the feeding thread while the test reads it later.
final class EngineBox: @unchecked Sendable {
    private let lock = NSLock()
    private var stored: ScriptedEngine?
    var engine: ScriptedEngine? {
        get { lock.lock(); defer { lock.unlock() }; return stored }
        set { lock.lock(); stored = newValue; lock.unlock() }
    }
}

final class ScriptedEngine: WriterEngine, @unchecked Sendable {
    private let lock = NSLock()
    private let inner: WriterEngine

    // MARK: scripts (fixed for one run)

    /// The first N append calls are refused without failing (transient backpressure).
    let transientRefusals: Int
    /// After this many successful appends every further append call is refused
    /// forever (permanent append rejection; the writer stays "writing").
    let refuseAfterAppendCount: Int?
    /// The append call with this 0-based index throws (the forced build failure).
    let throwAtAppendIndex: Int?
    /// Seconds the finish step sleeps before delegating (a delayed finish).
    let finishDelay: TimeInterval
    /// The writer cannot be created at all (a storage failure at session start).
    let failStart: Bool
    let beforeAppend: @Sendable (Int) -> Void

    // MARK: observed

    private var appendCallCount = 0
    private var successfulAppendCount = 0
    private var finishCallCount = 0
    private var cancelCallCount = 0

    var appendCalls: Int { lock.lock(); defer { lock.unlock() }; return appendCallCount }
    var successfulAppends: Int { lock.lock(); defer { lock.unlock() }; return successfulAppendCount }
    var finishCalls: Int { lock.lock(); defer { lock.unlock() }; return finishCallCount }
    var cancelCalls: Int { lock.lock(); defer { lock.unlock() }; return cancelCallCount }

    init(inner: WriterEngine, transientRefusals: Int = 0,
         refuseAfterAppendCount: Int? = nil, throwAtAppendIndex: Int? = nil,
         finishDelay: TimeInterval = 0, failStart: Bool = false,
         beforeAppend: @escaping @Sendable (Int) -> Void = { _ in }) {
        self.inner = inner
        self.transientRefusals = transientRefusals
        self.refuseAfterAppendCount = refuseAfterAppendCount
        self.throwAtAppendIndex = throwAtAppendIndex
        self.finishDelay = finishDelay
        self.failStart = failStart
        self.beforeAppend = beforeAppend
    }

    func start(format: CMVideoFormatDescription, atSourceTime sourceTime: CMTime,
               mediaTimeScale: CMTimeScale) throws {
        if failStart {
            throw RecorderError.writerFailed("injected storage failure: the writer cannot be created")
        }
        try inner.start(format: format, atSourceTime: sourceTime,
                        mediaTimeScale: mediaTimeScale)
    }

    func append(_ sample: CMSampleBuffer) throws -> EngineAppendResult {
        lock.lock()
        let index = appendCallCount
        appendCallCount += 1
        let successes = successfulAppendCount
        let shouldThrow = throwAtAppendIndex == index
        let transient = index < transientRefusals
        let permanent: Bool
        if let limit = refuseAfterAppendCount {
            permanent = successes >= limit
        } else {
            permanent = false
        }
        lock.unlock()
        beforeAppend(index)

        if shouldThrow {
            // The forced build failure: the sample never reaches the writer, exactly
            // like a construction error surfacing from the build step.
            throw InjectedBuildFailure(index: index)
        }
        if transient || permanent { return .refused }

        let result = try inner.append(sample)
        if case .appended = result {
            lock.lock(); successfulAppendCount += 1; lock.unlock()
        }
        return result
    }

    func finish(timeout: TimeInterval) -> EngineFinishResult {
        lock.lock(); finishCallCount += 1; lock.unlock()
        if finishDelay > 0 {
            // Deliberately not interruptible: models a writer wedged inside
            // finalisation, which the recorder's bounded finish wait must survive.
            Thread.sleep(forTimeInterval: finishDelay)
        }
        return inner.finish(timeout: timeout)
    }

    func cancel() {
        lock.lock(); cancelCallCount += 1; lock.unlock()
        inner.cancel()
    }
}
