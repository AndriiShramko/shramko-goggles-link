// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The player of issue #264. It decodes on the reader's thread (bounded by the
// decoder's callback timeout, so the UI thread never waits on a decoder) and does display
// work only on the display scheduler's thread, scheduling pictures on a separate monotonic
// host clock while the caller's explicit rate stays the stream clock. The display queue is bounded
// by count, bytes and age and sheds its oldest picture first; every decoded picture is
// accounted for exactly once; an enqueued picture is never reported as presented.
//
// Adapted from an earlier candidate (PR #327, reference only): the retimed live scheduling and
// the layer-readiness backpressure; the budget, the generation tag and the accounting are
// new here.
import AVFoundation
import CoreMedia
import Foundation
import GogglesLinkPlayback

public enum DisplayStatus: Equatable, Sendable { case unknown, rendering, failed }

/// What the player needs from a display; the real one is AVSampleBufferDisplayLayer.
public protocol DisplaySink: AnyObject {
    var status: DisplayStatus { get }
    var failureDescription: String? { get }
    var isReadyForMoreMediaData: Bool { get }
    func enqueue(_ frame: CMSampleBuffer)
    func flush()
}

/// The real display. AVFoundation isolates `AVSampleBufferDisplayLayer` to the main actor, so
/// every member asserts that it runs there (`MainActor.assumeIsolated`): the player only
/// touches its sink on its display scheduler, which is the main queue in production, and a
/// call from any other thread traps instead of racing the layer.
public final class AVSampleBufferDisplaySink: DisplaySink, @unchecked Sendable {
    public let layer: AVSampleBufferDisplayLayer

    @MainActor public init(layer: AVSampleBufferDisplayLayer = AVSampleBufferDisplayLayer()) {
        self.layer = layer
        layer.videoGravity = .resizeAspect
    }
    public var status: DisplayStatus {
        MainActor.assumeIsolated {
            switch layer.status {
            case .rendering: return .rendering
            case .failed: return .failed
            case .unknown: return .unknown
            @unknown default: return .unknown
            }
        }
    }
    public var failureDescription: String? {
        MainActor.assumeIsolated { layer.error.map { String(describing: $0) } }
    }
    public var isReadyForMoreMediaData: Bool { MainActor.assumeIsolated { layer.isReadyForMoreMediaData } }
    public func enqueue(_ frame: CMSampleBuffer) {
        nonisolated(unsafe) let frame = frame   // handed to the layer, never used again here
        MainActor.assumeIsolated { layer.enqueue(frame) }
    }
    public func flush() { MainActor.assumeIsolated { layer.flush(); layer.setNeedsDisplay() } }
}

public final class StreamPlayer: @unchecked Sendable {
    public typealias Scheduler = @Sendable (@escaping @Sendable () -> Void) -> Void
    public static let mainQueueScheduler: Scheduler = { DispatchQueue.main.async(execute: $0) }
    /// Display work inline on the caller's thread: deterministic tests only.
    public static let inlineScheduler: Scheduler = { $0() }

    public enum Phase: Equatable, Sendable {
        case idle
        case running
        /// The sync window ended without a validated IDR: its own failure.
        case failed(reason: String)
        case stopped
    }

    /// Every bound is explicit so a test can overflow one at a time.
    public struct Budget: Equatable, Sendable {
        public var maxQueuedFrames: Int
        public var maxQueuedBytes: Int
        public var maxQueuedAge: Double
        public var syncWindowPictures: Int
        public var syncWindowStreamSeconds: Double

        /// The sync window is bounded in stream seconds first: 2400 pictures is 10 s at 240 fps,
        /// the highest rate A accepts, so the picture bound only caps a pathological rate and
        /// never ends a legitimate join into a long key-picture interval early.
        public init(maxQueuedFrames: Int = 4, maxQueuedBytes: Int = 32 << 20,
                    maxQueuedAge: Double = 0.5, syncWindowPictures: Int = 2400,
                    syncWindowStreamSeconds: Double = 10) {
            self.maxQueuedFrames = maxQueuedFrames
            self.maxQueuedBytes = maxQueuedBytes
            self.maxQueuedAge = maxQueuedAge
            self.syncWindowPictures = syncWindowPictures
            self.syncWindowStreamSeconds = syncWindowStreamSeconds
        }
    }

    /// `picturesEnqueued` is not presentation: the layer confirms nothing per picture, so
    /// every enqueued picture is also counted in `presentationUnknown`.
    public struct Stats: Equatable, Sendable {
        public var phase = Phase.idle
        public var samplesIngested = 0
        public var picturesDecoded = 0
        public var picturesEnqueued = 0
        public var picturesRefused = 0
        public var picturesShed = 0
        public var picturesDiscardedStale = 0
        public var picturesDiscardedAtStop = 0
        public var presentationUnknown = 0
        public var queuedFrames = 0
        public var queuedBytes = 0
        public var maxQueuedFrames = 0
        public var maxQueuedBytes = 0
        public var maxQueuedAge: Double = 0
        /// Stream timestamp of the first picture that reached the layer.
        public var firstFramePTS: CMTime?
        public var firstFrameHostTime: Double?
        public var layerStatus = DisplayStatus.unknown
        public var layerFailure: String?
        public var syncWindowExhausted = false
        public var syncWindowReason: String?
        public var syncWaitPictures = 0
        /// Pictures the receiver has withheld since the current wait began (its own exclusion
        /// count); the sync window is measured against it as well as against decoder waits.
        public var receiverHeldPictures = 0
        public var decoder = H264SampleDecoder.Snapshot()
    }

    private struct DisplayItem {
        let frame: CMSampleBuffer
        let streamPTS: CMTime
        let duration: CMTime
        let bytes: Int
        let hostTime: Double
        let generation: UInt64
    }

    private let lock = NSLock()
    private let display: any DisplaySink
    private let decoder: H264SampleDecoder
    private let budget: Budget
    private let scheduler: Scheduler
    private var state = Stats()
    private var items: [DisplayItem] = []
    private var displayGeneration: UInt64 = 0
    private var stopped = false
    private var syncWaitStartPTS: CMTime?
    /// The receiver's `preSyncPicturesExcluded` when its current wait began; nil outside a wait.
    private var receiverHoldBaseline: Int?
    /// Last sample picture id seen here, so a loss and its IDR recovery inside one receiver
    /// batch still leave the visible hole A documents and flush the old generation.
    private var lastPictureID: Int?
    /// Display-thread only: the last scheduled host timestamp (monotonic pacing).
    private var lastScheduledPTS = CMTime.negativeInfinity

    public init(display: any DisplaySink, decoder: H264SampleDecoder = H264SampleDecoder(),
                budget: Budget = Budget(),
                scheduler: @escaping Scheduler = StreamPlayer.mainQueueScheduler) {
        self.display = display
        self.decoder = decoder
        self.budget = budget
        self.scheduler = scheduler
    }

    public var stats: Stats {
        lock.lock()
        var copy = state
        copy.queuedFrames = items.count
        lock.unlock()
        copy.decoder = decoder.snapshot   // its own lock: never nested with ours
        return copy
    }

    public func start() {
        lock.lock(); defer { lock.unlock() }
        guard state.phase == .idle else { return }
        state.phase = .running
        lastPictureID = nil
    }

    /// The run state: `.failed` once the sync window has been exhausted.
    public var phase: Phase { lock.lock(); defer { lock.unlock() }; return state.phase }

    /// One sample from the receiver, in stream order. Display backpressure never skips a
    /// decode: skipping one would break every picture that references it. Returns false when
    /// the run cannot continue (the sync window failed, the decoder is unavailable or the
    /// player stopped): the caller should stop feeding.
    @discardableResult
    public func ingest(_ sample: ReceiveSample) -> Bool {
        let picturePTS = CMSampleBufferGetPresentationTimeStamp(sample.sample)
        let duration = CMSampleBufferGetDuration(sample.sample)
        let awaiting = decoder.snapshot.state
        lock.lock()
        guard state.phase == .running else { lock.unlock(); return false }
        state.samplesIngested += 1
        let previousPictureID = lastPictureID
        lastPictureID = sample.pictureID
        let waiting = syncWaitStartPTS != nil || Self.isAwaitingSync(awaiting)
        let receiverWaiting = receiverHoldBaseline != nil
        let holdBaseline = receiverHoldBaseline
        let observedGap: Int
        if let previousPictureID {
            observedGap = max(0, sample.pictureID - previousPictureID - 1)
        } else if sample.isSync {
            // The lead-in before the origin IDR is part of the receiver's withheld pictures too.
            observedGap = max(0, sample.pictureID)
        } else {
            observedGap = 0
        }
        lock.unlock()

        if observedGap > 0, sample.isSync {
            if previousPictureID == nil {
                // A join whose lead-in and IDR arrive in one batch: count the withheld
                // lead-in against the join window before decoding the IDR.
                if receiverWaiting, holdBaseline == 0 {
                    let seconds = Double(observedGap) * max(0, CMTimeGetSeconds(duration))
                    lock.lock()
                    state.receiverHeldPictures = max(state.receiverHeldPictures, observedGap)
                    let exhausted = state.receiverHeldPictures > budget.syncWindowPictures
                        || seconds > budget.syncWindowStreamSeconds
                    if exhausted {
                        failSyncWindow("no validated IDR within the sync window "
                            + "(\(state.receiverHeldPictures) pictures withheld by the receiver, "
                            + "\(String(format: "%.1f", seconds)) s of stream)")
                    }
                    lock.unlock()
                    if exhausted { return false }
                }
            } else if !waiting, !receiverWaiting, !Self.isAwaitingSync(awaiting) {
                // A loss and its IDR recovery arrived in the same receiver batch, so the
                // look-ahead outcomes no longer say "waiting": the picture-id hole is the
                // only remaining evidence of the withheld run.
                guard beginObservedLoss(pictures: observedGap, frameDuration: duration,
                                        reason: "a withheld picture run before the validated IDR")
                else { return false }
            }
        }
        // A validated IDR ends a wait: it is never counted against the window it resolves.
        if waiting, !sample.isSync, !noteSyncWait(pictureTimeStamp: picturePTS) { return false }

        let generationBefore = decoder.snapshot.generation
        let result = decoder.decode(sample)
        let after = decoder.snapshot
        if after.generation != generationBefore { invalidateDisplayGeneration() }
        lock.lock()
        if case .active = after.state {
            state.syncWaitPictures = 0
            state.receiverHeldPictures = 0
            syncWaitStartPTS = nil
            receiverHoldBaseline = nil
        }
        let running = state.phase == .running
        lock.unlock()
        if !result.frames.isEmpty {
            deliver(result.frames, pictureTimeStamp: picturePTS, duration: duration)
        }
        if case .unavailable = after.state { return false }
        return running
    }

    /// A receiver batch can contain both the withheld pictures of a known loss and the IDR
    /// that ends it. Begin the same wait `noteSyncRequired` would begin, measured against
    /// the hole left in the receiver's picture ids, then let the validated IDR decode the new
    /// session.
    private func beginObservedLoss(pictures: Int, frameDuration: CMTime,
                                   reason: String) -> Bool {
        let seconds = Double(pictures) * max(0, CMTimeGetSeconds(frameDuration))
        lock.lock()
        guard state.phase == .running else { lock.unlock(); return false }
        receiverHoldBaseline = 0
        state.receiverHeldPictures = pictures
        var proceed = true
        if pictures > budget.syncWindowPictures || seconds > budget.syncWindowStreamSeconds {
            failSyncWindow("no validated IDR within the sync window "
                + "(\(pictures) pictures withheld by the receiver, "
                + "\(String(format: "%.1f", seconds)) s of stream)")
            proceed = false
        }
        lock.unlock()
        decoder.flush(reason: reason)
        invalidateDisplayGeneration()
        return proceed
    }

    /// The receiver is withholding pictures for want of a validated IDR (a known loss, or the
    /// stream has not produced one yet). `heldPictures` is the receiver's cumulative count of
    /// withheld pictures (`leadInPicturesExcluded + preSyncPicturesExcluded`); the window counts from
    /// the first call of the wait, so a caller starts a join wait with 0. The first call of a
    /// wait drops the decoder session and the display generation; every call advances the sync
    /// window, so a wait that never ends is a required-window failure even though no sample
    /// reaches `ingest`. Returns false once the window has failed.
    @discardableResult
    public func noteSyncRequired(reason: String, heldPictures: Int, rate: VideoRate) -> Bool {
        lock.lock()
        guard state.phase == .running else { lock.unlock(); return false }
        let first = receiverHoldBaseline == nil
        let baseline = receiverHoldBaseline ?? heldPictures
        receiverHoldBaseline = baseline
        let waited = max(0, heldPictures - baseline)
        state.receiverHeldPictures = waited
        let seconds = Double(waited) * Double(rate.denominator) / Double(rate.numerator)
        var proceed = true
        if waited > budget.syncWindowPictures || seconds > budget.syncWindowStreamSeconds {
            failSyncWindow("no validated IDR within the sync window "
                + "(\(waited) pictures withheld by the receiver, \(String(format: "%.1f", seconds)) s of stream)")
            proceed = false
        }
        lock.unlock()
        if first {
            decoder.flush(reason: reason)
            invalidateDisplayGeneration()
        }
        return proceed
    }

    /// Asks the display scheduler to hand queued pictures to the layer. A queue held back by
    /// a layer that was not ready is retried only when the next picture arrives; a caller
    /// that is about to stop uses this to give the tail a bounded chance.
    public func requestPump() { scheduler { self.pump() } }

    /// Ends playback. Call on the display scheduler's thread: the final flush touches the
    /// layer there.
    public func stop() {
        lock.lock()
        guard !stopped else { lock.unlock(); return }
        stopped = true
        // A sync-window failure stays visible as the final phase; anything else becomes stopped.
        if case .failed = state.phase {} else { state.phase = .stopped }
        displayGeneration &+= 1
        state.picturesDiscardedAtStop += items.count
        items.removeAll()
        lock.unlock()
        decoder.stop()
        display.flush()
        lock.lock()
        state.layerStatus = display.status
        state.layerFailure = display.failureDescription
        lock.unlock()
    }

    // MARK: sync window

    private static func isAwaitingSync(_ state: H264SampleDecoder.State) -> Bool {
        if case .awaitingValidatedIDR = state { return true }
        return false
    }

    /// True while the picture may be decoded; false once the window is exhausted.
    private func noteSyncWait(pictureTimeStamp: CMTime) -> Bool {
        lock.lock()
        state.syncWaitPictures += 1
        if syncWaitStartPTS == nil { syncWaitStartPTS = pictureTimeStamp }
        let elapsed = syncWaitStartPTS.map {
            CMTimeGetSeconds(CMTimeSubtract(pictureTimeStamp, $0))
        } ?? 0
        let exhausted = state.syncWaitPictures > budget.syncWindowPictures
            || elapsed > budget.syncWindowStreamSeconds
        if exhausted {
            failSyncWindow("no validated IDR within the sync window "
                + "(\(state.syncWaitPictures) pictures, \(String(format: "%.1f", elapsed)) s of stream)")
        }
        lock.unlock()
        return !exhausted
    }

    /// Lock held. The first failure wins; a stopped player is never turned into a failure.
    private func failSyncWindow(_ reason: String) {
        guard state.phase == .running else { return }
        state.phase = .failed(reason: reason)
        state.syncWindowExhausted = true
        state.syncWindowReason = reason
    }

    // MARK: display queue

    private func invalidateDisplayGeneration() {
        lock.lock()
        displayGeneration &+= 1
        let generation = displayGeneration
        let isStopped = stopped
        lock.unlock()
        guard !isStopped else { return }
        // The bump is visible before this block can run, so a queued pump discards the old
        // frames instead of enqueueing them. A flush scheduled before stop is not replayed
        // after stop: the stop owns the final flush.
        scheduler { self.flushDisplay(generation: generation) }
    }

    private func flushDisplay(generation: UInt64) {
        lock.lock()
        let shouldFlush = !stopped && displayGeneration == generation
        lock.unlock()
        if shouldFlush { display.flush() }
    }

    private func deliver(_ frames: [CMSampleBuffer], pictureTimeStamp: CMTime, duration: CMTime) {
        lock.lock()
        guard !stopped else {
            state.picturesDiscardedAtStop += frames.count
            lock.unlock()
            return
        }
        state.picturesDecoded += frames.count
        for frame in frames {
            let bytes = Self.byteSize(frame)
            items.append(DisplayItem(frame: frame, streamPTS: pictureTimeStamp,
                                     duration: duration, bytes: bytes,
                                     hostTime: Self.hostTime(), generation: displayGeneration))
            state.queuedBytes += bytes
        }
        shedToBudget()
        lock.unlock()
        scheduler { self.pump() }
    }

    /// Drops the oldest queued pictures — the stale ones — until every bound holds.
    private func shedToBudget() {
        while !items.isEmpty {
            let oldest = items[0]
            let over = items.count > budget.maxQueuedFrames
                || state.queuedBytes > budget.maxQueuedBytes
                || Self.hostTime() - oldest.hostTime > budget.maxQueuedAge
            guard over else { break }
            state.queuedBytes -= items.removeFirst().bytes
            state.picturesShed += 1
        }
        state.maxQueuedFrames = max(state.maxQueuedFrames, items.count)
        state.maxQueuedBytes = max(state.maxQueuedBytes, state.queuedBytes)
    }

    /// Runs on the display scheduler's thread only: the sink is never touched elsewhere.
    private func pump() {
        while true {
            lock.lock()
            guard !stopped, !items.isEmpty else { lock.unlock(); return }
            let item = items.removeFirst()
            state.queuedBytes -= item.bytes
            let generation = displayGeneration
            lock.unlock()

            if item.generation != generation {
                lock.lock(); state.picturesDiscardedStale += 1; lock.unlock()
                continue
            }
            if display.status == .failed {
                lock.lock()
                state.picturesRefused += 1
                state.layerStatus = .failed
                state.layerFailure = display.failureDescription
                lock.unlock()
                continue
            }
            guard display.isReadyForMoreMediaData else {
                // No room now: keep it, still bounded by the same queue rules.
                lock.lock()
                items.insert(item, at: 0)
                state.queuedBytes += item.bytes
                lock.unlock()
                return
            }
            // The layer presents on the host clock: schedule monotonically from now, so a
            // stale stream timestamp can never stall the view.
            let earliest = CMTimeAdd(
                CMTime(value: CMTimeValue((Self.hostTime() * 600).rounded()), timescale: 600),
                CMTime(value: 1, timescale: 600))
            let scheduled = CMTimeMaximum(earliest, lastScheduledPTS)
            var timing = CMSampleTimingInfo(duration: item.duration,
                                            presentationTimeStamp: scheduled,
                                            decodeTimeStamp: .invalid)
            var retimed: CMSampleBuffer?
            guard CMSampleBufferCreateCopyWithNewTiming(
                allocator: nil, sampleBuffer: item.frame, sampleTimingEntryCount: 1,
                sampleTimingArray: &timing, sampleBufferOut: &retimed) == noErr,
                let retimed else {
                lock.lock(); state.picturesRefused += 1; lock.unlock()
                continue
            }
            lastScheduledPTS = scheduled
            display.enqueue(retimed)
            let age = Self.hostTime() - item.hostTime
            lock.lock()
            state.picturesEnqueued += 1
            state.presentationUnknown += 1
            state.maxQueuedAge = max(state.maxQueuedAge, age)
            state.layerStatus = display.status
            if state.firstFramePTS == nil {
                state.firstFramePTS = item.streamPTS
                state.firstFrameHostTime = Self.hostTime()
            }
            lock.unlock()
        }
    }

    private static func byteSize(_ frame: CMSampleBuffer) -> Int {
        guard let image = CMSampleBufferGetImageBuffer(frame) else { return 0 }
        return CVPixelBufferGetDataSize(image)
    }

    private static func hostTime() -> Double {
        CMClockGetTime(CMClockGetHostTimeClock()).seconds
    }
}
