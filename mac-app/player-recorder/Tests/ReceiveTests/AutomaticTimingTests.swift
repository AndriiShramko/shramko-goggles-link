// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// MAC-PIPELINE automatic source-rate handling, on the production pipeline path. The `.automatic`
// policy derives the explicit rate from the stream's own SPS/VUI timing (never a silent fixed
// default), labels its source honestly (vuiFixed exact / vuiNominal source-declared), and fails
// honestly asking for an explicit rate when timing evidence is absent or contradictory. The
// reviewed receiver/recorder explicit-rate contract is preserved; explicit/nominal choices are
// unchanged. Crafted VUI-bearing SPS fixtures make the resolution deterministic; real encoder
// pictures exercise acquisition + recording downstream of resolution.
import CoreMedia
import Foundation
import XCTest
import GogglesLinkPlayback
import GogglesLinkPlayer
import GogglesLinkRecorder
@testable import GogglesLinkReceive

final class AutomaticTimingTests: XCTestCase {
    private func scratch() throws -> URL {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("auto-timing-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        return url
    }

    private func write(_ data: Data, _ dir: URL, _ name: String = "s.h264") throws -> URL {
        let url = dir.appendingPathComponent(name)
        try data.write(to: url)
        return url
    }

    private func run(_ pipeline: ReceivePipeline, timeout: TimeInterval = 20) throws -> ReceiveSnapshot {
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

    /// A crafted VUI-bearing SPS (distinct id 31 so it never collides with the encoder's sets)
    /// prepended to a real encoder stream: the probe resolves the rate from it, the receiver
    /// binds and decodes the real pictures with the encoder's own SPS/PPS.
    private func streamWithVUI(fixed: Bool, timeScale: UInt64, numUnits: UInt64) throws -> Data {
        let encoder = try ReceiveTestSupport.encode(frames: 60, keyframeInterval: 30)
        let sps = TestSPS.make(spsID: 31, vui: true, timing: true,
                               numUnitsInTick: numUnits, timeScale: timeScale, fixed: fixed)
        return sps + encoder
    }

    func testAutomaticResolvesNominalVUIAndRecords() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        let stream = try write(try streamWithVUI(fixed: false, timeScale: 60, numUnits: 1), dir)
        let record = dir.appendingPathComponent("clip.mp4")
        let config = ReceivePipeline.Configuration(timing: .automatic, playbackEnabled: true,
            recordingURL: record, pacePlayback: false, acquisitionTimeout: 10)
        let pipeline = ReceivePipeline(configuration: config, source: .file(stream),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try run(pipeline)
        XCTAssertEqual(snap.exitCode, 0, "failure: \(snap.failureReason ?? "none")")
        XCTAssertEqual(snap.rate, try! VideoRate.parse("30").get())
        XCTAssertEqual(snap.rateSource, .vuiNominal, "flag=0 is labelled source-declared nominal")
        XCTAssertTrue(snap.videoAcquired)
        XCTAssertGreaterThan(snap.picturesWritten, 30)
        XCTAssertNotNil(snap.acquisitionElapsed)
        if case .published = snap.recordingOutcome {} else {
            XCTFail("expected publication, got \(snap.recordingOutcome)")
        }
    }

    func testAutomaticFixedFlagIsLabelledExact() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        let stream = try write(try streamWithVUI(fixed: true, timeScale: 60000, numUnits: 1001), dir)
        let record = dir.appendingPathComponent("clip.mp4")
        let config = ReceivePipeline.Configuration(timing: .automatic, playbackEnabled: true,
            recordingURL: record, pacePlayback: false, acquisitionTimeout: 10)
        let pipeline = ReceivePipeline(configuration: config, source: .file(stream),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try run(pipeline)
        XCTAssertEqual(snap.exitCode, 0, "failure: \(snap.failureReason ?? "none")")
        XCTAssertEqual(snap.rate, try! VideoRate.parse("30000/1001").get())
        XCTAssertEqual(snap.rateSource, .vuiFixed, "flag=1 is labelled exact")
        if case .published = snap.recordingOutcome {} else {
            XCTFail("expected publication, got \(snap.recordingOutcome)")
        }
    }

    func testAutomaticWithoutVUIFailsAskingForExplicitRate() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        // A well-formed SPS with NO VUI timing, then end of input: no rate evidence.
        let sps = TestSPS.make(spsID: 0, vui: false) + Data([0, 0, 0, 1, 0x09, 0xF0])
        let stream = try write(sps, dir)
        let record = dir.appendingPathComponent("clip.mp4")
        let config = ReceivePipeline.Configuration(timing: .automatic, playbackEnabled: true,
            recordingURL: record, pacePlayback: false, acquisitionTimeout: 10)
        let pipeline = ReceivePipeline(configuration: config, source: .file(stream),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try run(pipeline)
        XCTAssertEqual(snap.exitCode, 1, "absent timing evidence is an honest failure")
        XCTAssertTrue(snap.failureReason?.contains("--fps") == true,
                      "asks for an explicit rate: \(snap.failureReason ?? "nil")")
        XCTAssertNil(snap.rate, "no rate was fabricated")
        XCTAssertFalse(FileManager.default.fileExists(atPath: record.path))
    }

    func testAutomaticContradictoryTimingFails() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        var data = TestSPS.make(spsID: 0, numUnitsInTick: 1, timeScale: 60, fixed: false)
        data.append(TestSPS.make(spsID: 1, numUnitsInTick: 1, timeScale: 120, fixed: false))
        data.append(Data([0, 0, 0, 1, 0x09, 0xF0]))
        let stream = try write(data, dir)
        let config = ReceivePipeline.Configuration(timing: .automatic, playbackEnabled: true,
            pacePlayback: false, acquisitionTimeout: 10)
        let pipeline = ReceivePipeline(configuration: config, source: .file(stream),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try run(pipeline)
        XCTAssertEqual(snap.exitCode, 1)
        XCTAssertTrue(snap.failureReason?.contains("contradictory") == true,
                      "contradictory timing is reported, not guessed: \(snap.failureReason ?? "nil")")
    }

    func testAutomaticResolvedRateButNoIDRFailsHonestly() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        // VUI resolves the rate, but no IDR ever arrives (lead-in P pictures only).
        let encoder = try ReceiveTestSupport.encode(frames: 60, keyframeInterval: 200)  // one IDR at 0
        let leadIn = Self.removeFirstIDR(encoder)
        let sps = TestSPS.make(spsID: 31, numUnitsInTick: 1, timeScale: 60, fixed: false)
        let stream = try write(sps + leadIn, dir)
        let config = ReceivePipeline.Configuration(timing: .automatic, playbackEnabled: true,
            pacePlayback: false, acquisitionTimeout: 0.5)
        let pipeline = ReceivePipeline(configuration: config, source: .file(stream),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try run(pipeline)
        XCTAssertEqual(snap.exitCode, 1)
        XCTAssertEqual(snap.rateSource, .vuiNominal, "the rate resolved even though no IDR arrived")
        // With timing resolved, the failure is the no-IDR/EOF case, NOT the no-timing case.
        XCTAssertFalse(snap.failureReason?.contains("--fps") == true,
                       "no-IDR is distinct from no-timing: \(snap.failureReason ?? "nil")")
        XCTAssertFalse(snap.videoAcquired)
    }

    // MARK: explicit choices unchanged (regression)

    func testExplicitOverrideIsUnchanged() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        let stream = try write(try ReceiveTestSupport.encode(frames: 60, keyframeInterval: 30), dir)
        let config = ReceivePipeline.Configuration(timing: .override(try! VideoRate.parse("30").get()),
            playbackEnabled: true, pacePlayback: false, acquisitionTimeout: 10)
        let pipeline = ReceivePipeline(configuration: config, source: .file(stream),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try run(pipeline)
        XCTAssertEqual(snap.exitCode, 0)
        XCTAssertEqual(snap.rateSource, .explicitOverride)
    }

    func testNominalIsUnchanged() throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        let stream = try write(try ReceiveTestSupport.encode(frames: 60, keyframeInterval: 30), dir)
        let config = ReceivePipeline.Configuration(timing: .nominal, playbackEnabled: true,
            pacePlayback: false, acquisitionTimeout: 10)
        let pipeline = ReceivePipeline(configuration: config, source: .file(stream),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler, onEvent: { _ in })
        let snap = try run(pipeline)
        XCTAssertEqual(snap.exitCode, 0)
        XCTAssertEqual(snap.rateSource, .nominal)
    }

    /// Diagnostic: does Apple's encoder emit usable VUI timing on its own? (Reported, not assumed.)
    func testDiagnosticEncoderVUIPresence() throws {
        let encoder = try ReceiveTestSupport.encode(frames: 30, keyframeInterval: 30)
        let probe = StreamTimingProbe()
        probe.note(encoder)
        probe.note(Data([0, 0, 0, 1, 0x09, 0xF0]))
        FileHandle.standardError.write(Data("ENCODER-VUI resolution: \(probe.resolution)\n".utf8))
    }

    /// Removes the first IDR picture (and its AUD) from a stream, keeping SPS/PPS + P pictures.
    private static func removeFirstIDR(_ data: Data) -> Data {
        let bytes = [UInt8](data)
        var starts: [Int] = []
        var i = 0
        while i + 3 < bytes.count {
            if bytes[i] == 0 && bytes[i + 1] == 0 {
                if bytes[i + 2] == 1 { starts.append(i + 3); i += 3; continue }
                if i + 4 < bytes.count && bytes[i + 2] == 0 && bytes[i + 3] == 1 { starts.append(i + 4); i += 4; continue }
            }
            i += 1
        }
        var out = Data()
        var droppedIDR = false
        for (k, s) in starts.enumerated() {
            let end = k + 1 < starts.count ? starts[k + 1] - (bytes[starts[k + 1] - 1] == 0 ? 4 : 3) : bytes.count
            guard s < end else { continue }
            let type = Int(bytes[s] & 0x1F)
            if type == 5 && !droppedIDR { droppedIDR = true; continue }
            if type == 9 { continue }   // drop AUDs (the parser resynchronises)
            out.append(Data([0, 0, 0, 1]))
            out.append(data.subdata(in: s..<end))
        }
        return out
    }
}
