// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The receive direction of the H.264 byte stream (issue #264). AnnexB.swift in
// GogglesLinkCore turns Apple's encoder output into the Annex-B byte stream the goggles
// read (the send direction). This file goes the other way: it reads the Annex-B stream the
// goggles send — from a file, from a pipe, starting anywhere in the stream, with holes and
// garbage in it — and cuts it into the access units a decoder and a recorder want.
//
// Adapted from the R7 candidate (PR #327, reference only): the parsing core is preserved,
// including the corrected unsigned Exp-Golomb read and the exact retention contracts.
// MAC264-A adds the bounds R7 only documented as residual assumptions — the open access
// unit's bytes and slice count, and the parameter-set store — so every retention class is
// bounded and observable. No experiment switches or display plumbing live here.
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
    /// `nal_ref_idc` (H.264 table 7-1): 0 marks a non-reference picture, 1–3 a reference.
    public var referenceIDC: UInt8 { (bytes[0] >> 5) & 0x03 }
}

/// One picture with the units that lead into it: the parameter sets and SEI that came in
/// front of the picture slices in the byte stream.
public struct AccessUnit: Equatable, Sendable {
    public let nalUnits: [NALUnit]
    /// R2-F3: a loss the parser knows about (dropped pending bytes or an
    /// abandoned access-unit group) happened after the previously emitted
    /// access unit and before this one, in stream order. The receive session
    /// withholds dependent output until the next eligible IDR; it is never a
    /// count of missing pictures and never a clock.
    public let followsKnownLoss: Bool

    public init(nalUnits: [NALUnit], followsKnownLoss: Bool = false) {
        self.nalUnits = nalUnits
        self.followsKnownLoss = followsKnownLoss
    }

    public var hasPicture: Bool { nalUnits.contains { $0.isPictureSlice } }
    /// An instantaneous decoding refresh picture: a safe place to start decoding or recording.
    public var isIDR: Bool { nalUnits.contains { $0.type == 5 } }
    public var spsUnits: [NALUnit] { nalUnits.filter { $0.isSPS } }
    public var ppsUnits: [NALUnit] { nalUnits.filter { $0.isPPS } }
    /// Total bytes of the units (start codes excluded, as they came out of the parser).
    public var byteCount: Int { nalUnits.reduce(0) { $0 + $1.bytes.count } }
}

/// The parameter sets seen in the stream so far, by their H.264 ids.
///
/// MAC264-A bounds the store (a byte budget across both maps) and detects a changed set:
/// the same id arriving with different bytes marks `changeObserved`, which the receive
/// session uses to refuse a silent format switch. Repeated identical sets are free.
/// Ids outside the spec ranges (SPS 0–31, PPS 0–255) are refused and counted, which also
/// keeps the maps at a spec-bounded number of entries.
public struct ParameterSets: Equatable, Sendable {
    /// The mutable store, kept in one nested value so a single exclusive access covers
    /// every counter it updates together with the maps.
    private struct Storage: Equatable, Sendable {
        var spsByID: [Int: Data] = [:]
        var ppsByID: [Int: Data] = [:]
        var latestSPS: Data?
        var latestPPS: Data?
        var changeObserved = false
        var changesObserved = 0
        var storeRefusals = 0
        var storedBytes = 0
        let maxStoredBytes: Int

        mutating func insert(id: Int, bytes: Data, isSPS: Bool, idLimit: Int) {
            guard id >= 0, id <= idLimit else { storeRefusals += 1; return }
            var map = isSPS ? spsByID : ppsByID
            if let existing = map[id] {
                guard existing != bytes else { return }   // repeated identical set: free
                // Storage refusal must not make a known replacement look unchanged.
                changeObserved = true
                changesObserved += 1
                let delta = bytes.count - existing.count
                guard storedBytes + delta <= maxStoredBytes else { storeRefusals += 1; return }
                map[id] = bytes
                storedBytes += delta
            } else {
                guard storedBytes + bytes.count <= maxStoredBytes else { storeRefusals += 1; return }
                map[id] = bytes
                storedBytes += bytes.count
            }
            if isSPS {
                spsByID = map
                latestSPS = bytes
            } else {
                ppsByID = map
                latestPPS = bytes
            }
        }
    }

    private var storage: Storage

    /// True once any stored id arrived with different bytes than before.
    public var changeObserved: Bool { storage.changeObserved }
    /// Observations of bytes differing from the stored value, including refused replacements.
    public var changesObserved: Int { storage.changesObserved }
    /// Inserts refused by the spec id range or the byte budget. A refused replacement
    /// of a stored id is also a change observation.
    public var storeRefusals: Int { storage.storeRefusals }
    /// Bytes currently held across both maps; never exceeds `maxStoredBytes`.
    public var storedBytes: Int { storage.storedBytes }
    /// Byte budget across both maps (MAC264-A bound; R7 had no store bound).
    public var maxStoredBytes: Int { storage.maxStoredBytes }
    public var spsByID: [Int: Data] { storage.spsByID }
    public var ppsByID: [Int: Data] { storage.ppsByID }
    /// The last SPS and PPS seen, in stream order.
    public var latestSPS: Data? { storage.latestSPS }
    public var latestPPS: Data? { storage.latestPPS }

    public init(maxStoredBytes: Int = 1 << 16) {
        self.storage = Storage(maxStoredBytes: max(0, maxStoredBytes))
    }

    /// Enough to configure a decoder or a recorder: at least one of each.
    public var isComplete: Bool { storage.latestSPS != nil && storage.latestPPS != nil }

    public mutating func update(with unit: NALUnit) {
        if unit.isSPS, let id = Self.parameterSetID(of: unit.bytes, after: 4) {
            storage.insert(id: id, bytes: unit.bytes, isSPS: true, idLimit: 31)
        } else if unit.isPPS, let id = Self.parameterSetID(of: unit.bytes, after: 1) {
            storage.insert(id: id, bytes: unit.bytes, isSPS: false, idLimit: 255)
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
        var reader = BitReader(bytes: bytes, position: bitOffset)
        return reader.readUE()
    }
}

/// How much the parser has seen and what it had to skip. Every counter is observable so
/// tests can pin the behaviour instead of just "it did not crash".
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
    /// Bytes shed with those lead-in units (MAC264-A: byte-class accounting).
    public var leadInShedBytes = 0
    /// Lead-in payload bytes still unused when the stream reaches EOF.
    public var unusedLeadInBytesAtEOF = 0
    /// Highest lead-in size seen, so the bound can be proven.
    public var leadInHighWaterBytes = 0
    /// NAL units the H.264 table does not name as part of a picture or its lead-in
    /// (MAC264-A: the ignored-unit category, counted as units, never as bytes).
    public var unknownUnitCount = 0
    public var pictureSlicesSeen = 0
    /// Highest pending-buffer size seen, so the bound can be proven.
    public var pendingHighWaterBytes = 0
    /// Open access units abandoned because they exceeded the open-AU byte or slice bound
    /// (MAC264-A). A group event, not a picture count.
    public var abandonedGroups = 0
    /// Bytes discarded with those abandoned groups (byte class, distinct from pictures).
    public var abandonedAUDiscardedBytes = 0
    /// Highest open access-unit size and slice count seen, so the bounds can be proven.
    public var openAUHighWaterBytes = 0
    public var openAUSliceHighWater = 0
    /// Parameter-set inserts refused by id range or byte budget (mirrors the store).
    public var parameterSetStoreRefusals = 0
    /// Bytes the parameter-set store currently holds (mirrors the store; never
    /// exceeds its budget).
    public var parameterSetStoredBytes = 0
    /// Parameter-set changes observed (mirrors the store; sticky for the stream).
    public var parameterSetChangesObserved = 0
}

/// An incremental Annex-B parser. Feed it arbitrary chunks of bytes — a file, a pipe, a
/// socket — in any split; it returns the access units that became complete. It starts
/// anywhere in the stream (a joined-in-the-middle GOP is fine), survives holes (bytes the
/// transport lost), garbage between units and a truncated tail.
///
/// Retention, stated exactly: the *unparsed* bytes held between calls stay under
/// `maxPendingBytes` (overflow dropped and counted). The *parsed* retention is separate:
/// the lead-in units waiting for the next picture are capped at `maxLeadInBytes` as a
/// hard limit (oldest dropped and counted, including a single unit larger than the cap,
/// which is dropped rather than retained), the open picture holds at most
/// `maxOpenAUBytes` of units and at most `maxOpenAUSlices` slices (exceeding either
/// abandons the whole group, counted, bytes discarded), and the parameter-set store is
/// capped by `ParameterSets.maxStoredBytes` plus the spec id ranges. Every class is
/// observable in `stats`; byte events and picture/group events are separate counters.
///
/// Loss contract (R2-F3): dropped pending bytes and abandoned groups are losses the
/// parser *knows* about. Each one is attached to the next access unit emitted, in
/// stream order, as `AccessUnit.followsKnownLoss`, so the receive session can withhold
/// dependent output across it. The flag is an event, never a count of missing pictures.
///
/// Like `ReceiveSession`, the parser has no internal synchronization: `@unchecked
/// Sendable` allows the reference to cross isolation domains but every call, and every
/// read of `stats`, must be serialized by the caller.
public final class AnnexBParser: @unchecked Sendable {
    public let maxPendingBytes: Int
    /// r4 (R4-PARSER): the lead-in (SPS/PPS/SEI waiting for the next picture) is kept
    /// bounded too, so a stream of metadata with no picture cannot accumulate without end.
    /// R2-F2 makes the bound hard: even a single unit larger than this cap is dropped
    /// and counted, so retained lead-in memory never exceeds it.
    public let maxLeadInBytes: Int
    /// MAC264-A: the open access unit is bounded in bytes and slices (R7 documented
    /// this as a residual assumption about the expected stream but did not enforce it).
    public let maxOpenAUBytes: Int
    public let maxOpenAUSlices: Int
    public private(set) var stats = AnnexBParserStats()
    public private(set) var parameterSets: ParameterSets

    /// Units that lead into the next picture (SPS, PPS, SEI), held until the picture comes.
    private var leadIn: [NALUnit] = []
    private var leadInBytes = 0
    /// The picture being assembled, once its first slice has arrived.
    private var pictureUnits: [NALUnit] = []
    private var pictureUnitBytes = 0
    private var pictureSliceCount = 0
    private var pictureOpen = false
    /// Unparsed bytes: garbage, padding, and at most the one NAL unit still incomplete.
    private var pending: [UInt8] = []
    private var openUnitPayloadStart: Int?
    /// Absolute position (bytes fed) of the start code of the unit `openUnitPayloadStart`
    /// begins: recorded when the code is found, so it survives compaction of `pending`.
    private var openUnitCodeStart = 0
    /// A known loss that has not yet been attached to a subsequent access unit.
    private(set) var knownLossPending = false
    /// Absolute offset, in bytes fed since the parser was created, of `pending[0]`.
    private var pendingBase = 0
    /// Absolute offset of the start code of the NAL unit being placed (or, at a flush, the end
    /// of the stream): the position that confirms whatever access unit it closes.
    private var currentNALStart = 0
    /// Absolute offset where the lead-in (parameter sets waiting for a picture) began.
    private var leadInStart = 0
    /// Absolute offset where the open access unit began (its first lead-in unit or slice).
    private var openGroupStart = 0
    /// Where the most recently emitted access unit began and the position that confirmed its
    /// end (the start code of the next unit, or the end of the stream at a flush). Offsets
    /// count every byte fed since the parser was created, so they do not depend on chunking.
    public private(set) var lastEmittedSpan: (start: Int, confirmedAt: Int)?
    /// True while a picture is open: its end is not yet confirmed by a following unit.
    /// True when any access unit is unconfirmed: a picture whose end has not been seen, parsed
    /// prefix units waiting for their picture, or a unit still being received.
    public var hasOpenPicture: Bool { pictureOpen || !leadIn.isEmpty || openUnitPayloadStart != nil }

    public init(maxPendingBytes: Int = 8 << 20, maxLeadInBytes: Int = 1 << 20,
                maxOpenAUBytes: Int = 4 << 20, maxOpenAUSlices: Int = 64,
                maxParameterSetBytes: Int = 1 << 16) {
        self.maxPendingBytes = max(1, maxPendingBytes)
        self.maxLeadInBytes = max(1, maxLeadInBytes)
        self.maxOpenAUBytes = max(1, maxOpenAUBytes)
        self.maxOpenAUSlices = max(1, maxOpenAUSlices)
        self.parameterSets = ParameterSets(maxStoredBytes: maxParameterSetBytes)
    }

    /// Bytes the parser still holds: unparsed pending bytes, the lead-in, and the open
    /// access unit. What an abort discards without ever reaching a picture.
    public var retainedBytes: Int { pending.count + leadInBytes + pictureUnitBytes }

    // MARK: feeding

    /// Feeds a chunk and returns the access units that became complete.
    public func feed(_ chunk: Data) -> [AccessUnit] {
        var units: [AccessUnit] = []
        feed(chunk) { unit, _ in units.append(unit) }
        return units
    }

    // The session observes the bounded parameter store at each picture boundary.
    // The callback is synchronous and must not reenter the parser.
    typealias AccessUnitHandler = (AccessUnit, ParameterSets) -> Void

    func feed(_ chunk: Data, onAccessUnit: AccessUnitHandler) {
        stats.bytesFed += chunk.count
        // The chunk is taken in slices no larger than the room left under the cap, with a
        // drain after each. Overflow is therefore judged against bytes the parser has
        // actually failed to resolve, exactly as if the input had arrived one byte at a
        // time, and never against an oversized chunk that merely contains complete units.
        // At least one pass runs, so an empty chunk still settles the pending state.
        var offset = chunk.startIndex
        repeat {
            let room = max(1, maxPendingBytes - pending.count)
            let end = chunk.index(offset, offsetBy: min(room, chunk.endIndex - offset))
            pending.append(contentsOf: chunk[offset..<end])
            offset = end
            shedExcess()
            drain(final: false, onAccessUnit: onAccessUnit)
        } while offset < chunk.endIndex
    }

    /// Ends the stream: the last picture is emitted and the trailing bytes are accounted
    /// for. Note the exact truncation contract (r4, R4-PARSER): a final run of at least
    /// two bytes *is* emitted as the last unit even when the transport cut it mid-payload
    /// — Annex-B has no lengths, so complete and truncated tails are indistinguishable —
    /// while a shorter tail is withheld and counted in `truncatedTailBytes`.
    public func flush() -> [AccessUnit] {
        var units: [AccessUnit] = []
        flush { unit, _ in units.append(unit) }
        return units
    }

    func flush(onAccessUnit: AccessUnitHandler) {
        drain(final: true, onAccessUnit: onAccessUnit)
        // At the natural end the stream's end is what closes the last access unit.
        currentNALStart = stats.bytesFed
        closeAndEmit(onAccessUnit)
        stats.unusedLeadInBytesAtEOF += leadInBytes
        leadIn = []
        leadInBytes = 0
    }

    /// Ends a LIVE transport: drains the trailing bytes exactly like `flush`
    /// — the final unterminated NAL of at least two bytes is emitted as it stands (the established
    /// contract), so every picture whose end a REAL following start code confirmed is emitted
    /// as usual — but the access unit still open afterwards is NOT closed: its end would be
    /// proven by nothing but the end of the stream, and a live stop or a duration expiry is
    /// not the file EOF the flush contract was defined for. Returns true when a picture was
    /// withheld; its bytes stay in `retainedBytes` for the caller to discard and count.
    func flushWithholdingFinalPicture(onAccessUnit: AccessUnitHandler) -> Bool {
        drain(final: true, onAccessUnit: onAccessUnit)
        let withheld = pictureOpen
        stats.unusedLeadInBytesAtEOF += leadInBytes
        leadIn = []
        leadInBytes = 0
        return withheld
    }

    /// Releases pending input after a terminal selection without parsing it.
    func discardRetainedInput() -> Int {
        let bytes = retainedBytes
        pendingBase += pending.count
        pending.removeAll()
        openUnitPayloadStart = nil
        resetOpenGroup()
        leadIn = []
        leadInBytes = 0
        return bytes
    }

    /// r4 (R4-PARSER): keeps the lead-in within its bound by dropping the oldest units
    /// first (they are the least likely to describe the picture still to come). The
    /// parameter sets themselves are remembered by `ParameterSets` regardless.
    private func shedLeadIn() {
        // R2-F2: the cap is hard. Oldest units go first, and a single unit that
        // is itself larger than the cap is dropped and counted too — the
        // parameter sets it carried are still remembered by `ParameterSets`.
        while leadInBytes > maxLeadInBytes, !leadIn.isEmpty {
            let dropped = leadIn.removeFirst()
            leadInBytes -= dropped.bytes.count
            stats.leadInOverflowDroppedUnits += 1
            stats.leadInShedBytes += dropped.bytes.count
        }
    }

    private func shedExcess() {
        guard pending.count > maxPendingBytes else { return }
        // Recovery for a stream that lost its start codes: keep the newest bytes, count
        // the rest, and make the parser resynchronise on the next start code it finds.
        let excess = pending.count - maxPendingBytes + maxPendingBytes / 2
        pending.removeFirst(excess)
        pendingBase += excess
        stats.overflowDroppedBytes += excess
        // The removed bytes can include a continuation of the open picture. Its
        // already parsed slices cannot establish sync, even when they are IDR slices.
        if pictureOpen {
            abandonOpenGroup()
        }
        knownLossPending = true
        openUnitPayloadStart = nil
    }

    /// Emits every NAL unit that is complete in `pending`. With `final`, the trailing
    /// bytes are judged too: a unit that ends with the stream is emitted, a partial tail is
    /// not. `pending` is compacted to what must be kept for the next chunk.
    private func drain(final: Bool, onAccessUnit: AccessUnitHandler) {
        var searchFrom = openUnitPayloadStart ?? 0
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
                    currentNALStart = openUnitCodeStart
                    process(unit, onAccessUnit: onAccessUnit)
                } else if !extent.isEmpty {
                    classifyStray(Array(extent))
                }
            } else if boundary > 0 {
                classifyStray(Array(pending[0..<boundary]))
            }
            openUnitPayloadStart = code.payloadIndex
            openUnitCodeStart = pendingBase + code.index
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
                    currentNALStart = openUnitCodeStart
                    process(unit, onAccessUnit: onAccessUnit)
                } else if tail.allSatisfy({ $0 == 0 }) {
                    stats.zeroPaddingBytes += tail.count
                } else {
                    stats.truncatedTailBytes += tail.count
                }
            } else if !pending.isEmpty {
                // Nothing here ever became a unit: a start code the stream never finished.
                classifyStray(Array(pending))
            }
            pendingBase += pending.count
            pending.removeAll()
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
            pendingBase += stray.count
        }
        if let start = openUnitPayloadStart {
            pending.removeFirst(start)
            pendingBase += start
            openUnitPayloadStart = 0
        }
        stats.pendingHighWaterBytes = max(stats.pendingHighWaterBytes, pending.count)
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

    /// Places one NAL unit into the access-unit structure and emits at most one picture.
    private func process(_ unit: NALUnit, onAccessUnit: AccessUnitHandler) {
        switch unit.type {
        case 9, 10, 11:
            // An access unit delimiter (or an end marker): the encoder says the picture is
            // over. The delimiter itself is framing, not decodable content.
            closeAndEmit(onAccessUnit)
        case 6, 7, 8:
            // The metadata belongs to the next picture. Finish the preceding AU
            // against its own parameter store before applying the update.
            closeAndEmit(onAccessUnit)
            parameterSets.update(with: unit)
            syncParameterSetStats()
            if leadIn.isEmpty { leadInStart = currentNALStart }
            leadIn.append(unit)
            leadInBytes += unit.bytes.count
            shedLeadIn()                    // r4 (R4-PARSER): the lead-in stays bounded
            stats.leadInHighWaterBytes = max(stats.leadInHighWaterBytes, leadInBytes)
        case 1...5:
            stats.pictureSlicesSeen += 1
            let startsPicture = Self.startsWithFirstMacroblock(unit) ?? !pictureOpen
            if startsPicture {
                closeAndEmit(onAccessUnit)
                openGroupStart = leadIn.isEmpty ? currentNALStart : leadInStart
                openGroup(with: leadIn + [unit], sliceCount: 1)
            } else if pictureOpen {
                // A further slice of the picture that is already open — unless the open
                // group has hit its byte or slice bound, in which case the whole group is
                // abandoned (counted) and this slice starts a fresh one.
                if pictureSliceCount + 1 > maxOpenAUSlices
                    || pictureUnitBytes + unit.bytes.count > maxOpenAUBytes {
                    abandonOpenGroup()
                    openGroupStart = currentNALStart
                    openGroup(with: [unit], sliceCount: 1)
                } else {
                    pictureUnits.append(unit)
                    pictureUnitBytes += unit.bytes.count
                    pictureSliceCount += 1
                    noteOpenHighWater()
                }
            } else {
                // Slices without a leading slice (joined mid-picture or a lost first
                // slice): still one picture, the decoder judges its content.
                openGroupStart = leadIn.isEmpty ? currentNALStart : leadInStart
                openGroup(with: leadIn + [unit], sliceCount: 1)
            }
        default:
            stats.unknownUnitCount += 1
            closeAndEmit(onAccessUnit)
        }
    }

    /// Opens a new access unit from `units` (the lead-in plus the triggering slice) if it
    /// fits the open-AU bounds; otherwise the would-be group is abandoned and counted.
    private func openGroup(with units: [NALUnit], sliceCount: Int) {
        let bytes = units.reduce(0) { $0 + $1.bytes.count }
        if bytes > maxOpenAUBytes || sliceCount > maxOpenAUSlices {
            stats.abandonedGroups += 1
            stats.abandonedAUDiscardedBytes += bytes
            // R2-F3: a group the parser abandons is a picture it knows it lost.
            knownLossPending = true
        } else {
            pictureUnits = units
            pictureUnitBytes = bytes
            pictureSliceCount = sliceCount
            pictureOpen = true
            noteOpenHighWater()
        }
        leadIn = []
        leadInBytes = 0
    }

    /// Abandons the open group after pending loss or an AU bound violation. Its previously
    /// parsed bytes are counted separately from any pending bytes already dropped.
    private func abandonOpenGroup() {
        stats.abandonedGroups += 1
        stats.abandonedAUDiscardedBytes += pictureUnitBytes
        // R2-F3: this picture is lost and the parser knows it.
        knownLossPending = true
        resetOpenGroup()
    }

    private func resetOpenGroup() {
        pictureUnits = []
        pictureUnitBytes = 0
        pictureSliceCount = 0
        pictureOpen = false
    }

    private func noteOpenHighWater() {
        stats.openAUHighWaterBytes = max(stats.openAUHighWaterBytes, pictureUnitBytes)
        stats.openAUSliceHighWater = max(stats.openAUSliceHighWater, pictureSliceCount)
    }

    private func syncParameterSetStats() {
        stats.parameterSetStoreRefusals = parameterSets.storeRefusals
        stats.parameterSetStoredBytes = parameterSets.storedBytes
        stats.parameterSetChangesObserved = parameterSets.changesObserved
    }

    /// A closed access unit counts only when it has picture slices; SPS/PPS/SEI without a
    /// picture are stream metadata, not a picture the pipeline could show or record.
    private func closeAndEmit(_ onAccessUnit: AccessUnitHandler) {
        guard pictureOpen else { return }
        let closed = AccessUnit(nalUnits: pictureUnits,
                                followsKnownLoss: knownLossPending)
        resetOpenGroup()
        guard closed.hasPicture else { return }
        knownLossPending = false
        lastEmittedSpan = (openGroupStart, currentNALStart)
        noteEmitted(closed.nalUnits)
        onAccessUnit(closed, parameterSets)
    }

    /// `first_mb_in_slice` is the first code of every slice header: 0 marks the first
    /// slice of a picture, anything else is a later slice of the picture already open.
    /// Emulation prevention bytes are removed first so the bit reading stays aligned.
    static func startsWithFirstMacroblock(_ unit: NALUnit) -> Bool? {
        guard unit.isPictureSlice, unit.bytes.count >= 2 else { return nil }
        let bytes = removeEmulationPrevention([UInt8](unit.bytes.prefix(24)))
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

/// Reads bits and unsigned Exp-Golomb codes from a byte array. `ParameterSets.expGolomb`
/// delegates here so the r5 (F-1) corrected read has exactly one implementation, which the
/// R5-F1 regression pins against the predecessor's accumulation.
struct BitReader {
    let bytes: [UInt8]
    var position: Int

    /// One bit, or nil when the position runs past the end.
    mutating func readBit() -> Int? {
        let index = position / 8
        guard index < bytes.count else { return nil }
        let value = (bytes[index] >> UInt8(7 - position % 8)) & 1
        position += 1
        return Int(value)
    }

    /// `count` bits as an unsigned integer (count <= 63), or nil when they do not fit.
    mutating func readBits(_ count: Int) -> UInt64? {
        guard count <= 63 else { return nil }
        var value: UInt64 = 0
        for _ in 0..<count {
            guard let bit = readBit() else { return nil }
            value = (value << 1) | UInt64(bit)
        }
        return value
    }

    /// One ue(v) code: (2^zeros - 1) plus the next `zeros` bits after the stop bit.
    /// More than 31 leading zeros or a truncated code returns nil, never a wrong value.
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

    /// One se(v) code: the signed mapping of the ue(v) code number
    /// (0 -> 0, 1 -> 1, 2 -> -1, 3 -> 2, 4 -> -2, …).
    mutating func readSE() -> Int? {
        guard let code = readUE() else { return nil }
        if code == 0 { return 0 }
        let magnitude = (code + 1) / 2
        return code % 2 == 1 ? magnitude : -magnitude
    }
}
