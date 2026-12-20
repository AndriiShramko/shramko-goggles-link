import AppKit
import GogglesLinkCore
import SwiftUI

@main
struct GogglesLinkApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var delegate
    @State private var model = AppModel.shared

    var body: some Scene {
        Window("Shramko Goggles Link", id: WindowID.main) {
            MainView(model: model)
        }
        .windowStyle(.hiddenTitleBar)
        .windowResizability(.contentSize)
        .commands {
            CommandGroup(replacing: .newItem) {}
        }

        MenuBarExtra {
            MenuBarView(model: model)
        } label: {
            Image(systemName: model.snapshot.isStreaming ? "visionpro.fill" : "visionpro")
        }
    }
}

enum WindowID {
    static let main = "main"
}

/// Quitting while the goggles show our picture: first the checked stop, then the app ends.
final class AppDelegate: NSObject, NSApplicationDelegate {
    private static let quitTimeout: Duration = .seconds(25)
    private static let quitPoll: Duration = .milliseconds(100)

    /// A bare development executable (no `.app` bundle/Info.plist) does not get a regular
    /// activation policy automatically: its window is ordered front (visible, mouse-clickable)
    /// but never becomes the **key** window, so keyboard input stays with the launching Terminal
    /// and the TextFields cannot be edited. Establish the regular policy the packaged app already
    /// has (its Info.plist has no `LSUIElement`) and activate, taking focus from the Terminal so
    /// the window becomes key. This is app/window-level activation, not a field-specific focus
    /// workaround, and it leaves the packaged app's behaviour unchanged (already regular).
    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApplication.shared.setActivationPolicy(.regular)
        NSApplication.shared.activate(ignoringOtherApps: true)
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        let sendRunning = AppModel.shared.snapshot.isRunning
        let receiveRunning = ReceiveSessionModel.shared.isRunning
        guard sendRunning || receiveRunning else { return .terminateNow }
        if sendRunning { AppModel.shared.stop() }
        // A quit is the graceful Stop for the receive run, not a Cancel: the recording is
        // finalised and published (or published as its validated contiguous prefix), the
        // player stops, and the supervised bridge sees its stdin close and halts. The wait
        // below is bounded; a run that outlives it is left to the bridge's own stop, and an
        // abrupt death can leave the recorder's hidden staging file behind.
        if receiveRunning { ReceiveSessionModel.shared.stop() }
        Task { @MainActor in
            let deadline = ContinuousClock.now + Self.quitTimeout
            while (AppModel.shared.snapshot.isRunning || ReceiveSessionModel.shared.isRunning),
                  ContinuousClock.now < deadline {
                try? await Task.sleep(for: Self.quitPoll)
            }
            // After a timeout the backend still sees its stdin close and finishes its stop by itself.
            sender.reply(toApplicationShouldTerminate: true)
        }
        return .terminateLater
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        false       // the menu bar item keeps the stream reachable
    }
}
