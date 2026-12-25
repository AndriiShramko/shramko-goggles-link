import CoreMedia
import Testing
@testable import GogglesLinkCore

@Suite("The rate of the captured pictures")
struct CapturePaceTests {
    private func sent(_ framesPerSecond: Int, screen: Double, jitter: Double = 0, seconds: Int = 10) -> Int {
        var pace = CapturePace(framesPerSecond: framesPerSecond)
        return (0..<Int(screen) * seconds).filter { index in
            pace.takes(at: Double(index) / screen + (index.isMultiple(of: 2) ? 0 : -jitter))
        }.count
    }

    @Test("The system is asked for an interval shorter than one picture, so an early picture is not lost")
    func shorterInterval() {
        #expect(CMTimeGetSeconds(CapturePace.captureInterval(framesPerSecond: 100)) < 1.0 / 100)
        #expect(abs(CMTimeGetSeconds(CapturePace.captureInterval(framesPerSecond: 100)) - 1.0 / 120) < 1e-9)
        #expect(abs(CMTimeGetSeconds(CapturePace.captureInterval(framesPerSecond: 60)) - 1.0 / 72) < 1e-9)
    }

    @Test("A screen at the asked rate loses nothing, even with pictures that come 1 ms early")
    func sameRate() {
        #expect(sent(100, screen: 100) == 1000)
        #expect(sent(100, screen: 100, jitter: 0.001) >= 999)
        #expect(sent(60, screen: 60, jitter: 0.001) >= 599)
    }

    @Test("A faster screen gives the asked rate, not its own")
    func fasterScreen() {
        #expect((999...1001).contains(sent(100, screen: 120)))
        #expect((599...601).contains(sent(60, screen: 72)))
    }

    @Test("A pause saves up no burst")
    func noBurst() {
        var pace = CapturePace(framesPerSecond: 100)
        // takes(at:) is mutating, so it cannot sit inside the #expect macro (which binds
        // its operands immutably). Call it in order first, then assert the results.
        let took0 = pace.takes(at: 0)
        let took5 = pace.takes(at: 5)
        let took5_001 = pace.takes(at: 5.001)
        let took5_002 = pace.takes(at: 5.002)
        let took5_009 = pace.takes(at: 5.009)
        let took5_0101 = pace.takes(at: 5.0101)
        #expect(took0)
        #expect(took5)
        #expect(took5_001)
        #expect(!took5_002)
        #expect(!took5_009)
        #expect(took5_0101)
    }
}
