import CoreGraphics
import Foundation

/// Where a window is right now, from the system's window list. Needs no permission: titles are not read.
public enum WindowPresence: Equatable, Sendable {
    /// Visible on a screen.
    case onScreen
    /// Open, but minimised, hidden or on a Space that is not shown.
    case away
    /// The list does not have it any more.
    case closed

    /// - Parameter entry: the window's entry in the list, or nil when the list does not have it.
    public init(entry: [String: Any]?) {
        guard let entry else {
            self = .closed
            return
        }
        self = entry[kCGWindowIsOnscreen as String] as? Bool == true ? .onScreen : .away
    }

    /// An ordinary window (layer 0), not a menu or a system panel. Window ids start again with every
    /// login, so a stored one may by now belong to something else.
    public static func isOrdinary(_ entry: [String: Any]) -> Bool {
        entry[kCGWindowLayer as String] as? Int == 0
    }

    /// The window's entry in the list; `unknown` when the system gives no list.
    public static func entry(of id: UInt32) -> Lookup {
        if let found = list(.optionIncludingWindow, id)?.first(where: { number($0) == id }) {
            return .found(found)
        }
        guard let all = list(.optionAll, kCGNullWindowID), !all.isEmpty else { return .unknown }
        return all.first { number($0) == id }.map(Lookup.found) ?? .missing
    }

    public enum Lookup {
        case found([String: Any]), missing, unknown
    }

    /// A window the system says nothing about counts as visible: no hint and no end of a stream on a guess.
    public static func now(_ id: UInt32) -> WindowPresence {
        switch entry(of: id) {
        case .found(let entry): return WindowPresence(entry: entry)
        case .missing: return .closed
        case .unknown: return .onScreen
        }
    }

    private static func list(_ option: CGWindowListOption, _ id: UInt32) -> [[String: Any]]? {
        CGWindowListCopyWindowInfo([option], id) as? [[String: Any]]
    }

    private static func number(_ entry: [String: Any]) -> UInt32? {
        entry[kCGWindowNumber as String] as? UInt32
    }
}

/// Which picture the goggles get when the capture has no new one.
public enum PictureHold: Equatable, Sendable {
    /// The last one again: nothing changed on the screen.
    case last
    /// Black: the window is minimised or hidden, and an old picture would pass for a live one.
    case black
    /// Nothing yet.
    case nothing

    /// A window that is away may still draw (full screen on another Space); after this long without a
    /// new picture it does not.
    public static let patience = 1.0

    public static func next(isWindowAway: Bool, secondsWithoutNew: Double, hasPicture: Bool) -> PictureHold {
        if isWindowAway, secondsWithoutNew > patience {
            return .black
        }
        return hasPicture ? .last : .nothing
    }
}
