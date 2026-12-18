// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// MAC-PIPELINE integration tests: the complete receive pipeline over a controlled offline
// source. Playback and recording independently and simultaneously; a parameter-set change
// stops both and publishes only the validated prefix; cancellation discards the recording;
// the timing policy is labelled and arrival is never presentation. Real decoder and writer
// behaviour (Apple's encoder, AVAssetWriter), no hardware, no network.
import AVFoundation
import CoreMedia
import Foundation
import XCTest
import GogglesLinkPlayback
import GogglesLinkPlayer
import GogglesLinkRecorder
@testable import GogglesLinkReceive

final class ReceiveTests: XCTestCase {
    private func makePipeline(stream: URL, record: URL?, playback: Bool = true,
                              pace: Bool = false, timing: ReceiveTimingPolicy = .nominal,
                              box: ReceiveTestSupport.EventBox? = nil,
                              fileType: AVFileType = .mp4) -> ReceivePipeline {
        var config = ReceivePipeline.Configuration(
            timing: timing, playbackEnabled: playback, recordingURL: record,
            recordingFileType: fileType, allowSoftwareFallback: true, pacePlayback: pace)
        config.pacePlayback = pace
        return ReceivePipeline(configuration: config, source: .file(stream),
                               display: HeadlessDisplaySink(),
                               scheduler: StreamPlayer.inlineScheduler,
                               onEvent: { event in box?.add(event) })
    }

    private func writeStream(_ data: Data, in dir: URL, name: String = "stream.h264") throws -> URL {
        let url = dir.appendingPathComponent(name)
        try data.write(to: url)
        return url
    }

    // MARK: recording only (passthrough, no decode)

    func testRecordOnlyPublishesAVerifiedMP4() throws {
        let dir = try ReceiveTestSupport.scratch("record-only")
        defer { try? FileManager.default.removeItem(at: dir) }
        let stream = try writeStream(ReceiveTestSupport.fixture("a_idr_start.h264"), in: dir)
        let record = dir.appendingPathComponent("clip.mp4")
        let pipeline = makePipeline(stream: stream, record: record, playback: false)
        let snap = try ReceiveTestSupport.run(pipeline)
        XCTAssertEqual(snap.exitCode, 0, "a clean record-only run exits 0")
        XCTAssertEqual(snap.picturesWritten, 48, "the clean fixture has 48 pictures")
        if case .published(let path) = snap.recordingOutcome {
            XCTAssertEqual(path, record.path)
        } else { XCTFail("expected a clean publication, got \(snap.recordingOutcome)") }
        XCTAssertTrue(FileManager.default.fileExists(atPath: record.path))
        XCTAssertFalse(snap.recordingActive)
    }

    func testRecordOnlyMOV() throws {
        let dir = try ReceiveTestSupport.scratch("record-mov")
        defer { try? FileManager.default.removeItem(at: dir) }
        let stream = try writeStream(ReceiveTestSupport.fixture("a_idr_start.h264"), in: dir)
        let record = dir.appendingPathComponent("clip.mov")
        let pipeline = makePipeline(stream: stream, record: record, playback: false, fileType: .mov)
        let snap = try ReceiveTestSupport.run(pipeline)
        XCTAssertEqual(snap.exitCode, 0)
        XCTAssertEqual(snap.picturesWritten, 48)
        if case .published = snap.recordingOutcome {} else {
            XCTFail("expected MOV publication, got \(snap.recordingOutcome)")
        }
    }

    // MARK: playback and recording simultaneously (real decoder + writer)

    func testPlaybackAndRecordSimultaneously() throws {
        let dir = try ReceiveTestSupport.scratch("both")
        defer { try? FileManager.default.removeItem(at: dir) }
        let stream = try writeStream(ReceiveTestSupport.encode(frames: 90, keyframeInterval: 30), in: dir)
        let record = dir.appendingPathComponent("clip.mp4")
        let pipeline = makePipeline(stream: stream, record: record, playback: true)
        let snap = try ReceiveTestSupport.run(pipeline)
        XCTAssertEqual(snap.exitCode, 0, "failure: \(snap.failureReason ?? "none")")
        XCTAssertGreaterThanOrEqual(snap.samplesDelivered, 60, "the 90-frame stream plays")
        XCTAssertEqual(snap.picturesDecoded, snap.samplesDelivered, "every delivered sample decoded")
        XCTAssertEqual(snap.picturesWritten, snap.samplesDelivered, "every delivered sample recorded")
        XCTAssertEqual(snap.picturesEnqueued, snap.presentationUnknown,
                       "enqueue is never presentation")
        if case .published = snap.recordingOutcome {} else {
            XCTFail("expected publication, got \(snap.recordingOutcome)")
        }
    }

    func testPlaybackOnlyWithoutRecording() throws {
        let dir = try ReceiveTestSupport.scratch("play-only")
        defer { try? FileManager.default.removeItem(at: dir) }
        let stream = try writeStream(ReceiveTestSupport.encode(frames: 60), in: dir)
        let pipeline = makePipeline(stream: stream, record: nil, playback: true)
        let snap = try ReceiveTestSupport.run(pipeline)
        XCTAssertEqual(snap.exitCode, 0)
        XCTAssertEqual(snap.picturesDecoded, 60)
        XCTAssertEqual(snap.recordingOutcome, .none)
    }

    // MARK: a permanent parameter-set change stops both paths (F1 at pipeline level)

    func testParameterSetChangeStopsBothAndPublishesOnlyThePrefix() throws {
        let dir = try ReceiveTestSupport.scratch("param-change")
        defer { try? FileManager.default.removeItem(at: dir) }
        let a = try ReceiveTestSupport.encode(frames: 60, keyframeInterval: 30, width: 160, height: 90)
        let b = try ReceiveTestSupport.encode(frames: 60, keyframeInterval: 30, width: 320, height: 180)
        let stream = try writeStream(a + b, in: dir)
        let record = dir.appendingPathComponent("clip.mp4")
        let box = ReceiveTestSupport.EventBox()
        let pipeline = makePipeline(stream: stream, record: record, playback: true, box: box)
        let snap = try ReceiveTestSupport.run(pipeline)
        XCTAssertEqual(snap.exitCode, 1, "a permanent parameter-set change is a material failure")
        XCTAssertGreaterThan(snap.parameterSetChangePictures, 0)
        XCTAssertTrue(snap.failureReason?.contains("parameter sets changed") == true,
                      "the reason reaches the supervisor: \(snap.failureReason ?? "nil")")
        XCTAssertGreaterThan(snap.samplesDelivered, 0, "the pre-change pictures were delivered")
        XCTAssertEqual(snap.picturesDecoded, snap.samplesDelivered,
                       "every sample delivered before the change was played")
        // The recording keeps only the validated contiguous prefix, never the requested name.
        switch snap.recordingOutcome {
        case .publishedIncomplete(let path, _):
            XCTAssertNotEqual(path, record.path, "an incomplete clip never takes the requested name")
            XCTAssertTrue(path.contains("incomplete"))
        case .failed:
            break   // a refused/failed publication is also acceptable; never a clean full clip
        default:
            XCTFail("a changed stream must not publish a clean full recording: \(snap.recordingOutcome)")
        }
        XCTAssertFalse(FileManager.default.fileExists(atPath: record.path),
                       "the requested destination is never written by a changed stream")
    }

    func testIdenticalParameterSetRestartPlaysAndRecordsThrough() throws {
        let dir = try ReceiveTestSupport.scratch("param-restart")
        defer { try? FileManager.default.removeItem(at: dir) }
        let a = try ReceiveTestSupport.encode(frames: 60, keyframeInterval: 30)
        let stream = try writeStream(a + a, in: dir)
        let record = dir.appendingPathComponent("clip.mp4")
        let pipeline = makePipeline(stream: stream, record: record, playback: true)
        let snap = try ReceiveTestSupport.run(pipeline)
        XCTAssertEqual(snap.exitCode, 0, "an identical-sets restart is healthy: \(snap.failureReason ?? "none")")
        XCTAssertEqual(snap.parameterSetChangePictures, 0)
        XCTAssertGreaterThanOrEqual(snap.samplesDelivered, 100, "the restart plays through")
        XCTAssertEqual(snap.picturesWritten, snap.samplesDelivered, "every delivered sample recorded")
        if case .published = snap.recordingOutcome {} else {
            XCTFail("expected a clean full publication, got \(snap.recordingOutcome)")
        }
    }

    // MARK: cancellation discards the recording

    func testCancelDiscardsTheRecordingAndPublishesNothing() throws {
        let dir = try ReceiveTestSupport.scratch("cancel")
        defer { try? FileManager.default.removeItem(at: dir) }
        // A long stream so the run is still streaming when we cancel.
        let stream = try writeStream(ReceiveTestSupport.encode(frames: 600, keyframeInterval: 30), in: dir)
        let record = dir.appendingPathComponent("clip.mp4")
        let pipeline = makePipeline(stream: stream, record: record, playback: true, pace: true)
        try pipeline.start()
        // Wait until some pictures are written, then cancel.
        let deadline = Date(timeIntervalSinceNow: 10)
        while pipeline.snapshot.picturesWritten < 5, Date() < deadline {
            Thread.sleep(forTimeInterval: 0.01)
        }
        pipeline.cancel()
        let exitDeadline = Date(timeIntervalSinceNow: 10)
        while pipeline.snapshot.exitCode == nil, Date() < exitDeadline {
            Thread.sleep(forTimeInterval: 0.01)
        }
        let snap = pipeline.snapshot
        XCTAssertEqual(snap.exitCode, 0, "a deliberate cancel with no prior failure exits 0")
        XCTAssertTrue(snap.cancelled)
        XCTAssertEqual(snap.recordingOutcome, .cancelled)
        XCTAssertFalse(FileManager.default.fileExists(atPath: record.path),
                       "a cancelled recording publishes nothing")
        // No hidden staging left behind.
        let contents = try FileManager.default.contentsOfDirectory(atPath: dir.path)
        XCTAssertFalse(contents.contains { $0.hasPrefix(".clip.mp4.gl-player-partial") },
                       "owned staging is removed on cancel: \(contents)")
    }

    // MARK: normal Stop publishes; Cancel discards

    func testGracefulStopPublishesTheRecordingWhileCancelDiscards() throws {
        let dir = try ReceiveTestSupport.scratch("graceful-stop")
        defer { try? FileManager.default.removeItem(at: dir) }
        let stream = try writeStream(ReceiveTestSupport.encode(frames: 600, keyframeInterval: 30), in: dir)

        // Graceful Stop: the recording is finalised and published under the requested name.
        let record = dir.appendingPathComponent("stop.mp4")
        let stopPipeline = makePipeline(stream: stream, record: record, playback: true, pace: true)
        try stopPipeline.start()
        let deadline = Date(timeIntervalSinceNow: 10)
        while stopPipeline.snapshot.picturesWritten < 5, Date() < deadline {
            Thread.sleep(forTimeInterval: 0.01)
        }
        stopPipeline.stop()   // the normal Stop
        let stopDeadline = Date(timeIntervalSinceNow: 15)
        while stopPipeline.snapshot.exitCode == nil, Date() < stopDeadline {
            Thread.sleep(forTimeInterval: 0.01)
        }
        let stopSnap = stopPipeline.snapshot
        XCTAssertEqual(stopSnap.exitCode, 0, "a graceful Stop of a healthy run exits 0")
        XCTAssertFalse(stopSnap.cancelled, "a graceful Stop is not a cancellation")
        if case .published(let path) = stopSnap.recordingOutcome {
            XCTAssertEqual(path, record.path, "the normal Stop publishes under the requested name")
        } else {
            XCTFail("a graceful Stop must publish the recording, got \(stopSnap.recordingOutcome)")
        }
        XCTAssertTrue(FileManager.default.fileExists(atPath: record.path))

        // Cancel: the recording is discarded, nothing published.
        let cancelRecord = dir.appendingPathComponent("cancel.mp4")
        let cancelPipeline = makePipeline(stream: stream, record: cancelRecord, playback: true, pace: true)
        try cancelPipeline.start()
        let cancelDeadline = Date(timeIntervalSinceNow: 10)
        while cancelPipeline.snapshot.picturesWritten < 5, Date() < cancelDeadline {
            Thread.sleep(forTimeInterval: 0.01)
        }
        cancelPipeline.cancel()   // the destructive Cancel
        let cancelExitDeadline = Date(timeIntervalSinceNow: 15)
        while cancelPipeline.snapshot.exitCode == nil, Date() < cancelExitDeadline {
            Thread.sleep(forTimeInterval: 0.01)
        }
        let cancelSnap = cancelPipeline.snapshot
        XCTAssertTrue(cancelSnap.cancelled)
        XCTAssertEqual(cancelSnap.recordingOutcome, .cancelled)
        XCTAssertFalse(FileManager.default.fileExists(atPath: cancelRecord.path),
                       "a Cancel publishes nothing")
    }

    // MARK: raw H.264 evidence capture

    func testRawCaptureTeesTheExactReceivedBytes() throws {
        let dir = try ReceiveTestSupport.scratch("raw-capture")
        defer { try? FileManager.default.removeItem(at: dir) }
        let bytes = try ReceiveTestSupport.encode(frames: 60, keyframeInterval: 30)
        let stream = try writeStream(bytes, in: dir)
        let raw = dir.appendingPathComponent("capture.h264")
        let config = ReceivePipeline.Configuration(
            timing: .nominal, playbackEnabled: false, recordingURL: nil,
            pacePlayback: false, rawCaptureURL: raw)
        let pipeline = ReceivePipeline(configuration: config, source: .file(stream),
                                       display: HeadlessDisplaySink(),
                                       scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try ReceiveTestSupport.run(pipeline)
        XCTAssertEqual(snap.exitCode, 0)
        XCTAssertEqual(try Data(contentsOf: raw), bytes,
                       "the raw capture is byte-identical to the received Annex-B stream")
        // Create-only: a second run refuses the occupied raw path.
        let again = ReceivePipeline(configuration: config, source: .file(stream),
                                    display: HeadlessDisplaySink(),
                                    scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        XCTAssertThrowsError(try again.start(), "an existing raw capture path is refused")
    }

    // MARK: timing policy

    func testNominalTimingIsLabelledAndNotSilent() {
        let nominal = ReceiveTiming.nominal
        XCTAssertEqual(nominal.source, .nominal)
        XCTAssertEqual(nominal.rate, try! VideoRate.parse("30").get())
        let override = ReceiveTiming.override(try! VideoRate.parse("30000/1001").get())
        XCTAssertEqual(override.source, .explicitOverride)
        XCTAssertEqual(override.rate, try! VideoRate.parse("30000/1001").get())
    }

    func testArrivalDiagnosticsAreSeparateFromPresentation() {
        var arrival = ArrivalDiagnostics()
        arrival.note(unitBytes: 100, arrival: 0.0)
        arrival.note(unitBytes: 100, arrival: 0.033)
        arrival.note(unitBytes: 100, arrival: 0.066)
        XCTAssertEqual(arrival.unitsObserved, 3)
        XCTAssertEqual(arrival.intervalCount, 2)
        XCTAssertEqual(arrival.meanArrivalRate ?? 0, 30.0, accuracy: 0.5)
        // Arrival is a diagnostic; it carries no presentation timestamp and never sets a rate.
        XCTAssertEqual(arrival.bytesObserved, 300)
    }

    // MARK: an empty / non-H.264 input is a failure, never a silent success

    func testAnEmptyInputFails() throws {
        let dir = try ReceiveTestSupport.scratch("empty")
        defer { try? FileManager.default.removeItem(at: dir) }
        let stream = try writeStream(Data(), in: dir)
        let pipeline = makePipeline(stream: stream, record: nil, playback: true)
        let snap = try ReceiveTestSupport.run(pipeline)
        XCTAssertEqual(snap.exitCode, 1, "an empty stream delivers nothing and fails")
    }
}