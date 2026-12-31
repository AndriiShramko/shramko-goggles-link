// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Public-API integration checks for the receive library: split Annex-B bytes in, supported
// compressed CoreMedia samples out, with exact picture accounting. This is the
// whole library proved end to end without a player, writer or decoder:
// chunked feeding, the absent-rate and missing-sync negatives, the exact
// whole-slot cutoff (42 pictures at 30 with a 0.2 s limit), the 180-at-60
// three-second timeline, abort before the pending tail, and an explicit
// construction failure surfacing to the caller.
import CoreMedia
import Foundation
import XCTest
@testable import GogglesLinkPlayback

final class ReceiveIntegrationTests: XCTestCase {
    private typealias Streams = TestStreams

    private func rate(_ text: String) -> VideoRate {
        // Test input: the rate is explicit; "30" parses or the test fails here.
        try! VideoRate.parse(text).get()
    }

    // MARK: the happy path

    func testPublicAPIProducesSizedAndTimedSamplesInStreamOrder() throws {
        let session = ReceiveSession(rate: rate("30"))
        let stream = Streams.standardStream(pictures: 8)
        var samples: [ReceiveSample] = []
        samples += try session.feed(stream)
        samples += try session.finish()
        XCTAssertEqual(samples.count, 8)
        XCTAssertEqual(session.outcomes.samplesEmitted, 8)
        XCTAssertEqual(session.outcomes.picturesSeen, 8)
        assertAccounting(session.outcomes)
        for (index, sample) in samples.enumerated() {
            XCTAssertEqual(sample.pictureID, index, "ordered local AU ids")
            let pts = CMSampleBufferGetPresentationTimeStamp(sample.sample)
            XCTAssertEqual(pts.value, Int64(index), "zero-based PTS i*q/p")
            XCTAssertEqual(pts.timescale, 30)
            let duration = CMSampleBufferGetDuration(sample.sample)
            XCTAssertEqual(duration.value, 1)
            XCTAssertEqual(duration.timescale, 30)
            XCTAssertEqual(sample.isSync, index == 0)
            XCTAssertNotNil(sample.formatIdentity)
        }
        let identities = Set(samples.map { $0.formatIdentity })
        XCTAssertEqual(identities.count, 1, "stable format identity across the session")
        // The sample carries exactly the first picture's slice behind one length.
        let firstBytes = try XCTUnwrap(TestSamples.data(samples[0].sample))
        let expectedAVCC = try XCTUnwrap(SampleBuilder.avccData(
            from: AccessUnit(nalUnits: [Streams.unit(Streams.idrSlice())])))
        XCTAssertEqual(firstBytes, expectedAVCC, "correctly sized compressed sample")
        XCTAssertEqual(session.outcomes.end, .endOfStream)
        XCTAssertTrue(session.outcomes.end.isComplete)
        XCTAssertFalse(session.outcomes.syncRequired)
        XCTAssertTrue(session.outcomes.syncEstablished)
    }

    // MARK: negatives — absent rate and missing sync

    func testAbsentRateIsRejectedAndNoSessionExists() {
        // The caller cannot construct a session without an explicit rate: parsing
        // fails with a reason instead of falling back to any default.
        guard case .failure(.absent) = VideoRate.parse(nil) else {
            return XCTFail("absent rate must be rejected with reason .absent")
        }
        guard case .failure(.absent) = VideoRate.parse("") else {
            return XCTFail("empty rate must be rejected with reason .absent")
        }
    }

    func testStreamWithoutIDRProducesNoSamplesAndSignalsNeedForSync() throws {
        let session = ReceiveSession(rate: rate("30"))
        let stream = Streams.standardStream(pictures: 6, idrAt: [])
        var samples: [ReceiveSample] = []
        samples += try session.feed(stream)
        samples += try session.finish()
        XCTAssertTrue(samples.isEmpty, "no dependent output before sync")
        XCTAssertEqual(session.outcomes.samplesEmitted, 0)
        XCTAssertEqual(session.outcomes.leadInPicturesExcluded, 6)
        XCTAssertFalse(session.outcomes.syncEstablished, "signals need for sync")
        XCTAssertEqual(session.outcomes.end, .endOfStream)
        assertAccounting(session.outcomes)
    }

    func testStreamWithoutParameterSetsProducesNoSamplesAndIsPreSync() throws {
        let session = ReceiveSession(rate: rate("30"))
        var stream = Data()
        for index in 0..<4 {
            stream += Streams.pSlice(frameNum: index)
        }
        var samples: [ReceiveSample] = []
        samples += try session.feed(stream)
        samples += try session.finish()
        XCTAssertTrue(samples.isEmpty)
        XCTAssertEqual(session.outcomes.preSyncPicturesExcluded, 4)
        XCTAssertFalse(session.outcomes.syncEstablished)
        assertAccounting(session.outcomes)
    }

    // MARK: the exact whole-slot cutoff

    func testFortyTwoPicturesAtThirtyWithFifthOfASecondEmitIDsZeroToFive() throws {
        let session = ReceiveSession(rate: rate("30"),
                                     limit: try ExactDuration.parse("0.2").get())
        let stream = Streams.standardStream(pictures: 42)
        var samples: [ReceiveSample] = []
        samples += try session.feed(stream)
        samples += try session.finish()
        XCTAssertEqual(samples.map { $0.pictureID }, [0, 1, 2, 3, 4, 5],
                       "exactly IDs 0–5, including the final flush case")
        XCTAssertEqual(session.outcomes.samplesEmitted, 6)
        // Annex-B closes a picture only when the next picture's first slice is
        // seen: pictures 6..39 were seen and excluded beyond the cut during feed,
        // while pictures 40 and 41 were still pending inside the parser — bytes,
        // never pictures.
        XCTAssertEqual(session.outcomes.picturesSeen, 40)
        XCTAssertEqual(session.outcomes.cutoffPicturesExcluded, 34)
        XCTAssertEqual(session.outcomes.end, .durationLimitReached)
        XCTAssertFalse(session.outcomes.end.isComplete)
        XCTAssertGreaterThan(session.outcomes.discardedBytes, 0,
                             "the pending tail is discarded as bytes, not pictures")
        assertAccounting(session.outcomes)
        // After the intentional cutoff: no flush, further bytes are refused.
        let extra = try session.feed(stream)
        XCTAssertTrue(extra.isEmpty)
        XCTAssertGreaterThan(session.outcomes.refusedFeedBytes, 0)
        XCTAssertTrue(try session.finish().isEmpty)
        XCTAssertEqual(session.outcomes.end, .durationLimitReached)
    }

    func testWholeSlotRuleAppliesToTheFinalFlushPicture() throws {
        // Six pictures: the sixth (index 5) is still pending at finish and its
        // whole slot (6/30 = 0.2 s exactly) fits, so it is emitted there.
        let session = ReceiveSession(rate: rate("30"),
                                     limit: try ExactDuration.parse("0.2").get())
        let stream = Streams.standardStream(pictures: 6)
        var samples: [ReceiveSample] = []
        samples += try session.feed(stream)
        XCTAssertEqual(samples.count, 4,
                       "four pictures close during feed; two are still pending")
        samples += try session.finish()
        XCTAssertEqual(samples.map { $0.pictureID }, [0, 1, 2, 3, 4, 5])
        XCTAssertEqual(session.outcomes.end, .endOfStream)
        XCTAssertTrue(session.outcomes.end.isComplete)
        assertAccounting(session.outcomes)
    }

    func testFinalFlushPictureBeyondTheLimitIsCutNotEmitted() throws {
        // Seven pictures: the pending seventh would end at 7/30 > 0.2 s, so the
        // flush applies the same rule and ends the selection at the limit.
        let session = ReceiveSession(rate: rate("30"),
                                     limit: try ExactDuration.parse("0.2").get())
        let stream = Streams.standardStream(pictures: 7)
        var samples: [ReceiveSample] = []
        samples += try session.feed(stream)
        XCTAssertEqual(samples.count, 5, "five pictures close during feed")
        XCTAssertEqual(session.outcomes.picturesSeen, 5,
                       "the pending sixth and seventh are not seen yet")
        samples += try session.finish()
        XCTAssertEqual(samples.count, 6, "the sixth fits at flush; the seventh is cut")
        XCTAssertEqual(session.outcomes.picturesSeen, 7)
        XCTAssertEqual(session.outcomes.cutoffPicturesExcluded, 1)
        XCTAssertEqual(session.outcomes.end, .durationLimitReached)
        assertAccounting(session.outcomes)
    }

    // MARK: the 60 fps timeline

    func testOneHundredEightyPicturesAtSixtyMakeAThreeSecondTimeline() throws {
        let session = ReceiveSession(rate: rate("60"))
        let stream = Streams.standardStream(pictures: 180)
        var samples: [ReceiveSample] = []
        samples += try session.feed(stream)
        samples += try session.finish()
        XCTAssertEqual(samples.count, 180)
        let last = samples[179]
        let pts = CMSampleBufferGetPresentationTimeStamp(last.sample)
        XCTAssertEqual(pts.value, 179, "PTS = i*q/p with q = 1, p = 60")
        XCTAssertEqual(pts.timescale, 60)
        let duration = CMSampleBufferGetDuration(last.sample)
        XCTAssertEqual(duration.value, 1)
        XCTAssertEqual(duration.timescale, 60)
        // The sample timeline spans exactly 180/60 = 3 seconds.
        let timeline = CMTimeAdd(pts, duration)
        XCTAssertEqual(timeline.value, 180)
        XCTAssertEqual(timeline.timescale, 60)
        XCTAssertEqual(samples.map { $0.pictureID }.last, 179)
        assertAccounting(session.outcomes)
    }

    // MARK: abort — no flush after a read error

    func testAbortBeforePendingTailEmitsNothingAndDiscardsBytes() throws {
        let session = ReceiveSession(rate: rate("30"))
        let stream = Streams.standardStream(pictures: 3)
        var samples: [ReceiveSample] = []
        samples += try session.feed(stream)
        XCTAssertEqual(samples.count, 1,
                       "only the first picture closes during feed; the rest are pending")
        XCTAssertEqual(session.outcomes.picturesSeen, 1)
        session.abort(reason: "input read failed")
        XCTAssertEqual(session.outcomes.end, .aborted(reason: "input read failed"))
        XCTAssertTrue(session.outcomes.end.isTruncated)
        XCTAssertFalse(session.outcomes.end.isComplete)
        XCTAssertGreaterThan(session.outcomes.retainedDiscardedBytes, 0,
                             "the pending tail is a byte event, not a picture")
        XCTAssertEqual(session.outcomes.picturesSeen, 1,
                       "no missing-picture count is derived from the discarded tail")
        // No flush after a read error: finish and further feeds change nothing.
        XCTAssertTrue(try session.finish().isEmpty)
        XCTAssertTrue(try session.feed(stream).isEmpty)
        XCTAssertEqual(session.outcomes.samplesEmitted, 1)
        assertAccounting(session.outcomes)
    }

    // MARK: a build failure surfaces

    func testConstructionFailureSurfacesToTheCaller() throws {
        // An SPS this library's syntax layer accepts (it stops at
        // frame_mbs_only_flag) but that CoreMedia refuses to build a format
        // description from (16000 MBs wide is outside what CoreMedia accepts at
        // this level; verified offline against CoreMedia while this library's
        // parser reads it without complaint) forces a real construction failure
        // at the first eligible IDR.
        let oversizedSPS = Streams.sps(widthMBs: 16_000)
        let session = ReceiveSession(rate: rate("30"))
        // The trailing AUD closes the access unit during feed, so the failure
        // surfaces from feed() itself (an unclosed tail would defer it to finish()).
        let stream = oversizedSPS + Streams.pps() + Streams.idrSlice()
            + Streams.pSlice(frameNum: 1) + Streams.aud
        XCTAssertThrowsError(try session.feed(stream)) { error in
            guard let buildError = error as? SampleBuilder.BuildError,
                  case .formatDescriptionFailed = buildError else {
                return XCTFail("expected formatDescriptionFailed, got \(error)")
            }
        }
        XCTAssertEqual(session.outcomes.buildFailures, 1)
        XCTAssertEqual(session.outcomes.samplesEmitted, 0)
        guard case .failed = session.outcomes.end else {
            return XCTFail("expected a terminal .failed end, got \(session.outcomes.end)")
        }
        XCTAssertTrue(session.outcomes.end.isTruncated)
        // Terminal: nothing further is fed or flushed.
        XCTAssertTrue(try session.feed(stream).isEmpty)
        XCTAssertTrue(try session.finish().isEmpty)
        assertAccounting(session.outcomes)
    }

    // MARK: chunking invariance

    private func runChunked(_ stream: Data, size: Int) throws -> [TestSamples.Identity] {
        let session = ReceiveSession(rate: rate("30"))
        var samples: [ReceiveSample] = []
        for chunk in Streams.chunks(stream, size: size) {
            samples += try session.feed(chunk)
        }
        samples += try session.finish()
        return TestSamples.identities(samples)
    }

    func testChunkSizesProduceIdenticalSampleIdentities() throws {
        // A stream with AUDs, SEI, multi-slice pictures and a garbage prefix:
        // chunk sizes 1, 3, 65536 and a seeded irregular split must produce the
        // same AU ids, timings, bytes and sync flags.
        var stream = Data([0xDE, 0xAD, 0xBE, 0xEF])   // leading garbage
        stream += Streams.sps()
        stream += Streams.pps()
        stream += Streams.sei
        stream += Streams.aud
        stream += Streams.idrSlice()
        // A second slice of the same IDR picture: every slice of an IDR picture
        // is itself an IDR slice (H.264 table 7-1).
        stream += Streams.slice(nalType: 5, refIDC: 3, firstMB: 8, sliceType: 2,
                                frameNum: 0, frameNumBits: 4)
        for index in 1..<10 {
            stream += Streams.aud
            stream += Streams.pSlice(frameNum: index % 16)
        }
        let one = try runChunked(stream, size: 1)
        let three = try runChunked(stream, size: 3)
        let big = try runChunked(stream, size: 65_536)
        XCTAssertEqual(one.count, 10)
        XCTAssertEqual(three, one, "chunk size 3 gives identical samples")
        XCTAssertEqual(big, one, "chunk size 65536 gives identical samples")
        // Seeded irregular splits (deterministic on every run).
        let seededSession = ReceiveSession(rate: rate("30"))
        var seeded: [ReceiveSample] = []
        for chunk in Streams.irregularChunks(stream, seed: 0x5EED) {
            seeded += try seededSession.feed(chunk)
        }
        seeded += try seededSession.finish()
        XCTAssertEqual(TestSamples.identities(seeded), one,
                       "seeded irregular splits give identical samples")
    }

    func testStartCodeSplitAcrossFeedBoundaries() throws {
        // Cut exactly inside the 4-byte start code of the third picture.
        let stream = Streams.standardStream(pictures: 5)
        let cutAt = stream.count - Streams.pSlice(frameNum: 4).count - 2
        let session = ReceiveSession(rate: rate("30"))
        var samples: [ReceiveSample] = []
        samples += try session.feed(stream.prefix(cutAt))
        samples += try session.feed(stream.suffix(from: cutAt))
        samples += try session.finish()
        let whole = try runChunked(stream, size: 65_536)
        XCTAssertEqual(TestSamples.identities(samples), whole,
                       "a start code split across calls is not a different stream")
    }

    // MARK: structure variants

    func testStreamsWithAndWithoutAUDsAgree() throws {
        let withoutAUD = Streams.standardStream(pictures: 7, aud: false)
        let withAUD = Streams.standardStream(pictures: 7, aud: true)
        let a = try runChunked(withoutAUD, size: 65_536)
        let b = try runChunked(withAUD, size: 65_536)
        XCTAssertEqual(a.count, 7)
        XCTAssertEqual(b.map { $0.pictureID }, a.map { $0.pictureID },
                       "AUDs change framing, not the picture sequence")
        XCTAssertEqual(b.map { $0.ptsValue }, a.map { $0.ptsValue })
    }

    func testMultiSlicePicturesProduceOneSampleEach() throws {
        let session = ReceiveSession(rate: rate("30"))
        let stream = Streams.standardStream(pictures: 4, slicesPerPicture: 3)
        var samples: [ReceiveSample] = []
        samples += try session.feed(stream)
        samples += try session.finish()
        XCTAssertEqual(samples.count, 4, "one sample per picture, not per slice")
        // The first sample holds three length-prefixed slices.
        let bytes = try XCTUnwrap(TestSamples.data(samples[0].sample))
        var position = 0
        var units = 0
        while position + 4 <= bytes.count {
            let size = (Int(bytes[position]) << 24) | (Int(bytes[position + 1]) << 16)
                | (Int(bytes[position + 2]) << 8) | Int(bytes[position + 3])
            guard size > 0, position + 4 + size <= bytes.count else { break }
            units += 1
            position += 4 + size
        }
        XCTAssertEqual(units, 3, "three slices in one AVCC sample")
        XCTAssertEqual(position, bytes.count, "the sample is exactly the length-framed units")
        assertAccounting(session.outcomes)
    }

    // MARK: definite rejections

    func testOrphanSliceAfterOriginIsRejectedAsInconsistent() throws {
        let session = ReceiveSession(rate: rate("30"))
        // The AUD isolates the orphan as its own access unit: an orphan slice
        // with no boundary in front of it legally extends the previous picture.
        let stream = Streams.standardStream(pictures: 4)
            + Streams.aud
            + Streams.pSlice(frameNum: 4, firstMB: 7)
        var samples: [ReceiveSample] = []
        samples += try session.feed(stream)
        samples += try session.finish()
        XCTAssertEqual(samples.count, 4, "the orphan adds no sample")
        XCTAssertEqual(session.outcomes.unsupportedInconsistentPictures, 1)
        XCTAssertEqual(session.outcomes.picturesSeen, 5)
        assertAccounting(session.outcomes)
    }

    func testMissingParameterSetsMidStreamIsUncertainNotOutput() throws {
        let session = ReceiveSession(rate: rate("30"))
        var stream = Streams.standardStream(pictures: 3)
        // A slice bound to a pps_id that was never stored.
        stream += Streams.pSlice(frameNum: 3, ppsID: 9)
        var samples: [ReceiveSample] = []
        samples += try session.feed(stream)
        samples += try session.finish()
        XCTAssertEqual(samples.count, 3)
        XCTAssertEqual(session.outcomes.unsupportedUncertainPictures, 1)
        assertAccounting(session.outcomes)
    }

    func testParameterSetChangeStopsOutputWithoutSilentSwitch() throws {
        let session = ReceiveSession(rate: rate("30"))
        var stream = Streams.standardStream(pictures: 3)
        // The same sps_id arrives with different bytes: a format change.
        stream += Streams.sps(widthMBs: 12)
        stream += Streams.pSlice(frameNum: 3)
        stream += Streams.pSlice(frameNum: 4)
        var samples: [ReceiveSample] = []
        samples += try session.feed(stream)
        samples += try session.finish()
        XCTAssertEqual(samples.count, 3, "output stops at the change")
        XCTAssertEqual(session.outcomes.unsupportedParameterSetChangePictures, 2)
        XCTAssertNotNil(session.formatIdentity, "the origin's identity is remembered")
        let identities = Set(samples.map { $0.formatIdentity })
        XCTAssertEqual(identities.count, 1,
                       "the format identity never switches silently")
        assertAccounting(session.outcomes)
    }

    func testMalformedSliceHeaderIsRejectedWithoutCrashing() throws {
        let session = ReceiveSession(rate: rate("30"))
        var stream = Streams.standardStream(pictures: 3)
        // The AUD isolates the malformed header as its own access unit so only
        // the malformed picture is rejected, not the picture it would extend.
        stream += Streams.aud
        stream += Streams.nal(1, refIDC: 2, [0x00, 0x00, 0x00])
        var samples: [ReceiveSample] = []
        samples += try session.feed(stream)
        samples += try session.finish()
        XCTAssertEqual(samples.count, 3)
        XCTAssertEqual(session.outcomes.unsupportedUncertainPictures, 1)
        assertAccounting(session.outcomes)
    }

    func testUnsupportedBSlicesProduceNoOutputAfterTheOrigin() throws {
        let session = ReceiveSession(rate: rate("30"))
        var stream = Data()
        stream += Streams.sps()
        stream += Streams.pps()
        stream += Streams.idrSlice()
        stream += Streams.pSlice(frameNum: 1, sliceType: 1)   // B
        stream += Streams.pSlice(frameNum: 2, sliceType: 6)   // B (slice_type 6 = B)
        var samples: [ReceiveSample] = []
        samples += try session.feed(stream)
        samples += try session.finish()
        XCTAssertEqual(samples.count, 1, "only the IDR is a supported picture")
        XCTAssertEqual(session.outcomes.unsupportedBOrNonIPPictures, 2)
        assertAccounting(session.outcomes)
    }

    func testUnsupportedProfileIsRejectedAsADefiniteBoundary() throws {
        let session = ReceiveSession(rate: rate("30"))
        var stream = Streams.sps(profile: 123)   // outside every supported family
        stream += Streams.pps()
        stream += Streams.idrSlice()
        stream += Streams.pSlice(frameNum: 1)
        var samples: [ReceiveSample] = []
        samples += try session.feed(stream)
        samples += try session.finish()
        XCTAssertTrue(samples.isEmpty, "no output on unsupported input")
        XCTAssertEqual(session.outcomes.unsupportedProfilePictures, 2)
        XCTAssertFalse(session.outcomes.syncEstablished)
        assertAccounting(session.outcomes)
    }

    // MARK: repeated parameter sets are fine

    func testRepeatedIdenticalParameterSetsDoNotStopOutput() throws {
        let session = ReceiveSession(rate: rate("30"))
        var stream = Data()
        stream += Streams.sps()
        stream += Streams.pps()
        stream += Streams.idrSlice()
        for index in 1..<8 {
            if index % 3 == 0 {
                stream += Streams.sps()      // identical SPS again
                stream += Streams.pps()      // identical PPS again
            }
            stream += Streams.pSlice(frameNum: index % 16)
        }
        var samples: [ReceiveSample] = []
        samples += try session.feed(stream)
        samples += try session.finish()
        XCTAssertEqual(samples.count, 8)
        XCTAssertEqual(session.outcomes.unsupportedParameterSetChangePictures, 0)
        assertAccounting(session.outcomes)
    }
}
