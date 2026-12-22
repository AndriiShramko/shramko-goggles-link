// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Sample-builder checks for MAC264-A: the R7 E1 pointer-lifetime round trip and the
// C4 sample-byte invariant reused as XCTest, plus the r2 explicit size entry, the
// sync attachments, AVCC framing and the explicit construction failures.
import CoreMedia
import Foundation
import XCTest
@testable import GogglesLinkPlayback

final class BuilderTests: XCTestCase {
    private typealias Streams = TestStreams

    // Parameter sets as the parser hands them over: NAL bytes without start codes.
    private var spsBytes: Data { Data(Streams.sps().dropFirst(4)) }
    private var ppsBytes: Data { Data(Streams.pps().dropFirst(4)) }

    private func makeFormat() throws -> CMVideoFormatDescription {
        try SampleBuilder.formatDescription(sps: [spsBytes], pps: [ppsBytes])
    }

    // Empty inputs are refused in the library's own terms, never handed to CoreMedia or
    // dereferenced as a possibly-absent base address (the public API takes arbitrary Data).
    func testEmptyInputsThrowLibraryErrors() throws {
        let format = try makeFormat()
        let timing = CMTime(value: 1, timescale: 30)
        let backing = Data(repeating: 7, count: 64)
        let empties: [(String, Data)] = [
            ("Data()", Data()), ("zero-length slice", backing[10..<10]),
            ("prefix(0)", backing.prefix(0)), ("Data(count: 0)", Data(count: 0)),
        ]
        for (name, empty) in empties {
            XCTAssertThrowsError(try SampleBuilder.sampleBuffer(
                avcc: empty, format: format, presentationTimeStamp: .zero, duration: timing),
                "empty avcc: \(name)") { error in
                XCTAssertEqual(error as? SampleBuilder.BuildError, .noPictureContent, name)
            }
            XCTAssertThrowsError(try SampleBuilder.formatDescription(sps: [empty], pps: [empty]),
                                 "empty sets: \(name)") { error in
                XCTAssertEqual(error as? SampleBuilder.BuildError, .noParameterSets, name)
            }
            XCTAssertThrowsError(try SampleBuilder.formatDescription(sps: [spsBytes], pps: [empty]),
                                 "empty pps: \(name)") { error in
                XCTAssertEqual(error as? SampleBuilder.BuildError, .noParameterSets, name)
            }
            XCTAssertThrowsError(try SampleBuilder.formatDescription(sps: [empty], pps: [ppsBytes]),
                                 "empty sps: \(name)") { error in
                XCTAssertEqual(error as? SampleBuilder.BuildError, .noParameterSets, name)
            }
        }
        // A non-empty mixture still builds: only an empty set is refused.
        _ = try SampleBuilder.formatDescription(sps: [spsBytes], pps: [ppsBytes])
    }

    // R7 E1: the format description round-trips its exact parameter sets across
    // many builds with interleaved allocations (functional invariant; the pointer
    // lifetime itself is structural — one owned flat buffer per call).
    func testE1FormatDescriptionRoundTripsParameterSets() throws {
        let sps = [spsBytes]
        let pps = [ppsBytes]
        var roundTrips = 0
        for _ in 0..<100 {
            let description = try SampleBuilder.formatDescription(sps: sps, pps: pps)
            var count = 0
            var matched = true
            for index in 0..<(sps.count + pps.count) {
                var size = 0
                var pointer: UnsafePointer<UInt8>?
                var headerLength: Int32 = 0
                guard CMVideoFormatDescriptionGetH264ParameterSetAtIndex(
                    description, parameterSetIndex: index, parameterSetPointerOut: &pointer,
                    parameterSetSizeOut: &size, parameterSetCountOut: &count,
                    nalUnitHeaderLengthOut: &headerLength) == noErr, let pointer else {
                    matched = false
                    continue
                }
                let expected = index < sps.count ? sps[index] : pps[index - sps.count]
                if Data(bytes: pointer, count: size) != expected { matched = false }
            }
            if matched { roundTrips += 1 }
            _ = Data(repeating: 0xA5, count: 4096)   // interleave unrelated allocations
        }
        XCTAssertEqual(roundTrips, 100, "\(roundTrips)/100 builds exact")
    }

    // Explicit construction failures surface as thrown errors, never as silence.
    func testFormatDescriptionFailuresThrow() {
        XCTAssertThrowsError(try SampleBuilder.formatDescription(sps: [], pps: [])) { error in
            XCTAssertEqual(error as? SampleBuilder.BuildError, .noParameterSets)
        }
        XCTAssertThrowsError(try SampleBuilder.formatDescription(
            sps: [Data([0x00, 0x01, 0x02])], pps: [Data([0x03, 0x04])])) { error in
            guard let buildError = error as? SampleBuilder.BuildError,
                  case .formatDescriptionFailed = buildError else {
                return XCTFail("expected formatDescriptionFailed, got \(error)")
            }
        }
    }

    // AVCC framing: 4-byte big-endian lengths, parameter sets and delimiters
    // omitted, SEI kept, and nil without picture content.
    func testAVCCFramingOmitsMetadataKeepsSEI() throws {
        let au = AccessUnit(nalUnits: [
            Streams.unit(spsBytes),
            Streams.unit(ppsBytes),
            Streams.unit(Streams.sei),
            Streams.unit(Streams.idrSlice()),
        ])
        let avcc = try XCTUnwrap(SampleBuilder.avccData(from: au))
        // Two units remain: SEI and the IDR slice.
        var expected = Data()
        for unit in [Streams.sei, Streams.idrSlice()] {
            var length = UInt32(unit.count - 4).bigEndian
            withUnsafeBytes(of: &length) { expected.append(contentsOf: $0) }
            expected.append(unit.dropFirst(4))
        }
        XCTAssertEqual(avcc, expected)
        // No picture content: metadata-only unit yields nil.
        let metadataOnly = AccessUnit(nalUnits: [Streams.unit(Streams.sei)])
        XCTAssertNil(SampleBuilder.avccData(from: metadataOnly))
    }

    // r2 remediation: exactly one explicit size entry per sample, so a writer's
    // sample-size table can be built (the predecessor defect returned without it).
    func testSampleCarriesExactlyOneExplicitSizeEntry() throws {
        let format = try makeFormat()
        let avcc = try XCTUnwrap(SampleBuilder.avccData(
            from: AccessUnit(nalUnits: [Streams.unit(Streams.idrSlice())])))
        let sample = try SampleBuilder.sampleBuffer(
            avcc: avcc, format: format,
            presentationTimeStamp: CMTime(value: 3, timescale: 30),
            duration: CMTime(value: 1, timescale: 30))
        var sizes = [Int](repeating: -1, count: 2)
        var entriesNeeded = 0
        let status = sizes.withUnsafeMutableBufferPointer { buffer -> OSStatus in
            CMSampleBufferGetSampleSizeArray(
                sample, entryCount: buffer.count, arrayToFill: buffer.baseAddress,
                entriesNeededOut: &entriesNeeded)
        }
        XCTAssertEqual(status, noErr)
        XCTAssertEqual(entriesNeeded, 1, "the sample has exactly one size entry")
        XCTAssertEqual(sizes[0], avcc.count)
        XCTAssertEqual(CMSampleBufferGetNumSamples(sample), 1)
    }

    // C4's invariant: the sample's bytes are the access unit's AVCC bytes —
    // nothing re-encoded, nothing rewritten.
    func testSampleBytesAreTheOriginalAVCCBytes() throws {
        let format = try makeFormat()
        let au = AccessUnit(nalUnits: [
            Streams.unit(Streams.idrSlice()),
            Streams.unit(Streams.pSlice(frameNum: 1)),
        ])
        let avcc = try XCTUnwrap(SampleBuilder.avccData(from: au))
        let sample = try SampleBuilder.sampleBuffer(
            avcc: avcc, format: format,
            presentationTimeStamp: .zero,
            duration: CMTime(value: 1, timescale: 30))
        XCTAssertEqual(Self.data(of: sample), avcc,
                       "first sample byte-identical to the access unit's AVCC bytes")
    }

    // Sync attachments: an IDR sample carries no NotSync marker; a P sample
    // carries NotSync and DependsOnOthers.
    func testSyncAttachmentsMarkNonIDRSamples() throws {
        let format = try makeFormat()
        let idrAVCC = try XCTUnwrap(SampleBuilder.avccData(
            from: AccessUnit(nalUnits: [Streams.unit(Streams.idrSlice())])))
        let idrSample = try SampleBuilder.sampleBuffer(
            avcc: idrAVCC, format: format, presentationTimeStamp: .zero,
            duration: CMTime(value: 1, timescale: 30))
        XCTAssertNil(Self.attachmentFlag(idrSample, key: kCMSampleAttachmentKey_NotSync),
                     "IDR sample must not be marked NotSync")
        let pAVCC = try XCTUnwrap(SampleBuilder.avccData(
            from: AccessUnit(nalUnits: [Streams.unit(Streams.pSlice(frameNum: 1))])))
        let pSample = try SampleBuilder.sampleBuffer(
            avcc: pAVCC, format: format, presentationTimeStamp: .zero,
            duration: CMTime(value: 1, timescale: 30))
        XCTAssertEqual(Self.attachmentFlag(pSample, key: kCMSampleAttachmentKey_NotSync), true)
        XCTAssertEqual(
            Self.attachmentFlag(pSample, key: kCMSampleAttachmentKey_DependsOnOthers), true)
    }

    // Timing flows through exactly: PTS and duration are the caller's rationals.
    func testSampleTimingIsExact() throws {
        let format = try makeFormat()
        let avcc = try XCTUnwrap(SampleBuilder.avccData(
            from: AccessUnit(nalUnits: [Streams.unit(Streams.pSlice(frameNum: 7))])))
        let pts = CMTime(value: 7 * 1001, timescale: 30000)
        let duration = CMTime(value: 1001, timescale: 30000)
        let sample = try SampleBuilder.sampleBuffer(
            avcc: avcc, format: format, presentationTimeStamp: pts, duration: duration)
        let readPTS = CMSampleBufferGetPresentationTimeStamp(sample)
        let readDuration = CMSampleBufferGetDuration(sample)
        XCTAssertEqual(readPTS.value, pts.value)
        XCTAssertEqual(readPTS.timescale, pts.timescale)
        XCTAssertEqual(readDuration.value, duration.value)
        XCTAssertEqual(readDuration.timescale, duration.timescale)
        XCTAssertEqual(CMSampleBufferGetDecodeTimeStamp(sample), pts,
                       "decode order equals presentation order in the supported subset")
    }

    // The convenience path from a whole access unit behaves the same, and a
    // metadata-only access unit fails explicitly.
    func testSampleBufferFromAccessUnitRejectsMetadataOnly() throws {
        let format = try makeFormat()
        let au = AccessUnit(nalUnits: [Streams.unit(Streams.idrSlice())])
        let sample = try SampleBuilder.sampleBuffer(
            from: au, format: format, presentationTimeStamp: .zero,
            duration: CMTime(value: 1, timescale: 30))
        // One 4-byte length prefix plus the access unit's own bytes.
        XCTAssertEqual(Self.data(of: sample)?.count ?? 0, au.byteCount + 4)
        let metadataOnly = AccessUnit(nalUnits: [Streams.unit(Streams.sei)])
        XCTAssertThrowsError(try SampleBuilder.sampleBuffer(
            from: metadataOnly, format: format, presentationTimeStamp: .zero,
            duration: CMTime(value: 1, timescale: 30))) { error in
            XCTAssertEqual(error as? SampleBuilder.BuildError, .noPictureContent)
        }
    }

    // carriesIDRSlice reads the first picture slice of an AVCC blob.
    func testCarriesIDRSliceDetectsFirstPictureSlice() throws {
        let idr = try XCTUnwrap(SampleBuilder.avccData(
            from: AccessUnit(nalUnits: [Streams.unit(Streams.idrSlice())])))
        XCTAssertTrue(SampleBuilder.carriesIDRSlice(idr))
        let p = try XCTUnwrap(SampleBuilder.avccData(
            from: AccessUnit(nalUnits: [Streams.unit(Streams.pSlice(frameNum: 1))])))
        XCTAssertFalse(SampleBuilder.carriesIDRSlice(p))
    }

    // MARK: helpers

    private static func data(of sample: CMSampleBuffer) -> Data? {
        guard let block = CMSampleBufferGetDataBuffer(sample) else { return nil }
        let length = CMBlockBufferGetDataLength(block)
        var out = Data(count: length)
        let status = out.withUnsafeMutableBytes { raw in
            CMBlockBufferCopyDataBytes(block, atOffset: 0, dataLength: length,
                                       destination: raw.baseAddress!)
        }
        return status == kCMBlockBufferNoErr ? out : nil
    }

    /// The boolean value of a sample attachment: nil when the key is absent.
    private static func attachmentFlag(_ sample: CMSampleBuffer, key: CFString) -> Bool? {
        guard let attachments = CMSampleBufferGetSampleAttachmentsArray(
            sample, createIfNecessary: false) else { return nil }
        let count = CFArrayGetCount(attachments)
        guard count > 0,
              let dictionary = unsafeBitCast(
                  CFArrayGetValueAtIndex(attachments, 0), to: CFDictionary?.self),
              let value = CFDictionaryGetValue(dictionary, Unmanaged.passUnretained(key).toOpaque())
        else { return nil }
        return CFBooleanGetValue(unsafeBitCast(value, to: CFBoolean?.self))
    }
}
