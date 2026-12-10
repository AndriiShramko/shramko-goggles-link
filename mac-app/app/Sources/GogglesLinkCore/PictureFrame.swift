import Foundation

/// Which part of a screen the goggles show with given settings. The same arithmetic as the
/// ffmpeg filter in the backend (gl_picture.py), in screen pixels, for the preview in the app.
public struct PictureFrame: Equatable, Sendable {
    public struct Size: Equatable, Sendable {
        public let width: Double
        public let height: Double

        public init(width: Double, height: Double) {
            self.width = width
            self.height = height
        }

        public var aspect: Double { width / height }
    }

    public struct Rect: Equatable, Sendable {
        public let x: Double
        public let y: Double
        public let width: Double
        public let height: Double

        public init(x: Double, y: Double, width: Double, height: Double) {
            self.x = x
            self.y = y
            self.width = width
            self.height = height
        }
    }

    /// The picture the goggles take (upstream WIDTH x HEIGHT).
    public static let gogglesSize = Size(width: 1920, height: 1080)
    /// Shapes closer than this count as the same: 1366x768 is "16:9" too.
    private static let aspectTolerance = 0.01
    private static let movableFrom = 1.0     // screen pixels that must be cut off before a position matters

    public let screen: Size
    public let visible: Rect
    /// Bars in the goggles: the shown part is not 16:9.
    public let hasBars: Bool

    public init(screen: Size, settings: StreamSettings) {
        let known = screen.width > 0 && screen.height > 0 ? screen : Self.gogglesSize
        let target = Self.gogglesSize.aspect
        let fills = settings.picture == .fill
        let width = (fills ? min(known.width, known.height * target) : known.width) / settings.zoom
        let height = (fills ? min(known.height, known.width / target) : known.height) / settings.zoom
        self.screen = known
        self.visible = Rect(x: (known.width - width) * settings.panX,
                            y: (known.height - height) * settings.panY,
                            width: width, height: height)
        self.hasBars = abs(width / height - target) > Self.aspectTolerance
    }

    public var canMoveHorizontally: Bool { screen.width - visible.width >= Self.movableFrom }
    public var canMoveVertically: Bool { screen.height - visible.height >= Self.movableFrom }

    /// The position (panX, panY) that puts the centre of the shown part at this point of the
    /// screen, as far as the screen's edges allow. For dragging the part in the preview.
    public func pan(forCentreAtX x: Double, y: Double) -> (x: Double, y: Double) {
        (Self.pan(centre: x, shown: visible.width, total: screen.width),
         Self.pan(centre: y, shown: visible.height, total: screen.height))
    }

    private static func pan(centre: Double, shown: Double, total: Double) -> Double {
        let room = total - shown
        guard room >= movableFrom else { return StreamSettings.panCentre }
        return min(max((centre - shown / 2) / room, 0), 1)
    }
}
