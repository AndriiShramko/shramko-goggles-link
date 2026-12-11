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
        public init() {}
    }

    public enum RecorderError: Error, Equatable {
        case alreadyStarted
        case notStarted
        case alreadyFinished
        case writerFailed(String)
        case noParameterSets
        case finishTimedOut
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
        public var picturesDroppedAfterFinish = 0
        /// The stream timestamps of the first and last written picture.
        public var firstPresentationTimeStamp: CMTime?
        public var lastPresentationTimeStamp: CMTime?
        public var finishedAt: Date?
        public var finishError: String?
    }

    public let url: URL
    public let options: Options
    public private(set) var stats = Stats()

    private let lock = NSLock()
    private let queue = DispatchQueue(label: "GogglesLinkPlayback.recorder")
    private var writer: AVAssetWriter?
    private var input: AVAssetWriterInput?
    private var formatDescription: CMVideoFormatDescription?
    private var parameterSets = ParameterSets()
    private var started = false
    private var writerFailed: String?
    private var finished = false

    /// Pictures offered but not yet handed to the writer, with their stream timestamps.
    private var pending: [(unit: AccessUnit, stamp: CMTime)] = []
    private var pendingBytes = 0
    /// Stream order of every picture offered since the first key picture, so a dropped
    /// picture leaves a hole in the timeline instead of silently shifting the video.
    private var pictureOrder = 0

    public init(url: URL, options: Options = Options()) {
        self.url = url
        self.options = options
    }

    /// Marks the recorder ready; the writer itself is created on `queue` when the first
    /// key picture arrives (a file with no picture is not a movie, and starting one anyway
    /// leaves a broken half file on disk).
    public func start() throws {
        lock.lock(); defer { lock.unlock() }
        guard !started else { throw RecorderError.alreadyStarted }
        started = true
    }

    /// Offers one picture from the parser. Returns false when the picture was dropped (the
    /// reason is in `stats`); never throws for stream content, only `start`/`finish` do.
    @discardableResult
    public func ingest(_ unit: AccessUnit) -> Bool {
        lock.lock(); defer { lock.unlock() }
        guard started, !finished else {
            stats.picturesDroppedAfterFinish += unit.hasPicture ? 1 : 0
            return false
        }
        for nal in unit.nalUnits { parameterSets.update(with: nal) }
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

        // Bounded waiting: over the bound the freshest pictures win and the rest is counted.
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
    public func finish(timeout: TimeInterval = 15) throws {
        lock.lock(); defer { lock.unlock() }
        guard started else { throw RecorderError.notStarted }
        guard !finished else { throw RecorderError.alreadyFinished }
        finished = true
        guard let writer, let input else {
            // No picture ever arrived: no track, so no movie; leave no half file behind.
            try? FileManager.default.removeItem(at: url)
            return
        }
        let done = DispatchSemaphore(value: 0)
        queue.async { [weak self] in
            input.markAsFinished()
            writer.finishWriting {
                done.signal()
                guard let self else { return }
                self.lock.lock()
                self.stats.finishedAt = Date()
                if writer.status == .failed {
                    self.stats.finishError = writer.error.map { String(describing: $0) } ?? "unknown"
                }
                self.lock.unlock()
            }
        }
        guard done.wait(timeout: .now() + timeout) == .success else {
            queue.async { [weak writer] in writer?.cancelWriting() }
            throw RecorderError.finishTimedOut
        }
        if let failure = writerFailed { throw RecorderError.writerFailed(failure) }
        if writer.status == .failed {
            throw RecorderError.writerFailed(
                writer.error.map { String(describing: $0) } ?? "finishWriting failed")
        }
    }

    /// Cancels a recording that cannot end cleanly; the file is removed.
    public func abort() {
        lock.lock(); defer { lock.unlock() }
        guard started, !finished else { return }
        finished = true
        queue.async { [weak self] in
            self?.writer?.cancelWriting()
        }
        try? FileManager.default.removeItem(at: url)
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
        input.expectsMediaDataInRealTime = true
        self.input = input
        // The writer itself is only touched on `queue`, in submission order.
        queue.async { [weak self] in
            guard let self else { return }
            self.lock.lock()
            do {
                try? FileManager.default.removeItem(at: self.url)
                let writer = try AVAssetWriter(outputURL: self.url, fileType: self.options.fileType)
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
            input.requestMediaDataWhenReady(on: self.queue) { [weak self] in
                self?.pump()
            }
            self.pump()
        }
    }

    /// The writer's own loop: hands it every waiting picture while it is ready for more.
    private func pump() {
        lock.lock(); defer { lock.unlock() }
        guard let input, !finished else { return }
        while input.isReadyForMoreMediaData, !pending.isEmpty {
            let next = pending.removeFirst()
            pendingBytes -= next.unit.byteCount
            guard let avcc = SampleBuilder.avccData(from: next.unit), let format = formatDescription else {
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
                    writerFailed = writer.error.map { String(describing: $0) } ?? "append failed"
                    return
                }
            } catch {
                // One undecodable-to-MP4 unit is skipped; the recording continues.
                continue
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
