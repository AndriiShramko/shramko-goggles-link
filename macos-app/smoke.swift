import Darwin
import Foundation

struct FixtureBackend: SessionBackend {
    let script: URL
    let pidFile: URL
    let mode: String

    func command(for request: SessionRequest, in directory: URL) throws -> BackendCommand {
        BackendCommand(executable: "/usr/bin/env", arguments: ["python3", script.path, mode, pidFile.path],
                       directory: directory, logDirectory: directory.appendingPathComponent("work/macos/gui-logs"),
                       interpret: SimulationBackend.interpret)
    }
}

/// Exercises the real app state machine and process owner without opening a window.
@main
struct Smoke {
    @MainActor
    static func main() async throws {
        setvbuf(stdout, nil, _IOLBF, 0)
        if CommandLine.arguments.count == 4, CommandLine.arguments[1] == "--lifetime-worker" {
            try await lifetimeWorker(mode: CommandLine.arguments[2], pidPath: CommandLine.arguments[3])
            return
        }
        let checkout = URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
        let temporary = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: temporary, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: temporary) }
        testRecords()
        testRequests()
        try await testSupervisor(checkout: checkout, temporary: temporary)
        try await testSimulation(checkout: checkout, temporary: temporary)
        print("PASS headless SwiftUI session and Simulation regressions")
    }

    @MainActor
    static func lifetimeWorker(mode: String, pidPath: String) async throws {
        let session = Session()
        let limit: SessionLimit = mode == "recovery" ? .frames(20) : .continuous
        let request = SessionRequest(capture: .synthetic, limit: limit, fps: 100, bitrate: 40)
        let pidFile = URL(fileURLWithPath: pidPath)
        let adapter = SimulationBackend(python: "python3", fault: mode == "starting" ? "startup-hang" : nil,
                                        pidFile: pidFile)
        precondition(session.start(request, using: adapter))
        if mode == "recovery" {
            await expect(.completed, session)
            try await assertExited(pidFile)
            return
        }
        await wait(mode) {
            if mode == "starting" {
                return session.state == .starting && session.lines.contains { $0.contains("fault injection") }
            }
            return session.state == .streaming && (session.transport?.sent ?? 0) > 0
        }
        print("ready \(try String(contentsOf: pidFile, encoding: .utf8))")
        while session.running { try await Task.sleep(for: .seconds(1)) }
    }

    static func testRecords() {
        var records = BackendLines()
        var lines: [String] = []
        records.append(Data(#"{"event":"enc"#.utf8)) { lines.append($0) }
        precondition(lines.isEmpty)
        records.append(Data(("oder\",\"encode_fps\":60}\n{bad json}\n" + String(repeating: "a", count: 9000) +
                             "\n" + #"{"event":"sender_complete"}"#).utf8)) { lines.append($0) }
        records.finish { lines.append($0) }
        precondition(lines.count == 4)
        precondition(BackendEvent.decode(lines[0])?.encode_fps == 60)
        precondition(BackendEvent.decode(lines[1]) == nil)
        precondition(lines[2].contains("omitted"))
        precondition(BackendEvent.decode(lines[3])?.event == .complete)
        print("PASS split, malformed, oversized and trailing telemetry")
    }

    static func testRequests() {
        func make(_ length: SessionLength, fps: Int = 60, bitrate: String = "40", duration: String = "10",
                  frames: String = "600") -> Result<SessionRequest, RequestError> {
            Result { try SessionRequest(capture: .synthetic, length: length, fps: fps, bitrate: bitrate,
                                        duration: duration, frameCount: frames) }.mapError { $0 as! RequestError }
        }
        precondition(try! make(.continuous, bitrate: " 40 ").get() ==
                     SessionRequest(capture: .synthetic, limit: .continuous, fps: 60, bitrate: 40))
        precondition(try! make(.timed, fps: 100, duration: "300").get().limit == .timed(300))
        precondition(try! make(.fixed, frames: "30000").get().limit == .frames(30000))
        precondition(try! make(.continuous, duration: "bad", frames: "bad").get().limit == .continuous)
        for (result, error) in [(make(.continuous, fps: 75), RequestError.frameRate),
                                (make(.continuous, bitrate: "0"), .bitrate), (make(.continuous, bitrate: "101"), .bitrate),
                                (make(.continuous, bitrate: "4O"), .bitrate), (make(.timed, duration: "0"), .duration),
                                (make(.timed, duration: "301"), .duration), (make(.fixed, frames: "0"), .frameCount),
                                (make(.fixed, frames: "30001"), .frameCount), (make(.fixed, frames: ""), .frameCount)] {
            guard case .failure(let actual) = result, actual == error else {
                preconditionFailure("Expected \(error), got \(result)")
            }
        }
        print("PASS typed session request validation")
    }

    @MainActor
    static func wait(_ label: String, seconds: Double = 4, until predicate: () -> Bool) async {
        let deadline = ContinuousClock.now + .seconds(seconds)
        while !predicate() && ContinuousClock.now < deadline {
            try? await Task.sleep(for: .milliseconds(15))
        }
        precondition(predicate(), "Timed out waiting for \(label)")
    }

    @MainActor
    static func expect(_ expected: StreamingState, _ session: Session) async {
        await wait("session to leave its active state") { !session.running }
        precondition(session.state == expected, "Expected \(expected), got \(session.state). \(session.issue ?? "")")
        precondition(session.connection == "Disconnected")
    }

    @MainActor
    static func assertExited(_ pidFile: URL, count: Int = 1) async throws {
        let pids = try String(contentsOf: pidFile, encoding: .utf8).split(separator: " ").compactMap { Int32($0) }
        precondition(pids.count == count, "Expected \(count) fixture processes, got \(pids)")
        await wait("process cleanup") { pids.allSatisfy { kill($0, 0) == -1 && errno == ESRCH } }
    }

    @MainActor
    static func testSupervisor(checkout: URL, temporary: URL) async throws {
        let request = SessionRequest(capture: .synthetic, limit: .continuous, fps: 60, bitrate: 40)
        let finite = SessionRequest(capture: .synthetic, limit: .frames(20), fps: 60, bitrate: 40)
        let session = Session(directory: temporary, deadlines: .init(startup: .seconds(2), stop: .milliseconds(250)))
        let script = checkout.appendingPathComponent("macos-app/supervisor-fixture.py")
        func fixture(_ mode: String) -> FixtureBackend {
            FixtureBackend(script: script, pidFile: temporary.appendingPathComponent(UUID().uuidString), mode: mode)
        }

        let immediate = fixture("slow-start")
        precondition(session.state == .idle)
        precondition(session.start(request, using: immediate))
        session.stop()
        await expect(.stopped, session)
        if FileManager.default.fileExists(atPath: immediate.pidFile.path) {
            try await assertExited(immediate.pidFile)
        }

        let slow = fixture("slow-start")
        precondition(session.start(request, using: slow))
        precondition(!session.start(request, using: fixture("ready")))
        await wait("starting child") { FileManager.default.fileExists(atPath: slow.pidFile.path) }
        precondition(session.state == .starting)
        session.stop()
        await expect(.stopped, session)
        try await assertExited(slow.pidFile)
        print("PASS duplicate Start and cancellation before readiness")

        let timeout = fixture("startup-timeout")
        precondition(session.start(request, using: timeout))
        await expect(.failed, session)
        precondition(session.issue?.contains("startup deadline") == true)
        try await assertExited(timeout.pidFile)
        print("PASS startup deadline and escalation")

        for mode in ["crash", "unexpected-success", "orphan"] {
            let broken = fixture(mode)
            precondition(session.start(request, using: broken))
            await expect(.failed, session)
            try await assertExited(broken.pidFile, count: mode == "orphan" ? 2 : 1)
        }
        print("PASS signal, early successful exit and orphan holding the pipe")

        let disconnected = fixture("disconnect")
        precondition(session.start(request, using: disconnected))
        await expect(.disconnected, session)
        precondition(session.issue == "Fixture receiver disconnected.")
        try await assertExited(disconnected.pidFile)
        print("PASS typed disconnected state and cleanup")

        let complete = fixture("complete")
        precondition(session.start(finite, using: complete))
        await expect(.completed, session)
        precondition(session.final?.sent == 20 && session.average?.average_mbps == 2.5)
        precondition(session.lines.last == "trailing diagnostic" && session.lines.count <= 200)
        let log = temporary.appendingPathComponent("work/macos/gui-logs/latest.log")
        let size = try log.resourceValues(forKeys: [.fileSizeKey]).fileSize ?? 0
        precondition((500 * 1024...512 * 1024).contains(size), "Unexpected diagnostic log size: \(size)")
        print("PASS recovery from failure, bounded diagnostics and terminal telemetry under load")

        for _ in 0..<3 {
            let running = fixture("ready")
            precondition(session.start(request, using: running))
            await wait("running state") { session.state == .streaming }
            let competing = Session(directory: temporary)
            precondition(competing.start(request, using: fixture("ready")))
            await expect(.failed, competing)
            precondition(competing.issue?.contains("owns this checkout") == true)
            precondition(session.state == .streaming)
            session.stop()
            await expect(.stopped, session)
            try await assertExited(running.pidFile)
        }
        print("PASS repeated Start/Stop and checkout ownership")

        let unresponsive = fixture("unresponsive")
        precondition(session.start(request, using: unresponsive))
        await wait("unresponsive fixture readiness") { session.state == .streaming }
        var replied = false
        precondition(session.requestShutdown { replied = true })
        precondition(session.state == .stopping && !replied)
        precondition(!session.start(request, using: fixture("ready")))
        await expect(.stopped, session)
        precondition(replied)
        try await assertExited(unresponsive.pidFile, count: 2)
        print("PASS bounded application shutdown and forced descendant cleanup")
    }

    @MainActor
    static func testSimulation(checkout: URL, temporary: URL) async throws {
        let pidFile = temporary.appendingPathComponent("simulation.pid")
        func adapter(_ fault: String? = nil, python: String = "python3") -> SimulationBackend {
            try? FileManager.default.removeItem(at: pidFile)
            return SimulationBackend(python: python, fault: fault, pidFile: pidFile)
        }
        let session = Session(directory: checkout)
        let fixed = SessionRequest(capture: .synthetic, limit: .frames(20), fps: 60, bitrate: 40)

        precondition(session.start(fixed, using: adapter(python: "/nonexistent")))
        await expect(.failed, session)
        precondition(session.issue?.contains("Python executable") == true)
        let missingBackend = Session(directory: temporary)
        precondition(missingBackend.start(fixed, using: adapter()))
        await expect(.failed, missingBackend)
        precondition(missingBackend.issue?.contains("Simulation backend was not found") == true)
        precondition(session.start(fixed, using: adapter("unknown")))
        await expect(.failed, session)
        precondition(session.issue?.contains("SHRAMKO_SIMULATION_FAULT") == true)
        let unsupported = SessionRequest(capture: .synthetic, limit: .frames(20), fps: 75, bitrate: 40)
        precondition(session.start(unsupported, using: adapter()))
        await expect(.failed, session)
        precondition(session.issue?.contains("Invalid Simulation request") == true)
        precondition(!FileManager.default.fileExists(atPath: pidFile.path), "No rejected request may start a session")
        print("PASS actionable missing Python, missing backend, unknown fault and rejected request")

        for capture in [CaptureSelection.synthetic, .display(23), .window(42)] {
            for fps in [60, 100] {
                let request = SessionRequest(capture: capture, limit: .frames(20), fps: fps, bitrate: 40)
                precondition(session.start(request, using: adapter()))
                await expect(.completed, session)
                precondition(session.final?.sent == 20 && session.final?.frame_reports == 20)
                precondition(session.average?.sent == 20 && session.receiver?.fb_w == 1920)
                let echoed: String
                switch capture {
                case .synthetic: echoed = "synthetic test pattern at \(fps) FPS"
                case .display(let id): echoed = "display \(id) (selection only"
                case .window(let id): echoed = "window \(id) (selection only"
                }
                precondition(session.lines.contains { $0.contains(echoed) }, "Missing source echo \(echoed)")
                try await assertExited(pidFile)
            }
        }
        print("PASS Simulation fixed frames: synthetic, display and window selections at 60 and 100 FPS")

        let timed = SessionRequest(capture: .synthetic, limit: .timed(1), fps: 100, bitrate: 40)
        precondition(session.start(timed, using: adapter()))
        await expect(.completed, session)
        precondition((60...140).contains(session.final?.sent ?? 0), "Timed 1 s at 100 FPS sent \(session.final?.sent ?? 0)")
        try await assertExited(pidFile)

        let continuous = SessionRequest(capture: .window(42), limit: .continuous, fps: 100, bitrate: 40)
        precondition(session.start(continuous, using: adapter()))
        await wait("continuous Simulation with transport samples") {
            session.state == .streaming && (session.transport?.sent ?? 0) > 0
        }
        session.stop()
        await expect(.stopped, session)
        precondition((session.average?.sent ?? 0) > 0, "Graceful Stop must retain the final averages")
        precondition(session.encoder?.avg_encode_fps != nil && session.transport?.peak_mbps != nil)
        precondition(session.issue == nil)
        try await assertExited(pidFile)
        precondition(session.start(fixed, using: adapter()))
        await expect(.completed, session)
        try await assertExited(pidFile)
        print("PASS Simulation timed and continuous sessions, Stop with retained telemetry, then restart")

        precondition(session.start(continuous, using: adapter("exit")))
        await expect(.failed, session)
        precondition(session.issue == "Simulated backend failure (fault injection).")
        try await assertExited(pidFile)
        precondition(session.start(continuous, using: adapter("crash")))
        await expect(.failed, session)
        precondition(session.issue?.contains("signal 9") == true)
        precondition((session.encoder?.encode_fps ?? 0) > 0, "Telemetry before a crash must stay visible")
        try await assertExited(pidFile)
        precondition(session.start(continuous, using: adapter("disconnect")))
        await expect(.disconnected, session)
        precondition(session.issue == "Simulated peer closed the connection.")
        try await assertExited(pidFile)
        let quick = Session(directory: checkout, deadlines: .init(startup: .seconds(1), stop: .seconds(2)))
        precondition(quick.start(continuous, using: adapter("startup-hang")))
        await expect(.failed, quick)
        precondition(quick.issue?.contains("startup deadline") == true)
        try await assertExited(pidFile)
        precondition(session.start(fixed, using: adapter()))
        await expect(.completed, session)
        try await assertExited(pidFile)
        print("PASS Simulation fault injection: failure exit, crash, peer disconnect, startup timeout, then recovery")

        precondition(session.start(continuous, using: adapter()))
        await wait("running before shutdown") { session.state == .streaming }
        var replied = false
        precondition(session.requestShutdown { replied = true })
        precondition(!replied && !session.start(fixed, using: SimulationBackend(python: "python3", fault: nil)))
        await expect(.stopped, session)
        precondition(replied && (session.average?.sent ?? 0) > 0)
        try await assertExited(pidFile)
        print("PASS application shutdown during an active Simulation retains final telemetry and cleans up")
    }
}
