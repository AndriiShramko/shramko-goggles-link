import Foundation

/// What the user chose for the stream. Stored as JSON in the app's preferences.
public struct StreamSettings: Equatable, Sendable, Codable {
    public enum Source: String, Sendable, Codable, CaseIterable {
        /// A whole screen.
        case desktop
        /// One window (only with the app's own capture helper).
        case window
        case test
    }

    /// The goggles' panel runs at about 100 Hz: only 50 and 100 divide it evenly (upstream ALLOWED_FPS).
    public enum FrameRate: Int, Sendable, Codable, CaseIterable {
        case automatic = 0, fps50 = 50, fps100 = 100
    }

    public enum Preset: String, Sendable, Codable, CaseIterable {
        case automatic, latency, fps, quality
    }

    public enum Encoder: String, Sendable, Codable, CaseIterable {
        case automatic
        case videoToolbox = "h264_videotoolbox"
        case x264 = "libx264"
    }

    /// How a screen that is not 16:9 gets into the 16:9 goggles (backend: gl_picture.py).
    public enum Picture: String, Sendable, Codable, CaseIterable {
        /// The whole screen, with bars where the shapes differ.
        case fit
        /// A 16:9 part of the screen fills the goggles.
        case fill
    }

    public static let zoomRange: ClosedRange<Double> = 1.0...3.0
    public static let bitrateRange: ClosedRange<Int> = 5...80
    public static let defaultBitrate = 40
    /// Position of the shown part: 0 = left / top, 1 = right / bottom.
    public static let panRange: ClosedRange<Double> = 0.0...1.0
    public static let panCentre = 0.5

    public let source: Source
    public let displayIndex: Int
    public let zoom: Double
    public let frameRate: FrameRate
    public let preset: Preset
    public let encoder: Encoder
    public let megabits: Int
    public let picture: Picture
    public let panX: Double
    public let panY: Double
    /// The window to show while the source is `.window`; 0 = none chosen. Window ids only live
    /// as long as the window, so a stored one is usually stale after a restart.
    public let windowID: UInt32
    /// Write the rate of sent pictures into the corner of the goggles' picture.
    public let showsFrameRate: Bool

    public init(source: Source = .desktop, displayIndex: Int = 0, zoom: Double = 1.0,
                frameRate: FrameRate = .automatic, preset: Preset = .automatic,
                encoder: Encoder = .automatic, megabits: Int = StreamSettings.defaultBitrate,
                picture: Picture = .fit, panX: Double = StreamSettings.panCentre,
                panY: Double = StreamSettings.panCentre, windowID: UInt32 = 0,
                showsFrameRate: Bool = false) {
        self.source = source
        self.windowID = windowID
        self.showsFrameRate = showsFrameRate
        self.displayIndex = max(0, displayIndex)
        self.zoom = min(max(zoom, Self.zoomRange.lowerBound), Self.zoomRange.upperBound)
        self.frameRate = frameRate
        self.preset = preset
        self.encoder = encoder
        self.megabits = min(max(megabits, Self.bitrateRange.lowerBound), Self.bitrateRange.upperBound)
        self.picture = picture
        self.panX = Self.clampedPan(panX)
        self.panY = Self.clampedPan(panY)
    }

    /// Stored values pass through `init` again, so a hand-edited or outdated file cannot bring
    /// values outside the ranges.
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.init(source: (try? c.decode(Source.self, forKey: .source)) ?? .desktop,
                  displayIndex: (try? c.decode(Int.self, forKey: .displayIndex)) ?? 0,
                  zoom: (try? c.decode(Double.self, forKey: .zoom)) ?? 1.0,
                  frameRate: (try? c.decode(FrameRate.self, forKey: .frameRate)) ?? .automatic,
                  preset: (try? c.decode(Preset.self, forKey: .preset)) ?? .automatic,
                  encoder: (try? c.decode(Encoder.self, forKey: .encoder)) ?? .automatic,
                  megabits: (try? c.decode(Int.self, forKey: .megabits)) ?? Self.defaultBitrate,
                  picture: (try? c.decode(Picture.self, forKey: .picture)) ?? .fit,
                  panX: (try? c.decode(Double.self, forKey: .panX)) ?? Self.panCentre,
                  panY: (try? c.decode(Double.self, forKey: .panY)) ?? Self.panCentre,
                  windowID: (try? c.decode(UInt32.self, forKey: .windowID)) ?? 0,
                  showsFrameRate: (try? c.decode(Bool.self, forKey: .showsFrameRate)) ?? false)
    }

    private static func clampedPan(_ value: Double) -> Double {
        guard !value.isNaN else { return panCentre }
        return min(max(value, panRange.lowerBound), panRange.upperBound)
    }

    private static func plain(_ value: Double, decimals: Int) -> String {
        String(format: "%.\(decimals)f", locale: Locale(identifier: "en_US_POSIX"), value)
    }

    // MARK: - Arguments

    /// Options for the upstream sender (everything after `--` of `gl_backend.py run`).
    /// Only what differs from the sender's own defaults is passed, so its automatic choices stay on.
    public var senderArguments: [String] {
        let display = source == .desktop ? ["--display", String(displayIndex)] : []
        let zoomed = zoom > 1.0 ? ["--zoom", Self.plain(zoom, decimals: 2)] : []
        let rate = frameRate != .automatic ? ["--fps", String(frameRate.rawValue)] : []
        let tuning = preset != .automatic ? ["--preset", preset.rawValue] : []
        // One window is always captured and encoded by the app's own helper (Apple's encoder).
        let chosenEncoder = encoder != .automatic && source != .window ? ["--encoder", encoder.rawValue] : []
        let bitrate = megabits != Self.defaultBitrate ? ["--mbit", String(megabits)] : []
        return display + zoomed + rate + tuning + chosenEncoder + bitrate
    }

    /// Options of the backend itself for the shown part. Empty for its default (whole screen, centred)
    /// and for the test picture, which already is 16:9.
    public var pictureArguments: [String] {
        let isDefault = picture == .fit && panX == Self.panCentre && panY == Self.panCentre
        guard source != .test, !isDefault else { return [] }
        return ["--picture", picture.rawValue,
                "--pan-x", Self.plain(panX, decimals: 3), "--pan-y", Self.plain(panY, decimals: 3)]
    }

    /// Arguments of the backend process for a stream with these settings, grabbed by ffmpeg.
    public var backendArguments: [String] {
        backendArguments(captureHelper: nil)
    }

    /// Arguments of the backend process for a stream with these settings.
    /// - Parameter captureHelper: path of the app's own capture helper, or nil to let ffmpeg grab
    ///   the screen. A window needs the helper; the backend refuses one without it.
    public func backendArguments(captureHelper: String?) -> [String] {
        // To the sender a window is a screen grab too: the helper swaps what is grabbed.
        let senderSource = source == .test ? Source.test : Source.desktop
        let helper = captureHelper.map { ["--capture-helper", $0] } ?? []
        let window = source == .window ? ["--window", String(windowID)] : []
        let rate = showsFrameRate && captureHelper != nil && source != .test ? ["--show-fps"] : []
        return ["run", "--source", senderSource.rawValue] + helper + window + rate + pictureArguments
            + ["--"] + senderArguments
    }

    // MARK: - Copies

    private func copy(source: Source? = nil, displayIndex: Int? = nil, zoom: Double? = nil,
                      frameRate: FrameRate? = nil, preset: Preset? = nil, encoder: Encoder? = nil,
                      megabits: Int? = nil, picture: Picture? = nil, panX: Double? = nil,
                      panY: Double? = nil, windowID: UInt32? = nil,
                      showsFrameRate: Bool? = nil) -> StreamSettings {
        StreamSettings(source: source ?? self.source, displayIndex: displayIndex ?? self.displayIndex,
                       zoom: zoom ?? self.zoom, frameRate: frameRate ?? self.frameRate,
                       preset: preset ?? self.preset, encoder: encoder ?? self.encoder,
                       megabits: megabits ?? self.megabits, picture: picture ?? self.picture,
                       panX: panX ?? self.panX, panY: panY ?? self.panY,
                       windowID: windowID ?? self.windowID,
                       showsFrameRate: showsFrameRate ?? self.showsFrameRate)
    }

    public func with(showsFrameRate: Bool) -> StreamSettings { copy(showsFrameRate: showsFrameRate) }

    /// Shows this window (and switches the source to it).
    public func with(windowID: UInt32) -> StreamSettings { copy(source: .window, windowID: windowID) }

    public func with(source: Source) -> StreamSettings { copy(source: source) }
    public func with(displayIndex: Int) -> StreamSettings { copy(displayIndex: displayIndex) }
    public func with(zoom: Double) -> StreamSettings { copy(zoom: zoom) }
    public func with(frameRate: FrameRate) -> StreamSettings { copy(frameRate: frameRate) }
    public func with(preset: Preset) -> StreamSettings { copy(preset: preset) }
    public func with(encoder: Encoder) -> StreamSettings { copy(encoder: encoder) }
    public func with(megabits: Int) -> StreamSettings { copy(megabits: megabits) }
    public func with(picture: Picture) -> StreamSettings { copy(picture: picture) }
    public func with(panX: Double) -> StreamSettings { copy(panX: panX) }
    public func with(panY: Double) -> StreamSettings { copy(panY: panY) }
}
