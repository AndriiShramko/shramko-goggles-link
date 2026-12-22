// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// MAC264-C: decoder recovery tests. Every case names the observable transition it pins:
// a missed callback, a refused sample, a nil callback, a late callback from an older
// generation, hardware skip versus explicit software fallback, and the real stream.
import CoreMedia
import Foundation
import XCTest
import GogglesLinkPlayback
@testable import GogglesLinkPlayer

final class DecoderRecoveryTests: XCTestCase {
    private var stream = Data()
    private var samples: [ReceiveSample] = []

    override func setUpWithError() throws {
        stream = try RealStream.encode()
        samples = try receiveSamples(from: stream).samples
        XCTAssertEqual(samples.count, 90, "the real fixture holds 90 supported pictures")
        XCTAssertTrue(samples[0].isSync)
        XCTAssertTrue(samples[30].isSync, "a key picture at picture 30")
    }

    private func decoder(_ driver: FakeSessionDriver,
                         fallback: Bool = false,
                         timeout: Int = 10) -> H264SampleDecoder {
        H264SampleDecoder(
            configuration: .init(allowSoftwareFallback: fallback,
                                 outputTimeoutMilliseconds: timeout),
            factory: FakeSessionFactory(driver: driver))
    }

    // MARK: callback ownership

    func testCollectorRejectsALateCallbackFromAnOlderGeneration() throws {
        let frame = try XCTUnwrap(TestFrame.make())
        let collector = DecodeOutputCollector()
        collector.beginCall(generation: 0)
        let abandoned = collector.finish(generation: 0)
        XCTAssertFalse(abandoned.completed, "an abandoned call never reports completion")

        collector.beginCall(generation: 1)
        collector.record(frame: frame, generation: 0)   // late: belongs to the old call
        collector.record(frame: frame, generation: 1)
        collector.markCompleted(generation: 1)
        let outcome = collector.finish(generation: 1)
        XCTAssertEqual(outcome.frames.count, 1, "the stale frame is never converted")
        XCTAssertGreaterThanOrEqual(collector.discardedStaleCallbacks, 1)
    }

    func testAFinishForAnOlderGenerationDoesNotCloseTheCurrentCall() throws {
        let frame = try XCTUnwrap(TestFrame.make())
        let collector = DecodeOutputCollector()
        collector.beginCall(generation: 1)
        let older = collector.finish(generation: 0)
        XCTAssertTrue(older.abandoned, "an older generation finishes only as abandoned")
        collector.record(frame: frame, generation: 1)
        collector.markCompleted(generation: 1)
        let outcome = collector.finish(generation: 1)
        XCTAssertTrue(outcome.completed, "the current call stays open for its own finish")
        XCTAssertEqual(outcome.frames.count, 1)
    }

    func testCollectorKeepsNilFailureAndCompletionSeparate() throws {
        let frame = try XCTUnwrap(TestFrame.make())
        let collector = DecodeOutputCollector()

        collector.beginCall(generation: 0)
        collector.markCompleted(generation: 0)
        let empty = collector.finish(generation: 0)
        XCTAssertTrue(empty.completed)
        XCTAssertTrue(empty.frames.isEmpty)
        XCTAssertNil(empty.failure, "a completed, empty callback is not a failure")

        collector.beginCall(generation: 1)
        collector.record(failure: -8961, generation: 1)
        collector.markCompleted(generation: 1)
        let failed = collector.finish(generation: 1)
        XCTAssertEqual(failed.failure, -8961)
        XCTAssertTrue(failed.frames.isEmpty)

        collector.beginCall(generation: 2)
        collector.record(frame: frame, generation: 2)
        collector.markCompleted(generation: 2)
        XCTAssertEqual(collector.finish(generation: 2).frames.count, 1)
    }

    // MARK: recovery transitions

    func testMissedCallbackDegradesAndAwaitsAValidatedIDR() {
        let driver = FakeSessionDriver()
        driver.policy = { _, _ in noErr }   // SIMULATED: the callback never runs
        let decoder = self.decoder(driver)

        XCTAssertEqual(decoder.decode(samples[0]).disposition, .failed)
        let snapshot = decoder.snapshot
        XCTAssertEqual(snapshot.missedCallbacks, 1)
        XCTAssertEqual(snapshot.degradations, 1)
        guard case .awaitingValidatedIDR = snapshot.state else {
            return XCTFail("the decoder must await a validated IDR after a missed callback")
        }
        // A dependent picture never restarts the session: only a validated IDR does.
        XCTAssertEqual(decoder.decode(samples[1]).disposition, .awaitingSync)
        XCTAssertEqual(decoder.snapshot.picturesDroppedAwaitingIDR, 1)

        driver.policy = { _, handler in FakeSessionDriver.deliver(handler); return noErr }
        XCTAssertEqual(decoder.decode(samples[30]).disposition, .decoded)
        XCTAssertEqual(decoder.snapshot.recoveries, 1)
        XCTAssertEqual(decoder.snapshot.state, .active)
    }

    func testDelayedOldCallbackIsNeverAttributedToTheNewSession() {
        let driver = FakeSessionDriver()
        driver.policy = { _, _ in noErr }          // call 0 is abandoned (timeout)
        let decoder = self.decoder(driver)
        XCTAssertEqual(decoder.decode(samples[0]).disposition, .failed)

        // Call 1: the old generation's handler fires inside the new open call, then the
        // current handler answers. Without a generation check the stale frame counts.
        driver.policy = { _, handler in
            if let stale = driver.handler(at: 0) { FakeSessionDriver.deliver(stale) }
            FakeSessionDriver.deliver(handler)
            return noErr
        }
        let result = decoder.decode(samples[30])
        XCTAssertEqual(result.disposition, .decoded)
        XCTAssertEqual(result.frames.count, 1, "only the current generation's frame is converted")
        XCTAssertGreaterThanOrEqual(decoder.snapshot.discardedStaleCallbacks, 1)
    }

    func testRefusedSampleDegradesAndRecoversAtTheNextKeyPicture() {
        let driver = FakeSessionDriver()
        // SIMULATED: bad data / broken reference at the second picture, healthy otherwise.
        driver.policy = { index, handler in
            if index == 1 { return -8969 }
            FakeSessionDriver.deliver(handler)
            return noErr
        }
        let decoder = self.decoder(driver)
        XCTAssertEqual(decoder.decode(samples[0]).disposition, .decoded)
        XCTAssertEqual(decoder.decode(samples[1]).disposition, .failed)
        XCTAssertEqual(decoder.snapshot.refusedSubmits, 1)
        XCTAssertEqual(decoder.snapshot.degradations, 1)
        XCTAssertEqual(decoder.decode(samples[2]).disposition, .awaitingSync)
        XCTAssertEqual(decoder.decode(samples[30]).disposition, .decoded)
        XCTAssertEqual(decoder.snapshot.recoveries, 1)
    }

    func testCallbackFailureIsReportedAndDegrades() {
        let driver = FakeSessionDriver()
        driver.policy = { _, handler in handler(-8960, [], nil, .zero, .invalid); return noErr }
        let decoder = self.decoder(driver)
        XCTAssertEqual(decoder.decode(samples[0]).disposition, .failed)
        XCTAssertEqual(decoder.snapshot.callbackFailures, 1)
        XCTAssertEqual(decoder.snapshot.degradations, 1)
        guard case .awaitingValidatedIDR = decoder.snapshot.state else {
            return XCTFail("a callback failure must not read as an active session")
        }
    }

    func testNilCallbackIsCountedApartFromFailure() {
        let driver = FakeSessionDriver()
        driver.policy = { _, handler in handler(noErr, [], nil, .zero, .invalid); return noErr }
        let decoder = self.decoder(driver)
        XCTAssertEqual(decoder.decode(samples[0]).disposition, .noOutput)
        XCTAssertEqual(decoder.snapshot.nilCallbacks, 1)
        XCTAssertEqual(decoder.snapshot.callbackFailures, 0)
        XCTAssertEqual(decoder.snapshot.degradations, 0, "an empty success is not a session fault")
        XCTAssertEqual(decoder.snapshot.state, .active)
    }

    // MARK: acceleration

    func testHardwareRefusalIsAnExplicitSkipNotASilentFallback() {
        let driver = FakeSessionDriver()
        let factory = FakeSessionFactory(driver: driver, failure: FakeFailure.hardwareRequiredButRefused)
        let decoder = H264SampleDecoder(configuration: .init(allowSoftwareFallback: false),
                                        factory: factory)
        XCTAssertEqual(decoder.decode(samples[0]).disposition, .unavailable)
        guard case .unavailable(let reason) = decoder.snapshot.state else {
            return XCTFail("a refused hardware session without fallback is an explicit skip")
        }
        XCTAssertTrue(reason.contains("unavailable"))
        XCTAssertEqual(driver.submits, 0, "nothing is decoded by an invented software session")
    }

    func testSoftwareFallbackHappensOnlyWhenExplicitlyAllowed() {
        let driver = FakeSessionDriver()
        driver.policy = { _, handler in FakeSessionDriver.deliver(handler); return noErr }
        let factory = FakeSessionFactory(driver: driver, acceleration: .softwareFallback)
        let decoder = H264SampleDecoder(configuration: .init(allowSoftwareFallback: true),
                                        factory: factory)
        XCTAssertEqual(decoder.decode(samples[0]).disposition, .decoded)
        XCTAssertEqual(decoder.snapshot.acceleration, .softwareFallback)
        XCTAssertEqual(decoder.snapshot.state, .active)
    }

    // MARK: stop

    func testStoppedDecoderRefusesFurtherWork() {
        let driver = FakeSessionDriver()
        driver.policy = { _, handler in FakeSessionDriver.deliver(handler); return noErr }
        let decoder = self.decoder(driver)
        XCTAssertEqual(decoder.decode(samples[0]).disposition, .decoded)
        decoder.stop()
        XCTAssertEqual(decoder.decode(samples[1]).disposition, .stopped)
        XCTAssertEqual(decoder.snapshot.state, .stopped)
        XCTAssertGreaterThanOrEqual(driver.invalidations, 1, "stop releases the session")
    }

    // MARK: the real decoder

    func testRealStreamDecodesEveryPicture() {
        let decoder = H264SampleDecoder()
        var frames = 0
        for sample in samples { frames += decoder.decode(sample).frames.count }
        let snapshot = decoder.snapshot
        XCTAssertEqual(frames, 90)
        XCTAssertEqual(snapshot.framesDelivered, 90)
        XCTAssertEqual(snapshot.degradations, 0)
        XCTAssertEqual(snapshot.state, .active)
        XCTAssertNotNil(snapshot.acceleration, "the granted acceleration is queried, never assumed")
        XCTAssertEqual(snapshot.realTimePropertyStatus, noErr)
        decoder.stop()
    }

    func testAStreamJoinedMidGOPWaitsForTheNextKeyPicture() {
        let decoder = H264SampleDecoder()
        var frames = 0
        for sample in samples[5...] { frames += decoder.decode(sample).frames.count }
        XCTAssertEqual(frames, 60, "pictures 30 and 60 are the key pictures after the join")
        XCTAssertEqual(decoder.snapshot.picturesDroppedAwaitingIDR, 25)
        XCTAssertNotNil(decoder.snapshot.acceleration)
        decoder.stop()
    }

    // MARK: shutdown and cancellation (MAC264-C senior integration)

    /// SIMULATED: a session whose callback never runs. The decode is in flight on another
    /// thread; `snapshot` and `stop` must not wait for it, and the decoding thread must wake,
    /// tear its own session down and report `.stopped` long before the callback timeout.
    func testStopAndSnapshotNeverWaitForADecodeInFlight() throws {
        let driver = FakeSessionDriver()
        driver.policy = { _, _ in noErr }
        let decoder = self.decoder(driver, timeout: 5_000)
        let finished = DispatchSemaphore(value: 0)
        let box = ResultBox()
        let sample = SampleBox(samples[0])
        DispatchQueue.global().async {
            box.set(decoder.decode(sample.value).disposition)
            finished.signal()
        }
        let deadline = Date().addingTimeInterval(2)
        while driver.submits == 0, Date() < deadline { usleep(1_000) }
        XCTAssertEqual(driver.submits, 1, "the decode is in flight")

        let begun = Date()
        XCTAssertEqual(decoder.snapshot.submits, 1)
        decoder.stop()
        XCTAssertLessThan(Date().timeIntervalSince(begun), 0.5,
                          "snapshot and stop return without waiting out the 5 s callback timeout")
        XCTAssertEqual(finished.wait(timeout: .now() + 2), .success,
                       "stop wakes the decoding thread")
        XCTAssertEqual(box.value, .stopped)
        XCTAssertEqual(decoder.snapshot.state, .stopped)
        XCTAssertEqual(driver.invalidations, 1, "the session is invalidated once, by the decoding thread")
        XCTAssertEqual(decoder.snapshot.missedCallbacks, 0, "a stop is not a missed callback")
        XCTAssertEqual(decoder.snapshot.degradations, 0)
    }

    func testALateCallbackAfterStopIsDiscardedAndTeardownAdvancesGenerationOnce() throws {
        let driver = FakeSessionDriver()
        driver.policy = { _, _ in noErr }
        let decoder = self.decoder(driver, timeout: 5_000)
        let finished = DispatchSemaphore(value: 0)
        let box = ResultBox()
        let sample = SampleBox(samples[0])
        DispatchQueue.global().async {
            box.set(decoder.decode(sample.value).disposition)
            finished.signal()
        }
        let deadline = Date().addingTimeInterval(2)
        while driver.submits == 0, Date() < deadline { usleep(1_000) }
        XCTAssertEqual(driver.submits, 1, "the decode is in flight")

        decoder.stop()
        XCTAssertEqual(finished.wait(timeout: .now() + 2), .success)
        XCTAssertEqual(box.value, .stopped)
        XCTAssertEqual(decoder.snapshot.generation, 2,
                       "one generation move for the session end owned by the decode thread")
        XCTAssertEqual(driver.invalidations, 1)

        // A late callback from the stopped call arrives after the teardown finished.
        let handler = try XCTUnwrap(driver.handler(at: 0))
        FakeSessionDriver.deliver(handler)
        let snapshot = decoder.snapshot
        XCTAssertEqual(snapshot.framesDelivered, 0, "a stopped call delivers no picture")
        XCTAssertGreaterThanOrEqual(snapshot.discardedStaleCallbacks, 1,
                                    "the late callback is reported as discarded")
        XCTAssertEqual(snapshot.state, .stopped)
        XCTAssertEqual(driver.invalidations, 1, "the session is still invalidated only once")
    }

    func testTheQueriedHardwareStateIsReportedBesideTheRequestedPath() {
        let driver = FakeSessionDriver()
        driver.usesHardwareAcceleratedDecoder = false   // SIMULATED: the session says software
        driver.accelerationPropertyStatus = -12345
        driver.policy = { _, handler in FakeSessionDriver.deliver(handler); return noErr }
        let decoder = self.decoder(driver)
        XCTAssertEqual(decoder.decode(samples[0]).disposition, .decoded)
        let snapshot = decoder.snapshot
        XCTAssertEqual(snapshot.acceleration, .hardware, "the path that produced the session")
        XCTAssertEqual(snapshot.hardwareDecoderReported, false, "what the session itself reported")
        XCTAssertEqual(snapshot.accelerationPropertyStatus, -12345, "the property status is kept")
    }
}

/// A disposition handed back from a background thread.
private final class ResultBox: @unchecked Sendable {
    private let lock = NSLock()
    private var stored: H264SampleDecoder.Disposition?
    func set(_ value: H264SampleDecoder.Disposition) { lock.lock(); stored = value; lock.unlock() }
    var value: H264SampleDecoder.Disposition? { lock.lock(); defer { lock.unlock() }; return stored }
}

/// A sample handed to one background thread that is the only user of it while it runs.
private final class SampleBox: @unchecked Sendable {
    let value: ReceiveSample
    init(_ value: ReceiveSample) { self.value = value }
}
