import Foundation

// The Analog FPV panel's data (lane 181-mac-analog). The panel itself is the Windows window's: gui/analog.py
// AnalogApi, hosted by the helper (backend/gl_analog.py, `gl_backend.py analog`). Here only what the Swift side needs
// to show it: the snapshot it pushes, the verbs of the Windows page (gui/ui/shell.html ANA_DO), which of them need
// a consent box ticked, the request lines, and the Windows texts (gui/ui/i18n/<lang>.json). No goggles logic.

/// A button of the panel, named as the Windows page names it (the row's `primary` and `actions`).
public enum AnalogVerb: String, CaseIterable, Sendable, Identifiable {
    case check, retry, start, install, update, stop, cancel, remove
    case usbOff = "usb_off"
    case cleanUp = "clean_up"
    case retryRestore = "retry_restore"
    case bootOn = "boot_on"
    case bootOff = "boot_off"
    case more

    public var id: String { rawValue }

    /// The consent box this verb needs ticked, by its text key (the page's ana-try-consent for Try, ana-keep-consent
    /// and ana-consent for what writes to the goggles); nil: no box. gui/analog.py CONSENT_VERBS checks it again.
    public var consentKey: String? {
        switch self {
        case .start: return "analog.try_consent"
        case .install, .update, .bootOn: return "analog.keep_consent"
        default: return nil
        }
    }

    public var buttonKey: String {
        switch self {
        case .check: return "analog.btn.check"
        case .retry: return "analog.btn.retry"
        case .start: return "analog.btn.start"
        case .install: return "analog.btn.install"
        case .update: return "analog.btn.update"
        case .stop: return "analog.btn.stop"
        case .cancel: return "analog.btn.cancel"
        case .remove: return "analog.btn.remove"
        case .usbOff: return "analog.btn.usb_off"
        case .cleanUp: return "analog.btn.clean_up"
        case .retryRestore: return "analog.btn.retry_restore"
        case .bootOn: return "analog.btn.boot_on"
        case .bootOff: return "analog.btn.boot_off"
        case .more: return "analog.btn.more"
        }
    }

    /// The request line for the helper: the AnalogApi call the Windows page makes for this button. `consent` is sent
    /// only for the verbs that take it, and Off never carries it.
    public func request(id: Int, consent: Bool, goggles: String? = nil) -> String {
        let goggles: Any = goggles ?? NSNull()
        switch self {
        case .check: return AnalogRequest.line(id: id, call: "check", args: ["goggles": goggles])
        case .retry: return AnalogRequest.line(id: id, call: "open", args: ["goggles": goggles])
        case .start: return AnalogRequest.line(id: id, call: "start", args: ["version": NSNull(), "consent": consent])
        case .install, .update: return AnalogRequest.line(id: id, call: rawValue, args: ["consent": consent])
        case .bootOn: return AnalogRequest.line(id: id, call: "boot", args: ["on": true, "consent": consent])
        case .bootOff: return AnalogRequest.line(id: id, call: "boot", args: ["on": false, "consent": false])
        default: return AnalogRequest.line(id: id, call: rawValue, args: [:])
        }
    }
}

public enum AnalogRequest {
    /// `{"args": {...}, "call": "...", "id": n}` on one line (gl_analog.parse_request).
    public static func line(id: Int, call: String, args: [String: Any]) -> String {
        let object: [String: Any] = ["id": id, "call": call, "args": args]
        guard let data = try? JSONSerialization.data(withJSONObject: object, options: [.sortedKeys]),
              let text = String(data: data, encoding: .utf8)
        else { return "" }
        return text
    }

    public static func snapshot(id: Int) -> String {
        line(id: id, call: "snapshot", args: [:])
    }
}

/// What AnalogApi.snapshot() says, as far as the Mac panel shows it.
public struct AnalogSnapshot: Equatable, Sendable {
    /// gui/analog.py BUSY_STATES: a step runs; only Stop and Cancel may be pressed.
    public static let busyStates: Set<String> = [
        "checking", "downloading", "verifying", "starting", "writing", "stopping", "power_cycle",
    ]

    public let state: String
    public let stillWorking: Bool
    public let row: String
    public let primary: String?
    public let actions: [String]
    public let tryOnly: Bool
    public let params: [String: String]
    public let goggles: String?
    public let modelName: String?
    public let mainVersion: String?
    public let mainWrites: [String]

    public var isBusy: Bool { Self.busyStates.contains(state) }

    public init?(object: [String: Any]) {
        guard let state = object["state"] as? String, let row = object["row"] as? [String: Any],
              let name = row["row"] as? String
        else { return nil }
        self.state = state
        stillWorking = object["still_working"] as? Bool ?? false
        self.row = name
        primary = row["primary"] as? String
        actions = (row["actions"] as? [Any])?.compactMap { $0 as? String } ?? []
        tryOnly = row["try_only"] as? Bool ?? false
        params = Self.strings(row["params"] as? [String: Any] ?? [:])
        goggles = object["goggles"] as? String
        let read = object["read"] as? [String: Any]
        modelName = (read?["model"] as? [String: Any])?["name"] as? String
        let main = read?["main"] as? [String: Any]
        mainVersion = main?["version"] as? String
        mainWrites = (main?["writes"] as? [Any])?.compactMap { $0 as? String } ?? []
    }

    static func strings(_ values: [String: Any]) -> [String: String] {
        var out: [String: String] = [:]
        for (key, value) in values {
            switch value {
            case let text as String: out[key] = text
            case let list as [Any]: out[key] = list.map { "\($0)" }.joined(separator: ", ")
            case is NSNull: continue
            default: out[key] = "\(value)"
            }
        }
        return out
    }
}

/// One line of the helper's output, for the panel.
public enum AnalogMessage: Equatable, Sendable {
    case snapshot(AnalogSnapshot)
    /// `text`: the program's own sentence of a refusal (`last.text` of the answer, "" without one), shown as the
    /// Windows page shows it.
    case reply(id: Int?, ok: Bool, code: String?, text: String, snapshot: AnalogSnapshot?)
    case failed(code: String, text: String)
    case other

    public static func parse(line: String) -> AnalogMessage {
        guard let data = line.data(using: .utf8),
              let object = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
              let event = object["event"] as? String
        else { return .other }
        switch event {
        case "analog":
            guard let body = object["snapshot"] as? [String: Any], let snapshot = AnalogSnapshot(object: body)
            else { return .other }
            return .snapshot(snapshot)
        case "analog_reply":
            let result = object["result"] as? [String: Any] ?? [:]
            let code = result["code"] as? String
            let last = result["last"] as? [String: Any]
            return .reply(id: object["id"] as? Int, ok: result["ok"] as? Bool ?? (code == nil), code: code,
                          text: last?["text"] as? String ?? "", snapshot: AnalogSnapshot(object: result))
        case "error":
            return .failed(code: object["code"] as? String ?? "internal", text: object["text"] as? String ?? "")
        default:
            return .other
        }
    }
}

/// The panel's state on the Mac: the last snapshot, the two consent boxes, a request on its way.
public struct AnalogPanelState: Equatable, Sendable {
    public var snapshot: AnalogSnapshot?
    public var tryConsent = false
    public var keepConsent = false
    public var waiting = false
    public var lastCode: String?
    public var lastText = ""           // the program's own sentence of the last refusal
    public var helperError: String?

    public init() {}

    /// The line the panel shows for its last refusal, as the Windows page shows it (shell.html anaCodeText):
    /// `analog.code.<code>` with the program's sentence in {text} and the code in {code}; "" without a refusal.
    public func codeText(_ texts: AnalogTexts) -> String {
        guard let code = lastCode else { return "" }
        return texts.text("analog.code.\(code)", ["text": lastText, "code": code])
    }

    /// The buttons of the row: its primary first, then its actions; what only the Windows window has (the report,
    /// the PC screen's Stop, the updater) is not offered here. Before the first snapshot: Check.
    public var verbs: [AnalogVerb] {
        guard let snapshot else { return [.check] }
        var out: [AnalogVerb] = []
        for name in [snapshot.primary].compactMap({ $0 }) + snapshot.actions {
            if let verb = AnalogVerb(rawValue: name), verb != .more, !out.contains(verb) {
                out.append(verb)
            }
        }
        return out
    }

    /// The consent boxes the shown buttons need, by text key.
    public var consentBoxes: [String] {
        var out: [String] = []
        for key in verbs.compactMap(\.consentKey) where !out.contains(key) {
            out.append(key)
        }
        return out
    }

    public func consentGiven(_ key: String) -> Bool {
        key == AnalogVerb.start.consentKey ? tryConsent : keepConsent
    }

    /// Nothing that needs a consent box goes out without it ticked; while a step runs or an answer is awaited only
    /// Stop and Cancel go out.
    public func canPress(_ verb: AnalogVerb) -> Bool {
        let stops = verb == .stop || verb == .cancel
        if !stops && (waiting || snapshot?.isBusy == true) {
            return false
        }
        guard let key = verb.consentKey else { return true }
        return consentGiven(key)
    }

    public mutating func apply(_ message: AnalogMessage) {
        switch message {
        case .snapshot(let next):
            take(next)
        case let .reply(_, ok, code, text, next):
            waiting = false
            lastCode = ok ? nil : code
            lastText = ok ? "" : text
            if let next { take(next) }
        case let .failed(code, text):
            waiting = false
            helperError = text.isEmpty ? code : text
        case .other:
            break
        }
    }

    /// Another row is another situation: a consent given for the last one does not carry over.
    private mutating func take(_ next: AnalogSnapshot) {
        if snapshot?.row != next.row {
            tryConsent = false
            keepConsent = false
        }
        snapshot = next
    }
}

/// The Windows panel's texts (gui/ui/i18n/<lang>.json, `analog.*`): the same keys and consent texts on both systems.
public struct AnalogTexts: Sendable {
    private let local: [String: String]
    private let english: [String: String]

    public init(english: [String: String], local: [String: String] = [:]) {
        self.english = english
        self.local = local
    }

    /// The `analog.*` strings of one language file.
    public static func parse(_ data: Data) -> [String: String]? {
        guard let object = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else { return nil }
        var out: [String: String] = [:]
        for (key, value) in object where key.hasPrefix("analog.") {
            if let text = value as? String { out[key] = text }
        }
        return out
    }

    /// en.json and, when `language` is not English, that language's file from `folder`.
    public static func load(folder: URL, language: String) -> AnalogTexts? {
        guard let english = (try? Data(contentsOf: folder.appendingPathComponent("en.json"))).flatMap(parse)
        else { return nil }
        let local = language == "en" ? [:]
            : (try? Data(contentsOf: folder.appendingPathComponent("\(language).json"))).flatMap(parse) ?? [:]
        return AnalogTexts(english: english, local: local)
    }

    public func has(_ key: String) -> Bool {
        local[key] != nil || english[key] != nil
    }

    /// The text of `key` (this language, else English, else the key itself) with `{name}` filled from `params`.
    public func text(_ key: String, _ params: [String: String] = [:]) -> String {
        var text = local[key] ?? english[key] ?? key
        for (name, value) in params {
            text = text.replacingOccurrences(of: "{\(name)}", with: value)
        }
        return text
    }
}
