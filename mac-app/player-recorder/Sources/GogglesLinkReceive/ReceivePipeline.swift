// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The integrated receive pipeline. One supervised transport source (a file, a
// pipe, or the USB/RNDIS bridge) feeds the receive library; the supported samples
// fan out to playback (VideoToolbox) and recording (AVFoundation) independently and
// simultaneously. Every component keeps its contract and bounds:
//
//   * Playback uses its own ReceiveSession (via SerializedReceiveSession) + StreamPlayer +
//     the shared PlaybackBatchDriver. Recording uses StreamRecorder, which owns its own
//     ReceiveSession. The two sessions parse the same bytes deterministically; this is the
//     components' established composition (gl-player and gl-record each own a session).
//     A shared-session fan-out would require changing the recorder's accepted public API
//     and re-implementing its batch-loss accounting in the integration layer, so the second
//     parse is the deliberate, contract-preserving choice.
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
        case destination(String)
        case alreadyStarted
        public var description: String {
            switch self {
            case .cannotOpenInput(let detail): return "cannot open the input: \(detail)"
            case .recorderStart(let detail): return "the recorder could not start: \(detail)"
            case .destination(let detail): return "an output destination is not usable: \(detail)"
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
    /// Monotonic bound on a graceful transport stop. Armed by `stop()` at the request (the
    /// grace is measured from the owner's request, not from when the read loop happens to
    /// notice it), and read only by the read loop.
    private var bridgeStopDeadline: DispatchTime?
    /// How long a bridge may keep producing after a graceful Stop before it is abandoned. The
    /// grace bounds the transport only: once its stdout has ended, draining what it already
    /// delivered is the pipeline's own bounded work and is not counted against it. Internal so
    /// tests can shorten it; set before `start()`.
    var bridgeStopGraceMillis = 5_000
    /// After the bridge's stdout has ended (natural end, duration or a drained Stop), how long
    /// the child may take to exit on its own. Stdout EOF is not completion: a child that has
    /// closed its output but not exited within this bound has an unknown completion, so the
    /// run is classified as a failure and the child is escalated. Internal for tests.
    var bridgeExitWaitMillis = 3_000
    /// How long the owner waits for the child to be reaped once escalation has begun
    /// (`cancel()`: SIGINT now, SIGTERM at +2 s, SIGKILL at +4 s), with a margin for the
    /// termination handler. A child not reaped within it is reported as a failure — a run is
    /// never reported as cleanly finished while its child may still be running.
    var bridgeReapBoundMillis = Int(UsbBridgeProcess.escalationCompleteAfter * 1000) + 2_000
    /// The transport-loss counters when the recording began (interval scoping of the publication veto).
    /// How long an individual "stop recording" may wait for the unit that confirms the end of
    /// the picture still open at the cutoff. A liveness bound only: when it expires the
    /// unconfirmed picture is withheld (counted), never flushed as if the stream had ended.
    var recordingSealWaitMillis = 1_000
    /// How long a recording stopped mid-session may wait for bridge statistics that cover its
    /// end. A liveness bound with a truthful negative outcome: when it expires the clip is kept
    /// unpublished as unverified. It is never a delay that stands in for evidence.
    var recordingEvidenceWaitMillis = 10_000
    /// The bridge transfer queue's bounds (beyond them it sheds its oldest units, counted and
    /// exactly positioned for loss attribution). The production defaults; internal so tests can
    /// shrink them (deterministic accounted sheds) or raise them (a producer burst the consumer
    /// must not shed while a sealed clip finalises). Set before `start()`.
    var transferQueueBound = 256
    var transferQueueMaxBytes = 64 << 20

    // Loss attribution (see `RecordingLossAttribution`). Guarded by `evidence`.
    private let evidence = NSCondition()
    private var lossReports: [RecordingLossAttribution.Report] = []
    private var evidenceGeneration = 0
    private var evidenceRunEnded = false
    private var evidenceFinalStatistics = false
    private var evidenceClosed = false
    // Guarded by evidence. Keep the first defect and only the validated prefix.
    private var latestStatistics: BridgeStatistics?
    private var evidenceEndedObserved = false
    private var evidenceTerminalDefect: String?
    private var closingReportIndex: Int?
    // Frame numbers of the bytes fed to the recorder: `recorderFrameEnds[i]` is the end offset
    // (exclusive) of frame `recorderFrameNumbers[i]` in the recorder's input. Guarded by `lock`.
    private var recorderFrameEnds: [Int] = []
    private var recorderFrameNumbers: [Int] = []
    private var recorderMappedBytes = 0
    // Loop-thread state for the frame map and the cutoff.
    private var currentChunkFrame: Int?
    private var pendingLeadInFrames: [(bytes: Int, frame: Int)] = []
    private var cutoffRequested = false
    private var cutoffDeadline: DispatchTime?
    private let clipFinalisation = DispatchGroup()
    private var clipFinalisationPending = false
    private let clipQueue = DispatchQueue(label: "GogglesLinkReceive.clip-finalisation", qos: .userInitiated)
    /// Bound on the display-scheduler stop. Display teardown never gates the recording,
    /// which is already finalised when this runs.
    private static let playerStopTimeout: TimeInterval = 2

    private let queue = DispatchQueue(label: "GogglesLinkReceive.pipeline", qos: .userInitiated)
    // The source handles are written once by `start()` and read by the read loop, and — for the
    // cross-thread Stop/Cancel operations the reader supports — by the caller's thread. Both
    // sides take `lock`, so a stop can never observe a half-installed handle.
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
    private var rawCaptureCreated = false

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
        snapshotSequence += 1
        var copy = state
        copy.sequence = snapshotSequence
        return copy
    }
    private var snapshotSequence = 0

    // MARK: lifecycle

    public func start() throws {
        lock.lock()
        guard !started else { lock.unlock(); throw PipelineError.alreadyStarted }
        started = true
        state.state = .starting
        lock.unlock()
        emit(.state(.starting, detail: nil))

        // Output destinations are checked before any source is opened or any child spawned, in
        // every timing mode: an unusable destination is a startup failure, never a failure
        // discovered mid-stream (automatic timing creates the recorder only once timing resolves).
        do { try preflightDestinations() } catch let error as PipelineError {
            failStartup(error)
            throw error
        }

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
            let chunkReader = ChunkReader(fileDescriptor: fd)
            lock.lock(); reader = chunkReader; lock.unlock()
        case .standardInput:
            let chunkReader = ChunkReader(fileDescriptor: dup(STDIN_FILENO))
            lock.lock(); reader = chunkReader; lock.unlock()
        case .usbBridge(let config):
            let bq = UnitTransferQueue(bound: transferQueueBound, maxBytes: transferQueueMaxBytes)
            let bridge = UsbBridgeProcess(configuration: config, queue: bq,
                onEvent: { [weak self] event in self?.noteBridgeEvent(event) },
                onEnd: { [weak self] code in self?.noteBridgeEnd(code) })
            do { try bridge.start() } catch {
                failStartup(PipelineError.cannotOpenInput(String(describing: error)))
                throw PipelineError.cannotOpenInput(String(describing: error))
            }
            lock.lock()
            bridgeQueue = bq
            self.bridge = bridge
            lock.unlock()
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
            // Waiting for pending-queue room must never delay a destructive Cancel: the run is
            // being discarded, so the wait is abandoned at once. A graceful Stop keeps waiting
            // (bounded) because its samples are being kept.
            options.shouldAbandon = { [weak self] in self?.isCancelled ?? true }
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

    /// The recording destination must be free (unless overwrite is allowed) in an existing,
    /// writable directory. The raw capture is created here, exclusively (`O_EXCL`: create-only,
    /// never an existing file, never a link), and owned by this run from now on.
    private func preflightDestinations() throws {
        func directoryProblem(_ url: URL) -> String? {
            let dir = url.deletingLastPathComponent().path
            var isDir: ObjCBool = false
            guard FileManager.default.fileExists(atPath: dir, isDirectory: &isDir), isDir.boolValue else {
                return "the folder \(dir) does not exist"
            }
            return access(dir, W_OK) == 0 ? nil : "the folder \(dir) is not writable"
        }
        if let url = configuration.recordingURL {
            if let problem = directoryProblem(url) { throw PipelineError.destination("recording: \(problem)") }
            var info = stat()
            if !configuration.recorderOptions.allowOverwrite, lstat(url.path, &info) == 0 {
                throw PipelineError.destination("recording: \(url.path) already exists")
            }
        }
        if let rawURL = configuration.rawCaptureURL {
            if let problem = directoryProblem(rawURL) { throw PipelineError.destination("raw capture: \(problem)") }
            let fd = open(rawURL.path, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0o644)
            guard fd >= 0 else {
                let code = errno
                let why = code == EEXIST ? "already exists" : String(cString: strerror(code))
                throw PipelineError.destination("raw capture: \(rawURL.path) \(why)")
            }
            lock.lock()
            rawCaptureHandle = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
            rawCaptureCreated = true
            lock.unlock()
        }
    }

    /// Writes raw evidence. A failed write ends the capture, is reported, and fails the run:
    /// an evidence file that silently stopped is never presented as complete.
    private func writeRawCapture(_ data: Data) {
        guard let handle = rawCaptureHandle else { return }
        do { try handle.write(contentsOf: data) } catch {
            try? handle.close()
            rawCaptureHandle = nil
            let reason = "the raw capture could not be written (\(error.localizedDescription)); it is incomplete"
            lock.lock()
            state.rawCaptureFailure = reason
            if state.failureReason == nil { state.failureReason = reason }
            lock.unlock()
            emit(.log(level: "error", text: reason))
        }
    }

    private func failStartup(_ error: PipelineError) {
        lock.lock()
        state.state = .failed
        state.failureReason = error.description
        let reason = error.description
        // Partial startup owns whatever it already created: a reader descriptor, a supervised
        // bridge child and the raw-capture handle are all released here, so a failed start
        // leaves no descriptor and no child behind. (The read loop never ran.) The bridge is
        // only asked to stop: it keeps itself alive until the child is reaped and reported.
        let chunkReader = reader
        let bridge = self.bridge
        let rawHandle = rawCaptureHandle
        let rec = recorder
        let p = player
        reader = nil
        bridgeQueue = nil
        rawCaptureHandle = nil
        recorder = nil
        recordingActive = false
        player = nil
        playbackActive = false
        lock.unlock()
        rec?.abort()
        p?.stop()
        chunkReader?.close()
        try? rawHandle?.close()
        // A raw capture this run created and never wrote is removed: a failed start leaves no
        // empty evidence file that looks like a capture.
        if rawHandle != nil, rawCaptureCreated, let rawURL = configuration.rawCaptureURL {
            var info = stat()
            if lstat(rawURL.path, &info) == 0, info.st_size == 0 { unlink(rawURL.path) }
        }
        // A started child is escalated and reaped (bounded) BEFORE the failure is reported,
        // so the caller cannot exit — or start again — while it is still running.
        var reaped = true
        if let bridge {
            bridge.cancel()
            reaped = bridge.waitForReportedEnd(timeout: Double(bridgeReapBoundMillis) / 1000)
        }
        let finalReason: String
        if reaped {
            finalReason = reason
        } else {
            let pid = bridge?.childProcessIdentifier.map { " (pid \($0))" } ?? ""
            finalReason = reason + "; the bridge child\(pid) was not confirmed reaped within "
                + "\(Self.describe(milliseconds: bridgeReapBoundMillis)) and may still be running"
        }
        lock.lock()
        state.failureReason = finalReason
        state.exitCode = 1
        lock.unlock()
        emit(.error(code: "startup", text: finalReason))
        emit(.state(.failed, detail: finalReason))
        publishSnapshot()
        emit(.exit(code: 1))
    }

    /// Cancels the whole run: nothing is published, the bridge is reaped, the player stops.
    /// This is the destructive path (the app's Cancel, or a failure cleanup).
    public func cancel() {
        lock.lock()
        guard started, !cancelled else { lock.unlock(); return }
        cancelled = true
        let chunkReader = reader
        let bridge = self.bridge
        lock.unlock()
        evidence.lock(); evidenceClosed = true; evidenceGeneration += 1; evidence.broadcast(); evidence.unlock()
        chunkReader?.cancel()
        bridge?.cancel()
    }

    /// The normal Stop: end the stream cleanly — finalise and publish the recording (or
    /// its validated prefix), finish the playback tail, stop the player, reap the bridge.
    /// Distinct from `cancel()`, which discards the recording. A latched material failure
    /// still reports itself; a graceful stop of a healthy run is exit 0.
    ///
    /// A transport source is asked to stop producing rather than abandoned: the pipeline
    /// keeps reading the stdout it had already received, so every picture that arrived
    /// before the Stop is recorded instead of being silently dropped at the transport
    /// boundary. The wait is bounded (`bridgeStopTimeout`); a transport that does not stop
    /// latches its own failure rather than hanging or publishing a short clip as complete.
    public func stop() {
        lock.lock()
        guard started, !cancelled, !gracefulStopRequested else { lock.unlock(); return }
        gracefulStopRequested = true
        let isBridge: Bool
        if case .usbBridge = source { isBridge = true } else { isBridge = false }
        if isBridge {
            bridgeStopDeadline = DispatchTime.now() + .milliseconds(bridgeStopGraceMillis)
        }
        let chunkReader = reader
        let bridge = self.bridge
        lock.unlock()
        // A file or pipe reader has no transport backlog of its own: stop at once. The bridge
        // is asked to stop producing and its remaining stdout is drained by the read loop,
        // which bounds the wait itself (`bridgeStopGraceMillis`).
        if isBridge { bridge?.requestStop() } else { chunkReader?.cancel() }
    }

    /// Finalises the recording while playback continues (the app's "stop recording" action).
    /// The clip ends at the next confirmed picture boundary (`recordingSealWaitMillis`), and it
    /// is published only once the bridge's statistics cover its end and place no loss inside it
    /// (`RecordingLossAttribution`). Until then playback continues and the outcome is pending.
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

        readLoop: while !shouldStopReadLoop() {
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
            // A graceful transport stop is bounded: a bridge that does not stop producing within
            // the deadline is abandoned with an explicit reason instead of hanging the run or
            // publishing a short clip as if it were complete. The deadline is armed by `stop()`
            // at the request, so the grace is measured from the owner's request — not from when
            // the read loop happens to observe it.
            //
            // The grace applies only while the transport is still running. Once the supervisor's
            // reader has seen stdout end, the bridge has stopped; what is left in the transfer
            // queue is work it already delivered, bounded by the queue's own bounds and drained
            // here. Counting that drain against the grace reported a transport that had stopped
            // as one that had not, and discarded already-delivered pictures from a healthy
            // recording whenever the drain was slow.
            //
            // The deadline is checked when the read loop reaches its top. An in-progress
            // backpressure feed wait (up to `maxBackpressureWait`, 5 s by default) can delay that
            // check, so the worst-case enforcement latency is the grace plus that wait: bounded.
            if isGracefulStopRequested, let transfer = bridgeQueue, !transfer.isEnded,
               let deadline = bridgeStopDeadline, DispatchTime.now() >= deadline {
                bridgeStopDeadline = nil
                latchStreamFailure("the transport did not stop within "
                    + "\(Self.describe(milliseconds: bridgeStopGraceMillis)) of the stop request; "
                    + "pending receive work was abandoned")
                bridge?.cancel()
            }
            progressRecordingCutoff()
            let chunk = readChunk()
            switch chunk {
            case .chunk(var data):
                noteArrival(bytes: data.count)
                writeRawCapture(data)
                // Automatic timing resolution: probe the stream's own SPS/VUI and buffer a
                // bounded lead-in until an explicit rate is resolved. Consumers do not exist
                // yet, so nothing is selected/recorded during this phase. The acquisition
                // deadline above bounds the whole wait (resolution + first IDR).
                var inputPieces: [(bytes: Int, frame: Int)] =
                    currentChunkFrame.map { [(data.count, $0)] } ?? []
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
                        inputPieces = pendingLeadInFrames
                        pendingLeadInFrames = []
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
                var fedRecording = false
                // A "stop recording" takes effect before the next chunk is fed: the chunk read
                // after the request is not part of the clip unless the cutoff needs it to
                // confirm the last picture.
                progressRecordingCutoff()
                if recordingActive, let recorder {
                    fedRecording = true
                    mapRecorderInput(inputPieces)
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
                var fedPlayback = false
                if playbackActive, let session = playbackSession, let driver {
                    fedPlayback = true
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
                if fedPlayback, fedRecording { noteFeedParity() }
                noteAcquisition()
                noteCadence()
                refreshCounts()
                batchCounter += 1
                if batchCounter % 30 == 0 { publishSnapshot() }
                if !playbackActive && !recordingActive && configuration.rawCaptureURL == nil { break readLoop }
                if currentStreamFailure != nil { break readLoop }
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

        // A graceful Stop is a clean end: finish the playback tail and finalise the
        // recording, exactly like a natural EOF (only a destructive cancel discards).
        // "finalise" for a live transport end is NOT the file-EOF flush —
        // the recorder withholds a final picture no following unit confirmed (see the
        // `liveEndTail` wiring at the finalisation branch below).
        if isGracefulStopRequested { reachedEnd = true }

        // For a bridge source, the child's authoritative end (reaped, exit code and
        // `ended` reason recorded) is established BEFORE the run is classified or anything is
        // published, on every path: natural end, duration, Stop, failure and Cancel. Stdout EOF
        // is only the end of the frame stream; it is never taken as completion.
        settleBridge(reachedEnd: reachedEnd)
        // Before video acquisition nothing can be published and the acquisition branch below
        // already classifies an unannounced EOF as a failure; after it, completion must be
        // the bridge's own positive announcement.
        if videoAcquired && !isCancelled && !inputFailed { verifyBridgeCompletion() }
        // No further loss can be reported. A recording stopped mid-session that was still waiting
        // for its evidence is decided now, before the run is classified.
        markEvidenceFinal()
        joinClipFinalisation()

        // A deliberate USB duration expiry is a clean stop, not an unexpected EOF. The
        // bridge announces its reason explicitly (`ended`); we trust that positive signal plus
        // a zero exit code, never an approximate elapsed time. A latched material failure, a
        // read error or a non-zero bridge exit always wins — a genuine failure cannot be
        // concealed by a coincident duration expiry or Stop request.
        let finalSnap = snapshot
        let durationClean = finalSnap.bridgeEndReason == "duration"
            && finalSnap.bridgeExitCode == 0
            && currentStreamFailure == nil && !inputFailed
        if durationClean {
            emit(.log(level: "info", text: videoAcquired
                ? "duration completed; finalising the recording"
                : "duration completed before video acquisition; clean stop"))
        }

        // The ledger is checked before anything is published. A violation latches a
        // material stream failure here, so `finalizeRecording` can only publish the validated
        // contiguous prefix as incomplete — an unreconciled run never gets a complete-success
        // publication followed by a warning.
        refreshCounts()
        if !isCancelled { checkPictureAccounting(.beforePublication) }

        // Finalise. A cancelled run discards the recording; a natural end or a graceful
        // Stop verifies and publishes it (or its validated contiguous prefix after a loss).
        // Where the recording interval ended is recorded explicitly here, before any
        // publication decision, so the counts always carry the interval they describe.
        let intervalEnd: String
        if isCancelled {
            intervalEnd = "cancelled"
        } else if currentStreamFailure != nil || inputFailed {
            intervalEnd = "failure"
        } else if durationClean {
            intervalEnd = "duration"
        } else if isGracefulStopRequested {
            intervalEnd = "gracefulStop"
        } else {
            intervalEnd = "naturalEnd"
        }
        lock.lock()
        if state.recordingIntervalEnd == "none" { state.recordingIntervalEnd = intervalEnd }
        lock.unlock()
        if isCancelled {
            // The cancellation boundary is a recording boundary too: report the accepted work
            // that was still pending when the run was discarded (it is swept into
            // `picturesCancelledAtTermination`, which also states the same number).
            lock.lock()
            if state.recordingIntervalEnd == "none" { state.recordingIntervalEnd = "cancelled" }
            if let recorder { state.pendingPicturesAtTermination = recorder.pendingPictures }
            lock.unlock()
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
                // recording, no EOF failure.
                playbackSession?.abort(reason: "duration ended before video acquisition")
                emit(.log(level: "info", text: "duration ended before video acquisition; recording discarded"))
            } else if currentStreamFailure == nil {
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
                playbackSession?.abort(reason: currentStreamFailure ?? "no video acquired")
            }
        } else {
            // A material stream failure (transport failure, parameter-set change, read
            // error) means the capture is incomplete: tell the recorder so it latches the
            // loss and publishes only its validated contiguous prefix, never the requested
            // name. Without this the recorder's own session could see a clean EOF on the
            // received portion and publish a deceptively "complete" clip.
            if let reason = currentStreamFailure {
                recorder?.abortInput(reason: reason)
            } else if inputFailed {
                recorder?.abortInput(reason: "the input could not be read to the end")
            }
            // A live transport end — a whole-session Stop, a duration expiry
            // or the bridge's own announced end (including a still-pending individual
            // recording cutoff) — is not the file/standalone EOF the recorder's flush
            // contract was defined for. Complete transport framing and balanced accounting
            // never prove H.264 picture completeness, so at such an end the recorder
            // withholds a final picture no following unit confirmed (counted), and the
            // recording is retained as its verified contiguous prefix (the incomplete-prefix policy). A proven
            // complete tail keeps its complete publication; a failure path keeps its abort.
            var liveEndTail = false
            if case .usbBridge = source {
                liveEndTail = currentStreamFailure == nil && !inputFailed
            }
            if recordingActive || (recorder != nil && !recordingFinalised) {
                finalizeRecording(intervalEnd: intervalEnd, liveEndTail: liveEndTail)
            }
            if playbackActive, reachedEnd, let session = playbackSession, let driver {
                if let tail = try? session.finish() {
                    _ = driver.handleBatch(tail, outcomes: session.outcomes, play: play)
                }
            }
            if let reason = currentStreamFailure {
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
        // Pending transport work at the end of the run, captured before the bridge is stopped:
        // zero for a clean end (the queue is drained to EOF first); nonzero is transport work
        // that was never consumed, reported rather than silently dropped.
        lock.lock()
        state.transferPendingAtEnd = bridgeQueue?.pendingUnits ?? 0
        lock.unlock()
        bridge?.cancel()
        reader?.close()
        try? rawCaptureHandle?.close()
        rawCaptureHandle = nil
        refreshCounts()
        checkPictureAccounting(.afterFinalisation)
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
            exitCode = (currentStreamFailure != nil || inputFailed) ? 1 : 0
        } else {
            exitCode = (failureReasonSnapshot != nil || inputFailed || recordingBad) ? 1 : 0
        }
        lock.lock(); state.exitCode = exitCode; lock.unlock()
        setState(isCancelled ? .stopped : (exitCode == 0 ? .stopped : .failed))
        publishSnapshot()
        emit(.exit(code: exitCode))
    }

    private static func describe(milliseconds: Int) -> String {
        milliseconds % 1000 == 0 ? "\(milliseconds / 1000) s" : "\(milliseconds) ms"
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

    private var isRecordingFinishRequested: Bool {
        lock.lock(); defer { lock.unlock() }; return recordingFinishRequested
    }

    /// An individual "stop recording" while the source keeps running. The read boundary is
    /// not a picture boundary, so the recorder keeps being fed until the next unit confirms the
    /// end of the picture still open at the request (or, if the source stalls past
    /// `recordingSealWaitMillis`, that unconfirmed picture is withheld and counted). The clip is
    /// then finalised off the read loop, so playback continues while its loss evidence arrives.
    private func progressRecordingCutoff() {
        guard let recorder, !recordingFinalised, isRecordingFinishRequested else { return }
        if !cutoffRequested {
            cutoffRequested = true
            cutoffDeadline = DispatchTime.now() + .milliseconds(recordingSealWaitMillis)
            recorder.requestCutoff()
        }
        if recorder.isCutoffSealed || !recordingActive {
            beginClipFinalisation(recorder)
        } else if let deadline = cutoffDeadline, DispatchTime.now() >= deadline {
            recorder.sealCutoffNow()
            emit(.log(level: "warn", text: "no picture boundary followed the recording stop within "
                + "\(Self.describe(milliseconds: recordingSealWaitMillis)); the unconfirmed last "
                + "picture was withheld"))
            beginClipFinalisation(recorder)
        }
    }

    private func beginClipFinalisation(_ recorder: StreamRecorder) {
        prepareFinalisation(recorder, intervalEnd: "recordingFinished")
        lock.lock(); state.recordingVerificationPending = true; lock.unlock()
        publishSnapshot()
        clipFinalisationPending = true
        clipFinalisation.enter()
        clipQueue.async { [self] in
            completeFinalisation(recorder, veto: {
                self.awaitRecordingEvidence(span: self.recordingFrameSpan(recorder))
            })
            publishSnapshot()
            clipFinalisation.leave()
        }
    }

    /// Waits for the end of a recording stopped mid-session to be decided: at the latest when
    /// the run ends. Bounded by the recorder's own finish bound plus the evidence bound.
    private func joinClipFinalisation() {
        guard clipFinalisationPending else { return }
        clipFinalisationPending = false
        let bound = DispatchTime.now() + .milliseconds(recordingEvidenceWaitMillis + 20_000)
        if clipFinalisation.wait(timeout: bound) == .timedOut {
            latchStreamFailure("the stopped recording's finalisation did not finish in time; "
                + "its outcome is not known")
        }
    }

    private func finalizeRecording(intervalEnd: String, liveEndTail: Bool = false) {
        guard let recorder, !recordingFinalised else { return }
        prepareFinalisation(recorder, intervalEnd: intervalEnd)
        // The span is read when the veto runs, after the recorder's finish has flushed the last
        // picture at a natural end: read before it, the span would stop one picture short.
        completeFinalisation(recorder, liveEndTail: liveEndTail, veto: { [weak self] in
            guard let self else { return nil }
            return self.recordingLossVeto(span: self.recordingFrameSpan(recorder), waitingUntil: nil)
        })
    }

    private func prepareFinalisation(_ recorder: StreamRecorder, intervalEnd: String) {
        recordingFinalised = true
        recordingActive = false
        lock.lock()
        if state.recordingIntervalEnd == "none" { state.recordingIntervalEnd = intervalEnd }
        // Work that was accepted but not yet written when the interval ended. A clean finish
        // drains it; a cancellation sweeps it into `samplesCancelled`. Recorded before the
        // drain so the number describes the boundary, not the state after finalisation.
        state.pendingPicturesAtTermination = recorder.pendingPictures
        lock.unlock()
    }

    private func completeFinalisation(_ recorder: StreamRecorder, liveEndTail: Bool = false,
                                      veto: @escaping () -> String?) {
        let outcome: RecordingOutcome
        do {
            let result = try recorder.finish(
                liveEndTail: liveEndTail,
                publicationVeto: veto,
                isInterrupted: { [weak self] in self?.isCancelled ?? false })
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
        state.recordingVerificationPending = false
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
        // The wait is bounded: a scheduler that never runs the block (a wedged UI thread) must
        // not wedge the run for ever after the recording has already been finalised. The
        // time-out is explicit and reported (`displayTeardownTimedOut`), but it is NOT a run
        // failure: the recording was finalised and published before this point, and display
        // teardown is not part of recording integrity. The block keeps its single owner (the
        // scheduler), so it is not called from here as a fallback.
        //
        // A block that outlives the wait still runs later, on the scheduler. With the main
        // queue (the app's scheduler) it is queued ahead of the exit event this run emits
        // after this point, so the app sees the exit, and can start a new session on its
        // shared sink, only after the late teardown has run. An owner that shares one sink
        // across pipelines with another scheduler has to order the sessions itself.
        let done = DispatchSemaphore(value: 0)
        scheduler { player.stop(); done.signal() }
        if done.wait(timeout: .now() + Self.playerStopTimeout) == .timedOut {
            // Bounded and explicitly reported, but NOT a run failure: the recording was
            // finalised and published before this point, and display teardown is not part of
            // recording integrity. The block keeps its single owner (the scheduler), so it is
            // not called from here as a fallback; the snapshot and the log say what happened.
            emit(.log(level: "warn", text: "the display scheduler did not stop the player within "
                + "\(Int(Self.playerStopTimeout)) s; the display is left to its own thread"))
            lock.lock()
            state.displayTeardownTimedOut = true
            lock.unlock()
        }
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
            if let unit = bridgeQueue.popFrame(milliseconds: 50) {
                currentChunkFrame = unit.frame
                return .chunk(unit.data)
            }
            if isCancelled { return .cancelled }
            // The producer has finished and everything it delivered has been consumed: this is
            // the transport's real end (a graceful stop, a duration expiry or a disconnect).
            // The supervisor's reader thread is the only producer and the only place
            // that ends this queue (at stdout EOF, on an abandoned read, or on a protocol
            // error). End-of-stream is therefore "the producer finished AND everything it
            // delivered has been consumed" — never "the child process is dead", which can be
            // true while the reader is still deframing the stdout tail and would truncate
            // the recording at whatever boundary the race landed on.
            if bridgeQueue.isEndedAndDrained { return .endOfFile }
            return .waiting
        }
        return .endOfFile
    }

    /// Keeps the read loop running while a graceful transport stop drains what the bridge had
    /// already delivered. `readChunk()` reports `.endOfFile` once that queue is ended and empty;
    /// a file/pipe reader has no such backlog and stops immediately.
    private func shouldStopReadLoop() -> Bool {
        if isCancelled { return true }
        guard isGracefulStopRequested else { return false }
        return bridgeQueue == nil
    }

    private func noteBridgeEvent(_ event: BridgeEvent) {
        lock.lock(); bridgeEvents.append(event); lock.unlock()
        switch event.event {
        case "state":
            if let s = event.state {
                // The bridge transport state is observed INDEPENDENTLY of media
                // acquisition. Transport data flow ("streaming" = LiveView confirmed) must
                // never set the media state — media stays waitingForVideo until the first
                // validated IDR (noteAcquisition). This also makes event ordering harmless:
                // a late transport event cannot regress an acquired media state.
                lock.lock(); state.transportState = s; lock.unlock()
                if s == "stopped" {
                    // The production bridge joins its writer before this event. Hold the
                    // closing report out of mid-session coverage until stdout has drained.
                    evidence.lock()
                    if closingReportIndex == nil { closingReportIndex = lossReports.count }
                    evidence.unlock()
                }
                emit(.log(level: "info", text: "bridge: \(s)"))
            }
        case "ended":
            // The bridge's explicit terminal reason (duration/stop_requested/failure).
            if let reason = event.fields["reason"] as? String {
                lock.lock(); state.bridgeEndReason = reason; lock.unlock()
            }
            // The observable end position of the ordered event channel —
            // a statistics report from here on is out of protocol and never terminal evidence.
            evidence.lock(); evidenceEndedObserved = true; evidence.unlock()
        case "error":
            emit(.error(code: event.code ?? "bridge", text: event.text ?? "bridge error"))
            switch event.code {
            case "transport_failure", "transport_ready":
                latchStreamFailure("the transport failed: \(event.text ?? "")")
            case "bridge_output":
                // stdout failed terminally. The frames the supervisor still receives are
                // a truncated prefix of what the transport produced, so the interval cannot be
                // claimed complete. The bridge also exits non-zero and announces `ended
                // reason=failure`; latching here makes the disposition immediate and explicit.
                latchStreamFailure("the bridge could not write the picture stream: "
                    + "\(event.text ?? "output failed")")
            case "bridge_protocol":
                // The supervisor could not trust the length framing. That is a corrupt
                // frame stream, never a clean end.
                latchStreamFailure("the bridge's frame stream was malformed: "
                    + "\(event.text ?? "protocol error")")
            default:
                break
            }
        case "stats":
            lock.lock()
            if let units = BridgeStatistics.counter(event.fields["units"]) { state.bridgeUnits = units }
            if let dropped = BridgeStatistics.counter(event.fields["dropped"]) { state.bridgeDropped = dropped }
            if let pd = BridgeStatistics.counter(event.fields["protocol_dropped"]) { state.bridgeProtocolDropped = pd }
            if let fr = BridgeStatistics.counter(event.fields["framing_resyncs"]) { state.bridgeFramingResyncs = fr }
            if let fs = BridgeStatistics.counter(event.fields["framing_skipped_bytes"]) { state.bridgeFramingSkippedBytes = fs }
            if let fe = BridgeStatistics.counter(event.fields["framing_errors"]) { state.bridgeFramingErrors = fe }
            if let ra = BridgeStatistics.counter(event.fields["refused_after_error"]) { state.bridgeRefusedAfterError = ra }
            if let st = BridgeStatistics.counter(event.fields["stalls"]) { state.bridgeStalls = st }
            lock.unlock()
            noteLossReport(event.fields)
        case "log":
            emit(.log(level: "info", text: "bridge: \(event.text ?? "")"))
        default:
            break
        }
    }

    private func noteBridgeEnd(_ code: Int32) {
        lock.lock()
        let queue = bridgeQueue
        let wasCancelled = cancelled
        let supervisor = bridge
        lock.unlock()
        // A cancellation is destructive by design and already discards the run. A child that
        // died from the SIGINT this supervisor sent for a requested stop is a successful stop.
        // Any other non-zero exit is a material transport failure and must not be published as
        // a clean, complete recording, whatever the exit event happened to say.
        let stoppedByUs = supervisor?.terminatedByRequestedStop ?? false
        let failure: String? = (code != 0 && !wasCancelled && !stoppedByUs)
            ? "the bridge process failed (exit code \(code))" : nil
        // The failure classification and the exit code become visible TOGETHER, in one critical
        // section: an observer that sees the exit code (the end-of-run classification, a
        // snapshot) can never see it without the failure it implies.
        lock.lock()
        if let failure {
            if streamFailure == nil { streamFailure = failure }
            if state.failureReason == nil { state.failureReason = failure }
        }
        state.bridgeExitCode = code
        lock.unlock()
        if let failure {
            emit(.log(level: "warn", text: "bridge ended with code \(code)"))
            emit(.error(code: "stream", text: failure))
        }
        queue?.end()
    }

    /// Establishes the bridge child's end before the run is classified. Called once, on
    /// the loop thread, after the read loop ended for any reason.
    ///
    ///   * After the frame stream ended on its own (or a Stop drained it) with no failure, the
    ///     child is given `bridgeExitWaitMillis` to exit. A child that closed stdout but is
    ///     still running has an unknown completion: that is latched as a failure.
    ///   * Whenever the child has not been reaped yet, it is escalated (`cancel()`) and the
    ///     owner waits `bridgeReapBoundMillis` for the reap. If even that elapses, the run is a
    ///     failure that names the child: it is never reported as cleanly finished (or cleanly
    ///     cancelled) while the child may still be running.
    ///
    /// The synchronisation is `waitForReportedEnd`, never the `hasReportedEnd` flag alone:
    /// the supervisor raises that flag just BEFORE it delivers the end report, so a flag-only
    /// check could see "reported" while the exit code was still in flight to the snapshot —
    /// and the classification below would read `exit unknown` for a child whose end had in
    /// fact been observed (surfaced by the SIGINT-death regression). The
    /// wait completes only after the report — exit code recorded, transfer queue ended — has
    /// landed; a zero-timeout wait asks "already fully reported?" without blocking.
    private func settleBridge(reachedEnd: Bool) {
        guard case .usbBridge = source, let bridge else { return }
        if reachedEnd, !isCancelled, currentStreamFailure == nil {
            if !bridge.waitForReportedEnd(timeout: Double(bridgeExitWaitMillis) / 1000) {
                latchStreamFailure("the bridge closed its picture stream but did not exit within "
                    + "\(Self.describe(milliseconds: bridgeExitWaitMillis)); its completion is "
                    + "not known, so the stream is not treated as complete")
            }
        }
        if !bridge.waitForReportedEnd(timeout: 0) {
            bridge.cancel()
            if !bridge.waitForReportedEnd(timeout: Double(bridgeReapBoundMillis) / 1000) {
                let pid = bridge.childProcessIdentifier.map { " (pid \($0))" } ?? ""
                latchStreamFailure("the bridge child\(pid) was not confirmed reaped within "
                    + "\(Self.describe(milliseconds: bridgeReapBoundMillis)) of escalation "
                    + "(SIGTERM, then SIGKILL); it may still be running")
            }
        }
    }

    /// A bridge run that acquired video, was not cancelled and has no latched failure
    /// counts as complete only on the bridge's authoritative, positive completion: the child
    /// was reaped with exit 0 after announcing `ended` with `duration` or `stop_requested` (its
    /// checked stop: writer drained and closed — every terminal path of the bridge announces
    /// itself, and that announcement is also what makes its final loss counters authoritative);
    /// or it died from the very SIGINT of a Stop this pipeline requested. Anything else —
    /// stdout EOF with no announcement, an unknown or non-zero exit — is not completion and is
    /// latched as a failure, so only a verified prefix can be published.
    private func verifyBridgeCompletion() {
        guard case .usbBridge = source, let bridge, currentStreamFailure == nil else { return }
        let snap = snapshot
        let verified: Bool
        switch (snap.bridgeExitCode, snap.bridgeEndReason) {
        case (0?, "duration"?), (0?, "stop_requested"?): verified = true
        case (_?, _): verified = isGracefulStopRequested && bridge.terminatedByRequestedStop
        case (nil, _): verified = false
        }
        if verified, bridge.eventChannelIncomplete {
            latchStreamFailure("the bridge's event channel did not close within "
                + "\(Self.describe(milliseconds: Int(UsbBridgeProcess.stderrDrainBound * 1000))) of its exit; "
                + "its final events may be missing, so completion is not confirmed")
            return
        }
        guard !verified else { return }
        let exit = snap.bridgeExitCode.map { "exit \($0)" } ?? "exit unknown"
        let announced = snap.bridgeEndReason.map { "ended \($0)" } ?? "no ended announcement"
        latchStreamFailure("the bridge did not confirm completion (\(exit), \(announced)); "
            + "the picture stream ended unexpectedly and is not treated as complete")
    }

    // MARK: recording loss evidence

    /// Records which bridge frames the recorder is about to be fed (bridge sources only).
    private func mapRecorderInput(_ pieces: [(bytes: Int, frame: Int)]) {
        guard !pieces.isEmpty else { return }
        lock.lock()
        for piece in pieces where piece.bytes > 0 {
            recorderMappedBytes += piece.bytes
            recorderFrameEnds.append(recorderMappedBytes)
            recorderFrameNumbers.append(piece.frame)
        }
        lock.unlock()
    }

    /// The bridge frame holding byte `offset` of the recorder's input (the last mapped frame
    /// for an offset at or past the end).
    private func recorderFrame(atOffset offset: Int) -> Int? {
        lock.lock(); defer { lock.unlock() }
        guard !recorderFrameEnds.isEmpty else { return nil }
        var low = 0, high = recorderFrameEnds.count - 1
        if offset >= recorderFrameEnds[high] { return recorderFrameNumbers[high] }
        while low < high {
            let mid = (low + high) / 2
            if recorderFrameEnds[mid] > offset { high = mid } else { low = mid + 1 }
        }
        return recorderFrameNumbers[low]
    }

    /// The recording's frames: from the frame holding its first admitted picture's start code
    /// to the frame holding the position that confirmed its last admitted picture's end.
    private func recordingFrameSpan(_ recorder: StreamRecorder) -> ClosedRange<Int>? {
        guard case .usbBridge = source, let bytes = recorder.admittedByteSpan,
              let first = recorderFrame(atOffset: bytes.start),
              let last = recorderFrame(atOffset: bytes.confirmedEnd) else { return nil }
        let span = first...max(first, last)
        lock.lock(); state.recordingFrameSpan = span; lock.unlock()
        return span
    }

    private func recordingLossVerdict(span: ClosedRange<Int>?) -> (RecordingLossAttribution.Verdict, ended: Bool, closed: Bool) {
        evidence.lock()
        var reports = lossReports
        if !evidenceRunEnded, let firstClosing = closingReportIndex {
            reports = Array(reports.prefix(firstClosing))
        }
        let ended = evidenceRunEnded, final = evidenceFinalStatistics, closed = evidenceClosed
        evidence.unlock()
        guard case .usbBridge = source, let span else { return (.clean, ended, closed) }
        lock.lock(); let transfer = bridgeQueue; lock.unlock()
        // stderr can overtake stdout. Wait for the deframer to support a watermark
        // before granting independent coverage, even for an individual Stop.
        if !ended, let delivered = transfer?.framesDelivered, let last = reports.last,
           last.written > delivered {
            reports = Array(reports.prefix { $0.written <= delivered })
        }
        var unpositioned: [String] = []
        if let refused = transfer?.refusedAfterEndUnits, refused > 0 {
            unpositioned.append("\(refused) unit(s) refused after the transfer queue ended")
        }
        let verdict = RecordingLossAttribution.evaluate(
            span: span, reports: reports, consumerShed: transfer?.shedFrames ?? [],
            unpositionedLoss: unpositioned, finalStatistics: final)
        return (verdict, ended, closed)
    }

    /// The publication veto: nil when the evidence shows no transport loss inside the recording;
    /// otherwise why it cannot be published under any name. Recorded in the snapshot.
    private func recordingLossVeto(span: ClosedRange<Int>?, waitingUntil deadline: DispatchTime?) -> String? {
        // A Cancel discards the recording whatever the evidence says: no veto, so the
        // publication boundary sees the interruption and discards (never a retained file).
        if isCancelled { return nil }
        let (verdict, ended, closed) = recordingLossVerdict(span: span)
        let reason: String
        let integrity: RecordingIntegrity
        switch verdict {
        case .clean:
            if case .usbBridge = source {
                lock.lock()
                if state.recordingIntegrity == .none { state.recordingIntegrity = .verified }
                lock.unlock()
            }
            return nil
        case .lostInside(let what):
            integrity = .lossInside
            reason = "the transport lost data inside the recording (\(what)); "
                + "the file is not a verified recording"
        case .lost(let what):
            integrity = .lossPossible
            reason = "the transport reported loss that can fall inside the recording (\(what)); "
                + "the file is not a verified recording"
        case .pending:
            if closed { return nil }   // cancelled: the publication boundary discards the clip
            integrity = .evidenceUnavailable
            if ended {
                // Distinguish a run that never delivered usable final
                // statistics from one whose final evidence was rejected (unreadable lines,
                // out-of-order, bad counter types, inconsistent or unsupported watermarks) —
                // both are evidence-unavailable, each with its truthful reason.
                lock.lock(); let defect = state.bridgeTerminalStatsDefect; lock.unlock()
                if let defect {
                    reason = "the bridge's final statistics are not usable (\(defect)), so loss "
                        + "inside the recording cannot be ruled out; the file is not a verified "
                        + "recording"
                } else {
                    reason = "the run ended without the bridge's final statistics, so loss inside the "
                        + "recording cannot be ruled out; the file is not a verified recording"
                }
            } else if let deadline, DispatchTime.now() < deadline {
                return Self.evidencePending
            } else {
                reason = "the bridge's statistics did not cover the end of the recording within "
                    + "\(Self.describe(milliseconds: recordingEvidenceWaitMillis)), so loss inside it "
                    + "cannot be ruled out; the file is not a verified recording"
            }
        }
        lock.lock()
        if state.recordingTransportLoss == nil { state.recordingTransportLoss = reason }
        if state.recordingIntegrity == .none { state.recordingIntegrity = integrity }
        lock.unlock()
        return reason
    }

    private static let evidencePending = "\u{0}pending"

    /// The veto for a recording stopped mid-session: waits, bounded, until the loss evidence
    /// decides it. Every new report, the end of the run and a Cancel wake it.
    private func awaitRecordingEvidence(span: ClosedRange<Int>?) -> String? {
        let deadline = DispatchTime.now() + .milliseconds(recordingEvidenceWaitMillis)
        while true {
            evidence.lock(); let generation = evidenceGeneration; evidence.unlock()
            let result = recordingLossVeto(span: span, waitingUntil: deadline)
            if result != Self.evidencePending { return result }
            evidence.lock()
            let wallDeadline = Date(timeIntervalSinceNow: max(0, Double(Int64(deadline.uptimeNanoseconds)
                - Int64(DispatchTime.now().uptimeNanoseconds)) / 1e9))
            if evidenceGeneration == generation {
                // Deframes can catch up without another statistics event.
                _ = evidence.wait(until: min(wallDeadline, Date(timeIntervalSinceNow: 0.05)))
            }
            evidence.unlock()
        }
    }

    private func noteLossReport(_ fields: [String: Any]) {
        evidence.lock()
        defer {
            evidenceGeneration += 1
            evidence.broadcast()
            evidence.unlock()
        }
        guard !evidenceRunEnded, evidenceTerminalDefect == nil else { return }
        guard !evidenceEndedObserved else {
            evidenceTerminalDefect = "it arrived after the bridge's end announcement"
            return
        }
        do {
            let statistics = try BridgeStatistics(fields, previous: latestStatistics)
            latestStatistics = statistics
            lossReports.append(statistics.report)
        } catch {
            evidenceTerminalDefect = (error as? BridgeStatistics.Invalid)?.reason ?? "invalid statistics"
        }
    }

    /// The bridge writer's queue bound (gl_usb_bridge.QUEUE_UNITS).
    static let bridgeWriterQueueBound = 120

    /// Publish the checked close and its diagnostics before waking a pending Stop.
    private func markEvidenceFinal() {
        var final = true
        if case .usbBridge = source {
            let announced = snapshot.bridgeEndReason != nil
            let channelClosed = !(bridge?.eventChannelIncomplete ?? false)
            let malformed = bridge?.malformedEventLineCount ?? 0
            lock.lock(); let queue = bridgeQueue; lock.unlock()
            let delivered = queue?.framesDelivered ?? 0
            let bytes = queue?.bytesDelivered ?? 0
            evidence.lock()
            var defect = evidenceTerminalDefect
            if malformed > 0 {
                defect = "\(malformed) unreadable event line(s) arrived on the bridge's "
                    + "event channel, so its final statistics cannot be trusted"
            }
            // A rejected replacement cannot promote the preceding periodic sample.
            // Keep valid earlier coverage, but never let a rejected final report pass
            // through the independent watermark path.
            if let index = lossReports.firstIndex(where: { $0.written > delivered }) {
                lossReports.removeSubrange(index...)
            }
            if let first = closingReportIndex, defect != nil || !announced || !channelClosed {
                lossReports = Array(lossReports.prefix(first))
            }
            if defect == nil, let latestStatistics,
               let reason = latestStatistics.terminalDefect(delivered: delivered, bytes: bytes) {
                defect = reason
                if lossReports.last == latestStatistics.report { lossReports.removeLast() }
            }
            final = announced && channelClosed && latestStatistics != nil && defect == nil
            evidence.unlock()
            if let defect {
                lock.lock(); state.bridgeTerminalStatsDefect = defect; lock.unlock()
            }
        }
        evidence.lock()
        evidenceRunEnded = true
        evidenceFinalStatistics = final
        evidenceGeneration += 1
        evidence.broadcast()
        evidence.unlock()
    }

    // MARK: observation

    private var isCancelled: Bool { lock.lock(); defer { lock.unlock() }; return cancelled }
    /// `streamFailure` is written under `lock` by the loop thread, the bridge's event and
    /// termination threads; every read takes the lock too.
    private var currentStreamFailure: String? { lock.lock(); defer { lock.unlock() }; return streamFailure }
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
        if let frame = currentChunkFrame { pendingLeadInFrames.append((data.count, frame)) }
        if timingLeadIn.count > timingLeadInBound {
            let excess = timingLeadIn.count - timingLeadInBound
            timingLeadIn.removeFirst(excess)
            timingLeadInShedBytes += excess
            var remaining = excess
            while remaining > 0, !pendingLeadInFrames.isEmpty {
                if pendingLeadInFrames[0].bytes <= remaining {
                    remaining -= pendingLeadInFrames.removeFirst().bytes
                } else {
                    pendingLeadInFrames[0].bytes -= remaining
                    remaining = 0
                }
            }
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
            state.receivePicturesSeen = outcomes.picturesSeen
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
            state.recordingPicturesSeen = recorder.receiveOutcomes.picturesSeen
            state.picturesOfferedToRecorder = stats.samplesOffered
            state.picturesAcceptedByRecorder = stats.samplesQueued
            state.picturesOfferedBeforeRecordingStart = stats.offeredBeforeStart
            state.picturesOfferedAfterRecordingEnd = stats.offeredAfterFinish
            state.picturesSuppressedAfterLoss = stats.samplesSuppressedAfterLoss
            state.picturesSuppressedAfterFailure = stats.samplesSuppressedAfterFailure
            state.picturesDroppedForOverflow = stats.samplesDroppedForOverflow
            state.picturesDiscardedOnLoss = stats.samplesDiscardedOnLoss
            state.picturesCancelledAtTermination = stats.samplesCancelled
            state.picturesTerminalFailure = stats.samplesTerminalFailure
            state.recorderLossReason = recorder.lossReason
            // The RECORDER's own session exclusions, distinct from the playback ones.
            let own = recorder.receiveOutcomes
            state.recordingLeadInPicturesExcluded = own.leadInPicturesExcluded
            state.recordingPreSyncPicturesExcluded = own.preSyncPicturesExcluded
            state.recordingPicturesBeyondInterval = own.cutoffPicturesExcluded
            state.recordingPicturesRejectedUnsupported = own.unsupportedPicturesTotal
            state.recordingBuildFailures = own.buildFailures
            state.recordingPicturesWithheld = max(0, own.picturesSeen - own.samplesEmitted)
            state.recordingCutoffWithheldPictures = own.cutoffWithheldOpenPictures
            state.recordingDiscardedTailBytes = own.retainedDiscardedBytes
        }
        if let bridgeQueue {
            state.transferDropped = bridgeQueue.droppedUnits
            state.transferDroppedBytes = bridgeQueue.droppedUnitBytes
            state.transferRefusedAfterEnd = bridgeQueue.refusedAfterEndUnits
        }
        lock.unlock()
    }

    /// The first point at which the two receive sessions parsed different picture counts for
    /// the same fed bytes. Both are fed identical `Data`, so any divergence is a fan-out defect
    /// and is reported instead of being left to look like a recording shortfall. Checked only
    /// while both consumers are being fed and no loss is latched (otherwise the divergence is
    /// the already-reported consequence of that loss).
    private func noteFeedParity() {
        guard currentStreamFailure == nil, let recorder, recorder.lossReason == nil,
              let session = playbackSession else { return }
        let recording = recorder.receiveOutcomes.picturesSeen
        let playback = session.outcomes.picturesSeen
        guard recording != playback else { return }
        lock.lock()
        if state.sessionPictureParityMismatch == nil {
            state.sessionPictureParityMismatch = "the recording session parsed \(recording) "
                + "pictures and the playback session \(playback) from the same input"
        }
        lock.unlock()
    }

    /// Where the accounting is checked. Before publication a violation is latched as a
    /// material stream failure, so the recording can only be published as its validated
    /// prefix, never as a complete one. After finalisation the numbers are final and a
    /// violation forces a failed exit — an invariant violation is never a diagnostic warning.
    private enum AccountingPhase { case beforePublication, afterFinalisation }

    /// Checks the picture-accounting invariants of both sessions and of the recorder's
    /// offer/queue buckets, and the fan-out parity invariant. Called with the pipeline lock
    /// held (it reads `state.sessionPictureParityMismatch`); the recorder accessors it uses
    /// take the recorder lock, which never reaches back into this lock.
    ///
    /// The recorder's ledger (stats and pending depth) is read in one snapshot under one recorder
    /// lock: the writer pump legitimately drains between two separate accessor calls, which made
    /// a healthy, draining recording look one picture short.
    private func accountingProblems(_ phase: AccountingPhase) -> [String] {
        var problems: [String] = []
        guard let recorder else { return problems }
        let outcomes = recorder.receiveOutcomes
        if outcomes.picturesAccountedFor != outcomes.picturesSeen {
            problems.append("recording receiver: \(outcomes.picturesSeen) pictures seen but "
                + "\(outcomes.picturesAccountedFor) accounted for")
        }
        if outcomes.picturesSeen != outcomes.samplesEmitted
            + outcomes.leadInPicturesExcluded + outcomes.preSyncPicturesExcluded
            + outcomes.cutoffPicturesExcluded + outcomes.buildFailures
            + outcomes.unsupportedPicturesTotal {
            problems.append("recording receiver: the exclusion buckets do not sum to the "
                + "pictures seen")
        }
        // One snapshot: the writer pump cannot advance between the stats and pending reads.
        // Pending work at the initial finalisation boundary is legitimate — the
        // `beforePublication` phase includes it in the queue invariant; `afterFinalisation`
        // expects it to be zero.
        let (stats, pendingDepth) = recorder.statsWithPending
        let pending = phase == .beforePublication ? pendingDepth : 0
        let offerTotal = stats.offeredBeforeStart + stats.offeredAfterFinish
            + stats.samplesSuppressedAfterLoss + stats.samplesSuppressedAfterFailure
            + stats.samplesDroppedForOverflow + stats.samplesQueued
        if offerTotal != stats.samplesOffered {
            problems.append("recorder offers: \(stats.samplesOffered) offered but "
                + "\(offerTotal) in the offer buckets")
        }
        let queueTotal = stats.picturesWritten + stats.samplesTerminalFailure
            + stats.samplesCancelled + stats.samplesDiscardedOnLoss + pending
        if queueTotal != stats.samplesQueued {
            problems.append("recorder queue: \(stats.samplesQueued) accepted but "
                + "\(queueTotal) in the write buckets"
                + (phase == .beforePublication ? " (including \(pending) still pending)" : ""))
        }
        if phase == .afterFinalisation, pendingDepth != 0 {
            problems.append("recorder queue: \(pendingDepth) samples still pending "
                + "after finalisation")
        }
        if let parity = state.sessionPictureParityMismatch { problems.append(parity) }
        if let session = playbackSession {
            let played = session.outcomes
            if played.picturesAccountedFor != played.picturesSeen {
                problems.append("playback receiver: \(played.picturesSeen) pictures seen but "
                    + "\(played.picturesAccountedFor) accounted for")
            }
        }
        return problems
    }

    /// Runs the invariant check and gives it a consequence. `beforePublication` latches a
    /// stream failure (the recorder then publishes only the validated contiguous prefix);
    /// `afterFinalisation` records an explicit failure reason. Either way the run cannot end as
    /// a complete success with an unreconciled ledger.
    private func checkPictureAccounting(_ phase: AccountingPhase) {
        lock.lock()
        let problems = accountingProblems(phase)
        if !problems.isEmpty {
            let text = problems.joined(separator: "; ")
            if state.pictureAccountingMismatch == nil { state.pictureAccountingMismatch = text }
            if state.failureReason == nil {
                state.failureReason = "picture accounting does not reconcile: \(text)"
            }
            lock.unlock()
            emit(.log(level: "warn", text: "picture accounting does not reconcile: \(text)"))
            switch phase {
            case .beforePublication:
                latchStreamFailure("picture accounting does not reconcile: \(text)")
            case .afterFinalisation:
                emit(.error(code: "accounting", text: text))
            }
            return
        }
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