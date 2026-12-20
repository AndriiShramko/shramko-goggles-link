// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The recovery window's baseline after acquisition.
//
// Where the recovery wait starts when acquisition and a later loss arrive in
// the same read batch.
//
// Deterministic and offline: a real VideoToolbox-encoded stream, the real receiver, player
// and AVAssetWriter, and a fake bridge process that speaks the documented channel
// contract. No hardware, no network, no libusb.
import AVFoundation
import CoreMedia
import Foundation
import XCTest
import GogglesLinkPlayback
import GogglesLinkPlayer
import GogglesLinkRecorder
@testable import GogglesLinkReceive

// MARK: - the recovery window after acquisition inside one batch

final class RecoveryWindowAccountingTests: XCTestCase {
    /// A loss that begins in the same read batch that established the acquisition must start
    /// its own recovery wait at the withheld count *at the origin*, not at the batch end. With
    /// the batch-end count the whole withheld run was absorbed into the baseline, the window
    /// could never advance, and a long-GOP loss only surfaced at EOF as "the stream ended
    /// while the decoder was still waiting for a validated IDR" — the 10 s window
    /// never expired. Whether that happened depended on how the read was chunked, which is the
    /// intermittent failure.
    func testLossAfterAcquisitionInTheSameBatchExpiresTheRecoveryWindow() throws {
        // 500 pictures, one IDR, picture 50 removed: the loss is ~450 withheld pictures
        // (15 s at 30 fps) with no following IDR.
        let full = try ReceiveTestSupport.encode(frames: 500, keyframeInterval: 1000)
        let stream = dropPicture(full, at: 50)
        let rate = try VideoRate.parse("30").get()
        let session = ReceiveSession(rate: rate)
        let player = StreamPlayer(display: HeadlessDisplaySink(),
                                  scheduler: StreamPlayer.inlineScheduler)
        player.start()
        let driver = PlaybackBatchDriver(player: player, rate: rate, managesAcquisition: true)
        driver.beginJoin()
        // ONE batch: acquisition and the loss arrive together.
        let samples = try session.feed(stream)
        XCTAssertTrue(session.outcomes.syncEstablished, "the origin IDR was eligible")
        XCTAssertTrue(session.outcomes.syncRequired, "the frame_num loss requires a new IDR")
        XCTAssertGreaterThan(session.outcomes.withheldPictures, 300,
                             "the withheld run alone exceeds the 10 s window at 30 fps")
        let handled = driver.handleBatch(samples, outcomes: session.outcomes,
                                         play: { player.ingest($0) })
        let stats = player.stats
        XCTAssertFalse(handled, "the recovery window expires inside the acquisition batch")
        XCTAssertTrue(stats.syncWindowExhausted,
                      "the failure is the recovery window, not a silent wait: \(player.phase)")
        XCTAssertTrue(stats.syncWindowReason?.contains("sync window") == true,
                      "reason: \(stats.syncWindowReason ?? "nil")")
        player.stop()
    }

    /// The same shape with the loss *after* the window's own picture count but inside one
    /// batch of a stream whose next IDR arrives within the window must recover, not fail:
    /// the correction changes the baseline, never the policy.
    func testLossInsideTheWindowStillRecoversInOneBatch() throws {
        let full = try ReceiveTestSupport.encode(frames: 200, keyframeInterval: 60)
        let stream = dropPicture(full, at: 30)          // next IDR at 60: ~29 pictures
        let rate = try VideoRate.parse("30").get()
        let session = ReceiveSession(rate: rate)
        let player = StreamPlayer(display: HeadlessDisplaySink(),
                                  scheduler: StreamPlayer.inlineScheduler)
        player.start()
        let driver = PlaybackBatchDriver(player: player, rate: rate, managesAcquisition: true)
        driver.beginJoin()
        let samples = try session.feed(stream)
        let handled = driver.handleBatch(samples, outcomes: session.outcomes,
                                         play: { player.ingest($0) })
        XCTAssertTrue(handled, "a loss that recovers inside one batch does not fail the run")
        XCTAssertFalse(player.stats.syncWindowExhausted)
        XCTAssertGreaterThan(player.stats.picturesDecoded, 100, "output resumed at the next IDR")
        player.stop()
    }

    /// A loss whose recovery IDR arrives **inside the acquisition batch** is enforced by
    /// the player's picture-id hole detection (`Player.ingest` -> `beginObservedLoss`), not by
    /// the batch-driver baseline. This pins it as a regression so the enforcement cannot be lost.
    func testLateRecoveryInsideTheAcquisitionBatchExpiresTheWindow() throws {
        // 800 pictures, IDRs at 0 and 400 (keyframeInterval 400). Removing ONLY picture 1 gives
        // a detectable frame_num jump at picture 2: the receiver withholds 2...399 (they still
        // reach selection, so they take picture ids) and resumes at the IDR at 400 — all inside
        // ONE batch. The player therefore sees ids 0 then 399: a 398-picture hole, which its own
        // detection must charge to the window.
        let full = try ReceiveTestSupport.encode(frames: 800, keyframeInterval: 400)
        var stream = Data()
        for (index, group) in pictureGroups(full).enumerated() where index != 1 {
            for nal in group { stream.append(Data([0, 0, 0, 1])); stream.append(nal) }
        }
        let rate = try VideoRate.parse("30").get()
        let session = ReceiveSession(rate: rate)
        let player = StreamPlayer(display: HeadlessDisplaySink(),
                                  scheduler: StreamPlayer.inlineScheduler)
        player.start()
        let driver = PlaybackBatchDriver(player: player, rate: rate, managesAcquisition: true)
        driver.beginJoin()
        let samples = try session.feed(stream)          // ONE batch: origin, hole, recovery
        XCTAssertTrue(session.outcomes.syncEstablished, "the origin IDR was eligible")
        XCTAssertEqual(session.outcomes.preSyncPicturesExcluded, 398,
                       "the receiver withheld 2...399 and resumed at the IDR at 400")
        let handled = driver.handleBatch(samples, outcomes: session.outcomes,
                                         play: { player.ingest($0) })
        XCTAssertFalse(handled, "the 399-picture hole exceeds the recovery window")
        XCTAssertTrue(player.stats.syncWindowExhausted,
                      "the player's hole detection enforces the window: \(player.phase)")
        XCTAssertTrue(player.stats.syncWindowReason?.contains("sync window") == true,
                      "reason: \(player.stats.syncWindowReason ?? "nil")")
        player.stop()
    }

    /// Splits a stream into picture access-unit groups (non-slice NALs attach to the next picture).
    private func pictureGroups(_ data: Data) -> [[Data]] {
        var groups: [[Data]] = []
        var pending: [Data] = []
        var current: [Data] = []
        var inPicture = false
        for (type, bytes) in nals(data) {
            if type == 1 || type == 5 {
                let fm = firstMB(bytes) ?? 0
                if fm == 0 {
                    if inPicture { groups.append(current) }
                    current = pending + [bytes]
                    pending = []
                    inPicture = true
                } else {
                    current.append(bytes)
                }
            } else {
                if inPicture { groups.append(current); current = []; inPicture = false }
                pending.append(bytes)
            }
        }
        if inPicture { groups.append(current) }
        return groups
    }

    /// Group NALs into picture access units and drop the picture at `index` (the same shape
    /// `LongGOPRecoveryTests` uses; kept local so this file needs no shared helper).
    private func dropPicture(_ data: Data, at index: Int) -> Data {
        var groups: [[Data]] = []
        var pending: [Data] = []
        var current: [Data] = []
        var inPicture = false
        for (type, bytes) in nals(data) {
            if type == 1 || type == 5 {
                let fm = firstMB(bytes) ?? 0
                if fm == 0 {
                    if inPicture { groups.append(current) }
                    current = pending + [bytes]
                    pending = []
                    inPicture = true
                } else {
                    current.append(bytes)
                }
            } else {
                if inPicture { groups.append(current); current = []; inPicture = false }
                pending.append(bytes)
            }
        }
        if inPicture { groups.append(current) }
        groups.append(contentsOf: pending.map { [$0] })
        var out = Data()
        for (i, group) in groups.enumerated() where i != index {
            for nal in group { out.append(Data([0, 0, 0, 1])); out.append(nal) }
        }
        return out
    }

    private func nals(_ data: Data) -> [(type: Int, bytes: Data)] {
        let b = [UInt8](data)
        var starts: [Int] = []
        var i = 0
        while i + 3 < b.count {
            if b[i] == 0 && b[i + 1] == 0 {
                if b[i + 2] == 1 { starts.append(i + 3); i += 3; continue }
                if i + 4 < b.count && b[i + 2] == 0 && b[i + 3] == 1 { starts.append(i + 4); i += 4; continue }
            }
            i += 1
        }
        var out: [(Int, Data)] = []
        for (k, s) in starts.enumerated() {
            let end = k + 1 < starts.count ? starts[k + 1] - (b[starts[k + 1] - 1] == 0 ? 4 : 3) : b.count
            guard s < end else { continue }
            out.append((Int(b[s] & 0x1F), data.subdata(in: s..<end)))
        }
        return out
    }

    private func firstMB(_ slice: Data) -> Int? {
        var bytes: [UInt8] = []
        let input = [UInt8](slice.dropFirst())
        var i = 0
        while i < input.count {
            if i + 2 < input.count, input[i] == 0, input[i + 1] == 0, input[i + 2] == 3 {
                bytes.append(0); bytes.append(0); i += 3
            } else { bytes.append(input[i]); i += 1 }
        }
        var bit = 0
        func readBit() -> Int? {
            let idx = bit / 8
            guard idx < bytes.count else { return nil }
            let v = Int((bytes[idx] >> UInt8(7 - bit % 8)) & 1)
            bit += 1
            return v
        }
        var zeros = 0
        while let v = readBit(), v == 0 { zeros += 1; if zeros > 31 { return nil } }
        var suffix = 0
        for _ in 0..<zeros { guard let v = readBit() else { return nil }; suffix = suffix * 2 + v }
        return ((1 << zeros) - 1) + suffix
    }
}
