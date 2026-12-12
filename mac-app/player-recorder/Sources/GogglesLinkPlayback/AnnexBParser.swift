// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The receive direction of the H.264 byte stream (issue #264). AnnexB.swift in
// GogglesLinkCore turns Apple's encoder output into the Annex-B byte stream the goggles
// read (the send direction). This file goes the other way: it reads the Annex-B stream the
// goggles send — from a file, from a pipe, starting anywhere in the stream, with holes and
// garbage in it — and cuts it into the access units a decoder and a recorder want.
import Foundation

/// One NAL unit taken out of an Annex-B byte stream: start code removed, header byte kept.
public struct NALUnit: Equatable, Sendable {
    /// H.264 table 7-1: 1–5 are picture slices, 6 SEI, 7 SPS, 8 PPS, 9 AUD.
    public let type: UInt8
    /// The whole NAL unit including its one header byte.
    public let bytes: Data

    public init?(bytes: Data) {
        guard let header = bytes.first, bytes.count >= 2 else { return nil }
        self.type = header & 0x1F
        self.bytes = bytes
    }

    public var isPictureSlice: Bool { (1...5).contains(type) }
    public var isSPS: Bool { type == 7 }
    public var isPPS: Bool { type == 8 }
    public var isAccessUnitDelimiter: Bool { type == 9 }
}

/// One picture with the units that lead into it: the parameter sets and SEI that came in
/// front of the picture slices in the byte stream.
public struct AccessUnit: Equatable, Sendable {
    public let nalUnits: [NALUnit]

    public init(nalUnits: [NALUnit]) { self.nalUnits = nalUnits }

    public var hasPicture: Bool { nalUnits.contains { $0.isPictureSlice } }
    /// An instantaneous decoding refresh picture: a safe place to start decoding or recording.
    public var isIDR: Bool { nalUnits.contains { $0.type == 5 } }
    public var spsUnits: [NALUnit] { nalUnits.filter { $0.isSPS } }
    public var ppsUnits: [NALUnit] { nalUnits.filter { $0.isPPS } }
    /// Total bytes of the units (start codes excluded, as they came out of the parser).
    public var byteCount: Int { nalUnits.reduce(0) { $0 + $1.bytes.count } }
}

/// The parameter sets seen in the stream so far, by their H.264 ids.
public struct ParameterSets: Equatable, Sendable {
    public private(set) var spsByID: [Int: Data] = [:]
    public private(set) var ppsByID: [Int: Data] = [:]
    /// The last SPS and PPS seen, in stream order.
    public private(set) var latestSPS: Data?
    public private(set) var latestPPS: Data?

    public init() {}

    /// Enough to configure a decoder or a recorder: at least one of each.
    public var isComplete: Bool { latestSPS != nil && latestPPS != nil }

    public mutating func update(with unit: NALUnit) {
        if unit.isSPS, let id = Self.parameterSetID(of: unit.bytes, after: 4) {
            spsByID[id] = unit.bytes; latestSPS = unit.bytes
        } else if unit.isPPS, let id = Self.parameterSetID(of: unit.bytes, after: 1) {
            ppsByID[id] = unit.bytes; latestPPS = unit.bytes
        }
    }

    /// The id (a ue(v) code) of a parameter set: SPS ids sit behind the header byte and
    /// three fixed bytes (profile, constraints, level); PPS ids sit behind the header byte.
    private static func parameterSetID(of bytes: Data, after prefix: Int) -> Int? {
        guard bytes.count > prefix else { return nil }
        return Self.expGolomb([UInt8](bytes), bitOffset: prefix * 8)
    }

    /// Reads one ue(v) value starting at `bitOffset`. Returns nil when it does not fit.
    ///
    /// r5 (F-1): the value is `(2^zeros - 1) + readBits(zeros)` — the leading-zero run
    /// gives the code number's *length class*, and the next `zeros` bits (after the
    /// terminating 1 bit) are read as one unsigned integer and added to the class base.
    /// The predecessor started at `(2^zeros - 1)` and then shifted *that base* `zeros`
    /// times (`result = result*2 + bit`), which misread every value >= 1 (ue(1) -> 2,
    /// ue(2) -> 3, ue(3) -> 12, …). Malformed input (more than 31 leading zeros) and
    /// truncated input (the bits run out mid-code) both return nil.
    public static func expGolomb(_ bytes: [UInt8], bitOffset: Int) -> Int? {
        var position = bitOffset
        func bit() -> Int? {
            let index = position / 8
            guard index < bytes.count else { return nil }
            let value = (bytes[index] >> UInt8(7 - position % 8)) & 1
            position += 1
            return Int(value)
        }
        var zeros = 0
        while let value = bit(), value == 0 {
            zeros += 1
            if zeros > 31 { return nil }
        }
        guard zeros <= 31 else { return nil }
        var suffix = 0
        for _ in 0..<zeros {
            guard let value = bit() else { return nil }
            suffix = suffix * 2 + value
        }
        return ((1 << zeros) - 1) + suffix
    }
}

/// How much the parser has seen and what it had to skip. Every counter is observable so
/// tests can pin the recovery behaviour instead of just "it did not crash".
public struct AnnexBParserStats: Equatable, Sendable {
    public init() {}
    public var bytesFed = 0
    public var accessUnitsEmitted = 0
    public var picturesEmitted = 0
    public var idrPicturesEmitted = 0
    /// Bytes that were not part of any NAL unit and not zero padding.
    public var garbageBytes = 0
    /// Legal Annex-B zero padding between units.
    public var zeroPaddingBytes = 0
    /// Bytes still held at the end of the stream that never completed a NAL unit.
    public var truncatedTailBytes = 0
    /// Bytes dropped because the pending buffer exceeded its bound.
    public var overflowDroppedBytes = 0
    /// r4 (R4-PARSER): lead-in units (SPS/PPS/SEI) dropped because the lead-in exceeded
    /// its own bound while no picture arrived.
    public var leadInOverflowDroppedUnits = 0
    /// NAL units the H.264 table does not name as part of a picture or its lead-in.
    public var unknownUnitCount = 0
    public var pictureSlicesSeen = 0
    /// Highest pending-buffer size seen, so the bound can be proven.
    public var pendingHighWaterBytes = 0
}

/// An incremental Annex-B parser. Feed it arbitrary chunks of bytes — a file, a pipe, a
/// socket — in any split; it returns the access units that became complete. It starts
/// anywhere in the stream (a joined-in-the-middle GOP is fine), survives holes (bytes the
/// transport lost), garbage between units and a truncated tail.
///
/// Retention, stated exactly (r4, R4-PARSER): the *unparsed* bytes held between calls
/// stay under `maxPendingBytes` (overflow dropped and counted). The *parsed* retention is
/// separate: the lead-in units waiting for the next picture are capped at
/// `maxLeadInBytes` (oldest dropped and counted) with one exception — the newest unit is
/// always kept, so a single unit larger than `maxLeadInBytes` is retained, uncounted
/// (it is itself limited by `maxPendingBytes`) — and the open picture holds one
/// picture's slices — that last part is bounded only by the stream's slice count, which
/// for the expected goggles stream (1080p, AUD-delimited or first-slice-detected, ≤17
/// slices per picture) is small. A stream with an unbounded number of slices in one
/// picture would grow the open picture: a residual assumption about the expected stream,
/// not a bound the parser enforces.
public final class AnnexBParser: @unchecked Sendable {
    public let maxPendingBytes: Int
    /// r4 (R4-PARSER): the lead-in (SPS/PPS/SEI waiting for the next picture) is kept
    /// bounded too, so a stream of metadata with no picture cannot accumulate without end.
    public let maxLeadInBytes: Int
    public private(set) var stats = AnnexBParserStats()
    public private(set) var parameterSets = ParameterSets()

    /// Units that lead into the next picture (SPS, PPS, SEI), held until the picture comes.
    private var leadIn: [NALUnit] = []
    private var leadInBytes = 0
    /// The picture being assembled, once its first slice has arrived.
    private var pictureUnits: [NALUnit] = []
    private var pictureOpen = false
    /// Unparsed bytes: garbage, padding, and at most the one NAL unit still incomplete.
    private var pending: [UInt8] = []
    private var openUnitPayloadStart: Int?

    public init(maxPendingBytes: Int = 8 << 20, maxLeadInBytes: Int = 1 << 20) {
        self.maxPendingBytes = maxPendingBytes
        self.maxLeadInBytes = maxLeadInBytes
    }

    // MARK: feeding

    /// Feeds a chunk and returns the access units that became complete.
    public func feed(_ chunk: Data) -> [AccessUnit] {
        stats.bytesFed += chunk.count
        pending.append(contentsOf: chunk)
        shedExcess()
        return drain(final: false)
    }

    /// Ends the stream: the last picture is emitted and the trailing bytes are accounted
    /// for. Note the exact truncation contract (r4, R4-PARSER): a final run of at least
    /// two bytes *is* emitted as the last unit even when the transport cut it mid-payload
    /// — Annex-B has no lengths, so complete and truncated tails are indistinguishable —
    /// while a shorter tail is withheld and counted in `truncatedTailBytes`.
    public func flush() -> [AccessUnit] {
        var units = drain(final: true)
        if pictureOpen, pictureUnits.contains(where: { $0.isPictureSlice }) {
            units.append(AccessUnit(nalUnits: pictureUnits))
            noteEmitted(pictureUnits)
        }
        pictureUnits = []; pictureOpen = false
        leadIn = []; leadInBytes = 0
        return units
    }

    /// r4 (R4-PARSER): keeps the lead-in within its bound by dropping the oldest units
    /// first (they are the least likely to describe the picture still to come). The
    /// parameter sets themselves are remembered by `ParameterSets` regardless.
    private func shedLeadIn() {
        while leadInBytes > maxLeadInBytes, leadIn.count > 1 {
            let dropped = leadIn.removeFirst()
            leadInBytes -= dropped.bytes.count
            stats.leadInOverflowDroppedUnits += 1
        }
    }

    private func shedExcess() {
        guard pending.count > maxPendingBytes else { return }
        // Recovery for a stream that lost its start codes: keep the newest bytes, count
        // the rest, and make the parser resynchronise on the next start code it finds.
        let excess = pending.count - maxPendingBytes + maxPendingBytes / 2
        pending.removeFirst(excess)
        stats.overflowDroppedBytes += excess
        if let start = openUnitPayloadStart {
            openUnitPayloadStart = start >= excess ? start - excess : nil
        }
    }

    /// Emits every NAL unit that is complete in `pending`. With `final`, the trailing
    /// bytes are judged too: a unit that ends with the stream is emitted, a partial tail is
    /// not. `pending` is compacted to what must be kept for the next chunk.
    private func drain(final: Bool) -> [AccessUnit] {
        var searchFrom = openUnitPayloadStart ?? 0
        var emitted: [AccessUnit] = []
        while true {
            guard let code = findStartCode(from: searchFrom) else { break }
            // A start code may be written with more than the three prefix bytes
            // (00 00 00 01); the extra zeros belong to the code, not to the unit in
            // front of it, and they are counted as the zero padding they are.
            let boundary = codeBoundary(start: openUnitPayloadStart ?? 0, codeIndex: code.index)
            stats.zeroPaddingBytes += code.index - boundary
            if let start = openUnitPayloadStart {
                let extent = pending[start..<boundary]
                if let unit = NALUnit(bytes: Data(extent)) {
                    emitted.append(contentsOf: process(unit))
                } else if !extent.isEmpty {
                    classifyStray(Array(extent))
                }
            } else if boundary > 0 {
                classifyStray(Array(pending[0..<boundary]))
            }
            openUnitPayloadStart = code.payloadIndex
            searchFrom = code.payloadIndex
        }
        if final {
            if let start = openUnitPayloadStart, start < pending.count {
                // r4 (R4-PARSER), the exact contract: the stream ends inside this unit and
                // Annex-B carries no lengths, so a cut mid-payload cannot be detected. A
                // tail of at least two bytes (a header byte plus something) is emitted as
                // the last unit *as it stands* — possibly truncated, callers that cannot
                // accept that must withhold it themselves. A shorter tail cannot be a
                // unit and is withheld and counted, as is a tail of only zeros.
                let tail = Array(pending[start...])
                if let unit = NALUnit(bytes: Data(tail)) {
                    emitted.append(contentsOf: process(unit))
                } else if tail.allSatisfy({ $0 == 0 }) {
                    stats.zeroPaddingBytes += tail.count
                } else {
                    stats.truncatedTailBytes += tail.count
                }
            } else if !pending.isEmpty {
                // Nothing here ever became a unit: a start code the stream never finished.
                classifyStray(Array(pending))
            }
            pending.removeAll(keepingCapacity: true)
            openUnitPayloadStart = nil
        } else if openUnitPayloadStart == nil {
            // No start code yet: the bytes are garbage or padding, except a zero tail of
            // at most two bytes, which the next chunk may turn into a start code.
            var keep = 0
            if pending.last == 0 { keep = 1 }
            if pending.count >= 2, pending[pending.count - 2] == 0, keep == 1 { keep = 2 }
            let stray = Array(pending.dropLast(keep))
            classifyStray(stray)
            pending.removeFirst(stray.count)
        }
        if let start = openUnitPayloadStart {
            pending.removeFirst(start)
            openUnitPayloadStart = 0
        }
        stats.pendingHighWaterBytes = max(stats.pendingHighWaterBytes, pending.count)
        return emitted
    }

    /// The next 00 00 01 in `pending`. A NAL unit never contains that byte pattern
    /// unescaped (that is what emulation prevention is for), so a hit is always a boundary.
    private func findStartCode(from index: Int) -> (index: Int, payloadIndex: Int)? {
        guard index + 3 <= pending.count else { return nil }
        var i = index
        let end = pending.count - 3
        while i <= end {
            if pending[i] == 0, pending[i + 1] == 0, pending[i + 2] == 1 {
                return (i, i + 3)
            }
            i += 1
        }
        return nil
    }

    /// Where the byte run in front of a start code ends: a start code written with extra
    /// leading zeros (00 00 00 01) owns them, and a NAL unit never ends in a zero run of
    /// its own in the byte stream (emulation prevention breaks it up) except for the
    /// spec's cabac_zero_words, which every demuxer also drops here.
    private func codeBoundary(start: Int, codeIndex: Int) -> Int {
        var boundary = codeIndex
        while boundary > start, pending[boundary - 1] == 0 {
            boundary -= 1
        }
        return boundary
    }

    private func classifyStray(_ bytes: [UInt8]) {
        // A run of stray bytes can be a mix: legal zero padding and garbage. Counted per
        // byte so the statistics tell the truth about a dirty stream.
        let zeros = bytes.filter { $0 == 0 }.count
        stats.zeroPaddingBytes += zeros
        stats.garbageBytes += bytes.count - zeros
    }

    // MARK: access-unit assembly

    /// Places one NAL unit into the access-unit structure and returns the pictures this
    /// unit closed (at most one).
    private func process(_ unit: NALUnit) -> [AccessUnit] {
        switch unit.type {
        case 9, 10, 11:
            // An access unit delimiter (or an end marker): the encoder says the picture is
            // over. The delimiter itself is framing, not decodable content.
            return closeAndEmit()
        case 6, 7, 8:
            parameterSets.update(with: unit)
            var emitted = closeAndEmit()   // parameter sets announce the next picture
            leadIn.append(unit)
            leadInBytes += unit.bytes.count
            shedLeadIn()                    // r4 (R4-PARSER): the lead-in stays bounded
            return emitted
        case 1...5:
            stats.pictureSlicesSeen += 1
            let startsPicture = Self.startsWithFirstMacroblock(unit) ?? !pictureOpen
            if startsPicture {
                var emitted = closeAndEmit()
                pictureUnits = leadIn + [unit]
                leadIn = []; leadInBytes = 0
                pictureOpen = true
                return emitted
            } else if pictureOpen {
                // A further slice of the picture that is already open.
                pictureUnits.append(unit)
                return []
            } else {
                // Slices without a leading slice (joined mid-picture or a lost first
                // slice): still one picture, the decoder judges its content.
                pictureUnits = leadIn + [unit]
                leadIn = []; leadInBytes = 0
                pictureOpen = true
                return []
            }
        default:
            stats.unknownUnitCount += 1
            return closeAndEmit()
        }
    }

    /// A closed access unit counts only when it has picture slices; SPS/PPS/SEI without a
    /// picture are stream metadata, not a picture the pipeline could show or record.
    private func closeAndEmit() -> [AccessUnit] {
        guard pictureOpen else { return [] }
        let closed = AccessUnit(nalUnits: pictureUnits)
        pictureUnits = []
        pictureOpen = false
        guard closed.hasPicture else { return [] }
        noteEmitted(closed.nalUnits)
        return [closed]
    }

    /// `first_mb_in_slice` is the first code of every slice header: 0 marks the first
    /// slice of a picture, anything else is a later slice of the picture already open.
    /// Emulation prevention bytes are removed first so the bit reading stays aligned.
    static func startsWithFirstMacroblock(_ unit: NALUnit) -> Bool? {
        guard unit.isPictureSlice, unit.bytes.count >= 2 else { return nil }
        var bytes = removeEmulationPrevention([UInt8](unit.bytes.prefix(24)))
        guard bytes.count >= 2 else { return nil }
        return ParameterSets.expGolomb(bytes, bitOffset: 8) == 0
    }

    static func removeEmulationPrevention(_ bytes: [UInt8]) -> [UInt8] {
        var out: [UInt8] = []
        out.reserveCapacity(bytes.count)
        var i = 0
        while i < bytes.count {
            if i + 2 < bytes.count, bytes[i] == 0, bytes[i + 1] == 0, bytes[i + 2] == 3 {
                out.append(0); out.append(0)
                i += 3
            } else {
                out.append(bytes[i])
                i += 1
            }
        }
        return out
    }

    private func noteEmitted(_ units: [NALUnit]) {
        stats.accessUnitsEmitted += 1
        stats.picturesEmitted += 1
        if units.contains(where: { $0.type == 5 }) { stats.idrPicturesEmitted += 1 }
    }
}
