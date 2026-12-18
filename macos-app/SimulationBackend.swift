import Foundation

/// The only adapter in this draft: the folder-local, device-free Simulation fixture.
/// It performs no capture, encoding, Eyepiece transport, USB or ADB access. The combined native
/// backend adapter replaces it after integration (see INTEGRATION.md).
struct SimulationBackend: SessionBackend {
    static let script = "macos-app/simulated-backend.py"
    static let faults = ["none", "startup-hang", "exit", "crash", "disconnect"]

    let python: String
    /// Optional failure injection for manual recovery checks, from `SHRAMKO_SIMULATION_FAULT`.
    var fault: String? = ProcessInfo.processInfo.environment["SHRAMKO_SIMULATION_FAULT"]
    /// Test hook: the fixture records its process ID here.
    var pidFile: URL?

    func command(for request: SessionRequest, in directory: URL) throws -> BackendCommand {
        let script = directory.appendingPathComponent(Self.script)
        guard FileManager.default.isReadableFile(atPath: script.path) else {
            throw SetupFailure("Simulation backend was not found. Launch with --repo pointing to this checkout.")
        }
        let pythonPath = (python.trimmingCharacters(in: .whitespacesAndNewlines) as NSString).expandingTildeInPath
        guard !pythonPath.isEmpty else { throw SetupFailure("Set a Python executable under Backend settings.") }
        var arguments = [pythonPath, "-u", script.path, "--watch-supervisor",
                         "--fps", String(request.fps), "--mbit", String(request.bitrate)]
        switch request.capture {
        case .synthetic: arguments += ["--source", "test"]
        case .display(let id): arguments += ["--source", "display", "--source-id", String(id)]
        case .window(let id): arguments += ["--source", "window", "--source-id", String(id)]
        }
        switch request.limit {
        case .continuous: break
        case .timed(let seconds): arguments += ["--seconds", String(seconds)]
        case .frames(let count): arguments += ["--frames", String(count)]
        }
        if let fault, !fault.isEmpty, fault != "none" {
            guard Self.faults.contains(fault) else {
                throw SetupFailure("Unknown SHRAMKO_SIMULATION_FAULT '\(fault)'. Use one of: \(Self.faults.joined(separator: ", ")).")
            }
            arguments += ["--fault", fault]
        }
        if let pidFile { arguments += ["--pid-file", pidFile.path] }
        return BackendCommand(executable: "/usr/bin/env", arguments: arguments, directory: directory,
                              logDirectory: directory.appendingPathComponent("work/macos/gui-logs"),
                              interpret: Self.interpret, watchesSupervisorOnStdin: true)
    }

    static let interpret: @Sendable (String) -> BackendOutput = { line in
        if let event = BackendEvent.decode(line) { return .event(event) }
        return .diagnostic(line)
    }
}

private struct SetupFailure: LocalizedError {
    let message: String
    init(_ message: String) { self.message = message }
    var errorDescription: String? { message }
}
