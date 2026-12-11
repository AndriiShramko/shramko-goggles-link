// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The player of issue #264: the live window. It owns the VideoToolbox decoder, hands the
// decoded pictures to an AVSampleBufferDisplayLayer (the same path AVPlayer uses, without
// AVPlayer's seek and pause machinery that a live wire does not need), schedules each
// picture for immediate display, and drops instead of queueing without bound when the
// display cannot keep up. It stays alive through a stream joined in the middle of a GOP
// and through holes, and reports every recovery in its statistics.
//
// The file is deliberately self-contained: the recorder lives in Recorder.swift, and the
// two share only the parser (AnnexBParser.swift) and the sample plumbing.
import AppKit
import AVFoundation
import CoreMedia
import Foundation

/// Native live playback of the goggles' H.264 picture.
@MainActor
public final class StreamPlayer {
    public enum Phase: String, Sendable {
        case idle = "idle"
        case waitingForKeyPicture = "waiting for the first key picture"
        case playing = "playing"
        case stopped = "stopped"
    }

    public struct Options: Sendable {
        /// Pictures waiting in the display layer beyond this are dropped (live prefers fresh).
        public var maxQueuedPictures = 8
        public init() {}
    }

    /// What the player has done; the recovery counters mirror the decoder's.
    public struct Stats: Equatable, Sendable {
        public init() {}
        public var picturesOffered = 0
        public var picturesDisplayed = 0
        /// Dropped because the display layer was not ready for more, or the queue was full.
        public var picturesDroppedForBackpressure = 0
        /// The layer refused the stream (no window server, or a decode the GPU refused):
        /// counted, not fatal, because recording can continue regardless.
        public var layerFailures = 0
        public var lastLayerFailure: String?
        public var decoder: H264Decoder.Snapshot = H264Decoder.Snapshot()
    }

    public let options: Options
    /// The app attaches this layer to a view; it is created here, configured for live use.
    public let displayLayer = AVSampleBufferDisplayLayer()
    public private(set) var phase: Phase = .idle
    public private(set) var stats = Stats()

    private let decoder: H264Decoder
    private var queuedPictures = 0
    private var lastScheduledPTS = CMTime.negativeInfinity

    public init(options: Options = Options(), decoderConfiguration: H264Decoder.Configuration = H264Decoder.Configuration()) {
        self.options = options
        self.decoder = H264Decoder(configuration: decoderConfiguration)
        displayLayer.videoGravity = .resizeAspect
    }

    public func start() {
        phase = .waitingForKeyPicture
    }

    /// One picture from the parser, with its place in the stream (the pipeline assigns the
    /// stream clock; the player rewrites it to the Mac's live clock for display).
    public func ingest(_ unit: AccessUnit, streamPresentationTimeStamp: CMTime) {
        guard phase == .waitingForKeyPicture || phase == .playing else { return }
        guard unit.hasPicture else { return }
        stats.picturesOffered += 1

        do {
            let frames = try decoder.decode(unit, presentationTimeStamp: streamPresentationTimeStamp)
            stats.decoder = decoder.snapshot
            for frame in frames {
                enqueueForDisplay(frame)
            }
        } catch {
            stats.decoder = decoder.snapshot
            // The decoder already counted and recovered; the layer's old pictures are now
            // from a different decoding generation, so they must go.
            displayLayer.flush()
            queuedPictures = 0
        }
    }

    /// Ends playback. The layer is flushed (its held pictures and its failed state go) and
    /// the decoder session is invalidated, which releases the hardware decoder.
    public func stop() {
        phase = .stopped
        displayLayer.flush()
        displayLayer.setNeedsDisplay()
        queuedPictures = 0
        decoder.stop()
        stats.decoder = decoder.snapshot
    }

    // MARK: display

    private func enqueueForDisplay(_ frame: CMSampleBuffer) {
        // A live wire shows the freshest picture: schedule on the Mac's clock, never
        // letting the timestamps go backwards so the layer cannot stall.
        let now = CMClockGetTime(CMClockGetHostTimeClock())
        let minimum = CMTimeAdd(lastScheduledPTS, CMTime(value: 1, timescale: 600))
        let displayPTS = CMTimeMaximum(now, minimum)
        lastScheduledPTS = displayPTS

        // The layer refused the stream (for example no window server in a headless run).
        // Counted, not fatal: decoding can continue because the recorder may still run.
        if displayLayer.status == .failed {
            let reason = displayLayer.error.map { String(describing: $0) } ?? "AVSampleBufferDisplayLayer failed"
            if stats.lastLayerFailure != reason {
                stats.lastLayerFailure = reason
                stats.layerFailures += 1
            }
            stats.picturesDroppedForBackpressure += 1
            return
        }
        guard displayLayer.isReadyForMoreMediaData else {
            stats.picturesDroppedForBackpressure += 1
            return
        }
        guard queuedPictures < options.maxQueuedPictures else {
            // Bounded: the display is behind; a live picture shown late is worthless.
            stats.picturesDroppedForBackpressure += 1
            return
        }
        var timing = CMSampleTimingInfo(
            duration: frame.duration,
            presentationTimeStamp: displayPTS,
            decodeTimeStamp: CMTime.invalid)
        var rescheduled: CMSampleBuffer?
        guard CMSampleBufferCreateCopyWithNewTiming(
            allocator: nil, sampleBuffer: frame,
            sampleTimingEntryCount: 1, sampleTimingArray: &timing,
            sampleBufferOut: &rescheduled) == noErr, let rescheduled else {
            stats.picturesDroppedForBackpressure += 1
            return
        }
        displayLayer.enqueue(rescheduled)
        queuedPictures += 1
        stats.picturesDisplayed += 1
        if phase != .stopped { phase = .playing }
    }
}
