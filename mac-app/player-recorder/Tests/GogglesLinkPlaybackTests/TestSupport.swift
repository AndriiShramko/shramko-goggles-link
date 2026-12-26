// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Test-only fixture generation for the receive library: deterministic, hand-built Annex-B byte
// streams with no encoder, no media binaries and no network. Everything here is
// usable in a clean checkout: the seven supplied encoder-output vectors are tracked
// in this target's `Fixtures/` directory, bundled as SwiftPM resources and loaded
// through `fixtureURL`/`fixtureData` from `Bundle.module`. A fixture that cannot be
// read fails the test — nothing here skips.
import CoreMedia
import Foundation
import XCTest
@testable import GogglesLinkPlayback

enum TestStreams {
    // MARK: bit writing

    /// Writes RBSP bits: u(n), ue(v), se(v) and the trailing bit, then packs to bytes.
    struct BitWriter {
        private(set) var bits: [Int] = []

        mutating func bit(_ value: Int) {
            bits.append(value & 1)
        }

        mutating func bits(_ value: Int, count: Int) {
            guard count > 0 else { return }
            for index in stride(from: count - 1, through: 0, by: -1) {
                bits.append((value >> index) & 1)
            }
        }

        /// Unsigned Exp-Golomb: codeNum + 1 in binary with (bitlength - 1) leading zeros.
        mutating func ue(_ value: Int) {
            var code = value + 1
            var binary: [Int] = []
            while code > 0 {
                binary.insert(code & 1, at: 0)
                code >>= 1
            }
            for _ in 0..<(binary.count - 1) { bits.append(0) }
            bits.append(contentsOf: binary)
        }

        /// Signed Exp-Golomb: 0, 1, -1, 2, -2, …
        mutating func se(_ value: Int) {
            ue(value <= 0 ? -2 * value : 2 * value - 1)
        }

        /// rbsp_trailing_bits: stop bit then zero alignment.
        mutating func rbspTrailing() {
            bits.append(1)
            while bits.count % 8 != 0 { bits.append(0) }
        }

        var bytes: [UInt8] {
            var out: [UInt8] = []
            var current = 0
            var count = 0
            for bit in bits {
                current = (current << 1) | bit
                count += 1
                if count == 8 {
                    out.append(UInt8(current & 0xFF))
                    current = 0
                    count = 0
                }
            }
            if count > 0 { out.append(UInt8((current << (8 - count)) & 0xFF)) }
            return out
        }
    }

    /// Inserts emulation-prevention bytes so no unit contains an internal start code.
    static func emulated(_ bytes: [UInt8]) -> [UInt8] {
        var out: [UInt8] = []
        var zeros = 0
        for byte in bytes {
            if zeros >= 2, byte <= 3 {
                out.append(0x03)
                zeros = 0
            }
            out.append(byte)
            if byte == 0 { zeros += 1 } else { zeros = 0 }
        }
        return out
    }

    /// One Annex-B NAL unit: 4-byte start code, header byte, emulated RBSP.
    static func nal(_ type: UInt8, refIDC: UInt8, _ rbsp: [UInt8]) -> Data {
        let header: UInt8 = ((refIDC & 0x03) << 5) | (type & 0x1F)
        return Data([0, 0, 0, 1]) + Data(emulated([header] + rbsp))
    }

    // MARK: parameter sets

    /// A complete, spec-shaped SPS. Defaults describe the fixture shape: 176x144,
    /// frame-only, poc_type 2, MaxFrameNum 16, gaps forbidden, one reference frame.
    static func sps(profile: Int = 66, level: Int = 0x0B, spsID: Int = 0,
                    log2MaxFrameNumMinus4: Int = 0, pocType: Int = 2,
                    maxRefFrames: Int = 1, gapsAllowed: Bool = false,
                    widthMBs: Int = 11, heightMapUnits: Int = 9,
                    frameMbsOnly: Bool = true, chromaFormatIDC: Int = 1,
                    withScalingMatrix: Bool = false) -> Data {
        var w = BitWriter()
        w.bits(profile, count: 8)
        w.bits(0, count: 8)            // constraint flags + reserved
        w.bits(level, count: 8)
        w.ue(spsID)
        if ParameterSetSyntax.highProfileFamilies.contains(profile) {
            w.ue(chromaFormatIDC)
            if chromaFormatIDC == 3 { w.bit(0) }        // separate_colour_plane_flag
            w.ue(0)                                      // bit_depth_luma_minus8
            w.ue(0)                                      // bit_depth_chroma_minus8
            w.bit(0)                                      // qpprime_y_zero_transform_bypass
            w.bit(withScalingMatrix ? 1 : 0)             // seq_scaling_matrix_present
            if withScalingMatrix {
                let listCount = chromaFormatIDC == 3 ? 12 : 8
                for index in 0..<listCount {
                    w.bit(index == 0 ? 1 : 0)            // one present list is enough
                    if index == 0 {
                        // A constant list: nextScale never hits 0, eight delta_scale
                        // codes of 0 keep every value at 8.
                        for _ in 0..<16 { w.se(0) }
                    }
                }
            }
        }
        w.ue(log2MaxFrameNumMinus4)
        w.ue(pocType)
        if pocType == 0 {
            w.ue(0)                                      // log2_max_pic_order_cnt_lsb_minus4
        } else if pocType == 1 {
            w.bit(0)                                     // delta_always_zero_flag
            w.se(0)                                      // offset_for_non_ref_pic
            w.se(0)                                      // offset_for_top_to_bottom_field
            w.bits(0, count: 8)                          // num_ref_frames_in_pic_order_cnt_cycle
        }
        w.ue(maxRefFrames)
        w.bit(gapsAllowed ? 1 : 0)
        w.ue(widthMBs - 1)
        w.ue(heightMapUnits - 1)
        w.bit(frameMbsOnly ? 1 : 0)                    // frame_mbs_only_flag
        if !frameMbsOnly { w.bit(0) }                  // mb_adaptive_frame_field_flag
        w.bit(1)                                       // direct_8x8_inference_flag
        w.bit(0)                                       // frame_cropping_flag
        w.bit(0)                                       // vui_parameters_present_flag
        w.rbspTrailing()
        return nal(7, refIDC: 3, w.bytes)
    }

    /// A complete, minimal CAVLC PPS bound to `spsID`.
    static func pps(ppsID: Int = 0, spsID: Int = 0) -> Data {
        var w = BitWriter()
        w.ue(ppsID)
        w.ue(spsID)
        w.bit(0)                                         // entropy_coding_mode_flag (CAVLC)
        w.bit(0)                                         // bottom_field_pic_order_in_frame_present
        w.ue(0)                                          // num_slice_groups_minus1
        w.ue(0)                                          // num_ref_idx_l0_default_active_minus1
        w.ue(0)                                          // num_ref_idx_l1_default_active_minus1
        w.bit(0)                                         // weighted_pred_flag
        w.bits(0, count: 2)                              // weighted_bipred_idc
        w.se(0)                                          // pic_init_qp_minus26
        w.se(0)                                          // pic_init_qs_minus26
        w.se(0)                                          // chroma_qp_index_offset
        w.bit(0)                                         // deblocking_filter_control_present_flag
        w.bit(0)                                         // constrained_intra_pred_flag
        w.bit(0)                                         // redundant_pic_cnt_present_flag
        w.rbspTrailing()
        return nal(8, refIDC: 3, w.bytes)
    }

    // MARK: slices

    /// One picture slice with a fully explicit header: first_mb_in_slice, slice_type,
    /// pps_id, frame_num (the given bit width) and idr_pic_id for IDRs.
    static func slice(nalType: UInt8 = 1, refIDC: UInt8 = 2, firstMB: Int = 0,
                      sliceType: Int = 0, ppsID: Int = 0, frameNum: Int = 0,
                      frameNumBits: Int = 4, idrPicID: Int = 0) -> Data {
        var w = BitWriter()
        w.ue(firstMB)
        w.ue(sliceType)
        w.ue(ppsID)
        w.bits(frameNum, count: frameNumBits)
        if nalType == 5 { w.ue(idrPicID) }
        w.rbspTrailing()
        return nal(nalType, refIDC: refIDC, w.bytes)
    }

    static var aud: Data { nal(9, refIDC: 0, [0xF0]) }

    static var sei: Data { nal(6, refIDC: 0, [0x80, 0x00]) }

    /// Wraps stream bytes (start code included, as `nal` produces them) as a
    /// parser-style NALUnit with the start code removed.
    static func unit(_ streamBytes: Data) -> NALUnit {
        var bytes = streamBytes
        if bytes.count >= 4, bytes.prefix(4) == Data([0, 0, 0, 1]) {
            bytes = Data(bytes.dropFirst(4))
        } else if bytes.count >= 3, bytes.prefix(3) == Data([0, 0, 1]) {
            bytes = Data(bytes.dropFirst(3))
        }
        guard let unit = NALUnit(bytes: bytes) else {
            preconditionFailure("test stream unit is not a NAL unit")
        }
        return unit
    }

    /// An IDR slice: NAL type 5, reference, I slice, frame_num 0.
    static func idrSlice(frameNumBits: Int = 4, firstMB: Int = 0, ppsID: Int = 0,
                         idrPicID: Int = 0) -> Data {
        slice(nalType: 5, refIDC: 3, firstMB: firstMB, sliceType: 2,
              ppsID: ppsID, frameNum: 0, frameNumBits: frameNumBits, idrPicID: idrPicID)
    }

    /// A non-IDR slice with an explicit frame_num and slice type (0 P, 2 I, 1 B).
    static func pSlice(frameNum: Int, frameNumBits: Int = 4, firstMB: Int = 0,
                       sliceType: Int = 0, ppsID: Int = 0, refIDC: UInt8 = 2,
                       nalType: UInt8 = 1) -> Data {
        slice(nalType: nalType, refIDC: refIDC, firstMB: firstMB, sliceType: sliceType,
              ppsID: ppsID, frameNum: frameNum, frameNumBits: frameNumBits)
    }

    // MARK: whole streams

    /// A complete standard stream: SPS/PPS, then `pictures` pictures whose frame_num
    /// follows the reference chain (reset at each idr index). `aud` puts a delimiter
    /// in front of every picture; `slicesPerPicture` adds continuation slices.
    static func standardStream(pictures: Int, idrAt: Set<Int> = [0], aud: Bool = false,
                               sps: Data? = nil, ppsSet: Data? = nil,
                               maxFrameNum: Int = 16, slicesPerPicture: Int = 1,
                               extraLeadIn: Data? = nil) -> Data {
        var out = Data()
        out.append(sps ?? self.sps())
        out.append(ppsSet ?? pps())
        if let extraLeadIn { out.append(extraLeadIn) }
        var prevRef = -1
        for index in 0..<pictures {
            if aud { out.append(self.aud) }
            let isIDR = idrAt.contains(index)
            let frameNum: Int
            if isIDR {
                frameNum = 0
                prevRef = 0
            } else {
                frameNum = prevRef < 0 ? 0 : (prevRef + 1) % maxFrameNum
                prevRef = frameNum
            }
            out.append(isIDR
                ? slice(nalType: 5, refIDC: 3, firstMB: 0, sliceType: 2,
                        frameNum: 0, frameNumBits: log2Bits(maxFrameNum))
                : pSlice(frameNum: frameNum, frameNumBits: log2Bits(maxFrameNum)))
            for sliceIndex in 1..<slicesPerPicture {
                // Every slice of an IDR picture is itself an IDR slice (H.264
                // table 7-1); continuation slices of P pictures stay type 1.
                out.append(isIDR
                    ? slice(nalType: 5, refIDC: 3, firstMB: sliceIndex, sliceType: 2,
                            frameNum: 0, frameNumBits: log2Bits(maxFrameNum))
                    : pSlice(frameNum: frameNum, frameNumBits: log2Bits(maxFrameNum),
                             firstMB: sliceIndex))
            }
        }
        return out
    }

    /// The frame_num bit width implied by a MaxFrameNum (16 -> 4 bits, 32 -> 5, …).
    static func log2Bits(_ maxFrameNum: Int) -> Int {
        var bits = 0
        var value = maxFrameNum
        while value > 1 {
            value >>= 1
            bits += 1
        }
        return bits
    }

    // MARK: chunking

    /// Splits data into fixed-size chunks (the last may be shorter).
    static func chunks(_ data: Data, size: Int) -> [Data] {
        guard size > 0, !data.isEmpty else { return [data] }
        var out: [Data] = []
        var index = data.startIndex
        while index < data.endIndex {
            let end = data.index(index, offsetBy: size, limitedBy: data.endIndex) ?? data.endIndex
            out.append(Data(data[index..<end]))
            index = end
        }
        return out
    }

    /// Deterministic irregular chunk sizes from a fixed seed (SplitMix64): the same
    /// stream splits identically on every run, no randomness across runs.
    static func irregularChunks(_ data: Data, seed: UInt64, maxChunk: Int = 200) -> [Data] {
        var state = seed
        func next() -> UInt64 {
            state &+= 0x9E3779B97F4A7C15
            var z = state
            z = (z ^ (z >> 30)) &* 0xBF58476D1CE4E5B9
            z = (z ^ (z >> 27)) &* 0x94D049BB133111EB
            return z ^ (z >> 31)
        }
        var out: [Data] = []
        var index = data.startIndex
        while index < data.endIndex {
            let size = Int(next() % UInt64(maxChunk)) + 1
            let end = data.index(index, offsetBy: size, limitedBy: data.endIndex) ?? data.endIndex
            out.append(Data(data[index..<end]))
            index = end
        }
        return out
    }

    // MARK: supplied fixtures (bundled SwiftPM resources)

    /// A bundled fixture could not be read. This is a test failure, never a
    /// skip: the seven vectors are tracked in this target's `Fixtures/`
    /// directory and bundled by Package.swift, so an absent or unreadable file
    /// is a packaging defect the run must surface.
    enum FixtureError: Error, CustomStringConvertible {
        case missing(String)
        case unreadable(String, Error)

        var description: String {
            switch self {
            case .missing(let name):
                return "bundled fixture \(name) missing from the test bundle"
            case .unreadable(let name, let error):
                return "bundled fixture \(name) unreadable: \(error)"
            }
        }
    }

    /// The bundled fixture's URL in `Bundle.module` (`.copy("Fixtures")` in
    /// Package.swift). nil only when the resource is absent from the bundle.
    static func fixtureURL(_ name: String) -> URL? {
        Bundle.module.url(forResource: name, withExtension: nil, subdirectory: "Fixtures")
    }

    /// The bytes of a bundled fixture. A missing or unreadable file throws
    /// `FixtureError`, which fails the calling test; nothing here skips.
    static func fixtureData(_ name: String) throws -> Data {
        guard let url = fixtureURL(name) else { throw FixtureError.missing(name) }
        do {
            return try Data(contentsOf: url)
        } catch {
            throw FixtureError.unreadable(name, error)
        }
    }
}

/// Sample-inspection helpers shared by the integration suites.
enum TestSamples {
    /// The raw bytes of a sample's data buffer.
    static func data(_ sample: CMSampleBuffer) -> Data? {
        guard let block = CMSampleBufferGetDataBuffer(sample) else { return nil }
        let length = CMBlockBufferGetDataLength(block)
        var out = Data(count: length)
        let status = out.withUnsafeMutableBytes { raw in
            CMBlockBufferCopyDataBytes(block, atOffset: 0, dataLength: length,
                                       destination: raw.baseAddress!)
        }
        return status == kCMBlockBufferNoErr ? out : nil
    }

    /// Exact CMTime equality on value and timescale — no rounding anywhere.
    static func timeEquals(_ lhs: CMTime, _ rhs: CMTime) -> Bool {
        lhs.value == rhs.value && lhs.timescale == rhs.timescale
    }

    /// The comparison an integration test makes for every emitted sample.
    struct Identity: Equatable {
        let pictureID: Int
        let ptsValue: Int64
        let ptsTimescale: Int32
        let durationValue: Int64
        let durationTimescale: Int32
        let bytes: Data?
        let isSync: Bool
        let formatIdentity: UInt64
    }

    static func identities(_ samples: [ReceiveSample]) -> [Identity] {
        samples.map { sample in
            let pts = CMSampleBufferGetPresentationTimeStamp(sample.sample)
            let duration = CMSampleBufferGetDuration(sample.sample)
            return Identity(
                pictureID: sample.pictureID,
                ptsValue: pts.value, ptsTimescale: pts.timescale,
                durationValue: duration.value, durationTimescale: duration.timescale,
                bytes: data(sample.sample),
                isSync: sample.isSync,
                formatIdentity: sample.formatIdentity)
        }
    }
}

/// The picture-accounting invariant: every picture that reached selection is in
/// exactly one bucket. Asserted by every integration scenario.
func assertAccounting(_ outcomes: ReceiveOutcomes,
                      file: StaticString = #filePath, line: UInt = #line) {
    XCTAssertEqual(outcomes.picturesAccountedFor, outcomes.picturesSeen,
                   "every picture lands in exactly one bucket", file: file, line: line)
}
