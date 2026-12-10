import AppKit
import CoreGraphics
import GogglesLinkCore

/// One window that can be shown in the goggles.
struct WindowInfo: Identifiable, Equatable, Sendable {
    let id: UInt32
    let app: String
    let title: String
    let width: Int
    let height: Int

    var label: String {
        title.isEmpty || title == app ? app : "\(app) – \(title)"
    }
}

extension SystemProbes {
    private static let smallestWindow = (width: 200.0, height: 120.0)
    private static let mostWindows = 30

    /// Where the chosen window is. An id that by now belongs to a menu or a system panel counts as closed.
    static func presence(ofWindow id: UInt32) -> WindowPresence {
        guard id != 0 else { return .closed }
        if case .found(let entry) = WindowPresence.entry(of: id), !WindowPresence.isOrdinary(entry) {
            return .closed
        }
        return WindowPresence.now(id)
    }

    /// The ordinary windows on screen, front to back, without this app's own. Titles are only
    /// filled in once Screen Recording is allowed; the ids are the ones ScreenCaptureKit uses.
    static func windows() -> [WindowInfo] {
        let options: CGWindowListOption = [.optionOnScreenOnly, .excludeDesktopElements]
        guard let list = CGWindowListCopyWindowInfo(options, kCGNullWindowID) as? [[String: Any]] else { return [] }
        let ownProcess = Int(ProcessInfo.processInfo.processIdentifier)
        return list.compactMap { entry -> WindowInfo? in
            guard entry[kCGWindowLayer as String] as? Int == 0,
                  entry[kCGWindowOwnerPID as String] as? Int != ownProcess,
                  let id = entry[kCGWindowNumber as String] as? UInt32,
                  let app = entry[kCGWindowOwnerName as String] as? String, !app.isEmpty,
                  let bounds = entry[kCGWindowBounds as String] as? [String: Double],
                  let width = bounds["Width"], let height = bounds["Height"],
                  width >= smallestWindow.width, height >= smallestWindow.height
            else { return nil }
            return WindowInfo(id: id, app: app, title: entry[kCGWindowName as String] as? String ?? "",
                              width: Int(width), height: Int(height))
        }
        .prefix(mostWindows).map { $0 }
    }
}
