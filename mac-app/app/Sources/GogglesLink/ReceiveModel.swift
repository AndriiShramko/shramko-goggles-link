import Foundation
import GogglesLinkCore
import Observation
import os

/// The "Goggles to Mac" tab: one run of backend/gl_receive.py at a time, what it reports, and the picture.
@MainActor
@Observable
final class ReceiveModel {
    private static let logger = Logger(subsystem: "app.goggleslink.mac", category: "receive")

    /// Where recordings go: Movies/Goggles Link.
    static let folder: String = {
        let movies = FileManager.default.urls(for: .moviesDirectory, in: .userDomainMask).first
            ?? URL(fileURLWithPath: NSHomeDirectory()).appendingPathComponent("Movies")
        return movies.appendingPathComponent("Goggles Link").path
    }()

    private(set) var status = ReceiveStatus()
    /// From Start until the helper's process ended.
    private(set) var isRunning = false
    /// A status line came: the helper has its signal handlers, so recording can be switched.
    private(set) var isListening = false
    /// The last line that was not a status line (a Python error), shown when the run ends with a problem.
    private(set) var lastText = ""
    /// A status line could not be recovered: dropped as oversized, or cut off by the end of the
    /// stream (LineBuffer). Its result never arrives. Shown while the tab is open, next to whatever
    /// the later, valid status lines report.
    private(set) var resultUnavailable = false
    /// The lost line was the final one, cut off by the end of the stream (not an oversized drop):
    /// the notice says which of the two happened.
    private(set) var truncatedFinalLine = false
    /// The helper ended with a problem it could not describe in a status line, or a status line
    /// could not be recovered at all.
    private(set) var endedBadly = false
    /// The "share tile may still be on" warning (T5, gl-wp3-fix1): kept apart from the status line, and kept, word
    /// for word, until the user dismisses it. A new Start's fresh status, a later success, another message or
    /// another warning never clears or replaces it; the helper sends each incident once, so the dismissed card
    /// stays out and the next incident warns again.
    private(set) var tileWarning = ""

    let feeder = LiveVideoFeeder()
    private var process: ReceiveProcess?
    private var activity: (any NSObjectProtocol)?

    var canRecord: Bool {
        isRunning && isListening && status.phase.isRunning && status.phase != .stopping
    }

    /// The notice for `resultUnavailable`, naming the loss that happened.
    var unavailableNotice: String {
        truncatedFinalLine ? LineBuffer.truncatedLineNotice : LineBuffer.oversizedLineNotice
    }

    func start(command: BackendCommand) {
        guard !isRunning else { return }
        status = ReceiveStatus()
        status.phase = .preparing
        isListening = false
        lastText = ""
        resultUnavailable = false
        truncatedFinalLine = false
        endedBadly = false
        feeder.reset()
        let run = ReceiveProcess(
            command: command,
            onUnits: { [weak self] units in self?.show(units) },
            onLine: { [weak self] line in self?.receive(line) },
            onEnd: { [weak self] code in self?.ended(exitCode: code) })
        do {
            try run.start()
            process = run
            isRunning = true
            activity = ProcessInfo.processInfo.beginActivity(options: [.userInitiated, .latencyCritical],
                                                             reason: "Receiving the goggles' picture")
        } catch {
            Self.logger.error("receiver not started: \(String(describing: error), privacy: .public)")
            status.phase = .error
            status.message = "error"
            status.detail = String(describing: error)
        }
    }

    func stop() {
        process?.requestStop()
    }

    /// The warning card's Dismiss: the warning goes and does not come back for that incident.
    func dismissTileWarning() {
        tileWarning = ""
    }

    func setRecording(_ on: Bool) {
        guard canRecord else { return }
        process?.setRecording(on)
    }

    private func show(_ units: [Data]) {
        units.forEach { feeder.feed($0) }
    }

    private func receive(_ line: ReceiveLine) {
        switch line {
        case .status(let new):
            status = new
            isListening = true
            if !new.tileWarning.isEmpty && tileWarning.isEmpty {
                tileWarning = new.tileWarning       // the pending one stands; a second incident never replaces it
            }
        case .log(let text):
            Self.logger.info("\(text, privacy: .public)")
        case .unparsed(let text):
            lastText = text
            Self.logger.warning("\(text, privacy: .public)")
        case .oversizedLine:
            resultUnavailable = true
            Self.logger.warning("\(LineBuffer.oversizedLineNotice, privacy: .public)")
        case .truncatedLine(let text):
            resultUnavailable = true
            truncatedFinalLine = true
            Self.logger.warning("\(LineBuffer.truncatedLineNotice, privacy: .public) Last bytes: \(text, privacy: .public)")
        case .exit:
            break
        }
    }

    private func ended(exitCode: Int) {
        process = nil
        isRunning = false
        isListening = false
        feeder.reset()
        // A non-zero exit only repeats an outcome the helper's last status line already named (a failed,
        // refused or incomplete recording, or a Record that never got its file): keep that specific message
        // and detail. Only a problem the helper could not describe becomes the generic error.
        // An unavailable result permits no success: a run whose line was lost ends as a failure
        // even when the helper itself exited 0.
        if status.phase != .error && (resultUnavailable || (exitCode != 0 && !status.hasRecordOutcome)) {
            endedBadly = true
            status.phase = .error
            status.message = "error"
            if status.detail.isEmpty {
                status.detail = resultUnavailable ? unavailableNotice : lastText
            }
        } else if status.phase.isRunning {
            status.phase = .idle
        }
        if let activity {
            ProcessInfo.processInfo.endActivity(activity)
        }
        activity = nil
    }
}
