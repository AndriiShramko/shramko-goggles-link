import Foundation

/// States the backend reports. Keep in sync with STATES in backend/gl_events.py.
public enum BackendState: String, Equatable, Sendable, CaseIterable {
    case starting
    case waitingUSB = "waiting_usb"
    case usbBusy = "usb_busy"
    case gogglesSilent = "goggles_silent"
    case enablingService = "enabling_service"
    case waitingADB = "waiting_adb"
    case deploying
    case startingStream = "starting_stream"
    case streaming
    case reconnecting
    case stopping
    case stopped
    case uninstalling
    case done
}

public struct DeviceInfo: Equatable, Sendable {
    public let connected: Bool
    public let model: String?
    public let firmware: String?

    public init(connected: Bool = true, model: String?, firmware: String?) {
        self.connected = connected
        self.model = model
        self.firmware = firmware
    }
}

public struct StreamStats: Equatable, Sendable {
    public let sendFPS: Double
    public let shownFPS: Double
    public let latencyP50ms: Double
    public let latencyP95ms: Double

    public init(sendFPS: Double, shownFPS: Double, latencyP50ms: Double, latencyP95ms: Double) {
        self.sendFPS = sendFPS
        self.shownFPS = shownFPS
        self.latencyP50ms = latencyP50ms
        self.latencyP95ms = latencyP95ms
    }
}

public struct PictureInfo: Equatable, Sendable {
    public let capture: String
    public let encoder: String
    public let fps: Int

    public init(capture: String, encoder: String, fps: Int) {
        self.capture = capture
        self.encoder = encoder
        self.fps = fps
    }
}

public enum LogLevel: String, Equatable, Sendable {
    case info, warn
}

/// One line of the backend's JSON-lines protocol (version 1).
public enum BackendEvent: Equatable, Sendable {
    case state(BackendState)
    case log(LogLevel, String)
    case device(DeviceInfo)
    case stats(StreamStats)
    case picture(PictureInfo)
    case error(code: String, text: String)
    case exit(code: Int)
    /// A line that is not a known event: shown in the log, never acted on.
    case unparsed(String)

    public static let protocolVersion = 1

    public static func parse(line: String) -> BackendEvent {
        guard let data = line.data(using: .utf8),
              let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              (object["v"] as? Int) == protocolVersion,
              let kind = object["event"] as? String
        else { return .unparsed(line) }
        return decode(kind: kind, object: object) ?? .unparsed(line)
    }

    private static func decode(kind: String, object: [String: Any]) -> BackendEvent? {
        switch kind {
        case "state":
            return (object["state"] as? String).flatMap(BackendState.init(rawValue:)).map(BackendEvent.state)
        case "log":
            guard let text = object["text"] as? String else { return nil }
            return .log(LogLevel(rawValue: object["level"] as? String ?? "") ?? .info, text)
        case "device":
            return .device(DeviceInfo(connected: object["connected"] as? Bool ?? true,
                                      model: object["model"] as? String,
                                      firmware: object["firmware"] as? String))
        case "stats":
            guard let send = number(object["send_fps"]), let shown = number(object["shown_fps"]),
                  let p50 = number(object["lat_p50_ms"]), let p95 = number(object["lat_p95_ms"])
            else { return nil }
            return .stats(StreamStats(sendFPS: send, shownFPS: shown, latencyP50ms: p50, latencyP95ms: p95))
        case "picture":
            guard let capture = object["capture"] as? String, let encoder = object["encoder"] as? String,
                  let fps = number(object["fps"])
            else { return nil }
            return .picture(PictureInfo(capture: capture, encoder: encoder, fps: Int(fps)))
        case "error":
            guard let code = object["code"] as? String, let text = object["text"] as? String else { return nil }
            return .error(code: code, text: text)
        case "exit":
            return number(object["code"]).map { .exit(code: Int($0)) }
        default:
            return nil
        }
    }

    private static func number(_ value: Any?) -> Double? {
        // JSON booleans bridge to NSNumber too; a boolean is not a number here.
        guard let n = value as? NSNumber, CFGetTypeID(n) != CFBooleanGetTypeID() else { return nil }
        return n.doubleValue
    }
}
