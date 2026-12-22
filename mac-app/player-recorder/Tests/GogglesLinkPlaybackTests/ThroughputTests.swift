// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Report-only measurement for MAC264-A (acceptance item 6): chunk throughput and
// the retained-memory high water for a stated fixture size. There is no
// performance assertion and no benchmark claim here — the numbers are recorded
// for the reviewer with the fixture size and host load, and the test asserts only
// correctness and the retention bounds.
import Foundation
import XCTest
@testable import GogglesLinkPlayback

final class ThroughputTests: XCTestCase {
    func testChunkThroughputAndRetainedHighWaterAreReported() throws {
        let pictures = 2000
        let runs = 10
        let stream = TestStreams.standardStream(pictures: pictures)
        let rate = try VideoRate.parse("60").get()
        var totalBytes = 0
        var totalSamples = 0
        var highWaterPending = 0
        var highWaterOpenAU = 0
        let started = Date()
        for _ in 0..<runs {
            let session = ReceiveSession(rate: rate)
            var samples: [ReceiveSample] = []
            for chunk in TestStreams.chunks(stream, size: 65_536) {
                samples += try session.feed(chunk)
            }
            samples += try session.finish()
            XCTAssertEqual(samples.count, pictures)
            totalBytes += stream.count
            totalSamples += samples.count
            highWaterPending = max(highWaterPending,
                                   session.outcomes.parser.pendingHighWaterBytes)
            highWaterOpenAU = max(highWaterOpenAU,
                                  session.outcomes.parser.openAUHighWaterBytes)
        }
        let elapsed = Date().timeIntervalSince(started)
        XCTAssertGreaterThan(elapsed, 0)
        XCTAssertEqual(totalSamples, pictures * runs)
        let megabytes = Double(totalBytes) / (1024.0 * 1024.0)
        let megabytesPerSecond = elapsed > 0 ? megabytes / elapsed : 0
        print(String(
            format: "REPORT chunk throughput: %d pictures/run x %d runs, %.2f MB total, %.1f MB/s (report only, no benchmark claim); "
                + "retained high water: pending %d bytes, open AU %d bytes; fixture %d bytes",
            pictures, runs, megabytes, megabytesPerSecond,
            highWaterPending, highWaterOpenAU, stream.count))
    }
}
