import AppKit
import CoreGraphics
import ScreenCaptureKit
import SwiftUI

enum Input: String, CaseIterable, Identifiable {
    case synthetic = "Test pattern", desktop = "Display", window = "Application window"
    var id: Self { self }

}

struct CaptureSource: Identifiable {
    let id: UInt32
    let title: String
}

enum StreamingState: String {
    case idle = "Idle", starting = "Starting", streaming = "Running"
    case stopping = "Stopping", stopped = "Stopped", completed = "Completed", failed = "Failed"
    case disconnected = "Disconnected"

    var active: Bool { self == .starting || self == .streaming || self == .stopping }
}

@MainActor
final class Session: ObservableObject {
    @Published private(set) var state: StreamingState = .idle
    var connection: String {
        switch state {
        case .starting: return "Connecting to Simulation"
        case .streaming: return "Simulated receiver"
        case .stopping: return "Closing Simulation"
        default: return "Disconnected"
        }
    }
    @Published var logFolder: URL?
    @Published var targetBitrate: Int?
    let buildIdentity = "v\(Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "dev") · \(Bundle.main.object(forInfoDictionaryKey: "ShramkoGitRevision") as? String ?? "unknown")"
    @Published var average: BackendEvent?
    @Published var startedAt: ContinuousClock.Instant?
    @Published var stoppedAt: ContinuousClock.Instant?
    @Published var duration: Int?
    @Published var receiver: BackendEvent?
    @Published var issue: String?
    @Published var lines: [String] = []
    @Published var displays: [CaptureSource] = []
    @Published var windows: [CaptureSource] = []
    @Published var loadingSources = false
    @Published var sourceAccessDenied = false
    var running: Bool { state.active }
    @Published var encoder: BackendEvent?
    @Published var transport: BackendEvent?
    @Published var final: BackendEvent?
    private var backend: BackendProcess?
    private var sessionID: UUID?
    private var disconnected: String?
    private var onShutdown: (() -> Void)?
    private let deadlines: BackendDeadlines
    let directory: URL

    init(directory: URL = Session.checkoutDirectory, deadlines: BackendDeadlines = .init()) {
        self.directory = directory
        self.deadlines = deadlines
    }

    nonisolated static var checkoutDirectory: URL {
        let args = CommandLine.arguments
        if let i = args.firstIndex(of: "--repo"), i + 1 < args.count {
            return URL(fileURLWithPath: args[i + 1], isDirectory: true).standardizedFileURL
        }
        return URL(fileURLWithPath: FileManager.default.currentDirectoryPath, isDirectory: true)
    }

    func refresh(retryDeniedAccess: Bool = false) async {
        guard !loadingSources else { return }
        let preflight = CGPreflightScreenCaptureAccess()
        if sourceAccessDenied && !preflight && !retryDeniedAccess {
            issue = "ScreenCaptureKit previously reported denied access. Check Screen & System Audio Recording, or choose Retry screen access."
            return
        }
        loadingSources = true
        let bundle = Bundle.main
        appendDiagnostic("Sources: preflight=\(preflight), bundle=\(bundle.bundleIdentifier ?? "none"), path=\(bundle.bundleURL.path)")
        defer { loadingSources = false }
        do {
            let content = try await SCShareableContent.excludingDesktopWindows(true, onScreenWindowsOnly: true)
            displays = content.displays.map { display in
                let name = NSScreen.screens.first {
                    ($0.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber)?.uint32Value == display.displayID
                }?.localizedName ?? "Display \(display.displayID)"
                return CaptureSource(id: display.displayID, title: "\(name) · \(display.width)×\(display.height)")
            }
            windows = content.windows.compactMap { window in
                guard window.windowLayer == 0, let app = window.owningApplication,
                      app.processID != ProcessInfo.processInfo.processIdentifier,
                      window.frame.width >= 100, window.frame.height >= 100 else { return nil }
                let title = window.title.flatMap { $0.isEmpty ? nil : $0 }
                return CaptureSource(id: window.windowID, title: title.map { "\(app.applicationName) — \($0)" } ?? app.applicationName)
            }.sorted { $0.title.localizedStandardCompare($1.title) == .orderedAscending }
            sourceAccessDenied = false
            appendDiagnostic("Sources: ScreenCaptureKit succeeded; \(content.displays.count) displays, \(content.windows.count) windows (\(windows.count) selectable); preflight after=\(CGPreflightScreenCaptureAccess())")
            issue = displays.isEmpty && windows.isEmpty ? "ScreenCaptureKit returned no selectable sources." : nil
        } catch {
            let failure = error as NSError
            displays = []
            windows = []
            sourceAccessDenied = (error as? SCStreamError)?.code == .userDeclined
            appendDiagnostic("Sources: ScreenCaptureKit failed; domain=\(failure.domain), code=\(failure.code), preflight after=\(CGPreflightScreenCaptureAccess()); \(failure.localizedDescription)")
            issue = sourceAccessDenied
                ? "macOS denied screen capture for this app. Check Screen & System Audio Recording, then retry."
                : "ScreenCaptureKit could not list sources (\(failure.domain) \(failure.code)). See Diagnostics."
        }
    }

    private func appendDiagnostic(_ line: String) {
        if lines.count >= 200 { lines.removeFirst() }
        if !line.isEmpty { lines.append(String(line.prefix(2048))) }
    }

    @discardableResult
    func start(_ request: SessionRequest, using adapter: any SessionBackend) -> Bool {
        guard backend == nil, !running, onShutdown == nil else { return false }
        let id = UUID()
        let process = BackendProcess(deadlines: deadlines)
        sessionID = id
        backend = process
        disconnected = nil
        issue = nil
        lines = []
        receiver = nil
        encoder = nil
        transport = nil
        final = nil
        average = nil
        startedAt = nil
        stoppedAt = nil
        duration = request.limit.duration
        targetBitrate = request.bitrate
        logFolder = directory.appendingPathComponent("work/macos/gui-logs")
        state = .starting

        let pending = PendingOutput { [weak self] batch in
            guard let self, self.sessionID == id else { return }
            for record in batch { self.consume(record) }
        }
        process.start(prepare: { [directory] in
            try adapter.command(for: request, in: directory)
        }, output: { record in
            pending.append(record)
        }, done: { [weak self] exit in
            guard let self, self.sessionID == id else { return }
            self.finish(exit, limit: request.limit)
        })
        return true
    }

    func stop() {
        guard running, state != .stopping else { return }
        state = .stopping
        backend?.stop()
    }

    /// AppKit defers its termination reply until the same Stop path finishes.
    func requestShutdown(whenStopped: @escaping () -> Void) -> Bool {
        guard running else { return false }
        if onShutdown == nil { onShutdown = whenStopped }
        stop()
        return true
    }

    private func finish(_ exit: BackendExit, limit: SessionLimit) {
        backend = nil
        sessionID = nil
        stoppedAt = .now
        switch exit {
        case .cancelled:
            if let disconnected {
                state = .disconnected
                issue = disconnected
            } else {
                state = .stopped
                issue = nil
            }
        case .startupTimedOut:
            state = .failed
            issue = "Simulation did not become ready before the startup deadline. Open Diagnostics for details."
        case .exited(0) where issue == nil && limit.acceptsCompletion(sent: final?.sent):
            state = .completed
        case .exited(let code):
            state = .failed
            issue = issue ?? (code == 127
                ? "Python executable was not found. Check Backend settings."
                : "Sender exited before completing the session (status \(code)). Open Diagnostics for details.")
        case .signaled(let signal):
            state = .failed
            issue = issue ?? "Sender terminated unexpectedly (signal \(signal)). Open Diagnostics for details."
        case .failed(let message):
            state = .failed
            issue = message
        }
        if let shutdown = onShutdown {
            onShutdown = nil
            shutdown()
        }
    }

    private func markReady(elapsed: Double?) {
        guard state == .starting else { return }
        startedAt = .now.advanced(by: .seconds(-max(0, min(elapsed ?? 0, 60))))
        state = .streaming
    }

    private func consume(_ record: BackendOutput) {
        switch record {
        case .diagnostic(let line):
            appendDiagnostic(line)
        case .startupTimedOut:
            state = .stopping
            issue = "Simulation startup timed out. Closing the sender."
        case .event(let event):
            switch event.event {
            case .ready:
                markReady(elapsed: event.elapsed_seconds)
            case .receiver:
                receiver = event
            case .average:
                average = event
            case .encoder:
                encoder = event
                if event.signalsReadiness { markReady(elapsed: event.elapsed_seconds) }
            case .transport:
                transport = event
            case .complete:
                final = event
            case .error:
                issue = event.message ?? "Sender reported an error. Open Diagnostics for details."
                if let issue { appendDiagnostic(issue) }
            case .disconnected:
                guard state != .stopping else { return }
                disconnected = event.message ?? "The backend reported that its receiver disconnected."
                stop()
            }
        }
    }
}
