// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The slice-syntax layer of the receive direction (issue #264, MAC264-A). Sample
// eligibility is deliberately separate from raw parsing: AnnexBParser cuts the byte
// stream into access units, and this file reads just enough of each slice header —
// first_mb_in_slice, slice_type, pic_parameter_set_id, frame_num, and idr_pic_id when
// the stream is frame-only — plus the SPS/PPS fields those reads depend on, to bind
// slice -> PPS -> SPS and to validate the supported subset. It is not a complete AVC
// parser: everything after idr_pic_id is out of scope, and the support boundaries are
// documented in the package README rather than implied here.
import Foundation

/// The SPS fields the eligibility checks need, parsed against the declared profile.
struct ParsedSPS: Equatable, Sendable {
    let profileIDC: Int
    let spsID: Int
    let log2MaxFrameNumMinus4: Int
    let pocType: Int
    let maxNumRefFrames: Int
    let gapsInFrameNumAllowed: Bool
    let frameMbsOnly: Bool

    /// The modulus of `frame_num`: log2_max_frame_num_minus4 + 4 bits wide.
    var maxFrameNum: Int { 1 << (log2MaxFrameNumMinus4 + 4) }
}

/// Why an SPS was not accepted. `.unsupportedProfile` is a definite support boundary,
/// `.malformed` is uncertainty; the receive session buckets them differently.
enum SPSReject: Error, Equatable, Sendable {
    case unsupportedProfile(Int)
    case malformed
}

/// The PPS fields binding needs: which SPS a slice that references this PPS must bind to.
struct ParsedPPS: Equatable, Sendable {
    let ppsID: Int
    let spsID: Int
}

/// One parsed slice header of the supported subset.
struct SliceHeader: Equatable, Sendable {
    let firstMB: Int
    let sliceType: Int
    let ppsID: Int
    let frameNum: Int
    let idrPicID: Int?
    let nalType: UInt8
    let referenceIDC: UInt8

    /// H.264 table 7-1 slice types, taken modulo 5: 0 P, 1 B, 2 I, 3 SP, 4 SI.
    var baseSliceType: Int { sliceType % 5 }
    var isIDR: Bool { nalType == 5 }
    var isReference: Bool { referenceIDC != 0 }
    /// The supported picture types: progressive I and P only. B, SP and SI are not.
    var isSupportedPictureType: Bool { baseSliceType == 0 || baseSliceType == 2 }
    var isBSlice: Bool { baseSliceType == 1 }

    /// Phase 1: the three codes every slice header starts with. Enough to bind the
    /// slice to its PPS before the SPS-dependent fields can be read.
    static func parsePrefix(_ unit: NALUnit) -> (firstMB: Int, sliceType: Int, ppsID: Int)? {
        guard unit.isPictureSlice, unit.bytes.count >= 2 else { return nil }
        var reader = BitReader(
            bytes: AnnexBParser.removeEmulationPrevention([UInt8](unit.bytes.prefix(64))),
            position: 8)
        guard let firstMB = reader.readUE(),
              let sliceType = reader.readUE(),
              let sliceType = optionalSliceType(sliceType),
              let ppsID = reader.readUE(), ppsID <= 255 else { return nil }
        return (firstMB, sliceType, ppsID)
    }

    /// Phase 2: everything up to (and including) idr_pic_id, given the bound SPS.
    /// `frame_mbs_only_flag == 0` stops the read after `frame_num`: field streams are
    /// rejected by eligibility, and reading the field-dependent bits would be guessing.
    static func parse(_ unit: NALUnit, sps: ParsedSPS) -> SliceHeader? {
        guard unit.isPictureSlice, unit.bytes.count >= 2 else { return nil }
        var reader = BitReader(
            bytes: AnnexBParser.removeEmulationPrevention([UInt8](unit.bytes.prefix(64))),
            position: 8)
        guard let firstMB = reader.readUE(),
              let sliceType = reader.readUE(),
              let sliceType = optionalSliceType(sliceType),
              let ppsID = reader.readUE(), ppsID <= 255 else { return nil }
        guard let frameNumBits = reader.readBits(sps.log2MaxFrameNumMinus4 + 4),
              frameNumBits <= UInt64(Int.max) else { return nil }
        let frameNum = Int(frameNumBits)
        var idrPicID: Int? = nil
        if unit.type == 5, sps.frameMbsOnly {
            guard let code = reader.readUE(), code <= 65535 else { return nil }
            idrPicID = code
        }
        return SliceHeader(
            firstMB: firstMB, sliceType: sliceType, ppsID: ppsID,
            frameNum: frameNum, idrPicID: idrPicID,
            nalType: unit.type, referenceIDC: unit.referenceIDC)
    }

    /// slice_type is ue(v) but only 0–9 are defined; anything else is malformed.
    private static func optionalSliceType(_ value: Int) -> Int? {
        (0...9).contains(value) ? value : nil
    }
}

enum ParameterSetSyntax {
    /// Parses the SPS fields this library reads, against the declared profile.
    /// Profiles without the High-family extension block (66 Baseline, 77 Main,
    /// 88 Extended) go straight to log2_max_frame_num_minus4; the High family
    /// (100, 110, 122, 244, 44, 83, 86, 118, 128, 138, 139, 134, 135) reads the
    /// chroma/bit-depth/scaling-list block first, including the scaling-list delta
    /// loop, because frame_mbs_only_flag sits behind it. Any other profile is a
    /// definite support boundary; any short read is malformed.
    static func parseSPS(_ bytes: Data) -> Result<ParsedSPS, SPSReject> {
        guard bytes.count >= 4 else { return .failure(.malformed) }
        var reader = BitReader(bytes: [UInt8](bytes), position: 8)
        guard let profileIDC = reader.readBits(8), let constraints = reader.readBits(8),
              let levelIDC = reader.readBits(8), let spsID = reader.readUE() else {
            return .failure(.malformed)
        }
        _ = constraints
        _ = levelIDC
        guard spsID <= 31 else { return .failure(.malformed) }
        if highProfileFamilies.contains(Int(profileIDC)) {
            // chroma_format_idc (0..3; 3 brings separate_colour_plane_flag), bit depths,
            // qpprime_y_zero_transform_bypass_flag, seq_scaling_matrix_present_flag.
            guard let chroma = reader.readUE(), chroma <= 3 else { return .failure(.malformed) }
            if chroma == 3 {
                guard reader.readBit() != nil else { return .failure(.malformed) }
            }
            guard reader.readUE() != nil, reader.readUE() != nil,   // bit depths
                  reader.readBit() != nil,                          // qpprime bypass
                  let scalingPresent = reader.readBit() else { return .failure(.malformed) }
            if scalingPresent == 1 {
                let listCount = chroma == 3 ? 12 : 8
                for index in 0..<listCount {
                    guard let present = reader.readBit() else { return .failure(.malformed) }
                    if present == 1 {
                        let size = index < 6 ? 16 : 64
                        var nextScale = 8
                        var lastScale = 8
                        for _ in 0..<size where nextScale != 0 {
                            guard let delta = reader.readSE() else { return .failure(.malformed) }
                            nextScale = (lastScale + delta + 256) % 256
                            lastScale = nextScale == 0 ? lastScale : nextScale
                        }
                    }
                }
            }
        } else if !baseProfileFamilies.contains(Int(profileIDC)) {
            return .failure(.unsupportedProfile(Int(profileIDC)))
        }
        // The fields every profile shares, from log2_max_frame_num_minus4 onwards.
        guard let log2 = reader.readUE(), (0...12).contains(log2),
              let pocType = reader.readUE(), (0...2).contains(pocType) else {
            return .failure(.malformed)
        }
        if pocType == 0 {
            guard let log2POC = reader.readUE(), (0...12).contains(log2POC) else {
                return .failure(.malformed)
            }
        } else if pocType == 1 {
            guard reader.readBit() != nil,          // delta_always_zero
                  reader.readSE() != nil,           // offset_for_non_ref_pic
                  reader.readSE() != nil,           // offset_for_top_to_bottom_field
                  let cycles = reader.readBits(8) else { return .failure(.malformed) }
            for _ in 0..<Int(cycles) where reader.readSE() == nil {
                return .failure(.malformed)
            }
        }
        guard let maxRef = reader.readUE(), maxRef <= 16,
              let gaps = reader.readBit(),
              reader.readUE() != nil,               // pic_width_in_mbs_minus1
              reader.readUE() != nil,               // pic_height_in_map_units_minus1
              let frameMbsOnly = reader.readBit() else { return .failure(.malformed) }
        return .success(ParsedSPS(
            profileIDC: Int(profileIDC), spsID: spsID,
            log2MaxFrameNumMinus4: log2, pocType: pocType,
            maxNumRefFrames: maxRef, gapsInFrameNumAllowed: gaps == 1,
            frameMbsOnly: frameMbsOnly == 1))
    }

    /// Parses pps_id and seq_parameter_set_id: the two codes binding needs, nothing more.
    static func parsePPS(_ bytes: Data) -> ParsedPPS? {
        guard bytes.count >= 2 else { return nil }
        var reader = BitReader(bytes: [UInt8](bytes), position: 8)
        guard let ppsID = reader.readUE(), ppsID <= 255,
              let spsID = reader.readUE(), spsID <= 31 else { return nil }
        return ParsedPPS(ppsID: ppsID, spsID: spsID)
    }

    /// Profiles whose SPS carries the extension block before log2_max_frame_num_minus4
    /// (H.264 table 7-1, profiles with chroma_format_idc in the SPS). Internal so the
    /// test builders can emit the matching profile shape.
    static let highProfileFamilies: Set<Int> = [
        100, 110, 122, 244, 44, 83, 86, 118, 128, 138, 139, 134, 135,
    ]
    /// Profiles whose SPS goes straight from seq_parameter_set_id to
    /// log2_max_frame_num_minus4.
    static let baseProfileFamilies: Set<Int> = [66, 77, 88]
}
