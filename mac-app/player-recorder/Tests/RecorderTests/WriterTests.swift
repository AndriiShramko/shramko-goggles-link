// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Writer controls for MAC264-D: clean passthrough recording with full offered-
// sample reconciliation, the explicit bounds (count, bytes, bounded backpressure
// wait), transient and permanent append rejection, the forced build failure, a
// delayed finish, a storage failure, the blocked first IDR, the structural
// verifier's failure modes and the input/output alias guard. Every run is offline
// and lands in a disposable directory this test owns.
import AVFoundation
import CoreMedia
import Foundation
import XCTest
import GogglesLinkPlayback
@testable import GogglesLinkRecorder

final class WriterTests: XCTestCase {

    // MARK: helpers

    private func rate(_ text: String) -> VideoRate {
        // Fixed literals only; a bad literal is a test bug that must stop the run.
        guard case .success(let value) = VideoRate.parse(text) else {
            preconditionFailure("test rate \(text) does not parse")
        }
        return value
    }

    private func scriptedRecorder(
        url: URL, rateText: String = "30",
        options: StreamRecorder.Options = StreamRecorder.Options(),
        box: EngineBox,
        script: @escaping @Sendable (URL, AVFileType) -> ScriptedEngine
    ) -> StreamRecorder {
        StreamRecorder(
            url: url, rate: rate(rateText), options: options,
            engineFactory: { staging, fileType in
                let engine = script(staging, fileType)
                box.engine = engine
                return engine
            })
    }

    /// The offered-sample reconciliation the contract requires, asserted on `stats`.
    private func assertReconciliation(
        _ recorder: StreamRecorder, file: StaticString = #filePath, line: UInt = #line) {
        let stats = recorder.stats
        XCTAssertEqual(
            stats.samplesOffered,
            stats.offeredBeforeStart + stats.offeredAfterFinish
                + stats.samplesSuppressedAfterLoss + stats.samplesSuppressedAfterFailure
                + stats.samplesDroppedForOverflow + stats.samplesQueued,
            "every offered sample lands in exactly one offer bucket",
            file: file, line: line)
        XCTAssertEqual(
            stats.samplesQueued,
            stats.picturesWritten + stats.samplesTerminalFailure
                + stats.samplesCancelled + stats.samplesDiscardedOnLoss,
            "every queued sample ends appended, terminally failed, cancelled or discarded",
            file: file, line: line)
        XCTAssertEqual(
            stats.appendAttempts,
            stats.picturesWritten + stats.appendRefusals + stats.samplesTerminalFailure,
            "every append attempt ends accepted, refused or terminally failed",
            file: file, line: line)
        XCTAssertEqual(recorder.pendingPictures, 0,
                       "no sample is still pending after finish", file: file, line: line)
    }

    // MARK: clean recording and reconciliation

    func testCleanRecordPublishesAndReconcilesEveryOfferedSample() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("clean") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = StreamRecorder(url: destination, rate: rate("30"))
            try recorder.start()
            try recorder.feed(data)
            let outcome = try recorder.finish(timeout: 60)
            guard case .published(let url) = outcome else {
                XCTFail("expected .published, got \(outcome)"); return
            }
            XCTAssertEqual(url.path, destination.path)
            let reference = try RecorderStreams.samples(data, rate: "30")
            let stats = recorder.stats
            XCTAssertEqual(stats.samplesOffered, reference.count)
            XCTAssertEqual(stats.picturesWritten, reference.count)
            XCTAssertEqual(stats.samplesDroppedForOverflow, 0)
            XCTAssertEqual(stats.samplesTerminalFailure, 0)
            XCTAssertEqual(stats.samplesCancelled, 0)
            XCTAssertEqual(stats.samplesDiscardedOnLoss, 0)
            XCTAssertEqual(stats.samplesSuppressedAfterLoss, 0)
            XCTAssertEqual(stats.offeredBeforeStart, 0)
            XCTAssertEqual(stats.offeredAfterFinish, 0)
            XCTAssertFalse(recorder.lossLatched)
            XCTAssertNil(recorder.lossReason)
            assertReconciliation(recorder)
            XCTAssertEqual(scratchEntries(dir), ["out.mp4"],
                           "exactly the destination remains; no staging, no retention")
            XCTAssertEqual(stats.publicationWarnings, [])
            XCTAssertNil(stats.finishError)
        }
    }

    func testFirstPictureCanArriveOnlyDuringEOFFlush() throws {
        let input = try fixture("a_idr_start.h264")
        let second = try XCTUnwrap(RecorderStreams.pSliceOffsets(input).first)
        try withScratch("first-at-eof") { dir in
            let destination = dir.appendingPathComponent("single.mp4")
            let recorder = StreamRecorder(url: destination, rate: rate("30"))
            try recorder.start()
            try recorder.feed(input.prefix(upTo: second))
            XCTAssertEqual(recorder.stats.samplesOffered, 0)
            XCTAssertEqual(try recorder.finish(), .published(destination))
            XCTAssertEqual(recorder.stats.picturesWritten, 1)
            assertReconciliation(recorder)
        }
    }

    func testFeedBeforeStartThrowsAndDirectOfferIsRejected() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("prestart") { dir in
            let recorder = StreamRecorder(
                url: dir.appendingPathComponent("out.mp4"), rate: rate("30"))
            XCTAssertThrowsError(try recorder.feed(data)) { error in
                XCTAssertEqual(error as? RecorderError, RecorderError.notStarted)
            }
            // The direct offer seam records a rejection instead of throwing.
            let reference = try RecorderStreams.samples(data, rate: "30")
            recorder.offer(reference[0])
            XCTAssertEqual(recorder.stats.samplesOffered, 1)
            XCTAssertEqual(recorder.stats.offeredBeforeStart, 1)
            XCTAssertEqual(recorder.stats.samplesQueued, 0)
            XCTAssertEqual(recorder.pendingPictures, 0)
            XCTAssertEqual(scratchEntries(dir), [], "nothing was created")
        }
    }

    func testOfferAfterFinishIsRejectedAndSecondFinishErrors() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("postfinish") { dir in
            let recorder = StreamRecorder(
                url: dir.appendingPathComponent("out.mp4"), rate: rate("30"))
            try recorder.start()
            let reference = try RecorderStreams.samples(data, rate: "30")
            recorder.offer(reference[0])
            _ = try recorder.finish(timeout: 60)
            recorder.offer(reference[1])
            XCTAssertEqual(recorder.stats.offeredAfterFinish, 1)
            XCTAssertEqual(recorder.stats.samplesOffered, 2)
            XCTAssertThrowsError(try recorder.finish(timeout: 5)) { error in
                XCTAssertEqual(error as? RecorderError, RecorderError.alreadyFinished)
            }
            assertReconciliation(recorder)
        }
    }

    // MARK: bounds — count, bytes, and the loss they latch

    func testPendingCountBoundDropsWithinTheBoundAndKeepsThePrefix() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("count-bound") { dir in
            // A bound drop is a real loss and keeps only the queued prefix — but it must be
            // driven by a writer that genuinely makes no room, never by a batch that merely
            // arrived in one feed. The first append is held past the backpressure deadline,
            // so the pending queue really is full and the next offer must be dropped, latched
            // and the rest suppressed. (Offering the whole batch atomically used to give the
            // same outcome for any oversized batch, which made the outcome depend on read
            // chunking; a batch is now offered as room allows.)
            var options = StreamRecorder.Options()
            options.maxPendingPictures = 1
            options.maxBackpressureWait = 0.25
            let entered = DispatchSemaphore(value: 0)
            let release = DispatchSemaphore(value: 0)
            let box = EngineBox()
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = scriptedRecorder(url: destination, options: options, box: box) { staging, type in
                ScriptedEngine(inner: AVAssetWriterEngine(outputURL: staging, fileType: type)) { index in
                    if index == 0 {
                        entered.signal()
                        _ = release.wait(timeout: .now() + 5)
                    }
                }
            }
            try recorder.start()
            // Release the blocked append only after the feeding thread has waited out its
            // deadline: the queue cannot make room in time, so the bound drop is deterministic.
            DispatchQueue.global().asyncAfter(deadline: .now() + 1.0) { release.signal() }
            try recorder.feed(data)
            XCTAssertEqual(entered.wait(timeout: .now() + 2), .success,
                           "the writer had taken the head sample and was stalled")
            let outcome = try recorder.finish(timeout: 60)
            guard case .publishedIncomplete(let kept, let reason) = outcome else {
                XCTFail("expected .publishedIncomplete, got \(outcome)"); return
            }
            XCTAssertTrue(recorder.lossLatched)
            XCTAssertFalse(reason.isEmpty)
            let stats = recorder.stats
            XCTAssertEqual(stats.samplesDroppedForOverflow, 1)
            XCTAssertEqual(stats.samplesDiscardedOnLoss, 0,
                           "the queued pre-loss sample is the prefix tail and is kept")
            XCTAssertEqual(stats.picturesWritten, 1)
            XCTAssertEqual(stats.samplesSuppressedAfterLoss, reference(data).count - 2)
            assertReconciliation(recorder)
            XCTAssertFalse(FileManager.default.fileExists(atPath: destination.path),
                           "a loss never publishes under the requested name")
            XCTAssertTrue(kept.lastPathComponent.contains(".incomplete-"),
                          "the prefix is kept at an exclusive incomplete sibling: \(kept.lastPathComponent)")
            XCTAssertEqual(scratchEntries(dir), [kept.lastPathComponent])
            // The kept prefix is a validated movie of exactly the written sample.
            let report = StructuralVerifier.verify(
                file: kept, expectedPTS: expectedPTS(data)[0..<1].map { $0 },
                expectedSync: expectedSync(data)[0..<1].map { $0 },
                expectedBytes: expectedBytes(data)[0],
                frameDuration: rate("30").frameDuration)
            XCTAssertTrue(report.passed, report.failureSummary)
            XCTAssertEqual(report.mediaSamples, 1)
        }
    }

    func testPendingCountIncludesTheInFlightAppend() throws {
        let reference = try RecorderStreams.samples(fixture("a_idr_start.h264"), rate: "30")
        XCTAssertGreaterThan(reference.count, 1)
        try withScratch("in-flight-bound") { dir in
            let entered = DispatchSemaphore(value: 0)
            let release = DispatchSemaphore(value: 0)
            var options = StreamRecorder.Options()
            options.maxPendingPictures = 1
            let recorder = scriptedRecorder(url: dir.appendingPathComponent("out.mp4"),
                                            options: options, box: EngineBox()) { staging, type in
                ScriptedEngine(inner: AVAssetWriterEngine(outputURL: staging, fileType: type)) { index in
                    if index == 0 {
                        entered.signal()
                        _ = release.wait(timeout: .now() + 5)
                    }
                }
            }
            try recorder.start()
            recorder.offer(reference[0])
            XCTAssertEqual(entered.wait(timeout: .now() + 5), .success)
            recorder.offer(reference[1])
            XCTAssertEqual(recorder.pendingHighWater.pictures, 1)
            XCTAssertEqual(recorder.stats.samplesDroppedForOverflow, 1)
            release.signal()
            guard case .publishedIncomplete = try recorder.finish() else {
                return XCTFail("a full in-flight queue must preserve only the first picture")
            }
            XCTAssertEqual(recorder.stats.picturesWritten, 1)
            assertReconciliation(recorder)
        }
    }

    /// A Cancel whose bounded discard gives up on a wedged append must survive that append
    /// finishing later. The discard sweeps the queue (the in-flight head included) into
    /// `samplesCancelled` from the caller's thread; when the append then returns, the pump must
    /// not remove a head that is no longer queued (that traps on the empty queue) nor count the
    /// sample a second time. The abandoned discard still cancels the writer and removes the
    /// staging file once the writer queue is free again.
    func testACancelThatGivesUpOnAWedgedAppendSurvivesTheAppendFinishingLater() throws {
        let reference = try RecorderStreams.samples(fixture("a_idr_start.h264"), rate: "30")
        XCTAssertGreaterThan(reference.count, 1)
        try withScratch("late-append") { dir in
            let entered = DispatchSemaphore(value: 0)
            let release = DispatchSemaphore(value: 0)
            let box = EngineBox()
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = scriptedRecorder(url: destination, box: box) { staging, type in
                ScriptedEngine(inner: AVAssetWriterEngine(outputURL: staging, fileType: type)) { index in
                    if index == 0 {
                        entered.signal()
                        _ = release.wait(timeout: .now() + 10)
                    }
                }
            }
            try recorder.start()
            recorder.offer(reference[0])
            XCTAssertEqual(entered.wait(timeout: .now() + 5), .success,
                           "the writer took the head sample and is wedged in its append")
            recorder.offer(reference[1])
            let cancelStarted = Date()
            recorder.abort()
            XCTAssertLessThan(Date().timeIntervalSince(cancelStarted), 5,
                              "the cancel is bounded while the append is wedged")
            XCTAssertTrue(recorder.stats.publicationWarnings.contains { $0.contains("did not answer") },
                          "the abandoned writer is reported: \(recorder.stats.publicationWarnings)")
            release.signal()                      // the wedged append now returns
            let deadline = Date(timeIntervalSinceNow: 10)
            while (box.engine?.cancelCalls ?? 0) == 0, Date() < deadline {
                Thread.sleep(forTimeInterval: 0.01)
            }
            XCTAssertEqual(box.engine?.cancelCalls, 1, "the abandoned discard cancels the writer once")
            let stats = recorder.stats
            XCTAssertEqual(stats.picturesWritten, 0, "a cancelled run writes nothing it reports")
            XCTAssertEqual(stats.samplesCancelled, 2, "both queued samples are counted once, as cancelled")
            XCTAssertEqual(recorder.pendingPictures, 0)
            assertReconciliation(recorder)
            XCTAssertFalse(FileManager.default.fileExists(atPath: destination.path))
            XCTAssertEqual(scratchEntries(dir), [], "the abandoned discard still removes the staging")
        }
    }

    func testPendingByteBoundDropsWithinTheBoundAndKeepsThePrefix() throws {
        let data = try fixture("a_idr_start.h264")
        let reference = try RecorderStreams.samples(data, rate: "30")
        let firstBytes = RecorderStreams.bytes(reference[0])!.count
        let secondBytes = RecorderStreams.bytes(reference[1])!.count
        try withScratch("byte-bound") { dir in
            // A byte-bound drop is a real loss and keeps only the queued prefix, but — like the
            // picture bound — it must be driven by a writer that genuinely makes no room, not by
            // a batch that merely arrived in one feed (the wait now covers byte room too).
            // The first append is held past the backpressure deadline, so the second offer
            // deterministically exceeds the byte bound.
            var options = StreamRecorder.Options()
            options.maxPendingBytes = firstBytes + secondBytes - 1
            options.maxBackpressureWait = 0.25
            let entered = DispatchSemaphore(value: 0)
            let release = DispatchSemaphore(value: 0)
            let box = EngineBox()
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = scriptedRecorder(url: destination, options: options, box: box) { staging, type in
                ScriptedEngine(inner: AVAssetWriterEngine(outputURL: staging, fileType: type)) { index in
                    if index == 0 {
                        entered.signal()
                        _ = release.wait(timeout: .now() + 5)
                    }
                }
            }
            try recorder.start()
            DispatchQueue.global().asyncAfter(deadline: .now() + 1.0) { release.signal() }
            try recorder.feed(data)
            XCTAssertEqual(entered.wait(timeout: .now() + 2), .success,
                           "the writer had taken the head sample and was stalled")
            let outcome = try recorder.finish(timeout: 60)
            guard case .publishedIncomplete(let kept, _) = outcome else {
                XCTFail("expected .publishedIncomplete, got \(outcome)"); return
            }
            let stats = recorder.stats
            XCTAssertEqual(stats.samplesDroppedForOverflow, 1)
            XCTAssertEqual(stats.picturesWritten, 1)
            XCTAssertEqual(stats.samplesDiscardedOnLoss, 0,
                           "the queued pre-loss sample is the prefix tail and is kept")
            XCTAssertEqual(stats.samplesSuppressedAfterLoss, reference.count - 2)
            XCTAssertTrue(recorder.lossLatched)
            assertReconciliation(recorder)
            XCTAssertFalse(FileManager.default.fileExists(atPath: destination.path))
            XCTAssertEqual(scratchEntries(dir), [kept.lastPathComponent])
        }
    }

    // MARK: append rejection and build failure (writer-engine scripts)

    func testTransientAppendRejectionIsRetriedAndCountedSeparately() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("transient") { dir in
            let box = EngineBox()
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = scriptedRecorder(url: destination, box: box) { staging, type in
                ScriptedEngine(inner: AVAssetWriterEngine(outputURL: staging, fileType: type),
                               transientRefusals: 5)
            }
            try recorder.start()
            try recorder.feed(data)
            let outcome = try recorder.finish(timeout: 60)
            guard case .published = outcome else {
                XCTFail("expected a clean publication, got \(outcome)"); return
            }
            let stats = recorder.stats
            XCTAssertEqual(stats.appendRefusals, 5, "retries are counted separately")
            XCTAssertEqual(stats.picturesWritten, try RecorderStreams.samples(data, rate: "30").count)
            XCTAssertGreaterThanOrEqual(stats.appendAttempts, stats.picturesWritten + 5)
            XCTAssertFalse(recorder.lossLatched, "a transient refusal is not a loss")
            assertReconciliation(recorder)
            XCTAssertEqual(scratchEntries(dir), ["out.mp4"])
        }
    }

    func testPermanentAppendRejectionLatchesAfterTheBoundedBackpressureWait() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("permanent") { dir in
            let box = EngineBox()
            var options = StreamRecorder.Options()
            options.maxBackpressureWait = 0.3
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = scriptedRecorder(
                url: destination, options: options, box: box) { staging, type in
                    ScriptedEngine(inner: AVAssetWriterEngine(outputURL: staging, fileType: type),
                                   refuseAfterAppendCount: 3)
                }
            try recorder.start()
            try recorder.feed(data)
            let outcome = try recorder.finish(timeout: 60)
            guard case .publishedIncomplete(let kept, let reason) = outcome else {
                XCTFail("expected .publishedIncomplete after a permanent rejection, got \(outcome)")
                return
            }
            XCTAssertTrue(reason.contains("backpressure"), "reason: \(reason)")
            let stats = recorder.stats
            XCTAssertEqual(stats.picturesWritten, 3, "the accepted prefix is kept")
            XCTAssertGreaterThan(stats.appendRefusals, 0)
            XCTAssertEqual(stats.samplesDiscardedOnLoss,
                           stats.samplesQueued - stats.picturesWritten,
                           "every queued successor is discarded at the latch")
            XCTAssertTrue(recorder.lossLatched)
            assertReconciliation(recorder)
            XCTAssertFalse(FileManager.default.fileExists(atPath: destination.path))
            XCTAssertEqual(scratchEntries(dir), [kept.lastPathComponent])
            let report = StructuralVerifier.verify(
                file: kept,
                expectedPTS: Array(expectedPTS(data)[0..<3]),
                expectedSync: Array(expectedSync(data)[0..<3]),
                expectedBytes: expectedBytes(data)[0] + expectedBytes(data)[1]
                    + expectedBytes(data)[2],
                frameDuration: rate("30").frameDuration)
            XCTAssertTrue(report.passed, report.failureSummary)
            XCTAssertEqual(report.mediaSamples, 3)
        }
    }

    func testForcedSlot8BuildFailureKeepsTheContiguousPrefix() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("build-failure") { dir in
            let box = EngineBox()
            let destination = dir.appendingPathComponent("out.mp4")
            // The forced build failure lands on the ninth picture (index 8):
            // eight pictures are appended, the rest never reach the writer.
            let recorder = scriptedRecorder(url: destination, box: box) { staging, type in
                ScriptedEngine(inner: AVAssetWriterEngine(outputURL: staging, fileType: type),
                               throwAtAppendIndex: 8)
            }
            try recorder.start()
            try recorder.feed(data)
            let outcome = try recorder.finish(timeout: 60)
            guard case .publishedIncomplete(let kept, let reason) = outcome else {
                XCTFail("expected .publishedIncomplete, got \(outcome)"); return
            }
            XCTAssertTrue(reason.contains("build failure"), "reason: \(reason)")
            let stats = recorder.stats
            XCTAssertEqual(stats.picturesWritten, 8)
            XCTAssertEqual(stats.samplesTerminalFailure, 1)
            XCTAssertEqual(stats.appendAttempts, 9)
            XCTAssertEqual(stats.samplesDiscardedOnLoss,
                           stats.samplesQueued - stats.picturesWritten - 1)
            XCTAssertTrue(recorder.lossLatched)
            assertReconciliation(recorder)
            XCTAssertFalse(FileManager.default.fileExists(atPath: destination.path))
            XCTAssertEqual(scratchEntries(dir), [kept.lastPathComponent])
            let report = StructuralVerifier.verify(
                file: kept,
                expectedPTS: Array(expectedPTS(data)[0..<8]),
                expectedSync: Array(expectedSync(data)[0..<8]),
                expectedBytes: expectedBytes(data)[0..<8].reduce(0, +),
                frameDuration: rate("30").frameDuration)
            XCTAssertTrue(report.passed, report.failureSummary)
            XCTAssertEqual(report.mediaSamples, 8)
        }
    }

    // MARK: finish, storage and zero-picture failures

    func testDelayedFinishTimesOutAndLeavesNoFiles() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("delayed-finish") { dir in
            let box = EngineBox()
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = scriptedRecorder(url: destination, box: box) { staging, type in
                ScriptedEngine(inner: AVAssetWriterEngine(outputURL: staging, fileType: type),
                               finishDelay: 1.5)
            }
            try recorder.start()
            try recorder.feed(data)
            XCTAssertThrowsError(try recorder.finish(timeout: 0.3)) { error in
                XCTAssertEqual(error as? RecorderError, RecorderError.finishTimedOut)
            }
            XCTAssertEqual(scratchEntries(dir), [], "timeout joins cleanup before returning")
            XCTAssertEqual(box.engine?.cancelCalls, 1)
            XCTAssertFalse(FileManager.default.fileExists(atPath: destination.path))
        }
    }

    func testStorageFailureAtWriterStartFailsTheRun() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("storage") { dir in
            // The output directory does not exist: the writer cannot be created.
            let destination = dir.appendingPathComponent("missing/out.mp4")
            let recorder = StreamRecorder(url: destination, rate: rate("30"))
            try recorder.start()
            try recorder.feed(data)
            XCTAssertThrowsError(try recorder.finish(timeout: 30)) { error in
                guard case .writerFailed = error as? RecorderError else {
                    XCTFail("expected .writerFailed, got \(error)"); return
                }
            }
            XCTAssertFalse(FileManager.default.fileExists(atPath: destination.path))
            // Nothing is left anywhere the recorder owns.
            XCTAssertEqual(scratchEntries(dir), [], "no directory was created by the recorder")
            XCTAssertTrue(recorder.stats.picturesWritten == 0)
        }
    }

    func testBlockedFirstIDRRecordsNothingAndLeavesNoFile() throws {
        let data = try fixture("b_mid_gop_no_idr.h264")
        try withScratch("blocked-idr") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = StreamRecorder(url: destination, rate: rate("30"))
            try recorder.start()
            try recorder.feed(data)
            XCTAssertThrowsError(try recorder.finish(timeout: 30)) { error in
                XCTAssertEqual(error as? RecorderError, RecorderError.noPicturesRecorded)
            }
            XCTAssertEqual(recorder.stats.picturesWritten, 0)
            XCTAssertEqual(scratchEntries(dir), [], "no destination, no staging, no retained file")
            XCTAssertFalse(recorder.lossLatched,
                           "no sync was ever established — a refusal, not a detected loss")
        }
    }

    // MARK: structural verifier failure modes

    func testWrongExpectedSampleCountFailsVerification() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("wrong-count") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = StreamRecorder(url: destination, rate: rate("30"))
            try recorder.start()
            try recorder.feed(data)
            _ = try recorder.finish(timeout: 60)
            var pts = expectedPTS(data)
            pts.append(CMTime(value: 999, timescale: 30))   // one sample too many
            let report = StructuralVerifier.verify(
                file: destination, expectedPTS: pts,
                expectedSync: expectedSync(data) + [true],
                expectedBytes: expectedBytes(data).reduce(0, +),
                frameDuration: rate("30").frameDuration)
            XCTAssertFalse(report.passed, "a wrong count must never verify")
            XCTAssertTrue(report.failureSummary.contains("media sample"),
                          report.failureSummary)
        }
    }

    func testStructuralWalkRejectsExpectedDigestWithWrongSyncFlag() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("wrong-sync") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = StreamRecorder(url: destination, rate: rate("30"))
            try recorder.start()
            try recorder.feed(data)
            XCTAssertEqual(try recorder.finish(), .published(destination))

            var wrongIdentity = RecordingIdentity()
            let reference = try RecorderStreams.samples(data, rate: "30")
            for (index, sample) in reference.enumerated() {
                XCTAssertTrue(wrongIdentity.append(sample.sample, sync: index == 2 || sample.isSync))
            }
            let report = StructuralVerifier.verify(
                file: destination, count: reference.count, bytes: recorder.stats.bytesWritten,
                digest: wrongIdentity.digest, rate: rate("30"))
            XCTAssertFalse(report.passed)
            XCTAssertTrue(report.failureSummary.contains("sync flags"), report.failureSummary)
        }
    }

    func testTruncatedTailFailsVerification() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("corrupt") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = StreamRecorder(url: destination, rate: rate("30"))
            try recorder.start()
            try recorder.feed(data)
            _ = try recorder.finish(timeout: 60)
            // Corrupt the tail of the finished file: the reader must not reach
            // .completed with the full media count, so verification fails.
            let bytes = try Data(contentsOf: destination)
            try bytes.dropLast(min(96, bytes.count / 4)).write(to: destination)
            let report = StructuralVerifier.verify(
                file: destination, expectedPTS: expectedPTS(data),
                expectedSync: expectedSync(data),
                expectedBytes: expectedBytes(data).reduce(0, +),
                frameDuration: rate("30").frameDuration)
            XCTAssertFalse(report.passed, "a corrupt tail must never verify")
        }
    }

    func testShiftedEndPresentationTimesFailVerification() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("end-shift") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = StreamRecorder(url: destination, rate: rate("30"))
            try recorder.start()
            try recorder.feed(data)
            _ = try recorder.finish(timeout: 60)
            // Shift the last presentation time by one slot: the structural walk
            // must report the mismatch instead of accepting the file.
            var pts = expectedPTS(data)
            let shifted = CMTimeAdd(pts[pts.count - 1], rate("30").frameDuration)
            pts[pts.count - 1] = shifted
            let report = StructuralVerifier.verify(
                file: destination, expectedPTS: pts,
                expectedSync: expectedSync(data),
                expectedBytes: expectedBytes(data).reduce(0, +),
                frameDuration: rate("30").frameDuration)
            XCTAssertFalse(report.passed, "an end-shifted sample must never verify")
            XCTAssertTrue(report.failureSummary.contains("presentation time"),
                          report.failureSummary)
        }
    }

    // MARK: input/output alias guard

    func testAliasGuardRefusesEverySameFileFormAndAcceptsDistinctPaths() throws {
        try withScratch("alias") { dir in
            let input = dir.appendingPathComponent("in.h264")
            scratchWrite(input, "stream bytes")
            let distinct = dir.appendingPathComponent("out.mp4")

            // The literal same path.
            XCTAssertThrowsError(try AliasGuard.check(input: input.path, output: input.path)) {
                error in
                XCTAssertTrue(error is AliasGuard.AliasError, "\(error)")
            }
            // A hard link to the same file.
            let hardlink = dir.appendingPathComponent("hard.mp4")
            XCTAssertNoThrow(try FileManager.default.linkItem(at: input, to: hardlink))
            XCTAssertThrowsError(try AliasGuard.check(input: input.path, output: hardlink.path))
            // A symlink to the input (stat follows the link: same inode).
            let symlink = dir.appendingPathComponent("link.mp4")
            XCTAssertNoThrow(
                try FileManager.default.createSymbolicLink(at: symlink, withDestinationURL: input))
            XCTAssertThrowsError(try AliasGuard.check(input: input.path, output: symlink.path))

            // Distinct paths, a not-yet-existing output and stdin are accepted.
            XCTAssertNoThrow(try AliasGuard.check(input: input.path, output: distinct.path))
            XCTAssertNoThrow(
                try AliasGuard.check(input: input.path, output: dir.appendingPathComponent("new/out.mp4").path))
            XCTAssertNoThrow(try AliasGuard.check(input: "-", output: distinct.path))
        }
    }

    // MARK: shared reference identities

    private func reference(_ data: Data) -> [ReceiveSample] {
        guard let samples = try? RecorderStreams.samples(data, rate: "30") else {
            preconditionFailure("the reference session must parse the fixture")
        }
        return samples
    }

    private func expectedPTS(_ data: Data) -> [CMTime] {
        reference(data).map { CMSampleBufferGetPresentationTimeStamp($0.sample) }
    }

    private func expectedSync(_ data: Data) -> [Bool] {
        reference(data).map { $0.isSync }
    }

    private func expectedBytes(_ data: Data) -> [Int] {
        reference(data).map { RecorderStreams.bytes($0)?.count ?? 0 }
    }
}
