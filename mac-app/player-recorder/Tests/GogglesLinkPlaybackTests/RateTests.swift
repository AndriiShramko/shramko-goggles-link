// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Rate and duration checks for the receive library: exact rational parsing (integer, exact
// decimal, fraction) in 1–240 inclusive, rejection with a reason for every bad
// input, checked CMTime construction, and the exact whole-slot comparison. No
// floating-point value appears anywhere in these expectations.
import CoreMedia
import XCTest
@testable import GogglesLinkPlayback

final class RateTests: XCTestCase {
    // MARK: accepted rates

    func testIntegerRatesAreAcceptedExactly() throws {
        let thirty = try VideoRate.parse("30").get()
        XCTAssertEqual(thirty.numerator, 30)
        XCTAssertEqual(thirty.denominator, 1)
        let sixty = try VideoRate.parse("60").get()
        XCTAssertEqual(sixty.numerator, 60)
        XCTAssertEqual(sixty.denominator, 1)
        let one = try VideoRate.parse("1").get()
        XCTAssertEqual(one.numerator, 1)
        let top = try VideoRate.parse("240").get()
        XCTAssertEqual(top.numerator, 240)
    }

    func testExactDecimalRatesAreParsedDigitwise() throws {
        // "29.97" is exactly 2997/100 — no Double, no rounding.
        let rate = try VideoRate.parse("29.97").get()
        XCTAssertEqual(rate.numerator, 2997)
        XCTAssertEqual(rate.denominator, 100)
        let duration = rate.frameDuration
        XCTAssertEqual(duration.value, 100)
        XCTAssertEqual(duration.timescale, 2997)
    }

    func testFractionRatesAreAcceptedAndReduced() throws {
        let ntsc30 = try VideoRate.parse("30000/1001").get()
        XCTAssertEqual(ntsc30.numerator, 30000)
        XCTAssertEqual(ntsc30.denominator, 1001)
        let ntsc60 = try VideoRate.parse("60000/1001").get()
        XCTAssertEqual(ntsc60.numerator, 60000)
        XCTAssertEqual(ntsc60.denominator, 1001)
        // Reduction: 480/2 is the same rate as 240/1.
        let reduced = try VideoRate.parse("480/2").get()
        XCTAssertEqual(reduced.numerator, 240)
        XCTAssertEqual(reduced.denominator, 1)
        // In-range non-integer fraction.
        let slow = try VideoRate.parse("15/2").get()
        XCTAssertEqual(slow.numerator, 15)
        XCTAssertEqual(slow.denominator, 2)
    }

    // MARK: rejections — every reason, with the exact reason

    func testAbsentRateIsRejected() {
        XCTAssertEqual(VideoRate.parse(nil), .failure(.absent))
        XCTAssertEqual(VideoRate.parse(""), .failure(.absent))
    }

    func testNonFiniteRateIsRejected() {
        XCTAssertEqual(VideoRate.parse("nan"), .failure(.nonFinite("nan")))
        XCTAssertEqual(VideoRate.parse("inf"), .failure(.nonFinite("inf")))
        XCTAssertEqual(VideoRate.parse("-inf"), .failure(.nonFinite("-inf")))
    }

    func testMalformedRateIsRejected() {
        for text in ["abc", "1e9", "29.97abc", "30/", "/30", "+30", "-30",
                     "30.0.1", " 30", "30 ", "30/1/2", "0x1E"] {
            guard case .failure(let reason) = VideoRate.parse(text) else {
                XCTFail("\"\(text)\" must be rejected")
                continue
            }
            guard case .malformed = reason else {
                XCTFail("\"\(text)\" expected malformed, got \(reason)")
                continue
            }
        }
    }

    func testOutOfRangeRateIsRejected() {
        // The accepted range is 1–240 inclusive; the earlier candidate's CLI accepted any v > 0,
        // so "0.5" was valid there and is rejected here (changed expectation, documented).
        for text in ["0", "0.0", "0.5", "1/2", "241", "240.001"] {
            guard case .failure(let reason) = VideoRate.parse(text) else {
                XCTFail("\"\(text)\" must be rejected")
                continue
            }
            guard case .outOfRange = reason else {
                XCTFail("\"\(text)\" expected out-of-range, got \(reason)")
                continue
            }
        }
    }

    func testUnrepresentableRateIsRejected() {
        // Zero denominator.
        XCTAssertEqual(VideoRate.parse("30/0"), .failure(.unrepresentable("30/0")))
        // Digit strings that overflow Int64.
        XCTAssertEqual(VideoRate.parse("99999999999999999999"),
                       .failure(.unrepresentable("99999999999999999999")))
        XCTAssertEqual(VideoRate.parse("240.000000000000000001"),
                       .failure(.unrepresentable("240.000000000000000001")))
        // In range exactly, but the reduced numerator will not fit a CMTimeScale.
        let borderline = VideoRate.parse("2147483648/8947849")
        guard case .failure(.unrepresentable) = borderline else {
            return XCTFail("expected unrepresentable timescale, got \(borderline)")
        }
    }

    func testRejectReasonsAreNamed() {
        XCTAssertEqual(RationalReject.absent.reason, "absent")
        XCTAssertEqual(RationalReject.malformed("x").reason, "malformed")
        XCTAssertEqual(RationalReject.nonFinite("x").reason, "nonfinite")
        XCTAssertEqual(RationalReject.outOfRange("x").reason, "out-of-range")
        XCTAssertEqual(RationalReject.unrepresentable("x").reason, "unrepresentable")
    }

    // MARK: checked CMTime construction

    func testPresentationTimestampsAreExactAtLongIndices() throws {
        let rate = try VideoRate.parse("30000/1001").get()
        let pts = try rate.presentationTimeStamp(at: 100_000).get()
        // Exactly 100000 * 1001 / 30000 seconds; the fraction stays unreduced in
        // the numerator/timescale pair the caller receives.
        XCTAssertEqual(pts.value, 100_000 * 1001)
        XCTAssertEqual(pts.timescale, 30_000)
        let later = try rate.presentationTimeStamp(at: 5_000_000).get()
        XCTAssertEqual(later.value, 5_000_000 * 1001)
        XCTAssertEqual(later.timescale, 30_000)
        // Zero-based: index 0 is the origin.
        let first = try rate.presentationTimeStamp(at: 0).get()
        XCTAssertEqual(first.value, 0)
    }

    func testPresentationTimestampOverflowIsRejectedNotClamped() throws {
        let rate = try VideoRate.parse("30000/1001").get()
        guard case .failure(.unrepresentable) = rate.presentationTimeStamp(at: Int64.max) else {
            return XCTFail("expected unrepresentable at Int64.max")
        }
        guard case .failure(.outOfRange) = rate.presentationTimeStamp(at: -1) else {
            return XCTFail("expected out-of-range for a negative index")
        }
    }

    // MARK: the whole-slot rule

    func testWholeSlotRuleAtThirtyWithFifthOfASecond() throws {
        let rate = try VideoRate.parse("30").get()
        let limit = try ExactDuration.parse("0.2").get()
        XCTAssertEqual(limit.value, 1)
        XCTAssertEqual(limit.timescale, 5)
        // Slots 0..5 end at 1/30 .. 6/30 = 0.2 — inside the limit. Slot 6 ends
        // at 7/30 > 0.2 — outside. Exact integer comparison, no rounding.
        for index in 0..<6 {
            XCTAssertTrue(rate.wholeSlotFits(index: Int64(index), limit: limit),
                          "slot \(index) must fit")
        }
        XCTAssertFalse(rate.wholeSlotFits(index: 6, limit: limit), "slot 6 must not fit")
        XCTAssertFalse(rate.wholeSlotFits(index: 41, limit: limit))
    }

    func testWholeSlotRuleExactnessAtBoundary() throws {
        // 3/7 seconds at 7 pictures per second: slot 2 ends at exactly 3/7 and
        // fits (<=); slot 3 does not. A float comparison of (index+1)/7 vs 3/7
        // rounds on both sides; this test pins the exact integer rule.
        let rate = try VideoRate.parse("7").get()
        let limit = try ExactDuration.parse("3/7").get()
        XCTAssertTrue(rate.wholeSlotFits(index: 2, limit: limit))
        XCTAssertFalse(rate.wholeSlotFits(index: 3, limit: limit))
    }

    func testWholeSlotRuleExactnessWithLargeProducts() throws {
        // Exercises the 128-bit path: numerator * limit.value exceeds 64 bits.
        let rate = try VideoRate.parse("30000/1001").get()
        let huge = try ExactDuration.parse("1000000000000000").get()   // 10^15 s
        XCTAssertTrue(rate.wholeSlotFits(index: 1_000_000_000, limit: huge))
        // Same shape, tightened until it no longer fits: (index+1)*1001*1 > 10^15*30000
        // fails already at small indices, so use a moderate index instead.
        let tight = try ExactDuration.parse("1").get()                  // 1 second
        XCTAssertFalse(rate.wholeSlotFits(index: 30, limit: tight))      // 31/30 s > 1 s
        XCTAssertTrue(rate.wholeSlotFits(index: 28, limit: tight))       // 29/30 s <= 1 s
        XCTAssertFalse(rate.wholeSlotFits(index: -1, limit: tight))
    }

    func testExactDurationParsing() throws {
        let fifth = try ExactDuration.parse("0.2").get()
        XCTAssertEqual(fifth.value, 1)
        XCTAssertEqual(fifth.timescale, 5)
        let seconds = try ExactDuration.parse("2").get()
        XCTAssertEqual(seconds.value, 2)
        XCTAssertEqual(seconds.timescale, 1)
        let third = try ExactDuration.parse("1/3").get()
        XCTAssertEqual(third.value, 1)
        XCTAssertEqual(third.timescale, 3)
        let time = third.time
        XCTAssertEqual(time.value, 1)
        XCTAssertEqual(time.timescale, 3)
    }

    func testExactDurationRejections() {
        XCTAssertEqual(ExactDuration.parse(nil), .failure(.absent))
        XCTAssertEqual(ExactDuration.parse(""), .failure(.absent))
        XCTAssertEqual(ExactDuration.parse("0"), .failure(.outOfRange("0")))
        XCTAssertEqual(ExactDuration.parse("0.0"), .failure(.outOfRange("0.0")))
        XCTAssertEqual(ExactDuration.parse("-1"), .failure(.malformed("-1")))
        XCTAssertEqual(ExactDuration.parse("abc"), .failure(.malformed("abc")))
        XCTAssertEqual(ExactDuration.parse("nan"), .failure(.nonFinite("nan")))
        XCTAssertEqual(ExactDuration.parse("1/0"), .failure(.unrepresentable("1/0")))
        // A denominator that will not fit a CMTimeScale.
        XCTAssertEqual(ExactDuration.parse("0.0000000001"),
                       .failure(.unrepresentable("0.0000000001")))
    }
}
