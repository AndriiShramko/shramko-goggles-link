// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// MAC-PIPELINE: the integrated receive pipeline. One supervised transport source (a file, a
// pipe, or the USB/RNDIS bridge) feeds the reviewed receive library; the supported samples
// fan out to playback (VideoToolbox) and recording (AVFoundation) independently and
// simultaneously. Every component keeps its reviewed contract and bounds:
//
//   * Playback uses its own ReceiveSession (via SerializedReceiveSession) + StreamPlayer +
//     the shared PlaybackBatchDriver. Recording uses StreamRecorder, which owns its own
//     ReceiveSession. The two sessions parse the same bytes deterministically; this is the
//     components' established composition (gl-player and gl-record each own a session).
//     A shared-session fan-out would require changing the recorder's accepted public API
//     and re-implementing its batch-loss accounting in the integration layer, so the second
//     parse is the deliberate, contract-preserving choice; its cost is measured in
//     PERFORMANCE.md. See ARCHITECTURE.md (fan-out) for the decision and the alternative.
//   * The read loop runs on one serial queue (the receiver's one-thread-at-a-time contract).
//     Recording is fed before paced playback so a slow display never delays the writer.
//   * Backpressure is bounded everywhere: the bridge transfer queue sheds oldest, the
//     player's display queue sheds oldest, the recorder's pending queue latches a loss.
//   * A material stream failure (parameter-set change, sync-window exhaustion, receiver
//     failure) stops both paths and latches a reason that survives cancellation. A
//     decoder-only failure (hardware refused) stops playback but recording continues.
//   * Cancellation aborts the receiver, discards the recording (nothing published), stops
//     the player and reaps the bridge. Natural end finalises and verifies the recording.
import AVFoundation
import CoreMedia
import Foundation
import Darwin
import GogglesLinkPlayback
import GogglesLinkPlayer
import GogglesLinkRecorder

public final class ReceivePipeline: @unchecked Sendable {
    public struct Configuration: Sendable {
        public var timing: ReceiveTimingPolicy
        public var playbackEnabled: Bool
        public var recordingURL: URL?
        public var recordingFileType: AVFileType
        public var recorderOptions: StreamRecorder.Options
        public var parserLimits: ParserLimits
        public var allowSoftwareFallback: Bool
        /// Real-time pacing for live playback; false measures offline throughput.
        public var pacePlayback: Bool
        public var playerBudget: StreamPlayer.Budget
        /// Optional raw Annex-B evidence capture: the exact bytes fed to the receiver are
        /// teed to this file (create-only), for independent ffprobe/VUI inspection.
        public var rawCaptureURL: URL?
        /// Initial-acquisition deadline (seconds, monotonic wall clock). A PROVISIONAL,
        /// configurable integration policy — NOT a verified DJI GOP characteristic. The
        /// wait for the first validated IDR is bounded by this, independent of nominal FPS
        /// or picture counts, and fires even when no data arrives. Distinct from the
        /// player's established-stream recovery window (unchanged).
        public var acquisitionTimeout: TimeInterval

        public init(timing: ReceiveTimingPolicy, playbackEnabled: Bool = true,
                    recordingURL: URL? = nil, recordingFileType: AVFileType = .mp4,
                    recorderOptions: StreamRecorder.Options = StreamRecorder.Options(),
                    parserLimits: ParserLimits = .default, allowSoftwareFallback: Bool = false,
                    pacePlayback: Bool = true, playerBudget: StreamPlayer.Budget = StreamPlayer.Budget(),
                    rawCaptureURL: URL? = nil, acquisitionTimeout: TimeInterval = 60.0) {
            self.timing = timing
            self.playbackEnabled = playbackEnabled
            self.recordingURL = recordingURL
            self.recordingFileType = recordingFileType
            self.recorderOptions = recorderOptions
            self.parserLimits = parserLimits
            self.allowSoftwareFallback = allowSoftwareFallback
            self.pacePlayback = pacePlayback
            self.playerBudget = playerBudget
            self.rawCaptureURL = rawCaptureURL
            self.acquisitionTimeout = acquisitionTimeout
        }
    }

    public enum Source: Sendable {
        case file(URL)
        case standardInput
        case usbBridge(UsbBridgeConfiguration)
    }

    public enum PipelineError: Error, CustomStringConvertible {
        case cannotOpenInput(String)
        case recorderStart(String)
        case alreadyStarted
        public var description: String {
            switch self {
            case .cannotOpenInput(let detail): return "cannot open the input: \(detail)"
            case .recorderStart(let detail): return "the recorder could not start: \(detail)"
            case .alreadyStarted: return "the pipeline is already started"
            }
        }
    }

    private let configuration: Configuration
    private let source: Source
    private let display: any DisplaySink
    private let scheduler: StreamPlayer.Scheduler
    private let onEvent: @Sendable (ReceiveEvent) -> Void

    private let lock = NSLock()
    private var state = ReceiveSnapshot()
    private var started = false
    private var cancelled = false
    private var gracefulStopRequested = false
    private var recordingFinishRequested = false
    private var streamFailure: String?

    private let queue = DispatchQueue(label: "GogglesLinkReceive.pipeline", qos: .userInitiated)
    private var player: StreamPlayer?
    private var playbackSession: SerializedReceiveSession?
    private var driver: PlaybackBatchDriver?
    private var pacing: StreamPacing?
    private var recorder: StreamRecorder?
    private var playbackActive = false
    private var recordingActive = false
    private var bridge: UsbBridgeProcess?
    private var bridgeQueue: UnitTransferQueue?
    private var reader: ChunkReader?
    private var bridgeEvents: [BridgeEvent] = []
    private var rawCaptureHandle: FileHandle?

    // Automatic timing resolution (loop-thread state). For `.automatic`, consumers are created
    // only once the stream's own VUI timing evidence resolves an explicit rate; until then the
    // read loop probes and buffers a bounded lead-in. For `.nominal`/`.explicit` the rate is
    // resolved up front and these stay nil/empty.
    private var resolvedTiming: ReceiveTiming?
    private var timingProbe: StreamTimingProbe?
    private var timingLeadIn = Data()
    private var timingLeadInShedBytes = 0
    private let timingLeadInBound = 8 << 20
    private var timingResolutionFailed: String?

    public init(configuration: Configuration, source: Source,
                display: any DisplaySink,
                scheduler: @escaping StreamPlayer.Scheduler = StreamPlayer.mainQueueScheduler,
                onEvent: @escaping @Sendable (ReceiveEvent) -> Void) {
        self.configuration = configuration
        self.source = source
        self.display = display
        self.scheduler = scheduler
        self.onEvent = onEvent
        if let timing = Self.resolve(configuration.timing) {
            resolvedTiming = timing
            state.rate = timing.rate
            state.rateSource = timing.source
        }
    }

    /// Resolves an explicit timing choice to a concrete rate; `.automatic` needs the stream's
    /// VUI evidence and returns nil here (resolved later in the read loop).
    private static func resolve(_ policy: ReceiveTimingPolicy) -> ReceiveTiming? {
        switch policy {
        case .nominal: return .nominal
        case .explicit(let rate): return .override(rate)
        case .automatic: return nil
        }
    }

    public var snapshot: ReceiveSnapshot {
        lock.lock(); defer { lock.unlock() }
        return state
    }

    // MARK: lifecycle

    public func start() throws {
        lock.lock()
        guard !started else { lock.unlock(); throw PipelineError.alreadyStarted }
        started = true
        state.state = .starting
        lock.unlock()
        emit(.state(.starting, detail: nil))

        // Consumers (recorder + player/session/driver). For an explicit timing choice the rate
        // is known now, so they start up front (the recorder refuses an occupied destination).
        // For `.automatic` the rate is not yet known: consumers are deferred until the read
        // loop resolves the stream's own VUI timing (startConsumers is called there).
        if let timing = resolvedTiming {
            do { try startConsumers(timing) }
            catch {
                let pe = PipelineError.recorderStart(String(describing: error))
                failStartup(pe)
                throw pe
            }
        } else {
            timingProbe = StreamTimingProbe()
        }

        // The source reader.
        switch source {
        case .file(let url):
            let fd = open(url.path, O_RDONLY)
            guard fd >= 0 else {
                failStartup(PipelineError.cannotOpenInput("\(url.path) (errno \(errno))"))
                throw PipelineError.cannotOpenInput("\(url.path) (errno \(errno))")
            }
            reader = ChunkReader(fileDescriptor: fd)
        case .standardInput:
            reader = ChunkReader(fileDescriptor: dup(STDIN_FILENO))
        case .usbBridge(let config):
            let bq = UnitTransferQueue()
            bridgeQueue = bq
            let bridge = UsbBridgeProcess(configuration: config, queue: bq,
                onEvent: { [weak self] event in self?.noteBridgeEvent(event) },
                onEnd: { [weak self] code in self?.noteBridgeEnd(code) })
            do { try bridge.start() } catch {
                failStartup(PipelineError.cannotOpenInput(String(describing: error)))
                throw PipelineError.cannotOpenInput(String(describing: error))
            }
            self.bridge = bridge
        }

        // Raw Annex-B evidence capture (create-only; never overwrites an existing file).
        if let rawURL = configuration.rawCaptureURL {
            if FileManager.default.fileExists(atPath: rawURL.path) {
                failStartup(PipelineError.cannotOpenInput("raw capture path already exists: \(rawURL.path)"))
                throw PipelineError.cannotOpenInput("raw capture path already exists: \(rawURL.path)")
            }
            FileManager.default.createFile(atPath: rawURL.path, contents: Data())
            rawCaptureHandle = try? FileHandle(forWritingTo: rawURL)
        }

        setState(.waitingVideo)
        queue.async { [weak self] in self?.runLoop() }
    }

    /// Creates the recording and playback consumers with a resolved explicit rate. Called up
    /// front for `.nominal`/`.explicit`, and from the read loop once `.automatic` resolves the
    /// stream's VUI timing. The recorder refuses an occupied destination here (startup failure).
    private func startConsumers(_ timing: ReceiveTiming) throws {
        resolvedTiming = timing
        lock.lock(); state.rate = timing.rate; state.rateSource = timing.source; lock.unlock()

        // Recording: start the recorder (it refuses an occupied destination).
        if let url = configuration.recordingURL {
            var options = configuration.recorderOptions
            options.fileType = configuration.recordingFileType
            options.parserLimits = configuration.parserLimits
            let rec = StreamRecorder(url: url, rate: timing.rate, options: options)
            // Throws on an occupied destination; nothing is assigned before start() succeeds,
            // so a failure leaves no partial consumer. The caller reports it (start() fails
            // startup; mid-loop resolution latches a stream failure and finalises once).
            try rec.start()
            recorder = rec
            recordingActive = true
            lock.lock(); state.recordingActive = true; lock.unlock()
        }

        // Playback: the player, its session and the shared batch driver.
        if configuration.playbackEnabled {
            var decoderConfig = H264SampleDecoder.Configuration()
            decoderConfig.allowSoftwareFallback = configuration.allowSoftwareFallback
            let p = StreamPlayer(display: display,
                                 decoder: H264SampleDecoder(configuration: decoderConfig),
                                 budget: configuration.playerBudget, scheduler: scheduler)
            p.start()
            player = p
            playbackSession = SerializedReceiveSession(
                ReceiveSession(rate: timing.rate, limits: configuration.parserLimits))
            driver = PlaybackBatchDriver(player: p, rate: timing.rate, managesAcquisition: true)
            pacing = StreamPacing()
            playbackActive = true
        }
    }

    private func failStartup(_ error: PipelineError) {
        lock.lock()
        state.state = .failed
        state.failureReason = error.description
        let reason = error.description
        lock.unlock()
        recorder?.abort()
        recorder = nil
        recordingActive = false
        player?.stop()
        player = nil
        playbackActive = false
        emit(.error(code: "startup", text: reason))
        emit(.state(.failed, detail: reason))
        emit(.exit(code: 1))
    }

    /// Cancels the whole run: nothing is published, the bridge is reaped, the player stops.
    /// This is the destructive path (the app's Cancel, or a failure cleanup).
    public func cancel() {
        lock.lock()
        guard started, !cancelled else { lock.unlock(); return }
        cancelled = true
        lock.unlock()
        reader?.cancel()
        bridge?.cancel()
    }

    /// The normal Stop: end the stream cleanly — finalise and publish the recording (or
    /// its validated prefix), finish the playback tail, stop the player, reap the bridge.
    /// Distinct from `cancel()`, which discards the recording. A latched material failure
    /// still reports itself; a graceful stop of a healthy run is exit 0.
    public func stop() {
        lock.lock()
        guard started, !cancelled, !gracefulStopRequested else { lock.unlock(); return }
        gracefulStopRequested = true
        lock.unlock()
        reader?.cancel()
        bridge?.cancel()
    }

    /// Finalises the recording while playback continues (the app's "stop recording" action).
    public func finishRecording() {
        lock.lock(); recordingFinishRequested = true; lock.unlock()
    }

    // MARK: the read loop (one serial context)

    private func runLoop() {
        driver?.beginJoin()
        var reachedEnd = false
        var inputFailed = false
        var batchCounter = 0
        acquisitionStart = DispatchTime.now()
        if configuration.playbackEnabled || recordingActive {
            setState(.waitingForVideo)
        }
        let play: (ReceiveSample) -> Bool = { [weak self] sample in
            guard let self, let player = self.player else { return false }
            guard player.ingest(sample) else { return false }
            if self.configuration.pacePlayback, let pacing = self.pacing {
                let pts = CMSampleBufferGetPresentationTimeStamp(sample.sample)
                return pacing.wait(for: pts, cancelled: { self.isStopRequested })
            }
            return true
        }

        readLoop: while !isStopRequested {
            // Acquisition deadline: a monotonic wall-clock bound checked every iteration
            // (including idle .waiting turns), so it fires even when no pictures or
            // transport data arrive. Independent of nominal FPS and picture counts.
            if !videoAcquired, let start = acquisitionStart {
                let elapsed = Double(DispatchTime.now().uptimeNanoseconds - start.uptimeNanoseconds) / 1_000_000_000
                if elapsed >= configuration.acquisitionTimeout {
                    acquisitionTimedOut = true
                    if timingProbe != nil {
                        latchStreamFailure("the stream's timing could not be determined within "
                            + "\(Int(configuration.acquisitionTimeout)) s (no usable SPS/VUI timing); "
                            + "an explicit rate (--fps) is required")
                    } else {
                        latchStreamFailure("no video acquired within \(Int(configuration.acquisitionTimeout)) s "
                            + "(no validated IDR arrived)")
                    }
                    break readLoop
                }
            }
            if shouldFinishRecording() { finalizeRecording(); }
            let chunk = readChunk()
            switch chunk {
            case .chunk(var data):
                noteArrival(bytes: data.count)
                try? rawCaptureHandle?.write(contentsOf: data)
                // Automatic timing resolution: probe the stream's own SPS/VUI and buffer a
                // bounded lead-in until an explicit rate is resolved. Consumers do not exist
                // yet, so nothing is selected/recorded during this phase. The acquisition
                // deadline above bounds the whole wait (resolution + first IDR).
                if let probe = timingProbe {
                    probe.note(data)
                    appendTimingLeadIn(data)
                    switch probe.resolution {
                    case .resolved(let evidence):
                        timingProbe = nil
                        do { try startConsumers(evidence.timing) }
                        catch {
                            latchStreamFailure("the recorder could not start: \(error)")
                            break readLoop
                        }
                        let timing = evidence.timing
                        emit(.log(level: "info", text: "timing resolved from the stream's VUI: "
                            + "\(timing.rate.numerator)/\(timing.rate.denominator) "
                            + "(\(timing.source.rawValue), time_scale=\(evidence.timeScale), "
                            + "num_units_in_tick=\(evidence.numUnitsInTick))"))
                        // Feed the buffered lead-in (which includes this chunk) so parameter
                        // sets and any IDR already received are not lost. The receiver withholds
                        // pre-IDR lead-in exactly as it would have; chunk size is invariant.
                        data = timingLeadIn
                        timingLeadIn = Data()
                    case .contradictory:
                        latchStreamFailure("the stream's parameter sets declare contradictory timing; "
                            + "an explicit rate (--fps) is required")
                        break readLoop
                    case .unresolved:
                        continue readLoop
                    }
                }
                // Recording first: a slow display must never delay the writer. Recording
                // is armed independently and is never a prerequisite for video acquisition.
                if recordingActive, let recorder {
                    do { try recorder.feed(data) } catch {
                        // A construction failure latched the recorder's prefix; it finalises incomplete.
                    }
                    if recorder.shouldStopReading { recordingActive = false }
                    // A regular file can supply many pictures in one read; pace the reads
                    // against the recorder's cumulative slot clock (the gl-record contract)
                    // so the writer keeps up. A live producer is already paced. When display
                    // pacing is on it already paces the loop, so this only adds pacing for
                    // record-only / no-pace runs.
                    if !configuration.pacePlayback { paceRecordingReads(recorder) }
                }
                // Playback: feed, account the batch, play at the stream's pace.
                if playbackActive, let session = playbackSession, let driver {
                    do {
                        let samples = try session.feed(data)
                        let outcomes = session.outcomes
                        if !driver.handleBatch(samples, outcomes: outcomes, play: play) {
                            playbackActive = false
                            // A Stop/Cancel interrupting pacing is not a player failure.
                            if !isStopRequested { classifyPlaybackFailure(session: session) }
                        }
                        if outcomes.unsupportedParameterSetChangePictures > 0 {
                            latchStreamFailure("the stream's parameter sets changed: "
                                + "\(outcomes.unsupportedParameterSetChangePictures) pictures after the "
                                + "change were rejected by the receiver and not played")
                        }
                    } catch {
                        playbackActive = false
                        latchStreamFailure("the receive session failed to build a sample: \(error)")
                    }
                }
                noteAcquisition()
                noteCadence()
                refreshCounts()
                batchCounter += 1
                if batchCounter % 30 == 0 { publishSnapshot() }
                if !playbackActive && !recordingActive && configuration.rawCaptureURL == nil { break readLoop }
                if streamFailure != nil { break readLoop }
            case .waiting:
                continue
            case .endOfFile:
                reachedEnd = true
                break readLoop
            case .cancelled:
                break readLoop
            case .failed(let code):
                inputFailed = true
                latchStreamFailure("the input could not be read (errno \(code))")
                break readLoop
            }
        }

        // A graceful Stop is a clean end: finish the playback tail and publish the
        // recording, exactly like a natural EOF (only a destructive cancel discards).
        if isGracefulStopRequested { reachedEnd = true }

        // For a bridge source that reached EOF, ensure the bridge's terminal state (its `ended`
        // reason and exit code) is observed before classifying the end, so a deliberate duration
        // completion is not raced by finalisation. The bridge has closed stdout and stopped; this
        // waits only for the termination handler to drain stderr and report, bounded so it cannot
        // hang. (When the loop broke for a timeout/failure with the bridge still running, no wait
        // is needed — the failure is already latched and cleanup cancels the bridge.)
        if case .usbBridge = source, reachedEnd, bridge != nil {
            let deadline = DispatchTime.now() + .seconds(3)
            while snapshot.bridgeExitCode == nil, DispatchTime.now() < deadline {
                Thread.sleep(forTimeInterval: 0.005)
            }
        }

        // N13: a deliberate USB duration expiry is a clean stop, not an unexpected EOF. The
        // bridge announces its reason explicitly (`ended`); we trust that positive signal plus
        // a zero exit code, never an approximate elapsed time. A latched material failure, a
        // read error or a non-zero bridge exit always wins — a genuine failure cannot be
        // concealed by a coincident duration expiry or Stop request.
        let finalSnap = snapshot
        let durationClean = finalSnap.bridgeEndReason == "duration"
            && finalSnap.bridgeExitCode == 0
            && streamFailure == nil && !inputFailed
        if durationClean {
            emit(.log(level: "info", text: videoAcquired
                ? "duration completed; finalising the recording"
                : "duration completed before video acquisition; clean stop"))
        }

        // Finalise. A cancelled run discards the recording; a natural end or a graceful
        // Stop verifies and publishes it (or its validated contiguous prefix after a loss).
        if isCancelled {
            recorder?.abort()
            recordingActive = false
            lock.lock(); state.recordingOutcome = .cancelled; state.recordingActive = false; state.cancelled = true; lock.unlock()
            playbackSession?.abort(reason: "cancelled")
            emit(.log(level: "info", text: "cancelled"))
        } else if !videoAcquired && (configuration.playbackEnabled || configuration.recordingURL != nil) {
            // Never acquired video (no validated IDR). Discard the recording cleanly —
            // no empty publication, no misleading "finished without a picture" failure.
            // Distinguish: an acquisition timeout (honest failure); a user Stop before
            // video (clean); an input that ended before any video (empty/truncated ->
            // failure). Genuine transport/validation failures latched during the wait
            // keep their own reason.
            recorder?.abort()
            recordingActive = false
            lock.lock(); state.recordingOutcome = .cancelled; state.recordingActive = false; lock.unlock()
            if acquisitionTimedOut {
                playbackSession?.abort(reason: "no video acquired")
                emit(.log(level: "info", text: "no video acquired within the acquisition window"))
            } else if isGracefulStopRequested {
                playbackSession?.abort(reason: "stopped before video acquisition")
                emit(.log(level: "info", text: "stopped before video acquisition; recording discarded"))
            } else if durationClean {
                // Deliberate duration expiry before any IDR: an honest clean stop, no empty
                // recording, no EOF failure (N13).
                playbackSession?.abort(reason: "duration ended before video acquisition")
                emit(.log(level: "info", text: "duration ended before video acquisition; recording discarded"))
            } else if streamFailure == nil {
                // EOF before any validated IDR. Distinguish a stream whose timing never
                // resolved (no usable SPS/VUI -> ask for an explicit rate) from a timed stream
                // that simply carried no IDR (empty/truncated input).
                if timingProbe != nil {
                    latchStreamFailure("the input ended before its timing could be determined "
                        + "(no usable SPS/VUI timing); an explicit rate (--fps) is required")
                    playbackSession?.abort(reason: "input ended before timing resolution")
                } else {
                    latchStreamFailure("the input ended before any video was acquired")
                    playbackSession?.abort(reason: "input ended before video acquisition")
                }
            } else {
                playbackSession?.abort(reason: streamFailure ?? "no video acquired")
            }
        } else {
            // A material stream failure (transport failure, parameter-set change, read
            // error) means the capture is incomplete: tell the recorder so it latches the
            // loss and publishes only its validated contiguous prefix, never the requested
            // name. Without this the recorder's own session could see a clean EOF on the
            // received portion and publish a deceptively "complete" clip.
            if let reason = streamFailure {
                recorder?.abortInput(reason: reason)
            } else if inputFailed {
                recorder?.abortInput(reason: "the input could not be read to the end")
            }
            if recordingActive || (recorder != nil && !recordingFinalised) {
                finalizeRecording()
            }
            if playbackActive, reachedEnd, let session = playbackSession, let driver {
                if let tail = try? session.finish() {
                    _ = driver.handleBatch(tail, outcomes: session.outcomes, play: play)
                }
            }
            if let reason = streamFailure {
                playbackSession?.abort(reason: reason)
            } else if inputFailed {
                playbackSession?.abort(reason: "input read failed")
            }
        }
        // Apply the shared playback exit gate (the same one the command uses) only once
        // video was acquired; during initial acquisition the zero-output gates would be
        // misleading (the acquisition outcome above is the honest report). A latched
        // reason survives cancellation.
        if videoAcquired, configuration.playbackEnabled, let session = playbackSession, let player {
            let before = player.stats
            let outcomes = session.outcomes
            let summary = PlaybackRun.summary(
                delivered: session.deliveredSamples, stats: before, end: outcomes.end,
                inputFailed: inputFailed, cancelled: isCancelled,
                parameterSetChangePictures: outcomes.unsupportedParameterSetChangePictures)
            for failure in PlaybackRun.failures(summary) {
                lock.lock()
                if state.failureReason == nil { state.failureReason = failure }
                lock.unlock()
            }
        }
        publishSnapshot()
        stopPlayer()
        bridge?.cancel()
        reader?.close()
        try? rawCaptureHandle?.close()
        rawCaptureHandle = nil
        refreshCounts()
        // Exit policy: a clean end publishes the recording (or has none) and leaves no
        // latched failure. A material failure, an unreadable input, or a recording that
        // failed / could only publish an incomplete prefix is exit 1. A deliberate cancel
        // with no prior failure is exit 0; a latched failure survives the cancel.
        let recordingBad: Bool
        switch state.recordingOutcome {
        case .publishedIncomplete, .failed: recordingBad = true
        case .none, .published, .cancelled: recordingBad = false
        }
        let exitCode: Int32
        if isCancelled {
            exitCode = (streamFailure != nil || inputFailed) ? 1 : 0
        } else {
            exitCode = (failureReasonSnapshot != nil || inputFailed || recordingBad) ? 1 : 0
        }
        lock.lock(); state.exitCode = exitCode; lock.unlock()
        setState(isCancelled ? .stopped : (exitCode == 0 ? .stopped : .failed))
        publishSnapshot()
        emit(.exit(code: exitCode))
    }

    private var failureReasonSnapshot: String? {
        lock.lock(); defer { lock.unlock() }; return state.failureReason
    }

    private var recordingFinalised = false
    private var recordReadPacingStart: DispatchTime?
    // Initial acquisition (loop-thread state): video is acquired at the first validated
    // IDR. The deadline is a monotonic wall-clock bound, independent of FPS/picture counts.
    private var videoAcquired = false
    private var acquisitionStart: DispatchTime?
    private var acquisitionTimedOut = false

    /// Pace recording reads against the recorder's cumulative slot clock (the gl-record
    /// contract): a file can deliver many pictures per read, and the writer must keep up.
    /// Interruptible; a live producer is already paced so the wait is ~0.
    private func paceRecordingReads(_ recorder: StreamRecorder) {
        guard let rate = resolvedTiming?.rate else { return }
        let interval = Double(rate.denominator) / Double(rate.numerator)
        if recordReadPacingStart == nil { recordReadPacingStart = DispatchTime.now() }
        guard let start = recordReadPacingStart else { return }
        let offered = Double(recorder.picturesOffered)
        let seconds = offered * interval
        let nanos = Int(seconds * 1_000_000_000)
        let target = start + .nanoseconds(nanos)
        while !isStopRequested {
            let now = DispatchTime.now()
            guard now < target else { break }
            let remainingNanos = target.uptimeNanoseconds - now.uptimeNanoseconds
            let remaining = Double(remainingNanos) / 1_000_000_000
            Thread.sleep(forTimeInterval: min(0.05, remaining))
        }
    }

    private func shouldFinishRecording() -> Bool {
        lock.lock(); defer { lock.unlock() }
        return recordingFinishRequested && recordingActive
    }

    private func finalizeRecording() {
        guard let recorder, !recordingFinalised else { return }
        recordingFinalised = true
        recordingActive = false
        let outcome: RecordingOutcome
        do {
            let result = try recorder.finish(isInterrupted: { [weak self] in self?.isCancelled ?? false })
            switch result {
            case .published(let url):
                outcome = .published(path: url.path)
            case .publishedIncomplete(let url, let reason):
                outcome = .publishedIncomplete(path: url.path, reason: reason)
            }
        } catch StreamRecorder.RecorderError.interrupted {
            outcome = .cancelled
        } catch StreamRecorder.RecorderError.publicationFailed(let error, let retained) {
            outcome = .failed(reason: String(describing: error), retained: retained)
        } catch StreamRecorder.RecorderError.verificationFailed(let reason, let retained) {
            outcome = .failed(reason: reason, retained: retained)
        } catch {
            outcome = .failed(reason: String(describing: error), retained: nil)
        }
        lock.lock()
        state.recordingOutcome = outcome
        state.recordingActive = false
        let stats = recorder.stats
        state.picturesWritten = stats.picturesWritten
        state.bytesWritten = stats.bytesWritten
        let high = recorder.pendingHighWater
        state.pendingHighWaterPictures = high.pictures
        state.pendingHighWaterBytes = high.bytes
        lock.unlock()
        emit(.log(level: "info", text: "recording: \(outcome)"))
    }

    private func classifyPlaybackFailure(session: SerializedReceiveSession) {
        guard let player else { return }
        let stats = player.stats
        if stats.syncWindowExhausted {
            latchStreamFailure(stats.syncWindowReason ?? "the sync window ended without a validated IDR")
            return
        }
        if case .failed(let reason) = session.outcomes.end {
            latchStreamFailure("the receive session failed: \(reason)")
            return
        }
        if case .unavailable(let reason) = stats.decoder.state {
            // Decoder-only: playback stops, recording (passthrough) continues.
            lock.lock()
            if state.failureReason == nil { state.failureReason = "the decoder is unavailable: \(reason)" }
            lock.unlock()
            emit(.log(level: "warn", text: "playback stopped: decoder unavailable (\(reason)); recording continues"))
            return
        }
        // A refused sample / missed callback that the player could not recover from.
        lock.lock()
        if state.failureReason == nil { state.failureReason = "the player cannot continue" }
        lock.unlock()
    }

    private func latchStreamFailure(_ reason: String) {
        lock.lock()
        if streamFailure == nil { streamFailure = reason }
        if state.failureReason == nil { state.failureReason = reason }
        lock.unlock()
        emit(.error(code: "stream", text: reason))
    }

    private func stopPlayer() {
        guard let player else { return }
        let before = player.stats
        // stop() touches the display sink, which belongs to the display scheduler's thread.
        let done = DispatchSemaphore(value: 0)
        scheduler { player.stop(); done.signal() }
        done.wait()
        lock.lock()
        state.picturesDecoded = before.picturesDecoded
        state.picturesEnqueued = before.picturesEnqueued
        state.picturesShed = before.picturesShed
        state.picturesRefused = before.picturesRefused
        state.picturesDiscardedStale = before.picturesDiscardedStale
        state.picturesDiscardedAtStop = before.picturesDiscardedAtStop
        state.presentationUnknown = before.presentationUnknown
        state.playerPhase = before.phase
        lock.unlock()
    }

    // MARK: source reading

    private func readChunk() -> ReadResult {
        if let reader { return reader.readChunk() }
        if let bridgeQueue {
            if let unit = bridgeQueue.pop(milliseconds: 50) { return .chunk(unit) }
            if let bridge, !bridge.isRunning { return .endOfFile }
            if isCancelled { return .cancelled }
            return .waiting
        }
        return .endOfFile
    }

    private func noteBridgeEvent(_ event: BridgeEvent) {
        lock.lock(); bridgeEvents.append(event); lock.unlock()
        switch event.event {
        case "state":
            if let s = event.state {
                // N12: the bridge transport state is observed INDEPENDENTLY of media
                // acquisition. Transport data flow ("streaming" = LiveView confirmed) must
                // never set the media state — media stays waitingForVideo until the first
                // validated IDR (noteAcquisition). This also makes event ordering harmless:
                // a late transport event cannot regress an acquired media state.
                lock.lock(); state.transportState = s; lock.unlock()
                emit(.log(level: "info", text: "bridge: \(s)"))
            }
        case "ended":
            // N13: the bridge's explicit terminal reason (duration/stop_requested/failure).
            if let reason = event.fields["reason"] as? String {
                lock.lock(); state.bridgeEndReason = reason; lock.unlock()
            }
        case "error":
            emit(.error(code: event.code ?? "bridge", text: event.text ?? "bridge error"))
            if event.code == "transport_failure" || event.code == "transport_ready" {
                latchStreamFailure("the transport failed: \(event.text ?? "")")
            }
        case "stats":
            lock.lock()
            if let units = event.fields["units"] as? Int { state.bridgeUnits = units }
            if let dropped = event.fields["dropped"] as? Int { state.bridgeDropped = dropped }
            if let pd = event.fields["protocol_dropped"] as? Int { state.bridgeProtocolDropped = pd }
            if let fr = event.fields["framing_resyncs"] as? Int { state.bridgeFramingResyncs = fr }
            if let fs = event.fields["framing_skipped_bytes"] as? Int { state.bridgeFramingSkippedBytes = fs }
            if let fe = event.fields["framing_errors"] as? Int { state.bridgeFramingErrors = fe }
            lock.unlock()
        case "log":
            emit(.log(level: "info", text: "bridge: \(event.text ?? "")"))
        default:
            break
        }
    }

    private func noteBridgeEnd(_ code: Int32) {
        lock.lock(); state.bridgeExitCode = code; lock.unlock()
        bridgeQueue?.end()
        if code != 0 && !isCancelled {
            emit(.log(level: "warn", text: "bridge ended with code \(code)"))
        }
    }

    // MARK: observation

    private var isCancelled: Bool { lock.lock(); defer { lock.unlock() }; return cancelled }
    private var isGracefulStopRequested: Bool { lock.lock(); defer { lock.unlock() }; return gracefulStopRequested }
    private var isStopRequested: Bool { lock.lock(); defer { lock.unlock() }; return cancelled || gracefulStopRequested }

    private func noteArrival(bytes: Int) {
        let now = ProcessInfo.processInfo.systemUptime
        lock.lock()
        state.arrival.note(unitBytes: bytes, arrival: now)
        lock.unlock()
    }

    /// Tracks initial acquisition: video is acquired at the first validated IDR
    /// (`syncEstablished`) in either the playback or the recording session. Emits the
    /// waitingForVideo → streaming transition once. Independent of the recovery window.
    private func noteAcquisition() {
        guard !videoAcquired else { return }
        let established = playbackSession?.outcomes.syncEstablished
            ?? recorder?.receiveOutcomes.syncEstablished ?? false
        if established {
            videoAcquired = true
            var elapsed: Double?
            if let start = acquisitionStart {
                elapsed = Double(DispatchTime.now().uptimeNanoseconds - start.uptimeNanoseconds) / 1_000_000_000
            }
            lock.lock()
            state.videoAcquired = true
            state.acquisitionElapsed = elapsed
            lock.unlock()
            setState(.streaming)
            if let elapsed {
                emit(.log(level: "info", text: String(format: "video acquired after %.2f s", elapsed)))
            }
        }
    }

    /// Appends to the bounded automatic-timing lead-in buffer, shedding oldest bytes on
    /// overflow (counted). The receiver resynchronises at the next AUD, so a truncated prefix
    /// is safe; parameter sets repeat in the live stream, so the binding survives shedding.
    private func appendTimingLeadIn(_ data: Data) {
        timingLeadIn.append(data)
        if timingLeadIn.count > timingLeadInBound {
            let excess = timingLeadIn.count - timingLeadInBound
            timingLeadIn.removeFirst(excess)
            timingLeadInShedBytes += excess
        }
    }

    /// Notes delivered-picture cadence (actual picture rate over wall time), distinct from unit
    /// arrival. Measures pictures the receiver delivered to a consumer (playback session, or the
    /// recorder's own session in record-only mode). Diagnostic only — never drives the clock.
    private var cadenceBaseline = 0
    private func noteCadence() {
        let delivered = playbackSession?.deliveredSamples
            ?? recorder?.receiveOutcomes.samplesEmitted ?? 0
        let delta = delivered - cadenceBaseline
        guard delta > 0 else { return }
        cadenceBaseline = delivered
        let now = ProcessInfo.processInfo.systemUptime
        lock.lock(); state.cadence.note(pictures: delta, at: now); lock.unlock()
    }

    /// Refreshes the snapshot's component counts from the live components. Called after
    /// feeding each chunk and once at finalisation, so the reported counts are never stale.
    private func refreshCounts() {
        lock.lock()
        if let session = playbackSession {
            let outcomes = session.outcomes
            state.samplesDelivered = session.deliveredSamples
            state.parameterSetChangePictures = outcomes.unsupportedParameterSetChangePictures
            state.preSyncPicturesExcluded = outcomes.preSyncPicturesExcluded
            state.leadInPicturesExcluded = outcomes.leadInPicturesExcluded
            state.frameNumDiscontinuities = outcomes.frameNumDiscontinuitiesObserved
        }
        if let player {
            let stats = player.stats
            state.picturesDecoded = stats.picturesDecoded
            state.picturesEnqueued = stats.picturesEnqueued
            state.picturesShed = stats.picturesShed
            state.picturesRefused = stats.picturesRefused
            state.picturesDiscardedStale = stats.picturesDiscardedStale
            state.picturesDiscardedAtStop = stats.picturesDiscardedAtStop
            state.presentationUnknown = stats.presentationUnknown
        }
        if let recorder {
            let stats = recorder.stats
            state.picturesWritten = stats.picturesWritten
            state.bytesWritten = stats.bytesWritten
            let high = recorder.pendingHighWater
            state.pendingHighWaterPictures = high.pictures
            state.pendingHighWaterBytes = high.bytes
        }
        if let bridgeQueue { state.transferDropped = bridgeQueue.droppedUnits }
        lock.unlock()
    }

    private func publishSnapshot() {
        let snap = snapshot
        emit(.snapshot(snap))
    }

    private func setState(_ newState: ReceiveState) {
        lock.lock(); state.state = newState; lock.unlock()
        emit(.state(newState, detail: nil))
    }

    private func emit(_ event: ReceiveEvent) {
        onEvent(event)
    }
}