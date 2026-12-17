// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// MAC-PIPELINE automatic timing: a READ-ONLY observer that derives the stream's declared
// picture rate from its own SPS/VUI timing evidence. It never selects, validates or alters
// pictures — the reviewed receive library keeps its explicit-rate contract and its
// "ignores VUI for selection" stance unchanged. This probe is the integration layer's
// evidence source for the `.automatic` timing policy: it scans Annex-B start codes, extracts
// SPS NAL units and parses just enough of the SPS to reach vui_parameters() timing_info.
//
// Honesty rules (ARCHITECTURE §6):
//   * fixed_frame_rate_flag=1 → the exact declared rate time_scale/(2*num_units_in_tick)
//     for progressive frame coding (`.vuiFixed`).
//   * fixed_frame_rate_flag=0 → a source-declared NOMINAL rate; the actual cadence may be
//     lower (`.vuiNominal`). It is read from the stream, never a silent fixed default.
//   * No usable VUI timing → unresolved; the pipeline fails honestly and asks for an explicit
//     rate rather than fabricating timing. Out-of-range/unrepresentable rates are not clamped.
//   * Contradictory timing (two SPS declare different rates before resolution) → reported,
//     not guessed.
//
// Bounded: a small pending tail for split start codes, a cap on SPS size and distinct SPS ids.
// One probe is driven from one serial context (the pipeline read loop).
import Foundation
import GogglesLinkPlayback

public final class StreamTimingProbe: @unchecked Sendable {
    public enum Resolution: Sendable, Equatable {
        /// No usable VUI timing seen yet.
        case unresolved
        /// The first usable VUI timing evidence (the rate the stream declares).
        case resolved(StreamTimingEvidence)
        /// Two SPS declared different usable timing before resolution: ambiguous, not guessed.
        case contradictory
    }

    public private(set) var resolution: Resolution = .unresolved
    /// Diagnostic counters (never a selection or integrity claim).
    public private(set) var spsObserved = 0
    public private(set) var nalUnitsScanned = 0
    public private(set) var bytesScanned = 0

    private var pending = Data()
    private let maxPendingBytes = 1 << 20
    private let maxSPSBytes = 1 << 16
    private var seenSPSIds = Set<Int>()
    private let maxSPSIds = 32

    public init() {}

    /// Observes one arbitrary chunk of Annex-B bytes. Resolves on the first SPS carrying
    /// usable VUI timing; flags a contradiction if a later SPS (while still probing) differs.
    public func note(_ chunk: Data) {
        bytesScanned += chunk.count
        pending.append(chunk)
        // Extract complete NAL units (a start code followed by another start code). The tail
        // from the last unpaired start code is retained for the next chunk.
        while let (nal, rest) = Self.nextNAL(pending) {
            pending = rest
            nalUnitsScanned += 1
            guard nal.count >= 2 else { continue }
            let type = nal[0] & 0x1F
            guard type == 7, nal.count <= maxSPSBytes else { continue }
            observeSPS(nal)
            if case .contradictory = resolution { return }
        }
        if pending.count > maxPendingBytes {
            // Best-effort observation bound: shed the oldest bytes (the receiver has its own
            // authoritative bounds; this probe never gates selection).
            pending.removeFirst(pending.count - maxPendingBytes)
        }
    }

    private func observeSPS(_ nal: Data) {
        guard let parsed = Self.parseSPSTiming(nal) else { return }
        spsObserved += 1
        if seenSPSIds.count < maxSPSIds { seenSPSIds.insert(parsed.spsID) }
        guard let evidence = parsed.evidence else { return }   // SPS without usable VUI timing
        switch resolution {
        case .unresolved:
            resolution = .resolved(evidence)
        case .resolved(let prior):
            if prior.rate != evidence.rate || prior.fixed != evidence.fixed {
                resolution = .contradictory
            }
        case .contradictory:
            break
        }
    }

    /// Finds the first complete NAL unit in `data` (start code … next start code). Returns the
    /// NAL payload (header byte + RBSP, without start code) and the remainder beginning at the
    /// next start code. Returns nil when no complete NAL is present yet.
    private static func nextNAL(_ data: Data) -> (Data, Data)? {
        let bytes = [UInt8](data)
        let starts = startCodePositions(bytes)
        guard starts.count >= 2 else { return nil }
        let first = starts[0]
        let second = starts[1]
        // The NAL payload runs from after the first start code up to the next start code,
        // excluding any trailing zero bytes that are part of the next start code.
        var end = second.position
        while end > first.payload && bytes[end - 1] == 0 { end -= 1 }
        guard end > first.payload else { return nil }
        let nal = data.subdata(in: first.payload..<end)
        let rest = data.subdata(in: second.position..<data.count)
        return (nal, rest)
    }

    private struct StartCode { let position: Int; let payload: Int }

    private static func startCodePositions(_ bytes: [UInt8]) -> [StartCode] {
        var out: [StartCode] = []
        var i = 0
        let n = bytes.count
        while i + 3 < n {
            if bytes[i] == 0 && bytes[i + 1] == 0 {
                if bytes[i + 2] == 1 {
                    out.append(StartCode(position: i, payload: i + 3)); i += 3; continue
                }
                if i + 4 < n && bytes[i + 2] == 0 && bytes[i + 3] == 1 {
                    out.append(StartCode(position: i, payload: i + 4)); i += 4; continue
                }
            }
            i += 1
        }
        return out
    }

    // MARK: SPS → VUI timing (read-only; mirrors the reviewed SPS prefix, then reads VUI)

    private struct ParsedSPSTiming {
        let spsID: Int
        let evidence: StreamTimingEvidence?
    }

    /// Parses the SPS far enough to reach vui_parameters() timing_info. Returns nil on a
    /// malformed/unsupported SPS (never resolves from garbage). `evidence` is nil when the
    /// SPS is well-formed but carries no usable VUI timing.
    private static func parseSPSTiming(_ nal: Data) -> ParsedSPSTiming? {
        var reader = ProbeBitReader(bytes: removeEmulationPrevention([UInt8](nal)), position: 8)
        guard let profile = reader.readBits(8), let _ = reader.readBits(8),
              let _ = reader.readBits(8), let spsID = reader.readUE(), spsID <= 31 else { return nil }
        let high: Set<Int> = [100, 110, 122, 244, 44, 83, 86, 118, 128, 138, 139, 134, 135]
        let base: Set<Int> = [66, 77, 88]
        if high.contains(Int(profile)) {
            guard let chroma = reader.readUE(), chroma <= 3 else { return nil }
            if chroma == 3 { guard reader.readBit() != nil else { return nil } }
            guard reader.readUE() != nil, reader.readUE() != nil,
                  reader.readBit() != nil, let scaling = reader.readBit() else { return nil }
            if scaling == 1 {
                let count = chroma == 3 ? 12 : 8
                for index in 0..<count {
                    guard let present = reader.readBit() else { return nil }
                    if present == 1 {
                        let size = index < 6 ? 16 : 64
                        var nextScale = 8, lastScale = 8
                        for _ in 0..<size where nextScale != 0 {
                            guard let delta = reader.readSE() else { return nil }
                            nextScale = (lastScale + delta + 256) % 256
                            lastScale = nextScale == 0 ? lastScale : nextScale
                        }
                    }
                }
            }
        } else if !base.contains(Int(profile)) {
            return nil
        }
        guard let log2 = reader.readUE(), (0...12).contains(log2),
              let pocType = reader.readUE(), (0...2).contains(pocType) else { return nil }
        if pocType == 0 {
            guard let log2POC = reader.readUE(), (0...12).contains(log2POC) else { return nil }
        } else if pocType == 1 {
            guard reader.readBit() != nil, reader.readSE() != nil, reader.readSE() != nil,
                  let cycles = reader.readBits(8) else { return nil }
            for _ in 0..<Int(cycles) where reader.readSE() == nil { return nil }
        }
        guard reader.readUE() != nil,                    // max_num_ref_frames
              reader.readBit() != nil,                   // gaps_in_frame_num_value_allowed
              reader.readUE() != nil,                    // pic_width_in_mbs_minus1
              reader.readUE() != nil,                    // pic_height_in_map_units_minus1
              let frameMbsOnly = reader.readBit() else { return nil }
        if frameMbsOnly == 0 { guard reader.readBit() != nil else { return nil } }  // mb_adaptive
        guard reader.readBit() != nil else { return nil }   // direct_8x8_inference_flag
        guard let crop = reader.readBit() else { return nil }
        if crop == 1 {
            guard reader.readUE() != nil, reader.readUE() != nil,
                  reader.readUE() != nil, reader.readUE() != nil else { return nil }
        }
        guard let vuiPresent = reader.readBit() else { return nil }
        guard vuiPresent == 1 else { return ParsedSPSTiming(spsID: spsID, evidence: nil) }
        guard let timing = parseVUITiming(&reader) else {
            return ParsedSPSTiming(spsID: spsID, evidence: nil)
        }
        return ParsedSPSTiming(spsID: spsID, evidence: timing)
    }

    /// Reads vui_parameters() up to timing_info_present_flag and, when present, the timing
    /// fields. Returns nil when VUI is malformed or carries no usable timing (no clamping).
    private static func parseVUITiming(_ reader: inout ProbeBitReader) -> StreamTimingEvidence? {
        guard let aspect = reader.readBit() else { return nil }
        if aspect == 1 {
            guard let idc = reader.readBits(8) else { return nil }
            if idc == 255 { guard reader.readBits(16) != nil, reader.readBits(16) != nil else { return nil } }
        }
        guard let overscan = reader.readBit() else { return nil }
        if overscan == 1 { guard reader.readBit() != nil else { return nil } }
        guard let signal = reader.readBit() else { return nil }
        if signal == 1 {
            guard reader.readBits(3) != nil, reader.readBit() != nil,
                  let colour = reader.readBit() else { return nil }
            if colour == 1 {
                guard reader.readBits(8) != nil, reader.readBits(8) != nil,
                      reader.readBits(8) != nil else { return nil }
            }
        }
        guard let chromaLoc = reader.readBit() else { return nil }
        if chromaLoc == 1 { guard reader.readUE() != nil, reader.readUE() != nil else { return nil } }
        guard let timingPresent = reader.readBit() else { return nil }
        guard timingPresent == 1 else { return nil }
        guard let numUnits = reader.readBits(32), let timeScale = reader.readBits(32),
              let fixed = reader.readBit() else { return nil }
        guard numUnits > 0, timeScale > 0 else { return nil }
        // Progressive frame coding: picture rate = time_scale / (2 * num_units_in_tick).
        // Exact rational parse (reduces, range-checks 1–240, rejects unrepresentable).
        let denominator = 2 * Int64(numUnits)
        guard let rate = try? VideoRate.parse("\(timeScale)/\(denominator)").get() else { return nil }
        return StreamTimingEvidence(rate: rate, fixed: fixed == 1,
                                    timeScale: Int64(timeScale), numUnitsInTick: Int64(numUnits))
    }

    private static func removeEmulationPrevention(_ bytes: [UInt8]) -> [UInt8] {
        var out: [UInt8] = []
        out.reserveCapacity(bytes.count)
        var i = 0
        while i < bytes.count {
            if i + 2 < bytes.count, bytes[i] == 0, bytes[i + 1] == 0, bytes[i + 2] == 3 {
                out.append(0); out.append(0); i += 3
            } else {
                out.append(bytes[i]); i += 1
            }
        }
        return out
    }
}

/// A self-contained bit reader for the probe (the reviewed library's BitReader is internal to
/// its module). Same semantics: nil on a short read, never a wrong value.
private struct ProbeBitReader {
    let bytes: [UInt8]
    var position: Int

    mutating func readBit() -> Int? {
        let index = position / 8
        guard index < bytes.count else { return nil }
        let value = (bytes[index] >> UInt8(7 - position % 8)) & 1
        position += 1
        return Int(value)
    }

    mutating func readBits(_ count: Int) -> UInt64? {
        guard count <= 63 else { return nil }
        var value: UInt64 = 0
        for _ in 0..<count {
            guard let bit = readBit() else { return nil }
            value = (value << 1) | UInt64(bit)
        }
        return value
    }

    mutating func readUE() -> Int? {
        var zeros = 0
        while let value = readBit(), value == 0 {
            zeros += 1
            if zeros > 31 { return nil }
        }
        guard zeros <= 31 else { return nil }
        var suffix = 0
        for _ in 0..<zeros {
            guard let value = readBit() else { return nil }
            suffix = suffix * 2 + value
        }
        return ((1 << zeros) - 1) + suffix
    }

    mutating func readSE() -> Int? {
        guard let code = readUE() else { return nil }
        if code == 0 { return 0 }
        let magnitude = (code + 1) / 2
        return code % 2 == 1 ? magnitude : -magnitude
    }
}
