// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The confirmed incomplete-file policy (D4, owner-confirmed 14 December 2026) as
// executable controls for MAC264-D: a clean selected interval publishes the
// requested name; a validated, nonempty, contiguous prefix after a detected loss
// or irrecoverable event is kept at an exclusive sibling
// `stem.incomplete-ID.ext` and never under the requested name — even with an
// authorised overwrite; anything else fails with nothing left behind. No inferred
// salvage, no gap filling, no multi-part recovery (MAC264-D2 is not released).
import AVFoundation
import CoreMedia
import Foundation
import XCTest
import GogglesLinkPlayback
@testable import GogglesLinkRecorder

final class IncompletePolicyTests: XCTestCase {

    // MARK: helpers

    private func rate(_ text: String) -> VideoRate {
        guard case .success(let value) = VideoRate.parse(text) else {
            preconditionFailure("test rate \(text) does not parse")
        }
        return value
    }

    /// A session whose parser pending bound is small enough that a run of
    /// non-stream bytes overflows it deterministically (a detected loss), while a
    /// normal valid feed never comes close to it.
    private func smallPendingLimits() -> ParserLimits {
        ParserLimits(maxPendingBytes: 16 << 10, maxLeadInBytes: 1 << 20,
                     maxOpenAUBytes: 4 << 20, maxOpenAUSlices: 64,
                     maxParameterSetBytes: 1 << 16)
    }

    private func lossRecorder(
        to destination: URL, overwrite: Bool = false
    ) -> StreamRecorder {
        var options = StreamRecorder.Options()
        options.allowOverwrite = overwrite
        options.parserLimits = smallPendingLimits()
        let recorder = StreamRecorder(url: destination, rate: rate("30"), options: options)
        return recorder
    }

    private func oversizedNAL(_ count: Int) -> Data {
        // A genuine oversized unit exercises the cap on the corrected receiver.
        // Stray bytes without a start code are drained and do not overflow.
        Data([0, 0, 1, 0x06]) + Data(repeating: 0x55, count: count)
    }

    private func feedChunked(_ recorder: StreamRecorder, _ data: Data,
                             chunk: Int = 8192) throws {
        var index = data.startIndex
        while index < data.endIndex {
            let end = data.index(index, offsetBy: chunk, limitedBy: data.endIndex)
                ?? data.endIndex
            try recorder.feed(data[index..<end])
            index = end
        }
    }

    private func expectedPTS(_ data: Data, count: Int) -> [CMTime] {
        (((try? RecorderStreams.samples(data, rate: "30")) ?? [])
            .map { CMSampleBufferGetPresentationTimeStamp($0.sample) })[0..<count].map { $0 }
    }

    private func expectedSync(_ data: Data, count: Int) -> [Bool] {
        (((try? RecorderStreams.samples(data, rate: "30")) ?? []).map { $0.isSync })[0..<count]
            .map { $0 }
    }

    private func expectedBytes(_ data: Data, count: Int) -> Int {
        (((try? RecorderStreams.samples(data, rate: "30")) ?? [])
            .map { RecorderStreams.bytes($0)?.count ?? 0 })[0..<count].reduce(0, +)
    }

    // MARK: clean interval

    func testDurationLimitEndsACleanIntervalAndPublishesTheRequestedName() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("limit-clean") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            let reference = try RecorderStreams.samples(data, rate: "30", limit: "0.2")
            let recorder = StreamRecorder(
                url: destination, rate: rate("30"),
                limit: try ExactDuration.parse("0.2").get())
            try recorder.start()
            try feedChunked(recorder, data)
            let outcome = try recorder.finish(timeout: 60)
            guard case .published(let url) = outcome else {
                XCTFail("a duration-limited interval is clean, got \(outcome)"); return
            }
            XCTAssertEqual(url.path, destination.path)
            XCTAssertGreaterThan(reference.count, 0)
            XCTAssertEqual(recorder.stats.picturesWritten, reference.count)
            XCTAssertFalse(recorder.lossLatched)
            XCTAssertEqual(scratchEntries(dir), ["out.mp4"],
                           "no incomplete sibling exists for a clean interval")
        }
    }

    // MARK: detected loss — validated prefix at the exclusive incomplete sibling

    func testDetectedLossKeepsValidatedPrefixAtExclusiveIncompleteSibling() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("loss-prefix") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = lossRecorder(to: destination)
            try recorder.start()
            try feedChunked(recorder, data)                       // valid pictures flow
            try recorder.feed(oversizedNAL(100_000))           // pending overflow: loss
            let outcome = try recorder.finish(timeout: 60)
            guard case .publishedIncomplete(let kept, let reason) = outcome else {
                XCTFail("expected .publishedIncomplete, got \(outcome)"); return
            }
            XCTAssertTrue(recorder.lossLatched)
            XCTAssertFalse(reason.isEmpty, "the loss reason is reported")
            let stats = recorder.stats
            XCTAssertGreaterThan(stats.picturesWritten, 0, "a nonempty prefix")
            XCTAssertFalse(FileManager.default.fileExists(atPath: destination.path),
                           "never under the requested name")
            XCTAssertTrue(kept.lastPathComponent.hasPrefix("out.incomplete-"),
                          "exclusive sibling name: \(kept.lastPathComponent)")
            XCTAssertEqual(kept.deletingLastPathComponent().path, dir.path,
                           "the sibling lives next to the destination")
            XCTAssertEqual(scratchEntries(dir), [kept.lastPathComponent])
            // The prefix is validated: structural verification passes on it and
            // its media count equals the writer's acceptance count.
            let report = StructuralVerifier.verify(
                file: kept, expectedPTS: expectedPTS(data, count: stats.picturesWritten),
                expectedSync: expectedSync(data, count: stats.picturesWritten),
                expectedBytes: expectedBytes(data, count: stats.picturesWritten),
                frameDuration: rate("30").frameDuration)
            XCTAssertTrue(report.passed, "the kept prefix must verify: \(report.failureSummary)")
            XCTAssertEqual(report.mediaSamples, stats.picturesWritten)
            XCTAssertGreaterThan(report.mediaSamples, 0)
            XCTAssertEqual(stats.samplesCancelled, 0)
            XCTAssertEqual(recorder.pendingPictures, 0)
        }
    }

    func testIncompletePublicationNeverReplacesAnExistingDestinationEvenWithAuthorisedOverwrite() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("loss-overwrite") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            scratchWrite(destination, "user's file")
            let recorder = lossRecorder(to: destination, overwrite: true)
            try recorder.start()
            try feedChunked(recorder, data)
            try recorder.feed(oversizedNAL(100_000))
            let outcome = try recorder.finish(timeout: 60)
            guard case .publishedIncomplete(let kept, _) = outcome else {
                XCTFail("expected .publishedIncomplete, got \(outcome)"); return
            }
            XCTAssertEqual(scratchText(destination), "user's file",
                           "even an authorised overwrite never replaces the destination on a loss")
            XCTAssertNotEqual(kept.path, destination.path)
            XCTAssertEqual(scratchEntries(dir), ["out.mp4", kept.lastPathComponent].sorted())
            XCTAssertGreaterThan(recorder.stats.picturesWritten, 0)
        }
    }

    func testMidRunLossSuppressesPostResyncSuccessorsAndKeepsOnlyThePrefix() throws {
        // A stream with recurring IDRs: after the loss the session may re-sync
        // and offer dependent successors again — the recorder must refuse them
        // all (single-clip passthrough: no gap filling, no second part).
        let data = try fixture("i_periodic_idr.h264")
        try withScratch("loss-resync") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = lossRecorder(to: destination)
            try recorder.start()
            try feedChunked(recorder, data.prefix(data.count / 2))
            try recorder.feed(oversizedNAL(100_000))           // the detected loss
            try feedChunked(recorder, data.dropFirst(data.count / 2))  // re-sync offered, refused
            let outcome = try recorder.finish(timeout: 60)
            guard case .publishedIncomplete(let kept, _) = outcome else {
                XCTFail("expected .publishedIncomplete, got \(outcome)"); return
            }
            let stats = recorder.stats
            XCTAssertTrue(recorder.lossLatched)
            XCTAssertGreaterThan(stats.samplesSuppressedAfterLoss, 0,
                                 "post-loss successors are prohibited, not written")
            XCTAssertEqual(stats.samplesDroppedForOverflow, 0,
                           "the loss came from the parser side, not the recorder's bound")
            XCTAssertFalse(FileManager.default.fileExists(atPath: destination.path))
            let report = StructuralVerifier.verify(
                file: kept, expectedPTS: expectedPTS(data, count: stats.picturesWritten),
                expectedSync: expectedSync(data, count: stats.picturesWritten),
                expectedBytes: expectedBytes(data, count: stats.picturesWritten),
                frameDuration: rate("30").frameDuration)
            XCTAssertTrue(report.passed, report.failureSummary)
            XCTAssertEqual(report.mediaSamples, stats.picturesWritten,
                           "the file holds exactly the contiguous prefix, no gaps")
        }
    }

    func testOversizedNALAndResyncInOneBatchKeepOnlyTheLastKnownPrefix() throws {
        let data = try fixture("i_periodic_idr.h264")
        try withScratch("ambiguous-batch") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = lossRecorder(to: destination)
            try recorder.start()
            try recorder.feed(data)
            let prefixCount = recorder.stats.samplesOffered
            XCTAssertGreaterThan(prefixCount, 0)

            // An abandoned NAL may not get a picture ID. ReceiveSession can
            // find a later IDR before it returns the same batch.
            try recorder.feed(oversizedNAL(100_000) + data)
            XCTAssertGreaterThan(recorder.stats.samplesOffered, prefixCount)
            guard case .publishedIncomplete = try recorder.finish() else {
                return XCTFail("the ambiguous batch must end the selected clip")
            }
            XCTAssertEqual(recorder.stats.picturesWritten, prefixCount)
            XCTAssertGreaterThan(recorder.stats.samplesSuppressedAfterLoss, 0)
        }
    }

    func testLossAtEndOfFileWithUnresolvedSyncKeepsThePrefix() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("loss-eof") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = lossRecorder(to: destination)
            try recorder.start()
            try feedChunked(recorder, data.prefix(data.count / 2))
            try recorder.feed(oversizedNAL(100_000))           // loss with no re-sync after it
            let outcome = try recorder.finish(timeout: 60)
            guard case .publishedIncomplete(let kept, let reason) = outcome else {
                XCTFail("expected .publishedIncomplete, got \(outcome)"); return
            }
            XCTAssertTrue(recorder.lossLatched)
            XCTAssertFalse(reason.isEmpty)
            XCTAssertGreaterThan(recorder.stats.picturesWritten, 0)
            XCTAssertFalse(FileManager.default.fileExists(atPath: destination.path))
            XCTAssertEqual(scratchEntries(dir), [kept.lastPathComponent])
        }
    }

    func testRejectedLastPictureCannotPublishAsClean() throws {
        let input = try fixture("a_idr_start.h264")
        let last = try XCTUnwrap(RecorderStreams.pSliceOffsets(input).last)
        var damaged = input.prefix(upTo: last)
        // An AUD followed by a slice with an invalid header. No later returned
        // sample is available to expose its picture ID as a gap.
        damaged.append(contentsOf: [0, 0, 0, 1, 9, 0x10, 0, 0, 1, 0x41, 0x01])
        try withScratch("rejected-tail") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = StreamRecorder(url: destination, rate: rate("30"))
            try recorder.start()
            try recorder.feed(damaged)
            guard case .publishedIncomplete(let retained, _) = try recorder.finish() else {
                return XCTFail("a rejected last picture must end the selected clip")
            }
            XCTAssertGreaterThan(recorder.receiveOutcomes.unsupportedPicturesTotal, 0)
            XCTAssertEqual(scratchEntries(dir), [retained.lastPathComponent])
        }
    }

    // MARK: irrecoverable events

    func testLateReadFailureKeepsTheValidatedPrefixAtTheIncompleteSibling() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("read-error") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = StreamRecorder(url: destination, rate: rate("30"))
            try recorder.start()
            try feedChunked(recorder, data.prefix(data.count / 2))
            // The read loop's failure path: no flush, bytes discarded, the
            // selection ends truncated — never a normal publication.
            recorder.abortInput(reason: "input read failed: simulated late read error")
            let outcome = try recorder.finish(timeout: 60)
            guard case .publishedIncomplete(let kept, let reason) = outcome else {
                XCTFail("expected .publishedIncomplete, got \(outcome)"); return
            }
            XCTAssertTrue(reason.contains("read failed"), "reason: \(reason)")
            XCTAssertGreaterThan(recorder.stats.picturesWritten, 0)
            XCTAssertFalse(FileManager.default.fileExists(atPath: destination.path),
                           "a read error never reaches the normal publication")
            XCTAssertEqual(scratchEntries(dir), [kept.lastPathComponent])
            let report = StructuralVerifier.verify(
                file: kept,
                expectedPTS: expectedPTS(data, count: recorder.stats.picturesWritten),
                expectedSync: expectedSync(data, count: recorder.stats.picturesWritten),
                expectedBytes: expectedBytes(data, count: recorder.stats.picturesWritten),
                frameDuration: rate("30").frameDuration)
            XCTAssertTrue(report.passed, report.failureSummary)
        }
    }

    func testGarbageOnlyStreamFailsWithNothingLeftBehind() throws {
        try withScratch("garbage-only") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = lossRecorder(to: destination)
            try recorder.start()
            try recorder.feed(oversizedNAL(100_000))
            XCTAssertThrowsError(try recorder.finish(timeout: 30)) { error in
                XCTAssertEqual(error as? RecorderError, RecorderError.noPicturesRecorded)
            }
            XCTAssertEqual(recorder.stats.picturesWritten, 0)
            XCTAssertEqual(scratchEntries(dir), [],
                           "no validated prefix exists: nothing is kept, nothing is published")
        }
    }
}
