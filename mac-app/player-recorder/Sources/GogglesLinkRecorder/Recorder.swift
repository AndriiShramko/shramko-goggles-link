// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Single-clip passthrough recording over the standalone H.264 receive API.
// Adapted from the R7 recorder (PR #327).
//
import AVFoundation
import CoreMedia
import CryptoKit
import Foundation
import GogglesLinkPlayback

/// Records the compressed picture stream to an MP4 (or MOV) without re-encoding.
public final class StreamRecorder: @unchecked Sendable {

    // MARK: configuration

    public struct Options: Sendable {
        public var fileType: AVFileType = .mp4
        /// Byte bound of the pending queue (the writer's own backpressure buffer).
        public var maxPendingBytes: Int = 32 << 20
        /// Picture-count bound of the pending queue. A batch larger than the bound is
        /// offered in runs that fit and the caller waits (bounded) for the writer to make
        /// room, so the bound caps queued work without making the outcome depend on how
        /// the input was chunked.
        public var maxPendingPictures: Int = 512
        /// How long a refused append may keep being retried before the run is
        /// latched as lost: bounded, never a busy spin, never unbounded retries.
        public var maxBackpressureWait: TimeInterval = 5.0
        /// An existing file at the destination is refused unless the caller
        /// explicitly authorises replacing it. The default never destroys a file.
        public var allowOverwrite = false
        /// Consulted (without any recorder lock held) while waiting for pending-queue room.
        /// A destructive owner action — Cancel — sets it, so discarding a run is never
        /// delayed by a slow writer. It is never consulted on the normal acceptance path,
        /// and it never changes a bucket: abandoned samples are still offered and counted.
        public var shouldAbandon: (@Sendable () -> Bool)?
        /// The receive session's parser bounds (loss detection honours them).
        public var parserLimits: ParserLimits = .default
        public init() {}
    }

    public enum RecorderError: Error, Equatable {
        case alreadyStarted
        case notStarted
        case alreadyFinished
        case writerFailed(String)
        /// The recording finished without a finalised movie holding at least one
        /// picture. A recording that produced nothing is a failure, never a
        /// success, and nothing is left behind.
        case noPicturesRecorded
        case finishTimedOut
        case interrupted
        /// The destination already exists and overwriting was not authorised.
        case destinationExists(String)
        /// The finished file failed structural verification. A read/finish error
        /// never reaches normal publication: the file was kept (reported as
        /// UNVALIDATED) under a visible sibling name, or there was nothing to keep.
        case verificationFailed(String, retainedUnpublished: String?)
        /// Publishing the finished recording failed (`publication` says why) and
        /// the finished recording was kept at `retainedStaging` — a visible,
        /// unique sibling file the caller now owns. The destination, including
        /// any symlink and its target, is untouched.
        case publicationFailed(DestinationPublisher.PublicationError, retainedStaging: String?)
    }

    /// What the recorder did with the stream it was offered.
    public struct Stats: Equatable, Sendable {
        // Offer-time buckets: every offered sample lands in exactly one.
        public var samplesOffered = 0
        /// Offered before `start()`.
        public var offeredBeforeStart = 0
        /// Offered after `finish()` had been requested.
        public var offeredAfterFinish = 0
        /// Refused because the loss was already latched (or the sample follows a
        /// picture-identifier hole): dependent writes are prohibited.
        public var samplesSuppressedAfterLoss = 0
        /// Refused because the writer failed terminally (it cannot finalise).
        public var samplesSuppressedAfterFailure = 0
        /// Dropped at the recorder's own count/byte bound — itself a detected
        /// loss, latched immediately; the queued prefix tail is kept.
        public var samplesDroppedForOverflow = 0
        /// Accepted into the pending queue (the pre-roll between offer and append).
        public var samplesQueued = 0
        /// Queued successors discarded when a loss/build failure was latched.
        public var samplesDiscardedOnLoss = 0
        /// Queued but never attempted because the run was cancelled or timed out,
        /// including an append the bounded discard gave up on: its late result is
        /// not recorded, so it is counted here once and not as an append attempt.
        public var samplesCancelled = 0
        // Append accounting: attempts are counted separately from their outcomes.
        // An attempt is counted when its result is recorded.
        public var appendAttempts = 0
        /// Refused appends that were re-queued and retried (never dropped).
        public var appendRefusals = 0
        public var picturesWritten = 0
        public var bytesWritten = 0
        /// Appends that failed terminally (the writer reported a failure, or the
        /// build step threw for that sample).
        public var samplesTerminalFailure = 0
        public var firstPresentationTimeStamp: CMTime?
        public var lastPresentationTimeStamp: CMTime?
        public var finishedAt: Date?
        public var finishError: String?
        /// Non-fatal notes from publication (a cleanup or directory-flush step
        /// that failed after the destination already held the recording).
        public var publicationWarnings: [String] = []
    }

    /// The two publication outcomes; every other outcome is a thrown error.
    public enum FinishOutcome: Equatable {
        /// A clean selected interval, verified, published under the requested name.
        case published(URL)
        /// A validated, nonempty, contiguous prefix after a detected loss or
        /// irrecoverable event, published at the exclusive incomplete sibling.
        case publishedIncomplete(URL, reason: String)
    }

    // MARK: state

    public let url: URL
    public let rate: VideoRate
    public let limit: ExactDuration?
    public let options: Options
    /// The owned hidden sibling every recording is written into first (the R7
    /// name, so the acceptance controls' decoy set matches it exactly).
    public let stagingURL: URL
    private var stateStats = Stats()
    public var stats: Stats {
        lock.lock(); defer { lock.unlock() }
        return stateStats
    }

    private let session: ReceiveSession
    private let lock = NSLock()
    /// Every append runs here, serially; never a lock is held across an append.
    private let queue = DispatchQueue(label: "GogglesLinkRecorder.writer")
    private let engineFactory: @Sendable (URL, AVFileType) -> WriterEngine

    private struct PendingSample {
        let sample: CMSampleBuffer
        let pts: CMTime
        let sync: Bool
        let bytes: Int
    }

    private var engine: WriterEngine?
    private var pending: [PendingSample] = []
    private var pendingBytes = 0
    // At most one pump callback is scheduled or running. Pending includes the
    // head in flight, so returning from a refused append cannot exceed a bound.
    private var pumpScheduled = false
    private var stopping = false
    private var stagingOwned = false
    private var writtenIdentity = RecordingIdentity()
    private var lastOfferedPictureID: Int?

    private var started = false
    private var finishRequested = false
    /// True only while `finish()` offers the session's EOF tail: those samples
    /// belong to the finishing run, not to post-finish work.
    private var acceptingFinishTail = false
    private var latchedReason: String?
    private var writerFailed: String?
    private var backpressureSince: DispatchTime?
    private var finishStarted = false
    private var finishDeadline: DispatchTime?
    private var finishSignal: DispatchSemaphore?
    private var engineFinishResult: EngineFinishResult?
    private let retryBackoff: TimeInterval = 0.02

    // MARK: construction

    public convenience init(url: URL, rate: VideoRate, limit: ExactDuration? = nil,
                            options: Options = Options()) {
        self.init(url: url, rate: rate, limit: limit, options: options,
                  engineFactory: { staging, fileType in
                      AVAssetWriterEngine(outputURL: staging, fileType: fileType)
                  })
    }

    /// Test seam: the engine factory builds the writer engine for the owned
    /// staging file (the scripts in the test target wrap the real engine).
    init(url: URL, rate: VideoRate, limit: ExactDuration? = nil,
         options: Options = Options(),
         engineFactory: @escaping @Sendable (URL, AVFileType) -> WriterEngine) {
        self.url = url
        self.rate = rate
        self.limit = limit
        self.options = options
        // The R7 staging family name, with the container's extension kept at the
        // end: AVFoundation's asset loading keys off the path extension, and a
        // staging name ending in the UUID reads back as an unreadable asset
        // (characterised offline: `.out.mp4.gl-player-partial-<UUID>` reports
        // zero tracks while the same bytes under `.mp4` verify). The hidden
        // name is recognisable to the publication tests.
        let containerExtension = options.fileType == .mov ? "mov" : "mp4"
        self.stagingURL = url.deletingLastPathComponent().appendingPathComponent(
            ".\(url.lastPathComponent).gl-player-partial-\(UUID().uuidString).\(containerExtension)")
        self.engineFactory = engineFactory
        self.session = ReceiveSession(rate: rate, limit: limit, limits: options.parserLimits)
    }

    // MARK: observation accessors (all take the state lock)

    /// True once the first loss or irrecoverable event has been latched.
    public var lossLatched: Bool { lock.lock(); defer { lock.unlock() }; return latchedReason != nil }
    /// Why the loss was latched (nil while the run is clean).
    public var lossReason: String? { lock.lock(); defer { lock.unlock() }; return latchedReason }
    /// Pictures currently waiting between offer and append (the pre-roll gauge).
    public var pendingPictures: Int { lock.lock(); defer { lock.unlock() }; return pending.count }
    /// A single atomic snapshot of the statistics and pending depth — the two are read under one
    /// lock so that a draining writer cannot advance between them and fabricate an accounting
    /// deficit. Callers that need both MUST use this, never two separate accessors.
    public var statsWithPending: (stats: Stats, pending: Int) {
        lock.lock(); defer { lock.unlock() }
        return (stateStats, pending.count)
    }
    public var pendingHighWater: (pictures: Int, bytes: Int) {
        lock.lock(); defer { lock.unlock() }
        return (peakPendingPictures, peakPendingBytes)
    }
    private var peakPendingPictures = 0
    private var peakPendingBytes = 0
    /// Cumulative offered pictures — the CLI paces its reads on this.
    public var picturesOffered: Int { lock.lock(); defer { lock.unlock() }; return stateStats.samplesOffered }
    /// A locked snapshot of A's receive outcomes (diagnostic counters: the
    /// session's own picturesSeen, samplesEmitted, byte losses and end status).
    /// Never a delivery count for the writer — `stateStats.picturesWritten` is.
    public var receiveOutcomes: ReceiveOutcomes {
        lock.lock(); defer { lock.unlock() }
        return session.outcomes
    }
    /// The read loop stops as soon as this is true: the selection ended, the loss
    /// was latched, the writer failed or the recording is being finished.
    public var shouldStopReading: Bool {
        lock.lock(); defer { lock.unlock() }
        if latchedReason != nil || writerFailed != nil || finishRequested { return true }
        if case .active = session.outcomes.end { return false }
        return true
    }

    // MARK: lifecycle

    /// Marks the recorder ready. The writer itself is reserved later, from the
    /// first accepted picture ("reserve first AU before session").
    ///
    /// An existing file at the destination is refused up front unless
    /// `options.allowOverwrite` is set — starting a recording never silently
    /// destroys an existing file, and "existing" includes a dangling symlink
    /// (lstat, never stat: a dangling link must never be written through).
    public func start() throws {
        lock.lock(); defer { lock.unlock() }
        guard !started else { throw RecorderError.alreadyStarted }
        if !options.allowOverwrite, Self.destinationOccupied(url) {
            throw RecorderError.destinationExists(url.path)
        }
        started = true
    }

    private static func destinationOccupied(_ url: URL) -> Bool {
        var info = stat()
        return lstat(url.path, &info) == 0
    }

    /// Feeds one chunk through the owned receive session and offers every sample
    /// it returns. Throws only when the session's construction failure surfaces
    /// (A's semantics: terminal, never swallowed) — and even then the prefix
    /// already recorded is preserved: call `finish()` afterwards to finalise it.
    /// The session's `samplesEmitted` is never treated as a delivery count when
    /// this throws: only `stateStats.picturesWritten` is writer acceptance.
    ///
    /// A chunk can carry more pictures than the pending bound (a local file read,
    /// a burst over the transport, or a source whose pictures are small). The
    /// bound is a bound on *queued* work, not on what one `feed` may contain, so
    /// the batch is offered in runs that fit the room left and the caller waits —
    /// bounded, never a busy spin — for the writer to make room in between. The
    /// bound itself is unchanged: a writer that accepts no media for
    /// `maxBackpressureWait` still latches a loss through the normal overflow
    /// bucket. Offering a whole batch atomically instead would make the outcome
    /// depend on how the input happened to be chunked.
    public func feed(_ chunk: Data) throws {
        lock.lock()
        guard started else { lock.unlock(); throw RecorderError.notStarted }
        defer { lock.unlock() }
        guard !finishRequested else { return }
        try receiveLocked { try session.feed(chunk) }
        schedulePumpLocked()
    }

    /// Waits (bounded, lock released) for room in the pending queue: picture room and byte
    /// room. Called with the lock held and returns with it held. False when the wait is over —
    /// the deadline passed, the run is stopping/finishing, or a loss or writer failure was
    /// latched — so the caller offers the rest through the normal path and every sample still
    /// lands in exactly one explicit bucket. Never a busy spin.
    ///
    /// Waiting for byte room is what removes the last chunking dependence of the picture bound:
    /// a cumulative byte-bound drop would otherwise still depend on how the input was
    /// chunked. A single sample larger than the whole byte bound can never be waited for, so it
    /// is offered at once and dropped through the normal overflow bucket (unchanged).
    private func waitForRoomLocked(deadline: DispatchTime, nextBytes: Int) -> Bool {
        // A degenerate picture bound cannot be waited for: the normal offer path drops and
        // latches it at once, exactly as before.
        guard options.maxPendingPictures > 0 else { return false }
        while true {
            let pictureFull = pending.count >= options.maxPendingPictures
            let byteFull = options.maxPendingBytes > 0
                && nextBytes <= options.maxPendingBytes
                && pendingBytes + nextBytes > options.maxPendingBytes
            guard pictureFull || byteFull else { return true }
            if stopping || finishRequested || writerFailed != nil || latchedReason != nil {
                return false
            }
            if DispatchTime.now() >= deadline { return false }
            let abandon = options.shouldAbandon
            lock.unlock()
            if abandon?() ?? false {
                lock.lock()
                return false
            }
            Thread.sleep(forTimeInterval: retryBackoff)
            lock.lock()
        }
    }

    /// The media bytes of one sample as the writer will account them (0 when it carries no
    /// data buffer, which `offerLocked` refuses before the bound check).
    private static func mediaBytes(_ sample: ReceiveSample) -> Int {
        guard let buffer = CMSampleBufferGetDataBuffer(sample.sample) else { return 0 }
        return CMBlockBufferGetDataLength(buffer)
    }

    /// The direct offer seam used by writer tests.
    func offer(_ sample: ReceiveSample) {
        lock.lock(); defer { lock.unlock() }
        offerLocked(sample)
        schedulePumpLocked()
    }

    /// Reconcile only arrays actually returned by the session. Parser losses can
    /// omit a picture ID entirely, and the batch counters cannot locate that
    /// boundary. Keep the previously established prefix in that case.
    ///
    /// The batch is offered in runs that fit the pending bound: a chunk larger than
    /// the bound (a file read, a transport burst) is not itself an overflow, exactly as
    /// A judges a chunk larger than its own parser bound. Between runs the writer pump
    /// gets a bounded chance to drain; only a writer that makes no room within
    /// `maxBackpressureWait` latches the loss.
    private func receiveLocked(_ receive: () throws -> [ReceiveSample]) throws {
        let before = session.outcomes
        let samples: [ReceiveSample]
        do {
            samples = try receive()
        } catch {
            latch("the receive session failed to build a sample: \(error)")
            throw error
        }
        let after = session.outcomes
        if after.parser.overflowDroppedBytes > before.parser.overflowDroppedBytes
            || after.parser.abandonedGroups > before.parser.abandonedGroups {
            latch("the parser reported a loss within the input batch")
        }
        let deadline = DispatchTime.now() + options.maxBackpressureWait
        let sizes = samples.map(Self.mediaBytes)
        var index = 0
        while index < samples.count {
            guard waitForRoomLocked(deadline: deadline, nextBytes: sizes[index]) else {
                // No room within the bound, or the run is ending: the rest goes through the
                // normal path so the overflow/loss/failure bucket explains it.
                while index < samples.count {
                    offerLocked(samples[index])
                    index += 1
                }
                break
            }
            var take = min(max(1, options.maxPendingPictures - pending.count),
                           samples.count - index)
            if options.maxPendingBytes > 0 {
                // Take only what fits the byte room (all samples are known to fit an empty
                // queue here; a sample larger than the bound keeps the old drop behaviour).
                var room = options.maxPendingBytes - pendingBytes
                var fits = 0
                while fits < take, sizes[index + fits] <= room {
                    room -= sizes[index + fits]
                    fits += 1
                }
                if fits > 0 { take = fits }
            }
            for sample in samples[index..<(index + take)] { offerLocked(sample) }
            index += take
            schedulePumpLocked()
        }
        if let lastOfferedPictureID,
           after.picturesSeen - after.cutoffPicturesExcluded > lastOfferedPictureID + 1 {
            latch("the receive session withheld a picture after the recorded prefix")
        }
        observeOutcomesLocked()
    }

    /// Stops the recording at the next confirmed picture boundary while the source keeps
    /// running (an individual "stop recording"). A read boundary is not a picture boundary,
    /// so the picture still open here is admitted only once the next unit confirms its end;
    /// keep feeding until `isCutoffSealed`, then `finish()`. `finish()` never flushes a
    /// sealed tail as if the stream had ended. If the source stalls, `sealCutoffNow()`
    /// withholds the unconfirmed picture (counted) instead.
    public func requestCutoff() {
        lock.lock(); defer { lock.unlock() }
        guard started, !finishRequested else { return }
        session.sealAtNextBoundary()
        observeOutcomesLocked()
    }

    /// Seals a requested cutoff without waiting for the confirming unit: the open picture is
    /// withheld and counted (`receiveOutcomes.cutoffWithheldOpenPictures`).
    public func sealCutoffNow() {
        lock.lock(); defer { lock.unlock() }
        guard started, !finishRequested else { return }
        session.sealNow()
        observeOutcomesLocked()
    }

    /// True once a requested cutoff has been sealed at a picture boundary.
    public var isCutoffSealed: Bool {
        lock.lock(); defer { lock.unlock() }
        return session.outcomes.end == .recordingCutoff
    }

    /// The recorded span in bytes fed to this recorder: where its first admitted picture
    /// began and the position that confirmed the end of its last admitted picture. Nil until
    /// a picture has been admitted. Offsets do not depend on how the input was chunked.
    public var admittedByteSpan: (start: Int, confirmedEnd: Int)? {
        lock.lock(); defer { lock.unlock() }
        guard let start = session.firstAdmittedOffset,
              let end = session.lastAdmittedConfirmedOffset else { return nil }
        return (start, end)
    }

    /// Reports a read error or an intentional cutoff: nothing is flushed, the
    /// bytes the session still holds are discarded and counted by A, the
    /// selection ends `.aborted` and the first loss is latched — a read error
    /// never reaches the normal publication.
    public func abortInput(reason: String) {
        lock.lock(); defer { lock.unlock() }
        guard started, !finishRequested else { return }
        session.abort(reason: reason)
        observeOutcomesLocked()
    }

    /// Cancels the recording outright (the deliberate-interruption path): the
    /// writer is cancelled, the owned staging file is removed, and the
    /// destination is never touched — an abort leaves nothing behind.
    public func abort() {
        lock.lock()
        guard started, !finishRequested else { lock.unlock(); return }
        finishRequested = true
        stopping = true
        session.abort(reason: "the recording was cancelled by the caller")
        lock.unlock()
        cancelAndDiscard()
    }

    // MARK: finish, verify and publish

    /// The writer deadline bounds append retries and AVFoundation finish waiting.
    /// Cleanup joins the owned queue before returning. The optional cancellation
    /// check runs at the publication boundary, after the structural walk.
    ///
    /// `publicationVeto` is the caller's evidence that its source lost data this recorder
    /// could not see (for example, transport loss reported upstream of the receive session).
    /// It is asked once, at the publication boundary after structural verification. A
    /// non-nil reason withholds publication under ANY name: the finalised file is retained
    /// under the visible unpublished name and reported as `verificationFailed`, because a
    /// loss at an unknown position means no prefix of it is verified.
    ///
    /// `liveEndTail`: the input ended because a LIVE transport ended (a
    /// whole-session stop, a duration expiry), not because a file or standalone stream ran to
    /// its own EOF. The session then withholds a final picture no following unit confirmed
    /// instead of flushing it, and when it did, this recorder latches that truthful reason:
    /// the recording is the verified contiguous prefix, published only as explicitly
    /// incomplete (the incomplete-prefix policy). A tail whose last picture WAS confirmed publishes complete —
    /// the final picture is never deleted blindly.
    public func finish(timeout: TimeInterval = 15,
                       liveEndTail: Bool = false,
                       publicationVeto: () -> String? = { nil },
                       isInterrupted: () -> Bool = { false },
                       checkDestination: () throws -> Void = {}) throws -> FinishOutcome {
        lock.lock()
        guard started else { lock.unlock(); throw RecorderError.notStarted }
        guard !finishRequested else { lock.unlock(); throw RecorderError.alreadyFinished }
        finishRequested = true
        guard timeout.isFinite, timeout > 0 else {
            stopping = true
            session.abort(reason: "invalid recording finish timeout")
            lock.unlock()
            cancelAndDiscard()
            throw RecorderError.finishTimedOut
        }

        // EOF can produce the very first selected picture. Run the tail before
        // checking whether the writer exists.
        acceptingFinishTail = true
        let withheldBefore = session.outcomes.cutoffWithheldOpenPictures
        do {
            if liveEndTail {
                try receiveLocked { try session.finishAtLiveEnd() }
            } else {
                try receiveLocked { try session.finish() }
            }
        }
        catch { /* receiveLocked latches the first construction failure. */ }
        if liveEndTail, latchedReason == nil,
           session.outcomes.cutoffWithheldOpenPictures > withheldBefore {
            latch(Self.liveEndWithheldTailReason)
        }
        acceptingFinishTail = false

        let deadline = DispatchTime.now() + timeout
        let signal = DispatchSemaphore(value: 0)
        finishSignal = signal
        finishDeadline = deadline
        schedulePumpLocked()
        lock.unlock()

        if signal.wait(timeout: deadline) == .timedOut {
            lock.lock()
            stopping = true
            lock.unlock()
            cancelAndDiscard()
            throw RecorderError.finishTimedOut
        }

        lock.lock()
        let failure = writerFailed
        let result = engineFinishResult
        let written = stateStats.picturesWritten
        let bytes = stateStats.bytesWritten
        let reason = latchedReason
        let identity = writtenIdentity.digest
        let reconciled = pending.isEmpty
            && stateStats.samplesOffered == stateStats.offeredBeforeStart + stateStats.offeredAfterFinish
                + stateStats.samplesSuppressedAfterLoss + stateStats.samplesSuppressedAfterFailure
                + stateStats.samplesDroppedForOverflow + stateStats.samplesQueued
            && stateStats.samplesQueued == written + stateStats.samplesTerminalFailure
                + stateStats.samplesCancelled + stateStats.samplesDiscardedOnLoss
        lock.unlock()

        if isInterrupted() {
            cancelAndDiscard()
            throw RecorderError.interrupted
        }
        if let failure {
            cancelAndDiscard()
            throw RecorderError.writerFailed(failure)
        }
        guard written > 0 else {
            cancelAndDiscard()
            throw RecorderError.noPicturesRecorded
        }
        switch result {
        case .completed: break
        case .failed(let message):
            cancelAndDiscard()
            throw RecorderError.writerFailed(message)
        case .timedOut:
            cancelAndDiscard()
            throw RecorderError.finishTimedOut
        case nil:
            cancelAndDiscard()
            throw RecorderError.writerFailed("the writer never finalised the recording")
        }
        guard reconciled,
              reason != nil || (stateStatsForPublicationIsClean(written: written)) else {
            throw RecorderError.verificationFailed("writer accounting did not reconcile",
                                                   retainedUnpublished: retainStaging())
        }

        // Structural verification gates every publication: sample count, bytes,
        // sync flags, exact presentation times, the end position and reader
        // completion — with marker buffers classified explicitly, never counted.
        let report = StructuralVerifier.verify(
            file: stagingURL,
            count: written, bytes: bytes, digest: identity, rate: rate)
        if isInterrupted() {
            cancelAndDiscard()
            throw RecorderError.interrupted
        }
        guard report.passed else {
            // The file is finalised but UNVALIDATED: it is kept under a visible
            // name and reported as unverified — an uncertain prefix is never
            // claimed verified, and never published under any destination name.
            let retained = retainStaging()
            throw RecorderError.verificationFailed(
                report.failureSummary, retainedUnpublished: retained)
        }
        if let veto = publicationVeto() {
            // Structurally sound, but the source reported a loss this recorder could not
            // locate: neither the requested name nor the incomplete-prefix name is
            // defensible, so the file is retained unpublished and reported.
            let retained = retainStaging()
            throw RecorderError.verificationFailed(veto, retainedUnpublished: retained)
        }

        let destination = reason == nil ? url : incompleteURL()
        let mode: DestinationPublisher.Mode = reason == nil && options.allowOverwrite ? .overwrite : .createOnly
        do {
            let publication = try DestinationPublisher.publish(
                staging: stagingURL, to: destination, mode: mode) {
                    if isInterrupted() { throw RecorderError.interrupted }
                    if reason == nil { try checkDestination() }
                }
            recordWarnings(publication.warnings)
            stagingOwned = false
            if let reason { return .publishedIncomplete(destination, reason: reason) }
            return .published(destination)
        } catch RecorderError.interrupted {
            cancelAndDiscard()
            throw RecorderError.interrupted
        } catch {
            let publicationError = error as? DestinationPublisher.PublicationError
                ?? .failed(String(describing: error))
            throw RecorderError.publicationFailed(publicationError, retainedStaging: retainStaging())
        }
    }

    private func stateStatsForPublicationIsClean(written: Int) -> Bool {
        let stats = self.stats
        return stats.samplesQueued == written && stats.samplesOffered == written
    }

    /// The truthful incomplete-prefix reason latched when a LIVE transport ended with its
    /// final picture unconfirmed: the picture was withheld, and what is
    /// published is the verified contiguous prefix that ends before it (the incomplete-prefix policy).
    static let liveEndWithheldTailReason =
        "the live stream ended with its final picture unconfirmed: no following unit proved "
        + "its access unit complete, so the picture was withheld and the recording is the "
        + "verified prefix that ends before it"

    private func recordWarnings(_ warnings: [String]) {
        guard !warnings.isEmpty else { return }
        lock.lock()
        stateStats.publicationWarnings.append(contentsOf: warnings)
        lock.unlock()
    }

    // MARK: offer, latch and accounting (called with `lock` held)

    private func offerLocked(_ sample: ReceiveSample) {
        stateStats.samplesOffered += 1
        guard started else { stateStats.offeredBeforeStart += 1; return }
        guard !finishRequested || acceptingFinishTail else {
            stateStats.offeredAfterFinish += 1
            return
        }
        guard latchedReason == nil else { stateStats.samplesSuppressedAfterLoss += 1; return }
        guard writerFailed == nil else { stateStats.samplesSuppressedAfterFailure += 1; return }

        // A hole in the picture-identifier sequence means A excluded or withheld
        // pictures (a known loss, a rejection): everything from here on would
        // leave a gap in the single clip, so the first sample after the hole is
        // the first prohibited dependent write.
        if let previous = lastOfferedPictureID, sample.pictureID != previous + 1 {
            stateStats.samplesSuppressedAfterLoss += 1
            latch("picture \(sample.pictureID) follows the hole after picture \(previous)"
                + ": the stream lost pictures before it")
            return
        }
        // The build step: a sample without media bytes can never be written or
        // verified, and an uncertain sample is never guessed at.
        guard let dataBuffer = CMSampleBufferGetDataBuffer(sample.sample),
              CMBlockBufferGetDataLength(dataBuffer) > 0 else {
            stateStats.samplesSuppressedAfterFailure += 1
            latch("the sample for picture \(sample.pictureID) carried no media bytes")
            return
        }
        let bytes = CMBlockBufferGetDataLength(dataBuffer)
        let pts = CMSampleBufferGetPresentationTimeStamp(sample.sample)

        // Bounds: O(1) checks under the lock, no wait ever happens while the
        // lock is held. A bound drop is itself a detected loss of a selected
        // picture — latched at once; the queued prefix tail stays queued and is
        // still appended (post-latch offers are suppressed, so nothing else can
        // enter the queue).
        if options.maxPendingBytes <= 0 || bytes > options.maxPendingBytes - pendingBytes
            || pending.count >= options.maxPendingPictures {
            stateStats.samplesDroppedForOverflow += 1
            latch("the recorder's pending bound was reached (queued \(pending.count) pictures, \(pendingBytes) pending bytes)")
            return
        }
        // Reserve the first AU before the writer session: the format
        // description, the input and startSession all come from this first
        // accepted picture, on its exact A-clock timestamp.
        if engine == nil {
            guard let format = CMSampleBufferGetFormatDescription(sample.sample) else {
                stateStats.samplesSuppressedAfterFailure += 1
                writerFailed = "the first sample carried no format description"
                return
            }
            guard !Self.destinationOccupied(stagingURL) else {
                stateStats.samplesSuppressedAfterFailure += 1
                writerFailed = "the staging path is occupied"
                return
            }
            stagingOwned = true
            let created = engineFactory(stagingURL, options.fileType)
            do {
                try created.start(format: format, atSourceTime: pts,
                                  mediaTimeScale: CMTimeScale(rate.numerator))
                engine = created
            } catch {
                stateStats.samplesSuppressedAfterFailure += 1
                writerFailed = "the writer could not start: \(error)"
                return
            }
        }
        lastOfferedPictureID = sample.pictureID
        pending.append(PendingSample(sample: sample.sample, pts: pts, sync: sample.isSync,
                                     bytes: bytes))
        stateStats.samplesQueued += 1
        pendingBytes += bytes
        peakPendingPictures = max(peakPendingPictures, pending.count)
        peakPendingBytes = max(peakPendingBytes, pendingBytes)
    }

    /// Latches the first loss: from here on dependent writes are prohibited and
    /// queued successors are discarded. Only the first reason is kept.
    private func latch(_ reason: String) {
        guard latchedReason == nil else { return }
        latchedReason = reason
    }

    private func discardQueuedLocked() {
        stateStats.samplesDiscardedOnLoss += pending.count
        pendingBytes = 0
        pending.removeAll()
        backpressureSince = nil
    }

    private func sweepCancelledLocked() {
        stateStats.samplesCancelled += pending.count
        pendingBytes = 0
        pending.removeAll()
        backpressureSince = nil
    }

    /// Reads A's outcomes after every feed/finish/abort and latches the first
    /// observable loss: a terminal session state, unresolved synchronisation,
    /// dropped parser bytes, abandoned access units or a frame_num
    /// discontinuity. A clean end (`.endOfStream`, `.durationLimitReached`) and
    /// the pre-sync refusal of a stream with no IDR are not losses.
    private func observeOutcomesLocked() {
        guard latchedReason == nil else { return }
        let outcomes = session.outcomes
        switch outcomes.end {
        case .failed(let reason):
            latch("the receive session failed: \(reason)")
            return
        case .aborted(let reason):
            latch("the input ended unrecoverably: \(reason)")
            return
        case .active, .endOfStream, .durationLimitReached, .recordingCutoff:
            break
        }
        if outcomes.syncRequired {
            latch("synchronization is required after a known loss or discontinuity")
            return
        }
        if outcomes.parser.overflowDroppedBytes > 0 {
            latch("the parser dropped \(outcomes.parser.overflowDroppedBytes) bytes at its pending bound")
            return
        }
        if outcomes.parser.abandonedGroups > 0 {
            latch("the parser abandoned \(outcomes.parser.abandonedGroups) access-unit group(s)")
            return
        }
        if outcomes.frameNumDiscontinuitiesObserved > 0 {
            latch("a frame_num discontinuity was observed")
            return
        }
    }

    // MARK: the writer pump (runs on `queue`)

    private func schedulePumpLocked() {
        guard !pumpScheduled, !stopping, !pending.isEmpty || finishRequested else { return }
        pumpScheduled = true
        queue.async { [weak self] in self?.pump() }
    }

    private func pump() {
        while true {
            lock.lock()
            if stopping || writerFailed != nil || pending.isEmpty {
                if writerFailed != nil { sweepCancelledLocked() }
                let shouldFinish = finishRequested && !stopping && !finishStarted
                if shouldFinish { finishStarted = true }
                pumpScheduled = false
                lock.unlock()
                if shouldFinish { finishWriter() }
                return
            }
            let head = pending[0]
            let writer = engine
            lock.unlock()

            let result: EngineAppendResult
            do {
                if let writer {
                    result = try writer.append(head.sample)
                } else {
                    result = .failed("the writer was never reserved")
                }
            } catch {
                lock.lock()
                if pending.isEmpty {
                    // Swept by a discard that gave up on this append: already counted.
                    lock.unlock()
                    continue
                }
                stateStats.appendAttempts += 1
                stateStats.samplesTerminalFailure += 1
                removeHeadLocked()
                latch("the build step failed before append: \(error)")
                discardQueuedLocked()
                lock.unlock()
                continue
            }

            lock.lock()
            // The append ran without the lock. A discard whose bounded join gave up on it
            // (`cancelAndDiscard`) sweeps the queue from another thread, so the head this
            // append took may already be counted in `samplesCancelled` and gone from
            // `pending`. Its late result changes nothing: removing the head again would trap
            // on the empty queue, and counting it (as an attempt or an outcome) would count
            // it twice. Only the sweep empties the queue off this queue, and no sample is
            // queued after it.
            if pending.isEmpty {
                lock.unlock()
                continue
            }
            stateStats.appendAttempts += 1
            switch result {
            case .appended(let bytes):
                removeHeadLocked()
                stateStats.picturesWritten += 1
                stateStats.bytesWritten += bytes
                if !writtenIdentity.append(head.sample, sync: head.sync) {
                    writerFailed = "the appended sample could not be read for verification"
                }
                if stateStats.firstPresentationTimeStamp == nil {
                    stateStats.firstPresentationTimeStamp = head.pts
                }
                stateStats.lastPresentationTimeStamp = head.pts
                backpressureSince = nil
            case .failed(let message):
                removeHeadLocked()
                writerFailed = message
                stateStats.samplesTerminalFailure += 1
            case .refused:
                stateStats.appendRefusals += 1
                if !stopping {
                    let now = DispatchTime.now()
                    let since = backpressureSince ?? now
                    backpressureSince = since
                    let waited = Double(now.uptimeNanoseconds - since.uptimeNanoseconds) / 1_000_000_000
                    if waited < options.maxBackpressureWait {
                        lock.unlock()
                        queue.asyncAfter(deadline: now + retryBackoff) { [weak self] in self?.pump() }
                        return
                    }
                    latch("the writer did not accept media within the backpressure deadline")
                    discardQueuedLocked()
                }
            }
            lock.unlock()
        }
    }

    private func removeHeadLocked() {
        pendingBytes -= pending.removeFirst().bytes
    }

    private func finishWriter() {
        lock.lock()
        let writer = engine
        let signal = finishSignal
        let deadline = finishDeadline
        let failure = writerFailed
        lock.unlock()

        let now = DispatchTime.now()
        let result: EngineFinishResult?
        if let failure {
            result = .failed(failure)
        } else if let deadline, deadline > now {
            let remaining = Double(deadline.uptimeNanoseconds - now.uptimeNanoseconds) / 1_000_000_000
            result = writer?.finish(timeout: remaining)
        } else {
            result = .timedOut
        }
        lock.lock()
        engineFinishResult = result
        if result == .completed {
            stateStats.finishedAt = Date()
        } else if let result {
            stateStats.finishError = String(describing: result)
        }
        lock.unlock()
        signal?.signal()
    }

    /// Discards everything the run produced: the queue is swept, the writer cancelled and the
    /// owned staging removed. The join is **bounded**: a writer pump wedged inside a
    /// synchronous AVFoundation append must not make Cancel or a finish-timeout cleanup wait
    /// for ever. On expiry the work is abandoned with an explicit warning and the hidden
    /// staging file is left in place — an abrupt stop can leave one, and silently blocking
    /// instead would be worse than saying so.
    private func cancelAndDiscard() {
        let done = DispatchSemaphore(value: 0)
        queue.async { [weak self] in
            guard let self else { done.signal(); return }
            self.lock.lock()
            self.sweepCancelledLocked()
            let writer = self.engine
            self.engine = nil
            self.lock.unlock()
            writer?.cancel()
            self.discardStaging()
            done.signal()
        }
        if done.wait(timeout: .now() + Self.discardTimeout) == .timedOut {
            // Account the work here instead (the abandoned block may run later and find an
            // empty queue); the engine reference stays with the block so it is cancelled once.
            recordWarnings(["the writer did not answer within \(Int(Self.discardTimeout)) s; "
                + "the writer is abandoned and the hidden staging file (if any) is left in place"])
            lock.lock()
            sweepCancelledLocked()
            lock.unlock()
        }
    }

    /// Bound on the discard join. Long enough for a normal cancel, short enough that a
    /// wedged writer cannot hold the owner past any reasonable shutdown budget.
    private static let discardTimeout: TimeInterval = 2

    // MARK: owned-file helpers (R7 names, R7 semantics)

    /// Removes the staged file this recorder owns — the only file the recorder
    /// ever deletes besides retention renames; the destination is touched
    /// exclusively by `DestinationPublisher.publish`.
    private func discardStaging() {
        guard stagingOwned else { return }
        if unlink(stagingURL.path) != 0, errno != ENOENT {
            let message = String(cString: strerror(errno))
            recordWarnings(["could not remove owned staging at \(stagingURL.path): \(message)"])
        }
        stagingOwned = false
    }

    /// Keeps a finished-but-not-publishable recording: the hidden staging name
    /// becomes a visible, unique sibling `<stem>.unpublished-<id>.<ext>`; if even
    /// that rename fails, the staging file itself is reported instead. Returns
    /// nil when there is nothing finished to keep. Every retention is reported,
    /// never silent; nothing is ever re-removed afterwards.
    private func retainStaging() -> String? {
        var info = stat()
        guard stagingOwned, lstat(stagingURL.path, &info) == 0,
              info.st_mode & S_IFMT == S_IFREG else { return nil }
        let retained = unpublishedURL()
        stagingOwned = false
        if renamex_np(stagingURL.path, retained.path, UInt32(RENAME_EXCL)) == 0 {
            return retained.path
        }
        return stagingURL.path
    }

    private func unpublishedURL() -> URL {
        let extensionName = url.pathExtension.isEmpty ? "" : ".\(url.pathExtension)"
        let stem = url.deletingPathExtension().lastPathComponent
        return url.deletingLastPathComponent().appendingPathComponent(
            "\(stem).unpublished-\(UUID().uuidString.prefix(8))\(extensionName)")
    }

    /// The exclusive incomplete sibling of the confirmed D4 policy:
    /// `stem.incomplete-ID.ext`, next to the requested destination.
    private func incompleteURL() -> URL {
        let extensionName = url.pathExtension.isEmpty ? "" : ".\(url.pathExtension)"
        let stem = url.deletingPathExtension().lastPathComponent
        return url.deletingLastPathComponent().appendingPathComponent(
            "\(stem).incomplete-\(UUID().uuidString.prefix(8))\(extensionName)")
    }
}

// MARK: - the writer engine (the passthrough writer behind a small seam)

enum EngineAppendResult: Equatable {
    /// The writer accepted the sample and reports how many media bytes it took.
    case appended(bytes: Int)
    /// Not accepted yet without failing: re-queued and retried within the
    /// bounded backpressure wait.
    case refused
    /// Terminal: the writer failed and cannot finalise the recording.
    case failed(String)
}

enum EngineFinishResult: Equatable {
    case completed
    case failed(String)
    case timedOut
}

/// The writer seam: the production engine wraps AVAssetWriter; the test target
/// scripts refusals, delays and failures around a real engine so every file
/// under test is a real movie.
protocol WriterEngine: AnyObject, Sendable {
    func start(format: CMVideoFormatDescription, atSourceTime sourceTime: CMTime,
               mediaTimeScale: CMTimeScale) throws
    func append(_ sample: CMSampleBuffer) throws -> EngineAppendResult
    func finish(timeout: TimeInterval) -> EngineFinishResult
    func cancel()
}

/// AVAssetWriter with no output settings: the compressed samples are written
/// exactly as A built them — no decode, no re-encode. Appends are push-style
/// (no requestMediaDataWhenReady: a request loop against a push source spins a
/// whole core), with the readiness gate checked before every append — appending
/// while `isReadyForMoreMediaData` is NO raises an Objective-C exception
/// in the offline writer checks.
final class AVAssetWriterEngine: WriterEngine, @unchecked Sendable {
    private let outputURL: URL
    private let fileType: AVFileType
    private let lock = NSLock()
    private var writer: AVAssetWriter?
    private var input: AVAssetWriterInput?
    private var markedFinished = false
    private var cancelled = false

    init(outputURL: URL, fileType: AVFileType) {
        self.outputURL = outputURL
        self.fileType = fileType
    }

    func start(format: CMVideoFormatDescription, atSourceTime sourceTime: CMTime,
               mediaTimeScale: CMTimeScale) throws {
        lock.lock(); defer { lock.unlock() }
        let writer: AVAssetWriter
        do {
            writer = try AVAssetWriter(outputURL: outputURL, fileType: fileType)
        } catch {
            throw StreamRecorder.RecorderError.writerFailed("AVAssetWriter init failed: \(error)")
        }
        // No output settings: the passthrough promise of issue #264. The hint
        // tells the writer the track's format before the first sample.
        let input = AVAssetWriterInput(mediaType: .video, outputSettings: nil,
                                       sourceFormatHint: format)
        input.expectsMediaDataInRealTime = false
        // The explicit A rate is also the media timescale: without it the writer
        // picks its default (600) and quantises fractional presentation times
        // (100/2997 s becomes 20/600 s — observed), which the structural
        // verification must then reject. The rate's own numerator represents
        // every slot time exactly.
        input.mediaTimeScale = mediaTimeScale
        guard writer.canAdd(input) else {
            throw StreamRecorder.RecorderError.writerFailed("AVAssetWriter refused the passthrough input")
        }
        writer.add(input)
        // Both timescales come from the explicit A rate: the media timescale
        // keeps every fractional slot time exact (the writer's default 600
        // quantises 100/2997 s to 20/600 s — observed offline), and the movie
        // timescale keeps the final duration an exact multiple of the frame.
        writer.movieTimeScale = mediaTimeScale
        guard writer.startWriting() else {
            throw StreamRecorder.RecorderError.writerFailed(
                "startWriting failed: \(writer.error.map(String.init(describing:)) ?? "no error")")
        }
        // The writer session starts on the first accepted picture's exact
        // A-clock timestamp — the explicit rate's slot zero.
        writer.startSession(atSourceTime: sourceTime)
        self.writer = writer
        self.input = input
    }

    func append(_ sample: CMSampleBuffer) throws -> EngineAppendResult {
        lock.lock(); defer { lock.unlock() }
        guard let writer, let input, !markedFinished, !cancelled else { return .refused }
        // The readiness gate must precede every append (see the header note).
        guard writer.status == .writing else {
            return .failed(writer.error.map(String.init(describing:)) ?? "writer status \(writer.status.rawValue)")
        }
        guard input.isReadyForMoreMediaData else { return .refused }
        if input.append(sample) {
            let bytes = CMSampleBufferGetDataBuffer(sample)
                .map { CMBlockBufferGetDataLength($0) } ?? 0
            return .appended(bytes: bytes)
        }
        if writer.status == .failed {
            return .failed(writer.error.map { String(describing: $0) } ?? "append refused")
        }
        // Readiness can wobble between the check and the append: a refused
        // append is re-queued and retried, never dropped.
        return .refused
    }

    func finish(timeout: TimeInterval) -> EngineFinishResult {
        lock.lock()
        guard let writer, let input, !cancelled else {
            lock.unlock()
            return .failed("the writer was cancelled before finalisation")
        }
        if writer.status == .failed || writer.status == .cancelled {
            let message = writer.error.map { String(describing: $0) }
                ?? "writer status \(writer.status.rawValue)"
            lock.unlock()
            return .failed(message)
        }
        if !markedFinished {
            markedFinished = true
            input.markAsFinished()
        }
        lock.unlock()
        let done = DispatchSemaphore(value: 0)
        writer.finishWriting { done.signal() }
        // The inner bound is shorter than the caller's so this side always
        // resolves first; a wedged writer is cancelled here, never awaited
        // forever.
        let innerTimeout = timeout * 0.9
        if done.wait(timeout: .now() + innerTimeout) == .timedOut {
            lock.lock()
            if !cancelled, writer.status == .writing {
                cancelled = true
                writer.cancelWriting()
            }
            lock.unlock()
            return .timedOut
        }
        if writer.status == .completed { return .completed }
        return .failed(writer.error.map { String(describing: $0) }
            ?? "finishWriting ended with status \(writer.status.rawValue)")
    }

    func cancel() {
        lock.lock(); defer { lock.unlock() }
        guard !cancelled else { return }
        if let writer, writer.status == .writing || writer.status == .unknown {
            cancelled = true
            writer.cancelWriting()
        } else {
            cancelled = true
        }
    }
}

// MARK: - error descriptions (printed verbatim by the CLI)

extension StreamRecorder.RecorderError: CustomStringConvertible {
    public var description: String {
        switch self {
        case .alreadyStarted:
            return "the recorder was already started"
        case .notStarted:
            return "the recorder was never started"
        case .alreadyFinished:
            return "the recording was already finished"
        case .writerFailed(let reason):
            return "the writer failed: \(reason)"
        case .noPicturesRecorded:
            return "the recording finished without a single picture"
        case .finishTimedOut:
            return "the writer did not finish within the timeout"
        case .interrupted:
            return "recording interrupted before publication"
        case .destinationExists(let path):
            return "an entry already exists at the destination: \(path)"
        case .verificationFailed(let reason, let retained):
            guard let retained else {
                return "structural verification failed: \(reason); no validated recording remains"
            }
            return "structural verification failed: \(reason); the UNVALIDATED recording was kept at \(retained)"
                + " — it is not verified and must not be trusted as a recording"
        case .publicationFailed(let reason, let retained):
            guard let retained else { return "publication failed: \(reason)" }
            return "publication failed: \(reason); the finished recording was kept at \(retained)"
                + " — it is yours to keep or delete"
        }
    }
}

// MARK: - input/output alias guard

/// Refuses an output that is the input: recording over the stream being read
/// would destroy the input. Same file by inode (stat follows symlinks, so a
/// symlink or hard link to the input is caught), or the literal same path.
/// `input == "-"` (stdin) cannot alias a path and is accepted.
public enum AliasGuard {
    public struct AliasError: Error, Equatable, CustomStringConvertible {
        public let input: String
        public let output: String
        public var description: String {
            "the input and the output are the same file: \(output)"
        }
    }

    public static func check(inputDescriptor: Int32, input: String, output: String) throws {
        var inputStat = stat()
        var outputStat = stat()
        if fstat(inputDescriptor, &inputStat) == 0, stat(output, &outputStat) == 0,
           inputStat.st_dev == outputStat.st_dev, inputStat.st_ino == outputStat.st_ino {
            throw AliasError(input: input, output: output)
        }
    }

    public static func check(input: String, output: String) throws {
        guard input != "-" else { return }
        guard input != output else {
            throw AliasError(input: input, output: output)
        }
        var inputStat = stat()
        var outputStat = stat()
        guard stat(input, &inputStat) == 0, stat(output, &outputStat) == 0 else {
            return // an absent side fails later with the operating system's own diagnostic
        }
        if inputStat.st_dev == outputStat.st_dev && inputStat.st_ino == outputStat.st_ino {
            throw AliasError(input: input, output: output)
        }
    }
}
