// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Outcome-accounting checks for the receive library: every picture lands in exactly one
// bucket, byte events and picture counts stay separate classes, refused bytes are
// counted apart from fed bytes, and every retention cap holds under a
// pathological stream. No event history exists to overflow — only counters.
import Foundation
import XCTest
@testable import GogglesLinkPlayback

final class OutcomeTests: XCTestCase {
    private typealias Streams = TestStreams

    private func rate30() -> VideoRate {
        try! VideoRate.parse("30").get()
    }

    // Every bucket receives its own pictures and the sum is exact. AUDs isolate
    // the three rejected pictures so each lands in its own bucket.
    func testEveryPictureLandsInExactlyOneBucket() throws {
        let session = ReceiveSession(rate: rate30())
        var stream = Data()
        stream += Streams.pSlice(frameNum: 0)          // pre-sync (no sets yet)
        stream += Streams.pSlice(frameNum: 1)          // pre-sync
        stream += Streams.sps()
        stream += Streams.pps()
        stream += Streams.pSlice(frameNum: 2)          // validated lead-in
        stream += Streams.idrSlice()                   // origin, emitted
        stream += Streams.aud
        stream += Streams.pSlice(frameNum: 1, sliceType: 1)   // B: rejected
        stream += Streams.aud
        stream += Streams.nal(1, refIDC: 2, [0x00, 0x00, 0x00])  // malformed: uncertain
        stream += Streams.aud
        stream += Streams.pSlice(frameNum: 3, firstMB: 7)        // orphan: inconsistent
        var samples: [ReceiveSample] = []
        samples += try session.feed(stream)
        samples += try session.finish()
        let outcomes = session.outcomes
        XCTAssertEqual(outcomes.picturesSeen, 7)
        XCTAssertEqual(outcomes.samplesEmitted, 1)
        XCTAssertEqual(outcomes.leadInPicturesExcluded, 1)
        XCTAssertEqual(outcomes.preSyncPicturesExcluded, 2)
        XCTAssertEqual(outcomes.unsupportedBOrNonIPPictures, 1)
        XCTAssertEqual(outcomes.unsupportedUncertainPictures, 1)
        XCTAssertEqual(outcomes.unsupportedInconsistentPictures, 1)
        XCTAssertEqual(outcomes.cutoffPicturesExcluded, 0)
        XCTAssertEqual(outcomes.buildFailures, 0)
        XCTAssertEqual(outcomes.unsupportedPicturesTotal, 3)
        assertAccounting(outcomes)
    }

    // Garbage is a byte event; without pictures the picture counters stay zero.
    func testByteEventsNeverBecomePictureEvents() throws {
        let session = ReceiveSession(rate: rate30())
        let noise = Data([0xCA, 0xFE, 0xBA, 0xBE, 0x01])
        _ = try session.feed(noise)
        _ = try session.finish()
        XCTAssertEqual(session.outcomes.parser.garbageBytes, 5)
        XCTAssertEqual(session.outcomes.picturesSeen, 0)
        XCTAssertEqual(session.outcomes.picturesAccountedFor, 0)
        XCTAssertEqual(session.outcomes.samplesEmitted, 0)
    }

    // Refused bytes after the end are counted apart from fed bytes and never
    // reach the parser.
    func testRefusedBytesAreCountedApartFromFedBytes() throws {
        let session = ReceiveSession(rate: rate30(),
                                     limit: try ExactDuration.parse("0.2").get())
        let stream = Streams.standardStream(pictures: 42)
        _ = try session.feed(stream)
        XCTAssertEqual(session.outcomes.end, .durationLimitReached)
        let fedAfterEnd = session.outcomes.parser.bytesFed
        let extra = Data(repeating: 0x5A, count: 999)
        XCTAssertTrue(try session.feed(extra).isEmpty)
        XCTAssertEqual(session.outcomes.refusedFeedBytes, 999)
        XCTAssertEqual(session.outcomes.parser.bytesFed, fedAfterEnd,
                       "refused bytes never reach the parser")
        assertAccounting(session.outcomes)
    }

    // The discarded-bytes total is exactly the sum of its three byte classes:
    // lead-in shed, abandoned access units, and the retained tail at an end
    // without flush. No double counting.
    func testDiscardedBytesAreTheExactSumOfByteClasses() throws {
        let limits = ParserLimits(maxPendingBytes: 8 << 20, maxLeadInBytes: 64,
                                  maxOpenAUBytes: 4 << 20, maxOpenAUSlices: 64,
                                  maxParameterSetBytes: 1 << 16)
        let session = ReceiveSession(rate: rate30(), limits: limits)
        // Metadata flood sheds lead-in bytes; then pictures arrive; then an abort
        // discards the retained tail exactly once.
        for _ in 0..<500 {
            _ = try session.feed(Streams.sei)
        }
        var stream = Streams.sps() + Streams.pps() + Streams.idrSlice()
        stream += Streams.pSlice(frameNum: 1)
        stream += Streams.pSlice(frameNum: 2)
        _ = try session.feed(stream)
        session.abort(reason: "read error")
        let outcomes = session.outcomes
        let expected = outcomes.parser.leadInShedBytes
            + outcomes.parser.abandonedAUDiscardedBytes
            + outcomes.retainedDiscardedBytes
        XCTAssertEqual(outcomes.discardedBytes, expected)
        XCTAssertGreaterThan(outcomes.parser.leadInShedBytes, 0,
                             "the metadata flood actually shed lead-in bytes")
        XCTAssertGreaterThan(outcomes.retainedDiscardedBytes, 0,
                             "the pending picture was discarded as bytes")
        // finish after abort must not double count.
        _ = try? session.finish()
        XCTAssertEqual(session.outcomes.discardedBytes, expected,
                       "no double counting across abort and finish")
        assertAccounting(outcomes)
    }

    // Under a pathological stream every retention cap holds, proven by the
    // high-water counters (bounded retained memory).
    func testAllRetentionCapsHoldUnderAPathologicalStream() throws {
        let limits = ParserLimits(maxPendingBytes: 4096, maxLeadInBytes: 256,
                                  maxOpenAUBytes: 512, maxOpenAUSlices: 4,
                                  maxParameterSetBytes: 64)
        let session = ReceiveSession(rate: rate30(), limits: limits)
        var stream = Data(repeating: 0x55, count: 9000)      // garbage flood
        stream += Streams.sps()
        stream += Streams.pps()
        for index in 0..<50 {                                // metadata flood
            stream += Streams.nal(6, refIDC: 0, [UInt8](repeating: 0x88, count: 48))
            _ = index
        }
        stream += Streams.idrSlice()
        for sliceIndex in 1..<20 {                           // open-AU flood
            stream += Streams.pSlice(frameNum: 1, firstMB: sliceIndex)
        }
        for id in 0..<8 {                                    // parameter-set flood
            stream += Streams.sps(spsID: id)
            stream += Streams.pps(ppsID: id, spsID: id)
        }
        for index in 0..<20 {                                // pictures to select
            stream += Streams.pSlice(frameNum: index % 16)
        }
        _ = try session.feed(stream)
        _ = try session.finish()
        let stats = session.outcomes.parser
        XCTAssertLessThanOrEqual(stats.pendingHighWaterBytes, limits.maxPendingBytes)
        // The lead-in cap is hard — no slack for a single oversized unit.
        XCTAssertLessThanOrEqual(stats.leadInHighWaterBytes, limits.maxLeadInBytes)
        XCTAssertLessThanOrEqual(stats.openAUHighWaterBytes, limits.maxOpenAUBytes)
        XCTAssertLessThanOrEqual(stats.openAUSliceHighWater, limits.maxOpenAUSlices)
        XCTAssertGreaterThan(stats.parameterSetStoreRefusals, 0,
                             "the parameter-set flood hit the byte budget")
        XCTAssertLessThanOrEqual(stats.parameterSetStoredBytes,
                                 limits.maxParameterSetBytes)
        assertAccounting(session.outcomes)
    }

    // The picture-class and byte-class counters never overlap: unknown unit
    // categories are units, abandoned groups are groups, and neither adds to a
    // picture or byte total.
    func testUnitGroupAndByteClassesDoNotOverlap() throws {
        let session = ReceiveSession(rate: rate30(),
                                     limits: ParserLimits(maxOpenAUSlices: 2))
        var stream = Streams.sps() + Streams.pps() + Streams.idrSlice()
        for sliceIndex in 1..<6 {
            stream += Streams.pSlice(frameNum: 1, firstMB: sliceIndex)
        }
        stream += Streams.nal(12, refIDC: 0, [0x77])   // an unknown category
        _ = try session.feed(stream)
        _ = try session.finish()
        let outcomes = session.outcomes
        XCTAssertGreaterThan(outcomes.parser.abandonedGroups, 0)
        XCTAssertEqual(outcomes.parser.unknownUnitCount, 1)
        XCTAssertGreaterThan(outcomes.picturesSeen, 0)
        // The unknown unit contributed to no picture and no garbage byte count.
        XCTAssertEqual(outcomes.unsupportedPicturesTotal
                        + outcomes.samplesEmitted
                        + outcomes.leadInPicturesExcluded
                        + outcomes.preSyncPicturesExcluded
                        + outcomes.cutoffPicturesExcluded
                        + outcomes.buildFailures,
                       outcomes.picturesSeen)
        assertAccounting(outcomes)
    }
}
