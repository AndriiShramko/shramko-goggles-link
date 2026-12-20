// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Recording completeness and recording-vs-presentation accounting.
//
// The pending bound is a bound on queued work, the accounting counters say which
// interval each one measures, and presentation shedding is never a recording loss.
//
// Deterministic and offline: a real VideoToolbox-encoded stream, the real receiver, player
// and AVAssetWriter, and a fake bridge process that speaks the documented channel
// contract. No hardware, no network, no libusb.
import AVFoundation
import CoreMedia
import Foundation
import XCTest
import GogglesLinkPlayback
import GogglesLinkPlayer
import GogglesLinkRecorder
@testable import GogglesLinkReceive

// MARK: - recording completeness and accounting

final class RecordingCompletenessTests: XCTestCase {
    private func scratch(_ tag: String) throws -> URL {
        try ReceiveTestSupport.scratch(tag)
    }

    /// The pending bound is a bound on queued work, not on what one `feed` may contain. A
    /// whole file that arrives as a single read (600 small pictures > the 512-picture bound)
    /// is recorded completely: the batch is offered in runs that fit and the writer is given
    /// a bounded chance to drain in between. Offering the batch atomically instead latched an
    /// overflow and published only 512 pictures as an "incomplete" clip — the deterministic
    /// cause of the intermittent graceful-stop failure at the pending-work bound of 512.
    func testASingleChunkLargerThanThePendingBoundIsRecordedCompletely() throws {
        let dir = try scratch("bounds-batch")
        defer { try? FileManager.default.removeItem(at: dir) }
        let pictures = 600
        XCTAssertGreaterThan(pictures, StreamRecorder.Options().maxPendingPictures,
                             "the batch must exceed the default picture bound")
        let data = try ReceiveTestSupport.encode(frames: pictures, keyframeInterval: 30)
        let destination = dir.appendingPathComponent("batch.mp4")
        let recorder = StreamRecorder(url: destination, rate: try VideoRate.parse("30").get())
        try recorder.start()
        try recorder.feed(data)                     // the whole stream in ONE chunk
        let outcome = try recorder.finish(timeout: 60)
        XCTAssertEqual(outcome, .published(destination), "one oversized batch publishes cleanly")
        let stats = recorder.stats
        XCTAssertEqual(stats.samplesOffered, pictures, "every picture was offered")
        XCTAssertEqual(stats.picturesWritten, pictures, "every offered picture was written")
        XCTAssertEqual(stats.samplesDroppedForOverflow, 0, "no offer was dropped at the bound")
        XCTAssertEqual(stats.samplesQueued, stats.picturesWritten + stats.samplesTerminalFailure
            + stats.samplesCancelled + stats.samplesDiscardedOnLoss,
                       "the queue buckets reconcile")
        XCTAssertFalse(recorder.lossLatched, "no loss was latched: \(recorder.lossReason ?? "nil")")
        XCTAssertEqual(recorder.pendingPictures, 0)
        XCTAssertLessThanOrEqual(
            recorder.pendingHighWater.pictures, StreamRecorder.Options().maxPendingPictures,
            "the high-water mark never exceeded the bound: the bound was not raised")
    }

    /// The same property through the integrated pipeline, with playback on: the counters the
    /// snapshot exposes must identify the recording's own interval and reconcile, and the two
    /// receive sessions must have parsed the same bytes.
    func testCleanRunReportsReconciledRecordingAccounting() throws {
        let dir = try scratch("accounting")
        defer { try? FileManager.default.removeItem(at: dir) }
        let pictures = 90
        let stream = dir.appendingPathComponent("s.h264")
        try ReceiveTestSupport.encode(frames: pictures, keyframeInterval: 30).write(to: stream)
        let record = dir.appendingPathComponent("clip.mp4")
        let config = ReceivePipeline.Configuration(
            timing: .nominal, playbackEnabled: true, recordingURL: record,
            allowSoftwareFallback: true, pacePlayback: false)
        let pipeline = ReceivePipeline(configuration: config, source: .file(stream),
                                       display: HeadlessDisplaySink(),
                                       scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try ReceiveTestSupport.run(pipeline)
        XCTAssertEqual(snap.exitCode, 0, "failure: \(snap.failureReason ?? "none")")
        XCTAssertEqual(snap.recordingIntervalEnd, "naturalEnd")
        XCTAssertNil(snap.pictureAccountingMismatch,
                     "picture accounting: \(snap.pictureAccountingMismatch ?? "reconciled")")
        XCTAssertNil(snap.sessionPictureParityMismatch,
                     "session parity: \(snap.sessionPictureParityMismatch ?? "equal")")
        XCTAssertEqual(snap.recordingPicturesSeen, pictures,
                       "the recorder's session parsed every picture")
        XCTAssertEqual(snap.receivePicturesSeen, snap.recordingPicturesSeen,
                       "both sessions parsed the same input")
        XCTAssertEqual(snap.picturesWritten, pictures)
        XCTAssertEqual(snap.picturesWritten, snap.picturesAcceptedByRecorder,
                       "a clean finish writes everything it accepted")
        XCTAssertEqual(snap.picturesOfferedToRecorder, pictures)
        XCTAssertEqual(snap.pendingPicturesAtTermination, 0,
                       "a clean finish drains the pending queue")
        // The offer buckets partition the offers exactly.
        XCTAssertEqual(snap.picturesOfferedToRecorder,
                       snap.picturesAcceptedByRecorder + snap.picturesOfferedBeforeRecordingStart
                           + snap.picturesOfferedAfterRecordingEnd + snap.picturesSuppressedAfterLoss
                           + snap.picturesSuppressedAfterFailure + snap.picturesDroppedForOverflow,
                       "every offered picture is in exactly one offer bucket")
        if case .published(let path) = snap.recordingOutcome {
            XCTAssertEqual(path, record.path)
        } else {
            XCTFail("expected a clean publication, got \(snap.recordingOutcome)")
        }
    }

    /// Presentation shedding is display backpressure, not recording loss. A display that never
    /// accepts a picture sheds the whole display queue while the recorder still writes every
    /// picture: the two counters describe different stages of the run.
    func testPresentationSheddingDoesNotShortenTheRecording() throws {
        let dir = try scratch("shed-vs-record")
        defer { try? FileManager.default.removeItem(at: dir) }
        let pictures = 90
        let stream = dir.appendingPathComponent("s.h264")
        try ReceiveTestSupport.encode(frames: pictures, keyframeInterval: 30).write(to: stream)
        let record = dir.appendingPathComponent("clip.mp4")
        let config = ReceivePipeline.Configuration(
            timing: .nominal, playbackEnabled: true, recordingURL: record,
            allowSoftwareFallback: true, pacePlayback: false)
        let pipeline = ReceivePipeline(configuration: config, source: .file(stream),
                                       display: StallDisplaySink(),
                                       scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try ReceiveTestSupport.run(pipeline)
        XCTAssertEqual(snap.exitCode, 0, "a slow display is not a recording failure")
        XCTAssertGreaterThan(snap.picturesShed, 0, "the display queue shed pictures")
        XCTAssertEqual(snap.picturesWritten, pictures,
                       "presentation shedding never shortens the recording")
        XCTAssertEqual(snap.picturesDecoded,
                       snap.picturesEnqueued + snap.picturesRefused + snap.picturesShed
                           + snap.picturesDiscardedStale + snap.picturesDiscardedAtStop,
                       "every decoded picture is accounted for exactly once (presentation side)")
        XCTAssertGreaterThan(snap.picturesWritten, snap.picturesEnqueued,
                             "more pictures were recorded than reached the layer")
        if case .published = snap.recordingOutcome {} else {
            XCTFail("the recording is unaffected: \(snap.recordingOutcome)")
        }
    }
}
