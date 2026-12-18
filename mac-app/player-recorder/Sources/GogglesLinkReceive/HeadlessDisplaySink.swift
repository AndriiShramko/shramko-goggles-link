// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// MAC-PIPELINE: a display sink for headless operation (the gl-receive command without a
// window, and offline qualification). It accepts enqueued pictures and counts them but
// presents nothing: enqueue is never presentation, so every picture stays presentation-
// unknown. The real display is AVSampleBufferDisplaySink in the player library, hosted in
// the app's view; this sink lets the decode path run with no window server.
import CoreMedia
import Foundation
import GogglesLinkPlayer

public final class HeadlessDisplaySink: DisplaySink, @unchecked Sendable {
    private let lock = NSLock()
    private var enqueuedCount = 0
    public init() {}
    public var status: DisplayStatus { .unknown }
    public var failureDescription: String? { nil }
    public var isReadyForMoreMediaData: Bool { true }
    public func enqueue(_ frame: CMSampleBuffer) {
        lock.lock(); enqueuedCount += 1; lock.unlock()
    }
    public func flush() {}
    public var enqueued: Int { lock.lock(); defer { lock.unlock() }; return enqueuedCount }
}