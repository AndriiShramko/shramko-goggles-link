// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Selection-state checks for the receive library: origin, sync withholding, the reference-only
// frame_num observation matrix (wrap, discontinuity, IDR reset, permitted gaps,
// non-reference suppression) and the end statuses — pure value logic, no parsing.
import XCTest
@testable import GogglesLinkPlayback

final class SelectionTests: XCTestCase {
    func testSelectionStartsOpenAndUnsynced() {
        let selection = InputSelection()
        XCTAssertFalse(selection.originEstablished)
        XCTAssertTrue(selection.awaitingSync)
        XCTAssertEqual(selection.end, .active)
        XCTAssertNil(selection.prevRefFrameNum)
        XCTAssertFalse(SelectionEnd.active.isComplete)
        XCTAssertFalse(SelectionEnd.active.isTruncated)
    }

    func testOriginEstablishmentClearsAwaitingSync() {
        var selection = InputSelection()
        selection.establishOrigin()
        XCTAssertTrue(selection.originEstablished)
        XCTAssertFalse(selection.awaitingSync)
        XCTAssertEqual(selection.prevRefFrameNum, 0)
    }

    func testEndStatusesCarryExactMeaning() {
        XCTAssertFalse(SelectionEnd.endOfStream.isTruncated)
        XCTAssertTrue(SelectionEnd.endOfStream.isComplete)
        XCTAssertTrue(SelectionEnd.durationLimitReached.isTruncated == false)
        XCTAssertFalse(SelectionEnd.durationLimitReached.isComplete)
        XCTAssertEqual(SelectionEnd.aborted(reason: "read error").isTruncated, true)
        XCTAssertEqual(SelectionEnd.failed(reason: "boom").isTruncated, true)
        XCTAssertEqual(SelectionEnd.aborted(reason: "x"),
                       SelectionEnd.aborted(reason: "x"))
        XCTAssertNotEqual(SelectionEnd.aborted(reason: "x"),
                          SelectionEnd.aborted(reason: "y"))
    }

    func testCloseNeverOverwritesAnExistingEnd() {
        var selection = InputSelection()
        selection.close(to: .durationLimitReached)
        selection.close(to: .aborted(reason: "later"))
        XCTAssertEqual(selection.end, .durationLimitReached)
        selection.close(to: .endOfStream)
        XCTAssertEqual(selection.end, .durationLimitReached)
    }

    func testEmittedCountAdvancesOncePerEmission() {
        var selection = InputSelection()
        selection.noteEmitted()
        selection.noteEmitted()
        XCTAssertEqual(selection.emittedCount, 2)
    }

    // The timeline slot advances once per observed picture from the
    // origin — emitted or excluded — and a re-sync never rewinds it, so elapsed
    // source time survives known in-range exclusions.
    func testTimelineSlotAdvancesOncePerObservedPictureFromTheOrigin() {
        var selection = InputSelection()
        XCTAssertEqual(selection.nextSlotIndex, 0, "no timeline before the origin")
        selection.establishOrigin()
        XCTAssertEqual(selection.nextSlotIndex, 1, "the origin IDR occupies slot 0")
        XCTAssertEqual(selection.consumeSlot(), 1)
        XCTAssertEqual(selection.consumeSlot(), 2)
        selection.markSyncRequired()          // a known loss does not renumber
        selection.establishOrigin()           // a re-sync must not rewind time
        XCTAssertEqual(selection.nextSlotIndex, 3)
        XCTAssertEqual(selection.consumeSlot(), 3)
    }

    // MARK: frame_num observations

    func testFrameNumSequenceIsAcceptedModuloMaxFrameNum() {
        var selection = InputSelection()
        selection.establishOrigin()
        // MaxFrameNum 16: 0 (IDR), 1..15, then the wrap to 0 is accepted.
        XCTAssertEqual(selection.observeFrameNum(0, maxFrameNum: 16, isIDR: true,
                                                 isReference: true, gapsAllowed: false),
                       .idrReset)
        for expected in 1...15 {
            XCTAssertEqual(selection.observeFrameNum(expected, maxFrameNum: 16, isIDR: false,
                                                     isReference: true, gapsAllowed: false),
                           .accepted, "frame_num \(expected)")
        }
        XCTAssertEqual(selection.observeFrameNum(0, maxFrameNum: 16, isIDR: false,
                                                 isReference: true, gapsAllowed: false),
                       .accepted, "the wrap to 0 is a valid value")
        XCTAssertEqual(selection.observeFrameNum(1, maxFrameNum: 16, isIDR: false,
                                                 isReference: true, gapsAllowed: false),
                       .accepted)
    }

    func testFrameNumJumpIsADiscontinuityWhenGapsAreForbidden() {
        var selection = InputSelection()
        selection.establishOrigin()
        _ = selection.observeFrameNum(0, maxFrameNum: 16, isIDR: true,
                                      isReference: true, gapsAllowed: false)
        _ = selection.observeFrameNum(1, maxFrameNum: 16, isIDR: false,
                                      isReference: true, gapsAllowed: false)
        XCTAssertEqual(selection.observeFrameNum(4, maxFrameNum: 16, isIDR: false,
                                                 isReference: true, gapsAllowed: false),
                       .discontinuity)
        selection.markSyncRequired()
        XCTAssertTrue(selection.awaitingSync)
        // The observed value becomes the new base; a further jump is another
        // discontinuity, still never a count of missing frames.
        XCTAssertEqual(selection.observeFrameNum(9, maxFrameNum: 16, isIDR: false,
                                                 isReference: true, gapsAllowed: false),
                       .discontinuity)
    }

    func testPermittedGapIsAcceptedWhenTheSPSAllowsIt() {
        var selection = InputSelection()
        selection.establishOrigin()
        _ = selection.observeFrameNum(0, maxFrameNum: 16, isIDR: true,
                                      isReference: true, gapsAllowed: true)
        XCTAssertEqual(selection.observeFrameNum(5, maxFrameNum: 16, isIDR: false,
                                                 isReference: true, gapsAllowed: true),
                       .permittedGap)
        // From the observed value the sequence continues normally.
        XCTAssertEqual(selection.observeFrameNum(6, maxFrameNum: 16, isIDR: false,
                                                 isReference: true, gapsAllowed: true),
                       .accepted)
        XCTAssertFalse(selection.awaitingSync)
    }

    func testNonReferencePicturesSuppressTheCheck() {
        var selection = InputSelection()
        selection.establishOrigin()
        _ = selection.observeFrameNum(0, maxFrameNum: 16, isIDR: true,
                                      isReference: true, gapsAllowed: false)
        XCTAssertEqual(selection.observeFrameNum(7, maxFrameNum: 16, isIDR: false,
                                                 isReference: false, gapsAllowed: false),
                       .notApplicableNonReference)
        // The reference chain did not move: the next reference picture is 1.
        XCTAssertEqual(selection.observeFrameNum(1, maxFrameNum: 16, isIDR: false,
                                                 isReference: true, gapsAllowed: false),
                       .accepted)
    }

    func testIDRResetsTheReferenceChain() {
        var selection = InputSelection()
        selection.establishOrigin()
        _ = selection.observeFrameNum(0, maxFrameNum: 16, isIDR: true,
                                      isReference: true, gapsAllowed: false)
        _ = selection.observeFrameNum(1, maxFrameNum: 16, isIDR: false,
                                      isReference: true, gapsAllowed: false)
        _ = selection.observeFrameNum(2, maxFrameNum: 16, isIDR: false,
                                      isReference: true, gapsAllowed: false)
        XCTAssertEqual(selection.observeFrameNum(0, maxFrameNum: 16, isIDR: true,
                                                 isReference: true, gapsAllowed: false),
                       .idrReset)
        XCTAssertEqual(selection.prevRefFrameNum, 0)
        XCTAssertEqual(selection.observeFrameNum(1, maxFrameNum: 16, isIDR: false,
                                                 isReference: true, gapsAllowed: false),
                       .accepted)
        XCTAssertFalse(selection.awaitingSync, "an IDR never requires sync")
    }

    func testReSyncAfterLossClearsSyncRequirement() {
        var selection = InputSelection()
        selection.establishOrigin()
        _ = selection.observeFrameNum(4, maxFrameNum: 16, isIDR: false,
                                      isReference: true, gapsAllowed: false)
        selection.markSyncRequired()
        XCTAssertTrue(selection.awaitingSync)
        selection.establishOrigin()   // an eligible IDR re-establishes the origin
        XCTAssertFalse(selection.awaitingSync)
        XCTAssertEqual(selection.prevRefFrameNum, 0)
    }

    func testFullModulusJumpIsStructurallyInvisibleToTheCheck() {
        // A loss of exactly MaxFrameNum pictures lands on the value the check
        // expects: the observation is `.accepted`. The check cannot see it and
        // this library never derives a missing-frame count from continuity.
        var selection = InputSelection()
        selection.establishOrigin()
        _ = selection.observeFrameNum(0, maxFrameNum: 16, isIDR: true,
                                      isReference: true, gapsAllowed: false)
        _ = selection.observeFrameNum(1, maxFrameNum: 16, isIDR: false,
                                      isReference: true, gapsAllowed: false)
        // 16 pictures removed between frame_num 1 and frame_num 2.
        XCTAssertEqual(selection.observeFrameNum(2, maxFrameNum: 16, isIDR: false,
                                                 isReference: true, gapsAllowed: false),
                       .accepted)
        XCTAssertFalse(selection.awaitingSync)
    }
}
