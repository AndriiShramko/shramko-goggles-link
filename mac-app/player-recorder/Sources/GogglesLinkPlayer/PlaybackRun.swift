// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// MAC264-C: the run side of playback. A's ReceiveSession is one-thread-at-a-time, so every
// call goes through `SerializedReceiveSession`, which counts only the samples a call
// actually returned: when `feed` throws, the samples it had built are A's diagnostic
// `outcomes.samplesEmitted` and were never delivered. `ChunkReader` reads a file or pipe
// with a short bounded poll so a cancel leaves a blocked pipe promptly without closing a
// descriptor another thread is reading. `PlaybackRun.failures` holds the exit gates.
import CoreMedia
import Darwin
import Foundation
import GogglesLinkPlayback

/// The calls the run needs from the receive session; internal so a test can script a receiver
/// that builds samples and then throws.
protocol ReceiveFeeding: AnyObject {
    func feed(_ chunk: Data) throws -> [ReceiveSample]
    func finish() throws -> [ReceiveSample]
    func abort(reason: String)
    var outcomes: ReceiveOutcomes { get }
}

extension ReceiveSession: ReceiveFeeding {}

public final class SerializedReceiveSession: @unchecked Sendable {
    private let lock = NSLock()
    private let session: any ReceiveFeeding
    private var delivered = 0
    private var failures = 0

    public convenience init(_ session: ReceiveSession) { self.init(feeding: session) }
    init(feeding session: any ReceiveFeeding) { self.session = session }

    /// Samples a call actually returned. A throwing feed contributes nothing.
    public var deliveredSamples: Int { lock.lock(); defer { lock.unlock() }; return delivered }
    public var feedFailures: Int { lock.lock(); defer { lock.unlock() }; return failures }
    public var outcomes: ReceiveOutcomes {
        lock.lock(); defer { lock.unlock() }
        return session.outcomes
    }

    public func feed(_ chunk: Data) throws -> [ReceiveSample] {
        lock.lock(); defer { lock.unlock() }
        do {
            let samples = try session.feed(chunk)
            delivered += samples.count   // never outcomes.samplesEmitted
            return samples
        } catch {
            failures += 1
            throw error
        }
    }

    public func finish() throws -> [ReceiveSample] {
        lock.lock(); defer { lock.unlock() }
        do {
            let samples = try session.finish()
            delivered += samples.count
            return samples
        } catch {
            failures += 1
            throw error
        }
    }

    public func abort(reason: String) {
        lock.lock(); defer { lock.unlock() }
        session.abort(reason: reason)
    }
}

extension ReceiveOutcomes {
    /// True while A is withholding pictures for want of a validated IDR: before the first one,
    /// or after a known loss.
    public var isWaitingForSync: Bool { !syncEstablished || syncRequired }

    /// Pictures A has held back for want of a validated IDR. A files them as lead-in before the
    /// first IDR and as pre-sync after a known loss, so both count; the total only grows.
    public var withheldPictures: Int { leadInPicturesExcluded + preSyncPicturesExcluded }
}

public enum ReadResult: Equatable, Sendable {
    case chunk(Data)
    case endOfFile
    /// No input within the poll window; the caller loops and re-checks its stop flag.
    case waiting
    case cancelled
    case failed(Int32)
}

/// A file or pipe reader with a short bounded poll and an out-of-band cancel. It owns the
/// descriptor: `close()` (or deinit) closes it once. `cancel()` is the cross-thread operation;
/// `close()` belongs to the reading thread and must not overlap a `readChunk()`.
public final class ChunkReader: @unchecked Sendable {
    private let lock = NSLock()
    private let chunkSize: Int
    private let pollMilliseconds: Int32
    private var descriptor: Int32
    private var isCancelled = false

    public init(fileDescriptor: Int32, chunkSize: Int = 1 << 16, pollMilliseconds: Int32 = 50) {
        self.descriptor = fileDescriptor
        self.chunkSize = chunkSize
        self.pollMilliseconds = pollMilliseconds
    }

    public func cancel() { lock.lock(); isCancelled = true; lock.unlock() }

    public func close() {
        lock.lock()
        let fd = descriptor
        descriptor = -1
        isCancelled = true
        lock.unlock()
        if fd >= 0 { Darwin.close(fd) }
    }

    deinit { close() }

    /// Waits up to `milliseconds` for `fd` to hold data or to reach its end. Anonymous pipes,
    /// files and sockets behave the same under select(2) and poll(2), but on macOS poll(2) (and
    /// kqueue) never report the end of a named FIFO whose writer has closed, so a poll-only
    /// reader would wait on it forever. select(2) reports it. A descriptor beyond FD_SETSIZE
    /// cannot be selected on and falls back to poll(2). Returns what the system call returns.
    private static func waitUntilReadable(_ fd: Int32, milliseconds: Int32) -> Int32 {
        guard fd < Int32(FD_SETSIZE) else {
            var entry = pollfd(fd: fd, events: Int16(POLLIN), revents: 0)
            return poll(&entry, 1, milliseconds)
        }
        var readable = fd_set()
        withUnsafeMutableBytes(of: &readable) { raw in
            let words = raw.bindMemory(to: Int32.self)
            words[Int(fd) / 32] |= Int32(bitPattern: UInt32(1) << UInt32(fd % 32))
        }
        var timeout = timeval(tv_sec: Int(milliseconds / 1000),
                              tv_usec: Int32(milliseconds % 1000) * 1000)
        return select(fd + 1, &readable, nil, nil, &timeout)
    }

    public func readChunk() -> ReadResult {
        lock.lock()
        let fd = descriptor
        let cancelled = isCancelled
        lock.unlock()
        guard !cancelled, fd >= 0 else { return .cancelled }

        let ready = Self.waitUntilReadable(fd, milliseconds: pollMilliseconds)
        if ready == 0 { return .waiting }
        if ready < 0 { return errno == EINTR ? .waiting : .failed(errno) }

        var data = Data(count: chunkSize)
        let count = data.withUnsafeMutableBytes { raw in
            Darwin.read(fd, raw.baseAddress, chunkSize)
        }
        if count > 0 {
            data.removeSubrange(count..<data.count)
            return .chunk(data)
        }
        if count == 0 { return .endOfFile }
        if errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR { return .waiting }
        return .failed(errno)
    }
}

/// The exit gates, kept apart from the command so each one can be pinned. Empty means the
/// run may report success; a deliberate cancellation is not a failure.
///
/// Exit contract. A run succeeds only when the whole stream was played to a healthy end:
/// something was delivered and decoded, and the decoder is not still waiting for a validated
/// IDR. Recovery in the middle of a stream (a refused sample, a missed callback, a known
/// loss) is counted and is not a failure, but a stream that ends while the decoder is still
/// waiting leaves its tail undisplayed and fails with its own reason, distinct from the
/// zero-output gate and from a sync-window failure.
public enum PlaybackRun {
    public struct Summary: Sendable {
        public var samplesDelivered: Int
        public var picturesDecoded: Int
        public var inputFailed: Bool
        public var cancelled: Bool
        public var syncWindowExhausted: Bool
        public var end: SelectionEnd
        /// Set when the decoder refused to start (hardware required, no fallback allowed).
        public var decoderUnavailable: String?
        /// Set when the decoder was still waiting for a validated IDR when the run ended.
        public var endedAwaitingIDR: String?
        /// Pictures the receiver rejected because the stream's parameter sets changed
        /// mid-stream. Output cannot resume in that session; a nonzero count is a
        /// latched material failure that survives a later cancellation.
        public var parameterSetChangePictures: Int

        public init(samplesDelivered: Int = 0, picturesDecoded: Int = 0,
                    inputFailed: Bool = false, cancelled: Bool = false,
                    syncWindowExhausted: Bool = false, end: SelectionEnd = .active,
                    decoderUnavailable: String? = nil, endedAwaitingIDR: String? = nil,
                    parameterSetChangePictures: Int = 0) {
            self.samplesDelivered = samplesDelivered
            self.picturesDecoded = picturesDecoded
            self.inputFailed = inputFailed
            self.cancelled = cancelled
            self.syncWindowExhausted = syncWindowExhausted
            self.end = end
            self.decoderUnavailable = decoderUnavailable
            self.endedAwaitingIDR = endedAwaitingIDR
            self.parameterSetChangePictures = parameterSetChangePictures
        }
    }

    /// The run's summary from what the player and the receiver report. `stats` must be read
    /// before `StreamPlayer.stop()`: stopping ends the decoder and hides how it was left.
    public static func summary(delivered: Int, stats: StreamPlayer.Stats, end: SelectionEnd,
                               inputFailed: Bool, cancelled: Bool,
                               parameterSetChangePictures: Int = 0) -> Summary {
        var summary = Summary(samplesDelivered: delivered, picturesDecoded: stats.picturesDecoded,
                              inputFailed: inputFailed, cancelled: cancelled,
                              syncWindowExhausted: stats.syncWindowExhausted, end: end,
                              parameterSetChangePictures: parameterSetChangePictures)
        switch stats.decoder.state {
        case .unavailable(let reason): summary.decoderUnavailable = reason
        case .awaitingValidatedIDR(let reason): summary.endedAwaitingIDR = reason
        case .idle, .active, .stopped: break
        }
        return summary
    }

    public static func failures(_ summary: Summary) -> [String] {
        var failures: [String] = []
        var endFailed = false
        if case .failed = summary.end { endFailed = true }
        // Cancellation explains a run cut short by the interrupt, never a failure that was
        // already latched before the interrupt arrived.
        let cancellationExplainsEnd: Bool
        switch summary.end {
        case .active, .aborted: cancellationExplainsEnd = summary.cancelled
        case .endOfStream, .durationLimitReached, .recordingCutoff, .failed: cancellationExplainsEnd = false
        }
        if summary.inputFailed { failures.append("the input could not be read to the end") }
        if let reason = summary.decoderUnavailable {
            failures.append("the decoder is unavailable, nothing was decoded (\(reason))")
        }
        // A permanent parameter-set change ends output for the session. It is a
        // latched material failure, reported even when a later interrupt cut the run
        // short, and it explains the end so the zero-output gates do not add a
        // secondary reason for samples that were delivered and played before it.
        if summary.parameterSetChangePictures > 0 {
            failures.append("the stream's parameter sets changed: \(summary.parameterSetChangePictures) "
                + "pictures after the change were rejected by the receiver and not played")
        }
        if summary.decoderUnavailable == nil, summary.parameterSetChangePictures == 0,
           !cancellationExplainsEnd {
            if summary.samplesDelivered == 0 {
                failures.append("the run delivered no pictures")
            } else if summary.picturesDecoded == 0 {
                failures.append("the run decoded nothing although samples were delivered")
            }
        }
        var awaitingReported = false
        if summary.syncWindowExhausted {
            failures.append("the sync window ended without a validated IDR")
        } else if let reason = summary.endedAwaitingIDR, summary.picturesDecoded > 0,
                  !cancellationExplainsEnd || endFailed {
            failures.append("the stream ended while the decoder was still waiting for a validated IDR "
                + "(\(reason)); \(summary.picturesDecoded) pictures decoded earlier")
            awaitingReported = true
        }
        let explained = summary.inputFailed || summary.syncWindowExhausted
            || summary.decoderUnavailable != nil || awaitingReported
            || summary.parameterSetChangePictures > 0
        switch summary.end {
        case .failed:
            if !awaitingReported {
                failures.append("the stream ended with synchronization unresolved")
            }
        case .aborted:
            if !explained, !summary.cancelled {
                failures.append("the selection was aborted before its end")
            }
        case .active, .endOfStream, .durationLimitReached, .recordingCutoff: break
        }
        return failures
    }
}
