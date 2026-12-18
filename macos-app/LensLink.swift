import AppKit
import SwiftUI

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate {
    var session: Session?
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        let waiting = session?.requestShutdown { sender.reply(toApplicationShouldTerminate: true) } ?? false
        return waiting ? .terminateLater : .terminateNow
    }
}

@main
struct LensLinkApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var delegate
    @StateObject private var session = Session()
    var body: some Scene {
        Window("Shramko Goggles Link", id: "main") {
            DemoView(session: session)
                .onAppear { delegate.session = session }
                .onDisappear { session.stop() }
        }
        .defaultSize(width: 850, height: 690)
    }
}
