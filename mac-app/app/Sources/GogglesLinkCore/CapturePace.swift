import CoreMedia

/// Lets at most `framesPerSecond` captured pictures a second through.
///
/// ScreenCaptureKit drops a picture that comes a little earlier than `minimumFrameInterval` after the
/// previous one. With exactly 1/fps a 100 Hz screen gave 86-90 pictures a second instead of 100
/// (tinkerglass-org/eyepiece-pc issue #11, measured by oxyp1e on an M5 with Goggles 3). So the system is
/// asked for a shorter interval, and this rule keeps the rate that was asked for on a faster screen.
public struct CapturePace: Equatable, Sendable {
    private let period: Double
    private var due = -Double.infinity

    public init(framesPerSecond: Int) {
        period = 1 / Double(max(framesPerSecond, 1))
    }

    /// 1/(1.2 x fps), the value proposed in that issue: its `--fps 120` runs gave 94-100 pictures a second
    /// on the 100 Hz screen.
    public static func captureInterval(framesPerSecond: Int) -> CMTime {
        CMTime(value: 5, timescale: CMTimeScale(max(framesPerSecond, 1) * 6))
    }

    /// Whether the picture that arrived at `now` (seconds of a clock that only goes forward) is sent. A picture
    /// may be early by at most one period; a pause saves up nothing.
    public mutating func takes(at now: Double) -> Bool {
        guard now >= due else { return false }
        due = max(due + period, now)
        return true
    }
}
