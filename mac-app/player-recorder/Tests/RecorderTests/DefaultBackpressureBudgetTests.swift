// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The recorder's default per-feed wait budget: `StreamRecorder.Options`
// .maxBackpressureWait defaults to 5.0 s, and that default must really govern
// the run, not just exist as a constant. Two checks pin it:
// the default value itself (an exact read: 4 or 6 fail it) and the behaviour it
// produces while the writer is held on its first append: `feed` waits out the
// default budget, latches the loss, and the result is not reported complete.
// The wait is timed with the monotonic clock the recorder's own deadline uses
// (`DispatchTime`); a wait that ended early for any reason fails the lower bound.
//
// Five seconds is a provisional value. It must be reassessed when the recorder is
// connected to the live receiver. This test pins today's default and does not
// settle it; a deliberate change of the default updates this test.
import AVFoundation
import CoreMedia
import Foundation
import XCTest
import GogglesLinkPlayback
@testable import GogglesLinkRecorder

final class DefaultBackpressureBudgetTests: XCTestCase {

    private func rate(_ text: String) -> VideoRate {
        // Fixed literals only; a bad literal is a test bug that must stop the run.
        guard case .success(let value) = VideoRate.parse(text) else {
            preconditionFailure("test rate \(text) does not parse")
        }
        return value
    }

    /// A recorder made with default options carries a 5 s per-feed wait budget:
    /// the default read off fresh `Options`, and the default a default-constructed
    /// recorder actually stores. Exact equality on both — 4.0 or 6.0 must fail.
    func testDefaultOptionsCarryTheFiveSecondPerFeedWaitBudget() throws {
        XCTAssertEqual(StreamRecorder.Options().maxBackpressureWait, 5.0,
                       "the default per-feed wait budget is 5 s (4 or 6 must fail here)")
        // Never started, so nothing is written: the path needs no folder.
        let recorder = StreamRecorder(
            url: FileManager.default.temporaryDirectory.appendingPathComponent(
                "gl-record-tests-default-budget-\(UUID().uuidString).mp4"),
            rate: rate("30"))
        XCTAssertEqual(recorder.options.maxBackpressureWait, 5.0,
                       "a default-constructed recorder runs with the 5 s default")
    }

    /// The default really governs the run: with the wait budget left at its default
    /// and a writer whose first append is held (it never makes room), a `feed` of a
    /// stream larger than the picture bound parks until the default deadline — about
    /// 5 s — and then latches the loss; the run finishes incomplete, never complete.
    ///
    /// Only the picture bound is tightened (to 1) so the queue is full one sample in;
    /// `maxBackpressureWait` is untouched, so the measured wait IS the default.
    /// Bounds: the wait loop cannot return before its deadline (lower bound is one
    /// way), and the upper bound tolerates loaded machines while still catching an
    /// ignored budget (the feed would sit on the writer gate for its full 30 s) or
    /// a greatly lengthened one. A 1 s budget — or none at all — returns in far
    /// under the lower bound and fails.
    func testAHeldWriterReturnsTheFeedAfterTheDefaultFiveSecondBudget() throws {
        let data = try fixture("a_idr_start.h264")
        // Not `withScratch`: that removes its folder on every exit and ignores a failure to.
        // `abort()` gives up on a busy writer after 2 s, so this folder goes only once the
        // writer has stopped and the recorder's queued work is done.
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent(
            "gl-record-tests-held-writer-default-budget-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let writerStartEntered = Locked(false)
        let writerStopped = DispatchSemaphore(value: 0)
        weak var recorderAlive: StreamRecorder?
        // Runs last, after the recorder has been let go. Both waits share one 10 s limit.
        defer {
            let deadline = DispatchTime.now() + 10
            let stopped = !writerStartEntered.value
                || writerStopped.wait(timeout: deadline) == .success
            // The recorder's queued cancel-and-discard block holds the recorder until it
            // returns, so a released recorder has no staging cleanup still to run.
            while recorderAlive != nil, DispatchTime.now() < deadline {
                Thread.sleep(forTimeInterval: 0.02)
            }
            if stopped, recorderAlive == nil {
                do {
                    try FileManager.default.removeItem(at: dir)
                } catch {
                    XCTFail("scratch directory could not be removed: \(dir.path): \(error)")
                }
            } else {
                XCTFail("cleanup not confirmed within 10 s (writer stopped: \(stopped), "
                    + "recorder released: \(recorderAlive == nil)); scratch directory retained "
                    + "for inspection at \(dir.path)")
            }
        }
        do {
            var options = StreamRecorder.Options()
            options.maxPendingPictures = 1     // one head in flight fills the queue
            let entered = DispatchSemaphore(value: 0)
            let release = DispatchSemaphore(value: 0)
            let appendReturned = Locked(false)
            let gateTimedOut = Locked(false)
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = StreamRecorder(
                url: destination, rate: rate("30"), options: options,
                engineFactory: { staging, fileType in
                    let real = StopReportingEngine(
                        AVAssetWriterEngine(outputURL: staging, fileType: fileType),
                        startEntered: writerStartEntered, stopped: writerStopped)
                    return ScriptedEngine(inner: real) { index in
                        if index == 0 {
                            entered.signal()
                            let gate = release.wait(timeout: .now() + 30)
                            gateTimedOut.update { $0 = gate == .timedOut }
                            appendReturned.update { $0 = true }
                        }
                    }
                })
            recorderAlive = recorder
            // Runs on every way out of this block, before the recorder is let go.
            defer {
                release.signal()
                recorder.abort()               // no effect once `finish` has run
                XCTAssertFalse(recorder.stats.publicationWarnings.contains { $0.contains("did not answer") },
                               "the recorder's cancel gave up waiting for the writer")
            }
            try recorder.start()
            let started = DispatchTime.now()
            try recorder.feed(data)
            let feedElapsed = Double(DispatchTime.now().uptimeNanoseconds
                                     - started.uptimeNanoseconds) / 1_000_000_000
            // Hard 5-second bounds on purpose (never derived from the live option):
            // a default shortened to 1 s — or a budget ignored entirely — returns
            // in far under 4 s and fails; a lengthened default is caught by the value test.
            XCTAssertGreaterThanOrEqual(feedElapsed, 4.0,
                "feed returned in \(feedElapsed) s; a real 5 s default cannot return in "
                    + "under 4 s, so a shortened (1 s) or absent budget fails here")
            XCTAssertLessThan(feedElapsed, 12.0,
                "feed took \(feedElapsed) s with a held writer; an ignored budget would "
                    + "park for the gate's full 30 s; 12 s leaves room for a loaded "
                    + "machine")
            XCTAssertTrue(recorder.lossLatched,
                          "the wait expiring against a held writer is a recorded loss")
            XCTAssertEqual(entered.wait(timeout: .now() + 5), .success,
                           "the writer took the head sample into its first append")
            XCTAssertFalse(appendReturned.value,
                           "that append had not returned when `feed` returned")
            release.signal()
            let outcome = try recorder.finish(timeout: 60)
            guard case .publishedIncomplete(let kept, _) = outcome else {
                XCTFail("a run whose default budget expired is not reported complete, got \(outcome)")
                return
            }
            XCTAssertFalse(gateTimedOut.value, "the test, not the gate's 30 s limit, released the writer")
            let stats = recorder.stats
            XCTAssertEqual(stats.samplesDroppedForOverflow, 1,
                           "the offer that waited out the budget drops through the overflow bucket")
            XCTAssertEqual(stats.picturesWritten, 1, "only the held head sample made it in")
            XCTAssertFalse(FileManager.default.fileExists(atPath: destination.path),
                           "a loss never publishes under the requested name")
            XCTAssertEqual(scratchEntries(dir), [kept.lastPathComponent],
                           "exactly the incomplete prefix remains; no staging, no leftovers")
        }
    }
}

/// Passes every call to the real writer engine and reports whether a writer may exist and
/// when it has stopped. A writer may exist from the moment `start` is entered, including a
/// start that is still running or failed part-way. It has stopped once `cancel()` has returned
/// (`AVAssetWriter.cancelWriting` blocks until writing is cancelled) or `finish` has returned
/// `.completed`. The recorder calls its writer from one serial
/// queue, so by then every earlier append has returned.
private final class StopReportingEngine: WriterEngine, @unchecked Sendable {
    private let inner: WriterEngine
    private let startEntered: Locked<Bool>
    private let stopped: DispatchSemaphore

    init(_ inner: WriterEngine, startEntered: Locked<Bool>, stopped: DispatchSemaphore) {
        self.inner = inner
        self.startEntered = startEntered
        self.stopped = stopped
    }

    func start(format: CMVideoFormatDescription, atSourceTime sourceTime: CMTime,
               mediaTimeScale: CMTimeScale) throws {
        startEntered.update { $0 = true }      // before the call: it can fail part-way
        try inner.start(format: format, atSourceTime: sourceTime, mediaTimeScale: mediaTimeScale)
    }

    func append(_ sample: CMSampleBuffer) throws -> EngineAppendResult {
        try inner.append(sample)
    }

    func finish(timeout: TimeInterval) -> EngineFinishResult {
        let result = inner.finish(timeout: timeout)
        if case .completed = result { stopped.signal() }
        return result
    }

    func cancel() {
        inner.cancel()
        stopped.signal()
    }
}
