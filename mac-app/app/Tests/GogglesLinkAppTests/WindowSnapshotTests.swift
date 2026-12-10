import AppKit
import SwiftUI
import Testing
@testable import GogglesLink
@testable import GogglesLinkCore

/// Renders the main window without showing it. Proves the views lay out, and with
/// GL_SNAPSHOT_DIR set writes PNG files (used for the screenshot in the README).
@MainActor
@Suite("Fenster")
struct WindowSnapshotTests {
    private static let minimumHeight: CGFloat = 300

    private func freshDefaults(hasSeenGuide: Bool = true) throws -> UserDefaults {
        let name = "app.goggleslink.mac.tests.\(UUID().uuidString)"
        let defaults = try #require(UserDefaults(suiteName: name))
        defaults.removePersistentDomain(forName: name)
        defaults.set(1, forKey: "acceptedTermsVersion")
        defaults.set(hasSeenGuide, forKey: "hasSeenConnectGuide")
        return defaults
    }

    private func render(_ view: some View, appearance: NSAppearance.Name) throws -> NSBitmapImageRep {
        let host = NSHostingView(rootView: view)
        host.appearance = NSAppearance(named: appearance)
        host.frame = CGRect(origin: .zero, size: host.fittingSize)
        let window = NSWindow(contentRect: host.frame, styleMask: [.borderless], backing: .buffered, defer: false)
        window.appearance = host.appearance
        window.contentView = host
        host.layoutSubtreeIfNeeded()
        let bitmap = try #require(host.bitmapImageRepForCachingDisplay(in: host.bounds))
        host.cacheDisplay(in: host.bounds, to: bitmap)
        return bitmap
    }

    @Test("Das Tutorial öffnet beim ersten Start und bleibt nach dem Schliessen zu")
    func theGuideOpensOnce() throws {
        let defaults = try freshDefaults(hasSeenGuide: false)
        let first = AppModel(defaults: defaults)
        #expect(first.showsConnectGuide)

        first.closeConnectGuide()

        #expect(!first.showsConnectGuide)
        #expect(!AppModel(defaults: defaults).showsConnectGuide)
    }

    @Test("Das Tutorial lässt sich aus dem Menü wieder öffnen")
    func theGuideOpensAgainOnRequest() throws {
        let model = AppModel(defaults: try freshDefaults())
        model.closeConnectGuide()

        model.openConnectGuide()

        #expect(model.showsConnectGuide)
    }

    @Test("Das Tutorial lässt sich aufbauen", arguments: [NSAppearance.Name.aqua, NSAppearance.Name.darkAqua])
    func theGuideLaysOut(appearance: NSAppearance.Name) throws {
        let bitmap = try render(ConnectGuideView(isConnected: false, onClose: {}), appearance: appearance)

        #expect(bitmap.size.height > Self.minimumHeight)
        if let folder = ProcessInfo.processInfo.environment["GL_SNAPSHOT_DIR"] {
            let file = URL(fileURLWithPath: folder).appendingPathComponent("guide-\(appearance.rawValue).png")
            try #require(bitmap.representation(using: .png, properties: [:])).write(to: file)
        }
    }

    @Test("Das Hauptfenster lässt sich hell und dunkel aufbauen",
          arguments: [NSAppearance.Name.aqua, NSAppearance.Name.darkAqua])
    func mainWindowLaysOut(appearance: NSAppearance.Name) throws {
        let model = AppModel(defaults: try freshDefaults())
        model.update(StreamSettings(picture: .fill, panX: 0.3))

        let bitmap = try render(MainView(model: model).background(Color(nsColor: .windowBackgroundColor)),
                                appearance: appearance)

        #expect(bitmap.size.width == Theme.windowWidth)
        #expect(bitmap.size.height > Self.minimumHeight)
        if let folder = ProcessInfo.processInfo.environment["GL_SNAPSHOT_DIR"] {
            let file = URL(fileURLWithPath: folder).appendingPathComponent("window-\(appearance.rawValue).png")
            try #require(bitmap.representation(using: .png, properties: [:])).write(to: file)
        }
    }
}
