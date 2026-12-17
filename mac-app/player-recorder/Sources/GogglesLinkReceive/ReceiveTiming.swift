// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// MAC-PIPELINE timing architecture. The receive library and the recorder require an
// explicit rational rate (their reviewed contract, unchanged): the integration layer is
// the caller that chooses it. This type records WHERE the rate came from and keeps arrival
// timing strictly separate from presentation timing. USB arrival intervals are diagnostic
// only — they are never treated as authoritative source timestamps, and no silent
// frame-rate default is introduced. See ARCHITECTURE.md (timing) for the evidence,
// limitations and the live observations still required before final acceptance.
import Foundation
import GogglesLinkPlayback

/// The caller's timing CHOICE for one run, resolved by the pipeline to an explicit rational
/// rate before the receiver/recorder are created (their reviewed contract is unchanged: they
/// always receive an explicit rate). `.automatic` derives the rate from the stream's own
/// SPS/VUI timing evidence; it never silently assumes a fixed rate. `.nominal` and
/// `.override` are the explicit choices preserved from the interim design.
public enum ReceiveTimingPolicy: Sendable, Equatable {
    /// Resolve the rate from the stream's SPS/VUI timing (see StreamTimingProbe). The run
    /// waits in a timing-resolution phase until the evidence arrives; if it never does, the
    /// run fails honestly and asks for an explicit rate. No silent fixed-rate default.
    case automatic
    /// The documented nominal goggles-liveview rate (30), visibly labelled.
    case nominal
    /// An explicit manual rational rate (the standalone --fps path).
    case explicit(VideoRate)

    /// The standalone override constructor, preserved so existing callers keep compiling.
    public static func override(_ rate: VideoRate) -> ReceiveTimingPolicy { .explicit(rate) }
}

public struct ReceiveTiming: Sendable {
    /// Where the stream clock's rate came from. The library always receives an explicit
    /// rate; this labels the caller's choice so the UI and the log can show it honestly.
    public enum RateSource: String, Sendable, Equatable {
        /// The documented nominal goggles-liveview rate, chosen visibly by the user (not a
        /// silent default). Correctness of the nominal value needs live confirmation.
        case nominal
        /// An explicit manual override stated by the user (the standalone --fps path).
        case explicitOverride
        /// Derived from the stream's SPS/VUI with fixed_frame_rate_flag=1: the exact declared
        /// picture rate time_scale / (2 * num_units_in_tick) for progressive frame coding.
        case vuiFixed
        /// Derived from the stream's SPS/VUI with fixed_frame_rate_flag=0: a source-declared
        /// NOMINAL rate (the actual picture cadence may be lower). Labelled nominal, never
        /// claimed exact, never a silent fixed default — it is read from the stream itself.
        case vuiNominal
    }

    /// The documented nominal rate of the DJI Goggles 3 liveview share: "about 30 frames
    /// per second" (mac-app ReceiveTab, docs/goggles-to-device). It is a nominal starting
    /// choice, labelled as such, never a hidden default; the user may override it.
    public static let nominalLiveViewRate = try! VideoRate.parse("30").get()

    public let rate: VideoRate
    public let source: RateSource

    public init(rate: VideoRate, source: RateSource) {
        self.rate = rate
        self.source = source
    }

    /// The nominal choice, visibly labelled. The app pre-selects this and shows it as
    /// "nominal"; starting a session is the user's explicit confirmation of the rate.
    public static var nominal: ReceiveTiming {
        ReceiveTiming(rate: nominalLiveViewRate, source: .nominal)
    }

    /// An explicit manual override (the standalone recorder's --fps contract).
    public static func override(_ rate: VideoRate) -> ReceiveTiming {
        ReceiveTiming(rate: rate, source: .explicitOverride)
    }

    /// A rate derived from the stream's own SPS/VUI timing. `fixed` selects the honest label:
    /// fixed_frame_rate_flag=1 → exact (`.vuiFixed`); =0 → source-declared nominal (`.vuiNominal`).
    public static func vui(_ rate: VideoRate, fixed: Bool) -> ReceiveTiming {
        ReceiveTiming(rate: rate, source: fixed ? .vuiFixed : .vuiNominal)
    }
}

/// The outcome of probing a stream for its timing evidence (read-only; never a selection).
public struct StreamTimingEvidence: Sendable, Equatable {
    /// The exact rational rate the VUI declares: time_scale / (2 * num_units_in_tick),
    /// reduced and range-checked by VideoRate.parse. Nil when no usable VUI timing was seen.
    public let rate: VideoRate
    /// The SPS fixed_frame_rate_flag: true → the declared rate is exact; false → nominal.
    public let fixed: Bool
    /// The raw VUI fields, for diagnostics (time_scale, num_units_in_tick).
    public let timeScale: Int64
    public let numUnitsInTick: Int64

    public init(rate: VideoRate, fixed: Bool, timeScale: Int64, numUnitsInTick: Int64) {
        self.rate = rate
        self.fixed = fixed
        self.timeScale = timeScale
        self.numUnitsInTick = numUnitsInTick
    }

    public var timing: ReceiveTiming { .vui(rate, fixed: fixed) }
}

/// Arrival-time diagnostics, measured from the transport's delivery cadence. These are
/// host arrival observations, NOT presentation timestamps and NOT a source clock: they
/// help a user judge the nominal rate and spot stalls, but they never drive the stream
/// clock or the recording timestamps. Bounded: only running aggregates are kept.
public struct ArrivalDiagnostics: Sendable, Equatable {
    public var unitsObserved: Int = 0
    public var bytesObserved: Int = 0
    /// Sum of inter-arrival intervals (seconds) over consecutive units, for a mean rate.
    public var intervalSum: Double = 0
    public var intervalCount: Int = 0
    public var maxInterval: Double = 0
    /// The most recent inter-arrival interval (seconds).
    public var lastInterval: Double = 0
    private var lastArrival: Double?

    public init() {}

    /// Records one unit's host arrival (monotonic seconds). Diagnostic only.
    public mutating func note(unitBytes: Int, arrival: Double) {
        unitsObserved += 1
        bytesObserved += unitBytes
        if let last = lastArrival {
            let interval = max(0, arrival - last)
            intervalSum += interval
            intervalCount += 1
            maxInterval = max(maxInterval, interval)
            lastInterval = interval
        }
        lastArrival = arrival
    }

    /// Mean observed arrival rate (units per second), or nil while too few units arrived.
    /// This is an arrival estimate, not a presentation rate.
    public var meanArrivalRate: Double? {
        guard intervalCount >= 2, intervalSum > 0 else { return nil }
        return Double(intervalCount) / intervalSum
    }
}

/// Delivered-picture cadence diagnostics: the rate at which the receiver actually delivers
/// supported pictures, measured over host wall time. This is distinct from unit ARRIVAL
/// (ArrivalDiagnostics) and from the declared stream rate: it lets the next physical test
/// compare the source-declared nominal rate against the actual picture cadence (e.g. Burst B
/// delivered ~25 fps against a nominal 30). It is a diagnostic only — it never drives the
/// stream clock or the recording timestamps. Bounded: running aggregates only.
public struct PictureCadence: Sendable, Equatable {
    public var picturesDelivered: Int = 0
    /// Sum of inter-delivery intervals (seconds) over consecutive delivered pictures.
    public var intervalSum: Double = 0
    public var intervalCount: Int = 0
    public var maxInterval: Double = 0
    public var lastInterval: Double = 0
    /// Host uptime (seconds) of the first and most recent delivered picture.
    public var firstDelivery: Double?
    public var lastDelivery: Double?

    public init() {}

    /// Records `count` pictures delivered at one host uptime (monotonic seconds).
    public mutating func note(pictures count: Int, at uptime: Double) {
        guard count > 0 else { return }
        picturesDelivered += count
        if let last = lastDelivery {
            let interval = max(0, uptime - last)
            intervalSum += interval
            intervalCount += 1
            maxInterval = max(maxInterval, interval)
            lastInterval = interval
        } else {
            firstDelivery = uptime
        }
        lastDelivery = uptime
    }

    /// Mean delivered-picture rate over the observed delivery span (pictures per wall second),
    /// or nil while too few deliveries. A cadence observation, not a presentation clock.
    public var meanPictureRate: Double? {
        guard let first = firstDelivery, let last = lastDelivery, last > first,
              picturesDelivered > 1 else { return nil }
        return Double(picturesDelivered - 1) / (last - first)
    }
}