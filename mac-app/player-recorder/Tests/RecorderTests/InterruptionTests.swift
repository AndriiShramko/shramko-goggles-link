// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Interruption controls for the recorder: a deliberate cancellation behaves like an
// abort (no destination, no staging, no retained file — the destination is
// never touched by an abort), aborting before or after the run is inert, and a
// cancelled recording refuses later work loudly instead of writing anything.
// Controlled interruptions before and after finishing are exercised here in
// disposable directories; the ten-minute qualification measurement is separate
// and has not been run.
import AVFoundation
import Foundation
import XCTest
import GogglesLinkPlayback
@testable import GogglesLinkRecorder

final class InterruptionTests: XCTestCase {

    private func rate(_ text: String) -> VideoRate {
        guard case .success(let value) = VideoRate.parse(text) else {
            preconditionFailure("test rate \(text) does not parse")
        }
        return value
    }

    func testR7_21AbortLeavesNoDestinationNoStagingAndNoRetainedFile() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("r7-21") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = StreamRecorder(url: destination, rate: rate("30"))
            try recorder.start()
            try recorder.feed(data.prefix(data.count / 4))
            recorder.abort()
            XCTAssertEqual(scratchEntries(dir), [], "abort joins cleanup before returning")
            XCTAssertFalse(FileManager.default.fileExists(atPath: destination.path))
        }
    }

    func testAbortBeforeStartAndAfterFinishIsInert() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("abort-inert") { dir in
            // Before start: nothing to cancel, nothing created.
            let early = StreamRecorder(
                url: dir.appendingPathComponent("early.mp4"), rate: rate("30"))
            early.abort()
            XCTAssertEqual(scratchEntries(dir), [])

            // After a successful finish: the destination survives an abort and
            // no second cleanup removes anything.
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = StreamRecorder(url: destination, rate: rate("30"))
            try recorder.start()
            try recorder.feed(data)
            let outcome = try recorder.finish(timeout: 60)
            guard case .published = outcome else {
                XCTFail("expected a clean publication, got \(outcome)"); return
            }
            let publishedBytes = scratchText(destination)
            recorder.abort()
            Thread.sleep(forTimeInterval: 0.2)
            XCTAssertEqual(scratchEntries(dir), ["out.mp4"],
                           "an abort after finishing removes nothing")
            XCTAssertEqual(scratchText(destination), publishedBytes)
        }
    }

    func testWorkAfterAbortIsRefusedAndNeverWritten() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("abort-work") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = StreamRecorder(url: destination, rate: rate("30"))
            try recorder.start()
            try recorder.feed(data.prefix(data.count / 4))
            recorder.abort()
            // Feeding after the abort must not resurrect the recording: the
            // session is terminal, so nothing is offered and nothing is written.
            try recorder.feed(data)
            XCTAssertEqual(recorder.stats.samplesOffered,
                           recorder.stats.samplesQueued,
                           "no new sample is offered after the abort")
            XCTAssertThrowsError(try recorder.finish(timeout: 10)) { error in
                XCTAssertEqual(error as? RecorderError, RecorderError.alreadyFinished)
            }
            let cleaned = waitUntil { scratchEntries(dir).isEmpty }
            XCTAssertTrue(cleaned, "no destination, no staging, no retained file")
        }
    }

    func testInterruptedBeforeFinishingNeverReachesPublication() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("interrupt-before") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = StreamRecorder(url: destination, rate: rate("30"))
            try recorder.start()
            try recorder.feed(data.prefix(data.count / 2))
            // The read loop's interruption path: cancel instead of finishing.
            recorder.abort()
            XCTAssertThrowsError(try recorder.finish(timeout: 10)) { error in
                XCTAssertEqual(error as? RecorderError, RecorderError.alreadyFinished)
            }
            XCTAssertFalse(FileManager.default.fileExists(atPath: destination.path),
                           "an interrupted run never publishes")
            let cleaned = waitUntil { scratchEntries(dir).isEmpty }
            XCTAssertTrue(cleaned, "the owned staging file is removed even on interruption")
        }
    }
    func testInterruptionAtCommitBoundaryLeavesExistingDestinationAndNoStaging() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("interrupt-commit") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            scratchWrite(destination, "existing")
            var options = StreamRecorder.Options()
            options.allowOverwrite = true
            let recorder = StreamRecorder(url: destination, rate: rate("30"), options: options)
            try recorder.start()
            try recorder.feed(data)
            var checks = 0
            XCTAssertThrowsError(try recorder.finish(isInterrupted: {
                checks += 1
                return checks == 3
            })) { error in
                XCTAssertEqual(error as? RecorderError, .interrupted)
            }
            XCTAssertEqual(checks, 3)
            XCTAssertEqual(scratchEntries(dir), ["out.mp4"])
            XCTAssertEqual(scratchText(destination), "existing")
        }
    }

}
