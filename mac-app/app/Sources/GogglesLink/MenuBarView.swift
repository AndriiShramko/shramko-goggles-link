import GogglesLinkCore
import SwiftUI

/// The menu bar item: status at a glance, start/stop without the window.
struct MenuBarView: View {
    let model: AppModel
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        Text(statusLine)
        Divider()
        if model.snapshot.isRunning {
            Button("Stop", action: model.stop)
                .disabled(!model.snapshot.canStop)
        } else {
            Button("Send to goggles", action: model.startStream)
                .disabled(!model.canStart)
        }
        Button("Show window") {
            openWindow(id: WindowID.main)
            NSApplication.shared.activate()
        }
        Divider()
        Button("Quit Shramko Goggles Link") { NSApplication.shared.terminate(nil) }
            .keyboardShortcut("q")
    }

    private var statusLine: String {
        switch model.snapshot.phase {
        case .running(let state):
            if state == .streaming, let stats = model.snapshot.stats {
                let fps = Int(stats.shownFPS.rounded())
                let milliseconds = Int(stats.latencyP50ms.rounded())
                return String(localized: "Live · \(fps) fps · \(milliseconds) ms")
            }
            return Guidance.status(for: state, kind: model.snapshot.kind)
        case .failed(let problem):
            return Guidance.help(forErrorCode: problem.code).title
        case .idle, .finished:
            return model.djiDeviceOnUSB
                ? String(localized: "DJI device detected on USB")
                : String(localized: "No goggles on USB")
        }
    }
}
