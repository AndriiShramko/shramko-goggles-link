// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Supervision of the Python USB/RNDIS transport bridge (gl_usb_bridge.py).
// The bridge is the one subprocess the receive path needs — the transport is Python (the
// tools/goggles-recv transport); everything downstream (receive, decode, record) runs in the
// supervising process. stdout carries length-prefixed binary H.264 units; stderr carries
// JSON-line events; stdin is the parent-watch pipe (the bridge stops when it closes). This
// supervisor keeps the two channels separate, bounds every read, and reaps the child.
//
// Ownership (one writer, one cut):
//   * The reader thread is the ONLY producer of the transfer queue and the only place that
//     ends it. It reads stdout to EOF, so every byte the child wrote is deframed and queued
//     before the queue is closed. (Ending the queue from the termination handler instead
//     races the reader — and since a push after `end()` is refused, the units still in the
//     pipe were silently dropped at every natural end.)
//   * A second reader thread drains stderr (the JSON event channel) to EOF. The termination
//     handler owns the exit code: it waits, bounded (`stderrDrainBound`), for that EOF before
//     it records the code, so every event the child wrote (its `ended` announcement and final
//     stats) has been delivered before `onEnd`. It does not touch the queue; it reports the
//     code once the stdout reader has finished, so `onEnd` always follows the last unit.
//   * `requestStop()` asks the child to stop producing (stdin close + SIGINT) and keeps
//     reading: a graceful Stop then records everything the transport had already produced.
//     `cancel()` additionally abandons the read and escalates (SIGTERM at +2 s, SIGKILL at
//     +4 s). Neither call waits.
//   * `waitForReportedEnd(timeout:)` is the reaping contract the owners rely on: it returns
//     true only once the child has been reaped AND `onEnd` has returned (so the owner has
//     recorded the exit code). Stdout EOF alone never satisfies it. The owner decides how
//     long to wait; `escalationCompleteAfter` says when the last escalation signal is sent.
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
///
/// `end()` means "the producer is finished and every unit it produced has been pushed".
/// Units queued before `end()` are still popped; a push after it is refused and counted
/// (`refusedAfterEnd`) instead of vanishing.
final class UnitTransferQueue: @unchecked Sendable {
    private let lock = NSLock()
    private let signal = DispatchSemaphore(value: 0)
    /// Each unit with its frame number: its 1-based position in the bridge's stdout frame
    /// stream, which is also the bridge's own count of units written. Loss attribution for a
    /// recording uses these numbers, never arrival times.
    private var units: [(frame: Int, data: Data)] = []
    private var nextFrame = 1
    private var payloadBytes = 0
    /// Frame numbers this queue shed, as merged ranges: exact positions of consumer-side loss.
    private(set) var shedFrameRanges: [ClosedRange<Int>] = []
    private var bytes = 0
    private var ended = false
    private let bound: Int
    private let maxBytes: Int
    private(set) var dropped = 0
    /// Bytes shed with those units: the same events, at the stage that lost them.
    private(set) var droppedBytes = 0
    /// Units offered after `end()`: a supervisor bug if it ever happens, so it is visible.
    private(set) var refusedAfterEnd = 0

    /// Both bounds are explicit: a count bound alone allows 256 × the 16 MiB frame cap
    /// in theory, which is not a memory bound anyone can rely on. The oldest units are shed
    /// first, and both classes are counted.
    init(bound: Int = 256, maxBytes: Int = 64 << 20) {
        self.bound = bound
        self.maxBytes = maxBytes
    }

    func push(_ unit: Data) {
        lock.lock()
        let frame = nextFrame
        nextFrame += 1
        payloadBytes += unit.count
        if ended {
            refusedAfterEnd += 1
            lock.unlock()
            return
        }
        while !units.isEmpty && (units.count >= bound || bytes + unit.count > maxBytes) {
            let shed = units.removeFirst()
            dropped += 1
            droppedBytes += shed.data.count
            bytes -= shed.data.count
            if let last = shedFrameRanges.last, last.upperBound + 1 == shed.frame {
                shedFrameRanges[shedFrameRanges.count - 1] = last.lowerBound...shed.frame
            } else {
                shedFrameRanges.append(shed.frame...shed.frame)
            }
        }
        units.append((frame, unit))
        bytes += unit.count
        lock.unlock()
        signal.signal()
    }

    func end() {
        lock.lock(); ended = true; lock.unlock()
        signal.signal()
    }

    /// Pops one unit, waiting up to `milliseconds`. Returns nil on EOF/cancel or timeout.
    func pop(milliseconds: Int) -> Data? { popFrame(milliseconds: milliseconds)?.data }

    /// Pops one unit with its frame number, waiting up to `milliseconds`.
    func popFrame(milliseconds: Int) -> (frame: Int, data: Data)? {
        let deadline = DispatchTime.now() + .milliseconds(milliseconds)
        while true {
            lock.lock()
            if !units.isEmpty {
                let unit = units.removeFirst()
                bytes -= unit.data.count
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
    var shedFrames: [ClosedRange<Int>] { lock.lock(); defer { lock.unlock() }; return shedFrameRanges }
    var droppedUnitBytes: Int { lock.lock(); defer { lock.unlock() }; return droppedBytes }
    var refusedAfterEndUnits: Int { lock.lock(); defer { lock.unlock() }; return refusedAfterEnd }
    /// True once the producer has finished AND nothing it produced is left to consume.
    var isEndedAndDrained: Bool {
        lock.lock(); defer { lock.unlock() }
        return ended && units.isEmpty
    }
    /// Units the producer delivered that no consumer has taken yet.
    var pendingUnits: Int { lock.lock(); defer { lock.unlock() }; return units.count }
    var isEnded: Bool { lock.lock(); defer { lock.unlock() }; return ended }
    /// Payload bytes before transfer shedding, excluding the length headers.
    var bytesDelivered: Int { lock.lock(); defer { lock.unlock() }; return payloadBytes }
    /// Frames the bridge delivered: every deframed unit this queue was offered, numbered —
    /// including the ones it later shed (the bridge wrote and counted all of them). The
    /// terminal statistics' own `units` watermark must match this count to be usable evidence;
    /// sheds are attributed separately, at their exact positions.
    var framesDelivered: Int { lock.lock(); defer { lock.unlock() }; return nextFrame - 1 }
}

/// Supervises one bridge process. The reader thread deframes stdout into the transfer queue;
/// a readability handler parses stderr events. `requestStop()` closes the parent-watch stdin
/// and signals SIGINT but keeps reading stdout to EOF, so a graceful stop records everything
/// the bridge had already produced. `cancel()` is the destructive stop: it abandons the read,
/// ends the queue and reaps the child. No descriptor or child is left behind.
public final class UsbBridgeProcess: @unchecked Sendable {
    private let configuration: UsbBridgeConfiguration
    private let process = Process()
    private let stdinPipe = Pipe()
    private let stdoutPipe = Pipe()
    private let stderrPipe = Pipe()
    private let queue: UnitTransferQueue
    private let onEvent: @Sendable (BridgeEvent) -> Void
    private let onEnd: @Sendable (Int32) -> Void
    private var readerThread: Thread?
    private let lock = NSLock()
    private var started = false
    private var stopRequested = false
    private var cancelled = false
    private var stderrBuffer = Data()
    /// Set by the reader thread: stdout reached EOF (or the read was abandoned).
    private var stdoutFinished = false
    /// Set by the termination handler once the child has been reaped.
    private var exitStatus: Int32?
    /// The one and only `onEnd` delivery.
    private var reported = false
    /// Set when the length framing itself could not be trusted. The frame stream is
    /// corrupt from that point, so the stream must end as a failure, never as a clean EOF.
    private var protocolError: String?
    /// The supervisor keeps itself alive until the child has been stopped, drained and
    /// reported. A caller that drops its reference (a failed start, a discarded session) must
    /// not leave a running child or an unreaped one behind; the reference is cleared exactly
    /// once, in `finishIfDrained()`.
    private var selfReference: UsbBridgeProcess?
    /// Entered once the child is running; left once, after `onEnd` returned.
    private let endGroup = DispatchGroup()
    private var endGroupEntered = false

    /// When the last escalation signal (SIGKILL) is sent after `cancel()`.
    public static let escalationCompleteAfter: TimeInterval = 4.0
    /// How long the termination handler waits for the child's stderr to reach EOF. A child's
    /// stderr ends when it exits; only a descendant still holding the descriptor delays it, and
    /// then the exit is reported anyway after this bound.
    static let stderrDrainBound: TimeInterval = 1.0
    /// Signalled once by the stderr reader at EOF.
    private let stderrDone = DispatchSemaphore(value: 0)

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
        process.standardOutput = stdoutPipe
        process.standardError = stderrPipe

        process.terminationHandler = { [weak self] proc in
            guard let self else { return }
            // Every event the child wrote (its terminal `ended` announcement and final stats)
            // is parsed before the exit is recorded: the stderr reader reaches EOF once the
            // child has exited. Bounded, so a descendant holding stderr cannot hold the report;
            // when the bound expires that is recorded (`eventChannelIncomplete`), because the
            // final events may then be missing and the run's completion cannot be confirmed.
            let drained = self.stderrDone.wait(timeout: .now() + Self.stderrDrainBound) == .success
            self.lock.lock()
            if !drained { self.eventsIncomplete = true }
            self.exitStatus = proc.terminationStatus
            self.lock.unlock()
            // Report only after the reader has consumed stdout to EOF: the exit code must
            // never overtake the last unit the child wrote.
            self.finishIfDrained()
        }
        try process.run()
        // From here the supervisor owns itself until the child is reaped and reported. The
        // group is entered before the reader thread exists, so the report (which needs the
        // reader's EOF) can never leave it first.
        selfReference = self
        endGroup.enter()
        endGroupEntered = true
        // Hold the parent-watch stdin open for the life of the run; a stop closes it.
        let readEnd = stdoutPipe.fileHandleForReading
        let thread = Thread { [weak self] in
            self?.readFrames(readEnd)
        }
        thread.name = "usb-bridge-reader"
        thread.stackSize = 1 << 20
        readerThread = thread
        thread.start()
        // The event channel is read to EOF on its own thread, in order, and then signalled.
        let eventEnd = stderrPipe.fileHandleForReading
        let done = stderrDone
        let events = Thread { [weak self] in
            while true {
                let data = eventEnd.availableData
                if data.isEmpty { break }
                self?.consumeStderr(data)
            }
            done.signal()
        }
        events.name = "usb-bridge-events"
        events.stackSize = 1 << 19
        events.start()
    }

    /// Deframes stdout: [4-byte LE length][payload]. Bounded: a length above the cap is a
    /// protocol error that ends the stream (never an unbounded allocation). This thread is the
    /// only place that ends the transfer queue, and it does so only after stdout reached EOF
    /// (or the read was abandoned by `cancel()`), so a push can never be refused at the tail.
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
                    // A protocol error: the frame stream cannot be trusted from here. It is
                    // reported as a terminal error event before the queue ends, so the
                    // pipeline disposes of the run as a failure instead of a clean end.
                    let detail = "declared frame length \(length) is outside 0...\(maxUnit) "
                        + "(the framing cannot be trusted)"
                    // The failure is delivered (and latched by the owner) BEFORE the reader is
                    // marked finished, so a concurrent exit report can never be classified
                    // ahead of it.
                    lock.lock(); protocolError = detail; lock.unlock()
                    onEvent(BridgeEvent(event: "error",
                                        fields: ["v": 1, "code": "bridge_protocol", "text": detail]))
                    lock.lock(); stdoutFinished = true; lock.unlock()
                    queue.end()
                    finishIfDrained()
                    return
                }
                guard pending.count >= 4 + length else { break }
                let unit = pending.subdata(in: 4..<(4 + length))
                pending.removeSubrange(0..<(4 + length))
                queue.push(unit)
            }
        }
        lock.lock()
        let truncatedTail = pending.count
        let wasCancelled = cancelled
        lock.unlock()
        if truncatedTail > 0, !wasCancelled {
            // The child stopped in the middle of a frame. The length framing can no longer
            // be trusted for the tail, and the stream the transport produced is incomplete.
            // Delivered before the reader is marked finished (see above).
            let detail = "the bridge stopped after \(truncatedTail) byte(s) of an incomplete frame"
            lock.lock(); protocolError = detail; lock.unlock()
            onEvent(BridgeEvent(event: "error",
                                fields: ["v": 1, "code": "bridge_protocol", "text": detail]))
        }
        lock.lock(); stdoutFinished = true; lock.unlock()
        queue.end()
        finishIfDrained()
    }

    /// Called by the reader and by the termination handler. Reports exactly once, and only
    /// when stdout has been drained so the last unit is always delivered before `onEnd`.
    private func finishIfDrained() {
        lock.lock()
        guard !reported, stdoutFinished, let code = exitStatus else { lock.unlock(); return }
        reported = true
        selfReference = nil
        let entered = endGroupEntered
        lock.unlock()
        onEnd(code)
        if entered { endGroup.leave() }
    }

    /// Waits, bounded, until the child has been reaped and `onEnd` has returned. True when that
    /// happened (or no child was ever started); false when the bound elapsed first, in which
    /// case the child may still be running and the owner must not report a clean completion.
    public func waitForReportedEnd(timeout: TimeInterval) -> Bool {
        lock.lock(); let entered = endGroupEntered; lock.unlock()
        guard entered else { return true }
        return endGroup.wait(timeout: .now() + max(0, timeout)) == .success
    }

    /// The child's process identifier (for diagnostics), or nil before it was started.
    /// True when the child's event channel had not reached EOF within `stderrDrainBound`
    /// of its exit: events it wrote last (its final statistics, its `ended` line) may not
    /// have been parsed. Set before the exit is reported.
    public var eventChannelIncomplete: Bool { lock.lock(); defer { lock.unlock() }; return eventsIncomplete }
    private var eventsIncomplete = false

    public var childProcessIdentifier: Int32? {
        lock.lock(); defer { lock.unlock() }
        return endGroupEntered ? process.processIdentifier : nil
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
            guard !line.isEmpty else { continue }
            guard let object = try? JSONSerialization.jsonObject(with: line) as? [String: Any],
                  let event = object["event"] as? String else {
                // An unreadable event line is evidence in itself: it could
                // have been the bridge's final statistics (or a loss report), so its arrival
                // is counted — the owner decides what an untrusted channel means, never a
                // silent skip. Empty lines stay tolerated (a bare newline carries nothing).
                lock.lock(); malformedEventLines += 1; lock.unlock()
                continue
            }
            onEvent(BridgeEvent(event: event, fields: object))
        }
    }

    /// Non-empty stderr lines that could not be parsed as an event (JSON object with an
    /// `event` name). While any of these arrived, the bridge's terminal
    /// statistics cannot be trusted — a malformed line may have replaced them.
    public var malformedEventLineCount: Int {
        lock.lock(); defer { lock.unlock() }; return malformedEventLines
    }
    private var malformedEventLines = 0

    /// The graceful stop: ask the child to stop producing and keep reading what it already
    /// wrote, then its stdout EOF ends the transfer queue. Idempotent. The child stops on the
    /// closed parent-watch stdin and SIGINT (its documented checked stop); this never waits.
    public func requestStop() {
        lock.lock()
        guard started, !stopRequested else { lock.unlock(); return }
        stopRequested = true
        lock.unlock()
        try? stdinPipe.fileHandleForWriting.close()
        if process.isRunning { kill(process.processIdentifier, SIGINT) }
    }

    /// The destructive stop: abandon the read and stop the child. The reader thread still ends
    /// the queue (it is the only producer) and the termination handler still reaps the child and
    /// reports the real exit code; nothing is fabricated here. Idempotent.
    ///
    /// A Cancel is bounded: stdin close + SIGINT first (the bridge's documented checked stop),
    /// then SIGTERM and SIGKILL if the child has not ended. A child that ignores both is not
    /// left running — it is ours, the run is being discarded, and the supervisor must still
    /// reap it. The escalation never applies to the graceful `requestStop()`, which waits for
    /// the child's own stop so the already-delivered stdout can be drained.
    public func cancel() {
        lock.lock()
        guard started, !cancelled else { lock.unlock(); return }
        cancelled = true
        stopRequested = true
        let pid = process.processIdentifier
        let needsSignal = process.isRunning
        lock.unlock()
        try? stdinPipe.fileHandleForWriting.close()
        if needsSignal { kill(pid, SIGINT) }
        escalateIfNeeded(pid: pid)
    }

    /// SIGTERM at +2 s and SIGKILL at +4 s, unless the child has already ended and been
    /// reported. Bounded: two checks, each one signal, nothing is retried afterwards.
    private func escalateIfNeeded(pid: pid_t) {
        let steps: [(Double, Int32)] = [(2.0, SIGTERM), (Self.escalationCompleteAfter, SIGKILL)]
        for (delay, number) in steps {
            DispatchQueue.global(qos: .utility).asyncAfter(
                deadline: .now() + delay) { [weak self] in
                guard let self else { return }
                self.lock.lock()
                let finished = self.reported
                self.lock.unlock()
                if !finished, self.process.isRunning { kill(pid, number) }
            }
        }
    }

    public var isRunning: Bool { process.isRunning }
    /// True when the child died from the very SIGINT this supervisor sent for a stop it was
    /// asked to perform. That is a successful stop, not a bridge failure (the bridge's checked
    /// stop handles SIGINT; a child killed by it before it installed its handler is still gone
    /// because we asked it to go).
    public var terminatedByRequestedStop: Bool {
        lock.lock()
        let asked = stopRequested && !cancelled
        lock.unlock()
        guard asked, process.terminationReason == .uncaughtSignal else { return false }
        return Int32(process.terminationStatus) == SIGINT
    }
    /// Why the length framing could not be trusted, or nil.
    public var protocolErrorDescription: String? {
        lock.lock(); defer { lock.unlock() }; return protocolError
    }
    /// True once `requestStop()` (the graceful stop) has been asked for.
    public var isStopRequested: Bool { lock.lock(); defer { lock.unlock() }; return stopRequested }
    public var hasReportedEnd: Bool { lock.lock(); defer { lock.unlock() }; return reported }
}