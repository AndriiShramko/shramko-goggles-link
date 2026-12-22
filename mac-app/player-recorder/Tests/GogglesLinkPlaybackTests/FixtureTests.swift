// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Supplementary offline controls: the seven supplied synthetic H.264 vectors,
// bundled as SwiftPM test resources (`Bundle.module`, see Package.swift) so they
// always run — a missing or unreadable vector fails these tests, it never skips
// them. Every rate used here is declared by this test, not assumed from a
// device. These tests cross-check the library against real encoder output; the
// synthetic suites are the primary, clean-checkout-usable evidence.
import CoreMedia
import Foundation
import XCTest
@testable import GogglesLinkPlayback

final class FixtureTests: XCTestCase {
    private func session(_ rate: String, limit: String? = nil) throws -> ReceiveSession {
        let parsedRate = try VideoRate.parse(rate).get()
        let parsedLimit = try limit.flatMap { try ExactDuration.parse($0).get() }
        return ReceiveSession(rate: parsedRate, limit: parsedLimit)
    }

    private func run(_ data: Data, rate: String, limit: String? = nil) throws
        -> (ReceiveSession, [ReceiveSample]) {
        let session = try self.session(rate, limit: limit)
        var samples: [ReceiveSample] = []
        samples += try session.feed(data)
        samples += try session.finish()
        return (session, samples)
    }

    // Fixture a: a clean stream that starts with an IDR. Declared rate 30.
    func testFixtureCleanStartEmitsEveryPicture() throws {
        let data = try TestStreams.fixtureData("a_idr_start.h264")
        let (session, samples) = try run(data, rate: "30")
        XCTAssertFalse(samples.isEmpty)
        XCTAssertEqual(samples.count, session.outcomes.samplesEmitted)
        XCTAssertEqual(session.outcomes.picturesSeen, samples.count,
                       "every fixture picture is supported and selected")
        XCTAssertEqual(session.outcomes.frameNumDiscontinuitiesObserved, 0)
        XCTAssertTrue(samples[0].isSync, "the first picture is the IDR")
        assertAccounting(session.outcomes)
    }

    // Fixture b: no IDR anywhere — no output, need for sync signalled.
    func testFixtureWithoutIDRProducesNoOutput() throws {
        let data = try TestStreams.fixtureData("b_mid_gop_no_idr.h264")
        let (session, samples) = try run(data, rate: "30")
        XCTAssertTrue(samples.isEmpty, "no dependent output before sync")
        XCTAssertFalse(session.outcomes.syncEstablished)
        XCTAssertEqual(session.outcomes.samplesEmitted, 0)
        XCTAssertEqual(session.outcomes.leadInPicturesExcluded,
                       session.outcomes.picturesSeen)
        assertAccounting(session.outcomes)
    }

    // Fixture c: a delayed IDR — the pictures before it are the excluded lead-in,
    // output starts at the IDR.
    func testFixtureDelayedIDROutputsFromTheIDR() throws {
        let data = try TestStreams.fixtureData("c_delayed_idr.h264")
        let (session, samples) = try run(data, rate: "30")
        XCTAssertFalse(samples.isEmpty)
        XCTAssertTrue(samples[0].isSync, "output starts at the first eligible IDR")
        XCTAssertEqual(samples.first!.pictureID,
                       session.outcomes.leadInPicturesExcluded,
                       "picture ids show the excluded lead-in as a visible offset")
        XCTAssertEqual(session.outcomes.leadInPicturesExcluded,
                       session.outcomes.picturesSeen - samples.count)
        assertAccounting(session.outcomes)
    }

    // Fixture e: no parameter sets at all — pre-sync exclusion, zero output.
    func testFixtureWithoutParameterSetsProducesNoOutput() throws {
        let data = try TestStreams.fixtureData("e_missing_params.h264")
        let (session, samples) = try run(data, rate: "30")
        XCTAssertTrue(samples.isEmpty)
        XCTAssertEqual(session.outcomes.preSyncPicturesExcluded,
                       session.outcomes.picturesSeen)
        XCTAssertFalse(session.outcomes.syncEstablished)
        assertAccounting(session.outcomes)
    }

    // Fixture g: a missing reference picture in the middle — an observed
    // discontinuity (gap-forbidden syntax), output withheld until a sync that
    // never comes again: no dependent pictures after the loss.
    func testFixtureMissingReferenceStopsOutputAfterTheObservedLoss() throws {
        let data = try TestStreams.fixtureData("g_missing_reference.h264")
        let (session, samples) = try run(data, rate: "30")
        XCTAssertGreaterThan(session.outcomes.frameNumDiscontinuitiesObserved, 0,
                             "the injected loss is observed as a frame_num jump")
        XCTAssertGreaterThan(session.outcomes.preSyncPicturesExcluded, 0,
                             "dependent pictures after the loss are withheld")
        XCTAssertEqual(session.outcomes.samplesEmitted, samples.count)
        assertAccounting(session.outcomes)
    }

    // Fixture h: 180 frames with an explicit 60 — a three-second sample timeline.
    func testFixture180FramesAt60MakeAThreeSecondTimeline() throws {
        let data = try TestStreams.fixtureData("h_60fps_180.h264")
        let (session, samples) = try run(data, rate: "60")
        XCTAssertEqual(samples.count, 180, "the fixture declares 180 pictures")
        let last = samples[179]
        let pts = CMSampleBufferGetPresentationTimeStamp(last.sample)
        XCTAssertEqual(pts.value, 179)
        XCTAssertEqual(pts.timescale, 60)
        let timeline = CMTimeAdd(pts, CMSampleBufferGetDuration(last.sample))
        XCTAssertEqual(timeline.value, 180, "180/60 = 3 seconds exactly")
        XCTAssertEqual(timeline.timescale, 60)
        assertAccounting(session.outcomes)
    }

    // Fixture i: recurring IDRs with repeated identical parameter sets — output
    // continues across every reset, nothing is rejected as a change.
    func testFixtureRecurringIDRsWithIdenticalSetsOutputEverything() throws {
        let data = try TestStreams.fixtureData("i_periodic_idr.h264")
        let (session, samples) = try run(data, rate: "30")
        XCTAssertFalse(samples.isEmpty)
        XCTAssertEqual(samples.count, session.outcomes.picturesSeen,
                       "recurring IDRs and repeated identical sets are fine")
        XCTAssertEqual(session.outcomes.unsupportedParameterSetChangePictures, 0)
        XCTAssertEqual(session.outcomes.frameNumDiscontinuitiesObserved, 0)
        XCTAssertGreaterThanOrEqual(samples.filter { $0.isSync }.count, 2)
        assertAccounting(session.outcomes)
    }
}
