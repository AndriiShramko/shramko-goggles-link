// A window for scripts/check_window.sh: prints its id, minimises itself, then the program ends and the window with it.
//
// Part of Shramko Goggles Link (AGPL-3.0-or-later).
import AppKit

@MainActor
final class Probe: NSObject, NSApplicationDelegate {
    private var window: NSWindow?

    func applicationDidFinishLaunching(_ notification: Notification) {
        let window = NSWindow(contentRect: NSRect(x: 100, y: 100, width: 800, height: 600),
                              styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.backgroundColor = .white
        window.makeKeyAndOrderFront(nil)
        NSApplication.shared.activate()
        self.window = window
        print(window.windowNumber)
        fflush(stdout)
        Timer.scheduledTimer(withTimeInterval: 6, repeats: false) { _ in
            MainActor.assumeIsolated { self.window?.miniaturize(nil) }
        }
        Timer.scheduledTimer(withTimeInterval: 14, repeats: false) { _ in exit(0) }
    }
}

MainActor.assumeIsolated {
    let probe = Probe()
    NSApplication.shared.setActivationPolicy(.regular)
    NSApplication.shared.delegate = probe
    withExtendedLifetime(probe) { NSApplication.shared.run() }
}
