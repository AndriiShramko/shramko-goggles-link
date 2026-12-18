// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Multi-kilobyte access-unit coverage for MAC264-D. The shared fixture generator
// writes access units of about a hundred bytes so the receiver's small-pending
// controls stay deterministic; the original encoder-output vectors carried
// 0.4-3.7 kB units. This control restores the larger-unit dimension with a
// stream built in memory from the generated one: a user-data-unregistered SEI
// carrying 8 KiB of readable text is placed in front of the first IDR. The
// receive library keeps SEI in the samples, so the first recorded sample is a
// multi-kilobyte access unit that the writer must pass through and the
// structural verifier must read back byte-exact. No encoder and no stored
// bytes: every byte is written from named values here.
import AVFoundation
import CoreMedia
import Foundation
import XCTest
import GogglesLinkPlayback
@testable import GogglesLinkRecorder

final class LargeAccessUnitTests: XCTestCase {

    /// A user-data-unregistered SEI message (payload type 5): a 16-byte UUID,
    /// then `payloadSize - 16` bytes of a readable repeating text. The payload
    /// size uses the standard 0xFF-run escaping; the NAL carries emulation
    /// prevention bytes like every other unit.
    private static func largeSEI(payloadSize: Int) -> Data {
        precondition(payloadSize > 16)
        let text = Array("MAC264-D large-access-unit coverage: readable deterministic filler. ".utf8)
        var payload: [UInt8] = Array("MAC264-D-LARGE-U".utf8)   // the 16-byte UUID
        while payload.count < payloadSize {
            payload.append(contentsOf: text.prefix(payloadSize - payload.count))
        }
        var message: [UInt8] = [5]                              // payload type
        message += [UInt8](repeating: 0xFF, count: payloadSize / 255)
        message += [UInt8(payloadSize % 255)]                   // payload size
        message += payload
        message += [0x80]                                       // rbsp_trailing_bits
        return Data([0, 0, 0, 1]) + Data(escaped([0x06] + message))
    }

    /// Emulation prevention: insert 0x03 so no unit contains a start code inside
    /// itself (the same rule the fixture generator applies).
    private static func escaped(_ bytes: [UInt8]) -> [UInt8] {
        var out: [UInt8] = []
        var zeros = 0
        for byte in bytes {
            if zeros >= 2, byte <= 3 {
                out.append(3)
                zeros = 0
            }
            out.append(byte)
            zeros = byte == 0 ? zeros + 1 : 0
        }
        return out
    }

    /// The clean fixture with the large SEI inserted in front of its first
    /// picture slice. The receiver holds lead-in SEI until the next picture and
    /// keeps it in that picture's sample, so the first access unit grows by the
    /// SEI's size while every picture, parameter set and timeline stays the same.
    private static func streamWithLargeFirstAccessUnit() throws -> Data {
        let base = try fixture("a_idr_start.h264")
        let sei = largeSEI(payloadSize: 8192)
        var index = base.startIndex
        while let start = base.range(of: Data([0, 0, 0, 1]), in: index..<base.endIndex),
              start.upperBound < base.endIndex {
            let nalType = base[start.upperBound] & 0x1F
            if (1...5).contains(nalType) {
                var out = Data(base[base.startIndex..<start.lowerBound])
                out += sei
                out += Data(base[start.lowerBound..<base.endIndex])
                return out
            }
            index = start.upperBound
        }
        preconditionFailure("the clean fixture must contain a picture slice")
    }

    func testMultiKilobyteAccessUnitRecordsAndVerifiesByteExact() throws {
        let data = try Self.streamWithLargeFirstAccessUnit()
        let rate = try VideoRate.parse("30").get()
        let reference = try RecorderStreams.samples(data, rate: "30")
        XCTAssertEqual(reference.count, 48, "the pictures are unchanged by the larger lead-in SEI")
        let firstBytes = try XCTUnwrap(RecorderStreams.bytes(reference[0]))
        XCTAssertGreaterThan(firstBytes.count, 8192,
                             "the first sample must carry the multi-kilobyte access unit")
        var identity = RecordingIdentity()
        for sample in reference {
            XCTAssertTrue(identity.append(sample.sample, sync: sample.isSync))
        }
        try withScratch("large-au") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = StreamRecorder(url: destination, rate: rate)
            try recorder.start()
            try recorder.feed(data)
            guard case .published(let url) = try recorder.finish(timeout: 60) else {
                return XCTFail("a clean large-unit stream must publish")
            }
            XCTAssertEqual(url.path, destination.path)
            let stats = recorder.stats
            XCTAssertEqual(stats.picturesWritten, 48)
            XCTAssertEqual(stats.samplesDroppedForOverflow, 0)
            XCTAssertEqual(stats.samplesTerminalFailure, 0)
            XCTAssertFalse(recorder.lossLatched)
            XCTAssertGreaterThanOrEqual(recorder.pendingHighWater.bytes, firstBytes.count,
                                        "the pending bound held the large sample before append")
            let report = StructuralVerifier.verify(
                file: destination, count: reference.count, bytes: stats.bytesWritten,
                digest: identity.digest, rate: rate)
            XCTAssertTrue(report.passed, report.failureSummary)
            XCTAssertEqual(report.mediaSamples, 48)
            // The diagnostics walk captures the first sample's bytes: the large
            // access unit itself must survive passthrough byte-exact.
            let diagnostics = StructuralVerifier.verify(
                file: destination,
                expectedPTS: reference.map { CMSampleBufferGetPresentationTimeStamp($0.sample) },
                expectedSync: reference.map { $0.isSync },
                expectedBytes: stats.bytesWritten,
                frameDuration: rate.frameDuration)
            XCTAssertTrue(diagnostics.passed, diagnostics.failureSummary)
            XCTAssertEqual(diagnostics.firstSampleBytes, firstBytes,
                           "the large access unit survives passthrough byte-exact")
            XCTAssertEqual(scratchEntries(dir), ["out.mp4"],
                           "no staging, no retention: exactly the destination remains")
        }
    }
}