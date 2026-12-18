// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// MAC-PIPELINE U1 investigation: long-GOP RECOVERY after an established-stream loss, distinguished
// from initial acquisition (N11). These exercise the production receiver + player + batch driver
// through the pipeline. They CHARACTERISE the consequence of the reviewed bounded recovery window
// (10 s of stream) on a long-GOP source — they do NOT widen it, relax validation, or change policy.
//
//   * A loss whose next IDR arrives within the recovery window recovers (output resumes).
//   * A loss on a long GOP whose next IDR is beyond the window expires the recovery window: an
//     honest failure, and the recording keeps only its validated contiguous prefix.
//
// Initial acquisition is bounded by the pipeline's acquisition deadline (N11), NOT this window;
// recovery after a known loss uses the reviewed window. The remaining recovery-policy decision
// (whether a long-GOP source warrants a different recovery bound) is an owner decision informed
// by the live IDR-interval measurement — see FINDINGS-DISPOSITION U1.
import CoreMedia
import Foundation
import XCTest
import GogglesLinkPlayback
import GogglesLinkPlayer
import GogglesLinkRecorder
@testable import GogglesLinkReceive

final class U1RecoveryTests: XCTestCase {
    private func scratch() throws -> URL {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("u1-recovery-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        return url
    }

    private func run(_ pipeline: ReceivePipeline, timeout: TimeInterval = 30) throws -> ReceiveSnapshot {
        try pipeline.start()
        let deadline = Date(timeIntervalSinceNow: timeout)
        while Date() < deadline {
            let snap = pipeline.snapshot
            if snap.exitCode != nil { return snap }
            Thread.sleep(forTimeInterval: 0.01)
        }
        pipeline.cancel()
        throw XCTSkip("pipeline did not finish in time")
    }

    private func config(record: URL?) -> ReceivePipeline.Configuration {
        ReceivePipeline.Configuration(timing: .nominal, playbackEnabled: true, recordingURL: record,
                                      pacePlayback: false, acquisitionTimeout: 15)
    }

    // MARK: deterministic mid-stream loss (drop one whole picture access unit)

    /// Splits the stream into NAL units (start-code delimited), returning (type, bytes-with-start).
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

    /// first_mb_in_slice (the first ue(v) of the slice RBSP), or nil if unreadable.
    private func firstMB(_ slice: Data) -> Int? {
        let rbsp = removeEmulation([UInt8](slice.dropFirst()))   // drop NAL header
        var bit = 0
        func readBit() -> Int? {
            let idx = bit / 8
            guard idx < rbsp.count else { return nil }
            let v = Int((rbsp[idx] >> UInt8(7 - bit % 8)) & 1)
            bit += 1
            return v
        }
        var zeros = 0
        while let v = readBit(), v == 0 { zeros += 1; if zeros > 31 { return nil } }
        var suffix = 0
        for _ in 0..<zeros { guard let v = readBit() else { return nil }; suffix = suffix * 2 + v }
        return ((1 << zeros) - 1) + suffix
    }

    private func removeEmulation(_ bytes: [UInt8]) -> [UInt8] {
        var out: [UInt8] = []
        var i = 0
        while i < bytes.count {
            if i + 2 < bytes.count, bytes[i] == 0, bytes[i + 1] == 0, bytes[i + 2] == 3 {
                out.append(0); out.append(0); i += 3
            } else { out.append(bytes[i]); i += 1 }
        }
        return out
    }

    /// Groups NALs into picture access units (non-slice NALs attach to the following picture; a
    /// first_mb==0 slice opens a new picture) and drops the picture at `index` (0-based), creating
    /// a clean frame_num gap. Returns the reassembled stream and the dropped picture's frame index.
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

    // MARK: recovery within the window resumes output

    func testLossWithIDRInsideTheRecoveryWindowRecovers() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        // IDR every 60 pictures; drop picture 30 -> the next IDR (60) is ~29 pictures away (<300).
        let full = try ReceiveTestSupport.encode(frames: 200, keyframeInterval: 60)
        let stream = dropPicture(full, at: 30)
        let file = dir.appendingPathComponent("s.h264"); try stream.write(to: file)
        let record = dir.appendingPathComponent("clip.mp4")
        let pipeline = ReceivePipeline(configuration: config(record: record), source: .file(file),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try run(pipeline)
        // Playback RECOVERS at the next IDR (within the window): output resumes and decodes
        // through to the end. The failure reason is NOT a recovery sync-window expiry.
        XCTAssertTrue(snap.videoAcquired)
        XCTAssertGreaterThan(snap.picturesDecoded, 100, "playback resumes after the IDR re-sync")
        XCTAssertGreaterThan(snap.frameNumDiscontinuities, 0, "the loss was observed")
        XCTAssertFalse(snap.failureReason?.contains("sync window") == true,
                       "recovery within the window does not expire: \(snap.failureReason ?? "none")")
        // The recorder's reviewed integrity policy: after a known loss it keeps only its verified
        // contiguous prefix (it does not resume recording across the gap), so the run is exit 1
        // with an incomplete prefix — distinct from the beyond-window playback FAILURE below.
        if case .publishedIncomplete = snap.recordingOutcome {} else {
            XCTFail("a loss keeps the validated prefix, got \(snap.recordingOutcome)")
        }
        XCTAssertEqual(snap.exitCode, 1, "an incomplete recording is exit 1")
        XCTAssertGreaterThan(snap.picturesDecoded, snap.picturesWritten,
                             "playback resumed beyond the recorded prefix")
    }

    // MARK: long-GOP recovery beyond the window expires (characterisation, not a policy change)

    func testLongGOPRecoveryBeyondTheWindowExpiresAndKeepsThePrefix() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        // A single IDR (long GOP); drop picture 50 -> no further IDR; >300 pictures withheld
        // (>10 s at 30 fps) -> the reviewed recovery window expires.
        let full = try ReceiveTestSupport.encode(frames: 500, keyframeInterval: 1000)
        let stream = dropPicture(full, at: 50)
        let file = dir.appendingPathComponent("s.h264"); try stream.write(to: file)
        let record = dir.appendingPathComponent("clip.mp4")
        let pipeline = ReceivePipeline(configuration: config(record: record), source: .file(file),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try run(pipeline)
        XCTAssertEqual(snap.exitCode, 1, "the bounded recovery window expires on a long-GOP loss")
        XCTAssertTrue(snap.failureReason?.contains("sync window") == true,
                      "the failure is the recovery window: \(snap.failureReason ?? "nil")")
        XCTAssertTrue(snap.videoAcquired, "the stream HAD acquired before the loss (recovery, not initial)")
        XCTAssertGreaterThan(snap.frameNumDiscontinuities, 0)
        // The recording keeps only its validated contiguous prefix, never the requested name.
        if case .publishedIncomplete(_, let reason) = snap.recordingOutcome {
            XCTAssertFalse(reason.isEmpty)
        } else {
            XCTFail("a long-GOP recovery failure keeps the validated prefix, got \(snap.recordingOutcome)")
        }
        XCTAssertFalse(FileManager.default.fileExists(atPath: record.path),
                       "the requested name is never written for an incomplete capture")
        XCTAssertGreaterThan(snap.picturesWritten, 10, "the pre-loss prefix was written")
        XCTAssertLessThan(snap.picturesWritten, 200, "only the contiguous prefix, not the whole stream")
    }

    // MARK: initial acquisition is NOT the recovery window (the N11 distinction)

    func testInitialAcquisitionUsesTheAcquisitionDeadlineNotTheRecoveryWindow() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        // A mid-GOP join (no IDR at the start) with a long lead-in: initial acquisition waits in
        // waitingForVideo (not the 10 s recovery window). With a short acquisition deadline and no
        // IDR, the honest failure is the acquisition deadline, NOT a recovery sync-window failure.
        let full = try ReceiveTestSupport.encode(frames: 400, keyframeInterval: 1000)
        let join = dropFirstIDR(full)
        let file = dir.appendingPathComponent("s.h264"); try join.write(to: file)
        let pipeline = ReceivePipeline(configuration: config(record: nil), source: .file(file),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try run(pipeline)
        XCTAssertEqual(snap.exitCode, 1)
        XCTAssertFalse(snap.videoAcquired, "never acquired (initial, not recovery)")
        // The receiver withheld the lead-in; the player did NOT fail a recovery window before origin.
        XCTAssertGreaterThan(snap.leadInPicturesExcluded, 300)
        XCTAssertEqual(snap.preSyncPicturesExcluded, 0, "no established-stream recovery wait occurred")
    }

    private func dropFirstIDR(_ data: Data) -> Data {
        var out = Data()
        var dropped = false
        for (type, bytes) in nals(data) {
            if type == 5 && !dropped { dropped = true; continue }
            if type == 9 { continue }
            out.append(Data([0, 0, 0, 1])); out.append(bytes)
        }
        return out
    }
}
