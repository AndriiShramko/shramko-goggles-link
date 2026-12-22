// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// MAC264-A-R2 regression checks for the three accepted corrections:
// R2-F1 the sample clock and the duration cutoff after known in-range picture
// exclusions (elapsed source time is preserved, the origin stays the first
// eligible IDR, and no unobserved picture is ever invented), R2-F2 the hard
// lead-in memory limit including a single oversized unit, and R2-F3 the
// parser-to-session known-loss contract that withholds dependent output.
// Hand-built byte streams only; every rate and limit used here is declared by
// this file, never assumed from a device.
import CoreMedia
import Foundation
import XCTest
@testable import GogglesLinkPlayback

final class ReceiveCorrectionsTests: XCTestCase {
    private typealias Streams = TestStreams

    private func rate(_ text: String) -> VideoRate {
        // Test input: the rate is explicit; "30" parses or the test fails here.
        try! VideoRate.parse(text).get()
    }

    private func pts(_ sample: ReceiveSample) -> CMTime {
        CMSampleBufferGetPresentationTimeStamp(sample.sample)
    }

    /// The reference stream of R2-F1: an observed discontinuity withholds the
    /// jumping picture and its dependent successor until the next eligible IDR.
    /// Pictures 0, 1, 2 are emitted, pictures 3 and 4 are excluded, pictures 5
    /// (IDR) and 6 resume output.
    private func discontinuityStream() -> Data {
        var stream = Data()
        stream += Streams.sps()
        stream += Streams.pps()
        stream += Streams.idrSlice()             // picture 0, slot 0
        stream += Streams.pSlice(frameNum: 1)    // picture 1, slot 1
        stream += Streams.pSlice(frameNum: 2)    // picture 2, slot 2
        stream += Streams.pSlice(frameNum: 5)    // picture 3, jump: excluded
        stream += Streams.pSlice(frameNum: 6)    // picture 4, dependent: excluded
        stream += Streams.idrSlice()             // picture 5, re-sync
        stream += Streams.pSlice(frameNum: 1)    // picture 6
        return stream
    }

    // MARK: R2-F1 — sample clock and duration cutoff

    // A known in-range picture exclusion must not compress the timeline: the two
    // observed pictures between the discontinuity and the re-sync IDR keep their
    // slots, so the resumed output carries the elapsed source time.
    func testKnownExclusionsPreserveElapsedSourceTimeOnResumedOutput() throws {
        let session = ReceiveSession(rate: rate("30"))
        var samples: [ReceiveSample] = []
        samples += try session.feed(discontinuityStream())
        samples += try session.finish()
        XCTAssertEqual(samples.map { $0.pictureID }, [0, 1, 2, 5, 6],
                       "ids are never renumbered across the known loss")
        XCTAssertEqual(samples.map { pts($0).value }, [0, 1, 2, 5, 6],
                       "PTS i*q/p at the source slot: elapsed time is preserved")
        for sample in samples {
            XCTAssertEqual(pts(sample).timescale, 30)
            XCTAssertEqual(CMSampleBufferGetDuration(sample.sample).value, 1)
        }
        XCTAssertEqual(session.outcomes.preSyncPicturesExcluded, 2)
        XCTAssertEqual(session.outcomes.frameNumDiscontinuitiesObserved, 1)
        assertAccounting(session.outcomes)
    }

    // The same correction at an exact rational rate: the resumed picture sits at
    // slot 5, so its timestamp is exactly 5*1001/30000 s — integer arithmetic,
    // never a rounded or renumbered value.
    func testRationalRateKeepsExactSlotsAcrossAKnownExclusion() throws {
        let session = ReceiveSession(rate: rate("30000/1001"))
        var samples: [ReceiveSample] = []
        samples += try session.feed(discontinuityStream())
        samples += try session.finish()
        XCTAssertEqual(samples.map { $0.pictureID }, [0, 1, 2, 5, 6])
        XCTAssertEqual(samples.map { pts($0).value }, [0, 1001, 2002, 5005, 6006],
                       "slot i carries exactly i*q with q = 1001, p = 30000")
        for sample in samples {
            XCTAssertEqual(pts(sample).timescale, 30_000)
        }
        assertAccounting(session.outcomes)
    }

    // The exact duration limit counts source slots, not emitted samples: the
    // excluded picture still consumes its slot, so the cut lands one picture
    // earlier than an emitted-count clock would cut it — during feed.
    func testDurationLimitCountsSourceSlotsAcrossAKnownExclusionDuringFeed() throws {
        let session = ReceiveSession(rate: rate("30"),
                                     limit: try ExactDuration.parse("0.2").get())
        var stream = Data()
        stream += Streams.sps() + Streams.pps()
        stream += Streams.aud + Streams.idrSlice()               // slot 0, id 0
        stream += Streams.aud + Streams.pSlice(frameNum: 1)      // slot 1, id 1
        // An observed picture the library rejects as inconsistent: in-range and
        // excluded, yet it still occupies one whole source slot.
        stream += Streams.aud + Streams.pSlice(frameNum: 2, firstMB: 7)  // slot 2
        stream += Streams.aud + Streams.pSlice(frameNum: 2)      // slot 3, id 3
        stream += Streams.aud + Streams.pSlice(frameNum: 3)      // slot 4, id 4
        stream += Streams.aud + Streams.pSlice(frameNum: 4)      // slot 5, id 5
        stream += Streams.aud + Streams.pSlice(frameNum: 5)      // slot 6, id 6
        // After the cut this picture is never a picture: without a flush its
        // bytes are discarded, never counted as a missing picture.
        stream += Streams.aud + Streams.pSlice(frameNum: 6)
        stream += Streams.aud        // would close the last picture during feed
        var samples: [ReceiveSample] = []
        samples += try session.feed(stream)
        samples += try session.finish()
        XCTAssertEqual(samples.map { $0.pictureID }, [0, 1, 3, 4, 5],
                       "0.2 s at 30 is six whole slots; slot 6 is past the limit")
        XCTAssertEqual(samples.map { pts($0).value }, [0, 1, 3, 4, 5])
        XCTAssertEqual(session.outcomes.picturesSeen, 7,
                       "the cut ends the feed; the last picture stays in the parser")
        XCTAssertEqual(session.outcomes.unsupportedInconsistentPictures, 1)
        XCTAssertEqual(session.outcomes.cutoffPicturesExcluded, 1,
                       "slot 6 hit the limit during feed")
        XCTAssertEqual(session.outcomes.end, .durationLimitReached)
        XCTAssertGreaterThan(session.outcomes.discardedBytes, 0,
                             "no flush after a cut: the tail is bytes, never pictures")
        assertAccounting(session.outcomes)
    }

    // The same whole-slot rule applies to the picture that is still pending at
    // finish(): with one known exclusion the flushed picture sits at slot 6,
    // which is past 0.2 s, so the selection ends at the limit instead of
    // claiming a complete end of stream.
    func testDurationLimitAtEOFWithAKnownExclusionEndsAtTheLimit() throws {
        let session = ReceiveSession(rate: rate("30"),
                                     limit: try ExactDuration.parse("0.2").get())
        var stream = Data()
        stream += Streams.sps() + Streams.pps()
        stream += Streams.aud + Streams.idrSlice()               // slot 0, id 0
        stream += Streams.aud + Streams.pSlice(frameNum: 1)      // slot 1, id 1
        stream += Streams.aud + Streams.pSlice(frameNum: 2, firstMB: 7)  // slot 2
        stream += Streams.aud + Streams.pSlice(frameNum: 2)      // slot 3, id 3
        stream += Streams.aud + Streams.pSlice(frameNum: 3)      // slot 4, id 4
        stream += Streams.aud + Streams.pSlice(frameNum: 4)      // slot 5, id 5
        stream += Streams.aud + Streams.pSlice(frameNum: 5)      // slot 6, pending
        var samples: [ReceiveSample] = []
        samples += try session.feed(stream)
        samples += try session.finish()
        XCTAssertEqual(samples.map { $0.pictureID }, [0, 1, 3, 4, 5],
                       "the pending slot-6 picture does not fit the limit")
        XCTAssertEqual(samples.map { pts($0).value }, [0, 1, 3, 4, 5])
        XCTAssertEqual(session.outcomes.picturesSeen, 7)
        XCTAssertEqual(session.outcomes.cutoffPicturesExcluded, 1)
        XCTAssertEqual(session.outcomes.end, .durationLimitReached,
                       "a cut selection is never reported as complete")
        XCTAssertFalse(session.outcomes.end.isComplete)
        assertAccounting(session.outcomes)
    }

    // MARK: R2-F2 — hard lead-in capacity

    // The lead-in never exceeds `maxLeadInBytes`: a single unit larger than the
    // cap is dropped and counted (R1 retained it), the units that fit are kept
    // exactly as before, and every retained byte stays inside the cap.
    func testHardLeadInLimitHoldsForASingleOversizedUnit() {
        let cap = 64
        let parser = AnnexBParser(maxLeadInBytes: cap)
        let oversized = Streams.nal(6, refIDC: 0, [UInt8](repeating: 0x88, count: 200))
        _ = parser.feed(oversized)
        // The AUD closes the oversized unit into the lead-in. At this moment the
        // lead-in holds that single unit alone — exactly the case R1 documented
        // as an exception and retained beyond the cap.
        _ = parser.feed(Streams.aud)
        XCTAssertEqual(parser.stats.leadInOverflowDroppedUnits, 1,
                       "the single oversized unit is dropped, not retained")
        XCTAssertEqual(parser.stats.leadInShedBytes, oversized.count - 4,
                       "its bytes are counted as shed lead-in, once")
        XCTAssertLessThanOrEqual(parser.stats.leadInHighWaterBytes, cap,
                                 "the high-water mark never crosses the cap")
        XCTAssertLessThanOrEqual(parser.retainedBytes, cap,
                                 "retained lead-in memory stays within the cap")
        // Normal within-cap behaviour is unchanged: the parameter sets that fit
        // are retained and the picture they describe still binds and emits.
        _ = parser.feed(Streams.sps() + Streams.pps())
        _ = parser.feed(Streams.idrSlice())
        let units = parser.flush()
        XCTAssertEqual(units.count, 1)
        XCTAssertTrue(units[0].isIDR)
        XCTAssertEqual(parser.stats.picturesEmitted, 1)
        XCTAssertLessThanOrEqual(parser.stats.leadInHighWaterBytes, cap)
        XCTAssertLessThanOrEqual(parser.retainedBytes, cap)
    }

    // MARK: R2-F3 — parser loss and session synchronisation

    // A loss the parser knows about — an abandoned access-unit group — must
    // withhold dependent output until the next eligible IDR, even when the
    // frame_num check cannot see it (these pictures are non-reference, so the
    // check is suppressed and reported as uncertainty instead).
    func testKnownAbandonedGroupWithholdsDependentOutputUntilIDR() throws {
        let session = ReceiveSession(rate: rate("30"),
                                     limits: ParserLimits(maxOpenAUSlices: 2))
        var stream = Data()
        stream += Streams.sps() + Streams.pps()
        stream += Streams.idrSlice()                               // id 0, emitted
        stream += Streams.pSlice(frameNum: 1, refIDC: 0)           // id 1, emitted
        // A three-slice picture: the third slice exceeds the slice bound, the
        // parser abandons the group — a loss it knows about — and the remaining
        // slice starts a fresh group.
        stream += Streams.pSlice(frameNum: 2, firstMB: 0, refIDC: 0)
        stream += Streams.pSlice(frameNum: 2, firstMB: 1, refIDC: 0)
        stream += Streams.pSlice(frameNum: 2, firstMB: 2, refIDC: 0)
        stream += Streams.pSlice(frameNum: 3, refIDC: 0)           // after the loss
        stream += Streams.pSlice(frameNum: 4, refIDC: 0)           // after the loss
        stream += Streams.idrSlice()                               // re-sync
        stream += Streams.pSlice(frameNum: 1, refIDC: 0)           // after re-sync
        var samples: [ReceiveSample] = []
        samples += try session.feed(stream)
        samples += try session.finish()
        let outcomes = session.outcomes
        XCTAssertEqual(outcomes.parser.abandonedGroups, 1,
                       "the known loss actually happened")
        XCTAssertEqual(samples.map { $0.pictureID }, [0, 1, 5, 6],
                       "no dependent picture flows across the known loss")
        XCTAssertEqual(outcomes.preSyncPicturesExcluded, 2,
                       "the pictures after the loss wait for sync")
        XCTAssertEqual(outcomes.frameNumDiscontinuitiesObserved, 0,
                       "the withholding came from the known loss, not inference")
        XCTAssertEqual(outcomes.samplesEmitted, 4)
        XCTAssertTrue(samples[2].isSync, "output resumes at the next eligible IDR")
        assertAccounting(outcomes)
    }

    // The other known loss class: bytes the pending cap drops take the in-flight
    // picture with them. The pictures after the loss are withheld until the next
    // eligible IDR, and the clock counts only pictures that actually reached
    // selection — the lost picture is never invented into the timeline.
    func testKnownPendingOverflowWithholdsDependentOutputAndKeepsTheClock() throws {
        let session = ReceiveSession(rate: rate("30"),
                                     limits: ParserLimits(maxPendingBytes: 128))
        // Feed 1 parses normally; the last picture stays in flight inside the
        // parser because its closing start code has not arrived yet.
        let head = Streams.sps() + Streams.pps() + Streams.idrSlice()
            + Streams.pSlice(frameNum: 1, refIDC: 0)
            + Streams.aud + Streams.pSlice(frameNum: 2, refIDC: 0)
        // Feed 2 exceeds the pending cap: the in-flight picture is dropped with
        // the excess — a loss the parser knows about. The garbage in front of
        // the tail is not picture content.
        let garbage = Data(repeating: 0x55, count: 300)
        let tail = Streams.pSlice(frameNum: 3, refIDC: 0)
            + Streams.pSlice(frameNum: 4, refIDC: 0)
            + Streams.idrSlice() + Streams.pSlice(frameNum: 1, refIDC: 0)
        var samples: [ReceiveSample] = []
        samples += try session.feed(head)
        samples += try session.feed(garbage + tail)
        samples += try session.finish()
        let outcomes = session.outcomes
        XCTAssertGreaterThan(outcomes.parser.overflowDroppedBytes, 0,
                             "the pending cap dropped bytes: a known loss")
        XCTAssertLessThan(outcomes.parser.overflowDroppedBytes, garbage.count,
                          "the drop stopped inside the garbage; the tail survived")
        XCTAssertEqual(outcomes.picturesSeen, 6, "every surviving picture was seen")
        XCTAssertEqual(samples.map { $0.pictureID }, [0, 1, 4, 5],
                       "no dependent picture flows across the known loss")
        XCTAssertEqual(outcomes.preSyncPicturesExcluded, 2)
        XCTAssertEqual(outcomes.frameNumDiscontinuitiesObserved, 0,
                       "withholding came from the known loss, not inference")
        // No unobserved picture is invented: the re-sync IDR sits at slot 4
        // because exactly four pictures reached selection before it.
        let idr = samples[2]
        XCTAssertEqual(idr.pictureID, 4)
        XCTAssertEqual(pts(idr).value, 4)
        XCTAssertEqual(pts(idr).timescale, 30)
        assertAccounting(outcomes)
    }
}
