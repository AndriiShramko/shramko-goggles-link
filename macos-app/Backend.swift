import Darwin
import Foundation

enum BackendEventKind: String, Decodable, Sendable {
    case ready, receiver, encoder, transport, disconnected
    case average = "session_average"
    case complete = "sender_complete"
    case error = "sender_error"
}

struct BackendEvent: Decodable, Sendable {
    let event: BackendEventKind
    var elapsed_seconds: Double?
    var send_fps: Double?
    var avg_capture_fps: Double?
    var avg_encode_fps: Double?
    var latency_p95_ms: Double?
    var repeated_frames: Int?
    var skipped_frames: Int?
    var missed_slots: Int?
    var capture_fps: Double?
    var encode_fps: Double?
    var latency_ms: Double?
    var bitrate_mbps: Double?
    var average_mbps: Double?
    var peak_mbps: Double?
    var sample_seconds: Double?
    var sent: Int?
    var frame_reports: Int?
    var dropped: Int?
    var decoder: Int?
    var version: Int?
    var fb_w: Int?
    var fb_h: Int?
    var message: String?

    var signalsReadiness: Bool { event == .ready || (event == .encoder && (encode_fps ?? 0) > 0) }

    static func decode(_ line: String) -> Self? {
        try? JSONDecoder().decode(Self.self, from: Data(line.utf8))
    }
}

/// Assemble newline-delimited records without letting an oversized record grow the buffer.
struct BackendLines {
    private var pending = Data()
    private var overflow = false
    private let limit = 8192

    mutating func append(_ bytes: Data, deliver: (String) -> Void) {
        for byte in bytes {
            if byte == 10 {
                finish(deliver: deliver)
            } else if pending.count < limit {
                pending.append(byte)
            } else {
                overflow = true
            }
        }
    }

    mutating func finish(deliver: (String) -> Void) {
        if overflow {
            deliver("Diagnostic line exceeded 8192 bytes and was omitted.")
        } else if !pending.isEmpty {
            deliver(String(decoding: pending, as: UTF8.self))
        }
        pending.removeAll(keepingCapacity: true)
        overflow = false
    }
}

enum BackendOutput: Sendable {
    case event(BackendEvent)
    case diagnostic(String)
    case startupTimedOut
}

/// A backend stays in its assigned process group and emits normalized readiness and result records.
struct BackendCommand: Sendable {
    let executable: String
    let arguments: [String]
    let directory: URL
    let logDirectory: URL
    let interpret: @Sendable (String) -> BackendOutput
    var watchesSupervisorOnStdin = false
}

enum BackendExit: Equatable, Sendable {
    case exited(Int32)
    case signaled(Int32)
    case cancelled
    case startupTimedOut
    case failed(String)
}

struct BackendDeadlines: Sendable {
    var startup: Duration = .seconds(20)
    var stop: Duration = .seconds(5)
    var drain: Duration = .milliseconds(500)
}

/// Keep diagnostics bounded and retain the newest event of each kind, even during a log burst.
final class PendingOutput: @unchecked Sendable {
    private let lock = NSLock()
    private var diagnostics: [String] = []
    private var events: [BackendEvent] = []
    private var timedOut = false
    private var scheduled = false
    private let deliver: @MainActor @Sendable ([BackendOutput]) -> Void

    init(deliver: @escaping @MainActor @Sendable ([BackendOutput]) -> Void) {
        self.deliver = deliver
    }

    func append(_ output: BackendOutput) {
        lock.lock()
        switch output {
        case .event(let event):
            events.removeAll { $0.event == event.event }
            events.append(event)
        case .diagnostic(let line):
            if diagnostics.count == 200 { diagnostics.removeFirst() }
            diagnostics.append(String(line.prefix(2048)))
        case .startupTimedOut:
            timedOut = true
        }
        let schedule = !scheduled
        scheduled = true
        lock.unlock()
        if schedule {
            DispatchQueue.main.async {
                self.deliver(self.take())
            }
        }
    }

    private func take() -> [BackendOutput] {
        lock.lock()
        defer { lock.unlock() }
        var batch = diagnostics.map(BackendOutput.diagnostic)
        if timedOut { batch.append(.startupTimedOut) }
        batch += events.map(BackendOutput.event)
        diagnostics.removeAll(keepingCapacity: true)
        events.removeAll(keepingCapacity: true)
        timedOut = false
        scheduled = false
        return batch
    }
}

/// A one-shot process owner. Only the worker touches process IDs and file descriptors.
final class BackendProcess: @unchecked Sendable {
    private let lock = NSLock()
    private var started = false
    private var cancelled = false
    private let deadlines: BackendDeadlines

    init(deadlines: BackendDeadlines = .init()) {
        self.deadlines = deadlines
    }

    @discardableResult
    func start(prepare: @escaping @Sendable () throws -> BackendCommand,
               output: @escaping @Sendable (BackendOutput) -> Void,
               done: @escaping @MainActor @Sendable (BackendExit) -> Void) -> Bool {
        lock.lock()
        defer { lock.unlock() }
        guard !started else { return false }
        started = true
        DispatchQueue.global(qos: .userInitiated).async {
            let exit = self.startAndWait(prepare: prepare, output: output)
            DispatchQueue.main.async { done(exit) }
        }
        return true
    }

    func stop() {
        lock.lock()
        cancelled = true
        lock.unlock()
    }

    private var stopRequested: Bool {
        lock.lock()
        defer { lock.unlock() }
        return cancelled
    }

    private func startAndWait(prepare: () throws -> BackendCommand, output: (BackendOutput) -> Void) -> BackendExit {
        let startupDeadline = ContinuousClock.now + deadlines.startup
        guard !stopRequested else { return .cancelled }
        let command: BackendCommand
        do {
            command = try prepare()
        } catch {
            return stopRequested ? .cancelled : .failed(error.localizedDescription)
        }
        do {
            return try run(command, startupDeadline: startupDeadline, output: output)
        } catch {
            return .failed(error.localizedDescription)
        }
    }

    private func run(_ command: BackendCommand, startupDeadline: ContinuousClock.Instant,
                     output: (BackendOutput) -> Void) throws -> BackendExit {
        guard !stopRequested else { return .cancelled }
        try FileManager.default.createDirectory(at: command.logDirectory, withIntermediateDirectories: true)
        let lease = try acquireLease(in: command.logDirectory)
        var reapingInBackground = false
        defer { if !reapingInBackground { close(lease) } }
        let log = openLog(in: command.logDirectory, output: output)
        defer { try? log?.close() }

        var descriptors: [Int32] = [-1, -1]
        guard pipe(&descriptors) == 0 else { throw ProcessFailure("Could not create the diagnostic pipe", errno) }
        let readEnd = descriptors[0]
        let writeEnd = descriptors[1]
        defer { close(readEnd) }
        guard fcntl(readEnd, F_SETFL, O_NONBLOCK) == 0 else {
            let error = errno
            close(writeEnd)
            throw ProcessFailure("Could not configure the diagnostic pipe", error)
        }
        if stopRequested {
            close(writeEnd)
            return .cancelled
        }
        if ContinuousClock.now >= startupDeadline {
            close(writeEnd)
            return .startupTimedOut
        }
        // The Simulation fixture blocks on stdin. This worker holds the only writer, so
        // the fixture sees EOF even if the operating system kills the app before cleanup.
        var lifetime: [Int32] = [-1, -1]
        defer { if lifetime[1] >= 0 { close(lifetime[1]) } }
        let pid: pid_t
        do {
            defer { close(writeEnd) }
            if command.watchesSupervisorOnStdin {
                guard pipe(&lifetime) == 0 else { throw ProcessFailure("Could not create the lifetime pipe", errno) }
            }
            defer { if lifetime[0] >= 0 { close(lifetime[0]) } }
            if lifetime[1] >= 0 && fcntl(lifetime[1], F_SETFD, FD_CLOEXEC) == -1 {
                throw ProcessFailure("Could not configure the lifetime pipe", errno)
            }
            pid = try spawn(command, readEnd: readEnd, writeEnd: writeEnd, lifetimeRead: lifetime[0])
        }

        var lines = BackendLines()
        var loggedBytes = 0
        var ready = false
        var reachedEOF = false
        var stopCause: BackendExit?
        var killAt: ContinuousClock.Instant?
        var reapDeadline: ContinuousClock.Instant?
        var drainUntil: ContinuousClock.Instant?
        var status: Int32 = 0
        var buffer = [UInt8](repeating: 0, count: 8192)

        func relay(_ line: String) {
            let data = Data((line + "\n").utf8)
            if loggedBytes + data.count <= 512 * 1024 {
                try? log?.write(contentsOf: data)
                loggedBytes += data.count
            }
            let record = command.interpret(line)
            if case .event(let event) = record, event.signalsReadiness {
                ready = true
            }
            output(record)
        }

        while true {
            let now = ContinuousClock.now
            // Leave an exited leader waitable so its group ID cannot be recycled during cleanup.
            if drainUntil == nil, try hasExited(pid) {
                kill(-pid, SIGKILL)
                drainUntil = now + deadlines.drain
            }
            if drainUntil == nil {
                if stopCause == nil {
                    if stopRequested {
                        stopCause = .cancelled
                    } else if !ready && now >= startupDeadline {
                        stopCause = .startupTimedOut
                        output(.startupTimedOut)
                    }
                    if stopCause != nil {
                        kill(pid, SIGTERM)
                        killAt = now + deadlines.stop
                    }
                }
                if let deadline = killAt, now >= deadline {
                    kill(-pid, SIGKILL)
                    killAt = nil
                    reapDeadline = now + .seconds(1)
                }
                if let reapDeadline, now >= reapDeadline {
                    // Preserve the lease if the OS has not finished terminating the process.
                    reapingInBackground = true
                    DispatchQueue.global(qos: .utility).async {
                        defer { close(lease) }
                        while waitpid(pid, nil, 0) < 0 && errno == EINTR {}
                    }
                    throw ProcessFailure("The sender did not exit after forced termination. Cleanup is still pending.", 0)
                }
            } else if let drainUntil, reachedEOF || now >= drainUntil {
                break
            }

            // Bound the work per iteration so noisy subprocesses cannot starve deadlines.
            if !reachedEOF {
                var descriptor = pollfd(fd: readEnd, events: Int16(POLLIN), revents: 0)
                if poll(&descriptor, 1, 25) > 0 {
                    let count = read(readEnd, &buffer, buffer.count)
                    if count > 0 {
                        lines.append(Data(buffer.prefix(count)), deliver: relay)
                    } else if count == 0 || (errno != EINTR && errno != EAGAIN) {
                        reachedEOF = true
                    }
                }
            } else {
                poll(nil, 0, 25)
            }
        }

        lines.finish(deliver: relay)
        while waitpid(pid, &status, 0) < 0 {
            if errno != EINTR { throw ProcessFailure("Could not reap the backend", errno) }
        }
        if let stopCause { return stopCause }
        if stopRequested { return .cancelled }
        let signal = status & 0x7f
        return signal == 0 ? .exited((status >> 8) & 0xff) : .signaled(signal)
    }

    private func hasExited(_ pid: pid_t) throws -> Bool {
        var info = siginfo_t()
        if waitid(P_PID, id_t(pid), &info, WEXITED | WNOHANG | WNOWAIT) == 0 {
            return info.si_pid == pid
        }
        if errno != EINTR { throw ProcessFailure("Could not inspect the backend exit", errno) }
        return false
    }

    private func acquireLease(in directory: URL) throws -> Int32 {
        let path = directory.appendingPathComponent("session.lock").path
        let fd = open(path, O_CREAT | O_RDWR | O_CLOEXEC, 0o600)
        guard fd >= 0 else { throw ProcessFailure("Could not open the session lock", errno) }
        guard flock(fd, LOCK_EX | LOCK_NB) == 0 else {
            let error = errno
            close(fd)
            let message = error == EWOULDBLOCK
                ? "Another app session owns this checkout."
                : "Could not lock this checkout's backend."
            throw ProcessFailure(message, error == EWOULDBLOCK ? 0 : error)
        }
        return fd
    }

    private func openLog(in directory: URL, output: (BackendOutput) -> Void) -> FileHandle? {
        let url = directory.appendingPathComponent("latest.log")
        do {
            try Data().write(to: url, options: .atomic)
            return try FileHandle(forWritingTo: url)
        } catch {
            output(.diagnostic("Cannot open the diagnostics log: \(error.localizedDescription)"))
            return nil
        }
    }

    private func spawn(_ command: BackendCommand, readEnd: Int32, writeEnd: Int32, lifetimeRead: Int32) throws -> pid_t {
        var attributes: posix_spawnattr_t?
        var actions: posix_spawn_file_actions_t?
        func check(_ code: Int32) throws {
            if code != 0 { throw ProcessFailure("Could not start \(command.executable)", code) }
        }
        try check(posix_spawnattr_init(&attributes))
        defer { posix_spawnattr_destroy(&attributes) }
        try check(posix_spawn_file_actions_init(&actions))
        defer { posix_spawn_file_actions_destroy(&actions) }

        // libdispatch worker threads can mask signals. Give the child normal signal delivery.
        var mask = sigset_t()
        var defaults = sigset_t()
        sigemptyset(&mask)
        sigemptyset(&defaults)
        for signal in [SIGTERM, SIGINT, SIGPIPE, SIGCHLD] { sigaddset(&defaults, signal) }
        try check(posix_spawnattr_setsigmask(&attributes, &mask))
        try check(posix_spawnattr_setsigdefault(&attributes, &defaults))
        let flags = POSIX_SPAWN_SETPGROUP | POSIX_SPAWN_CLOEXEC_DEFAULT
            | POSIX_SPAWN_SETSIGMASK | POSIX_SPAWN_SETSIGDEF
        try check(posix_spawnattr_setflags(&attributes, Int16(flags)))
        try check(posix_spawnattr_setpgroup(&attributes, 0))
        try check(posix_spawn_file_actions_addchdir_np(&actions, command.directory.path))
        if lifetimeRead >= 0 {
            try check(posix_spawn_file_actions_adddup2(&actions, lifetimeRead, STDIN_FILENO))
            try check(posix_spawn_file_actions_addclose(&actions, lifetimeRead))
        } else {
            try check(posix_spawn_file_actions_addopen(&actions, STDIN_FILENO, "/dev/null", O_RDONLY, 0))
        }
        try check(posix_spawn_file_actions_addclose(&actions, readEnd))
        try check(posix_spawn_file_actions_adddup2(&actions, writeEnd, STDOUT_FILENO))
        try check(posix_spawn_file_actions_adddup2(&actions, writeEnd, STDERR_FILENO))
        try check(posix_spawn_file_actions_addclose(&actions, writeEnd))

        var arguments = ([command.executable] + command.arguments).map { strdup($0) }
        defer { for argument in arguments { free(argument) } }
        guard arguments.allSatisfy({ $0 != nil }) else { throw ProcessFailure("Could not prepare launch", ENOMEM) }
        arguments.append(nil)
        var pid: pid_t = 0
        try check(posix_spawn(&pid, command.executable, &actions, &attributes, &arguments, environ))
        return pid
    }
}

private struct ProcessFailure: LocalizedError {
    let message: String
    let code: Int32

    init(_ message: String, _ code: Int32) {
        self.message = message
        self.code = code
    }

    var errorDescription: String? {
        code == 0 ? message : "\(message): \(String(cString: strerror(code)))."
    }
}
