import Foundation

public struct SessionProblem: Equatable, Sendable {
    public let code: String
    public let text: String

    public init(code: String, text: String) {
        self.code = code
        self.text = text
    }
}

public struct LogLine: Equatable, Sendable, Identifiable {
    public let id: Int
    public let level: LogLevel
    public let text: String

    public init(id: Int, level: LogLevel, text: String) {
        self.id = id
        self.level = level
        self.text = text
    }
}

public enum SessionKind: Equatable, Sendable {
    case stream, uninstall
}

/// Everything the UI shows about one backend run. A value: every event makes a new one.
public struct SessionSnapshot: Equatable, Sendable {
    public static let maxLogLines = 2_000

    public enum Phase: Equatable, Sendable {
        case idle
        case running(BackendState)
        case finished
        case failed(SessionProblem)
    }

    public let kind: SessionKind
    public let phase: Phase
    public let device: DeviceInfo?
    public let stats: StreamStats?
    public let picture: PictureInfo?
    public let log: [LogLine]
    /// An error event arrived; the run is still winding down (checked stop) until `exit`.
    public let pendingProblem: SessionProblem?
    private let nextLogID: Int

    public init(kind: SessionKind = .stream) {
        self.init(kind: kind, phase: .idle, device: nil, stats: nil, picture: nil, log: [],
                  pendingProblem: nil, nextLogID: 0)
    }

    private init(kind: SessionKind, phase: Phase, device: DeviceInfo?, stats: StreamStats?,
                 picture: PictureInfo?, log: [LogLine], pendingProblem: SessionProblem?, nextLogID: Int) {
        self.kind = kind
        self.phase = phase
        self.device = device
        self.stats = stats
        self.picture = picture
        self.log = log
        self.pendingProblem = pendingProblem
        self.nextLogID = nextLogID
    }

    public var isRunning: Bool {
        if case .running = phase { return true }
        return false
    }

    public var isStreaming: Bool {
        phase == .running(.streaming)
    }

    public var isStopping: Bool {
        phase == .running(.stopping)
    }

    /// Stop is offered while a run can still be interrupted: not once the goggles are being set
    /// back, and not while the receiver is being removed (the backend ignores it there anyway).
    public var canStop: Bool {
        isRunning && !isStopping && phase != .running(.uninstalling)
    }

    // MARK: - Transitions

    /// A fresh run of `kind` that keeps nothing of the previous one.
    public static func started(_ kind: SessionKind) -> SessionSnapshot {
        SessionSnapshot(kind: kind).with(phase: .running(.starting))
    }

    public func applying(_ event: BackendEvent) -> SessionSnapshot {
        switch event {
        case .state(let state):
            // The picture numbers belong to one connection: gone when it is set up again.
            let keepsNumbers = state == .streaming || state == .stopping
            return with(phase: .running(state)).with(stats: keepsNumbers ? stats : nil,
                                                      picture: keepsNumbers ? picture : nil)
        case .log(let level, let text):
            return appendingLog(level, text)
        case .device(let info):
            return with(device: info)
        case .stats(let numbers):
            return with(stats: numbers, picture: picture)
        case .picture(let info):
            return with(stats: stats, picture: info)
        case .error(let code, let text):
            return with(pendingProblem: SessionProblem(code: code, text: text)).appendingLog(.warn, text)
        case .exit(let code):
            return ended(exitCode: code)
        case .unparsed(let line):
            return appendingLog(.info, line)
        }
    }

    /// The process ended. Without an `exit` event (killed, crashed) the status code decides.
    public func ended(exitCode: Int) -> SessionSnapshot {
        if case .failed = phase { return self }
        if phase == .finished { return self }
        if let problem = pendingProblem {
            return with(phase: .failed(problem))
        }
        if exitCode != 0 {
            let text = String(localized: "The helper program ended unexpectedly (code \(exitCode)).")
            return with(phase: .failed(SessionProblem(code: "internal", text: text)))
        }
        return with(phase: .finished)
    }

    // MARK: - Copies

    private func with(phase: Phase) -> SessionSnapshot {
        SessionSnapshot(kind: kind, phase: phase, device: device, stats: stats, picture: picture, log: log,
                        pendingProblem: pendingProblem, nextLogID: nextLogID)
    }

    private func with(device: DeviceInfo) -> SessionSnapshot {
        SessionSnapshot(kind: kind, phase: phase, device: device, stats: stats, picture: picture, log: log,
                        pendingProblem: pendingProblem, nextLogID: nextLogID)
    }

    private func with(stats: StreamStats?, picture: PictureInfo?) -> SessionSnapshot {
        SessionSnapshot(kind: kind, phase: phase, device: device, stats: stats, picture: picture, log: log,
                        pendingProblem: pendingProblem, nextLogID: nextLogID)
    }

    private func with(pendingProblem: SessionProblem) -> SessionSnapshot {
        SessionSnapshot(kind: kind, phase: phase, device: device, stats: stats, picture: picture, log: log,
                        pendingProblem: pendingProblem, nextLogID: nextLogID)
    }

    private func appendingLog(_ level: LogLevel, _ text: String) -> SessionSnapshot {
        let line = LogLine(id: nextLogID, level: level, text: text)
        let kept = (log + [line]).suffix(Self.maxLogLines)
        return SessionSnapshot(kind: kind, phase: phase, device: device, stats: stats, picture: picture,
                               log: Array(kept), pendingProblem: pendingProblem, nextLogID: nextLogID + 1)
    }
}
