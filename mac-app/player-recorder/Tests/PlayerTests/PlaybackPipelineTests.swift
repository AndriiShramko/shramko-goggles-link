// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// MAC264-C: the player pipeline tests. The bounded display queue, the accounting of every
// decoded picture, the stale-generation discard, the sync window and the "enqueue is not
// presentation" rule are each pinned here.
import CoreMedia
import Foundation
import XCTest
import GogglesLinkPlayback
@testable import GogglesLinkPlayer

final class PlaybackPipelineTests: XCTestCase {
    private var samples: [ReceiveSample] = []

    override func setUpWithError() throws {
        samples = try receiveSamples(from: try RealStream.encode()).samples
        XCTAssertEqual(samples.count, 90)
    }

    /// A player whose decode result is simulated but whose samples and timestamps are A's
    /// real ones. `policy` is the simulated decode session's per-submit behaviour.
    private func player(_ sink: TestDisplaySink, driver: FakeSessionDriver,
                        scheduler: ManualScheduler? = nil,
                        budget: StreamPlayer.Budget = .init(),
                        policy: ((Int, FakeSessionDriver.Handler) -> OSStatus)? = nil)
        -> StreamPlayer {
        driver.policy = policy ?? { _, handler in FakeSessionDriver.deliver(handler); return noErr }
        let decoder = H264SampleDecoder(
            configuration: .init(allowSoftwareFallback: false, outputTimeoutMilliseconds: 10),
            factory: FakeSessionFactory(driver: driver))
        let schedule: StreamPlayer.Scheduler
        if let scheduler {
            schedule = { block in scheduler.schedule(block) }
        } else {
            schedule = StreamPlayer.inlineScheduler
        }
        return StreamPlayer(display: sink, decoder: decoder, budget: budget, scheduler: schedule)
    }

    /// Every decoded picture is accounted for exactly once: enqueued, refused, shed, stale
    /// or still queued. No picture disappears silently.
    private func assertAccounting(_ stats: StreamPlayer.Stats,
                                  file: StaticString = #filePath, line: UInt = #line) {
        XCTAssertEqual(stats.picturesDecoded,
                       stats.picturesEnqueued + stats.picturesRefused + stats.picturesShed
                         + stats.picturesDiscardedStale + stats.picturesDiscardedAtStop
                         + stats.queuedFrames,
                       "decoded pictures are accounted for exactly once", file: file, line: line)
    }

    func testCleanStreamReachesTheLayerWithAFirstFrameAndNoPresentationClaim() {
        let sink = TestDisplaySink()
        let player = self.player(sink, driver: FakeSessionDriver())
        player.start()
        for sample in samples { player.ingest(sample) }
        player.stop()

        let stats = player.stats
        XCTAssertEqual(stats.picturesDecoded, 90)
        XCTAssertEqual(stats.picturesEnqueued, 90)
        XCTAssertEqual(stats.picturesShed, 0)
        XCTAssertEqual(stats.picturesRefused, 0)
        XCTAssertEqual(stats.queuedFrames, 0)
        // Enqueue is not presentation: every enqueued picture stays explicitly unknown.
        XCTAssertEqual(stats.presentationUnknown, stats.picturesEnqueued)
        XCTAssertEqual(stats.firstFramePTS, CMSampleBufferGetPresentationTimeStamp(samples[0].sample))
        XCTAssertNotNil(stats.firstFrameHostTime)
        XCTAssertEqual(sink.enqueued, 90)
        assertAccounting(stats)
    }

    func testStaleDisplayFramesAreShedFirstUnderABoundedQueue() {
        let sink = TestDisplaySink()
        let scheduler = ManualScheduler()
        var budget = StreamPlayer.Budget()
        budget.maxQueuedFrames = 2
        let player = self.player(sink, driver: FakeSessionDriver(), scheduler: scheduler, budget: budget)
        player.start()
        for sample in samples.prefix(10) { player.ingest(sample) }
        // The display work has not run yet: the queue stayed bounded by shedding the oldest.
        XCTAssertLessThanOrEqual(player.stats.maxQueuedFrames, 2)
        XCTAssertGreaterThan(player.stats.picturesShed, 0)
        scheduler.runAll()
        player.stop()
        let stats = player.stats
        XCTAssertLessThanOrEqual(stats.maxQueuedFrames, 2)
        XCTAssertEqual(stats.picturesEnqueued, 2, "only the newest two frames survive the bound")
        assertAccounting(stats)
    }

    func testAStalledLayerKeepsTheQueueBoundedAndShedsTheOldest() {
        let sink = TestDisplaySink()
        sink.isReadyForMoreMediaData = false
        var budget = StreamPlayer.Budget()
        budget.maxQueuedFrames = 3
        let player = self.player(sink, driver: FakeSessionDriver(), budget: budget)
        player.start()
        for sample in samples.prefix(12) { player.ingest(sample) }
        player.stop()
        let stats = player.stats
        XCTAssertEqual(stats.picturesEnqueued, 0, "a stalled layer is never called")
        XCTAssertLessThanOrEqual(stats.maxQueuedFrames, 3)
        XCTAssertGreaterThan(stats.picturesShed + stats.picturesDiscardedAtStop, 0)
        assertAccounting(stats)
    }

    func testAFailedLayerIsCountedAndNeverClaimedAsPresented() {
        let sink = TestDisplaySink()
        sink.status = .failed
        sink.failureDescription = "no window server"
        let player = self.player(sink, driver: FakeSessionDriver())
        player.start()
        for sample in samples.prefix(6) { player.ingest(sample) }
        player.stop()
        let stats = player.stats
        XCTAssertEqual(stats.picturesEnqueued, 0)
        XCTAssertEqual(stats.picturesRefused, 6)
        XCTAssertEqual(stats.presentationUnknown, 0)
        XCTAssertEqual(stats.layerFailure, "no window server")
        assertAccounting(stats)
    }

    func testFlushingDiscardsQueuedFramesFromTheOldGeneration() {
        let sink = TestDisplaySink()
        let scheduler = ManualScheduler()
        let player = self.player(sink, driver: FakeSessionDriver(), scheduler: scheduler)
        player.start()
        for sample in samples.prefix(3) { player.ingest(sample) }
        XCTAssertEqual(player.stats.queuedFrames, 3)

        // A known loss invalidates the display generation: the queued frames belong to the
        // old decode and must never reach the layer. (MAC264-C generation check.)
        player.noteSyncRequired(reason: "frame_num discontinuity", heldPictures: 0, rate: rate30)
        scheduler.runAll()
        player.stop()
        let stats = player.stats
        XCTAssertEqual(stats.picturesEnqueued, 0, "a frame from the old generation is never enqueued")
        XCTAssertEqual(stats.picturesDiscardedStale, 3)
        assertAccounting(stats)
    }

    func testStopOwnsTheFinalFlushAndDoesNotReplayAQueuedFlush() {
        let sink = TestDisplaySink()
        let scheduler = ManualScheduler()
        let player = self.player(sink, driver: FakeSessionDriver(), scheduler: scheduler)
        player.start()
        player.ingest(samples[0])
        player.noteSyncRequired(reason: "loss", heldPictures: 1, rate: rate30)
        XCTAssertEqual(sink.flushes, 0, "the display work is still queued on the scheduler")
        player.stop()
        XCTAssertEqual(sink.flushes, 1, "stop owns the final flush")
        scheduler.runAll()
        XCTAssertEqual(sink.flushes, 1, "a flush queued before stop is not replayed after it")
    }

    func testAKnownLossWaitsForAValidatedIDRBeforeTheLayerSeesMore() {
        let sink = TestDisplaySink()
        let driver = FakeSessionDriver()
        // SIMULATED: the second picture's reference is broken, everything else decodes.
        let policy: (Int, FakeSessionDriver.Handler) -> OSStatus = { index, handler in
            if index == 1 { return -8969 }
            FakeSessionDriver.deliver(handler)
            return noErr
        }
        let player = self.player(sink, driver: driver, policy: policy)
        player.start()
        for sample in samples.prefix(12) { player.ingest(sample) }
        XCTAssertEqual(player.stats.picturesDecoded, 1, "the rejected picture is not decoded")
        guard case .awaitingValidatedIDR = player.stats.decoder.state else {
            return XCTFail("a broken reference marks the decoder degraded")
        }
        // The stream continues without a key picture until picture 30: nothing dependent
        // may reach the layer in between.
        for sample in samples[12..<30] { player.ingest(sample) }
        XCTAssertEqual(player.stats.picturesEnqueued, 1)
        for sample in samples[30...] { player.ingest(sample) }
        player.stop()
        XCTAssertEqual(player.stats.picturesDecoded, 61, "60 pictures decode after the key picture")
        XCTAssertEqual(player.stats.decoder.recoveries, 1)
        assertAccounting(player.stats)
    }

    func testTheSyncWindowEndsARunThatNeverResynchronises() {
        let sink = TestDisplaySink()
        let driver = FakeSessionDriver()
        var budget = StreamPlayer.Budget()
        budget.syncWindowPictures = 5
        // SIMULATED: every submit is refused, so no key picture ever establishes sync.
        let player = self.player(sink, driver: driver, budget: budget,
                                 policy: { _, _ in -8969 })
        player.start()
        for sample in samples.prefix(12) { player.ingest(sample) }
        let stats = player.stats
        XCTAssertTrue(stats.syncWindowExhausted, "no key picture within the window is a failure")
        guard case .failed(let reason) = stats.phase else {
            return XCTFail("a required-window failure is its own phase, not a quiet stop")
        }
        XCTAssertTrue(reason.contains("sync"))
        XCTAssertEqual(stats.picturesEnqueued, 0)
        XCTAssertGreaterThanOrEqual(stats.syncWaitPictures, 1)
        XCTAssertLessThanOrEqual(stats.syncWaitPictures, budget.syncWindowPictures + 1)
        assertAccounting(stats)
    }

    func testEveryDeliveredSampleIsDecodedInOrderEvenWhenTheDisplaySheds() {
        let sink = TestDisplaySink()
        sink.isReadyForMoreMediaData = false
        var budget = StreamPlayer.Budget()
        budget.maxQueuedFrames = 1
        let player = self.player(sink, driver: FakeSessionDriver(), budget: budget)
        player.start()
        for sample in samples.prefix(20) { player.ingest(sample) }
        player.stop()
        XCTAssertEqual(player.stats.samplesIngested, 20)
        XCTAssertEqual(player.stats.picturesDecoded, 20,
                       "display backpressure never skips a decode dependency")
        assertAccounting(player.stats)
    }

    // MARK: sync window and run continuation (MAC264-C senior integration)

    private let rate30 = try! VideoRate.parse("30").get()

    /// SIMULATED: the second picture is refused, so pictures 2...29 wait for the IDR at 30.
    private func refuseSecondPicture(_ index: Int, _ handler: FakeSessionDriver.Handler) -> OSStatus {
        if index == 1 { return -8969 }
        FakeSessionDriver.deliver(handler)
        return noErr
    }

    func testTheIDRThatEndsAWaitIsNeverCountedAgainstTheWindow() {
        var budget = StreamPlayer.Budget()
        budget.syncWindowPictures = 28    // exactly the 28 dependent pictures between the loss and the IDR
        let player = self.player(TestDisplaySink(), driver: FakeSessionDriver(), budget: budget,
                                 policy: { index, handler in self.refuseSecondPicture(index, handler) })
        player.start()
        for sample in samples { XCTAssertTrue(player.ingest(sample)) }
        player.stop()
        let stats = player.stats
        XCTAssertFalse(stats.syncWindowExhausted, "the validated IDR resolves the wait it ends")
        XCTAssertEqual(stats.decoder.recoveries, 1)
        XCTAssertEqual(stats.picturesDecoded, 61)
    }

    func testIngestSaysWhenTheRunCannotContinue() {
        var budget = StreamPlayer.Budget()
        budget.syncWindowPictures = 3
        let player = self.player(TestDisplaySink(), driver: FakeSessionDriver(), budget: budget,
                                 policy: { _, _ in -8969 })   // SIMULATED: every submit refused
        player.start()
        var results: [Bool] = []
        for sample in samples.prefix(8) { results.append(player.ingest(sample)) }
        XCTAssertEqual(results.prefix(4), [true, true, true, true], "decoded or inside the window")
        XCTAssertEqual(results.last, false, "the failed window tells the caller to stop feeding")
        guard case .failed = player.phase else { return XCTFail("a failed window is its own phase") }
        player.stop()
        guard case .failed = player.phase else {
            return XCTFail("stopping must not hide a sync-window failure")
        }
    }

    func testAReceiverWaitThatNeverEndsFailsTheWindowAndFlushesOnce() {
        let sink = TestDisplaySink()
        var budget = StreamPlayer.Budget()
        budget.syncWindowPictures = 60
        let player = self.player(sink, driver: FakeSessionDriver(), budget: budget)
        player.start()
        for sample in samples.prefix(5) { player.ingest(sample) }
        let flushesBefore = sink.flushes
        // A known loss: A withholds pictures from here on and no sample reaches `ingest`.
        var held = 4
        XCTAssertTrue(player.noteSyncRequired(reason: "loss", heldPictures: held, rate: rate30))
        let flushesAfterFirst = sink.flushes
        XCTAssertEqual(flushesAfterFirst, flushesBefore + 1, "the display flushes when the wait begins")
        for _ in 0..<6 {                      // 6 x 10 = 60 held pictures: still inside the window
            held += 10
            XCTAssertTrue(player.noteSyncRequired(reason: "loss", heldPictures: held, rate: rate30))
        }
        XCTAssertEqual(sink.flushes, flushesAfterFirst, "later calls of the same wait do not flush again")
        XCTAssertEqual(player.stats.receiverHeldPictures, 60)
        held += 10
        XCTAssertFalse(player.noteSyncRequired(reason: "loss", heldPictures: held, rate: rate30),
                       "70 withheld pictures exceed the window: a required-window failure")
        let stats = player.stats
        XCTAssertTrue(stats.syncWindowExhausted)
        XCTAssertTrue(stats.syncWindowReason?.contains("withheld by the receiver") == true)
        XCTAssertEqual(stats.decoder.state, .awaitingValidatedIDR(reason: "loss"))
        player.stop()
    }

    func testTheReceiverWaitWindowIsAlsoMeasuredInStreamSeconds() {
        var budget = StreamPlayer.Budget()
        budget.syncWindowPictures = 10_000
        budget.syncWindowStreamSeconds = 2          // 60 pictures at 30 fps
        let player = self.player(TestDisplaySink(), driver: FakeSessionDriver(), budget: budget)
        player.start()
        XCTAssertTrue(player.noteSyncRequired(reason: "no IDR yet", heldPictures: 0, rate: rate30))
        XCTAssertTrue(player.noteSyncRequired(reason: "no IDR yet", heldPictures: 60, rate: rate30))
        XCTAssertFalse(player.noteSyncRequired(reason: "no IDR yet", heldPictures: 61, rate: rate30))
        player.stop()
    }

    func testTheDefaultWindowIsASecondsBoundAtEveryRate() throws {
        // A join into a 4 s key-picture interval at 120 fps waits 480 pictures: legitimate.
        let rate120 = try VideoRate.parse("120").get()
        let player = self.player(TestDisplaySink(), driver: FakeSessionDriver())
        player.start()
        XCTAssertTrue(player.noteSyncRequired(reason: "joining", heldPictures: 0, rate: rate120))
        XCTAssertTrue(player.noteSyncRequired(reason: "joining", heldPictures: 480, rate: rate120),
                      "4 s at 120 fps is inside the default window")
        XCTAssertTrue(player.noteSyncRequired(reason: "joining", heldPictures: 1200, rate: rate120),
                      "exactly 10 s at 120 fps is still inside it")
        XCTAssertFalse(player.noteSyncRequired(reason: "joining", heldPictures: 1201, rate: rate120),
                       "beyond 10 s the window fails at any rate")
        player.stop()
    }

    func testAValidatedIDRClosesTheReceiverWaitSoTheNextOneStartsFresh() {
        var budget = StreamPlayer.Budget()
        budget.syncWindowPictures = 20
        let player = self.player(TestDisplaySink(), driver: FakeSessionDriver(), budget: budget)
        player.start()
        player.ingest(samples[0])
        XCTAssertTrue(player.noteSyncRequired(reason: "loss", heldPictures: 5, rate: rate30))
        XCTAssertTrue(player.noteSyncRequired(reason: "loss", heldPictures: 25, rate: rate30))
        player.ingest(samples[30])                      // the validated IDR: recovered
        XCTAssertEqual(player.stats.decoder.state, .active)
        XCTAssertEqual(player.stats.receiverHeldPictures, 0)
        // A second loss later counts from its own start, not from the first one.
        XCTAssertTrue(player.noteSyncRequired(reason: "loss", heldPictures: 40, rate: rate30))
        XCTAssertTrue(player.noteSyncRequired(reason: "loss", heldPictures: 60, rate: rate30))
        XCTAssertFalse(player.noteSyncRequired(reason: "loss", heldPictures: 61, rate: rate30))
        player.stop()
    }

    func testAnUnavailableDecoderEndsTheRunAtOnce() {
        let factory = FakeSessionFactory(failure: FakeFailure.hardwareRequiredButRefused)
        let decoder = H264SampleDecoder(configuration: .init(), factory: factory)
        let player = StreamPlayer(display: TestDisplaySink(), decoder: decoder,
                                  scheduler: StreamPlayer.inlineScheduler)
        player.start()
        XCTAssertFalse(player.ingest(samples[0]), "an explicit skip tells the caller to stop")
        let stats = player.stats
        let summary = PlaybackRun.summary(delivered: 1, stats: stats, end: .active,
                                          inputFailed: false, cancelled: false)
        XCTAssertNotNil(summary.decoderUnavailable)
        XCTAssertEqual(PlaybackRun.failures(summary).count, 1, "one failure: the decoder is unavailable")
        player.stop()
    }

    func testAStreamThatEndsWhileTheDecoderWaitsIsNotACleanRun() {
        // SIMULATED refusal at picture 40 of the real stream; the stream then ends at 45,
        // before the next key picture: the tail was never decoded.
        let driver = FakeSessionDriver()
        let player = self.player(TestDisplaySink(), driver: driver,
                                 policy: { index, handler in
                                     if index == 40 { return -8969 }
                                     FakeSessionDriver.deliver(handler)
                                     return noErr
                                 })
        player.start()
        for sample in samples.prefix(45) { player.ingest(sample) }
        let beforeStop = player.stats
        player.stop()
        let summary = PlaybackRun.summary(delivered: 45, stats: beforeStop, end: .endOfStream,
                                          inputFailed: false, cancelled: false)
        XCTAssertGreaterThan(summary.picturesDecoded, 0, "pictures were decoded before the loss")
        XCTAssertNotNil(summary.endedAwaitingIDR)
        let failures = PlaybackRun.failures(summary)
        XCTAssertEqual(failures.count, 1)
        XCTAssertTrue(failures.first?.contains("still waiting for a validated IDR") == true)
    }

    func testLossAndRecoveryInOneReceiverBatchFlushesTheOldGeneration() throws {
        let stream = streamDroppingPicture(at: 10, from: try RealStream.encode())
        let session = ReceiveSession(rate: rate30)
        let batch = try session.feed(stream) + session.finish()
        let outcomes = session.outcomes
        XCTAssertFalse(outcomes.isWaitingForSync, "the batch ends after the recovery IDR")
        XCTAssertGreaterThan(outcomes.preSyncPicturesExcluded, 0, "A withheld pictures across the loss")
        let gapIndex = try XCTUnwrap(batch.indices.first { index in
            index > 0 && batch[index].isSync && batch[index].pictureID > batch[index - 1].pictureID + 1
        }, "the recovered IDR leaves a visible picture-id hole")

        let sink = TestDisplaySink()
        let scheduler = ManualScheduler()
        let driver = FakeSessionDriver()
        var budget = StreamPlayer.Budget()
        budget.maxQueuedFrames = 100
        let player = self.player(sink, driver: driver, scheduler: scheduler, budget: budget)
        player.start()
        XCTAssertTrue(batch.allSatisfy { player.ingest($0) })
        XCTAssertGreaterThanOrEqual(driver.invalidations, 1,
                                    "the known loss flushes the old decoder session before the IDR")
        scheduler.runAll()
        let stats = player.stats
        XCTAssertEqual(stats.picturesDecoded, batch.count)
        XCTAssertEqual(stats.picturesDiscardedStale, gapIndex,
                       "frames queued before the loss are never shown after the recovery")
        XCTAssertEqual(stats.picturesEnqueued, batch.count - gapIndex)
        player.stop()
        assertAccounting(player.stats)
    }

    func testALossBeyondTheSyncWindowFailsBeforeASameBatchRecoveryIDR() throws {
        let stream = streamDroppingPicture(at: 10, from: try RealStream.encode())
        let session = ReceiveSession(rate: rate30)
        let batch = try session.feed(stream) + session.finish()
        let gapIndex = try XCTUnwrap(batch.indices.first { index in
            index > 0 && batch[index].isSync && batch[index].pictureID > batch[index - 1].pictureID + 1
        })
        let gap = batch[gapIndex].pictureID - batch[gapIndex - 1].pictureID - 1
        var budget = StreamPlayer.Budget()
        budget.syncWindowPictures = max(1, gap - 1)
        let player = self.player(TestDisplaySink(), driver: FakeSessionDriver(), budget: budget)
        player.start()
        var results: [Bool] = []
        for sample in batch { results.append(player.ingest(sample)) }
        XCTAssertTrue(results.prefix(gapIndex).allSatisfy { $0 },
                      "pictures before the loss are decoded inside the window")
        XCTAssertEqual(results[gapIndex], false,
                       "the late IDR cannot excuse an exhausted window")
        XCTAssertTrue(results.dropFirst(gapIndex).allSatisfy { !$0 })
        XCTAssertTrue(player.stats.syncWindowExhausted)
        player.stop()
    }

    func testAStreamThatRecoveredBeforeItsEndIsACleanRun() {
        // The same refusal, but the stream continues to the key picture at 60 and ends there.
        let player = self.player(TestDisplaySink(), driver: FakeSessionDriver(),
                                 policy: { index, handler in
                                     if index == 10 { return -8969 }
                                     FakeSessionDriver.deliver(handler)
                                     return noErr
                                 })
        player.start()
        for sample in samples { player.ingest(sample) }
        let beforeStop = player.stats
        player.stop()
        let summary = PlaybackRun.summary(delivered: 90, stats: beforeStop, end: .endOfStream,
                                          inputFailed: false, cancelled: false)
        XCTAssertNil(summary.endedAwaitingIDR)
        XCTAssertTrue(PlaybackRun.failures(summary).isEmpty, "recovery in the middle is counted, not failed")
        XCTAssertEqual(beforeStop.decoder.recoveries, 1)
    }
}
