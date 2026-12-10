import AppKit
import SwiftUI
import Testing
@testable import GogglesLink
@testable import GogglesLinkCore

/// Renders the window and its sheets without showing them. Proves the views lay out, and with
/// GL_SNAPSHOT_DIR set writes PNG files (the screenshots of the README; CI uploads them as `mac-shots`).
/// With GL_SNAPSHOT_LANGUAGE=de the texts are the German ones.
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

    /// The people of this repository's own list: what the app ships.
    private static let community: Community? = {
        let file = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .appendingPathComponent("../../../../gui/ui/community/snapshot.json").standardizedFileURL
        return (try? Data(contentsOf: file)).flatMap(Community.parse)
    }()

    private func render(_ view: some View, appearance: NSAppearance.Name) throws -> NSBitmapImageRep {
        German.useIfAsked()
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

    private func save(_ bitmap: NSBitmapImageRep, as name: String, _ appearance: NSAppearance.Name) throws {
        guard let folder = ProcessInfo.processInfo.environment["GL_SNAPSHOT_DIR"] else { return }
        let look = appearance == .darkAqua ? "dark" : "light"
        let file = URL(fileURLWithPath: folder)
            .appendingPathComponent("\(name)-\(look)\(German.isAsked ? "-de" : "").png")
        try #require(bitmap.representation(using: .png, properties: [:])).write(to: file)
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
        try save(bitmap, as: "guide", appearance)
    }

    @Test("Das Hauptfenster lässt sich hell und dunkel aufbauen",
          arguments: [NSAppearance.Name.aqua, NSAppearance.Name.darkAqua])
    func mainWindowLaysOut(appearance: NSAppearance.Name) throws {
        let model = AppModel(defaults: try freshDefaults(), community: Self.community)
        model.update(StreamSettings(picture: .fill, panX: 0.3))

        let bitmap = try render(MainView(model: model).background(Color(nsColor: .windowBackgroundColor)),
                                appearance: appearance)

        #expect(bitmap.size.width == Theme.windowWidth)
        #expect(bitmap.size.height > Self.minimumHeight)
        try save(bitmap, as: "window", appearance)
    }

    @Test("The second tab lays out", arguments: [NSAppearance.Name.aqua, NSAppearance.Name.darkAqua])
    func theSecondTabLaysOut(appearance: NSAppearance.Name) throws {
        let model = AppModel(defaults: try freshDefaults(), community: Self.community)

        let bitmap = try render(MainView(model: model, direction: .fromGoggles), appearance: appearance)

        #expect(bitmap.size.width == Theme.windowWidth)
        #expect(bitmap.size.height > Self.minimumHeight)
        try save(bitmap, as: "window-receive", appearance)
    }

    @Test("The people lay out", arguments: [NSAppearance.Name.aqua, NSAppearance.Name.darkAqua])
    func thePeopleLayOut(appearance: NSAppearance.Name) throws {
        let model = AppModel(defaults: try freshDefaults(), community: Self.community)
        let sheet = PeopleSheet(title: model.peopleTitle, community: model.community, onClose: {})

        let bitmap = try render(sheet, appearance: appearance)

        #expect(bitmap.size.height > Self.minimumHeight)
        try save(bitmap, as: "people", appearance)
    }

    @Test("The analog sheet lays out", arguments: [NSAppearance.Name.aqua, NSAppearance.Name.darkAqua])
    func theAnalogSheetLaysOut(appearance: NSAppearance.Name) throws {
        let bitmap = try render(AnalogSheet(onClose: {}), appearance: appearance)

        #expect(bitmap.size.height > Self.minimumHeight)
        try save(bitmap, as: "analog", appearance)
    }

    @Test("The hint of a minimised window lays out", arguments: [NSAppearance.Name.aqua, NSAppearance.Name.darkAqua])
    func theWindowHintLaysOut(appearance: NSAppearance.Name) throws {
        let hint = WindowAwayCard().padding(Theme.margin).frame(width: Theme.windowWidth).background(Theme.background)

        let bitmap = try render(hint, appearance: appearance)

        #expect(bitmap.size.width == Theme.windowWidth)
        try save(bitmap, as: "window-hint", appearance)
    }

    @Test("The number on the button is the number of people in the list")
    func theNumberComesFromTheList() throws {
        let community = try #require(Self.community)
        let model = AppModel(defaults: try freshDefaults(), community: community)

        #expect(model.peopleTitle.contains(String(community.people.count)))
    }

    @Test("The sheets wait until the first-start notes and the tutorial are done")
    func theSheetsWait() throws {
        let fresh = AppModel(defaults: try freshDefaults(hasSeenGuide: false), community: Self.community)
        fresh.open(.people)
        #expect(fresh.sheet == nil)

        fresh.closeConnectGuide()
        fresh.open(.people)
        #expect(fresh.sheet == .people)
    }
}

/// The German texts in a test run, whose main bundle has none.
private final class German: Bundle, @unchecked Sendable {
    static let isAsked = ProcessInfo.processInfo.environment["GL_SNAPSHOT_LANGUAGE"] == "de"
    private static let texts = Bundle(url: URL(fileURLWithPath: #filePath).deletingLastPathComponent()
        .appendingPathComponent("../../Resources/de.lproj").standardizedFileURL)
    private static let switched: Void = { _ = object_setClass(Bundle.main, German.self) }()

    static func useIfAsked() {
        if isAsked { _ = switched }
    }

    override func localizedString(forKey key: String, value: String?, table tableName: String?) -> String {
        Self.texts?.localizedString(forKey: key, value: value, table: nil)
            ?? super.localizedString(forKey: key, value: value, table: tableName)
    }
}
