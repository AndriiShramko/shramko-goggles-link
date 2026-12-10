import Foundation

/// The command line of the capture helper (`gl-capture stream ...`), as the backend writes it
/// (gl_capture.py). Everything is validated here, before any capture starts.
public struct CaptureOptions: Equatable, Sendable {
    public enum Target: Equatable, Sendable {
        /// A screen by its position in CGGetActiveDisplayList (0 = main display).
        case display(Int)
        /// One window by its window id.
        case window(UInt32)
    }

    public enum ParseError: Error, Equatable {
        case usage(String)
    }

    /// What the helper says when its window is closed. The backend looks for these words (gl_capture.py).
    public static let windowClosed = "the chosen window is not open any more"

    public static let frameRates = 1...240
    public static let megabitRange = 1...200
    public static let keyframeSeconds = 1...10

    public let target: Target
    public let framesPerSecond: Int
    public let megabits: Int
    public let keyframeSeconds: Int
    /// Stop after this many pictures; 0 = run until the reader goes away.
    public let frameLimit: Int
    /// Encode but write nothing: the sender's probe only wants to know that it works.
    public let discardsOutput: Bool
    /// Write the rate of sent pictures into the corner of the picture.
    public let showsFrameRate: Bool
    /// Framing, zoom and position, in the form the preview's arithmetic takes.
    public let framing: StreamSettings

    public init(arguments: [String]) throws(ParseError) {
        guard arguments.first == "stream" else { throw .usage("the first argument must be: stream") }
        let (values, flags) = try Self.split(Array(arguments.dropFirst()))

        self.target = try Self.target(values)
        self.framesPerSecond = try Self.integer(values, "--fps", in: Self.frameRates)
        self.megabits = try Self.integer(values, "--mbit", in: Self.megabitRange)
        self.keyframeSeconds = try Self.integer(values, "--keyframe-seconds", in: Self.keyframeSeconds, default: 1)
        self.frameLimit = try Self.integer(values, "--frames", in: 0...Int(Int32.max), default: 0)
        self.discardsOutput = flags.contains("--discard")
        self.showsFrameRate = flags.contains("--show-fps")
        guard let picture = StreamSettings.Picture(rawValue: values["--picture"] ?? "fit") else {
            throw .usage("--picture must be fit or fill")
        }
        self.framing = StreamSettings(
            zoom: try Self.number(values, "--zoom", in: StreamSettings.zoomRange, default: 1),
            picture: picture,
            panX: try Self.number(values, "--pan-x", in: StreamSettings.panRange, default: StreamSettings.panCentre),
            panY: try Self.number(values, "--pan-y", in: StreamSettings.panRange, default: StreamSettings.panCentre))
    }

    private static let valueOptions: Set<String> = ["--display", "--window", "--fps", "--mbit", "--keyframe-seconds",
                                                    "--frames", "--picture", "--zoom", "--pan-x", "--pan-y"]
    private static let flagOptions: Set<String> = ["--discard", "--show-fps"]

    private static func split(_ arguments: [String]) throws(ParseError) -> ([String: String], Set<String>) {
        var values: [String: String] = [:]
        var flags: Set<String> = []
        var index = 0
        while index < arguments.count {
            let name = arguments[index]
            if flagOptions.contains(name) {
                flags.insert(name)
                index += 1
            } else if valueOptions.contains(name), index + 1 < arguments.count {
                values[name] = arguments[index + 1]
                index += 2
            } else {
                throw .usage("unknown or incomplete option: \(name)")
            }
        }
        return (values, flags)
    }

    private static func target(_ values: [String: String]) throws(ParseError) -> Target {
        switch (values["--display"], values["--window"]) {
        case (let display?, nil):
            guard let index = Int(display), index >= 0 else { throw .usage("--display must be 0 or more") }
            return .display(index)
        case (nil, let window?):
            guard let id = UInt32(window), id > 0 else { throw .usage("--window must be a window id") }
            return .window(id)
        default:
            throw .usage("give exactly one of --display and --window")
        }
    }

    private static func integer(_ values: [String: String], _ name: String, in range: ClosedRange<Int>,
                                default fallback: Int? = nil) throws(ParseError) -> Int {
        guard let text = values[name] else {
            if let fallback { return fallback }
            throw .usage("\(name) is required")
        }
        guard let value = Int(text), range.contains(value) else {
            throw .usage("\(name) must be \(range.lowerBound)...\(range.upperBound), got \(text)")
        }
        return value
    }

    private static func number(_ values: [String: String], _ name: String, in range: ClosedRange<Double>,
                               default fallback: Double) throws(ParseError) -> Double {
        guard let text = values[name] else { return fallback }
        guard let value = Double(text), range.contains(value) else {
            throw .usage("\(name) must be \(range.lowerBound)...\(range.upperBound), got \(text)")
        }
        return value
    }
}

public extension PictureFrame {
    /// Where the shown part lands in the goggles' picture: as large as fits, centred, with bars
    /// where the shapes differ.
    var placement: Rect {
        let box = Self.gogglesSize
        let shape = visible.width / visible.height
        let size = shape > box.aspect
            ? Size(width: box.width, height: box.width / shape)
            : Size(width: box.height * shape, height: box.height)
        return Rect(x: (box.width - size.width) / 2, y: (box.height - size.height) / 2,
                    width: size.width, height: size.height)
    }
}
