// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Parser checks for MAC264-A: the R7 A1–A9, E14, E15 and R5-F1 controls reused as
// real XCTest cases, plus the bounds MAC264-A adds over R7 (open-AU bytes and slice
// count, parameter-store budget). Hand-built byte streams only; no encoder.
import Foundation
import XCTest
@testable import GogglesLinkPlayback

final class ParserTests: XCTestCase {
    private typealias Streams = TestStreams

    // R7 A1: a plain stream without access unit delimiters must split pictures on
    // the slice headers alone, carrying parameter sets into the first picture.
    func testA1NormalStreamSplitsWithoutAUDs() {
        let sps = Streams.sps()
        let pps = Streams.pps()
        let sei = Streams.sei
        let idr = Streams.idrSlice()
        let slice = Streams.pSlice(frameNum: 1)
        let parser = AnnexBParser()
        let units = parser.feed(sps + pps + sei + idr + slice + slice + slice) + parser.flush()
        XCTAssertEqual(units.count, 4, "\(parser.stats.picturesEmitted) pictures")
        XCTAssertTrue(units[0].isIDR)
        XCTAssertFalse(units[1].isIDR)
        XCTAssertEqual(units[0].nalUnits.map { $0.type }, [7, 8, 6, 5])
        XCTAssertTrue(parser.parameterSets.isComplete)
        XCTAssertEqual(parser.parameterSets.spsByID[0], Data(sps.dropFirst(4)))
        XCTAssertEqual(parser.parameterSets.ppsByID[0], Data(pps.dropFirst(4)))
    }

    // R7 A2: several slices belong to one picture (the goggles' encoder sends those).
    func testA2LaterSliceStaysInItsPicture() {
        let parser = AnnexBParser()
        let units = parser.feed(
            Streams.sps() + Streams.pps() + Streams.idrSlice()
                + Streams.pSlice(frameNum: 1, firstMB: 64)
                + Streams.pSlice(frameNum: 1)) + parser.flush()
        XCTAssertEqual(units.count, 2)
        XCTAssertEqual(units[0].nalUnits.count, 4)
        XCTAssertTrue(units[0].isIDR)
    }

    // R7 A3: access unit delimiters end pictures and are not part of them.
    func testA3AUDEndsPictures() {
        let parser = AnnexBParser()
        let units = parser.feed(
            Streams.aud + Streams.idrSlice() + Streams.aud
                + Streams.pSlice(frameNum: 1) + Streams.aud
                + Streams.pSlice(frameNum: 2)) + parser.flush()
        XCTAssertEqual(units.count, 3)
        XCTAssertFalse(units.contains { $0.nalUnits.contains { $0.isAccessUnitDelimiter } })
    }

    // R7 A4: a mid-GOP join yields pictures; the parser returns them for the
    // pipeline to judge (eligibility rejects them later — see ReceiveIntegrationTests).
    func testA4MidGOPJoinYieldsPictures() {
        let parser = AnnexBParser()
        var units = parser.feed(Streams.pSlice(frameNum: 1) + Streams.pSlice(frameNum: 2))
        units += parser.feed(Streams.sps() + Streams.pps() + Streams.idrSlice()
            + Streams.pSlice(frameNum: 1)) + parser.flush()
        XCTAssertEqual(units.count, 4)
        XCTAssertFalse(units[0].isIDR)
        XCTAssertTrue(units[2].isIDR)
        XCTAssertTrue(parser.parameterSets.isComplete)
    }

    // R7 A5: leading garbage and zero padding are skipped, counted, and do not
    // change the pictures themselves.
    func testA5GarbageAndPaddingAreCountedNotEmitted() {
        let stream = Streams.sps() + Streams.pps() + Streams.idrSlice()
            + Streams.pSlice(frameNum: 1) + Streams.pSlice(frameNum: 2)
        let clean = AnnexBParser()
        let cleanUnits = clean.feed(stream) + clean.flush()
        let dirty = AnnexBParser()
        let noise = Data([0xDE, 0xAD, 0xBE, 0xEF, 0x01, 0x02])
        let zeros = Data(repeating: 0, count: 4096)
        let dirtyUnits = dirty.feed(noise + zeros + stream) + dirty.flush()
        XCTAssertEqual(dirty.stats.garbageBytes, 6)
        XCTAssertGreaterThanOrEqual(dirty.stats.zeroPaddingBytes, 4096)
        XCTAssertEqual(dirty.stats.picturesEmitted, 3)
        XCTAssertEqual(dirtyUnits, cleanUnits)
    }

    // R7 A6: a missing piece loses pictures but never breaks the parser.
    func testA6MissingPieceLosesPicturesButParses() {
        var stream = Streams.sps() + Streams.pps() + Streams.idrSlice()
            + (0..<4).map { Streams.pSlice(frameNum: $0 + 1) }.reduce(Data(), +)
        let cut = stream.count / 2
        stream.removeSubrange((cut - 8)..<(cut + 8))
        let parser = AnnexBParser()
        let units = parser.feed(stream) + parser.flush()
        XCTAssertGreaterThanOrEqual(units.count, 1)
        XCTAssertLessThan(units.count, 5)
        XCTAssertEqual(parser.stats.picturesEmitted, units.count)
    }

    // R7 A7: a tail cut inside a NAL unit is withheld, never a half picture.
    func testA7TruncatedTailIsWithheld() {
        let parser = AnnexBParser()
        let units = parser.feed(Streams.sps() + Streams.pps() + Streams.idrSlice()
            + Streams.pSlice(frameNum: 1) + Data([0, 0, 0, 1, 0x41]))
        let tail = parser.flush()
        XCTAssertEqual(units.count, 1)
        XCTAssertEqual(tail.count, 1)
        XCTAssertEqual(parser.stats.truncatedTailBytes, 1)
    }

    // R7 A8: a garbage flood cannot grow the parser's pending buffer without bound.
    func testA8GarbageFloodStaysBounded() {
        let cap = 4096
        let parser = AnnexBParser(maxPendingBytes: cap)
        var flood = Data(repeating: 0x55, count: 1 << 20)
        flood[0..<3] = Data([0, 0, 0])
        flood[3] = 1
        flood[4] = 0x41
        flood[5] = 0x88
        _ = parser.feed(flood)
        XCTAssertGreaterThan(parser.stats.overflowDroppedBytes, 0)
        XCTAssertLessThanOrEqual(parser.stats.pendingHighWaterBytes,
                                 cap + (1 << 20) + 8)
        // MAC264-A: the high-water mark after shedding never exceeds the cap itself.
        XCTAssertLessThanOrEqual(parser.stats.pendingHighWaterBytes, cap)
        _ = parser.flush()
    }

    // R7 A9: chunking must not matter — byte-at-a-time feeding gives the same units.
    func testA9ChunkingDoesNotMatter() {
        let stream = Streams.sps() + Streams.pps() + Streams.sei + Streams.idrSlice()
            + Streams.pSlice(frameNum: 1, firstMB: 64) + Streams.pSlice(frameNum: 1)
            + Streams.aud + Streams.pSlice(frameNum: 2)
        let whole = AnnexBParser()
        let wholeUnits = whole.feed(stream) + whole.flush()
        let pieced = AnnexBParser()
        var piecedUnits: [AccessUnit] = []
        for byte in stream {
            piecedUnits += pieced.feed(Data([byte]))
        }
        piecedUnits += pieced.flush()
        XCTAssertEqual(wholeUnits, piecedUnits)
        XCTAssertEqual(wholeUnits.count, 3,
                       "the IDR picture, the first_mb-0 restart, and the tail slice")
    }

    // R7 E14: metadata without a picture cannot accumulate without bound.
    func testE14LeadInRetentionStaysBounded() {
        let bounded = AnnexBParser(maxPendingBytes: 8 << 20, maxLeadInBytes: 4096)
        for _ in 0..<5000 {
            _ = bounded.feed(TestStreams.nal(6, refIDC: 0, [UInt8](repeating: 0x88, count: 64)))
        }
        _ = bounded.feed(TestStreams.nal(7, refIDC: 3, [0x67, 0x42])) + bounded.flush()
        XCTAssertGreaterThan(bounded.stats.leadInOverflowDroppedUnits, 0)
        XCTAssertGreaterThan(bounded.stats.leadInShedBytes, 0)
        // R2-F2: the cap is hard — no slack for a single oversized unit.
        XCTAssertLessThanOrEqual(bounded.stats.leadInHighWaterBytes, 4096)
        XCTAssertLessThanOrEqual(bounded.retainedBytes, 4096)
    }

    // R7 E15: the truncation contract — a >=2-byte tail is emitted as-is, a
    // one-byte tail is withheld and counted.
    func testE15TruncationContract() {
        let cutDeep = AnnexBParser()
        let deepUnits = cutDeep.feed(TestStreams.nal(1, refIDC: 2, [0x88, 0x11])) + cutDeep.flush()
        let oneByte = AnnexBParser()
        let oneByteUnits = oneByte.feed(Data([0, 0, 0, 1, 0x21])) + oneByte.flush()
        XCTAssertEqual(deepUnits.count, 1)
        XCTAssertTrue(oneByteUnits.isEmpty)
        XCTAssertEqual(oneByte.stats.truncatedTailBytes, 1)
    }

    // MARK: R5-F1 unsigned Exp-Golomb

    private func ueBytes(_ value: Int) -> [UInt8] {
        var bits: [Int] = []
        var x = value + 1
        while x > 0 {
            bits.insert(x & 1, at: 0)
            x >>= 1
        }
        var out: [UInt8] = []
        var current = 0
        var count = 0
        func push(_ bit: Int) {
            current = (current << 1) | bit
            count += 1
            if count == 8 {
                out.append(UInt8(current & 0xFF))
                current = 0
                count = 0
            }
        }
        for _ in 0..<(bits.count - 1) { push(0) }
        for bit in bits { push(bit) }
        if count > 0 { out.append(UInt8((current << (8 - count)) & 0xFF)) }
        return out
    }

    /// The predecessor's accumulation, verbatim, so the regression proves it detects
    /// the defect it was written for (39 of 40 codeNums 0..39 mismatched).
    private func legacyExpGolomb(_ bytes: [UInt8], bitOffset: Int) -> Int? {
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
        var result = (1 << zeros) - 1
        for _ in 0..<zeros {
            guard let value = bit() else { return nil }
            result = result * 2 + value
        }
        return result
    }

    func testR5F1UEVDecodesTheTableExactly() {
        var mismatches = 0
        for value in 0..<40 where ParameterSets.expGolomb(ueBytes(value), bitOffset: 0) != value {
            mismatches += 1
        }
        XCTAssertEqual(mismatches, 0, "\(mismatches)/40 mismatches")
    }

    func testR5F1RegressionDetectsPredecessorDefect() {
        var legacyMismatches = 0
        for value in 0..<40 where legacyExpGolomb(ueBytes(value), bitOffset: 0) != value {
            legacyMismatches += 1
        }
        XCTAssertEqual(legacyMismatches, 39, "\(legacyMismatches)/40 legacy mismatches")
    }

    func testR5F1LargerValuesDecodeExactly() {
        let larger = [40, 100, 1000, 65535, 1_048_575, 16_777_215, 4_294_967_294]
        var mismatches = 0
        for value in larger where ParameterSets.expGolomb(ueBytes(value), bitOffset: 0) != value {
            mismatches += 1
        }
        XCTAssertEqual(mismatches, 0, "\(mismatches)/\(larger.count) mismatches")
    }

    func testR5F1MalformedAndTruncatedInputsAreRefused() {
        let malformed = [UInt8](repeating: 0, count: 8)
        let truncated1 = Array(ueBytes(255).prefix(1))
        let truncated2 = Array(ueBytes(255).prefix(2))
        XCTAssertNil(ParameterSets.expGolomb(malformed, bitOffset: 0))
        XCTAssertNil(ParameterSets.expGolomb(truncated1, bitOffset: 0))
        XCTAssertNil(ParameterSets.expGolomb(truncated2, bitOffset: 0))
        XCTAssertEqual(ParameterSets.expGolomb(ueBytes(255), bitOffset: 0), 255)
    }

    func testR5F1ParameterSetIDsAtLeastOneAreStored() {
        var sets = ParameterSets()
        sets.update(with: TestStreams.unit(TestStreams.sps(spsID: 1)))
        sets.update(with: TestStreams.unit(TestStreams.pps(ppsID: 1, spsID: 1)))
        XCTAssertNotNil(sets.spsByID[1])
        XCTAssertNotNil(sets.ppsByID[1])
        XCTAssertNil(sets.spsByID[0])
        XCTAssertNil(sets.ppsByID[0])
        XCTAssertNotNil(sets.latestSPS)
        XCTAssertNotNil(sets.latestPPS)
    }

    // MARK: MAC264-A bounds over R7

    // The open access unit is bounded in bytes: exceeding it abandons the group,
    // counts the bytes, and never opens a unit above the cap.
    func testOpenAUByteBoundAbandonsGroup() {
        let cap = 64
        let parser = AnnexBParser(maxOpenAUBytes: cap)
        var stream = Streams.sps() + Streams.pps() + Streams.idrSlice()
        for sliceIndex in 1..<30 {
            stream += Streams.pSlice(frameNum: 1, firstMB: sliceIndex)
        }
        _ = parser.feed(stream) + parser.flush()
        XCTAssertGreaterThan(parser.stats.abandonedGroups, 0)
        XCTAssertGreaterThan(parser.stats.abandonedAUDiscardedBytes, 0)
        XCTAssertLessThanOrEqual(parser.stats.openAUHighWaterBytes, cap)
    }

    // The open access unit is bounded in slice count.
    func testOpenAUSliceCountBoundAbandonsGroup() {
        let parser = AnnexBParser(maxOpenAUSlices: 3)
        var stream = Streams.sps() + Streams.pps() + Streams.idrSlice()
        for sliceIndex in 1..<6 {
            stream += Streams.pSlice(frameNum: 1, firstMB: sliceIndex)
        }
        _ = parser.feed(stream) + parser.flush()
        XCTAssertGreaterThan(parser.stats.abandonedGroups, 0)
        XCTAssertLessThanOrEqual(parser.stats.openAUSliceHighWater, 3)
        // Only the group that fit its bounds can have produced a picture.
        XCTAssertLessThan(parser.stats.picturesEmitted, 2)
    }

    // The parameter-set store is bounded by its byte budget and the spec id ranges.
    func testParameterStoreBudgetAndIDRangeAreBounded() {
        let budget = 60
        let parser = AnnexBParser(maxParameterSetBytes: budget)
        // Distinct SPS/PPS ids until the 60-byte budget must refuse an insert.
        for id in 0..<8 {
            _ = parser.feed(TestStreams.sps(spsID: id))
            _ = parser.feed(TestStreams.pps(ppsID: id, spsID: id))
        }
        XCTAssertGreaterThan(parser.stats.parameterSetStoreRefusals, 0)
        XCTAssertLessThanOrEqual(parser.parameterSets.storedBytes, budget)
        // An SPS id above the spec range (31) is refused, not stored.
        let outOfRange = AnnexBParser()
        _ = outOfRange.feed(TestStreams.sps(spsID: 32))
        _ = outOfRange.flush()
        XCTAssertGreaterThan(outOfRange.stats.parameterSetStoreRefusals, 0)
        XCTAssertNil(outOfRange.parameterSets.spsByID[32])
    }

    // Unknown NAL categories are counted as units, never as bytes or pictures.
    func testUnknownUnitCategoriesAreCountedAsUnits() {
        let parser = AnnexBParser()
        let filler = Streams.nal(12, refIDC: 0, [0xAA, 0xBB])
        _ = parser.feed(Streams.sps() + Streams.pps() + filler + Streams.idrSlice())
        let units = parser.flush()
        XCTAssertEqual(parser.stats.unknownUnitCount, 1)
        XCTAssertEqual(units.count, 1)
        XCTAssertEqual(parser.stats.garbageBytes, 0)
    }

    // A stream of pure metadata never opens a picture and stays bounded.
    func testMetadataOnlyStreamEmitsNothingAndStaysBounded() {
        let parser = AnnexBParser(maxLeadInBytes: 1024)
        for _ in 0..<2000 {
            _ = parser.feed(Streams.sei)
        }
        let units = parser.flush()
        XCTAssertTrue(units.isEmpty)
        // R2-F2: the lead-in cap holds with no slack.
        XCTAssertLessThanOrEqual(parser.stats.leadInHighWaterBytes, 1024)
        XCTAssertLessThanOrEqual(parser.retainedBytes, 1024)
    }
}
