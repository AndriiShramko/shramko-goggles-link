// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// MAC-PIPELINE: the observable events and snapshot of one integrated receive run. The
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
    /// Transport framing stray-byte recoveries (N10). Stage: USB framing.
    public var bridgeFramingResyncs: Int = 0
    public var bridgeFramingSkippedBytes: Int = 0
    public var bridgeFramingErrors: Int = 0
    /// Swift transfer-queue sheds (the bounded bridge-reader → read-loop queue). Stage: transfer.
    public var transferDropped: Int = 0
    /// The bridge transport state (starting/waiting_video/streaming/stopping/stopped), observed
    /// independently of media acquisition. Transport data flow ≠ media acquisition (N12).
    public var transportState: String?
    /// The bridge's announced reason for ending (duration/stop_requested/transport_failure/…),
    /// from its explicit terminal `ended` event. Distinguishes a deliberate duration expiry
    /// from an unexpected EOF (N13). Nil for a non-bridge source or before the bridge ends.
    public var bridgeEndReason: String?
    /// The bridge process exit code (nil while running / for a non-bridge source).
    public var bridgeExitCode: Int32?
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
            fields["bridgeUnits"] = snapshot.bridgeUnits
            fields["bridgeDropped"] = snapshot.bridgeDropped
            fields["bridgeProtocolDropped"] = snapshot.bridgeProtocolDropped
            fields["bridgeFramingResyncs"] = snapshot.bridgeFramingResyncs
            fields["bridgeFramingSkippedBytes"] = snapshot.bridgeFramingSkippedBytes
            fields["bridgeFramingErrors"] = snapshot.bridgeFramingErrors
            fields["transferDropped"] = snapshot.transferDropped
            fields["videoAcquired"] = snapshot.videoAcquired
            if let transport = snapshot.transportState { fields["transportState"] = transport }
            if let reason = snapshot.bridgeEndReason { fields["bridgeEndReason"] = reason }
            if let code = snapshot.bridgeExitCode { fields["bridgeExitCode"] = Int(code) }
            if let elapsed = snapshot.acquisitionElapsed { fields["acquisitionElapsed"] = elapsed }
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