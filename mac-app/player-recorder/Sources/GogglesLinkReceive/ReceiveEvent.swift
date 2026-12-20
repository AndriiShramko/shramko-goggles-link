// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The observable events and snapshot of one integrated receive run. The
// headless command encodes these as JSON lines on stdout (the backend event style); the
// native app consumes them directly to drive its state. Enqueue is never presentation:
// the snapshot separates delivered, decoded, enqueued and presentation-unknown counts.
import Foundation
import GogglesLinkPlayback
import GogglesLinkPlayer
import GogglesLinkRecorder

public enum ReceiveState: String, Sendable, Equatable {
    case starting
    case waitingVideo
    /// Initial acquisition: waiting for the first validated IDR (a startup state, not a
    /// recovery failure). Bounded by the pipeline's monotonic acquisition deadline.
    case waitingForVideo
    case streaming
    case stopping
    case stopped
    case failed
}

/// The recording's terminal outcome, reported once the recorder finalises.
public enum RecordingOutcome: Sendable, Equatable {
    case none
    case published(path: String)
    case publishedIncomplete(path: String, reason: String)
    case cancelled
    case failed(reason: String, retained: String?)
}

/// What the transport's evidence established about a recording from the USB bridge.
public enum RecordingIntegrity: String, Sendable, Equatable {
    /// Not decided yet, or not a bridge recording (a file or pipe source has no transport loss
    /// evidence to check).
    case none
    /// The evidence covers the recording and shows no loss that can fall inside it.
    case verified
    /// Loss lies inside the recording (its position is certain).
    case lossInside = "loss-inside"
    /// Loss can fall inside the recording: its possible positions reach past an edge (the
    /// margin is conservative), or it cannot be positioned at all.
    case lossPossible = "loss-possible"
    /// No conclusion is possible: the bridge's final statistics did not arrive, its event
    /// channel did not close completely, or the evidence did not cover the recording in time.
    case evidenceUnavailable = "evidence-unavailable"
}

/// A locked, value snapshot of the whole pipeline: playback, recording, arrival diagnostics
/// and the latched failure reason. Every count keeps the component's own meaning.
public struct ReceiveSnapshot: Sendable, Equatable {
    public var state: ReceiveState = .starting
    public var rate: VideoRate?
    public var rateSource: ReceiveTiming.RateSource?
    // Playback (the player's own accounting).
    public var samplesDelivered: Int = 0
    public var picturesDecoded: Int = 0
    public var picturesEnqueued: Int = 0
    public var picturesShed: Int = 0
    public var picturesRefused: Int = 0
    public var picturesDiscardedStale: Int = 0
    public var picturesDiscardedAtStop: Int = 0
    public var presentationUnknown: Int = 0
    public var playerPhase: StreamPlayer.Phase = .idle
    public var decoderAcceleration: String?
    // Receiver exclusions (visible, never a silent freeze).
    public var parameterSetChangePictures: Int = 0
    public var preSyncPicturesExcluded: Int = 0
    public var leadInPicturesExcluded: Int = 0
    public var frameNumDiscontinuities: Int = 0
    // Recording.
    public var recordingActive: Bool = false
    public var picturesWritten: Int = 0
    public var bytesWritten: Int = 0
    public var pendingHighWaterPictures: Int = 0
    public var pendingHighWaterBytes: Int = 0
    public var recordingOutcome: RecordingOutcome = .none
    // Recording accounting: the recorder's own offer/queue buckets, so "written fewer than the
    // playback path saw" is explainable instead of ambiguous. Each offered sample is in exactly
    // one offer bucket; each queued sample ends in exactly one queue bucket.
    /// Pictures the recorder's own receive session parsed (the denominator for recording).
    public var recordingPicturesSeen: Int = 0
    /// Pictures the playback receive session parsed. Equal to `recordingPicturesSeen` while both
    /// were fed the same bytes; the pipeline reports the first divergence instead of hiding it.
    public var receivePicturesSeen: Int = 0
    /// Pictures the recorder's session selected and offered to the writer (eligible for recording).
    public var picturesOfferedToRecorder: Int = 0
    /// Offered pictures accepted into the writer's pending queue.
    public var picturesAcceptedByRecorder: Int = 0
    /// Offered before the recording started (excluded before the interval).
    public var picturesOfferedBeforeRecordingStart: Int = 0
    /// Offered after the recording interval ended.
    public var picturesOfferedAfterRecordingEnd: Int = 0
    /// Offered but suppressed because a loss was already latched (dependent writes prohibited).
    public var picturesSuppressedAfterLoss: Int = 0
    /// Offered but suppressed because the writer failed terminally.
    public var picturesSuppressedAfterFailure: Int = 0
    /// Dropped at the recorder's own pending bound (a detected loss, never silent).
    public var picturesDroppedForOverflow: Int = 0
    /// Queued successors discarded when a loss was latched.
    public var picturesDiscardedOnLoss: Int = 0
    /// Queued but never attempted because the run was cancelled (pending work at termination).
    public var picturesCancelledAtTermination: Int = 0
    /// Queued samples the writer failed terminally on (a recorder admission/write failure).
    public var picturesTerminalFailure: Int = 0
    // The RECORDER's own receiver exclusions. They are separate from the playback
    // session's `leadInPicturesExcluded`/`preSyncPicturesExcluded`: the recorder can be armed at
    // a different moment, so its own exclusion reasons must be distinguishable.
    /// Pictures the recorder's session withheld before its origin IDR (its own lead-in).
    public var recordingLeadInPicturesExcluded: Int = 0
    /// Pictures the recorder's session withheld for want of a validated IDR after a loss.
    public var recordingPreSyncPicturesExcluded: Int = 0
    /// Pictures the recorder's session excluded because the selection had already ended.
    public var recordingPicturesBeyondInterval: Int = 0
    /// Pictures the recorder's session rejected as unsupported (B/field/profile/uncertain/...).
    public var recordingPicturesRejectedUnsupported: Int = 0
    /// Sample constructions the recorder's session failed.
    public var recordingBuildFailures: Int = 0
    /// Pictures the recorder's session parsed but never selected (the sum of the four above).
    /// `recordingPicturesSeen == picturesOfferedToRecorder + recordingPicturesWithheld`.
    public var recordingPicturesWithheld: Int = 0
    /// A "stop recording" whose source stalled before the next unit confirmed the last
    /// picture: that unconfirmed picture was withheld (never in `recordingPicturesSeen`).
    public var recordingCutoffWithheldPictures: Int = 0
    /// A stopped recording has been sealed and is waiting for the transport's loss evidence to
    /// cover its end (`recordingOutcome` is still `.none`). Neither Saved nor failed yet.
    public var recordingVerificationPending: Bool = false
    /// What the transport's loss evidence established about the recording. Only `.verified`
    /// allows it to be Saved; the others keep it unpublished with their own reason.
    public var recordingIntegrity: RecordingIntegrity = .none
    /// Increases with every snapshot taken: a consumer that receives snapshots from several
    /// threads keeps the newest and never lets an older one overwrite it.
    public var sequence: Int = 0
    /// Set when the raw evidence capture could not be written: the capture is incomplete and
    /// the run fails.
    public var rawCaptureFailure: String?
    /// Bytes the recorder's session still held when its selection ended without a flush
    /// (after a cutoff boundary, an abort): discarded and counted, never written.
    public var recordingDiscardedTailBytes: Int = 0
    /// The recording's span in the bridge's frame stream (first...last frame), the interval
    /// loss attribution was judged on. Nil for other sources and before a picture was admitted.
    public var recordingFrameSpan: ClosedRange<Int>?
    /// The pending queue's depth when the recording was finalised (in-flight work, drained by
    /// a clean finish: a nonzero value here is evidence, not a loss).
    public var pendingPicturesAtTermination: Int = 0
    /// The recorder's first latched loss reason (nil for a clean recording).
    public var recorderLossReason: String?
    /// Where the recording interval ended, stated explicitly (never inferred from counts).
    public var recordingIntervalEnd: String = "none"
    /// Non-nil when a receiver picture-accounting invariant does not hold (a defect signal).
    public var pictureAccountingMismatch: String?
    /// Non-nil when the playback and recording sessions parsed different picture counts for
    /// the same fed bytes (a fan-out defect signal, not a presentation loss).
    public var sessionPictureParityMismatch: String?
    // Arrival diagnostics (not presentation).
    public var arrival: ArrivalDiagnostics = ArrivalDiagnostics()
    /// Delivered-picture cadence (actual picture rate over wall time; diagnostic, not a clock).
    public var cadence: PictureCadence = PictureCadence()
    /// True once the first validated IDR established media acquisition (independent of the
    /// bridge transport state). The media state stays waitingForVideo until this is true.
    public var videoAcquired: Bool = false
    /// Monotonic seconds from the read-loop start to the first validated IDR (nil until then).
    public var acquisitionElapsed: Double?
    // Transport bridge counters (when the source is the USB bridge). Each counter keeps its
    // own stage's meaning: zero writer-queue drops does NOT establish a lossless stream.
    public var bridgeUnits: Int = 0
    /// Bridge WRITER-QUEUE sheds (the bounded stdout queue). Stage: bridge writer.
    public var bridgeDropped: Int = 0
    /// LiveProtocol REASSEMBLY losses (units forgotten before all parts arrived), cumulative
    /// across stall re-subscriptions. Stage: protocol reassembly.
    public var bridgeProtocolDropped: Int = 0
    /// Transport framing stray-byte recoveries. Stage: USB framing.
    public var bridgeFramingResyncs: Int = 0
    public var bridgeFramingSkippedBytes: Int = 0
    public var bridgeFramingErrors: Int = 0
    /// Units the bridge refused after a terminal output error (bridge `refused_after_error`).
    public var bridgeRefusedAfterError: Int = 0
    /// Picture stalls the bridge recovered from by re-subscribing (bridge `stalls`).
    public var bridgeStalls: Int = 0
    /// Why the recording was withheld because the transport reported loss inside the
    /// recording interval (nil when it reported none). Units are not pictures; see the reason.
    public var recordingTransportLoss: String?
    /// Swift transfer-queue sheds (the bounded bridge-reader → read-loop queue). Stage: transfer.
    public var transferDropped: Int = 0
    /// Units the bridge delivered that were still queued when the run ended. Zero for a clean
    /// end (the queue is drained before EOF); nonzero is pending transport work, never a
    /// presentation loss.
    public var transferPendingAtEnd: Int = 0
    /// Units offered to the transfer queue after it was ended. Always zero unless the
    /// supervisor's ownership contract is broken (the reader thread is the only producer).
    public var transferRefusedAfterEnd: Int = 0
    /// Bytes shed by the transfer queue's own byte bound, distinct from `transferDropped`
    /// which counts the shed units.
    public var transferDroppedBytes: Int = 0
    /// The bridge transport state (starting/waiting_video/streaming/stopping/stopped), observed
    /// independently of media acquisition. Transport data flow ≠ media acquisition.
    public var transportState: String?
    /// The bridge's announced reason for ending (duration/stop_requested/transport_failure/…),
    /// from its explicit terminal `ended` event. Distinguishes a deliberate duration expiry
    /// from an unexpected EOF. Nil for a non-bridge source or before the bridge ends.
    public var bridgeEndReason: String?
    /// The bridge process exit code (nil while running / for a non-bridge source).
    public var bridgeExitCode: Int32?
    /// Why the bridge's terminal statistics were rejected as unusable at the run's end:
    /// unreadable event lines, a report that followed the end announcement,
    /// a non-integer counter, `accepted` below `written`, or a written watermark the delivered
    /// frame stream never carried. Nil when they were usable — and nil when no statistics
    /// arrived at all (the established "without the bridge's final statistics" wording covers
    /// that case on its own).
    public var bridgeTerminalStatsDefect: String?
    /// True when the display scheduler did not run the player's stop within the bounded wait.
    /// Reported, never a recording failure: the recording is already finalised.
    public var displayTeardownTimedOut: Bool = false
    /// The first latched material failure reason; survives cancellation.
    public var failureReason: String?
    public var cancelled: Bool = false
    /// The authoritative process exit code, set once the run finalises (nil while running).
    public var exitCode: Int32?

    public init() {}
}

public enum ReceiveEvent: Sendable {
    case state(ReceiveState, detail: String?)
    case log(level: String, text: String)
    case snapshot(ReceiveSnapshot)
    case error(code: String, text: String)
    case exit(code: Int32)

    /// One JSON line, the backend event shape (gl_events.py): a typed object the supervisor
    /// parses, never free text. Used by the headless command's stdout.
    public var jsonLine: String {
        var fields: [String: Any] = ["v": 1]
        switch self {
        case .state(let state, let detail):
            fields["event"] = "state"
            fields["state"] = state.rawValue
            if let detail { fields["detail"] = detail }
        case .log(let level, let text):
            fields["event"] = "log"
            fields["level"] = level
            fields["text"] = text
        case .snapshot(let snapshot):
            fields["event"] = "snapshot"
            fields["state"] = snapshot.state.rawValue
            fields["delivered"] = snapshot.samplesDelivered
            fields["decoded"] = snapshot.picturesDecoded
            fields["enqueued"] = snapshot.picturesEnqueued
            fields["shed"] = snapshot.picturesShed
            fields["presentationUnknown"] = snapshot.presentationUnknown
            fields["parameterSetChange"] = snapshot.parameterSetChangePictures
            fields["written"] = snapshot.picturesWritten
            fields["bytesWritten"] = snapshot.bytesWritten
            fields["recordingActive"] = snapshot.recordingActive
            fields["recordingPicturesSeen"] = snapshot.recordingPicturesSeen
            fields["receivePicturesSeen"] = snapshot.receivePicturesSeen
            fields["offeredToRecorder"] = snapshot.picturesOfferedToRecorder
            fields["acceptedByRecorder"] = snapshot.picturesAcceptedByRecorder
            fields["offeredBeforeRecordingStart"] = snapshot.picturesOfferedBeforeRecordingStart
            fields["offeredAfterRecordingEnd"] = snapshot.picturesOfferedAfterRecordingEnd
            fields["suppressedAfterLoss"] = snapshot.picturesSuppressedAfterLoss
            fields["suppressedAfterFailure"] = snapshot.picturesSuppressedAfterFailure
            fields["droppedForOverflow"] = snapshot.picturesDroppedForOverflow
            fields["discardedOnLoss"] = snapshot.picturesDiscardedOnLoss
            fields["cancelledAtTermination"] = snapshot.picturesCancelledAtTermination
            fields["terminalFailure"] = snapshot.picturesTerminalFailure
            fields["recordingLeadInExcluded"] = snapshot.recordingLeadInPicturesExcluded
            fields["recordingPreSyncExcluded"] = snapshot.recordingPreSyncPicturesExcluded
            fields["recordingBeyondInterval"] = snapshot.recordingPicturesBeyondInterval
            fields["recordingRejectedUnsupported"] = snapshot.recordingPicturesRejectedUnsupported
            fields["recordingBuildFailures"] = snapshot.recordingBuildFailures
            fields["recordingPicturesWithheld"] = snapshot.recordingPicturesWithheld
            fields["recordingCutoffWithheldPictures"] = snapshot.recordingCutoffWithheldPictures
            if let raw = snapshot.rawCaptureFailure { fields["rawCaptureFailure"] = raw }
            fields["recordingDiscardedTailBytes"] = snapshot.recordingDiscardedTailBytes
            fields["recordingIntegrity"] = snapshot.recordingIntegrity.rawValue
            if let span = snapshot.recordingFrameSpan {
                fields["recordingFrameSpan"] = [span.lowerBound, span.upperBound]
            }
            fields["pendingAtTermination"] = snapshot.pendingPicturesAtTermination
            fields["recordingIntervalEnd"] = snapshot.recordingIntervalEnd
            if let reason = snapshot.recorderLossReason { fields["recorderLossReason"] = reason }
            if let mismatch = snapshot.pictureAccountingMismatch {
                fields["pictureAccountingMismatch"] = mismatch
            }
            if let mismatch = snapshot.sessionPictureParityMismatch {
                fields["sessionPictureParityMismatch"] = mismatch
            }
            fields["bridgeUnits"] = snapshot.bridgeUnits
            fields["bridgeDropped"] = snapshot.bridgeDropped
            fields["bridgeProtocolDropped"] = snapshot.bridgeProtocolDropped
            fields["bridgeFramingResyncs"] = snapshot.bridgeFramingResyncs
            fields["bridgeFramingSkippedBytes"] = snapshot.bridgeFramingSkippedBytes
            fields["bridgeFramingErrors"] = snapshot.bridgeFramingErrors
            fields["bridgeRefusedAfterError"] = snapshot.bridgeRefusedAfterError
            fields["bridgeStalls"] = snapshot.bridgeStalls
            if let loss = snapshot.recordingTransportLoss { fields["recordingTransportLoss"] = loss }
            fields["transferDropped"] = snapshot.transferDropped
            fields["transferPendingAtEnd"] = snapshot.transferPendingAtEnd
            fields["transferRefusedAfterEnd"] = snapshot.transferRefusedAfterEnd
            fields["transferDroppedBytes"] = snapshot.transferDroppedBytes
            fields["videoAcquired"] = snapshot.videoAcquired
            if let transport = snapshot.transportState { fields["transportState"] = transport }
            if let reason = snapshot.bridgeEndReason { fields["bridgeEndReason"] = reason }
            if let code = snapshot.bridgeExitCode { fields["bridgeExitCode"] = Int(code) }
            if let defect = snapshot.bridgeTerminalStatsDefect {
                fields["bridgeTerminalStatsDefect"] = defect
            }
            if let elapsed = snapshot.acquisitionElapsed { fields["acquisitionElapsed"] = elapsed }
            fields["displayTeardownTimedOut"] = snapshot.displayTeardownTimedOut
            fields["cancelled"] = snapshot.cancelled
            if let rate = snapshot.rate { fields["rate"] = "\(rate.numerator)/\(rate.denominator)" }
            if let source = snapshot.rateSource { fields["rateSource"] = source.rawValue }
            if let reason = snapshot.failureReason { fields["failureReason"] = reason }
            if let mean = snapshot.arrival.meanArrivalRate { fields["arrivalRate"] = mean }
            if let pictureRate = snapshot.cadence.meanPictureRate { fields["pictureRate"] = pictureRate }
            if snapshot.cadence.maxInterval > 0 { fields["maxPictureInterval"] = snapshot.cadence.maxInterval }
            switch snapshot.recordingOutcome {
            case .none: break
            case .published(let path): fields["recording"] = ["outcome": "published", "path": path]
            case .publishedIncomplete(let path, let reason):
                fields["recording"] = ["outcome": "incomplete", "path": path, "reason": reason]
            case .cancelled: fields["recording"] = ["outcome": "cancelled"]
            case .failed(let reason, let retained):
                var record: [String: Any] = ["outcome": "failed", "reason": reason]
                if let retained { record["retained"] = retained }
                fields["recording"] = record
            }
        case .error(let code, let text):
            fields["event"] = "error"
            fields["code"] = code
            fields["text"] = text
        case .exit(let code):
            fields["event"] = "exit"
            fields["code"] = Int(code)
        }
        let data = (try? JSONSerialization.data(withJSONObject: fields, options: [.sortedKeys])) ?? Data()
        return String(decoding: data, as: UTF8.self)
    }
}