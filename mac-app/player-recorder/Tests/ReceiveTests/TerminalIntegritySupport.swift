// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Terminal-integrity harness support. The
// regression material is checked in byte-for-byte under Harness/ (boundary.py, split_bridge.py,
// check_stalls.py, h1/stall-04.json — the SHA-256 of each copy equals the original's);
// `rndis_sim.py` is the reconstructed simulation source split_bridge.py loads (SIM_SOURCE).
//
// boundary.py is the producer: it reads its case name from `<dir>/case` and the
// fixture from `<dir>/raw`, speaks the bridge channel contract (length-prefixed frames on
// stdout, JSON events on stderr) and synchronises with the test through marker files
// (`sent`, `go`, `report`, `done`) and SIGINT. Tests copy it byte-identically into their
// scratch rig — it writes its `whole` marker beside itself, so it must never run from the
// source tree.
//
// Strict decoding and decoded-frame comparison (the media evidence) run through
// ffmpeg when it is available; when it is not, that is reported by name and the affected
// assertions are skipped — never silently passed.
import Foundation
import XCTest
import GogglesLinkPlayback
import GogglesLinkPlayer
@testable import GogglesLinkReceive

enum TerminalIntegritySupport {
    /// The checked-in harness directory, resolved relative to this source file so a moved or
    /// renamed tree fails visibly rather than skipping (the ReceiveTestSupport.fixture pattern).
    static func harnessDirectory() -> URL {
        URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .appendingPathComponent("Harness")
    }

    static func harnessFile(_ name: String) throws -> Data {
        let url = harnessDirectory().appendingPathComponent(name)
        guard FileManager.default.fileExists(atPath: url.path) else {
            throw CocoaError(.fileReadNoSuchFile)
        }
        return try Data(contentsOf: url)
    }

    /// A boundary.py rig: the producer script copied byte-identically into an owned
    /// scratch directory, with its `case` name and `raw` fixture installed beside it.
    struct BoundaryRig {
        let dir: URL
        var script: URL { dir.appendingPathComponent("boundary.py") }
        var record: URL { dir.appendingPathComponent("clip.mp4") }
        func signal(_ name: String) throws {
            try Data().write(to: dir.appendingPathComponent(name))
        }
        func markerExists(_ name: String) -> Bool {
            FileManager.default.fileExists(atPath: dir.appendingPathComponent(name).path)
        }
    }

    static func boundaryRig(tag: String, case name: String,
                            fixture: String = "a_idr_start.h264") throws -> BoundaryRig {
        let dir = try ReceiveTestSupport.scratch("terminal-\(tag)")
        try harnessFile("boundary.py").write(to: dir.appendingPathComponent("boundary.py"))
        try Data(name.utf8).write(to: dir.appendingPathComponent("case"))
        try ReceiveTestSupport.fixture(fixture).write(to: dir.appendingPathComponent("raw"))
        return BoundaryRig(dir: dir)
    }

    /// A rig for the `sequence.py` producer (byte-identical
    /// copy in Harness/): like boundary.py it reads `case` and `raw` beside itself; the
    /// `recovery` case additionally reads the named extra fixture files beside itself.
    struct SequenceRig {
        let dir: URL
        var script: URL { dir.appendingPathComponent("sequence.py") }
        var record: URL { dir.appendingPathComponent("clip.mp4") }
        func signal(_ name: String) throws {
            try Data().write(to: dir.appendingPathComponent(name))
        }
        func markerExists(_ name: String) -> Bool {
            FileManager.default.fileExists(atPath: dir.appendingPathComponent(name).path)
        }
    }

    static func sequenceRig(tag: String, case name: String, fixture: String,
                            extraFixtures: [String] = []) throws -> SequenceRig {
        let dir = try ReceiveTestSupport.scratch("terminal-\(tag)")
        try harnessFile("sequence.py").write(to: dir.appendingPathComponent("sequence.py"))
        try Data(name.utf8).write(to: dir.appendingPathComponent("case"))
        try ReceiveTestSupport.fixture(fixture).write(to: dir.appendingPathComponent("raw"))
        for extra in extraFixtures {
            // sequence.py reads these WITHOUT the .h264 extension (its original naming).
            try ReceiveTestSupport.fixture(extra + ".h264")
                .write(to: dir.appendingPathComponent(extra))
        }
        return SequenceRig(dir: dir)
    }

    /// A rig for the `producer.py` terminal-event producer
    /// (byte-identical copy in Harness/). producer.py reads its case and paths from the
    /// environment (GL_SIM_CTRL / CASE / GL_SIM_FIXTURE); the documented adaptation is a
    /// generated wrapper script that pins the environment and runs the producer
    /// byte-identically through `runpy` — the supervisor spawns the wrapper as its bridge.
    struct ProducerRig {
        let dir: URL
        var script: URL { dir.appendingPathComponent("bridge_wrapper.py") }
        var record: URL { dir.appendingPathComponent("clip.mp4") }
    }

    static func producerRig(tag: String, case name: String,
                            fixture: String = "a_idr_start.h264") throws -> ProducerRig {
        let dir = try ReceiveTestSupport.scratch("terminal-\(tag)")
        let producer = harnessDirectory().appendingPathComponent("producer.py")
        let fixturePath = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("GogglesLinkPlaybackTests/Fixtures")
            .appendingPathComponent(fixture)
        func literal(_ path: String) -> String {
            "'" + path.replacingOccurrences(of: "\\", with: "\\\\")
                       .replacingOccurrences(of: "'", with: "\\'") + "'"
        }
        let wrapper = """
        import os, runpy
        os.environ['CASE'] = \(literal(name))
        os.environ['GL_SIM_CTRL'] = \(literal(dir.path))
        os.environ['GL_SIM_FIXTURE'] = \(literal(fixturePath.path))
        runpy.run_path(\(literal(producer.path)), run_name='__main__')
        """
        try wrapper.write(to: dir.appendingPathComponent("bridge_wrapper.py"),
                          atomically: true, encoding: .utf8)
        return ProducerRig(dir: dir)
    }

    /// A small fake-bridge rig for the shapes boundary.py does not cover (a proven-complete
    /// tail, inconsistent terminal statistics). Same channel contract as the other fakes.
    struct FakeRig {
        let dir: URL
        var script: URL { dir.appendingPathComponent("fake_bridge.py") }
        var record: URL { dir.appendingPathComponent("clip.mp4") }
    }

    private static let fakePrelude = #"""
    import json, os, signal, struct, sys, time
    from pathlib import Path
    HERE = Path(__file__).resolve().parent
    n = 0
    def ev(e, **k):
        sys.stderr.write(json.dumps({'event': e, **k}) + '\n'); sys.stderr.flush()
    def put(c):
        global n
        sys.stdout.buffer.write(struct.pack('<I', len(c)) + c); sys.stdout.buffer.flush(); n += 1
    def stats(**k):
        ev('stats', units=n, accepted=n, dropped=0, protocol_dropped=0,
           refused_after_error=0, framing_skipped_bytes=0, framing_errors=0, stalls=0, **k)
    def wait(name, t=30):
        end = time.monotonic() + t
        while not (HERE / name).exists() and time.monotonic() < end:
            time.sleep(0.005)
    raw = (HERE / 'sample.h264').read_bytes()
    ev('state', state='streaming')

    """#

    static func fakeRig(_ tag: String, body: String,
                        fixture: String = "a_idr_start.h264") throws -> FakeRig {
        let dir = try ReceiveTestSupport.scratch("terminal-\(tag)")
        try ReceiveTestSupport.fixture(fixture).write(to: dir.appendingPathComponent("sample.h264"))
        let script = dir.appendingPathComponent("fake_bridge.py")
        try (fakePrelude + body).write(to: script, atomically: true, encoding: .utf8)
        return FakeRig(dir: dir)
    }

    /// A pipeline over the rig's bridge script. Record-only by default: that matches the
    /// original reproduction (its environment could not create VideoToolbox
    /// sessions; the recording disposition must not depend on a decoder being present).
    /// Individual-stop cases run with playback (the established harness shape: playback
    /// keeps the read loop alive while the sealed clip awaits its evidence) and without
    /// display pacing (deterministic, fast).
    static func pipeline(script: URL, record: URL, playback: Bool = false,
                         rawCapture: URL? = nil,
                         configure: (ReceivePipeline) -> Void = { _ in },
                         onEvent: @escaping @Sendable (ReceiveEvent) -> Void = { _ in }) -> ReceivePipeline {
        let config = ReceivePipeline.Configuration(
            timing: .nominal, playbackEnabled: playback, recordingURL: record,
            pacePlayback: false, rawCaptureURL: rawCapture)
        let p = ReceivePipeline(
            configuration: config,
            source: .usbBridge(UsbBridgeConfiguration(
                pythonPath: "/usr/bin/python3", bridgeScriptPath: script.path,
                bus: 1, portPath: [1])),
            display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler,
            onEvent: onEvent)
        configure(p)
        return p
    }

    static func waitFor(_ p: ReceivePipeline, timeout: TimeInterval,
                        _ condition: (ReceiveSnapshot) -> Bool) -> ReceiveSnapshot {
        let deadline = Date(timeIntervalSinceNow: timeout)
        while Date() < deadline {
            let snap = p.snapshot
            if condition(snap) { return snap }
            Thread.sleep(forTimeInterval: 0.005)
        }
        return p.snapshot
    }

    static func runToEnd(_ p: ReceivePipeline, timeout: TimeInterval = 30) -> ReceiveSnapshot {
        waitFor(p, timeout: timeout) { $0.exitCode != nil }
    }

    // MARK: strict decoding and decoded-frame comparison (the media evidence)

    /// The ffmpeg executable, or nil when the authorised tool is not available here.
    static var ffmpegPath: String? {
        if let pinned = ProcessInfo.processInfo.environment["SHRAMKO_FFMPEG"] {
            return FileManager.default.isExecutableFile(atPath: pinned) ? pinned : nil
        }
        for candidate in ["/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg", "/usr/bin/ffmpeg"]
        where FileManager.default.isExecutableFile(atPath: candidate) {
            return candidate
        }
        return nil
    }

    struct DecodeEvidence {
        /// Per-frame MD5s of the decoded rawvideo, in presentation order.
        let frameMD5s: [String]
        /// True when the strict decode (`-xerror`: abort on any decoding error) succeeded.
        let strictDecodeSucceeded: Bool
        /// The decoder's error output (empty on a clean decode).
        let errors: String
        /// Frames whose MD5 equals the reference frame at the same position.
        func matchingPrefix(_ reference: [String]) -> Int {
            var matched = 0
            for (index, md5) in frameMD5s.enumerated() {
                guard index < reference.count, reference[index] == md5 else { break }
                matched += 1
            }
            return matched
        }
    }

    /// Decodes `file` to per-frame MD5s, once strictly (`-xerror`) and once leniently (to count
    /// the frames a strict decode refused). Nil when ffmpeg is not available; tests report that
    /// by name instead of claiming a media check.
    static func decodeEvidence(_ file: URL) throws -> DecodeEvidence? {
        guard let ffmpeg = ffmpegPath else { return nil }
        let scratch = file.deletingLastPathComponent()
        func framemd5(_ tag: String, strict: Bool) throws -> ([String], Int32, String) {
            let out = scratch.appendingPathComponent("decode-\(tag).framemd5")
            let err = scratch.appendingPathComponent("decode-\(tag).stderr")
            FileManager.default.createFile(atPath: err.path, contents: Data())
            let process = Process()
            process.executableURL = URL(fileURLWithPath: ffmpeg)
            var args = ["-hide_banner", "-v", "error"]
            if strict { args.append("-xerror") }
            args += ["-i", file.path, "-f", "framemd5", out.path, "-y"]
            process.arguments = args
            let errHandle = try FileHandle(forWritingTo: err)
            process.standardError = errHandle
            process.standardOutput = FileHandle.nullDevice
            try process.run()
            process.waitUntilExit()
            try? errHandle.close()
            let text = (try? String(contentsOf: err, encoding: .utf8)) ?? ""
            let lines = ((try? String(contentsOf: out, encoding: .utf8)) ?? "")
                .split(separator: "\n")
                .filter { !$0.hasPrefix("#") && !$0.isEmpty }
                .map { $0.split(separator: ",").last?.trimmingCharacters(in: .whitespaces) ?? "" }
            try? FileManager.default.removeItem(at: out)
            try? FileManager.default.removeItem(at: err)
            return (lines, process.terminationStatus, text)
        }
        let (_, strictStatus, strictErrors) = try framemd5("strict", strict: true)
        let (md5s, _, lenientErrors) = try framemd5("lenient", strict: false)
        return DecodeEvidence(frameMD5s: md5s, strictDecodeSucceeded: strictStatus == 0,
                              errors: strictErrors.isEmpty ? lenientErrors : strictErrors)
    }

    /// The reference: the fixture's own decoded per-frame MD5s (48 for a_idr_start.h264).
    static func referenceFrames(fixture: String = "a_idr_start.h264") throws -> [String]? {
        guard ffmpegPath != nil else { return nil }
        let dir = try ReceiveTestSupport.scratch("reference-decode")
        defer { try? FileManager.default.removeItem(at: dir) }
        let file = dir.appendingPathComponent("reference.h264")
        try ReceiveTestSupport.fixture(fixture).write(to: file)
        guard let evidence = try decodeEvidence(file) else { return nil }
        return evidence.frameMD5s
    }

    /// Strict-decode evidence for the media file of a snapshot's recording outcome
    /// (published, incomplete, or retained-unpublished); nil when ffmpeg is unavailable or
    /// the outcome carries no file.
    static func evidence(forSnapshot snapshot: ReceiveSnapshot) throws -> DecodeEvidence? {
        let path: String?
        switch snapshot.recordingOutcome {
        case .published(let published): path = published
        case .publishedIncomplete(let incomplete, _): path = incomplete
        case .failed(_, let retained): path = retained
        case .cancelled, .none: path = nil
        }
        guard let path else { return nil }
        return try decodeEvidence(URL(fileURLWithPath: path))
    }
}
