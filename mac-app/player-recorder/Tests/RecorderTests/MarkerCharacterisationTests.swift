// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Marker characterisation and structural read-back controls for MAC264-D, run
// before structural success is trusted anywhere else: the AVAssetReader compressed
// walk must classify every buffer the reader hands out (media samples versus
// zero-sample marker buffers), count media samples, bytes, sync flags and exact
// presentation times, and reach .completed in both containers. The findings this
// file pins were first observed by the offline scratch probe in
// results/marker-characterisation.log (labelled: offline, simulated).
import AVFoundation
import CoreMedia
import Foundation
import XCTest
import GogglesLinkPlayback
@testable import GogglesLinkRecorder

final class MarkerCharacterisationTests: XCTestCase {

    /// Records `data` at `rate` into `dir`/`name` and returns the recorder plus the
    /// reference identity A's session produced for the same bytes.
    private func record(
        _ data: Data, rate: String, into dir: URL, name: String,
        options: StreamRecorder.Options = StreamRecorder.Options()
    ) throws -> (StreamRecorder, FinishOutcome, [ReceiveSample]) {
        let reference = try RecorderStreams.samples(data, rate: rate)
        let recorder = StreamRecorder(
            url: dir.appendingPathComponent(name), rate: try VideoRate.parse(rate).get(),
            options: options)
        try recorder.start()
        try recorder.feed(data)
        let outcome = try recorder.finish(timeout: 60)
        return (recorder, outcome, reference)
    }

    private func expectations(
        of reference: [ReceiveSample]
    ) -> (pts: [CMTime], sync: [Bool], bytes: Int) {
        let pts = reference.map { CMSampleBufferGetPresentationTimeStamp($0.sample) }
        let sync = reference.map { $0.isSync }
        let bytes = reference.reduce(0) { partial, sample in
            partial + (RecorderStreams.bytes(sample)?.count ?? 0)
        }
        return (pts, sync, bytes)
    }

    // MARK: marker handling (characterised first, in both containers)

    func testMP4CompressedWalkIdentifiesMarkerBuffers() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("markers-mp4") { dir in
            let (_, outcome, reference) = try record(
                data, rate: "30", into: dir, name: "out.mp4")
            guard case .published = outcome else {
                XCTFail("expected a clean publication, got \(outcome)"); return
            }
            let expected = expectations(of: reference)
            let report = StructuralVerifier.verify(
                file: dir.appendingPathComponent("out.mp4"),
                expectedPTS: expected.pts, expectedSync: expected.sync,
                expectedBytes: expected.bytes,
                frameDuration: try VideoRate.parse("30").get().frameDuration)
            XCTAssertTrue(report.passed, report.failureSummary)
            XCTAssertEqual(report.mediaSamples, reference.count,
                           "media samples, never raw buffers, are the picture count")
            // The characterised shape: the reader emits marker buffers with zero
            // samples and no bytes — one leading marker before the first media
            // sample, trailing markers after the last one.
            XCTAssertGreaterThanOrEqual(report.markerBuffers, 1,
                                        "characterisation: marker buffers are present")
            XCTAssertEqual(report.markerBytes, 0,
                           "characterisation: a marker buffer carries no bytes")
            XCTAssertTrue(report.markerIndices.contains(0),
                          "characterisation: a leading marker precedes the media samples")
            XCTAssertTrue(
                report.markerIndices.filter { $0 != 0 }
                    .allSatisfy { $0 > report.mediaSamples },
                "characterisation: trailing markers follow every media sample, indices \(report.markerIndices)")
            XCTAssertTrue(report.readerCompleted)
            XCTAssertEqual(report.codecSubtype, "avc1")
            XCTAssertEqual(report.syncSamples, expected.sync.filter { $0 }.count)
            XCTAssertEqual(report.width, 176)
            XCTAssertEqual(report.height, 144)
        }
    }

    func testMOVCompressedWalkIdentifiesMarkerBuffers() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("markers-mov") { dir in
            var options = StreamRecorder.Options()
            options.fileType = .mov
            let (_, outcome, reference) = try record(
                data, rate: "30", into: dir, name: "out.mov", options: options)
            guard case .published = outcome else {
                XCTFail("expected a clean publication, got \(outcome)"); return
            }
            let expected = expectations(of: reference)
            let report = StructuralVerifier.verify(
                file: dir.appendingPathComponent("out.mov"),
                expectedPTS: expected.pts, expectedSync: expected.sync,
                expectedBytes: expected.bytes,
                frameDuration: try VideoRate.parse("30").get().frameDuration)
            XCTAssertTrue(report.passed, report.failureSummary)
            XCTAssertEqual(report.mediaSamples, reference.count)
            XCTAssertGreaterThanOrEqual(report.markerBuffers, 1)
            XCTAssertEqual(report.markerBytes, 0)
            XCTAssertTrue(report.markerIndices.contains(0))
            XCTAssertTrue(report.readerCompleted)
            XCTAssertEqual(report.codecSubtype, "avc1")
            XCTAssertEqual(report.syncSamples, expected.sync.filter { $0 }.count)
        }
    }

    func testMarkerBuffersNeverCountAsMediaSamples() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("markers-count") { dir in
            let (recorder, outcome, reference) = try record(
                data, rate: "30", into: dir, name: "out.mp4")
            guard case .published = outcome else {
                XCTFail("expected a clean publication, got \(outcome)"); return
            }
            let expected = expectations(of: reference)
            let report = StructuralVerifier.verify(
                file: dir.appendingPathComponent("out.mp4"),
                expectedPTS: expected.pts, expectedSync: expected.sync,
                expectedBytes: expected.bytes,
                frameDuration: try VideoRate.parse("30").get().frameDuration)
            // The writer's own acceptance count and the reader's media count are
            // the same number; marker buffers are reported apart from both.
            XCTAssertEqual(report.mediaSamples, recorder.stats.picturesWritten)
            XCTAssertEqual(report.totalBytes, recorder.stats.bytesWritten)
            XCTAssertEqual(report.totalBytes, expected.bytes)
            XCTAssertGreaterThan(report.markerBuffers, 0)
            XCTAssertNotEqual(report.mediaSamples + report.markerBuffers, report.mediaSamples)
        }
    }

    func testStructuralVerifierPassesCleanRecordingsInBothContainers() throws {
        let data = try fixture("a_idr_start.h264")
        for (name, fileType) in [("verify.mp4", AVFileType.mp4), ("verify.mov", AVFileType.mov)] {
            try withScratch("verify-\(name)") { dir in
                var options = StreamRecorder.Options()
                options.fileType = fileType
                let (_, outcome, reference) = try record(
                    data, rate: "30", into: dir, name: name, options: options)
                guard case .published = outcome else {
                    XCTFail("expected a clean publication for \(name), got \(outcome)"); return
                }
                let expected = expectations(of: reference)
                let report = StructuralVerifier.verify(
                    file: dir.appendingPathComponent(name),
                    expectedPTS: expected.pts, expectedSync: expected.sync,
                    expectedBytes: expected.bytes,
                    frameDuration: try VideoRate.parse("30").get().frameDuration)
                XCTAssertTrue(report.passed, "\(name): \(report.failureSummary)")
                XCTAssertTrue(report.readerCompleted)
                XCTAssertEqual(report.mediaSamples, reference.count)
            }
        }
    }

    // MARK: duration, fractional exactness and identity

    func test180PicturesAt60FpsProduceExactlyThreeSeconds() throws {
        let data = try fixture("h_60fps_180.h264")
        try withScratch("three-seconds") { dir in
            let (_, outcome, reference) = try record(
                data, rate: "60", into: dir, name: "out.mp4")
            guard case .published = outcome else {
                XCTFail("expected a clean publication, got \(outcome)"); return
            }
            XCTAssertEqual(reference.count, 180, "180/60 = 3 seconds of pictures")
            let expected = expectations(of: reference)
            let report = StructuralVerifier.verify(
                file: dir.appendingPathComponent("out.mp4"),
                expectedPTS: expected.pts, expectedSync: expected.sync,
                expectedBytes: expected.bytes,
                frameDuration: try VideoRate.parse("60").get().frameDuration)
            XCTAssertTrue(report.passed, report.failureSummary)
            XCTAssertEqual(report.mediaSamples, 180)
            // Exactly 3.0 s: the asset duration is an integer multiple of its own
            // timescale equal to three seconds, compared exactly.
            guard let duration = report.assetDuration else {
                XCTFail("no asset duration"); return
            }
            XCTAssertEqual(duration.value, 3 * Int64(duration.timescale),
                           "duration \(duration) is not exactly 3 s")
            XCTAssertEqual(report.endPTS, report.assetDuration,
                           "the media end and the movie duration agree")
        }
    }

    func testFractionalRatePresentationTimesAreExactAcrossTheWholeRun() throws {
        // 29.97 is exactly 2997/100. Every read-back presentation time must equal
        // the exact slot time i*q/p — no accumulation, no rounding, no drift: a
        // drifting clock would show up as a non-uniform delta here.
        let data = try fixture("h_60fps_180.h264")
        try withScratch("fractional") { dir in
            let rate = try VideoRate.parse("2997/100").get()
            let (_, outcome, reference) = try record(
                data, rate: "2997/100", into: dir, name: "out.mp4")
            guard case .published = outcome else {
                XCTFail("expected a clean publication, got \(outcome)"); return
            }
            XCTAssertEqual(reference.count, 180)
            // Reference: the session's own exact slot times.
            for (index, sample) in reference.enumerated() {
                let expectedPTS = try rate.presentationTimeStamp(at: Int64(index)).get()
                let actual = CMSampleBufferGetPresentationTimeStamp(sample.sample)
                XCTAssertTrue(RecorderStreams.timeEquals(actual, expectedPTS),
                              "slot \(index): \(actual) != \(expectedPTS)")
            }
            let expected = expectations(of: reference)
            let report = StructuralVerifier.verify(
                file: dir.appendingPathComponent("out.mp4"),
                expectedPTS: expected.pts, expectedSync: expected.sync,
                expectedBytes: expected.bytes,
                frameDuration: rate.frameDuration)
            XCTAssertTrue(report.passed, report.failureSummary)
            // The read-back deltas are all one exact frame: 100/2997 s.
            if let first = report.firstPTS, let last = report.lastPTS {
                let span = CMTimeSubtract(last, first)
                // 179 frames exactly: 179 * 100 / 2997.
                let exactSpan = CMTime(value: 179 * 100, timescale: 2997)
                XCTAssertEqual(span.value * Int64(exactSpan.timescale),
                               exactSpan.value * Int64(span.timescale),
                               "the span \(span) drifted from \(exactSpan)")
            } else {
                XCTFail("no presentation times reported")
            }
            // Diagnostic only (no assertion): the deviation a naive Double clock
            // would carry over this run, printed for the record.
            let exactLast = Double(179 * 100) / Double(2997)
            var naive: Double = 0
            for _ in 0..<179 { naive += Double(100) / Double(2997) }
            print(String(format: "fractional drift diagnostic: exact %.12f s, naive accumulation %.12f s, delta %.3e s",
                         exactLast, naive, abs(exactLast - naive)))
        }
    }

    func testRecordedSamplesAreByteIdenticalToTheReceivedSamples() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("identity") { dir in
            let (_, outcome, reference) = try record(
                data, rate: "30", into: dir, name: "out.mp4")
            guard case .published = outcome else {
                XCTFail("expected a clean publication, got \(outcome)"); return
            }
            let expected = expectations(of: reference)
            let report = StructuralVerifier.verify(
                file: dir.appendingPathComponent("out.mp4"),
                expectedPTS: expected.pts, expectedSync: expected.sync,
                expectedBytes: expected.bytes,
                frameDuration: try VideoRate.parse("30").get().frameDuration)
            XCTAssertTrue(report.passed, report.failureSummary)
            // Nothing was re-encoded: the first and last samples read back from
            // the file are the exact AVCC bytes the session produced. (Full
            // pixel decode belongs to the independent verifier; the approved
            // FFmpeg 6.0 pair is not staged in this job.)
            XCTAssertEqual(report.firstSampleBytes, RecorderStreams.bytes(reference[0]))
            XCTAssertEqual(report.lastSampleBytes,
                           RecorderStreams.bytes(reference[reference.count - 1]))
        }
    }
}
