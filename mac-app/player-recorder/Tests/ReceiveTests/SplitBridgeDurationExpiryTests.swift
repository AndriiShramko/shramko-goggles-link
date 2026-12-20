// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The unconfirmed final picture on the production path, reproduced through the production
// bridge and CLI using simulated RNDIS transport:
// ordered, intact 256-byte datagram parts formed complete transport units, but the final unit
// ended inside a video slice; at duration expiry the recording was published as verified with
// 25 pictures while strict decoding failed (only 24 matched the reference). The aligned
// 11-unit control decoded cleanly.
//
// This test runs the same production path: the real gl_usb_bridge.py (the production bridge,
// unmodified) over Harness/rndis_sim.py (the reconstructed simulation that
// Harness/split_bridge.py loads as SIM_SOURCE), supervised by the real gl-receive command with
// a bridge-owned --duration. The simulated device streams the tracked A fixture as ordered
// 256-byte LiveView datagram parts; CASE=split cuts the source mid-picture 25 exactly like the
// boundary harness. Complete transport framing and balanced accounting are never
// equated with complete H.264 picture content: at the expiry the final access unit must be
// confirmed, or the verified contiguous prefix is retained as explicitly incomplete
// (the incomplete-prefix policy) with the withheld picture accounted.
//
// No hardware, no libusb, no network: simulated transport only.
import Foundation
import XCTest
@testable import GogglesLinkReceive

final class SplitBridgeDurationExpiryTests: XCTestCase {
    private final class Token {}

    private var glReceive: URL {
        Bundle(for: Token.self).bundleURL.deletingLastPathComponent()
            .appendingPathComponent("gl-receive")
    }

    /// The repository root, resolved from this source file's position in the tree.
    private var repoRoot: URL {
        URL(fileURLWithPath: #filePath).deletingLastPathComponent()   // ReceiveTests
            .deletingLastPathComponent()                              // Tests
            .deletingLastPathComponent()                              // player-recorder
            .deletingLastPathComponent()                              // mac-app
            .deletingLastPathComponent()                              // repository root
    }

    private var harness: URL {
        URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .appendingPathComponent("Harness")
    }

    private var fixture: URL {
        URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("GogglesLinkPlaybackTests/Fixtures/a_idr_start.h264")
    }

    private var scratches: [URL] = []

    override func tearDown() {
        defer { super.tearDown() }
        scratches.forEach(TerminalCleanup.removeRig)
        scratches.removeAll()
    }

    func testCleanupIgnoresStaleSimulationPID() throws {
        let dir = try ReceiveTestSupport.scratch("split-stale")
        // An owned but unrelated Python child, with no rig path in its argument list.
        let other = Process()
        let input = Pipe()
        other.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        other.arguments = ["-c", "import sys; sys.stdin.read()"]
        other.standardInput = input
        try other.run()
        defer {
            try? input.fileHandleForWriting.close()
            let deadline = DispatchTime.now() + 5
            while other.isRunning && DispatchTime.now() < deadline { Thread.sleep(forTimeInterval: 0.01) }
            TerminalCleanup.settleOwned(other)
            if !other.isRunning {
                XCTAssertEqual(other.terminationReason, .exit)
                XCTAssertEqual(other.terminationStatus, 0)
            }
        }
        try Data(String(other.processIdentifier).utf8).write(to: dir.appendingPathComponent("pid"))
        TerminalCleanup.removeRig(dir)
        XCTAssertTrue(other.isRunning)
        XCTAssertFalse(FileManager.default.fileExists(atPath: dir.path))
        XCTAssertNotNil(TerminalCleanup.strayProblem(pattern: "[", bound: 0))
    }

    private struct Run {
        let status: Int32
        let snapshot: [String: Any]
        let dir: URL
    }

    /// Runs the production bridge + CLI to duration expiry over the simulated transport.
    private func runCLI(case name: String) throws -> Run {
        guard FileManager.default.isExecutableFile(atPath: glReceive.path) else {
            throw XCTSkip("gl-receive executable not built beside the XCTest bundle")
        }
        let dir = try ReceiveTestSupport.scratch("split-cli-\(name)")
        scratches.append(dir)
        let script = dir.appendingPathComponent("split_bridge.py")
        try FileManager.default.copyItem(at: harness.appendingPathComponent("split_bridge.py"), to: script)
        let record = dir.appendingPathComponent("\(name).mp4")
        let stdout = dir.appendingPathComponent("cli-events.jsonl")
        FileManager.default.createFile(atPath: stdout.path, contents: Data())
        let outHandle = try FileHandle(forWritingTo: stdout)

        defer { try? outHandle.close() }
        let process = Process()
        process.executableURL = glReceive
        process.arguments = [
            "--usb", "--bus", "1", "--port-path", "1",
            "--python", "/usr/bin/python3",
            "--bridge", script.path,
            "--nominal", "--no-playback", "--no-pace",
            "--record", record.path, "--duration", "1.0",
        ]
        var environment = ProcessInfo.processInfo.environment
        environment["SIM_SOURCE"] = harness.appendingPathComponent("rndis_sim.py").path
        environment["GL_SIM_FIXTURE"] = fixture.path
        environment["GL_SIM_CTRL"] = dir.path
        environment["GL_REPO_ROOT"] = repoRoot.path
        environment["CASE"] = name
        process.environment = environment
        process.standardOutput = outHandle
        process.standardError = FileHandle.nullDevice
        process.standardInput = FileHandle.nullDevice
        try process.run()

        let deadline = Date(timeIntervalSinceNow: 60)
        while process.isRunning, Date() < deadline { Thread.sleep(forTimeInterval: 0.02) }
        if process.isRunning {
            TerminalCleanup.settleOwned(process)
            throw ReceiveTestSupport.RunError.timedOut
        }
        process.waitUntilExit()

        // The last snapshot line is the terminal one (the exit event follows it).
        let lines = ((try? String(contentsOf: stdout, encoding: .utf8)) ?? "")
            .split(separator: "\n")
        var snapshot: [String: Any] = [:]
        for line in lines {
            guard let data = line.data(using: .utf8),
                  let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  object["event"] as? String == "snapshot" else { continue }
            snapshot = object
        }
        XCTAssertFalse(snapshot.isEmpty, "the CLI reported its terminal snapshot")
        return Run(status: process.terminationStatus, snapshot: snapshot, dir: dir)
    }

    private func assertRetainedPrefix(_ run: Run, pictures: Int, name: String) throws {
        XCTAssertEqual(run.status, 1,
                       "\(name): an unconfirmed final picture is never a complete success")
        let recording = try XCTUnwrap(run.snapshot["recording"] as? [String: Any], name)
        XCTAssertEqual(recording["outcome"] as? String, "incomplete",
                       "\(name): the verified contiguous prefix is retained as incomplete")
        let path = try XCTUnwrap(recording["path"] as? String, name)
        XCTAssertTrue(path.contains(".incomplete-"), path)
        XCTAssertTrue(FileManager.default.fileExists(atPath: path))
        let reason = recording["reason"] as? String ?? ""
        XCTAssertTrue(reason.contains("unconfirmed"), "\(name): a truthful reason: \(reason)")
        XCTAssertEqual(run.snapshot["written"] as? Int, pictures, name)
        XCTAssertEqual(run.snapshot["recordingCutoffWithheldPictures"] as? Int, 1,
                       "\(name): the unconfirmed final picture is withheld and accounted")
        XCTAssertEqual(run.snapshot["recordingIntegrity"] as? String, "verified",
                       "\(name): the prefix itself carries no transport loss")
        XCTAssertEqual(run.snapshot["recordingIntervalEnd"] as? String, "duration", name)
        XCTAssertEqual(run.snapshot["bridgeEndReason"] as? String, "duration", name)
        XCTAssertEqual(run.snapshot["bridgeExitCode"] as? Int, 0,
                       "\(name): the production bridge completed positively — and that "
                       + "positive close is not picture-completeness evidence")
        XCTAssertNil(run.snapshot["pictureAccountingMismatch"] as? String, name)
        let requested = run.dir.appendingPathComponent("\(name).mp4")
        XCTAssertFalse(FileManager.default.fileExists(atPath: requested.path),
                       "\(name): never published under the requested name")
        // The media evidence: strict decode + per-frame reference comparison.
        guard let evidence = try TerminalIntegritySupport.decodeEvidence(URL(fileURLWithPath: path)) else {
            return XCTFail("ffmpeg is not available here: the decoded-frame comparison for "
                + "\(name) could NOT be executed")
        }
        let reference = try XCTUnwrap(TerminalIntegritySupport.referenceFrames())
        XCTAssertTrue(evidence.strictDecodeSucceeded,
                      "\(name): strict decoding must succeed on the retained prefix: "
                      + evidence.errors)
        XCTAssertEqual(evidence.frameMD5s.count, pictures, name)
        XCTAssertEqual(evidence.matchingPrefix(reference), pictures,
                       "\(name): every retained picture matches the reference decode")
    }

    /// The split case on the production path: the source is cut mid-picture 25, the
    /// simulated transport delivers every part in order (6 complete units, zero loss), and the
    /// bridge-owned duration expires. The corrupt final picture must not be published.
    func testSplitDurationExpiryNeverPublishesTheSplitFinalPicture() throws {
        let run = try runCLI(case: "split")
        XCTAssertEqual(run.snapshot["bridgeUnits"] as? Int, 6,
                       "six complete transport units were delivered")
        try assertRetainedPrefix(run, pictures: 24, name: "split")
    }

    /// The aligned duration-expiry control: the whole fixture arrives in 11 aligned units.
    /// Nothing is corrupted, nothing is lost — and still the final picture's end was never
    /// confirmed by a following unit, so exactly one picture is withheld and accounted and
    /// the 47-picture verified prefix is retained as incomplete. Every retained picture must
    /// match the reference decode: the correction never damages intact content.
    func testAlignedDurationExpiryRetainsTheConfirmedPrefixOnly() throws {
        let run = try runCLI(case: "aligned")
        XCTAssertEqual(run.snapshot["bridgeUnits"] as? Int, 11,
                       "eleven aligned transport units were delivered")
        try assertRetainedPrefix(run, pictures: 47, name: "aligned")
    }
}
