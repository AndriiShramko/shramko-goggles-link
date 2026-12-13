// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The recorder of issue #264: the record button. It writes the pictures exactly as the
// goggles sent them — AVAssetWriter with no output settings takes the compressed samples
// as they are, so nothing is decoded and nothing is re-encoded and the Mac stays cool.
// It starts at the first key picture it sees, keeps its waiting buffer bounded, gives
// every written picture a timestamp from the stream's frame rate, and finalises the file
// cleanly even when the stream ends mid-recording.
//
// Deliberately self-contained, as the maintainer asked: the player lives in Player.swift.
// r7: the finished recording reaches its destination through DestinationPublisher —
// one atomic system call (link(2)/rename(2)) with fsync around it, and a failed
// publication keeps the finished recording and reports where it was left.
import AVFoundation
import CoreMedia
import Foundation

/// Records the compressed picture stream to an MP4 (or MOV) without re-encoding.
public final class StreamRecorder: @unchecked Sendable {
    public struct Options: Sendable {
        public var fileType: AVFileType = .mp4
        /// The stream clock: the goggles send about 30 pictures a second (issue #264).
        public var framesPerSecond: Double = 30
        /// How much may wait for the writer when the disk stalls; over that, pictures drop.
        public var maxPendingBytes = 32 << 20
        /// r4 (R4-OUTPUT): an existing file at the destination is refused unless the caller
        /// explicitly authorises replacing it. The default never destroys a user's file.
        public var allowOverwrite = false
        public init() {}
    }

    public enum RecorderError: Error, Equatable {
        case alreadyStarted
        case notStarted
        case alreadyFinished
        case writerFailed(String)
        case noParameterSets
        case finishTimedOut
        /// r4 (R4-OUTPUT): the destination already exists and overwriting was not
        /// authorised (`Options.allowOverwrite`, CLI `--overwrite`).
        case destinationExists(String)
        /// r5 (F-3): the recording finished without a finalised movie holding at least
        /// one picture. A recording that produced nothing is a failure, never a success,
        /// and the destination is left exactly as it was.
        case noPicturesRecorded
        /// r7: publishing the finished recording failed (`publication` says why, with
        /// the operating system's own diagnostics) and the finished recording was kept
        /// at `retainedStaging` — a visible, unique sibling file the caller now owns.
        /// `retainedStaging` is nil when there was nothing finished to keep (the
        /// staging file was missing or not a regular file). The destination, including
        /// any symlink and its target, is untouched.
        case publicationFailed(DestinationPublisher.PublicationError, retainedStaging: String?)
    }

    /// What the recorder did with the stream it was offered.
    public struct Stats: Equatable, Sendable {
        public init() {}
        public var picturesWritten = 0
        public var bytesWritten = 0
        /// Pictures seen before the first key picture: nothing recordable yet.
        public var picturesDroppedBeforeKeyPicture = 0
        /// Pictures dropped because the writer could not keep up within its buffer bound.
        public var picturesDroppedForOverflow = 0
        /// Append attempts the writer refused without failing: re-queued, never dropped.
        public var appendRefusals = 0
        /// Pictures that could not be turned into a sample (diagnostic).
        public var buildSkips = 0
        public var picturesDroppedAfterFinish = 0
        /// The stream timestamps of the first and last written picture.
        public var firstPresentationTimeStamp: CMTime?
        public var lastPresentationTimeStamp: CMTime?
        public var finishedAt: Date?
        public var finishError: String?
        /// r7: non-fatal notes from publication (a cleanup or directory-flush step
        /// that failed *after* the destination already held the recording). Never
        /// present when publication itself failed — that is an error, not a note.
        public var publicationWarnings: [String] = []
    }

    public let url: URL
    public let options: Options
    public private(set) var stats = Stats()

    /// r5 (F-3): every recording is staged in this owned sibling file (unique per
    /// recorder) and the destination is touched only by `publishStaging`, after a
    /// successful finalisation that wrote pictures. An authorised overwrite therefore
    /// cannot destroy the existing file when the recording fails or records nothing.
    /// r7: the staged file is published atomically (`DestinationPublisher`); when that
    /// fails, the finished recording is retained under a visible sibling name and the
    /// error reports it (see `retainStaging`).
    private let stagingURL: URL

    private let lock = NSLock()
    private let queue = DispatchQueue(label: "GogglesLinkPlayback.recorder")
    private var writer: AVAssetWriter?
    private var input: AVAssetWriterInput?
    private var formatDescription: CMVideoFormatDescription?
    private var parameterSets = ParameterSets()
    private var started = false
    private var writerFailed: String?
    private var finishRequested = false
    private var markedInputFinished = false
    private var finishSignal: DispatchSemaphore?
    /// All AVAssetWriter calls run on `queue`, except `finishWriting`/`cancelWriting`,
    /// which run here: the writer must not be finalised from its own request queue.
    private let finaliseQueue = DispatchQueue(label: "GogglesLinkPlayback.recorder.finalise")
    /// How long a refused append waits before its retry (the push-source replacement for
    /// the writer's request loop; kept small so finalisation never waits long).
    private let retryBackoff: TimeInterval = 0.02

    /// Pictures offered but not yet handed to the writer, with their stream timestamps.
    private var pending: [(unit: AccessUnit, stamp: CMTime)] = []
    private var pendingBytes = 0
    /// Stream order of every picture offered since the first key picture, so a dropped
    /// picture leaves a hole in the timeline instead of silently shifting the video.
    private var pictureOrder = 0

    public init(url: URL, options: Options = Options()) {
        self.url = url
        self.options = options
        self.stagingURL = url.deletingLastPathComponent().appendingPathComponent(
            ".\(url.lastPathComponent).gl-player-partial-\(UUID().uuidString)")
    }

    /// Marks the recorder ready; the writer itself is created on `queue` when the first
    /// key picture arrives (a file with no picture is not a movie, and starting one anyway
    /// leaves a broken half file on disk).
    ///
    /// r4 (R4-OUTPUT): an existing file at the destination is refused up front unless
    /// `options.allowOverwrite` is set. The default contract: starting a recording never
    /// silently destroys an existing user file.
    /// r5 (F-5): "existing" includes a dangling symlink at the destination — the
    /// recorder must never write through one (the r4 check followed the link, so a
    /// dangling link passed as "not there" and the run wrote its target into existence).
    public func start() throws {
        lock.lock(); defer { lock.unlock() }
        guard !started else { throw RecorderError.alreadyStarted }
        if !options.allowOverwrite, Self.destinationOccupied(url) {
            throw RecorderError.destinationExists(url.path)
        }
        started = true
    }

    /// r5 (F-5): anything at the destination counts as occupied — a file, a directory,
    /// a live symlink, or a dangling symlink, which `FileManager.fileExists` reports as
    /// "not there" because it follows the link. `attributesOfItem` does not follow
    /// symlinks (lstat), so it sees every case.
    private static func destinationOccupied(_ url: URL) -> Bool {
        if FileManager.default.fileExists(atPath: url.path) { return true }
        return (try? FileManager.default.attributesOfItem(atPath: url.path)) != nil
    }

    /// r5 (F-3): removes the staged file this recorder owns. It is the only file the
    /// recorder ever deletes: the destination (a user file, a symlink's target) is
    /// touched exclusively by `publishStaging` on a successful finalisation. A failed
    /// publication of a *finished* recording does not delete it either — r7 keeps it
    /// (see `retainStaging`).
    private func discardStaging() {
        try? FileManager.default.removeItem(at: stagingURL)
    }

    /// r7: keeps a finished recording that could not be published. The hidden
    /// staging name becomes a visible, unique sibling file
    /// (`<stem>.unpublished-<id>.<ext>`) so the user can find, keep or delete it;
    /// if even that rename fails (e.g. a read-only directory), the staging file
    /// itself stays where it is and is reported instead. Returns nil when there is
    /// nothing finished to keep. The recorder never reuses or removes a retained
    /// file afterwards — after retention, cleanup is the caller's responsibility,
    /// and every retention is reported in the thrown error, never silent.
    private func retainStaging() -> String? {
        let fm = FileManager.default
        guard ((try? fm.attributesOfItem(atPath: stagingURL.path))?[.type] as? FileAttributeType)
            == .typeRegular else { return nil }
        let extensionName = url.pathExtension.isEmpty ? "" : ".\(url.pathExtension)"
        let stem = url.deletingPathExtension().lastPathComponent
        let retained = url.deletingLastPathComponent().appendingPathComponent(
            "\(stem).unpublished-\(UUID().uuidString.prefix(8))\(extensionName)")
        do {
            try fm.moveItem(at: stagingURL, to: retained)
            return retained.path
        } catch {
            return stagingURL.path
        }
    }

    /// r7: the staged movie becomes the destination through `DestinationPublisher`
    /// — one atomic system call (link(2) create-only, or rename(2) under an
    /// authorised overwrite), with the durability steps around it. Without
    /// authorisation an entry that exists or appears (file, symlink live or
    /// dangling, directory) is refused and left untouched; with authorisation a
    /// symlink is replaced as a link, a directory is refused, and the destination
    /// is never absent. When publication of a finished recording fails, the
    /// recording is retained and the error says where it was kept.
    private func publishStaging() throws {
        let mode: DestinationPublisher.Mode = options.allowOverwrite ? .overwrite : .createOnly
        do {
            let publication = try DestinationPublisher.publish(
                staging: stagingURL, to: url, mode: mode)
            if !publication.warnings.isEmpty {
                lock.lock()
                stats.publicationWarnings.append(contentsOf: publication.warnings)
                lock.unlock()
            }
        } catch let error as DestinationPublisher.PublicationError {
            throw RecorderError.publicationFailed(error, retainedStaging: retainStaging())
        } catch {
            // The publisher only throws PublicationError today; if that ever changes,
            // a finished recording must still be retained rather than dropped.
            let wrapped = DestinationPublisher.PublicationError.failed(String(describing: error))
            throw RecorderError.publicationFailed(wrapped, retainedStaging: retainStaging())
        }
    }

    /// Offers one picture from the parser. Returns false when the picture was dropped (the
    /// reason is in `stats`); never throws for stream content, only `start`/`finish` do.
    @discardableResult
    public func ingest(_ unit: AccessUnit) -> Bool {
        lock.lock(); defer { lock.unlock() }
        for nal in unit.nalUnits { parameterSets.update(with: nal) }
        guard started, !finishRequested else {
            stats.picturesDroppedAfterFinish += unit.hasPicture ? 1 : 0
            return false
        }
        guard unit.hasPicture else { return false }

        if input == nil {
            // Nothing is recordable before the first key picture: the file needs a format
            // description, and a recording that starts on a half-reference frame would
            // begin with garbage anyway.
            guard unit.isIDR, parameterSets.isComplete else {
                stats.picturesDroppedBeforeKeyPicture += 1
                return false
            }
            beginSession(with: unit)
        }

        if let failure = writerFailed { return false }

        // Bounded waiting: over the bound the incoming picture is dropped and counted
        // (`picturesDroppedForOverflow`); the pictures already queued are kept, so it is the
        // newest picture that is lost, not the oldest.
        let cost = unit.byteCount
        if pendingBytes + cost > options.maxPendingBytes {
            stats.picturesDroppedForOverflow += 1
            return false
        }

        // The stream clock: picture order in the stream, not arrival, so the file's timeline
        // matches what the goggles sent even when a picture was dropped.
        let stamp = CMTime(
            value: CMTimeValue(pictureOrder),
            timescale: CMTimeScale(options.framesPerSecond))
        pictureOrder += 1
        pending.append((unit, stamp))
        pendingBytes += cost
        schedulePump()
        return true
    }

    /// Finalises the file: the movie header is written and the file becomes playable.
    /// Throws when the writer failed or did not come back within `timeout` seconds.
    ///
    /// The end of a push-style recording follows the AVAssetWriterInput contract
    /// (AVAssetWriterInput.h): every waiting picture is appended first, and only when the
    /// pipeline has no more data is the input marked finished — from the very queue the
    /// writer calls the request block on. `finishWriting` itself is called from a separate
    /// queue: calling it from the request queue wedges the writer, which then never
    /// invokes the completion handler (observed as a 20 s stall with the writer healthy).
    public func finish(timeout: TimeInterval = 15) throws {
        lock.lock()
        guard started else { lock.unlock(); throw RecorderError.notStarted }
        guard !finishRequested else { lock.unlock(); throw RecorderError.alreadyFinished }
        finishRequested = true
        // The decision "was there ever a session" is made from `input`, which is set
        // synchronously by the ingest that saw the first key picture. `writer` is created
        // later on the queue; keying off it here would let a fast caller discard a
        // recording whose writer simply had not been scheduled yet (observed: finish
        // returned an empty success and removed the file).
        guard input != nil else {
            lock.unlock()
            // r5 (F-3): with no session there is nothing to finalise. The destination is
            // never touched — an explicitly authorised overwrite must not destroy an
            // existing file when the recording produced zero pictures — and a recording
            // that wrote nothing is reported as a failure, not a success (the r4
            // contract returned silently here and the CLI exited 0).
            discardStaging()
            throw RecorderError.noPicturesRecorded
        }
        if let failure = writerFailed {
            lock.unlock()
            discardStaging()
            throw RecorderError.writerFailed(failure)
        }
        let done = DispatchSemaphore(value: 0)
        finishSignal = done
        // The lock is given up here on purpose: the pump has to be free to drain the
        // waiting pictures while this thread waits, or the recording can never end.
        lock.unlock()
        queue.async { [weak self] in self?.pump() }

        if done.wait(timeout: .now() + timeout) == .success {
            lock.lock()
            finishSignal = nil
            let failure = writerFailed
            let status = writer?.status
            let failureDescription = writer?.error.map { String(describing: $0) }
            let written = stats.picturesWritten
            lock.unlock()
            if let failure {
                discardStaging()
                throw RecorderError.writerFailed(failure)
            }
            if status == .failed {
                discardStaging()
                throw RecorderError.writerFailed(failureDescription ?? "finishWriting failed")
            }
            // r5 (F-3): only a finalised movie that actually holds pictures reaches the
            // destination; a zero-picture finish is a failure and its staging file goes.
            guard written > 0 else {
                discardStaging()
                throw RecorderError.noPicturesRecorded
            }
            // r7: publication is atomic and self-contained — on failure it retains
            // the finished recording and reports where it was kept (the destination
            // itself stays untouched). Nothing is discarded here: a refused
            // publication must not destroy the only copy of a finished recording,
            // and the retained file is reported, never silent.
            try publishStaging()
            return
        }
        // Timed out: name the writer's own failure when that is the cause, and never
        // leave the file half-open on disk.
        lock.lock()
        let failure = writerFailed
        let captured = writer
        lock.unlock()
        finaliseQueue.async { [weak self] in
            captured?.cancelWriting()
            // r5 (F-3): cancel first, then remove the staged file — both on this queue,
            // so the writer is done with the file before it disappears.
            self?.discardStaging()
        }
        if let failure { throw RecorderError.writerFailed(failure) }
        throw RecorderError.finishTimedOut
    }

    /// Cancels a recording that cannot end cleanly; the staged file is removed. The
    /// destination is never touched on abort (r5, F-3): a pre-existing user file, an
    /// authorised overwrite target or a symlink's target all survive an abort.
    public func abort() {
        lock.lock(); defer { lock.unlock() }
        guard started, !finishRequested else { return }
        finishRequested = true
        markedInputFinished = true
        let captured = writer
        finaliseQueue.async { [weak self] in
            captured?.cancelWriting()
            self?.discardStaging()
        }
    }

    // MARK: writer plumbing

    /// Sets up the writer input from the first key picture's parameter sets and starts the
    /// session on the timeline of that first picture.
    private func beginSession(with unit: AccessUnit) {
        let sps = unit.spsUnits.map { $0.bytes }
        let pps = unit.ppsUnits.map { $0.bytes }
        do {
            formatDescription = try SampleBuilder.formatDescription(sps: sps, pps: pps)
        } catch {
            guard let sps = parameterSets.latestSPS, let pps = parameterSets.latestPPS else {
                writerFailed = "no parameter sets: \(error)"
                return
            }
            do {
                formatDescription = try SampleBuilder.formatDescription(sps: [sps], pps: [pps])
            } catch {
                writerFailed = "format description: \(error)"
                return
            }
        }
        guard let format = formatDescription else { return }
        // No output settings: the samples are written as they are. That is the
        // no-re-encoding promise of issue #264, and it is what keeps the CPU near idle.
        // The hint tells the writer the track's format before the first sample.
        let input = AVAssetWriterInput(mediaType: .video, outputSettings: nil, sourceFormatHint: format)
        input.expectsMediaDataInRealTime = false
        self.input = input
        // The writer itself is only touched on `queue`, in submission order.
        queue.async { [weak self] in
            guard let self else { return }
            self.lock.lock()
            do {
                // r5 (F-3): the writer writes into the owned sibling staging file; the
                // destination itself is only touched by `publishStaging` after a
                // successful finalisation that wrote pictures (the r4 pre-removal of an
                // authorised overwrite target is gone — nothing is deleted up front).
                let writer = try AVAssetWriter(outputURL: self.stagingURL, fileType: self.options.fileType)
                self.writer = writer
                if !writer.canAdd(input) {
                    self.writerFailed = "AVAssetWriter refused the passthrough input"
                    self.lock.unlock()
                    return
                }
                writer.add(input)
                writer.startWriting()
                writer.startSession(atSourceTime: .zero)
            } catch {
                self.writerFailed = "AVAssetWriter init failed: \(error)"
                self.lock.unlock()
                return
            }
            self.lock.unlock()
            // No requestMediaDataWhenReady: this is a push-style source, and the writer's
            // request loop spins at full tilt against an idle push source (profiled:
            // AVAssetWriterInputMediaDataRequester consumed a whole core for ten
            // minutes). Appending directly on the arrival queue, with a retry backoff
            // when the writer refuses, is the header's own recommendation for this
            // source kind, and leaves nothing spinning between pictures.
            self.pump()
        }
    }

    /// The writer's own loop: hands it every waiting picture while it is ready for more.
    /// When the pipeline has asked for the end of the recording and nothing is waiting,
    /// the input is marked finished (on this, the request queue, as the contract asks) and
    /// the writer finalises from a queue of its own.
    private func pump() {
        lock.lock(); defer { lock.unlock() }
        guard let input, !markedInputFinished else { return }
        while writerFailed == nil, !pending.isEmpty {
            guard input.isReadyForMoreMediaData else { break }
            let next = pending.removeFirst()
            pendingBytes -= next.unit.byteCount
            guard let avcc = SampleBuilder.avccData(from: next.unit), let format = formatDescription else {
                stats.buildSkips += 1
                continue
            }
            do {
                let sample = try SampleBuilder.sampleBuffer(
                    avcc: avcc, format: format,
                    presentationTimeStamp: next.stamp,
                    duration: CMTime(value: 1, timescale: CMTimeScale(options.framesPerSecond)))
                if input.append(sample) {
                    stats.picturesWritten += 1
                    stats.bytesWritten += avcc.count
                    if stats.firstPresentationTimeStamp == nil {
                        stats.firstPresentationTimeStamp = next.stamp
                    }
                    stats.lastPresentationTimeStamp = next.stamp
                } else if let writer, writer.status == .failed {
                    writerFailed = writer.error.map { String(describing: $0) } ?? "append refused"
                    return
                } else {
                    // The writer said "not yet" without failing (its readiness signal can
                    // wobble between the check and the append). The picture goes back to
                    // the front of the queue and a short backoff retries it — a refused
                    // append is never a dropped picture.
                    stats.appendRefusals += 1
                    pending.insert(next, at: 0)
                    pendingBytes += next.unit.byteCount
                    queue.asyncAfter(deadline: .now() + retryBackoff) { [weak self] in
                        self?.pump()
                    }
                    return
                }
            } catch {
                // One undecodable-to-MP4 unit is skipped; the recording continues.
                stats.buildSkips += 1
                continue
            }
        }
        if finishRequested, !pending.isEmpty, writerFailed == nil {
            // End of stream with the writer not ready: nothing else will drive the
            // drain now (there is no request loop any more), so this pump re-arms itself
            // until the writer takes the pictures or the finish timeout cancels.
            queue.asyncAfter(deadline: .now() + retryBackoff) { [weak self] in
                self?.pump()
            }
            return
        }
        guard finishRequested, pending.isEmpty, let writer, let done = finishSignal else { return }
        markedInputFinished = true
        input.markAsFinished()
        finaliseQueue.async { [weak self] in
            guard let self else { return }
            writer.finishWriting {
                done.signal()
                self.lock.lock()
                self.stats.finishedAt = Date()
                if writer.status == .failed {
                    self.stats.finishError = writer.error.map { String(describing: $0) } ?? "unknown"
                }
                self.lock.unlock()
            }
        }
    }

    /// Wakes the writer loop when a picture starts waiting.
    private func schedulePump() {
        guard let input else { return }
        queue.async { [weak self] in
            self?.pump()
            _ = input.isReadyForMoreMediaData   // no-op keeps the request alive in debug
        }
    }
}

// r7: the CLI and any caller print these messages verbatim, so every failure says
// what happened, where, and — for a retained recording — which file to keep.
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
        case .noParameterSets:
            return "the stream carried no parameter sets"
        case .finishTimedOut:
            return "the writer did not finish within the timeout"
        case .destinationExists(let path):
            return "an entry already exists at the destination: \(path)"
        case .noPicturesRecorded:
            return "the recording finished without a single picture"
        case .publicationFailed(let reason, let retained):
            guard let retained else { return "publication failed: \(reason)" }
            return "publication failed: \(reason); the finished recording was kept at \(retained) — it is yours to keep or delete"
        }
    }
}
