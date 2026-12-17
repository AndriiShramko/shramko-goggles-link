// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// F1 regression (MAC-PIPELINE): a permanent mid-stream parameter-set change must not
// end as a healthy run. The receiver rejects every picture after the change and output
// cannot resume in that session; the player must stop feeding, latch an explicit failure
// that survives a later interrupt, report the receiver's exclusion count, and still play
// the samples that were delivered before the change. A restart with identical parameter
// sets is not a change and must play through. These tests fail without the correction.
import CoreMedia
import Foundation
import XCTest
@testable import GogglesLinkPlayback
@testable import GogglesLinkPlayer

final class ParameterSetChangeTests: XCTestCase {
    private let rate = try! VideoRate.parse("30").get()

    // MARK: the receiver's contract on a real parameter-set change

    func testADifferentDimensionStreamIsRejectedAndOutputStops() throws {
        let a = try RealStream.encode(frames: 60, keyframeInterval: 30, width: 160, height: 90)
        let b = try RealStream.encode(frames: 60, keyframeInterval: 30, width: 320, height: 180)
        let session = ReceiveSession(rate: rate)
        let deliveredA = try session.feed(a)
        XCTAssertGreaterThan(deliveredA.count, 0, "the first stream plays")
        _ = try session.feed(b)
        // A different-resolution stream binds different parameter sets: the receiver rejects
        // those pictures as a definite parameter-set change (the F1 trigger). The exact
        // placement of parameter sets in real encoder output varies, so the robust property
        // is that the change is counted, not a per-picture delivery tally.
        XCTAssertGreaterThan(session.outcomes.unsupportedParameterSetChangePictures, 0,
                             "the changed stream is counted as a definite parameter-set rejection")
        XCTAssertEqual(session.outcomes.end, .active,
                       "the receiver leaves the decision to the caller; it does not end the selection")
        XCTAssertFalse(session.outcomes.syncRequired,
                       "a parameter-set change is not a sync wait — the player must not wait for an IDR")
    }

    func testAnIdenticalParameterSetRestartPlaysThrough() throws {
        let a = try RealStream.encode(frames: 60, keyframeInterval: 30, width: 160, height: 90)
        let session = ReceiveSession(rate: rate)
        let first = try session.feed(a)
        let second = try session.feed(a)   // a restart with identical parameter sets
        let tail = try session.finish()
        XCTAssertEqual(first.count + second.count + tail.count, 120,
                       "an identical-sets restart is not a change: 120 of 120 play")
        XCTAssertEqual(session.outcomes.unsupportedParameterSetChangePictures, 0)
        XCTAssertEqual(session.outcomes.end, .endOfStream)
    }

    // MARK: the shared exit gate (reaches the command and the application supervisor)

    func testTheGateReportsTheChangeAsItsOwnFailure() {
        var changed = PlaybackRun.Summary(samplesDelivered: 60, picturesDecoded: 60,
                                          end: .endOfStream)
        changed.parameterSetChangePictures = 58
        let failures = PlaybackRun.failures(changed)
        XCTAssertEqual(failures.count, 1, "the change explains the end; no secondary reason")
        XCTAssertTrue(failures.first?.contains("parameter sets changed") == true)
        XCTAssertTrue(failures.first?.contains("58") == true, "the exclusion count is reported")
        XCTAssertFalse(failures.first?.contains("decoded nothing") == true,
                       "the prototype's secondary accounting flaw must not appear")
    }

    func testALatchedChangeSurvivesALaterInterrupt() {
        var changed = PlaybackRun.Summary(samplesDelivered: 60, picturesDecoded: 60,
                                          end: .aborted(reason: "cancelled"))
        changed.parameterSetChangePictures = 58
        changed.cancelled = true
        let failures = PlaybackRun.failures(changed)
        XCTAssertTrue(failures.contains { $0.contains("parameter sets changed") },
                      "a late interrupt cannot hide the latched material failure")
    }

    func testNoChangeMeansNoFailure() {
        let clean = PlaybackRun.Summary(samplesDelivered: 120, picturesDecoded: 120,
                                        end: .endOfStream)
        XCTAssertTrue(PlaybackRun.failures(clean).isEmpty)
    }

    // MARK: the command's stop-feeding policy plays what was already delivered

    /// Mirrors the command's read loop: feed a batch, play its samples, then stop on a
    /// change. The samples delivered before the change must all be played — the defect
    /// the reviewer flagged in the scratch prototype was stopping before playing them.
    func testSamplesDeliveredBeforeTheChangeAreStillPlayed() throws {
        let a = try RealStream.encode(frames: 60, keyframeInterval: 30, width: 160, height: 90)
        let b = try RealStream.encode(frames: 60, keyframeInterval: 30, width: 320, height: 180)
        let receiver = SerializedReceiveSession(ReceiveSession(rate: rate))
        let sink = TestDisplaySink()
        let player = StreamPlayer(display: sink, scheduler: StreamPlayer.inlineScheduler)
        player.start()
        _ = player.noteSyncRequired(reason: "joining", heldPictures: 0, rate: rate)

        var played = 0
        var stopReason: String?
        // One chunk carrying the tail of A and the head of B: the batch delivers A's
        // last pictures and then observes the change. Both must be handled in order.
        for chunk in [a, b] {
            let samples = try receiver.feed(chunk)
            for sample in samples {
                XCTAssertTrue(player.ingest(sample), "a delivered sample is played")
                played += 1
            }
            let changed = receiver.outcomes.unsupportedParameterSetChangePictures
            if changed > 0 {
                stopReason = "the stream's parameter sets changed: \(changed)"
                break
            }
        }
        XCTAssertEqual(played, 60, "every sample delivered before the change was played")
        XCTAssertNotNil(stopReason)
        let stats = player.stats
        let summary = PlaybackRun.summary(delivered: receiver.deliveredSamples, stats: stats,
                                          end: receiver.outcomes.end, inputFailed: false,
                                          cancelled: false,
                                          parameterSetChangePictures:
                                            receiver.outcomes.unsupportedParameterSetChangePictures)
        XCTAssertEqual(summary.picturesDecoded, 60, "the pre-change pictures decoded")
        XCTAssertFalse(PlaybackRun.failures(summary).isEmpty, "the run is a failure, not exit 0")
        player.stop()
    }

    // MARK: command level (the built gl-player executable)

    private final class Token {}
    private var glPlayer: URL {
        Bundle(for: Token.self).bundleURL.deletingLastPathComponent()
            .appendingPathComponent("gl-player")
    }

    private func runPlayer(_ stream: Data, label: String) throws -> (status: Int32, stdout: String, stderr: String) {
        let dir = FileManager.default.temporaryDirectory
            .appendingPathComponent("f1-\(label)-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: dir) }
        let input = dir.appendingPathComponent("stream.h264")
        try stream.write(to: input)
        guard FileManager.default.isExecutableFile(atPath: glPlayer.path) else {
            XCTFail("gl-player executable not built beside the XCTest bundle: \(glPlayer.path)")
            throw NSError(domain: "ParameterSetChangeTests", code: 1,
                          userInfo: [NSLocalizedDescriptionKey: "missing gl-player at \(glPlayer.path)"])
        }
        let process = Process()
        process.executableURL = glPlayer
        process.arguments = ["play", input.path, "--fps", "30", "--software-fallback"]
        let out = dir.appendingPathComponent("out.log")
        let err = dir.appendingPathComponent("err.log")
        FileManager.default.createFile(atPath: out.path, contents: Data())
        FileManager.default.createFile(atPath: err.path, contents: Data())
        let outHandle = try FileHandle(forWritingTo: out)
        let errHandle = try FileHandle(forWritingTo: err)
        process.standardOutput = outHandle
        process.standardError = errHandle
        process.standardInput = FileHandle.nullDevice
        try process.run()
        process.waitUntilExit()
        try? outHandle.close()
        try? errHandle.close()
        return (process.terminationStatus,
                String(decoding: try Data(contentsOf: out), as: UTF8.self),
                String(decoding: try Data(contentsOf: err), as: UTF8.self))
    }

    func testCommandExitsOneOnAParameterSetChange() throws {
        let a = try RealStream.encode(frames: 60, keyframeInterval: 30, width: 160, height: 90)
        let b = try RealStream.encode(frames: 60, keyframeInterval: 30, width: 320, height: 180)
        let result = try runPlayer(a + b, label: "change")
        XCTAssertEqual(result.status, 1, "a permanent parameter-set change is exit 1, not 0")
        XCTAssertTrue(result.stderr.contains("parameter sets changed"),
                      "the failure reason reaches stderr: \(result.stderr)")
        XCTAssertTrue(result.stdout.contains("parameter-set change"),
                      "the receiver exclusion count is printed in the summary")
    }

    func testCommandPlaysAnIdenticalParameterSetRestart() throws {
        let a = try RealStream.encode(frames: 60, keyframeInterval: 30, width: 160, height: 90)
        let result = try runPlayer(a + a, label: "restart")
        XCTAssertEqual(result.status, 0, "an identical-sets restart plays to a healthy end")
        XCTAssertTrue(result.stdout.contains("120 delivered"), "120 of 120 delivered: \(result.stdout)")
    }
}