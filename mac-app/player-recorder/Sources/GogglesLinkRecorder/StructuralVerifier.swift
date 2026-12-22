// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Structural verification of a finished recording for issue #264: the
// independent read-back that gates EVERY publication. The file is walked with
// AVAssetReader's compressed output — no decode, no re-encode — and must account
// for exactly the media samples the writer accepted, in the exact A-clock
// presentation times, with the exact sync flags, the exact media bytes, a valid
// compressed video track and a reader that reaches `.completed`.
//
// In offline MP4 and MOV checks, the reader produced zero-sample buffers
// without a data
// buffer — one leading marker before the first media sample and trailing markers
// after the last (one of them at exactly the asset duration). They are
// identified explicitly here and never counted as media samples; their count is
// reported, never asserted against a fixed number.
import AVFoundation
import CoreMedia
import CryptoKit
import Foundation
import GogglesLinkPlayback

/// Streaming identity includes sample boundaries and sync flags as well as
/// compressed bytes. The digest state has constant size over a long recording.
struct RecordingIdentity {
    private var hasher = SHA256()
    var digest: SHA256.Digest { hasher.finalize() }

    mutating func append(_ sample: CMSampleBuffer, sync: Bool) -> Bool {
        guard let block = CMSampleBufferGetDataBuffer(sample) else { return false }
        let size = CMBlockBufferGetDataLength(block)
        guard size > 0 else { return false }
        var header = (UInt64(size) << 1 | (sync ? 1 : 0)).bigEndian
        withUnsafeBytes(of: &header) { hasher.update(bufferPointer: $0) }

        var offset = 0
        while offset < size {
            var length = 0
            var pointer: UnsafeMutablePointer<Int8>?
            let status = CMBlockBufferGetDataPointer(block, atOffset: offset,
                                                     lengthAtOffsetOut: &length,
                                                     totalLengthOut: nil, dataPointerOut: &pointer)
            guard status == kCMBlockBufferNoErr, let pointer, length > 0,
                  length <= size - offset else { return false }
            hasher.update(bufferPointer: UnsafeRawBufferPointer(start: pointer, count: length))
            offset += length
        }
        return true
    }
}

struct VerificationReport {
    var passed = false
    var mediaSamples = 0
    var markerBuffers = 0
    var markerBytes = 0
    var markerIndices: [Int] = []
    var totalBytes = 0
    var syncSamples = 0
    var firstPTS: CMTime?
    var lastPTS: CMTime?
    var endPTS: CMTime?
    var assetDuration: CMTime?
    var readerCompleted = false
    var codecSubtype: String?
    var width = 0
    var height = 0
    var firstSampleBytes: Data?
    var lastSampleBytes: Data?
    var failureSummary = "verified"
}

enum StructuralVerifier {
    static func verify(file: URL, count: Int, bytes: Int, digest: SHA256.Digest,
                       rate: VideoRate) -> VerificationReport {
        walk(file: file, count: count, bytes: bytes, digest: digest,
             frameDuration: rate.frameDuration, expectedTime: {
                 try? rate.presentationTimeStamp(at: Int64($0)).get()
             })
    }

    // The characterization tests supply their own reference times and sync flags.
    static func verify(file: URL, expectedPTS: [CMTime], expectedSync: [Bool],
                       expectedBytes: Int, frameDuration: CMTime) -> VerificationReport {
        walk(file: file, count: expectedPTS.count, bytes: expectedBytes,
             frameDuration: frameDuration, captureDiagnostics: true,
             expectedTime: { expectedPTS[$0] }, expectedSync: { expectedSync[$0] })
    }

    private static func walk(file: URL, count: Int, bytes: Int, digest: SHA256.Digest? = nil,
                             frameDuration: CMTime, captureDiagnostics: Bool = false,
                             expectedTime: (Int) -> CMTime?, expectedSync: ((Int) -> Bool)? = nil)
        -> VerificationReport {
        var report = VerificationReport()
        func fail(_ message: String) {
            if report.failureSummary == "verified" { report.failureSummary = message }
        }

        // 1. A valid compressed video track: exactly one, AVC, with dimensions.
        let asset = AVURLAsset(url: file)
        let videoTracks = asset.tracks(withMediaType: .video)
        guard videoTracks.count == 1 else {
            fail("expected exactly one video track, found \(videoTracks.count)")
            return report
        }
        let track = videoTracks[0]
        guard let formatDescription = track.formatDescriptions.first else {
            fail("the video track carries no format description")
            return report
        }
        let subtypeValue = CMFormatDescriptionGetMediaSubType(formatDescription as! CMFormatDescription)
        let subtype = fourCC(subtypeValue)
        report.codecSubtype = subtype
        guard subtype == "avc1" || subtype == "avc3" else {
            fail("the track is not compressed H.264 (subtype \(subtype))")
            return report
        }
        let dimensions = CMVideoFormatDescriptionGetDimensions(
            formatDescription as! CMFormatDescription)
        report.width = Int(dimensions.width)
        report.height = Int(dimensions.height)
        guard report.width > 0, report.height > 0 else {
            fail("the track reports invalid dimensions \(report.width)x\(report.height)")
            return report
        }

        // 2. The compressed walk: every buffer classified, reader to .completed.
        let reader: AVAssetReader
        do {
            reader = try AVAssetReader(asset: asset)
        } catch {
            fail("the reader could not open the file: \(error)")
            return report
        }
        let output = AVAssetReaderTrackOutput(track: track, outputSettings: nil)
        guard reader.canAdd(output) else {
            fail("the reader refused the compressed track output")
            return report
        }
        output.alwaysCopiesSampleData = false
        reader.add(output)
        guard reader.startReading() else {
            fail("the reader could not start: \(reader.error.map(String.init(describing:)) ?? "no error")")
            return report
        }
        defer {
            if reader.status == .reading { reader.cancelReading() }
        }
        var observedIdentity = RecordingIdentity()
        var bufferIndex = 0
        while true {
            let more = autoreleasepool { () -> Bool in
                guard let buffer = output.copyNextSampleBuffer() else { return false }
                let sampleCount = CMSampleBufferGetNumSamples(buffer)
                let block = CMSampleBufferGetDataBuffer(buffer)
                let byteCount = block.map { CMBlockBufferGetDataLength($0) } ?? 0
                defer { bufferIndex += 1 }
                if sampleCount == 0 {
                    report.markerBuffers += 1
                    report.markerBytes += byteCount
                    if captureDiagnostics { report.markerIndices.append(bufferIndex) }
                    if byteCount != 0 { fail("a zero-sample marker carried media bytes") }
                    return true
                }
                guard sampleCount == 1, byteCount > 0 else {
                    fail("expected one nonempty media sample per buffer")
                    return false
                }
                let index = report.mediaSamples
                let pts = CMSampleBufferGetPresentationTimeStamp(buffer)
                let duration = CMSampleBufferGetDuration(buffer)
                let sync = !hasNotSyncAttachment(buffer)
                if index < count {
                    if let expected = expectedTime(index), rationalEqual(pts, expected) {
                        // The timestamp matches the selected slot.
                    } else {
                        fail("unexpected presentation time \(pts) at media index \(index)")
                    }
                    if let expectedSync, expectedSync(index) != sync {
                        fail("unexpected sync flag at media index \(index)")
                    }
                }
                if !rationalEqual(duration, frameDuration) {
                    fail("unexpected sample duration \(duration) at media index \(index)")
                }
                if index == 0 {
                    report.firstPTS = pts
                    if captureDiagnostics { report.firstSampleBytes = sampleBytes(of: block) }
                    if !sync || !rationalEqual(pts, .zero) {
                        fail("the recording must start with a sync sample in slot zero")
                    }
                }
                if captureDiagnostics { report.lastSampleBytes = sampleBytes(of: block) }
                if digest != nil, !observedIdentity.append(buffer, sync: sync) {
                    fail("could not read compressed media at index \(index)")
                }
                report.lastPTS = pts
                report.endPTS = CMTimeAdd(pts, duration)
                report.totalBytes += byteCount
                report.mediaSamples += 1
                if sync { report.syncSamples += 1 }
                return true
            }
            if !more { break }
        }
        report.readerCompleted = reader.status == .completed
        if !report.readerCompleted {
            fail("the reader did not complete: status \(reader.status.rawValue)"
                + " (\(reader.error.map(String.init(describing:)) ?? "no error"))")
        }
        if count == 0 || report.mediaSamples != count {
            fail("expected \(count) media samples, the reader returned \(report.mediaSamples)")
        }
        if report.totalBytes != bytes {
            fail("expected \(bytes) media bytes, the file holds \(report.totalBytes)")
        }
        if let digest, observedIdentity.digest != digest {
            fail("compressed sample bytes, boundaries or sync flags differ from the writer input")
        }
        report.assetDuration = asset.duration
        if count > 0, let last = expectedTime(count - 1), let end = report.endPTS {
            let expectedEnd = CMTimeAdd(last, frameDuration)
            if !rationalEqual(end, expectedEnd) || !rationalEqual(asset.duration, expectedEnd) {
                fail("the media and movie must end at the exact selected slot boundary")
            }
        }
        report.passed = report.failureSummary == "verified"
        return report
    }

    // MARK: helpers

    /// Exact rational equality on value/timescale/epoch, overflow-checked; a
    /// non-numeric time never equals anything.
    static func rationalEqual(_ lhs: CMTime, _ rhs: CMTime) -> Bool {
        guard lhs.isValid, rhs.isValid, lhs.isNumeric, rhs.isNumeric,
              lhs.epoch == rhs.epoch else { return false }
        let (left, leftOverflow) = lhs.value.multipliedReportingOverflow(by: Int64(rhs.timescale))
        let (right, rightOverflow) = rhs.value.multipliedReportingOverflow(by: Int64(lhs.timescale))
        if leftOverflow || rightOverflow {
            return lhs.value == rhs.value && lhs.timescale == rhs.timescale
        }
        return left == right
    }

    private static func fourCC(_ value: FourCharCode) -> String {
        let bytes: [UInt8] = [
            UInt8((value >> 24) & 0xFF), UInt8((value >> 16) & 0xFF),
            UInt8((value >> 8) & 0xFF), UInt8(value & 0xFF),
        ]
        return String(bytes: bytes, encoding: .ascii) ?? "?"
    }

    private static func hasNotSyncAttachment(_ sample: CMSampleBuffer) -> Bool {
        guard let attachments = CMSampleBufferGetSampleAttachmentsArray(
            sample, createIfNecessary: false),
            CFArrayGetCount(attachments) > 0,
            let dictionary = unsafeBitCast(
                CFArrayGetValueAtIndex(attachments, 0), to: CFDictionary?.self),
            let flag = CFDictionaryGetValue(
                dictionary,
                Unmanaged.passUnretained(kCMSampleAttachmentKey_NotSync).toOpaque())
        else { return false }
        return unsafeBitCast(flag, to: CFBoolean.self) as! Bool
    }

    private static func sampleBytes(of blockBuffer: CMBlockBuffer?) -> Data? {
        guard let blockBuffer else { return nil }
        let length = CMBlockBufferGetDataLength(blockBuffer)
        var out = Data(count: length)
        let status = out.withUnsafeMutableBytes { raw in
            CMBlockBufferCopyDataBytes(blockBuffer, atOffset: 0, dataLength: length,
                                       destination: raw.baseAddress!)
        }
        return status == kCMBlockBufferNoErr ? out : nil
    }
}
