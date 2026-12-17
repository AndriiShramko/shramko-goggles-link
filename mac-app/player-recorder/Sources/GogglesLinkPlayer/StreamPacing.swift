// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// MAC-PIPELINE: real-time playback pacing, extracted from the gl-player command so the
// command and the integrated pipeline share one implementation. Pictures are offered at the
// stream's own rate, so the display path sees what a live wire would. Waiting is sliced and
// cancellation-aware.
//
// Pacing after a wait (the independent review's observation O4): the clock is anchored to
// the process/run start and the first presentation timestamp, so after a long join or sync
// wait the player catches up to the stream's timeline instead of replaying a backlog. That
// is the wanted behaviour for LIVE playback (a frozen-then-resumed picture should jump to
// "now", not replay stale frames). For file playback it is a fast-forward after a recovery;
// the pipeline's offline mode disables pacing entirely when throughput, not presentation
// cadence, is being measured. This is documented in PLAYBACK-RECOVERY.md and ARCHITECTURE.md.
import CoreMedia
import Foundation

public final class StreamPacing: @unchecked Sendable {
    private let started = Date()
    private var first: CMTime?

    public init() {}

    /// Waits until the stream timeline reaches `presentationTime`. Returns false if cancelled.
    public func wait(for presentationTime: CMTime, cancelled: () -> Bool) -> Bool {
        if first == nil { first = presentationTime }
        guard let first else { return true }
        let target = CMTimeGetSeconds(CMTimeSubtract(presentationTime, first))
        while true {
            if cancelled() { return false }
            let remaining = target - Date().timeIntervalSince(started)
            if remaining <= 0 { return true }
            Thread.sleep(forTimeInterval: min(remaining, 0.02))
        }
    }
}