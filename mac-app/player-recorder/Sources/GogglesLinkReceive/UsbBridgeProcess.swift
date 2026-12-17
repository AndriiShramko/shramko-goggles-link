// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// MAC-PIPELINE: supervision of the Python USB/RNDIS transport bridge (gl_usb_bridge.py).
// The bridge is the one subprocess the receive path needs — the transport is Python (the
// reviewed MAC262 foundation); everything downstream (receive, decode, record) runs in the
// supervising process. stdout carries length-prefixed binary H.264 units; stderr carries
// JSON-line events; stdin is the parent-watch pipe (the bridge stops when it closes). This
// supervisor keeps the two channels separate, bounds every read, and reaps the child.
import Foundation
import Darwin

public struct UsbBridgeConfiguration: Sendable {
    public var pythonPath: String
    public var bridgeScriptPath: String
    public var bus: Int
    public var portPath: [Int]
    public var libusbPath: String?
    public var upstreamRoot: String?
    public var duration: Double?

    public init(pythonPath: String, bridgeScriptPath: String, bus: Int, portPath: [Int],
                libusbPath: String? = nil, upstreamRoot: String? = nil, duration: Double? = nil) {
        self.pythonPath = pythonPath
        self.bridgeScriptPath = bridgeScriptPath
        self.bus = bus
        self.portPath = portPath
        self.libusbPath = libusbPath
        self.upstreamRoot = upstreamRoot
        self.duration = duration
    }

    var arguments: [String] {
        var args = ["-B", "-s", "-u", bridgeScriptPath,
                    "--bus", String(bus), "--port-path", portPath.map(String.init).joined(separator: ","),
                    "--watch-parent"]
        if let libusbPath { args += ["--libusb", libusbPath] }
        if let duration { args += ["--duration", String(duration)] }
        return args
    }
}

/// One event from the bridge's stderr JSON channel (a subset of the backend event shape).
/// `fields` holds only JSON primitives produced by JSONSerialization on the reader thread
/// and is immutable after init; `@unchecked Sendable` states that confinement.
public struct BridgeEvent: @unchecked Sendable {
    public let event: String
    public let fields: [String: Any]
    public var state: String? { fields["state"] as? String }
    public var text: String? { fields["text"] as? String }
    public var code: String? { fields["code"] as? String }
}

/// A bounded, thread-safe transfer queue of deframed units between the bridge reader thread
/// and the pipeline read loop. A full queue sheds its oldest unit (counted) so a slow
/// pipeline never blocks the bridge reader without bound; downstream bounds still apply.
final class UnitTransferQueue: @unchecked Sendable {
    private let lock = NSLock()
    private let signal = DispatchSemaphore(value: 0)
    private var units: [Data] = []
    private var ended = false
    private let bound: Int
    private(set) var dropped = 0

    init(bound: Int = 256) { self.bound = bound }

    func push(_ unit: Data) {
        lock.lock()
        if ended { lock.unlock(); return }
        if units.count >= bound {
            units.removeFirst()
            dropped += 1
        }
        units.append(unit)
        lock.unlock()
        signal.signal()
    }

    func end() {
        lock.lock(); ended = true; lock.unlock()
        signal.signal()
    }

    /// Pops one unit, waiting up to `milliseconds`. Returns nil on EOF/cancel or timeout.
    func pop(milliseconds: Int) -> Data? {
        let deadline = DispatchTime.now() + .milliseconds(milliseconds)
        while true {
            lock.lock()
            if !units.isEmpty {
                let unit = units.removeFirst()
                lock.unlock()
                return unit
            }
            let isEnded = ended
            lock.unlock()
            if isEnded { return nil }
            if signal.wait(timeout: deadline) == .timedOut { return nil }
        }
    }

    var droppedUnits: Int { lock.lock(); defer { lock.unlock() }; return dropped }
}

/// Supervises one bridge process. The reader thread deframes stdout into the transfer queue;
/// a readability handler parses stderr events. `cancel()` closes the parent-watch stdin and
/// signals SIGINT, then the process is reaped. No descriptor or child is left behind.
public final class UsbBridgeProcess: @unchecked Sendable {
    private let configuration: UsbBridgeConfiguration
    private let process = Process()
    private let stdinPipe = Pipe()
    private let queue: UnitTransferQueue
    private let onEvent: @Sendable (BridgeEvent) -> Void
    private let onEnd: @Sendable (Int32) -> Void
    private var readerThread: Thread?
    private let lock = NSLock()
    private var started = false
    private var cancelled = false
    private var stderrBuffer = Data()

    init(configuration: UsbBridgeConfiguration,
         queue: UnitTransferQueue,
         onEvent: @escaping @Sendable (BridgeEvent) -> Void,
         onEnd: @escaping @Sendable (Int32) -> Void) {
        self.configuration = configuration
        self.queue = queue
        self.onEvent = onEvent
        self.onEnd = onEnd
    }

    public func start() throws {
        lock.lock(); defer { lock.unlock() }
        guard !started else { return }
        started = true
        process.executableURL = URL(fileURLWithPath: configuration.pythonPath)
        process.arguments = configuration.arguments
        var environment = ProcessInfo.processInfo.environment
        if let upstreamRoot = configuration.upstreamRoot { environment["GL_UPSTREAM"] = upstreamRoot }
        environment["PYTHONIOENCODING"] = "utf-8"
        process.environment = environment
        process.standardInput = stdinPipe
        let stdout = Pipe()
        let stderr = Pipe()
        process.standardOutput = stdout
        process.standardError = stderr

        stderr.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            if data.isEmpty {
                handle.readabilityHandler = nil
                return
            }
            self?.consumeStderr(data)
        }
        process.terminationHandler = { [weak self] proc in
            let code = proc.terminationStatus
            // Drain any buffered stderr (e.g. the terminal `ended` event) before clearing the
            // handler, so a deliberate duration completion is never lost to a teardown race.
            stderr.fileHandleForReading.readabilityHandler = nil
            let remaining = stderr.fileHandleForReading.availableData
            if !remaining.isEmpty { self?.consumeStderr(remaining) }
            self?.queue.end()
            self?.onEnd(code)
        }
        try process.run()
        // Hold the parent-watch stdin open for the life of the run; cancel closes it.
        let readEnd = stdout.fileHandleForReading
        let thread = Thread { [weak self] in
            self?.readFrames(readEnd)
        }
        thread.name = "usb-bridge-reader"
        thread.stackSize = 1 << 20
        readerThread = thread
        thread.start()
    }

    /// Deframes stdout: [4-byte LE length][payload]. Bounded: a length above the cap is a
    /// protocol error that ends the stream (never an unbounded allocation).
    private func readFrames(_ handle: FileHandle) {
        let maxUnit = 16 << 20
        var pending = Data()
        while true {
            lock.lock(); let isCancelled = cancelled; lock.unlock()
            if isCancelled { break }
            let data = handle.availableData
            if data.isEmpty { break }   // EOF: the bridge closed stdout
            pending.append(data)
            while true {
                guard pending.count >= 4 else { break }
                let length = pending.withUnsafeBytes { raw -> Int in
                    let b = raw.bindMemory(to: UInt8.self)
                    return Int(b[0]) | Int(b[1]) << 8 | Int(b[2]) << 16 | Int(b[3]) << 24
                }
                guard length >= 0, length <= maxUnit else {
                    queue.end()
                    return
                }
                guard pending.count >= 4 + length else { break }
                let unit = pending.subdata(in: 4..<(4 + length))
                pending.removeSubrange(0..<(4 + length))
                queue.push(unit)
            }
        }
        queue.end()
    }

    private func consumeStderr(_ data: Data) {
        lock.lock()
        stderrBuffer.append(data)
        var lines: [Data] = []
        while let range = stderrBuffer.firstRange(of: Data([0x0A])) {
            lines.append(stderrBuffer.subdata(in: stderrBuffer.startIndex..<range.lowerBound))
            stderrBuffer.removeSubrange(stderrBuffer.startIndex...range.lowerBound)
        }
        lock.unlock()
        for line in lines {
            guard !line.isEmpty,
                  let object = try? JSONSerialization.jsonObject(with: line) as? [String: Any],
                  let event = object["event"] as? String else { continue }
            onEvent(BridgeEvent(event: event, fields: object))
        }
    }

    /// The checked stop: close the parent-watch stdin (the bridge stops itself) and signal
    /// SIGINT. Idempotent. The termination handler reaps the child and ends the queue.
    public func cancel() {
        lock.lock()
        guard started, !cancelled else { lock.unlock(); return }
        cancelled = true
        lock.unlock()
        try? stdinPipe.fileHandleForWriting.close()
        if process.isRunning { kill(process.processIdentifier, SIGINT) }
    }

    public var isRunning: Bool { process.isRunning }
}