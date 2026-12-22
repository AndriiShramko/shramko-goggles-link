// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Discontinuity checks for MAC264-A (acceptance item 3): valid wrap, observed
// discontinuity with need-for-sync, IDR reset, a loss of exactly the full modulus
// at 16/32/256 (invisible to the check — stated as a limitation, never as a
// missing-frame count), field streams, non-reference pictures and permitted gaps.
// The injected losses in these tests are the test's own knowledge; the library
// only ever reports observed frame_num behaviour.
import CoreMedia
import Foundation
import XCTest
@testable import GogglesLinkPlayback

final class DiscontinuityTests: XCTestCase {
    private typealias Streams = TestStreams

    private struct Entry {
        var isIDR = false
        var frameNum = 0
        var refIDC: UInt8 = 2
        var sliceType: Int = 0
    }

    private func explicitStream(_ entries: [Entry], sps: Data? = nil,
                                maxFrameNum: Int = 16) -> Data {
        let bits = Streams.log2Bits(maxFrameNum)
        var out = Data()
        out += sps ?? Streams.sps()
        out += Streams.pps()
        for entry in entries {
            if entry.isIDR {
                out += Streams.slice(nalType: 5, refIDC: 3, firstMB: 0,
                                     sliceType: 2, frameNum: 0, frameNumBits: bits)
            } else {
                out += Streams.pSlice(frameNum: entry.frameNum, frameNumBits: bits,
                                      sliceType: entry.sliceType, refIDC: entry.refIDC)
            }
        }
        return out
    }

    private func run(_ stream: Data, sps: Data? = nil,
                     limit: String? = nil) throws -> (ReceiveSession, [ReceiveSample]) {
        let rate = try VideoRate.parse("30").get()
        let limitDuration = try limit.flatMap { try ExactDuration.parse($0).get() }
        let session = ReceiveSession(rate: rate, limit: limitDuration)
        var samples: [ReceiveSample] = []
        samples += try session.feed(stream)
        samples += try session.finish()
        return (session, samples)
    }

    // A valid frame_num sequence wraps modulo MaxFrameNum without any event.
    func testValidWrapIsAcceptedAtModulus16() throws {
        var entries = [Entry(isIDR: true, refIDC: 3, sliceType: 2)]
        entries += (1...15).map { Entry(frameNum: $0) }
        entries += [Entry(frameNum: 0), Entry(frameNum: 1)]   // the wrap
        let (session, samples) = try run(explicitStream(entries))
        XCTAssertEqual(samples.count, 18)
        XCTAssertEqual(session.outcomes.frameNumDiscontinuitiesObserved, 0)
        XCTAssertEqual(session.outcomes.permittedFrameNumGapsObserved, 0)
        assertAccounting(session.outcomes)
    }

    // An observed jump in a gap-forbidden stream: reported once as an observation,
    // output withheld until the next eligible IDR, and picture ids are never
    // renumbered across the hole (the known in-range loss stays visible).
    func testDiscontinuitySignalsNeedForSyncAndKeepsIDsStable() throws {
        let entries = [
            Entry(isIDR: true, refIDC: 3, sliceType: 2),   // id 0, emitted
            Entry(frameNum: 1),                            // id 1, emitted
            Entry(frameNum: 2),                            // id 2, emitted
            Entry(frameNum: 5),                            // id 3, jump: observed
            Entry(frameNum: 6),                            // id 4, withheld (dependent)
            Entry(isIDR: true, refIDC: 3, sliceType: 2),   // id 5, re-sync, emitted
            Entry(frameNum: 1),                            // id 6, emitted
        ]
        let (session, samples) = try run(explicitStream(entries))
        XCTAssertEqual(samples.map { $0.pictureID }, [0, 1, 2, 5, 6],
                       "ids are never renumbered across a known loss")
        XCTAssertEqual(session.outcomes.frameNumDiscontinuitiesObserved, 1,
                       "one observed discontinuity — not a count of missing frames")
        XCTAssertEqual(session.outcomes.preSyncPicturesExcluded, 2,
                       "the jumping picture and its dependent successor wait for sync")
        XCTAssertFalse(session.outcomes.syncRequired,
                       "the later IDR re-established sync")
        XCTAssertTrue(session.outcomes.syncEstablished)
        assertAccounting(session.outcomes)
    }

    // An IDR resets the reference chain: no discontinuity, output continuous.
    func testIDRResetDoesNotBreakOutput() throws {
        let entries = [
            Entry(isIDR: true, refIDC: 3, sliceType: 2),
            Entry(frameNum: 1),
            Entry(frameNum: 2),
            Entry(isIDR: true, refIDC: 3, sliceType: 2),   // frame_num 0 again
            Entry(frameNum: 1),
            Entry(frameNum: 2),
        ]
        let (session, samples) = try run(explicitStream(entries))
        XCTAssertEqual(samples.count, 6)
        XCTAssertEqual(session.outcomes.frameNumDiscontinuitiesObserved, 0)
        XCTAssertEqual(samples.map { $0.isSync }, [true, false, false, true, false, false])
        assertAccounting(session.outcomes)
    }

    // A loss of exactly MaxFrameNum pictures lands on the value the check expects:
    // structurally invisible. The test labels its own injection; the library
    // reports no discontinuity and derives no integrity claim from that.
    func testFullModulusLossIsInvisibleAt16() throws {
        // Injected here: 16 pictures dropped between frame_num 1 and 2.
        var entries = [Entry(isIDR: true, refIDC: 3, sliceType: 2), Entry(frameNum: 1)]
        entries += [Entry(frameNum: 2), Entry(frameNum: 3)]
        let (session, samples) = try run(explicitStream(entries, maxFrameNum: 16))
        XCTAssertEqual(samples.count, 4)
        XCTAssertEqual(session.outcomes.frameNumDiscontinuitiesObserved, 0,
                       "a full modulus of loss is invisible to this check (limitation)")
        assertAccounting(session.outcomes)
    }

    func testFullModulusLossIsInvisibleAt32() throws {
        let sps = Streams.sps(log2MaxFrameNumMinus4: 1)   // MaxFrameNum 32
        var entries = [Entry(isIDR: true, refIDC: 3, sliceType: 2), Entry(frameNum: 1)]
        entries += [Entry(frameNum: 2), Entry(frameNum: 3)]   // 32 injected away
        let (session, samples) = try run(explicitStream(entries, sps: sps, maxFrameNum: 32))
        XCTAssertEqual(samples.count, 4)
        XCTAssertEqual(session.outcomes.frameNumDiscontinuitiesObserved, 0)
        assertAccounting(session.outcomes)
    }

    func testFullModulusLossIsInvisibleAt256() throws {
        let sps = Streams.sps(log2MaxFrameNumMinus4: 4)   // MaxFrameNum 256
        var entries = [Entry(isIDR: true, refIDC: 3, sliceType: 2), Entry(frameNum: 1)]
        entries += [Entry(frameNum: 2), Entry(frameNum: 3)]   // 256 injected away
        let (session, samples) = try run(explicitStream(entries, sps: sps, maxFrameNum: 256))
        XCTAssertEqual(samples.count, 4)
        XCTAssertEqual(session.outcomes.frameNumDiscontinuitiesObserved, 0)
        assertAccounting(session.outcomes)
    }

    // A loss smaller than the modulus IS observed and reported as such.
    func testSubModulusLossIsObservedOnce() throws {
        var entries = [Entry(isIDR: true, refIDC: 3, sliceType: 2), Entry(frameNum: 1)]
        entries += [Entry(frameNum: 4), Entry(frameNum: 5)]   // 2 pictures injected away
        let (session, samples) = try run(explicitStream(entries))
        XCTAssertEqual(samples.map { $0.pictureID }, [0, 1],
                       "the jumping picture is not emitted")
        XCTAssertEqual(session.outcomes.frameNumDiscontinuitiesObserved, 1)
        XCTAssertEqual(session.outcomes.picturesSeen, 4)
        assertAccounting(session.outcomes)
    }

    // Field-capable streams are outside the supported progressive subset: every
    // picture is rejected with the field reason and nothing is output.
    func testFieldStreamsAreRejectedEntirely() throws {
        let sps = Streams.sps(frameMbsOnly: false)
        var stream = Data()
        stream += sps
        stream += Streams.pps()
        stream += Streams.idrSlice()
        stream += Streams.pSlice(frameNum: 1)
        stream += Streams.pSlice(frameNum: 2)
        let (session, samples) = try run(stream)
        XCTAssertTrue(samples.isEmpty, "no output on unsupported field input")
        XCTAssertEqual(session.outcomes.unsupportedFieldPictures, 3)
        XCTAssertFalse(session.outcomes.syncEstablished)
        assertAccounting(session.outcomes)
    }

    // Non-reference pictures: the frame_num check is suppressed and reported, the
    // reference chain does not move, and the pictures are still supported output.
    func testNonReferencePicturesSuppressTheCheckAndStillOutput() throws {
        let entries = [
            Entry(isIDR: true, refIDC: 3, sliceType: 2),   // reference
            Entry(frameNum: 1, refIDC: 0),                 // non-reference
            Entry(frameNum: 2, refIDC: 0),                 // non-reference
            Entry(frameNum: 1, refIDC: 2),                 // reference: expected 1
        ]
        let (session, samples) = try run(explicitStream(entries))
        XCTAssertEqual(samples.count, 4, "non-reference pictures are supported I/P output")
        XCTAssertEqual(session.outcomes.frameNumChecksSuppressed, 2)
        XCTAssertEqual(session.outcomes.frameNumDiscontinuitiesObserved, 0)
        assertAccounting(session.outcomes)
    }

    // With gaps_in_frame_num_value_allowed_flag set, a jump is legal syntax: it
    // is counted as a permitted gap, not as loss, and output continues.
    func testPermittedGapContinuesOutputWhenTheSPSAllowsIt() throws {
        let sps = Streams.sps(gapsAllowed: true)
        let entries = [
            Entry(isIDR: true, refIDC: 3, sliceType: 2),
            Entry(frameNum: 1),
            Entry(frameNum: 5),   // legal jump: gaps allowed
            Entry(frameNum: 6),
        ]
        let (session, samples) = try run(explicitStream(entries, sps: sps))
        XCTAssertEqual(samples.count, 4)
        XCTAssertEqual(session.outcomes.permittedFrameNumGapsObserved, 1)
        XCTAssertEqual(session.outcomes.frameNumDiscontinuitiesObserved, 0)
        XCTAssertFalse(session.outcomes.syncRequired)
        assertAccounting(session.outcomes)
    }

    // An IDR whose frame_num is not zero violates H.264 and is refused as
    // uncertain structure rather than reinterpreted.
    func testIDRWithNonZeroFrameNumIsRefused() throws {
        let bits = Streams.log2Bits(16)
        var stream = Data()
        stream += Streams.sps()
        stream += Streams.pps()
        stream += Streams.idrSlice(frameNumBits: bits)
        stream += Streams.slice(nalType: 5, refIDC: 3, sliceType: 2,
                                frameNum: 1, frameNumBits: bits)
        let (session, samples) = try run(stream)
        XCTAssertEqual(samples.count, 1, "only the valid IDR is emitted")
        XCTAssertEqual(session.outcomes.unsupportedUncertainPictures, 1)
        assertAccounting(session.outcomes)
    }

    // A delayed IDR: validated pictures before the origin are excluded as the
    // lead-in and reported separately; output starts at the IDR.
    func testDelayedIDRStartsSelectionAtTheIDR() throws {
        let entries = [
            Entry(frameNum: 0),                            // validated lead-in
            Entry(frameNum: 1),                            // validated lead-in
            Entry(frameNum: 2),                            // validated lead-in
            Entry(isIDR: true, refIDC: 3, sliceType: 2),   // origin
            Entry(frameNum: 1),
        ]
        let (session, samples) = try run(explicitStream(entries))
        XCTAssertEqual(samples.map { $0.pictureID }, [3, 4],
                       "selection starts at the first eligible IDR")
        let firstPTS = CMSampleBufferGetPresentationTimeStamp(samples[0].sample)
        XCTAssertEqual(firstPTS.value, 0,
                       "the timeline starts at the origin, zero-based")
        XCTAssertEqual(session.outcomes.leadInPicturesExcluded, 3,
                       "the excluded lead-in is reported separately")
        XCTAssertEqual(session.outcomes.preSyncPicturesExcluded, 0)
        assertAccounting(session.outcomes)
    }
}
