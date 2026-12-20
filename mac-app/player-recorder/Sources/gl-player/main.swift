// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// gl-player (MAC264-C): the issue #264 playback command. It plays an Annex-B H.264 stream
// from a file or a pipe through the Mac's own decoder, with the explicit rate the caller
// states, at the stream's own pace, and no recorder (recording is a separate part).
//
//   gl-player play stream.h264 --fps 30      cat stream.h264 | gl-player play - --fps 30
//   gl-player play stream.h264 --fps 30000/1001 --max-seconds 0.2 --window
//
// Reads happen on a reader thread with a bounded poll (the main run loop stays responsive
// and a blocked pipe can be cancelled) and decode stays off the main thread. The summary
// separates delivered, decoded, enqueued, refused and unknown: enqueue is not presentation.
import AVFoundation
import AppKit
import CoreMedia
import Foundation
import GogglesLinkPlayback
import GogglesLinkPlayer

struct Arguments {
    var command: String?
    var input: String?
    var framesPerSecond: String?
    var maxSeconds: String?
    var window = false
    var softwareFallback = false
    var help = false
    var problem: String?

    init(_ argv: [String]) {
        var index = 0
        while index < argv.count {
            let argument = argv[index]
            let next = index + 1 < argv.count ? argv[index + 1] : nil
            switch argument {
            case "--fps":
                if let next, !next.hasPrefix("--") { index += 1; framesPerSecond = next }
                else { problem = problem ?? "--fps needs an explicit rate (30, 29.97, 30000/1001)" }
            case "--max-seconds":
                if let next, !next.hasPrefix("--") { index += 1; maxSeconds = next }
                else { problem = problem ?? "--max-seconds needs an explicit duration (0.2)" }
            case "--window": window = true
            case "--software-fallback": softwareFallback = true
            case "--help", "-h": help = true
            default:
                if argument == "-" || !argument.hasPrefix("-") {
                    if command == nil { command = argument }
                    else if input == nil { input = argument }
                    else { problem = problem ?? "unexpected argument \(argument)" }
                } else {
                    problem = problem ?? "unknown argument \(argument)"
                }
            }
            index += 1
        }
        if !help, problem == nil, let command, command != "play" {
            problem = "unknown command \(command) (the only command is play)"
        }
    }
}

enum Usage {
    static let text = """
        usage: gl-player play <stream.h264 | -> --fps RATE [--max-seconds DURATION]
                              [--window] [--software-fallback]
               gl-player --help

        play   decode the stream with the Mac's own H.264 decoder and show it live, at the
               stream's pace. "-" reads from standard input (a pipe).

        --fps RATE            required. The stream's exact rate ("30", "29.97", "30000/1001");
                              there is no default, because a wrong rate plays at the wrong speed.
        --max-seconds N       stop at A's exact slot limit.
        --window              attach the pictures to a window (needs a window server).
        --software-fallback   allow a software decoder when hardware is refused; without it a
                              refused hardware session is an explicit skip, never a fallback.

        Recoverable picture loss (refused sample, missed callback, a known loss, display
        backpressure) is counted in the summary and is not a failure, provided the decoder is
        playing again when the stream ends.
        Exit 0 on a clean end. Exit 1 on: an unreadable input, a feed or construction error, a
        run that delivered no pictures, a run that decoded nothing, an unavailable decoder, a
        stream whose parameter sets changed mid-stream (output cannot resume in that session),
        a stream that ended with synchronization unresolved, a stream that ended while the
        decoder was still waiting for a validated IDR, or an expired sync window. Exit 2 on a
        usage error. Ctrl-C ends the run and is not a failure (a latched failure, such as a
        parameter-set change, is still reported when it preceded the interrupt).
        """
}

final class RunFlags: @unchecked Sendable {
    private let lock = NSLock()
    private var state = (cancelled: false, inputFailed: false, feedFailed: false)
    var cancelled: Bool { lock.lock(); defer { lock.unlock() }; return state.cancelled }
    var inputFailed: Bool { lock.lock(); defer { lock.unlock() }; return state.inputFailed }
    var feedFailed: Bool { lock.lock(); defer { lock.unlock() }; return state.feedFailed }
    func cancel() { lock.lock(); state.cancelled = true; lock.unlock() }
    func noteInputFailed() { lock.lock(); state.inputFailed = true; lock.unlock() }
    func noteFeedFailed() { lock.lock(); state.feedFailed = true; lock.unlock() }
}

func describe(_ end: SelectionEnd) -> String {
    switch end {
    case .active: return "still active"
    case .endOfStream: return "end of stream"
    case .durationLimitReached: return "duration limit reached"
    case .recordingCutoff: return "recording cutoff at a confirmed picture boundary"
    case .aborted(let reason): return "aborted: \(reason)"
    case .failed(let reason): return "failed: \(reason)"
    }
}

func describe(_ state: H264SampleDecoder.State) -> String {
    switch state {
    case .idle: return "idle"
    case .awaitingValidatedIDR(let reason): return "awaiting a validated IDR (\(reason))"
    case .active: return "active"
    case .unavailable(let reason): return "unavailable (\(reason))"
    case .stopped: return "stopped"
    }
}

func report(_ text: String) {
    FileHandle.standardError.write(Data((text + "\n").utf8))
}

/// Real-time pacing is shared with the integrated pipeline (`StreamPacing`): pictures are
/// offered at the stream's own rate, so the display path sees what a live wire would.
/// Waiting is sliced and cancellation aware.

@MainActor
func attachWindow(_ layer: AVSampleBufferDisplayLayer) {
    let app = NSApplication.shared
    app.setActivationPolicy(.regular)
    let rect = NSRect(x: 0, y: 0, width: 960, height: 540)
    let window = NSWindow(contentRect: rect, styleMask: [.titled, .closable, .resizable],
                          backing: .buffered, defer: false)
    window.title = "Goggles Link — gl-player"
    let view = NSView(frame: rect)
    view.wantsLayer = true
    layer.frame = rect
    view.layer?.addSublayer(layer)
    window.contentView = view
    window.orderFrontRegardless()
}

@MainActor
func runPlayback(_ arguments: Arguments) -> Int32 {
    if arguments.help { print(Usage.text); return 0 }
    if let problem = arguments.problem {
        report("gl-player: \(problem)")
        return 2
    }
    guard let input = arguments.input else {
        report(Usage.text)
        return 2
    }
    guard let rateText = arguments.framesPerSecond else {
        report("gl-player: --fps is required: give the stream's exact rate (30, 29.97, 30000/1001)")
        return 2
    }
    let rate: VideoRate
    switch VideoRate.parse(rateText) {
    case .success(let parsed): rate = parsed
    case .failure(let reject):
        report("gl-player: --fps \(rateText) refused: \(reject.reason)")
        return 2
    }
    var limit: ExactDuration?
    if let text = arguments.maxSeconds {
        switch ExactDuration.parse(text) {
        case .success(let parsed): limit = parsed
        case .failure(let reject):
            report("gl-player: --max-seconds \(text) refused: \(reject.reason)")
            return 2
        }
    }
    let descriptor = input == "-" ? dup(STDIN_FILENO) : open(input, O_RDONLY)
    guard descriptor >= 0 else {
        report("gl-player: cannot open \(input) (errno \(errno))")
        return 1
    }

    // Cancellation is armed before anything slow is created: a SIGINT that arrives while
    // the player or its layer is being set up must still end the run, not be lost.
    let flags = RunFlags()
    let reader = ChunkReader(fileDescriptor: descriptor)
    signal(SIGINT, SIG_IGN)
    let interrupt = DispatchSource.makeSignalSource(signal: SIGINT, queue: .main)
    interrupt.setEventHandler {
        flags.cancel()
        reader.cancel()
    }
    interrupt.resume()

    let receiver = SerializedReceiveSession(ReceiveSession(rate: rate, limit: limit))
    let sink = AVSampleBufferDisplaySink()
    var configuration = H264SampleDecoder.Configuration()
    configuration.allowSoftwareFallback = arguments.softwareFallback
    let player = StreamPlayer(display: sink,
                              decoder: H264SampleDecoder(configuration: configuration))
    let pacing = StreamPacing()
    let done = DispatchSemaphore(value: 0)

    player.start()
    if arguments.window { attachWindow(sink.layer) }

    // The batch sync accounting is shared with the integrated pipeline (one implementation,
    // unit-tested on its own); the command supplies the real-time pacing as the play step.
    let driver = PlaybackBatchDriver(player: player, rate: rate)
    let play: @Sendable (ReceiveSample) -> Bool = { sample in
        guard player.ingest(sample) else { return false }
        let picture = CMSampleBufferGetPresentationTimeStamp(sample.sample)
        return pacing.wait(for: picture, cancelled: { flags.cancelled })
    }

    DispatchQueue.global(qos: .userInitiated).async {
        var reachedEnd = false
        var stopReason: String?

        // The stream starts out waiting for its first validated IDR: the join window runs from here.
        driver.beginJoin()
        readLoop: while !flags.cancelled {
            switch reader.readChunk() {
            case .chunk(let data):
                do {
                    let samples = try receiver.feed(data)
                    guard driver.handleBatch(samples, outcomes: receiver.outcomes, play: play) else {
                        if !flags.cancelled {
                            stopReason = player.stats.syncWindowExhausted
                                ? "the sync window ended without a validated IDR"
                                : "the player cannot continue"
                        }
                        break readLoop
                    }
                    // A permanent parameter-set change ends output for this session.
                    // The batch's samples (all from before the change) were just played,
                    // so nothing delivered is left unplayed; stop feeding now and latch
                    // the reason so a later interrupt cannot hide it.
                    let changed = receiver.outcomes.unsupportedParameterSetChangePictures
                    if changed > 0 {
                        stopReason = "the stream's parameter sets changed: \(changed) "
                            + "pictures after the change were rejected by the receiver and not played"
                        break readLoop
                    }
                } catch {
                    report("gl-player: feed failed: \(error)")
                    flags.noteFeedFailed()
                    stopReason = "feed failed: \(error)"
                    break readLoop
                }
            case .waiting:
                continue
            case .endOfFile:
                reachedEnd = true
                break readLoop
            case .cancelled:
                break readLoop
            case .failed(let code):
                report("gl-player: input read failed (errno \(code))")
                flags.noteInputFailed()
                stopReason = "read failed (errno \(code))"
                break readLoop
            }
        }
        if reachedEnd, !flags.cancelled {
            do {
                let tail = try receiver.finish()
                _ = driver.handleBatch(tail, outcomes: receiver.outcomes, play: play)
            } catch {
                report("gl-player: finish failed: \(error)")
                flags.noteFeedFailed()
                receiver.abort(reason: "finish failed: \(error)")
            }
        } else if let stopReason {
            // A latched failure keeps its reason even if a late interrupt arrives.
            receiver.abort(reason: stopReason)
        } else if flags.cancelled {
            receiver.abort(reason: "cancelled")
        }
        reader.close()
        done.signal()
    }

    // The main run loop presents the layer and handles Ctrl-C while the reader works.
    while done.wait(timeout: .now() + 0.05) == .timedOut {
        RunLoop.main.run(mode: .default, before: Date(timeIntervalSinceNow: 0.02))
    }
    // A natural end gives the display queue a bounded moment to hand its tail to the layer.
    if !flags.cancelled {
        let until = Date(timeIntervalSinceNow: 0.5)
        while player.stats.queuedFrames > 0, Date() < until {
            player.requestPump()
            RunLoop.main.run(mode: .default, before: Date(timeIntervalSinceNow: 0.01))
        }
    }
    let beforeStop = player.stats      // `stop` ends the decoder: read its end state first
    player.stop()
    interrupt.cancel()

    let stats = player.stats
    let outcomes = receiver.outcomes
    let decoderStats = stats.decoder
    let acceleration = decoderStats.acceleration.map {
        switch $0 {
        case .hardware: return "hardware"
        case .softwareFallback: return "software fallback"
        case .requiredButRefused: return "hardware refused, no fallback"
        }
    } ?? "not reached"
    let reported = decoderStats.hardwareDecoderReported.map { $0 ? "reports hardware" : "reports software" }
        ?? "no report"
    let layer = stats.layerStatus == .rendering ? "rendering"
        : stats.layerStatus == .failed ? "failed" : "unknown"
    print("""
        gl-player playback (offline; no recorder)
          stream: \(receiver.deliveredSamples) delivered, \(outcomes.picturesSeen) pictures seen, end: \(describe(outcomes.end))
          decoder: \(stats.picturesDecoded) decoded, \(decoderStats.submits) submits, \(decoderStats.callbacks) callbacks, \(decoderStats.nilCallbacks) empty, \(decoderStats.degradations) degradations, \(decoderStats.recoveries) recoveries, \(decoderStats.missedCallbacks) missed callbacks, \(decoderStats.picturesDroppedAwaitingIDR) awaiting a validated IDR
          decoder at end: \(describe(beforeStop.decoder.state))
          acceleration: \(acceleration); session \(reported) (property status \(decoderStats.accelerationPropertyStatus.map { String($0) } ?? "n/a"), real-time status \(decoderStats.realTimePropertyStatus.map { String($0) } ?? "n/a"))
          player: \(stats.picturesEnqueued) enqueued, \(stats.picturesRefused) refused, \(stats.picturesShed) shed, \(stats.picturesDiscardedStale) stale, \(stats.picturesDiscardedAtStop) dropped at stop, \(stats.presentationUnknown) presentation unknown, queue peak \(stats.maxQueuedFrames) frames/\(stats.maxQueuedBytes) bytes/\(String(format: "%.3f", stats.maxQueuedAge)) s
          layer: \(layer)\(stats.layerFailure.map { " (\($0))" } ?? "")
        """)
    if let first = stats.firstFramePTS {
        print("          first frame: stream \(String(format: "%.3f", CMTimeGetSeconds(first))) s")
    }
    // The receiver's exclusion buckets, so a user can see why pictures were not
    // delivered (a parameter-set change is visible here, not a silent freeze).
    print("          receiver exclusions: lead-in \(outcomes.leadInPicturesExcluded), "
        + "pre-sync \(outcomes.preSyncPicturesExcluded), "
        + "B/non-IP \(outcomes.unsupportedBOrNonIPPictures), field \(outcomes.unsupportedFieldPictures), "
        + "inconsistent \(outcomes.unsupportedInconsistentPictures), "
        + "parameter-set change \(outcomes.unsupportedParameterSetChangePictures), "
        + "uncertain \(outcomes.unsupportedUncertainPictures), profile \(outcomes.unsupportedProfilePictures); "
        + "frame_num discontinuities \(outcomes.frameNumDiscontinuitiesObserved)")
    if receiver.feedFailures > 0 {
        print("          note: \(receiver.feedFailures) feed call(s) threw; samples built before a throw stay A's diagnostic samplesEmitted = \(outcomes.samplesEmitted)")
    }

    let summary = PlaybackRun.summary(
        delivered: receiver.deliveredSamples, stats: beforeStop, end: outcomes.end,
        inputFailed: flags.inputFailed || flags.feedFailed, cancelled: flags.cancelled,
        parameterSetChangePictures: outcomes.unsupportedParameterSetChangePictures)
    let failures = PlaybackRun.failures(summary)
    if !failures.isEmpty {
        report("gl-player: FAILED: \(failures.joined(separator: "; "))")
        return 1
    }
    return 0
}

// Read at the command's own entry point, never through a shared static property.
exit(MainActor.assumeIsolated {
    runPlayback(Arguments(Array(ProcessInfo.processInfo.arguments.dropFirst())))
})
