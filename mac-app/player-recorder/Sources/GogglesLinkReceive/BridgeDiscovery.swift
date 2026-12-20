// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Read-only discovery of DJI USB candidates through the bridge's `--list` mode.
//
// This is the home for the one transport program the receive path runs. The app model
// used to build its own `Process()` for discovery, which put a program-spawn site outside the
// supervisor boundary (the contract enforced by `tests/test_mac_app_contract.py`: the app reaches the goggles only
// through the helper/supervisor, `BackendProcess.swift` plus the documented
// `SystemProbes.swift` exception). Moving it here keeps the boundary where the architecture
// already put the transport: `UsbBridgeProcess` supervises the streaming child, `BridgeDiscovery`
// supervises the read-only enumeration child, and the app only asks for a result.
//
// Bounded: a `--list` that never answers (a libusb enumeration stall), or one that closes its
// pipes but does not exit, is stopped and reported, never awaited for ever. `timeout` covers the
// whole child — both pipes reaching EOF AND the process exiting. When it elapses the child gets
// SIGTERM, then SIGKILL after `killGrace`, then one more `killGrace` for the reap and one more
// for the pipe readers, so the worst case is `timeout + 3 × killGrace` (16 s by default). Each
// step is bounded; none is a completion guarantee. Nothing here waits on the child without a
// bound. Discovery claims nothing: it prints candidates and exits.
import Foundation
import Darwin

/// The paths one discovery run needs. No bus/port: `--list` enumerates, it does not open a device.
public struct BridgeDiscoveryConfiguration: Sendable, Equatable {
    public var pythonPath: String
    public var bridgeScriptPath: String
    public var libusbPath: String?
    public var upstreamRoot: String?

    public init(pythonPath: String, bridgeScriptPath: String, libusbPath: String? = nil,
                upstreamRoot: String? = nil) {
        self.pythonPath = pythonPath
        self.bridgeScriptPath = bridgeScriptPath
        self.libusbPath = libusbPath
        self.upstreamRoot = upstreamRoot
    }

    /// The exact argument vector the bridge documents for discovery (no `--watch-parent`,
    /// no device selector, no duration).
    public var arguments: [String] {
        var args = ["-B", "-s", "-u", bridgeScriptPath, "--list"]
        if let libusbPath { args += ["--libusb", libusbPath] }
        return args
    }
}

/// One DJI device candidate: the bus and USB port path to select, never "the first device".
public struct BridgeDeviceCandidate: Sendable, Equatable {
    public let bus: Int
    public let portPath: [Int]

    public init(bus: Int, portPath: [Int]) {
        self.bus = bus
        self.portPath = portPath
    }

    /// Stable identity for a picker (`bus1-port1.2`).
    public var id: String { "bus\(bus)-port\(portPath.map(String.init).joined(separator: "."))" }
    /// Human description (`bus 1, port 1.2`).
    public var place: String { "bus \(bus), port \(portPath.map(String.init).joined(separator: "."))" }
}

/// The outcome of one discovery run: candidates, and why there are none when there are none.
public struct BridgeDiscoveryResult: Sendable, Equatable {
    public let candidates: [BridgeDeviceCandidate]
    public let diagnostic: String?

    public init(candidates: [BridgeDeviceCandidate], diagnostic: String?) {
        self.candidates = candidates
        self.diagnostic = diagnostic
    }
}

public enum BridgeDiscovery {
    /// Discovery's own bound: both pipes at EOF and the child exited. A USB enumeration that
    /// has not finished in this long is hung.
    public static let defaultTimeout: TimeInterval = 10
    /// Grace between SIGTERM and SIGKILL, and again for the reap, when a hung discovery is stopped.
    static let killGrace: TimeInterval = 2

    /// Runs `gl_usb_bridge.py --list` once and returns its candidates or a diagnostic.
    /// Blocking; call it off the main actor. Never throws: every failure is a diagnostic, so a
    /// picker can say what happened instead of freezing or crashing.
    public static func discover(configuration: BridgeDiscoveryConfiguration,
                                timeout: TimeInterval = defaultTimeout) -> BridgeDiscoveryResult {
        guard FileManager.default.isExecutableFile(atPath: configuration.pythonPath) else {
            return BridgeDiscoveryResult(candidates: [],
                                         diagnostic: "Python not found at \(configuration.pythonPath)")
        }
        guard FileManager.default.fileExists(atPath: configuration.bridgeScriptPath) else {
            return BridgeDiscoveryResult(candidates: [], diagnostic:
                "bridge script not found at \(configuration.bridgeScriptPath) "
                + "(set GL_DEV_ROOT to the mac-app directory)")
        }
        let process = Process()
        process.executableURL = URL(fileURLWithPath: configuration.pythonPath)
        process.arguments = configuration.arguments
        var environment = ProcessInfo.processInfo.environment
        if let root = configuration.upstreamRoot { environment["GL_UPSTREAM"] = root }
        environment["PYTHONIOENCODING"] = "utf-8"
        process.environment = environment
        let stdout = Pipe()
        let stderr = Pipe()
        process.standardOutput = stdout
        process.standardError = stderr
        process.standardInput = FileHandle.nullDevice
        do {
            try process.run()
        } catch {
            return BridgeDiscoveryResult(candidates: [], diagnostic:
                "could not start the bridge: \(error.localizedDescription)")
        }

        // Read both pipes to EOF on their own queues, so the bound below covers the whole child
        // rather than one blocking read.
        let outBox = DataBox()
        let errBox = DataBox()
        let readers = DispatchGroup()
        readers.enter()
        DispatchQueue.global(qos: .userInitiated).async {
            outBox.set(stdout.fileHandleForReading.readDataToEndOfFile())
            readers.leave()
        }
        readers.enter()
        DispatchQueue.global(qos: .userInitiated).async {
            errBox.set(stderr.fileHandleForReading.readDataToEndOfFile())
            readers.leave()
        }

        // One deadline for the whole child: the pipes reaching EOF is not the child finishing.
        let deadline = DispatchTime.now() + timeout
        let finished = readers.wait(timeout: deadline) == .success
            && waitForExit(process, until: deadline)
        if !finished {
            // Stop it, bounded: SIGTERM, then SIGKILL, then a bounded wait for the reap.
            if process.isRunning { process.terminate() }
            if !waitForExit(process, until: .now() + killGrace) {
                kill(process.processIdentifier, SIGKILL)
                _ = waitForExit(process, until: .now() + killGrace)
            }
            _ = readers.wait(timeout: .now() + killGrace)
            try? stdout.fileHandleForReading.close()
            try? stderr.fileHandleForReading.close()
            let stopped = !process.isRunning
            let answer = "the bridge did not answer --list within \(Self.describe(timeout))"
            return BridgeDiscoveryResult(candidates: [], diagnostic: stopped
                ? answer + " and was stopped"
                : answer + "; it was signalled but could not be confirmed stopped "
                    + "(pid \(process.processIdentifier))")
        }
        try? stdout.fileHandleForReading.close()
        try? stderr.fileHandleForReading.close()

        let errData = errBox.get()
        guard process.terminationStatus == 0 else {
            let text = String(decoding: errData, as: UTF8.self)
                .trimmingCharacters(in: .whitespacesAndNewlines)
            return BridgeDiscoveryResult(candidates: [], diagnostic:
                "bridge --list exited \(process.terminationStatus): \(text)")
        }
        guard let candidates = parse(outBox.get()) else {
            return BridgeDiscoveryResult(candidates: [], diagnostic:
                "bridge --list returned no parseable candidates")
        }
        return BridgeDiscoveryResult(candidates: candidates,
                                     diagnostic: candidates.isEmpty ? "no DJI device found on USB" : nil)
    }

    /// Polls, bounded, for the child to have exited (and been reaped by Foundation).
    private static func waitForExit(_ process: Process, until deadline: DispatchTime) -> Bool {
        while process.isRunning {
            if DispatchTime.now() >= deadline { return false }
            Thread.sleep(forTimeInterval: 0.01)
        }
        return true
    }

    private static func describe(_ seconds: TimeInterval) -> String {
        seconds == seconds.rounded() ? "\(Int(seconds)) s" : String(format: "%.2f s", seconds)
    }

    /// Parses the bridge's JSON array of `{bus, port_path}` objects. Nil when the payload is not
    /// that array; an empty array is a valid "nothing found" answer.
    public static func parse(_ data: Data) -> [BridgeDeviceCandidate]? {
        guard let array = try? JSONSerialization.jsonObject(with: data) as? [[String: Any]] else {
            return nil
        }
        return array.compactMap { entry -> BridgeDeviceCandidate? in
            guard let bus = entry["bus"] as? Int, let path = entry["port_path"] as? [Int]
            else { return nil }
            return BridgeDeviceCandidate(bus: bus, portPath: path)
        }
    }

    /// A locked byte holder shared with the two reader queues.
    private final class DataBox: @unchecked Sendable {
        private let lock = NSLock()
        private var value = Data()
        func set(_ data: Data) { lock.lock(); value = data; lock.unlock() }
        func get() -> Data { lock.lock(); defer { lock.unlock() }; return value }
    }
}