// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// MAC-PIPELINE: unit tests of the read-only automatic-timing probe. Crafted SPS NAL units
// (bit-written, with controlled VUI timing) pin the resolution semantics: fixed vs nominal,
// absent VUI, out-of-range/unrepresentable rates (never clamped), contradictory timing,
// split start codes across chunks, and malformed SPS (never resolved from garbage).
import Foundation
import XCTest
import GogglesLinkPlayback
@testable import GogglesLinkReceive

/// A minimal bit writer for crafting SPS NAL units in tests (ue/v, u(n), se/v).
struct TestBitWriter {
    private var bits: [UInt8] = []
    mutating func u(_ value: UInt64, _ count: Int) {
        var i = count - 1
        while i >= 0 {
            bits.append(UInt8((value >> UInt64(i)) & 1))
            i -= 1
        }
    }
    mutating func ue(_ value: Int) {
        let v = UInt64(value + 1)
        let width = 64 - v.leadingZeroBitCount   // significant bits of (value+1)
        let zeros = width - 1
        var z = 0
        while z < zeros { bits.append(0); z += 1 }
        u(v, width)
    }
    mutating func se(_ value: Int) {
        let code = value <= 0 ? -2 * value : 2 * value - 1
        ue(code)
    }
    var bytes: [UInt8] {
        var out: [UInt8] = []
        var current: UInt8 = 0
        var count = 0
        for bit in bits {
            current = (current << 1) | bit
            count += 1
            if count == 8 { out.append(current); current = 0; count = 0 }
        }
        if count > 0 { out.append(current << UInt8(8 - count)) }
        return out
    }
}

enum TestSPS {
    /// Builds an SPS NAL (start code + header + RBSP) with optional VUI timing. Baseline (66)
    /// by default (no High-profile scaling block); `profile` may select a High family.
    static func make(profile: UInt64 = 66, spsID: Int = 0,
                     widthMBs: Int = 10, heightMBs: Int = 6,
                     vui: Bool = true, timing: Bool = true,
                     numUnitsInTick: UInt64 = 1, timeScale: UInt64 = 60,
                     fixed: Bool = false) -> Data {
        var w = TestBitWriter()
        w.u(profile, 8); w.u(0, 8); w.u(30, 8)   // profile, constraints, level
        w.ue(spsID)
        let high: Set<UInt64> = [100, 110, 122, 244, 44, 83, 86, 118, 128, 138, 139, 134, 135]
        if high.contains(profile) {
            w.ue(1)            // chroma_format_idc = 1 (4:2:0)
            w.ue(0); w.ue(0)   // bit depths
            w.u(0, 1)          // qpprime bypass
            w.u(0, 1)          // seq_scaling_matrix_present = 0
        }
        w.ue(0)                // log2_max_frame_num_minus4
        w.ue(0)                // poc_type = 0
        w.ue(0)                // log2_max_poc_lsb_minus4
        w.ue(1)                // max_num_ref_frames
        w.u(0, 1)              // gaps_in_frame_num_allowed
        w.ue(widthMBs - 1)
        w.ue(heightMBs - 1)
        w.u(1, 1)              // frame_mbs_only_flag
        w.u(1, 1)              // direct_8x8_inference_flag
        w.u(0, 1)              // frame_cropping_flag
        w.u(vui ? 1 : 0, 1)    // vui_parameters_present_flag
        if vui {
            w.u(0, 1)          // aspect_ratio_info_present
            w.u(0, 1)          // overscan_info_present
            w.u(0, 1)          // video_signal_type_present
            w.u(0, 1)          // chroma_loc_info_present
            w.u(timing ? 1 : 0, 1)   // timing_info_present
            if timing {
                w.u(numUnitsInTick, 32)
                w.u(timeScale, 32)
                w.u(fixed ? 1 : 0, 1)
            }
        }
        var rbsp = w.bytes
        // Insert emulation prevention bytes (00 00 00/01/02/03 -> 00 00 03 xx).
        var escaped: [UInt8] = []
        var zeros = 0
        for byte in rbsp {
            if zeros >= 2 && byte <= 3 { escaped.append(3); zeros = 0 }
            escaped.append(byte)
            zeros = byte == 0 ? zeros + 1 : 0
        }
        rbsp = escaped
        var nal = Data([0x67])   // nal_ref_idc=3, type=7 (SPS)
        nal.append(contentsOf: rbsp)
        var out = Data([0, 0, 0, 1])
        out.append(nal)
        return out
    }
}

final class StreamTimingProbeTests: XCTestCase {
    private func resolved(_ probe: StreamTimingProbe) -> StreamTimingEvidence? {
        if case .resolved(let e) = probe.resolution { return e }
        return nil
    }

    /// A real stream always has a NAL after the SPS (PPS/slices); the trailing start code lets
    /// the probe close the SPS NAL. Append an AUD to represent that.
    private func closed(_ d: Data) -> Data { d + Data([0, 0, 0, 1, 0x09, 0xF0]) }

    func testFixedFrameRateResolvesExact() {
        let probe = StreamTimingProbe()
        // time_scale=60000, num_units_in_tick=1001, fixed=1 -> 30000/1001 exact.
        probe.note(closed(TestSPS.make(numUnitsInTick: 1001, timeScale: 60000, fixed: true)))
        let e = resolved(probe)
        XCTAssertNotNil(e)
        XCTAssertEqual(e?.rate, try! VideoRate.parse("30000/1001").get())
        XCTAssertEqual(e?.fixed, true)
        XCTAssertEqual(e?.timing.source, .vuiFixed)
    }

    func testNonFixedFrameRateResolvesNominal() {
        let probe = StreamTimingProbe()
        // The live source shape: time_scale=60, num_units=1, fixed=0 -> nominal 30.
        probe.note(closed(TestSPS.make(numUnitsInTick: 1, timeScale: 60, fixed: false)))
        let e = resolved(probe)
        XCTAssertEqual(e?.rate, try! VideoRate.parse("30").get())
        XCTAssertEqual(e?.fixed, false)
        XCTAssertEqual(e?.timing.source, .vuiNominal)
    }

    func testIdleViewNominalSixtyIsReadFromTheStream() {
        let probe = StreamTimingProbe()
        // The idle view declares time_scale=120 -> nominal 60, NOT a silent 30.
        probe.note(closed(TestSPS.make(numUnitsInTick: 1, timeScale: 120, fixed: false)))
        XCTAssertEqual(resolved(probe)?.rate, try! VideoRate.parse("60").get())
    }

    func testHighProfileSPSResolves() {
        let probe = StreamTimingProbe()
        probe.note(closed(TestSPS.make(profile: 100, numUnitsInTick: 1, timeScale: 60, fixed: false)))
        XCTAssertEqual(resolved(probe)?.rate, try! VideoRate.parse("30").get())
    }

    func testNoVUIIsUnresolved() {
        let probe = StreamTimingProbe()
        probe.note(closed(TestSPS.make(vui: false)))
        XCTAssertEqual(probe.resolution, .unresolved)
    }

    func testVUIWithoutTimingIsUnresolved() {
        let probe = StreamTimingProbe()
        probe.note(closed(TestSPS.make(vui: true, timing: false)))
        XCTAssertEqual(probe.resolution, .unresolved)
    }

    func testOutOfRangeRateIsNotClamped() {
        let probe = StreamTimingProbe()
        // time_scale=1000, num_units=1 -> 500 fps, outside 1–240: rejected, not clamped.
        probe.note(closed(TestSPS.make(numUnitsInTick: 1, timeScale: 1000, fixed: true)))
        XCTAssertEqual(probe.resolution, .unresolved)
    }

    func testZeroTickIsUnresolved() {
        let probe = StreamTimingProbe()
        probe.note(closed(TestSPS.make(numUnitsInTick: 0, timeScale: 60, fixed: true)))
        XCTAssertEqual(probe.resolution, .unresolved)
    }

    func testContradictoryTimingIsReported() {
        let probe = StreamTimingProbe()
        var both = TestSPS.make(spsID: 0, numUnitsInTick: 1, timeScale: 60, fixed: false)
        both.append(TestSPS.make(spsID: 1, numUnitsInTick: 1, timeScale: 120, fixed: false))
        probe.note(closed(both))
        XCTAssertEqual(probe.resolution, .contradictory)
    }

    func testIdenticalRepeatedSPSStaysResolved() {
        let probe = StreamTimingProbe()
        var stream = TestSPS.make(numUnitsInTick: 1, timeScale: 60, fixed: false)
        stream.append(TestSPS.make(numUnitsInTick: 1, timeScale: 60, fixed: false))
        probe.note(closed(stream))
        XCTAssertEqual(resolved(probe)?.rate, try! VideoRate.parse("30").get())
    }

    func testSplitStartCodeAcrossChunksResolves() {
        let probe = StreamTimingProbe()
        let sps = TestSPS.make(numUnitsInTick: 1, timeScale: 60, fixed: false)
        // Feed one byte at a time: the start code and NAL span many chunks.
        for byte in sps { probe.note(Data([byte])) }
        // A trailing start code lets the probe close the SPS NAL.
        probe.note(Data([0, 0, 0, 1, 0x68, 0x00]))
        XCTAssertEqual(resolved(probe)?.rate, try! VideoRate.parse("30").get())
    }

    func testMalformedSPSIsNeverResolved() {
        let probe = StreamTimingProbe()
        // An SPS NAL truncated mid-header: malformed, never resolved from garbage.
        probe.note(Data([0, 0, 0, 1, 0x67, 0x42]))
        probe.note(Data([0, 0, 0, 1, 0x68, 0x00]))
        XCTAssertEqual(probe.resolution, .unresolved)
    }

    func testNonSPSNALsAreIgnored() {
        let probe = StreamTimingProbe()
        // PPS (type 8) and AUD (type 9) only: no SPS, unresolved.
        probe.note(Data([0, 0, 0, 1, 0x68, 0xCE, 0x3C, 0x80]))
        probe.note(Data([0, 0, 0, 1, 0x09, 0xF0]))
        probe.note(Data([0, 0, 0, 1, 0x68, 0x00]))
        XCTAssertEqual(probe.resolution, .unresolved)
    }
}
