// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Recorder test support for MAC264-D: owned disposable scratch directories, the
// supplied fixture vectors, small stream drivers over A's public receive API, and
// the R7 publication-check helpers (Counter, Watcher, concurrentPair) adapted from
// the R7 SelfTest reference excerpts. The recorder tests reuse the tracked
// receiver vectors. Missing or unreadable input is a test failure.
import AVFoundation
import CoreMedia
import Foundation
import XCTest
import GogglesLinkPlayback
@testable import GogglesLinkRecorder

/// The recorder's error type under its bare name for the test sources.
typealias RecorderError = StreamRecorder.RecorderError
/// The recorder's finish outcome under its bare name for the test sources.
typealias FinishOutcome = StreamRecorder.FinishOutcome

/// Runs the test inside an owned disposable directory.
func withScratch(_ tag: String, _ body: (URL) throws -> Void) throws {
    let dir = FileManager.default.temporaryDirectory
        .appendingPathComponent("gl-record-tests-\(tag)-\(UUID().uuidString)")
    try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
    defer { try? FileManager.default.removeItem(at: dir) }
    try body(dir)
}

/// Makes a named FIFO inside `directory` and returns its path. The FIFO is
/// owned by the caller's scratch directory and removed with it.
func makeFIFO(named name: String, in directory: URL) throws -> String {
    let path = directory.appendingPathComponent(name).path
    guard mkfifo(path, 0o600) == 0 else {
        throw CLIHarness.HarnessError.failed(
            "mkfifo(\(path)): \(String(cString: strerror(errno)))")
    }
    return path
}

// MARK: - CLI harness (shared by every test that drives a child process)

/// Runs a child process with a bounded wait and owns everything it creates.
///
/// Location assumptions, both verified with `swift test --scratch-path`:
/// SwiftPM places the built `gl-record` executable beside the XCTest bundle,
/// in the same build directory, whatever scratch directory or configuration
/// the caller selected. A run whose executable is absent is a test failure
/// with the resolved path — never a skip, never a silent pass.
///
/// stdout and stderr are redirected to owned files, never to pipes: a child
/// that writes more than a pipe buffer of diagnostics can never deadlock the
/// harness, and the files are removed again when the run returns. On a
/// deadline the child is terminated (SIGTERM), then killed (SIGKILL) after a
/// short grace, then reaped with `waitUntilExit` before this returns — the
/// process identifier is only ever signalled while `Process.isRunning`
/// reports true and the Process object still owns the (not yet reaped)
/// record, so the identifier cannot be a reused one. A run that outlives its
/// deadline is reported as a failure by default, never as a pass.
enum CLIHarness {

    /// The token class whose bundle locates the products directory.
    private final class Token {}

    /// The built recorder executable beside the XCTest bundle.
    static let executable: URL = Bundle(for: Token.self).bundleURL
        .deletingLastPathComponent().appendingPathComponent("gl-record")

    enum HarnessError: Error, CustomStringConvertible {
        case missingExecutable(String)
        case timedOut(String)
        case failed(String)

        var description: String {
            switch self {
            case .missingExecutable(let path):
                return "the recorder executable is missing beside the XCTest bundle: \(path)"
            case .timedOut(let detail):
                return "the child process did not exit within its deadline: \(detail)"
            case .failed(let detail):
                return detail
            }
        }
    }

    struct RunResult {
        let status: Int32
        let stdout: String
        let stderr: String
        /// Only ever true when the caller opted into observing a deadline.
        let timedOut: Bool
    }

    /// Runs `arguments` on `executableURL` (the built recorder by default).
    /// `afterLaunch` runs once the child exists (it may capture the process
    /// identifier for a deliberate signal). The scratch log files are removed
    /// before returning on every path.
    static func run(_ arguments: [String],
                    executable executableURL: URL? = nil,
                    in directory: URL,
                    timeout: TimeInterval = 20,
                    standardInput: FileHandle? = nil,
                    tolerateTimeout: Bool = false,
                    afterLaunch: ((Process) -> Void)? = nil) throws -> RunResult {
        let resolved = executableURL ?? executable
        guard FileManager.default.isExecutableFile(atPath: resolved.path) else {
            throw HarnessError.missingExecutable(resolved.path)
        }
        let stdoutURL = directory.appendingPathComponent("stdout.log")
        let stderrURL = directory.appendingPathComponent("stderr.log")
        try Data().write(to: stdoutURL, options: .withoutOverwriting)
        try Data().write(to: stderrURL, options: .withoutOverwriting)
        defer {
            try? FileManager.default.removeItem(at: stdoutURL)
            try? FileManager.default.removeItem(at: stderrURL)
        }
        let stdout = try FileHandle(forWritingTo: stdoutURL)
        let stderr = try FileHandle(forWritingTo: stderrURL)
        defer { try? stdout.close(); try? stderr.close() }

        let process = Process()
        process.executableURL = resolved
        process.arguments = arguments
        process.standardInput = standardInput ?? FileHandle.nullDevice
        process.standardOutput = stdout
        process.standardError = stderr

        let exited = DispatchSemaphore(value: 0)
        process.terminationHandler = { _ in exited.signal() }
        try process.run()
        afterLaunch?(process)

        var timedOut = false
        if exited.wait(timeout: .now() + timeout) == .timedOut {
            timedOut = true
            if process.isRunning { process.terminate() }
            if exited.wait(timeout: .now() + 1) == .timedOut, process.isRunning {
                _ = kill(process.processIdentifier, SIGKILL)
            }
        }
        process.waitUntilExit()
        let result = RunResult(
            status: process.terminationStatus,
            stdout: String(decoding: try Data(contentsOf: stdoutURL), as: UTF8.self),
            stderr: String(decoding: try Data(contentsOf: stderrURL), as: UTF8.self),
            timedOut: timedOut)
        if timedOut && !tolerateTimeout {
            throw HarnessError.timedOut("\(resolved.lastPathComponent) \(arguments)")
        }
        return result
    }
}

/// A bounded wait for an asynchronous recorder state (used where a pump drain or an
/// asynchronous cancel cannot be observed synchronously). Returns false on expiry,
/// which the caller must report as a failure — never as success.
func waitUntil(_ condition: @escaping () -> Bool, timeout: TimeInterval = 5) -> Bool {
    let deadline = Date(timeIntervalSinceNow: timeout)
    while Date() < deadline {
        if condition() { return true }
        Thread.sleep(forTimeInterval: 0.02)
    }
    return condition()
}

enum RecorderFixtures {
    /// The receiver owns the source bytes and its own SwiftPM resource bundle.
    /// Recorder tests read the same tracked vectors from the test source tree.
    static func url(_ name: String) -> URL {
        URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("GogglesLinkPlaybackTests/Fixtures")
            .appendingPathComponent(name)
    }
}

func fixture(_ name: String) throws -> Data {
    try Data(contentsOf: RecorderFixtures.url(name))
}

enum RecorderStreams {
    /// The clean fixture has one slice per picture and no AUDs.
    static func pSliceOffsets(_ data: Data) -> [Int] {
        let marker = Data([0, 0, 1])
        var offsets: [Int] = []
        var index = data.startIndex
        while let start = data.range(of: marker, in: index..<data.endIndex),
              start.upperBound < data.endIndex {
            index = start.upperBound
            if data[index] & 0x1f == 1 { offsets.append(start.lowerBound) }
        }
        return offsets
    }


    /// The samples A's public session emits for `data` at an explicit rate: the
    /// reference identity (count, PTS, sync, bytes) a recording must reproduce.
    static func samples(_ data: Data, rate: String, limit: String? = nil) throws -> [ReceiveSample] {
        let parsedRate = try VideoRate.parse(rate).get()
        let parsedLimit = try limit.flatMap { try ExactDuration.parse($0).get() }
        let session = ReceiveSession(rate: parsedRate, limit: parsedLimit)
        var out: [ReceiveSample] = []
        out += try session.feed(data)
        out += try session.finish()
        return out
    }

    /// The raw bytes of one received sample's data buffer.
    static func bytes(_ sample: ReceiveSample) -> Data? {
        guard let block = CMSampleBufferGetDataBuffer(sample.sample) else { return nil }
        let length = CMBlockBufferGetDataLength(block)
        var out = Data(count: length)
        let status = out.withUnsafeMutableBytes { raw in
            CMBlockBufferCopyDataBytes(block, atOffset: 0, dataLength: length,
                                       destination: raw.baseAddress!)
        }
        return status == kCMBlockBufferNoErr ? out : nil
    }

    /// Exact CMTime equality on value, timescale and epoch — no rounding anywhere.
    static func timeEquals(_ lhs: CMTime, _ rhs: CMTime) -> Bool {
        lhs.value == rhs.value && lhs.timescale == rhs.timescale && lhs.epoch == rhs.epoch
    }
}

// MARK: - filesystem helpers (shared by the publication checks)

func scratchWrite(_ url: URL, _ text: String) {
    try? Data(text.utf8).write(to: url)
}

func scratchText(_ url: URL) -> String? {
    (try? Data(contentsOf: url)).map { String(decoding: $0, as: UTF8.self) }
}

func scratchIsSymlink(_ url: URL) -> Bool {
    ((try? FileManager.default.attributesOfItem(atPath: url.path))?[.type] as? FileAttributeType)
        == .typeSymbolicLink
}

func scratchEntries(_ dir: URL) -> [String] {
    ((try? FileManager.default.contentsOfDirectory(atPath: dir.path)) ?? []).sorted()
}

// MARK: - R7 publication-check helpers (adapted from the R7 SelfTest excerpts)

/// Test state shared by the filesystem race participants.
final class Locked<Value: Sendable>: @unchecked Sendable {
    private let lock = NSLock()
    private var storage: Value

    init(_ value: Value) { storage = value }

    func update(_ body: (inout Value) -> Void) {
        lock.lock(); defer { lock.unlock() }
        body(&storage)
    }

    var value: Value { lock.lock(); defer { lock.unlock() }; return storage }
}

typealias Counter = Locked<Int>

extension Locked where Value == Int {
    convenience init() { self.init(0) }
    func add(_ amount: Int = 1) { update { $0 += amount } }
}

/// A background polling thread with a confirmed lifetime: the stop request and the
/// "finished" confirmation share one condition lock, and the body owns everything it
/// touches through its own closure (R7-26..28 control shape).
final class Watcher: @unchecked Sendable {
    static let live = Counter()

    private let condition = NSCondition()
    private var stopRequested = false
    private var started = false
    private var finished = false
    private let body: @Sendable (_ shouldStop: () -> Bool) -> Void

    init(_ body: @escaping @Sendable (_ shouldStop: () -> Bool) -> Void) { self.body = body }

    private func requested() -> Bool {
        condition.lock(); defer { condition.unlock() }
        return stopRequested
    }

    var isFinished: Bool {
        condition.lock(); defer { condition.unlock() }
        return finished
    }

    func start() {
        condition.lock()
        precondition(!started, "a watcher is started once")
        started = true
        condition.unlock()
        Watcher.live.add()
        let thread = Thread { [self] in
            body { self.requested() }
            Watcher.live.add(-1)
            condition.lock()
            finished = true
            condition.broadcast()
            condition.unlock()
        }
        thread.name = "gl-record-tests-watcher"
        thread.start()
    }

    /// Requests the stop and waits, at most `timeout`, until the thread itself
    /// confirmed it returned. False means "still running", which callers must report
    /// as a failure. Safe to call repeatedly and from `defer`.
    @discardableResult
    func stopAndConfirm(timeout: TimeInterval = 5) -> Bool {
        condition.lock(); defer { condition.unlock() }
        stopRequested = true
        let deadline = Date(timeIntervalSinceNow: timeout)
        while started && !finished {
            if !condition.wait(until: deadline) { break }
        }
        return !started || finished
    }
}

/// Two bodies on concurrent threads, released together at a barrier: the
/// synchronised start the race checks ask for. No sleep is involved.
func concurrentPair(_ bodyA: @escaping @Sendable () -> Void, _ bodyB: @escaping @Sendable () -> Void) {
    let ready = DispatchSemaphore(value: 0)
    let go = DispatchSemaphore(value: 0)
    let group = DispatchGroup()
    for body in [bodyA, bodyB] {
        DispatchQueue.global().async(group: group) {
            ready.signal()
            go.wait()
            body()
        }
    }
    ready.wait()
    ready.wait()
    go.signal()
    go.signal()
    group.wait()
}

func publishResult(
    _ staging: URL, _ destination: URL, _ mode: DestinationPublisher.Mode
) -> Result<DestinationPublisher.Publication, Error> {
    Result { try DestinationPublisher.publish(staging: staging, to: destination, mode: mode) }
}

func publishFailure<T>(_ result: Result<T, Error>) -> Error? {
    if case .failure(let error) = result { return error }
    return nil
}

func publishSucceeded<T>(_ result: Result<T, Error>) -> Bool {
    if case .success = result { return true }
    return false
}

func publishDescription<T>(_ result: Result<T, Error>) -> String {
    switch result {
    case .success: return "published"
    case .failure(let error): return "refused: \(error)"
    }
}
