// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The explicit rational clock of the receive direction (issue #264, MAC264-A). The
// caller states the rate; nothing here assumes a device rate, and nothing here rounds
// through a Double: an integer, an exact decimal or a fraction is parsed digit by digit
// into a reduced p/q pair, every rejection carries a reason, and the whole-slot rule
// compares exact integer products (128-bit where the products demand it).
import CoreMedia
import Foundation

/// Why a rational value was rejected. Every rejection the caller can hit has a case;
/// there is no silent fallback and no default rate.
public enum RationalReject: Error, Equatable, Sendable {
    /// No value was supplied at all (nil or empty text).
    case absent
    /// The text is not an integer, exact decimal or fraction in the accepted grammar.
    case malformed(String)
    /// The text names a non-finite value (nan, inf, …).
    case nonFinite(String)
    /// Parsed exactly, but outside the range the caller asked for.
    case outOfRange(String)
    /// Grammatically fine and in range, but not representable: a zero denominator or a
    /// digit string that overflows the fixed-width integers, or a reduced numerator that
    /// will not fit a CMTimeScale.
    case unrepresentable(String)

    /// A short, stable word for logs and test expectations.
    public var reason: String {
        switch self {
        case .absent: return "absent"
        case .malformed: return "malformed"
        case .nonFinite: return "nonfinite"
        case .outOfRange: return "out-of-range"
        case .unrepresentable: return "unrepresentable"
        }
    }
}

/// An explicit frame rate as an exact reduced fraction `numerator / denominator` pictures
/// per second, restricted to 1–240 inclusive. "29.97" is exactly 2997/100, "30000/1001"
/// stays 30000/1001; no floating-point value ever enters the clock.
public struct VideoRate: Equatable, Sendable {
    /// Pictures per second numerator (also the CMTimeScale of one frame).
    public let numerator: Int64
    /// Pictures per second denominator (also the value of one frame's duration).
    public let denominator: Int64

    /// Parses an explicit rate in 1–240 inclusive: integer ("30"), exact decimal
    /// ("29.97") or fraction ("30000/1001"), reduced. Rejects absent, malformed,
    /// non-finite, out-of-range and unrepresentable inputs with `RationalReject`.
    public static func parse(_ text: String?) -> Result<VideoRate, RationalReject> {
        switch ExactRational.parse(text) {
        case .failure(let reject):
            return .failure(reject)
        case .success(let value):
            // Range 1–240, checked exactly: numerator >= denominator, and
            // numerator <= 240 * denominator (the product is taken in 128 bits).
            guard value.numerator >= value.denominator else {
                return .failure(.outOfRange(text ?? ""))
            }
            let limit = UInt128.multiply(UInt64(clamping: value.denominator), 240)
            let numerator = UInt128(value.numerator)
            guard numerator <= limit else {
                return .failure(.outOfRange(text ?? ""))
            }
            // The reduced numerator becomes a CMTimeScale (Int32).
            guard value.numerator <= Int64(Int32.max) else {
                return .failure(.unrepresentable(text ?? ""))
            }
            return .success(VideoRate(numerator: value.numerator, denominator: value.denominator))
        }
    }

    private init(numerator: Int64, denominator: Int64) {
        self.numerator = numerator
        self.denominator = denominator
    }

    /// One picture's duration, exactly `denominator / numerator` seconds.
    public var frameDuration: CMTime {
        CMTime(value: CMTimeValue(denominator), timescale: CMTimeScale(numerator))
    }

    /// The zero-based presentation timestamp of selected picture `index`, exactly
    /// `index * denominator / numerator` seconds. Checked: an index whose product
    /// overflows CMTimeValue is rejected as `unrepresentable`, never clamped.
    public func presentationTimeStamp(at index: Int64) -> Result<CMTime, RationalReject> {
        guard index >= 0 else { return .failure(.outOfRange(String(index))) }
        let (product, overflow) = index.multipliedReportingOverflow(by: denominator)
        guard !overflow else {
            return .failure(.unrepresentable("presentation timestamp at index \(index)"))
        }
        return .success(CMTime(value: CMTimeValue(product), timescale: CMTimeScale(numerator)))
    }

    /// The whole-slot rule: the selected picture at zero-based slot `index` occupies the
    /// half-open interval `[index, index + 1)` of whole frame slots, so it fits inside an
    /// exact limit `limitValue / limitTimescale` exactly when
    /// `(index + 1) * denominator * limitTimescale <= limitValue * numerator`.
    /// Both sides are exact integer products (128-bit); there is no rounding to compare.
    public func wholeSlotFits(index: Int64, limit: ExactDuration) -> Bool {
        guard index >= 0 else { return false }
        // Left: (index + 1) * denominator, then * limitTimescale. The first product is
        // exact in 128 bits; the second stays within 128 bits for every representable
        // input (index+1 < 2^63, denominator <= 2^31, limitTimescale <= 2^31, so the
        // product is below 2^125). Overflow saturates to a value that cannot lose a
        // comparison against the right side, which is below 2^95.
        let slotCount = index == Int64.max ? UInt64.max : UInt64(bitPattern: index + 1)
        let slots = UInt128.multiply(slotCount, UInt64(clamping: denominator))
        let left = slots.scaled(by: UInt64(clamping: limit.timescale))
        let right = UInt128.multiply(UInt64(clamping: limit.value), UInt64(clamping: numerator))
        return left <= right
    }
}

/// An exact duration limit: `value / timescale` seconds, reduced, strictly positive.
public struct ExactDuration: Equatable, Sendable {
    public let value: Int64
    public let timescale: Int64

    /// Parses a positive exact duration — integer seconds ("2"), exact decimal ("0.2")
    /// or fraction ("1/3") — reduced. Same rejection reasons as `VideoRate.parse`,
    /// with the range "greater than zero" instead of 1–240.
    public static func parse(_ text: String?) -> Result<ExactDuration, RationalReject> {
        switch ExactRational.parse(text) {
        case .failure(let reject):
            return .failure(reject)
        case .success(let value):
            guard value.numerator > 0 else {
                return .failure(.outOfRange(text ?? ""))
            }
            guard value.denominator <= Int64(Int32.max) else {
                return .failure(.unrepresentable(text ?? ""))
            }
            return .success(ExactDuration(value: value.numerator, timescale: value.denominator))
        }
    }

    private init(value: Int64, timescale: Int64) {
        self.value = value
        self.timescale = timescale
    }

    /// Exactly `value / timescale` seconds as a CMTime.
    public var time: CMTime {
        CMTime(value: CMTimeValue(value), timescale: CMTimeScale(timescale))
    }
}

/// The shared exact parser: integer, exact decimal or fraction, digit by digit,
/// reduced by the greatest common divisor. No Double, no locale, no rounding.
enum ExactRational {
    struct Value: Equatable {
        var numerator: Int64
        var denominator: Int64
    }

    static func parse(_ text: String?) -> Result<Value, RationalReject> {
        guard let text, !text.isEmpty else { return .failure(.absent) }
        let lowered = text.lowercased()
        if ["nan", "inf", "+inf", "-inf", "infinity", "+infinity", "-infinity"].contains(lowered) {
            return .failure(.nonFinite(text))
        }
        let value: Value
        if let slash = text.firstIndex(of: "/") {
            // Fraction: digits / digits.
            let lhs = String(text[text.startIndex..<slash])
            let rhs = String(text[text.index(after: slash)...])
            guard isDigits(lhs), isDigits(rhs), slash != text.startIndex,
                  text.index(after: slash) != text.endIndex else {
                return .failure(.malformed(text))
            }
            guard let numerator = digitsToInt64(lhs), let denominator = digitsToInt64(rhs) else {
                return .failure(.unrepresentable(text))
            }
            guard denominator != 0 else { return .failure(.unrepresentable(text)) }
            value = Value(numerator: numerator, denominator: denominator)
        } else if let dot = text.firstIndex(of: ".") {
            // Exact decimal: integer part and fraction part, scaled by a power of ten.
            let lhs = String(text[text.startIndex..<dot])
            let rhs = String(text[text.index(after: dot)...])
            guard isDigits(lhs), isDigits(rhs), !lhs.isEmpty, !rhs.isEmpty else {
                return .failure(.malformed(text))
            }
            guard let integerPart = digitsToInt64(lhs) else {
                return .failure(.unrepresentable(text))
            }
            var scale: Int64 = 1
            for _ in 0..<rhs.count {
                let (next, overflow) = scale.multipliedReportingOverflow(by: 10)
                guard !overflow else { return .failure(.unrepresentable(text)) }
                scale = next
            }
            guard let fractionPart = digitsToInt64(rhs) else {
                return .failure(.unrepresentable(text))
            }
            let (scaled, overflow) = integerPart.multipliedReportingOverflow(by: scale)
            guard !overflow else { return .failure(.unrepresentable(text)) }
            let (numerator, overflow2) = scaled.addingReportingOverflow(fractionPart)
            guard !overflow2 else { return .failure(.unrepresentable(text)) }
            value = Value(numerator: numerator, denominator: scale)
        } else if isDigits(text) {
            guard let integer = digitsToInt64(text) else {
                return .failure(.unrepresentable(text))
            }
            value = Value(numerator: integer, denominator: 1)
        } else {
            return .failure(.malformed(text))
        }
        return .success(reduced(value))
    }

    private static func isDigits(_ text: String) -> Bool {
        !text.isEmpty && text.unicodeScalars.allSatisfy { $0 >= "0" && $0 <= "9" }
    }

    private static func digitsToInt64(_ text: String) -> Int64? {
        var value: Int64 = 0
        for scalar in text.unicodeScalars {
            let digit = Int64(scalar.value - UnicodeScalar("0").value)
            let (next, overflow) = value.multipliedReportingOverflow(by: 10)
            guard !overflow else { return nil }
            let (sum, overflow2) = next.addingReportingOverflow(digit)
            guard !overflow2 else { return nil }
            value = sum
        }
        return value
    }

    private static func reduced(_ value: Value) -> Value {
        var numerator = value.numerator
        var denominator = value.denominator
        // Signs: keep both non-negative (a leading "-" never reaches here: the grammar
        // has no sign, so "-30" is malformed).
        var a = numerator < 0 ? -numerator : numerator
        var b = denominator < 0 ? -denominator : denominator
        while b != 0 {
            let remainder = a % b
            a = b
            b = remainder
        }
        let gcd = a
        guard gcd > 1 else { return value }
        numerator /= gcd
        denominator /= gcd
        return Value(numerator: numerator, denominator: denominator)
    }
}

/// A non-negative 128-bit unsigned integer used for exact slot-limit comparisons.
struct UInt128: Equatable, Comparable {
    var high: UInt64
    var low: UInt64

    init(high: UInt64 = 0, low: UInt64) {
        self.high = high
        self.low = low
    }

    init(_ value: Int64) {
        self.high = 0
        self.low = UInt64(bitPattern: value)
    }

    /// Exact product of two UInt64 values.
    static func multiply(_ a: UInt64, _ b: UInt64) -> UInt128 {
        let (high, low) = a.multipliedFullWidth(by: b)
        return UInt128(high: high, low: low)
    }

    /// Exact product with a second factor that fits in 63 bits (timescale values do),
    /// saturating instead of wrapping if the true product somehow exceeded 128 bits.
    func scaled(by factor: UInt64) -> UInt128 {
        let lowProduct = UInt128.multiply(low, factor)
        let highProduct = UInt128.multiply(high, factor)
        // highProduct occupies bits 64...191; anything beyond bit 127 saturates.
        guard highProduct.high == 0 else {
            return UInt128(high: UInt64.max, low: UInt64.max)
        }
        let (sum, overflow) = lowProduct.high.addingReportingOverflow(highProduct.low)
        if overflow {
            return UInt128(high: UInt64.max, low: UInt64.max)
        }
        return UInt128(high: sum, low: lowProduct.low)
    }

    static func < (lhs: UInt128, rhs: UInt128) -> Bool {
        if lhs.high != rhs.high { return lhs.high < rhs.high }
        return lhs.low < rhs.low
    }
}
