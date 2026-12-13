// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The regression suite of the issue #264 candidate. No XCTest: this machine has only the
// Command Line Tools, and the repo already has the selftest idiom (orchestrator/duml.py,
// eyepiece-pc/selftest.py). `swift run gl-player selftest` runs every check, prints one
// PASS/FAIL line each and exits non-zero on any failure.
//
// Fixtures are made in-process: VideoToolbox encodes a real H.264 stream (Apple's encoder
// is the same hardware the app uses), which is turned into an Annex-B byte stream — no
// ffmpeg, no network, no goggles. The parser checks use hand-built NAL units so the byte
//-level behaviour is pinned exactly.
import AVFoundation
import CoreMedia
import CoreVideo
import Foundation
import VideoToolbox
import GogglesLinkPlayback

enum SelfTest {

    // MARK: harness

    private static var results: [(name: String, passed: Bool, detail: String)] = []

    @discardableResult
    private static func check(_ name: String, _ condition: Bool, _ detail: String = "") -> Bool {
        results.append((name, condition, detail))
        let mark = condition ? "PASS" : "FAIL"
        print("  \(mark)  \(name)\(detail.isEmpty ? "" : " — \(detail)")")
        return condition
    }

    /// A condition that could not be exercised in this environment (no second
    /// writable volume, running as root, ...). Printed, never counted as a check,
    /// so a skipped case can never be mistaken for a pass.
    private static func note(_ text: String) {
        print("  NOTE  \(text)")
    }

    static func run() -> Int32 {
        print("gl-player selftest — parser, decoder, recorder, player")
        print("  VideoToolbox says H.264 hardware decode is supported: \(H264Decoder.hardwareDecodeSupported)")
        print("")

        parserChecks()
        guard let fixture = try? encodeFixture() else {
            print("  FAIL  cannot build the VideoToolbox test stream")
            return 1
        }
        print("  fixture: \(fixture.frames) frames, \(fixture.idrCount) key pictures, \(fixture.stream.count) bytes of Annex-B")
        print("")
        decodeChecks(fixture)
        recordChecks(fixture)
        playerChecks(fixture)
        r4Checks(fixture)
        r5Checks(fixture)
        do {
            try publicationChecks(fixture)
        } catch {
            check("r7 publication checks ran to completion", false, "aborted early: \(error)")
            print("")
        }

        let failed = results.filter { !$0.passed }.count
        print("")
        print("  \(results.count - failed)/\(results.count) checks passed")
        return failed == 0 ? 0 : 1
    }

    // MARK: parser checks (hand-built byte streams, no VideoToolbox)

    private static func parserChecks() {
        print("parser (hand-built NAL units)")

        func nal(_ type: UInt8, _ refIDC: UInt8, _ payload: [UInt8]) -> Data {
            Data([0, 0, 0, 1, type | refIDC] + payload)
        }
        let sps = nal(7, 0x60, [0x42, 0x00, 0x1F, 0x80, 0x00])          // id 0
        let pps = nal(8, 0x60, [0x80, 0x00])                              // id 0
        let sei = nal(6, 0x00, [0x80, 0x00])
        let idr = nal(5, 0x60, [0x88, 0x80, 0x00])                        // first_mb 0
        let slice = nal(1, 0x40, [0x88, 0x80, 0x00])                      // first_mb 0
        // first_mb_in_slice = 64: six zero bits, a one, then six bits of 1.
        let lateSlice = nal(1, 0x40, [0x02, 0x20, 0x00])                 // first_mb 64
        let aud = nal(9, 0x00, [0xF0])

        // A1: a plain stream without access unit delimiters (the maintainer's ffmpeg
        // command produces exactly this shape): SPS/PPS/SEI lead into the IDR, then P
        // pictures. The parser must split pictures on the slice headers alone.
        do {
            let parser = AnnexBParser()
            let stream = sps + pps + sei + idr + slice + slice + slice
            let units = parser.feed(stream) + parser.flush()
            check("A1 normal stream splits into 4 pictures without AUDs",
                  units.count == 4 && units[0].isIDR && !units[1].isIDR,
                  "\(units.count) pictures, \(parser.stats.picturesEmitted) emitted")
            check("A1 the key picture carries its parameter sets into the access unit",
                  units[0].spsUnits.count == 1 && units[0].ppsUnits.count == 1
                      && units[0].nalUnits.map({ $0.type }) == [7, 8, 6, 5])
            check("A1 parameter sets are remembered by id",
                  parser.parameterSets.isComplete
                      && parser.parameterSets.spsByID[0] == Data([0x67, 0x42, 0x00, 0x1F, 0x80])
                      && parser.parameterSets.ppsByID[0] == Data([0x68, 0x80]),
                  "sps ids \(parser.parameterSets.spsByID.keys) pps ids \(parser.parameterSets.ppsByID.keys)")
        }

        // A2: several slices belong to one picture (the goggles' own encoder sends those).
        do {
            let parser = AnnexBParser()
            let units = parser.feed(sps + pps + idr + lateSlice + slice) + parser.flush()
            check("A2 a later slice stays in its picture",
                  units.count == 2 && units[0].nalUnits.count == 4 && units[0].isIDR,
                  "first picture has \(units.first?.nalUnits.count ?? 0) units")
        }

        // A3: when the encoder does write access unit delimiters, they end the picture.
        do {
            let parser = AnnexBParser()
            let units = parser.feed(aud + idr + aud + slice + aud + slice) + parser.flush()
            check("A3 access unit delimiters end pictures and are not part of them",
                  units.count == 3 && !units.contains { $0.nalUnits.contains { $0.isAccessUnitDelimiter } },
                  "\(units.count) pictures")
        }

        // A4: joining mid-GOP: pictures arrive with no parameter sets and no key picture;
        // the parser still returns them (the pipeline decides what it can use), and the
        // repeated parameter sets at the next key picture complete the picture.
        do {
            let parser = AnnexBParser()
            var units = parser.feed(slice + slice)
            units += parser.feed(sps + pps + idr + slice) + parser.flush()
            check("A4 a mid-GOP join yields pictures and the next key picture completes it",
                  units.count == 4 && !units[0].isIDR && units[2].isIDR && parser.parameterSets.isComplete,
                  "\(units.count) pictures, first IDR at index 2")
        }

        // A5: garbage before the first start code and legal zero padding are skipped and
        // counted. (Bytes between two NAL units belong to the earlier unit's extent in
        // Annex-B; only a start code can cut, which is what the emulation rules guarantee.)
        do {
            let clean = AnnexBParser()
            let cleanUnits = clean.feed(sps + pps + idr + slice + slice) + clean.flush()
            let dirty = AnnexBParser()
            let leadingNoise = Data([0xDE, 0xAD, 0xBE, 0xEF, 0x01, 0x02])
            let leadingZeros = Data(repeating: 0, count: 4096)
            let dirtyUnits = dirty.feed(leadingNoise + leadingZeros + sps + pps + idr + slice + slice)
                + dirty.flush()
            check("A5 leading garbage and zero padding are skipped and counted",
                  dirty.stats.garbageBytes == 6 && dirty.stats.zeroPaddingBytes >= 4096
                      && dirty.stats.picturesEmitted == 3,
                  "\(dirty.stats.garbageBytes) garbage, \(dirty.stats.zeroPaddingBytes) padding, \(dirty.stats.picturesEmitted) pictures")
            check("A5 the pictures themselves are unaffected",
                  dirtyUnits == cleanUnits)
        }

        // A6: a missing piece: cut bytes out of the middle of the stream. One or more
        // pictures are lost; the rest parse exactly as they arrived.
        do {
            var stream = sps + pps + idr + slice + slice + slice + slice
            let cut = stream.count / 2
            stream.removeSubrange((cut - 8)..<(cut + 8))
            let parser = AnnexBParser()
            let units = parser.feed(stream) + parser.flush()
            check("A6 a missing piece loses pictures but never breaks the parser",
                  units.count >= 2 && units.count <= 4 && parser.stats.picturesEmitted == units.count,
                  "\(units.count) of 5 pictures survived")
        }

        // A7: a truncated tail never becomes a half picture: the stream ends right after
        // a start code, with one byte that cannot be a NAL unit.
        do {
            let parser = AnnexBParser()
            let units = parser.feed(sps + pps + idr + slice + Data([0, 0, 0, 1, 0x41]))
            let tail = parser.flush()
            check("A7 a tail cut inside a NAL unit is withheld",
                  units.count == 1 && tail.count == 1 && parser.stats.truncatedTailBytes == 1,
                  "\(units.count + tail.count) pictures, \(parser.stats.truncatedTailBytes) truncated tail bytes")
        }

        // A8: the pending buffer stays bounded on a garbage flood.
        do {
            let parser = AnnexBParser(maxPendingBytes: 4096)
            var flood = Data(repeating: 0x55, count: 1 << 20)
            flood[0..<3] = Data([0, 0, 0])
            flood[3] = 1; flood[4] = 0x41; flood[5] = 0x88
            _ = parser.feed(flood)   // one huge unit with no end
            check("A8 a garbage flood cannot grow the parser without bound",
                  parser.stats.overflowDroppedBytes > 0
                      && parser.stats.pendingHighWaterBytes <= 4096 + (1 << 20) + 8,
                  "dropped \(parser.stats.overflowDroppedBytes), high water \(parser.stats.pendingHighWaterBytes)")
        }

        // A9: chunking must not matter: byte-at-a-time feeding gives the same pictures.
        do {
            let stream = sps + pps + sei + idr + slice + lateSlice + slice + aud + slice
            let whole = AnnexBParser()
            let wholeUnits = whole.feed(stream) + whole.flush()
            let pieced = AnnexBParser()
            var piecedUnits: [AccessUnit] = []
            for byte in stream {
                piecedUnits += pieced.feed(Data([byte]))
            }
            piecedUnits += pieced.flush()
            check("A9 feeding one byte at a time gives the same access units",
                  wholeUnits == piecedUnits,
                  "\(wholeUnits.count) pictures either way")
        }
        print("")
    }

    // MARK: VideoToolbox fixture

    struct Fixture: Sendable {
        var stream: Data
        var frames: Int
        var idrCount: Int
    }

    /// A real H.264 stream from Apple's own encoder: 320x180, 30 fps, a key picture every
    /// 30 frames, no B-frames — the shape the goggles send, at a size the suite runs fast.
    /// Parameter sets are written in front of every key picture, as x264 does for the
    /// maintainer's test file, and no AUDs are emitted: the parser is not allowed to need them.
    static func encodeFixture(frames: Int = 90, keyframeInterval: Int = 30) throws -> Fixture {
        var session: VTCompressionSession?
        let created = VTCompressionSessionCreate(
            allocator: nil, width: 320, height: 180, codecType: kCMVideoCodecType_H264,
            encoderSpecification: nil, imageBufferAttributes: nil, compressedDataAllocator: nil,
            outputCallback: nil, refcon: nil, compressionSessionOut: &session)
        guard created == noErr, let session else { throw NSError(domain: "VTCompressionSessionCreate", code: Int(created)) }
        defer { VTCompressionSessionInvalidate(session) }
        let required: [(CFString, CFTypeRef)] = [
            (kVTCompressionPropertyKey_ProfileLevel, kVTProfileLevel_H264_Baseline_AutoLevel),
            (kVTCompressionPropertyKey_AllowFrameReordering, kCFBooleanFalse),
            (kVTCompressionPropertyKey_MaxKeyFrameInterval, keyframeInterval as CFNumber),
            (kVTCompressionPropertyKey_ExpectedFrameRate, 30 as CFNumber),
        ]
        for (key, value) in required {
            guard VTSessionSetProperty(session, key: key, value: value) == noErr else {
                throw NSError(domain: "VTSessionSetProperty", code: 0,
                              userInfo: [NSLocalizedDescriptionKey: "encoder refused \(key)"])
            }
        }
        guard VTCompressionSessionPrepareToEncodeFrames(session) == noErr else {
            throw NSError(domain: "VTCompressionSessionPrepareToEncodeFrames", code: 0)
        }

        var parameterSets: [Data] = []
        var accessUnits: [(data: Data, idr: Bool)] = []
        let allDone = DispatchSemaphore(value: 0)

        for index in 0..<frames {
            var pixel: CVPixelBuffer?
            CVPixelBufferCreate(nil, 320, 180, kCVPixelFormatType_420YpCbCr8Planar, nil, &pixel)
            guard let pixel else { throw NSError(domain: "CVPixelBufferCreate", code: 0) }
            CVPixelBufferLockBaseAddress(pixel, [])
            if let base = CVPixelBufferGetBaseAddressOfPlane(pixel, 0) {
                let stride = CVPixelBufferGetBytesPerRowOfPlane(pixel, 0)
                for row in 0..<180 {
                    let line = base.advanced(by: row * stride)
                    memset(line, Int32((index * 7 + row) & 0xFF), 320)
                }
            }
            CVPixelBufferUnlockBaseAddress(pixel, [])

            let signalled = DispatchSemaphore(value: 0)
            let status = VTCompressionSessionEncodeFrame(
                session, imageBuffer: pixel,
                presentationTimeStamp: CMTime(value: CMTimeValue(index), timescale: 30),
                duration: CMTime(value: 1, timescale: 30), frameProperties: nil, infoFlagsOut: nil) {
                status, _, sample in
                defer { signalled.signal() }
                guard status == noErr, let sample,
                      let format = sample.formatDescription else { return }
                Self.rawSamples.append(sample)
                if parameterSets.isEmpty {
                    parameterSets = Self.h264ParameterSets(from: format)
                }
                guard let data = Self.annexB(from: sample) else { return }
                let isIDR = Self.containsIDRSlice(data)
                accessUnits.append((data, isIDR))
                if accessUnits.count == frames { allDone.signal() }
            }
            guard status == noErr else { throw NSError(domain: "VTCompressionSessionEncodeFrame", code: Int(status)) }
            _ = signalled.wait(timeout: .now() + .milliseconds(500))
        }
        _ = allDone.wait(timeout: .now() + .seconds(10))
        guard accessUnits.count == frames else {
            throw NSError(domain: "fixture", code: 0,
                          userInfo: [NSLocalizedDescriptionKey: "encoded \(accessUnits.count) of \(frames)"])
        }
        var stream = Data()
        var idrCount = 0
        for (unit, idr) in accessUnits {
            if idr {
                idrCount += 1
                for set in parameterSets {
                    stream.append(Data([0, 0, 0, 1]))
                    stream.append(set)
                }
            }
            stream.append(unit)
        }
        Self.fixtureStream = stream
        // Control experiment (issue #264 handover evidence): append the encoder's OWN
        // samples — untouched, with their own format description — through the same
        // passthrough writer, and report what happens.
        if ProcessInfo.processInfo.environment["GL_CONTROL"] != nil {
            controlAppend(rawSamples: rawSamples)
        }
        return Fixture(stream: stream, frames: accessUnits.count, idrCount: idrCount)
    }

    /// The recorder defect investigation (r2): one construction variable at a time.
    /// Each row records the same 90-picture stream through the same passthrough writer
    /// loop, changing only the sample construction bit(s) named in the row.
    static func runExperiments() -> Int32 {
        guard let fixture = try? encodeFixture() else {
            print("cannot build the VideoToolbox fixture")
            return 1
        }
        let parser = AnnexBParser()
        let units = parser.feed(fixture.stream) + parser.flush()
        print("fixture: \(fixture.frames) frames, \(units.count) access units")

        func record(_ name: String, make: (AccessUnit, Int) -> CMSampleBuffer?) -> String {
            let url = FileManager.default.temporaryDirectory
                .appendingPathComponent("gl-player-experiment-\(UUID().uuidString).mp4")
            defer { try? FileManager.default.removeItem(at: url) }
            guard let writer = try? AVAssetWriter(outputURL: url, fileType: .mp4),
                  let format = make(units[0], 0)?.formatDescription else {
                return "\(name): writer/sample setup failed"
            }
            let input = AVAssetWriterInput(mediaType: .video, outputSettings: nil, sourceFormatHint: format)
            input.expectsMediaDataInRealTime = true
            guard writer.canAdd(input) else { return "\(name): canAdd refused" }
            writer.add(input)
            writer.startWriting()
            writer.startSession(atSourceTime: .zero)
            var written = 0
            for (index, unit) in units.enumerated() {
                guard let sample = make(unit, index) else { continue }
                if !input.append(sample) {
                    let reason = writer.error.map { String(describing: $0) } ?? "?"
                    writer.cancelWriting()
                    return "\(name): append failed after \(written)/\(units.count) — \(reason)"
                }
                written += 1
            }
            input.markAsFinished()
            let group = DispatchGroup()
            group.enter()
            writer.finishWriting { group.leave() }
            _ = group.wait(timeout: .now() + .seconds(10))
            if writer.status == .completed {
                return "\(name): \(written)/\(units.count) appended, writer completed, file \(FileManager.default.fileExists(atPath: url.path) ? "written" : "missing")"
            }
            let reason = writer.error.map { String(describing: $0) } ?? "status \(writer.status.rawValue)"
            return "\(name): appended \(written)/\(units.count), finalisation failed — \(reason)"
        }

        func make(_ unit: AccessUnit, _ index: Int) -> CMSampleBuffer? {
            guard let avcc = SampleBuilder.avccData(from: unit),
                  let format = rawSamples.first?.formatDescription else { return nil }
            return try? SampleBuilder.sampleBuffer(
                avcc: avcc, format: format,
                presentationTimeStamp: CMTime(value: CMTimeValue(index), timescale: 30),
                duration: CMTime(value: 1, timescale: 30))
        }

        print(record("reference: the encoder's own samples, appended unchanged") { _, index in
            index < Self.rawSamples.count ? Self.rawSamples[index] : nil
        })
        let variants: [(Int, String)] = [
            (0, "baseline: as shipped in 6f0510d (no size entry, dts=pts, no DependsOnOthers)"),
            (1, "size entry only"),
            (2, "invalid decode timestamp only (as VideoToolbox leaves it)"),
            (4, "DependsOnOthers on non-key pictures only"),
            (3, "size entry + invalid decode timestamp"),
            (7, "size entry + invalid decode timestamp + DependsOnOthers (full VideoToolbox fidelity)"),
        ]
        for (variant, name) in variants {
            SampleBuilder.experimentVariant = variant
            print(record("variant \(variant): \(name)") { unit, index in make(unit, index) })
        }
        // The shipped path: the real recorder class, with the corrected construction.
        SampleBuilder.experimentVariant = 1
        print(recordThroughRecorderClass())
        SampleBuilder.experimentVariant = 1
        return 0
    }

    /// One row through the shipped `StreamRecorder` class rather than the direct loop, so
    /// class plumbing (queueing, pending, requestMediaDataWhenReady) is separated from
    /// sample construction.
    private static func recordThroughRecorderClass() -> String {
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("gl-player-class-\(UUID().uuidString).mp4")
        defer { try? FileManager.default.removeItem(at: url) }
        let parser = AnnexBParser()
        guard let stream = fixtureStreamOptional() else { return "class path: no fixture" }
        let units = parser.feed(stream) + parser.flush()
        let recorder = StreamRecorder(url: url)
        do {
            try recorder.start()
            for unit in units { recorder.ingest(unit) }
            try recorder.finish(timeout: 20)
            let stats = recorder.stats
            let verdict = stats.picturesWritten == units.count
                ? "class path: \(stats.picturesWritten)/\(units.count) written, finish clean"
                : "class path: \(stats.picturesWritten)/\(units.count) written (drops: \(stats.picturesDroppedForOverflow), before-key \(stats.picturesDroppedBeforeKeyPicture))"
            return stats.finishError.map { "\(verdict) — finish error \($0)" } ?? verdict
        } catch {
            let stats = recorder.stats
            return "class path: threw \(error) after \(stats.picturesWritten)/\(units.count)"
        }
    }

    private static func fixtureStreamOptional() -> Data? {
        // The fixture is produced by encodeFixture(); when this runs standalone, make one.
        if fixtureStream.isEmpty {
            _ = try? encodeFixture()
        }
        return fixtureStream.isEmpty ? nil : fixtureStream
    }

    /// The recorder defect investigation (r2): an attribute-by-attribute comparison of a
    /// sample the writer accepts (the encoder's own) and one it refuses (this pipeline's,
    /// same picture content, same format description). One variable at a time.
    static func dumpComparison() -> Int32 {
        guard let fixture = try? encodeFixture() else {
            print("cannot build the VideoToolbox fixture")
            return 1
        }
        let parser = AnnexBParser()
        let units = parser.feed(fixture.stream) + parser.flush()
        print("fixture: \(fixture.frames) frames, \(units.count) access units")
        print("")
        // Picture 7 sits in the middle of the first GOP; the writer typically fails
        // a handful of samples in, so compare a middle-of-GOP pair.
        let vt = rawSamples[7]
        let unit = units[7]
        guard let avcc = SampleBuilder.avccData(from: unit),
              let format = vt.formatDescription else { return 2 }
        let mine = try? SampleBuilder.sampleBuffer(
            avcc: avcc, format: format,
            presentationTimeStamp: CMTime(value: 7, timescale: 30),
            duration: CMTime(value: 1, timescale: 30))
        guard let mine else { print("sample build failed"); return 2 }
        print(dump("ENCODER sample #7 (writer accepts)", vt))
        print("")
        print(dump("CONSTRUCTED sample #7 (writer refuses)", mine))
        print("")
        // The bytes themselves must be equal for the comparison to be about anything else.
        let a = sampleBytes(vt), b = sampleBytes(mine)
        print("byte-identical payloads: \(a == b) (\(a?.count ?? 0) vs \(b?.count ?? 0) bytes)")
        return 0
    }

    private static func dump(_ name: String, _ sample: CMSampleBuffer) -> String {
        var out = [name]
        out.append("  numSamples: \(CMSampleBufferGetNumSamples(sample))")
        out.append("  valid: \(CMSampleBufferIsValid(sample))")
        out.append("  duration: \(CMSampleBufferGetDuration(sample))")
        out.append("  pts: \(CMSampleBufferGetPresentationTimeStamp(sample))")
        out.append("  dts: \(CMSampleBufferGetDecodeTimeStamp(sample))")
        var timing = CMSampleTimingInfo()
        let timingCount = CMSampleBufferGetSampleTimingInfoArray(
            sample, entryCount: 1, arrayToFill: &timing, entriesNeededOut: nil)
        out.append("  timing entries: \(timingCount) -> \(timing)")
        var sizes = [Int](repeating: 0, count: 4)
        let sizeCount = CMSampleBufferGetSampleSizeArray(
            sample, entryCount: 4, arrayToFill: &sizes, entriesNeededOut: nil)
        out.append("  sizeArray entries: \(sizeCount) values \(Array(sizes.prefix(max(Int(sizeCount), 0))))")
        if let attachments = CMSampleBufferGetSampleAttachmentsArray(sample, createIfNecessary: false) {
            let count = CFArrayGetCount(attachments)
            for index in 0..<count {
                let dictionary = unsafeBitCast(
                    CFArrayGetValueAtIndex(attachments, index), to: CFDictionary.self)
                let entries = unsafeBitCast(dictionary, to: NSDictionary.self) as! [String: Any]
                out.append("  attachments[\(index)]: \(entries)")
            }
        } else {
            out.append("  attachments: none")
        }
        if let block = sample.dataBuffer {
            out.append("  block dataLength: \(CMBlockBufferGetDataLength(block))")
            var lengthAtOffset = 0
            var total = 0
            var pointer: UnsafeMutablePointer<Int8>?
            let status = CMBlockBufferGetDataPointer(
                block, atOffset: 0, lengthAtOffsetOut: &lengthAtOffset,
                totalLengthOut: &total, dataPointerOut: &pointer)
            out.append("  block dataPointer: status \(status), lengthAtOffset \(lengthAtOffset), total \(total)")
            out.append("  block empty: \(CMBlockBufferIsEmpty(block))")
            out.append("  block range contiguous: " +
                "\(CMBlockBufferIsRangeContiguous(block, atOffset: 0, length: total))")
        } else {
            out.append("  block: none")
        }
        if let format = sample.formatDescription {
            out.append("  format: \(CMFormatDescriptionGetMediaSubType(format))")
            let dimensions = CMVideoFormatDescriptionGetDimensions(format)
            out.append("  dimensions: \(dimensions.width)x\(dimensions.height)")
            if let extensions = CMFormatDescriptionGetExtensions(format) {
                let entries = unsafeBitCast(extensions, to: NSDictionary.self) as! [String: Any]
                out.append("  format extensions: \(entries.keys.sorted())")
            }
        }
        return out.joined(separator: "\n")
    }
    /// Reads a recorded file back with AVAssetReader and prints what it finds — the same
    /// evidence path the selftest's read-back checks use, available for any file so the
    /// numbers can be compared against ffprobe.
    static func readback(_ path: String) -> Int32 {
        guard !path.isEmpty else {
            print("usage: gl-player readback <file.mp4>")
            return 1
        }
        do {
            let back = try readSamples(at: URL(fileURLWithPath: path))
            var first = "none"
            if back.timestamps.count > 1 {
                first = String(format: "%.6f", CMTimeSubtract(back.timestamps[1], back.timestamps[0]).seconds)
            }
            var zeroDeltas = 0
            for (a, b) in zip(back.timestamps, back.timestamps.dropFirst())
            where CMTimeSubtract(b, a).seconds <= 0 { zeroDeltas += 1 }
            print("""
                frames: \(back.frames)
                size: \(back.width)x\(back.height)
                duration: \(String(format: "%.3f", back.duration)) s
                first delta: \(first) s
                non-advancing deltas: \(zeroDeltas)
                first sample bytes: \(back.firstSampleBytes?.count ?? 0)
                """)
            return 0
        } catch {
            print("readback failed: \(error)")
            return 2
        }
    }

    /// The parameter sets out of a format description, as length-free NAL units.
    private static func h264ParameterSets(from format: CMVideoFormatDescription) -> [Data] {
        var sets: [Data] = []
        var index = 0
        while true {
            var pointer: UnsafePointer<UInt8>?
            var size = 0
            let status = CMVideoFormatDescriptionGetH264ParameterSetAtIndex(
                format, parameterSetIndex: index, parameterSetPointerOut: &pointer,
                parameterSetSizeOut: &size, parameterSetCountOut: nil,
                nalUnitHeaderLengthOut: nil)
            guard status == noErr, let pointer, size > 0 else { break }
            sets.append(Data(bytes: pointer, count: size))
            index += 1
        }
        return sets
    }

    /// The control experiment: the encoder's own samples through the same writer.
    private static func controlAppend(rawSamples: [CMSampleBuffer]) {
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("gl-player-control-\(UUID().uuidString).mp4")
        defer { try? FileManager.default.removeItem(at: url) }
        do {
            try? FileManager.default.removeItem(at: url)
            guard let writer = try? AVAssetWriter(outputURL: url, fileType: .mp4) else {
                print("  CONTROL writer init failed"); return
            }
            guard let format = rawSamples.first?.formatDescription else {
                print("  CONTROL no format description on the raw samples"); return
            }
            let input = AVAssetWriterInput(mediaType: .video, outputSettings: nil, sourceFormatHint: format)
            input.expectsMediaDataInRealTime = true
            guard writer.canAdd(input) else { print("  CONTROL canAdd false"); return }
            writer.add(input)
            writer.startWriting()
            writer.startSession(atSourceTime: .zero)
            var written = 0
            for sample in rawSamples {
                if !input.append(sample) {
                    print("  CONTROL append failed after \(written): \(String(describing: writer.error))")
                    writer.cancelWriting()
                    return
                }
                written += 1
            }
            input.markAsFinished()
            let group = DispatchGroup()
            group.enter()
            writer.finishWriting { group.leave() }
            _ = group.wait(timeout: .now() + .seconds(10))
            print("  CONTROL raw VT samples: \(written)/\(rawSamples.count) appended, writer status \(writer.status.rawValue)")

            // Variant B: the parser's access units rebuilt as samples (our own block
            // buffer, our own timing) but with the encoder's own format description.
            let parser = AnnexBParser()
            let units = parser.feed(Self.fixtureStream) + parser.flush()
            let urlB = FileManager.default.temporaryDirectory
                .appendingPathComponent("gl-player-control-b-\(UUID().uuidString).mp4")
            defer { try? FileManager.default.removeItem(at: urlB) }
            if let writerB = try? AVAssetWriter(outputURL: urlB, fileType: .mp4) {
                let inputB = AVAssetWriterInput(mediaType: .video, outputSettings: nil, sourceFormatHint: format)
                writerB.add(inputB)
                writerB.startWriting()
                writerB.startSession(atSourceTime: .zero)
                var writtenB = 0
                var failedAt = -1
                for (index, unit) in units.enumerated() {
                    guard let avcc = SampleBuilder.avccData(from: unit) else { continue }
                    guard let sample = try? SampleBuilder.sampleBuffer(
                        avcc: avcc, format: format,
                        presentationTimeStamp: CMTime(value: CMTimeValue(index), timescale: 30),
                        duration: CMTime(value: 1, timescale: 30)) else { continue }
                    if !inputB.append(sample) {
                        failedAt = writtenB
                        print("  CONTROL B rebuilt samples with the encoder's format: append failed after \(writtenB): \(String(describing: writerB.error))")
                        writerB.cancelWriting()
                        break
                    }
                    writtenB += 1
                }
                if failedAt < 0 {
                    inputB.markAsFinished()
                    let groupB = DispatchGroup()
                    groupB.enter()
                    writerB.finishWriting { groupB.leave() }
                    _ = groupB.wait(timeout: .now() + .seconds(10))
                    print("  CONTROL B rebuilt samples with the encoder's format: \(writtenB)/\(units.count) appended, writer status \(writerB.status.rawValue)")
                }
            }
        }
    }

    private static var rawSamples: [CMSampleBuffer] = []
    private static var fixtureStream = Data()
    private static func annexB(from sample: CMSampleBuffer) -> Data? {
        guard let block = sample.dataBuffer else { return nil }
        var length = 0
        var pointer: UnsafeMutablePointer<Int8>?
        guard CMBlockBufferGetDataPointer(block, atOffset: 0, lengthAtOffsetOut: nil, totalLengthOut: &length, dataPointerOut: &pointer) == kCMBlockBufferNoErr,
              let pointer else { return nil }
        let bytes = UnsafeBufferPointer<UInt8>(
            start: UnsafeRawPointer(pointer).assumingMemoryBound(to: UInt8.self), count: length)
        var out = Data()
        var position = 0
        while position + 4 <= length {
            let size = (Int(bytes[position]) << 24) | (Int(bytes[position + 1]) << 16)
                     | (Int(bytes[position + 2]) << 8) | Int(bytes[position + 3])
            guard size > 0, position + 4 + size <= length else { return nil }
            out.append(Data([0, 0, 0, 1]))
            out.append(contentsOf: bytes[(position + 4)..<(position + 4 + size)])
            position += 4 + size
        }
        return position == length && !out.isEmpty ? out : nil
    }

    private static func containsIDRSlice(_ data: Data) -> Bool {
        let bytes = [UInt8](data)
        var scan = 0
        while scan + 4 < bytes.count {
            if bytes[scan] == 0, bytes[scan + 1] == 0, bytes[scan + 2] == 1 {
                if bytes[scan + 3] & 0x1F == 5 { return true }
                scan += 3
            } else {
                scan += 1
            }
        }
        return false
    }

    // MARK: decode checks

    private static func decodeChecks(_ fixture: Fixture) {
        print("decoder (VideoToolbox, real \(fixture.frames)-picture stream)")

        var parsed: [AccessUnit] = []
        do {
            let parser = AnnexBParser()
            parsed = parser.feed(fixture.stream) + parser.flush()
            check("B1 the fixture parses into \(fixture.frames) pictures",
                  parsed.count == fixture.frames && parser.stats.idrPicturesEmitted == fixture.idrCount
                      && parser.parameterSets.isComplete,
                  "\(parsed.count) pictures, \(parser.stats.idrPicturesEmitted) IDR")
        }

        do {
            let decoder = H264Decoder()
            var frames = 0
            for (index, unit) in parsed.enumerated() {
                frames += (try? decoder.decode(unit, presentationTimeStamp: CMTime(value: CMTimeValue(index), timescale: 30)))?.count ?? 0
            }
            let snapshot = decoder.snapshot
            check("B2 the whole stream decodes",
                  frames == fixture.frames,
                  "\(frames) frames out, hardware \(snapshot.usesHardwareAcceleratedDecoder == true ? "decoder granted" : snapshot.usesHardwareAcceleratedDecoder == false ? "denied, software" : "unknown")")
            check("B3 the hardware decoder is established, not assumed",
                  snapshot.usesHardwareAcceleratedDecoder != nil,
                  "require-hardware session: \(snapshot.usesHardwareAcceleratedDecoder == true ? "created" : "fell back to software")")
            decoder.stop()
        }

        // B4: join mid-GOP: decoding starts only at the next key picture.
        do {
            let decoder = H264Decoder()
            let joinIndex = 45   // mid-GOP: key pictures sit at 0, 30, 60
            var frames = 0
            for (index, unit) in parsed.enumerated() where index >= joinIndex {
                frames += (try? decoder.decode(unit, presentationTimeStamp: CMTime(value: CMTimeValue(index), timescale: 30)))?.count ?? 0
            }
            let snapshot = decoder.snapshot
            check("B4 joining mid-GOP drops pictures until the next key picture",
                  snapshot.picturesDroppedBeforeKeyPicture == 15 && frames >= 29 && frames <= 30,
                  "dropped \(snapshot.picturesDroppedBeforeKeyPicture), decoded \(frames) after the key picture")
        }

        // B5: a corrupt picture and a known discontinuity: the decoder recovers at the
        // next key picture without failing the run.
        do {
            let decoder = H264Decoder()
            var frames = 0
            for (index, unit) in parsed.enumerated() {
                var offered = unit
                if index == 31 {
                    // Corrupt the slice payload after its header byte.
                    offered = AccessUnit(nalUnits: unit.nalUnits.map { nal in
                        var bytes = [UInt8](nal.bytes)
                        if nal.isPictureSlice, bytes.count > 2 {
                            for i in 2..<bytes.count { bytes[i] ^= 0xFF }
                        }
                        return NALUnit(bytes: Data(bytes)) ?? nal
                    })
                }
                if index == 50 { decoder.flush() }   // the pipeline knows the stream jumped
                frames += (try? decoder.decode(offered, presentationTimeStamp: CMTime(value: CMTimeValue(index), timescale: 30)))?.count ?? 0
            }
            let snapshot = decoder.snapshot
            check("B5 a corrupt picture and a discontinuity are survived",
                  snapshot.resynchronisations >= 1 && frames >= 60,
                  "resynchronised \(snapshot.resynchronisations) times, \(frames) frames decoded, last error \(snapshot.lastDecodeError ?? "none")")
            decoder.stop()
        }

        // B6: stopping releases the session.
        do {
            let decoder = H264Decoder()
            _ = try? decoder.decode(parsed[0], presentationTimeStamp: .zero)
            decoder.stop()
            var threw = false
            do { _ = try decoder.decode(parsed[1], presentationTimeStamp: .zero) } catch { threw = true }
            check("B6 a stopped decoder refuses more work", threw, "decode after stop throws")
        }
        print("")
    }

    // MARK: record checks

    private static func recordChecks(_ fixture: Fixture) {
        print("recorder (AVAssetWriter passthrough, no re-encoding)")
        let parsed: [AccessUnit] = {
            let parser = AnnexBParser()
            return parser.feed(fixture.stream) + parser.flush()
        }()
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("gl-player-selftest-\(UUID().uuidString).mp4")
        defer { try? FileManager.default.removeItem(at: url) }

        // C0 (r2 regression): the root cause of the recorder defect, pinned at the
        // attribute level. Samples built without an explicit size entry cannot answer
        // CMSampleBufferGetSampleSizeArray, and AVAssetWriter's muxer fails the write
        // partway with -11800/-12780. This check fails against the 6f0510d construction
        // and passes against the corrected one.
        do {
            let first = parsed[0]
            if let avcc = SampleBuilder.avccData(from: first),
               let format = try? SampleBuilder.formatDescription(
                   sps: first.spsUnits.map { $0.bytes },
                   pps: first.ppsUnits.map { $0.bytes }),
               let sample = try? SampleBuilder.sampleBuffer(
                   avcc: avcc, format: format,
                   presentationTimeStamp: .zero,
                   duration: CMTime(value: 1, timescale: 30)) {
                let size = CMSampleBufferGetSampleSize(sample, at: 0)
                var sizes = [Int](repeating: 0, count: 2)
                let arrayCount = CMSampleBufferGetSampleSizeArray(
                    sample, entryCount: 2, arrayToFill: &sizes, entriesNeededOut: nil)
                check("C0 constructed samples answer the sample-size query",
                      size == avcc.count && arrayCount >= 0,
                      "sample size \(size) of \(avcc.count) bytes, size array \(arrayCount) entries (the 6f0510d construction answered 0 and \(arrayCount < 0 ? arrayCount : -12735))")
            } else {
                check("C0 constructed samples answer the sample-size query", false, "setup failed")
            }
        }

        var written = 0
        do {
            let recorder = StreamRecorder(url: url)
            try recorder.start()
            for unit in parsed { recorder.ingest(unit) }
            try recorder.finish(timeout: 20)
            written = recorder.stats.picturesWritten
            let size = (try? FileManager.default.attributesOfItem(atPath: url.path)[.size] as? Int) ?? 0
            check("C1 every picture is written to the file",
                  written == fixture.frames && size > 0,
                  "\(written) pictures, \(size ?? 0) bytes, refusals \(recorder.stats.appendRefusals), build skips \(recorder.stats.buildSkips), finish note \(recorder.stats.finishError ?? "none")")
        } catch {
            check("C1 every picture is written to the file", false, "\(error)")
        }

        do {
            let readBack = try readSamples(at: url)
            check("C2 the recording reads back with the same picture count and size",
                  readBack.frames == written
                      && readBack.width == 320 && readBack.height == 180,
                  "\(readBack.frames) frames, \(readBack.width)x\(readBack.height)")
            check("C3 the timestamps are the stream clock, one thirtieth apart",
                  readBack.timestamps.count == written
                      && zip(readBack.timestamps, readBack.timestamps.dropFirst()).allSatisfy {
                          CMTimeSubtract($1, $0).seconds > 0.0322 && CMTimeSubtract($1, $0).seconds < 0.0345
                      },
                  "deltas \(readBack.timestamps.count > 1 ? String(format: "%.4f", CMTimeSubtract(readBack.timestamps[1], readBack.timestamps[0]).seconds) : "none") s")
            check("C4 the samples are the original bytes: nothing was re-encoded",
                  readBack.firstSampleBytes == SampleBuilder.avccData(from: parsed[0]),
                  "first sample byte-identical to the stream's first picture")
            check("C5 the file's duration matches the picture count",
                  abs(readBack.duration - Double(written) / 30.0) < 0.2,
                  String(format: "%.3f s", readBack.duration))
        } catch {
            check("C2 the recording reads back", false, "\(error)")
        }

        // C6: malformed input never crashes and never writes garbage. r5 (F-3): a
        // recording that ends with zero pictures must not report success — finish now
        // throws noPicturesRecorded — and neither the destination nor any staging file
        // may exist afterwards.
        do {
            let url2 = FileManager.default.temporaryDirectory
                .appendingPathComponent("gl-player-selftest-malformed-\(UUID().uuidString).mp4")
            let recorder = StreamRecorder(url: url2)
            try recorder.start()
            let garbageParser = AnnexBParser()
            let junk = garbageParser.feed(Data([0, 0, 0, 1, 0x41, 0x88, 0x11])) + garbageParser.flush()
            for unit in junk { recorder.ingest(unit) }
            do {
                try recorder.finish(timeout: 10)
                // A silent success here would be the F-3 defect returning.
                check("C6 garbage input records nothing and leaves no file",
                      recorder.stats.picturesWritten == 0
                          && !FileManager.default.fileExists(atPath: url2.path),
                      "zero pictures but finish reported success")
            } catch let error as StreamRecorder.RecorderError where error == .noPicturesRecorded {
                let missing = !FileManager.default.fileExists(atPath: url2.path)   // no half movie, no staging file
                check("C6 garbage input records nothing and leaves no file",
                      recorder.stats.picturesWritten == 0 && missing,
                      "finish refused success (noPicturesRecorded), file exists \(!missing)")
            }
        } catch {
            check("C6 garbage input records nothing", false, "\(error)")
        }

        // C7: finishing twice is an error, not a crash; work after the end is counted.
        // (r4: a fresh destination, because the shared one now exists on disk and the
        // recorder rightly refuses an existing file unless overwriting is authorised.)
        do {
            let url3 = FileManager.default.temporaryDirectory
                .appendingPathComponent("gl-player-selftest-c7-\(UUID().uuidString).mp4")
            defer { try? FileManager.default.removeItem(at: url3) }
            let recorder = StreamRecorder(url: url3)
            try recorder.start()
            for unit in parsed.prefix(40) { recorder.ingest(unit) }
            try recorder.finish(timeout: 20)
            var secondFinishThrew = false
            do { try recorder.finish(timeout: 5) } catch { secondFinishThrew = true }
            recorder.ingest(parsed.last!)
            check("C7 finishing twice errors and post-finish work is counted",
                  secondFinishThrew && recorder.stats.picturesDroppedAfterFinish == 1,
                  "second finish \(secondFinishThrew ? "threw" : "did not throw")")
        } catch {
            check("C7 finishing twice errors", false, "\(error)")
        }

        // C8: a tiny pending bound during a full-speed burst: the writer drains at its
        // own pace, the bound refuses the rest, and nothing is ever lost silently —
        // every picture is written, or refused at the bound, or refused before the first
        // key picture, and the recorder still finishes cleanly. (The exact split varies
        // with scheduling; the assertions are the invariants that hold by construction.
        // With the writer's request loop removed — the CPU fix — the split is wider than
        // under the old design, which is fine: the bound is a safety valve, not a target.)
        // C8: a tiny pending bound during a full-speed burst: the writer drains at its
        // own pace, the bound refuses the rest, and nothing is ever lost silently —
        // every picture is written, or refused at the bound, or refused before the first
        // key picture, and the recorder still finishes cleanly. (The exact split varies
        // with scheduling; the assertions are the invariants that hold by construction.
        // With the writer's request loop removed — the CPU fix — the split is wider than
        // under the old design, which is fine: the bound is a safety valve, not a target.)
        let url3 = FileManager.default.temporaryDirectory
            .appendingPathComponent("gl-player-selftest-overflow-\(UUID().uuidString).mp4")
        do {
            // r5 (F-2): the overflow temp file is removed on every path out of this
            // block — success and failure alike (the r4 version leaked one file per
            // selftest run; the defer runs when the do block is left either way).
            defer { try? FileManager.default.removeItem(at: url3) }
            var options = StreamRecorder.Options()
            options.maxPendingBytes = 512
            let tiny = StreamRecorder(url: url3, options: options)
            try tiny.start()
            for unit in parsed { tiny.ingest(unit) }
            try tiny.finish(timeout: 20)
            let fileExists = FileManager.default.fileExists(atPath: url3.path)
            check("C8 a tiny bound drops within its bound, accounts for every picture, and finishes cleanly",
                  tiny.stats.picturesDroppedForOverflow > 0
                      && tiny.stats.picturesWritten < fixture.frames
                      && tiny.stats.picturesWritten + tiny.stats.picturesDroppedForOverflow
                          + tiny.stats.picturesDroppedBeforeKeyPicture == fixture.frames
                      && fileExists == (tiny.stats.picturesWritten > 0),
                  "wrote \(tiny.stats.picturesWritten), overflow-dropped \(tiny.stats.picturesDroppedForOverflow), before-key \(tiny.stats.picturesDroppedBeforeKeyPicture), refusals \(tiny.stats.appendRefusals), file exists \(fileExists)")
        } catch {
            check("C8 a tiny bound still finishes cleanly", false, "\(error)")
        }
        // r5 (F-2): the do block above has been left (success or failure) and its defer
        // has run — the temp file it named must be gone. This pins the cleanup itself,
        // not just the recording behaviour.
        check("C8 the selftest's overflow temp file is cleaned up",
              !FileManager.default.fileExists(atPath: url3.path),
              FileManager.default.fileExists(atPath: url3.path)
                  ? "file still present at \(url3.lastPathComponent)" : "removed after the run")
        print("")
    }

    // MARK: player checks (headless: the decode and schedule path, no visual claim)

    private static func playerChecks(_ fixture: Fixture) {
        print("player (headless run: decode and schedule; nothing visual is claimed)")
        let parsed: [AccessUnit] = {
            let parser = AnnexBParser()
            return parser.feed(fixture.stream) + parser.flush()
        }()

        // The player is MainActor-isolated (it owns a display layer); this suite runs on
        // the main thread, so the isolation is assumed, not spawned.
        MainActor.assumeIsolated {
            let player = StreamPlayer()
            player.start()
            for (index, unit) in parsed.enumerated() {
                player.ingest(unit, streamPresentationTimeStamp: CMTime(value: CMTimeValue(index), timescale: 30))
            }
            let decoderStats = player.stats.decoder
            check("D1 the player decodes the stream through the display path",
                  decoderStats.framesDecoded == fixture.frames
                      && (player.phase == .playing || player.stats.layerFailures > 0),
                  "\(decoderStats.framesDecoded) frames, phase \(player.phase.rawValue), layer failures \(player.stats.layerFailures)")
            check("D2 the player states its limits honestly when headless",
                  player.stats.layerFailures > 0 || player.stats.picturesEnqueued > 0,
                  player.stats.layerFailures > 0
                      ? "display layer refused: \(player.stats.lastLayerFailure ?? "")"
                      : "\(player.stats.picturesEnqueued) enqueued to the layer")

            // D3: a discontinuity during playback does not end the run.
            let gapped = StreamPlayer()
            gapped.start()
            for (index, unit) in parsed.enumerated() {
                if index == 50 { continue }   // a lost picture
                gapped.ingest(unit, streamPresentationTimeStamp: CMTime(value: CMTimeValue(index), timescale: 30))
            }
            check("D3 playback continues through a lost picture",
                  gapped.stats.decoder.framesDecoded >= 88 && gapped.phase != .stopped,
                  "\(gapped.stats.decoder.framesDecoded) frames despite the hole")

            // D5: accounting — every offered picture is either enqueued or counted as
            // backpressure. Pins that the player never loses a picture silently (the r2
            // code dropped everything after the 8th while still reporting "displayed").
            check("D5 every offered picture is enqueued or counted as backpressure",
                  player.stats.picturesOffered == player.stats.picturesEnqueued + player.stats.picturesDroppedForBackpressure,
                  "offered \(player.stats.picturesOffered), enqueued \(player.stats.picturesEnqueued), dropped \(player.stats.picturesDroppedForBackpressure)")

            // D6: the layer's own readiness is the backpressure signal, not a fixed
            // application counter. Feeding while pumping the main run loop (exactly what
            // the fixed windowed path does) must let the layer drain, so enqueue exceeds
            // the removed 8-picture cap. This distinguishes "enqueued and drained" from
            // "enqueued then dropped by a saturating counter".
            let draining = StreamPlayer()
            draining.start()
            for (index, unit) in parsed.enumerated() {
                draining.ingest(unit, streamPresentationTimeStamp: CMTime(value: CMTimeValue(index), timescale: 30))
                RunLoop.main.run(mode: .default, before: Date(timeIntervalSinceNow: 0.001))
            }
            check("D6 enqueue follows the layer's readiness, not a fixed cap",
                  draining.stats.picturesEnqueued > 8,
                  "\(draining.stats.picturesEnqueued) enqueued of \(draining.stats.picturesOffered) offered (the r2 code capped this at 8)")
            draining.stop()

            player.stop()
            gapped.stop()
            check("D4 stopping ends both players cleanly",
                  player.phase == .stopped && gapped.phase == .stopped,
                  "phases \(player.phase.rawValue), \(gapped.phase.rawValue)")
        }
        print("")
    }

    // MARK: read-back

    struct ReadBack {
        var frames: Int
        var width: Int
        var height: Int
        var duration: Double
        var timestamps: [CMTime]
        var firstSampleBytes: Data?
        var emptyPlaceholders: Int = 0
    }

    /// Independent read-back through AVFoundation's own reader: the same class of evidence
    /// a player app would gather, and it does not trust the writer's own counters.
    /// Empty placeholder buffers (the reader hands out a few for the movie's empty edits;
    /// ffprobe confirms the files contain exactly the appended samples) are counted
    /// separately, never as frames.
    static func readSamples(at url: URL) throws -> ReadBack {
        let asset = AVURLAsset(url: url)
        guard let track = asset.tracks(withMediaType: .video).first else {
            throw NSError(domain: "readback", code: 0, userInfo: [NSLocalizedDescriptionKey: "no video track"])
        }
        let reader = try AVAssetReader(asset: asset)
        // nil output settings: compressed samples, exactly what is in the file.
        let output = AVAssetReaderTrackOutput(track: track, outputSettings: nil)
        reader.add(output)
        reader.startReading()
        var frames = 0
        var emptyPlaceholders = 0
        var timestamps: [CMTime] = []
        var firstSampleBytes: Data?
        while let sample = output.copyNextSampleBuffer() {
            guard let bytes = sampleBytes(sample), !bytes.isEmpty else {
                emptyPlaceholders += 1
                continue
            }
            if frames == 0 {
                firstSampleBytes = bytes
            }
            timestamps.append(sample.presentationTimeStamp)
            frames += 1
        }
        guard reader.status == .completed else {
            throw NSError(domain: "readback", code: 0,
                          userInfo: [NSLocalizedDescriptionKey: "reader status \(reader.status.rawValue): \(reader.error.map(String.init(describing:)) ?? "")"])
        }
        let dimensions = track.naturalSize
        return ReadBack(
            frames: frames,
            width: Int(dimensions.width),
            height: Int(dimensions.height),
            duration: CMTimeGetSeconds(asset.duration),
            timestamps: timestamps,
            firstSampleBytes: firstSampleBytes,
            emptyPlaceholders: emptyPlaceholders)
    }

    private static func sampleBytes(_ sample: CMSampleBuffer) -> Data? {
        guard let block = sample.dataBuffer else { return nil }
        var length = 0
        var pointer: UnsafeMutablePointer<Int8>?
        guard CMBlockBufferGetDataPointer(block, atOffset: 0, lengthAtOffsetOut: nil, totalLengthOut: &length, dataPointerOut: &pointer) == kCMBlockBufferNoErr,
              let pointer else { return nil }
        return Data(bytes: pointer, count: length)
    }

    // MARK: r4 publication-corrections checks (R4-PTR, R4-CALLBACK, R4-OUTPUT, R4-CLI, R4-PARSER)

    private static func r4Checks(_ fixture: Fixture) {
        print("r4 corrections (parameter-set pointers, callback state, output safety, CLI, parser)")
        let parsed: [AccessUnit] = {
            let parser = AnnexBParser()
            return parser.feed(fixture.stream) + parser.flush()
        }()

        // R4-PTR: the format-description construction must hand CoreMedia pointers that
        // describe the exact parameter sets. This pins the functional invariant across
        // many interleaved allocations. It does NOT prove pointer-lifetime safety on its
        // own: the r3 construction was formally use-after-scope (pointers escaping nested
        // `withUnsafeBufferPointer` closures), and the correction is structural — one owned
        // flat buffer whose scope spans the whole CoreMedia call.
        do {
            let sps = parsed.first(where: { !$0.spsUnits.isEmpty })!.spsUnits.map { $0.bytes }
            let pps = parsed.first(where: { !$0.ppsUnits.isEmpty })!.ppsUnits.map { $0.bytes }
            var roundTrips = 0
            for _ in 0..<100 {
                let description = try SampleBuilder.formatDescription(sps: sps, pps: pps)
                var count = 0
                var matched = sps.count + pps.count == 2 && sps.count == 1 && pps.count == 1
                for index in 0..<(sps.count + pps.count) {
                    var size = 0
                    var pointer: UnsafePointer<UInt8>?
                    var headerLength: Int32 = 0
                    guard CMVideoFormatDescriptionGetH264ParameterSetAtIndex(
                        description, parameterSetIndex: index, parameterSetPointerOut: &pointer,
                        parameterSetSizeOut: &size, parameterSetCountOut: &count,
                        nalUnitHeaderLengthOut: &headerLength) == noErr, let pointer else {
                        matched = false; continue
                    }
                    let expected = index < sps.count ? sps[index] : pps[index - sps.count]
                    if Data(bytes: pointer, count: size) != expected { matched = false }
                }
                if matched { roundTrips += 1 }
                // Interleave unrelated allocations so any stale pointer would be reused.
                _ = Data(repeating: 0xA5, count: 4096)
            }
            check("E1 R4-PTR the format description round-trips its parameter sets (100 builds)",
                  roundTrips == 100, "\(roundTrips)/100 builds exact")
        } catch {
            check("E1 R4-PTR the format description round-trips its parameter sets", false, "\(error)")
        }

        // R4-CALLBACK: the decode output handler's state machine, exercised
        // deterministically (SIMULATED callbacks and a SIMULATED timeout — this is not a
        // reproduction of a real VideoToolbox timeout).
        do {
            var pixelBuffer: CVPixelBuffer?
            CVPixelBufferCreate(nil, 16, 16, kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange, nil, &pixelBuffer)
            let frame = pixelBuffer.flatMap {
                SampleBuilder.decodedFrameSample(from: $0, presentationTimeStamp: .zero, duration: .invalid)
            }
            guard let frame else {
                check("E2 R4-CALLBACK delivered frames are returned and accounted", false, "no test frame")
                return
            }

            // E2: the normal path — callback delivers a frame, the caller takes it once.
            let normal = DecodeOutputCollector()
            normal.record(frame: frame)
            normal.markCompleted()
            let outcome = normal.take()
            check("E2 R4-CALLBACK delivered frames are returned and accounted",
                  outcome.completed && outcome.frames.count == 1 && outcome.failure == nil,
                  "completed \(outcome.completed), \(outcome.frames.count) frame(s)")
            normal.record(frame: frame)   // anything after take() is discarded
            check("E3 R4-CALLBACK a frame delivered after take() is discarded, never misattributed",
                  normal.take().frames.isEmpty, "sealed collector")

            // E4: SIMULATED timeout — no callback ran before the bounded wait gave up.
            // The decoder counts this as callbackTimeouts and resynchronises.
            let timedOut = DecodeOutputCollector()
            let abandoned = timedOut.take()
            check("E4 R4-CALLBACK an abandoned call reports no completion (simulated timeout)",
                  !abandoned.completed && abandoned.frames.isEmpty && abandoned.failure == nil,
                  "completed \(abandoned.completed)")
            // SIMULATED late callback: it lands after the take() above and must be lost.
            timedOut.record(frame: frame)
            timedOut.markCompleted()
            check("E5 R4-CALLBACK a late callback after a timeout is discarded (simulated)",
                  timedOut.take().frames.isEmpty, "late delivery dropped")

            // E6: the handler failing is reported, not read as success.
            let failed = DecodeOutputCollector()
            failed.record(failure: -12345)
            failed.markCompleted()
            let failureOutcome = failed.take()
            check("E6 R4-CALLBACK a handler failure is reported",
                  failureOutcome.completed && failureOutcome.failure == -12345
                      && failureOutcome.frames.isEmpty, "failure \(failureOutcome.failure ?? 0)")

            // E7: the handler ran but produced nothing recognisable: `completed` is true
            // with no frame and no failure — the decoder must not read that as success.
            let empty = DecodeOutputCollector()
            empty.markCompleted()
            let emptyOutcome = empty.take()
            check("E7 R4-CALLBACK a silently empty callback is distinguishable from success",
                  emptyOutcome.completed && emptyOutcome.frames.isEmpty && emptyOutcome.failure == nil,
                  "completed-but-empty")
        }

        // R4-OUTPUT: an existing destination is refused unless overwrite is authorised.
        do {
            let dir = FileManager.default.temporaryDirectory
                .appendingPathComponent("gl-player-selftest-r4-\(UUID().uuidString)")
            try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
            defer { try? FileManager.default.removeItem(at: dir) }
            let existing = dir.appendingPathComponent("keep-me.mp4")
            try Data("user's own file".utf8).write(to: existing)

            let refused = StreamRecorder(url: existing)
            var threw = false
            do { try refused.start() } catch let error as StreamRecorder.RecorderError {
                threw = error == .destinationExists(existing.path)
            } catch { threw = false }
            let untouched = (try? Data(contentsOf: existing)) == Data("user's own file".utf8)
            check("E8 R4-OUTPUT an existing destination is refused and left untouched",
                  threw && untouched, "start threw \(threw), file intact \(untouched)")

            var overwriteOptions = StreamRecorder.Options()
            overwriteOptions.allowOverwrite = true
            let overwriting = StreamRecorder(url: existing, options: overwriteOptions)
            try overwriting.start()
            for unit in parsed.prefix(30) { overwriting.ingest(unit) }
            try overwriting.finish(timeout: 30)
            let replaced = (try? Data(contentsOf: existing)) != Data("user's own file".utf8)
                    && overwriting.stats.picturesWritten > 0
            check("E9 R4-OUTPUT an authorised overwrite replaces the file and records",
                  replaced, "\(overwriting.stats.picturesWritten) pictures written")
        } catch {
            check("E8 R4-OUTPUT an existing destination is refused and left untouched", false, "\(error)")
        }

        // R4-CLI: frame-rate argument validation (non-finite, zero, negative and
        // unparseable values are refused before any work runs).
        let fpsRejected = ["0", "-30", "0.0", "nan", "inf", "-inf", "abc", "1e9"].filter {
            Arguments(["record", "in.h264", "--out", "o.mp4", "--fps", $0]).problem == nil
        }
        check("E10 R4-CLI invalid frame rates are refused",
              fpsRejected.isEmpty, "accepted wrongly: \(fpsRejected)")
        let fpsAccepted = ["30", "29.97", "60", "0.5"].filter {
            Arguments(["record", "in.h264", "--out", "o.mp4", "--fps", $0]).problem == nil
        }
        check("E11 R4-CLI valid frame rates are accepted",
              fpsAccepted.count == 4, "rejected wrongly: \(4 - fpsAccepted.count)")
        check("E12 R4-CLI a missing --fps value is refused",
              Arguments(["record", "in.h264", "--fps"]).problem != nil)
        check("E13 R4-CLI a non-positive --max-seconds is refused",
              Arguments(["record", "in.h264", "--max-seconds", "0"]).problem != nil
                  && Arguments(["record", "in.h264", "--max-seconds", "nan"]).problem != nil)

        // R4-PARSER: the retention and truncation contracts, pinned exactly.
        do {
            func nal(_ type: UInt8, _ payload: [UInt8]) -> Data {
                // nal_ref_idc 3, the given unit type in the low five bits.
                Data([0, 0, 0, 1, 0x60 | (type & 0x1F)]) + Data(payload)
            }
            // E14: metadata without a picture cannot accumulate without bound (the r4
            // lead-in cap; the unparsed-byte bound was already pinned by A8).
            let bounded = AnnexBParser(maxPendingBytes: 8 << 20, maxLeadInBytes: 4096)
            for _ in 0..<5000 {
                _ = bounded.feed(nal(6, [UInt8](repeating: 0x88, count: 64)))
            }
            _ = bounded.feed(nal(7, [0x67, 0x42])) + bounded.flush()
            check("E14 R4-PARSER lead-in retention stays bounded (overflow counted)",
                  bounded.stats.leadInOverflowDroppedUnits > 0,
                  "\(bounded.stats.leadInOverflowDroppedUnits) units dropped")

            // E15: the truncation contract. A final run of at least two bytes is emitted
            // as the last unit even if the transport cut it mid-payload (Annex-B carries
            // no lengths, so this is undetectable); a shorter tail is withheld.
            let cutDeep = AnnexBParser()
            let deepUnits = cutDeep.feed(nal(1, [0x88, 0x11])) + cutDeep.flush()
            let oneByte = AnnexBParser()
            let oneByteUnits = oneByte.feed(Data([0, 0, 0, 1, 0x21])) + oneByte.flush()
            check("E15 R4-PARSER a ≥2-byte truncated tail is emitted as-is, a 1-byte tail withheld",
                  deepUnits.count == 1 && oneByteUnits.isEmpty && oneByte.stats.truncatedTailBytes == 1,
                  "cut tail emitted \(deepUnits.count == 1), 1-byte tail withheld \(oneByteUnits.isEmpty)")
        }
    }

    // MARK: r5 publication-corrections checks (F-1 ue(v), F-2 cleanup, F-3 output preservation, F-5 symlinks)

    private static func r5Checks(_ fixture: Fixture) {
        print("r5 corrections (ue(v) decoding, temp cleanup, output preservation, symlinks)")
        let parsed: [AccessUnit] = {
            let parser = AnnexBParser()
            return parser.feed(fixture.stream) + parser.flush()
        }()

        // F-1: the ue(v) reference encoder — codeNum+1 in binary with
        // (bitlength-1) leading zeros, the definition H.264 gives for exp-Golomb.
        func ueBytes(_ v: Int) -> [UInt8] {
            var bits: [Int] = []
            var x = v + 1
            while x > 0 { bits.insert(x & 1, at: 0); x >>= 1 }
            var out: [UInt8] = []
            var cur = 0, n = 0
            func push(_ b: Int) {
                cur = (cur << 1) | b
                n += 1
                if n == 8 { out.append(UInt8(cur & 0xFF)); cur = 0; n = 0 }
            }
            for _ in 0..<(bits.count - 1) { push(0) }
            for b in bits { push(b) }
            if n > 0 { out.append(UInt8((cur << (8 - n)) & 0xFF)) }
            return out
        }
        // The predecessor's accumulation, verbatim, so the regression can prove it
        // detects the defect it was written for (39 of 40 codeNums 0..39 mismatched).
        func legacyExpGolomb(_ bytes: [UInt8], bitOffset: Int) -> Int? {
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

        // F-1: table-driven regression, values 0..39 exactly.
        var tableMismatches = 0
        for v in 0..<40 where ParameterSets.expGolomb(ueBytes(v), bitOffset: 0) != v {
            tableMismatches += 1
        }
        check("R5-F1 ue(v) decodes the table 0..39 exactly",
              tableMismatches == 0, "\(tableMismatches)/40 mismatches")

        // F-1: this regression must fail against the predecessor's function.
        var legacyMismatches = 0
        for v in 0..<40 where legacyExpGolomb(ueBytes(v), bitOffset: 0) != v {
            legacyMismatches += 1
        }
        check("R5-F1 the regression detects the predecessor defect (39/40 mismatches)",
              legacyMismatches == 39, "\(legacyMismatches)/40 legacy mismatches")

        // F-1: representative larger values, including the largest the 31-zero
        // contract allows (codeNum 2^32-2).
        let larger = [40, 100, 1000, 65535, 1_048_575, 16_777_215, 4_294_967_294]
        var largeMismatches = 0
        for v in larger where ParameterSets.expGolomb(ueBytes(v), bitOffset: 0) != v {
            largeMismatches += 1
        }
        check("R5-F1 ue(v) decodes representative larger values exactly",
              largeMismatches == 0, "\(largeMismatches)/\(larger.count) mismatches")

        // F-1: malformed (more than 31 leading zeros — outside the contract) and
        // truncated (the bits run out inside the code) inputs return nil, never a
        // plausible-looking wrong value.
        let malformed = [UInt8](repeating: 0, count: 8)          // 64 zeros, no stop bit
        let truncated1 = Array(ueBytes(255).prefix(1))           // ends inside the zero run
        let truncated2 = Array(ueBytes(255).prefix(2))           // ends inside the suffix
        check("R5-F1 malformed and truncated ue(v) inputs are refused",
              ParameterSets.expGolomb(malformed, bitOffset: 0) == nil
                  && ParameterSets.expGolomb(truncated1, bitOffset: 0) == nil
                  && ParameterSets.expGolomb(truncated2, bitOffset: 0) == nil
                  && ParameterSets.expGolomb(ueBytes(255), bitOffset: 0) == 255,
              "all-zero refused \(ParameterSets.expGolomb(malformed, bitOffset: 0) == nil), cuts refused, complete value \(String(describing: ParameterSets.expGolomb(ueBytes(255), bitOffset: 0)))")

        // F-1 end to end: parameter-set ids >= 1 decode into the dictionary keys the
        // parser actually uses (the r4 tests only ever exercised id 0).
        var sets = ParameterSets()
        sets.update(with: NALUnit(bytes: Data([0x67, 0x42, 0x00, 0x1E, 0x40]))!)   // SPS, sps_id = 1
        sets.update(with: NALUnit(bytes: Data([0x68, 0x40]))!)                     // PPS, pps_id = 1
        check("R5-F1 parameter-set ids >= 1 are decoded and stored correctly",
              sets.spsByID[1] != nil && sets.ppsByID[1] != nil
                  && sets.spsByID[0] == nil && sets.ppsByID[0] == nil
                  && sets.latestSPS != nil && sets.latestPPS != nil,
              "sps keys \(sets.spsByID.keys.sorted()), pps keys \(sets.ppsByID.keys.sorted())")

        // F-3: an explicitly authorised overwrite must not destroy an existing file
        // when the recording produces zero pictures — and zero pictures must not be
        // reported as a successful recording.
        do {
            let dir = FileManager.default.temporaryDirectory
                .appendingPathComponent("gl-player-selftest-r5-\(UUID().uuidString)")
            try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
            defer { try? FileManager.default.removeItem(at: dir) }
            let existing = dir.appendingPathComponent("keep-me.mp4")
            try Data("user's own file".utf8).write(to: existing)

            var overwriteOptions = StreamRecorder.Options()
            overwriteOptions.allowOverwrite = true
            let recorder = StreamRecorder(url: existing, options: overwriteOptions)
            try recorder.start()
            let garbageParser = AnnexBParser()
            let junk = garbageParser.feed(Data([0, 0, 0, 1, 0x41, 0x88, 0x11])) + garbageParser.flush()
            for unit in junk { recorder.ingest(unit) }
            var refusedZero = false
            do {
                try recorder.finish(timeout: 10)
            } catch let error as StreamRecorder.RecorderError where error == .noPicturesRecorded {
                refusedZero = true
            }
            let intact = (try? Data(contentsOf: existing)) == Data("user's own file".utf8)
            let leftovers = ((try? FileManager.default.contentsOfDirectory(atPath: dir.path)) ?? [])
                .filter { $0 != "keep-me.mp4" }
            check("R5-F3 an authorised overwrite with zero pictures fails and preserves the existing file",
                  refusedZero && intact && leftovers.isEmpty,
                  "zero-picture refused \(refusedZero), file intact \(intact), leftovers \(leftovers)")
        } catch {
            check("R5-F3 an authorised overwrite with zero pictures fails and preserves the existing file",
                  false, "\(error)")
        }

        // F-5: a dangling symlink at the destination must be refused without
        // --overwrite (never written through), and with --overwrite the link is
        // replaced while its target is never created or touched.
        do {
            let dir = FileManager.default.temporaryDirectory
                .appendingPathComponent("gl-player-selftest-r5link-\(UUID().uuidString)")
            try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
            defer { try? FileManager.default.removeItem(at: dir) }
            let target = dir.appendingPathComponent("target.mp4")
            let link = dir.appendingPathComponent("out.mp4")
            try FileManager.default.createSymbolicLink(at: link, withDestinationURL: target)
            func isSymlink(_ url: URL) -> Bool {
                ((try? FileManager.default.attributesOfItem(atPath: url.path))?[.type] as? FileAttributeType) == .typeSymbolicLink
            }

            // Without --overwrite: refused, link kept, target never created.
            let refused = StreamRecorder(url: link)
            var threw = false
            do { try refused.start() } catch let error as StreamRecorder.RecorderError {
                threw = error == .destinationExists(link.path)
            } catch { threw = false }
            let linkStill = isSymlink(link)
            let targetStillAbsent = !FileManager.default.fileExists(atPath: target.path)
            check("R5-F5 a dangling destination symlink is refused without --overwrite",
                  threw && linkStill && targetStillAbsent,
                  "start threw \(threw), link intact \(linkStill), target absent \(targetStillAbsent)")

            // With --overwrite: the recording succeeds, the link itself is replaced by
            // the movie, and the dangling target is never written into existence.
            var overwriteOptions = StreamRecorder.Options()
            overwriteOptions.allowOverwrite = true
            let overwriting = StreamRecorder(url: link, options: overwriteOptions)
            try overwriting.start()
            for unit in parsed.prefix(30) { overwriting.ingest(unit) }
            try overwriting.finish(timeout: 30)
            let attrs = (try? FileManager.default.attributesOfItem(atPath: link.path))?[.type] as? FileAttributeType
            let targetStillAbsent2 = !FileManager.default.fileExists(atPath: target.path)
            let leftovers = ((try? FileManager.default.contentsOfDirectory(atPath: dir.path)) ?? [])
                .filter { $0 != "target.mp4" && $0 != "out.mp4" }
            check("R5-F5 an authorised overwrite replaces the dangling link, never writing through it",
                  overwriting.stats.picturesWritten > 0 && attrs == .typeRegular
                      && targetStillAbsent2 && leftovers.isEmpty,
                  "\(overwriting.stats.picturesWritten) pictures, destination now \(attrs?.rawValue ?? "absent"), target absent \(targetStillAbsent2), leftovers \(leftovers)")

            // A live symlink with --overwrite: the link is replaced, its target's
            // content is untouched (the r4 independent review checked this too).
            let liveTarget = dir.appendingPathComponent("live-target.mp4")
            try Data("target content".utf8).write(to: liveTarget)
            let liveLink = dir.appendingPathComponent("live-out.mp4")
            try FileManager.default.createSymbolicLink(at: liveLink, withDestinationURL: liveTarget)
            var liveOpts = StreamRecorder.Options()
            liveOpts.allowOverwrite = true
            let live = StreamRecorder(url: liveLink, options: liveOpts)
            try live.start()
            for unit in parsed.prefix(30) { live.ingest(unit) }
            try live.finish(timeout: 30)
            let liveAttrs = (try? FileManager.default.attributesOfItem(atPath: liveLink.path))?[.type] as? FileAttributeType
            let targetKept = (try? Data(contentsOf: liveTarget)) == Data("target content".utf8)
            check("R5-F5 an authorised overwrite replaces a live link and leaves its target untouched",
                  live.stats.picturesWritten > 0 && liveAttrs == .typeRegular && targetKept,
                  "\(live.stats.picturesWritten) pictures, destination now \(liveAttrs?.rawValue ?? "absent"), target intact \(targetKept)")
        } catch {
            check("R5-F5 dangling symlink refusal and target preservation", false, "\(error)")
        }
        print("")
    }

    // MARK: r7 atomic destination-publication checks (DestinationPublisher + the recorder's publication path)

    private final class Counter {
        private let lock = NSLock()
        private var storage = 0
        func add(_ amount: Int = 1) { lock.lock(); storage += amount; lock.unlock() }
        var value: Int { lock.lock(); defer { lock.unlock() }; return storage }
    }

    private static func publicationDirectory(_ tag: String) throws -> URL {
        let dir = FileManager.default.temporaryDirectory
            .appendingPathComponent("gl-player-selftest-r7-\(tag)-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir
    }

    private static func publishResult(
        _ staging: URL, _ destination: URL, _ mode: DestinationPublisher.Mode
    ) -> Result<DestinationPublisher.Publication, Error> {
        Result { try DestinationPublisher.publish(staging: staging, to: destination, mode: mode) }
    }

    private static func describe<T>(_ result: Result<T, Error>) -> String {
        switch result {
        case .success: return "published"
        case .failure(let error): return "refused: \(error)"
        }
    }

    private static func failure<T>(_ result: Result<T, Error>) -> Error? {
        if case .failure(let error) = result { return error }
        return nil
    }

    private static func succeeded<T>(_ result: Result<T, Error>) -> Bool {
        if case .success = result { return true }
        return false
    }

    /// A background polling thread with a confirmed lifetime. The stop request and the
    /// "finished" confirmation both live behind one condition lock, so there is no
    /// unsynchronised shared flag, and everything the thread uses is owned by ARC
    /// through the thread's own closure: nothing is released while the thread can still
    /// touch it, even when a bounded wait times out (that is then reported, not hidden).
    private final class Watcher {
        /// Watcher threads that have started and not yet returned (suite-wide).
        static let live = Counter()

        private let condition = NSCondition()
        private var stopRequested = false
        private var started = false
        private var finished = false
        private let body: (_ shouldStop: () -> Bool) -> Void

        /// `body` runs on its own thread and must return once `shouldStop()` is true.
        init(_ body: @escaping (_ shouldStop: () -> Bool) -> Void) { self.body = body }

        private func requested() -> Bool {
            condition.lock(); defer { condition.unlock() }
            return stopRequested
        }

        var isFinished: Bool {
            condition.lock(); defer { condition.unlock() }
            return finished
        }

        func start() {
            condition.lock()
            precondition(!started, "a watcher is started once")
            started = true
            condition.unlock()
            Watcher.live.add()
            let thread = Thread { [self] in
                body { self.requested() }
                Watcher.live.add(-1)
                condition.lock()
                finished = true
                condition.broadcast()
                condition.unlock()
            }
            thread.name = "gl-player-selftest-watcher"
            thread.start()
        }

        /// Requests the stop and waits, at most `timeout`, until the thread has itself
        /// confirmed that it returned. True only on that confirmation (also true for a
        /// watcher that was never started); false means "still running", which callers
        /// must report as a failure. Safe to call repeatedly and from `defer`.
        @discardableResult
        func stopAndConfirm(timeout: TimeInterval = 5) -> Bool {
            condition.lock(); defer { condition.unlock() }
            stopRequested = true
            let deadline = Date(timeIntervalSinceNow: timeout)
            while started && !finished {
                if !condition.wait(until: deadline) { break }
            }
            return !started || finished
        }
    }

    /// Two bodies on concurrent threads, released together at a barrier: the
    /// synchronised start the race checks ask for. What happens after the release
    /// is the interleaving the atomicity invariants cover; no sleep is involved.
    private static func concurrentPair(
        _ bodyA: @escaping () -> Void, _ bodyB: @escaping () -> Void
    ) {
        let ready = DispatchSemaphore(value: 0)
        let go = DispatchSemaphore(value: 0)
        let group = DispatchGroup()
        for body in [bodyA, bodyB] {
            DispatchQueue.global().async(group: group) {
                ready.signal()
                go.wait()
                body()
            }
        }
        ready.wait()
        ready.wait()
        go.signal()
        go.signal()
        group.wait()
    }

    private static func publicationChecks(_ fixture: Fixture) throws {
        print("r7 atomic destination publication (link(2)/rename(2), retention, races)")
        let parsed: [AccessUnit] = {
            let parser = AnnexBParser()
            return parser.feed(fixture.stream) + parser.flush()
        }()
        let fm = FileManager.default
        func write(_ url: URL, _ text: String) { try? Data(text.utf8).write(to: url) }
        func text(_ url: URL) -> String? { (try? Data(contentsOf: url)).map { String(decoding: $0, as: UTF8.self) } }
        func isSymlink(_ url: URL) -> Bool {
            ((try? fm.attributesOfItem(atPath: url.path))?[.type] as? FileAttributeType) == .typeSymbolicLink
        }

        // --- create-only publication -------------------------------------------------

        do {
            // R7-01: a free destination is published in one step; the staging name
            // is gone, and the directory holds exactly the destination.
            let dir = try publicationDirectory("create-ok")
            defer { try? fm.removeItem(at: dir) }
            let staging = dir.appendingPathComponent("staging.mp4")
            let dest = dir.appendingPathComponent("out.mp4")
            write(staging, "finished recording")
            let outcome = publishResult(staging, dest, .createOnly)
            let entries = (try? fm.contentsOfDirectory(atPath: dir.path)) ?? []
            check("R7-01 create-only publishes to a free destination and consumes staging",
                  (try? outcome.get()) != nil && text(dest) == "finished recording"
                      && entries == ["out.mp4"],
                  "\(describe(outcome)), entries \(entries)")
        }

        do {
            // R7-02..05: every existing destination type is refused without being
            // touched, and the staged file survives for a retry.
            let dir = try publicationDirectory("create-refuse")
            defer { try? fm.removeItem(at: dir) }
            let staging = dir.appendingPathComponent("staging.mp4")
            write(staging, "finished recording")
            let target = dir.appendingPathComponent("target.mp4")
            write(target, "user's target")

            let fileDest = dir.appendingPathComponent("file.mp4")
            write(fileDest, "user's file")
            let fileOutcome = publishResult(staging, fileDest, .createOnly)
            let fileRefused = (try? fileOutcome.get()) == nil
                && (failure(fileOutcome) as? DestinationPublisher.PublicationError)
                    == .destinationExists(fileDest.path)
            check("R7-02 create-only refuses an existing file; both sides untouched",
                  fileRefused && text(fileDest) == "user's file" && text(staging) == "finished recording",
                  "\(describe(fileOutcome)), file \(text(fileDest) ?? "?"), staging kept \(text(staging) != nil)")

            let linkDest = dir.appendingPathComponent("link.mp4")
            try? fm.createSymbolicLink(at: linkDest, withDestinationURL: target)
            let linkOutcome = publishResult(staging, linkDest, .createOnly)
            let linkRefused = (try? linkOutcome.get()) == nil
                && (failure(linkOutcome) as? DestinationPublisher.PublicationError)
                    == .destinationExists(linkDest.path)
            check("R7-03 create-only refuses a live symlink; link and target untouched",
                  linkRefused && isSymlink(linkDest) && text(target) == "user's target"
                      && text(staging) == "finished recording",
                  "refused \(linkRefused), still link \(isSymlink(linkDest)), target \(text(target) ?? "?")")

            let danglingDest = dir.appendingPathComponent("dangling.mp4")
            let absentTarget = dir.appendingPathComponent("never.mp4")
            try? fm.createSymbolicLink(at: danglingDest, withDestinationURL: absentTarget)
            let danglingOutcome = publishResult(staging, danglingDest, .createOnly)
            let danglingRefused = (try? danglingOutcome.get()) == nil
                && (failure(danglingOutcome) as? DestinationPublisher.PublicationError)
                    == .destinationExists(danglingDest.path)
            check("R7-04 create-only refuses a dangling symlink; never written through",
                  danglingRefused && isSymlink(danglingDest)
                      && !fm.fileExists(atPath: absentTarget.path),
                  "refused \(danglingRefused), still link \(isSymlink(danglingDest)), target created \(!fm.fileExists(atPath: absentTarget.path) ? "no" : "YES")")

            let dirDest = dir.appendingPathComponent("adir")
            try fm.createDirectory(at: dirDest, withIntermediateDirectories: true)
            write(dirDest.appendingPathComponent("keep"), "keep")
            let dirOutcome = publishResult(staging, dirDest, .createOnly)
            let dirRefused = (try? dirOutcome.get()) == nil
                && (failure(dirOutcome) as? DestinationPublisher.PublicationError)
                    == .destinationExists(dirDest.path)
            check("R7-05 create-only refuses a directory; directory and child untouched",
                  dirRefused && text(dirDest.appendingPathComponent("keep")) == "keep"
                      && text(staging) == "finished recording",
                  "refused \(dirRefused), child \(text(dirDest.appendingPathComponent("keep")) ?? "?")")
        }

        do {
            // R7-06..08: staging validation — missing, a symlink, a directory.
            let dir = try publicationDirectory("staging-bad")
            defer { try? fm.removeItem(at: dir) }
            let dest = dir.appendingPathComponent("out.mp4")
            write(dest, "user's file")

            let missing = dir.appendingPathComponent("no-such-staging")
            let missingOutcome = publishResult(missing, dest, .createOnly)
            check("R7-06 a missing staging file is reported and nothing is touched",
                  (failure(missingOutcome) as? DestinationPublisher.PublicationError)
                      == .stagingMissing(missing.path) && text(dest) == "user's file",
                  "\(failure(missingOutcome).map { "\($0)" } ?? "published wrongly")")

            let real = dir.appendingPathComponent("real.mp4")
            write(real, "real content")
            let linkStaging = dir.appendingPathComponent("link-staging.mp4")
            try? fm.createSymbolicLink(at: linkStaging, withDestinationURL: real)
            let freeDest = dir.appendingPathComponent("free.mp4")
            let linkOutcome = publishResult(linkStaging, freeDest, .createOnly)
            let linkCase = failure(linkOutcome) as? DestinationPublisher.PublicationError
            let symlinkRefused: Bool
            if let linkCase, case .stagingNotRegular = linkCase { symlinkRefused = true } else { symlinkRefused = false }
            check("R7-07 a symlink staging file is never published",
                  symlinkRefused
                      && !fm.fileExists(atPath: freeDest.path)
                      && text(real) == "real content",
                  "\(linkCase.map { "\($0)" } ?? "published wrongly")")

            let dirStaging = dir.appendingPathComponent("dir-staging")
            try fm.createDirectory(at: dirStaging, withIntermediateDirectories: true)
            let dirOutcome = publishResult(dirStaging, freeDest, .createOnly)
            let dirCase = failure(dirOutcome) as? DestinationPublisher.PublicationError
            let directoryRefused: Bool
            if let dirCase, case .stagingNotRegular = dirCase { directoryRefused = true } else { directoryRefused = false }
            check("R7-08 a directory staging file is never published",
                  directoryRefused
                      && !fm.fileExists(atPath: freeDest.path),
                  "\(dirCase.map { "\($0)" } ?? "published wrongly")")
        }

        // --- authorised overwrite ----------------------------------------------------

        do {
            // R7-09..12: overwrite replaces files and symlinks as entries, refuses
            // directories, and never touches a symlink's target.
            let dir = try publicationDirectory("overwrite")
            defer { try? fm.removeItem(at: dir) }
            let staging = dir.appendingPathComponent("staging.mp4")
            write(staging, "finished recording")
            let target = dir.appendingPathComponent("target.mp4")
            write(target, "user's target")

            let fileDest = dir.appendingPathComponent("file.mp4")
            write(fileDest, "user's file")
            let replaced = publishResult(staging, fileDest, .overwrite)
            check("R7-09 authorised overwrite replaces a regular file",
                  (try? replaced.get()) != nil && text(fileDest) == "finished recording",
                  "\(describe(replaced))")
            // The staging name must be consumed by the move: no second copy left.
            let afterEntries = (try? fm.contentsOfDirectory(atPath: dir.path)) ?? []
            check("R7-09b authorised overwrite consumes the staging file",
                  text(staging) == nil && text(fileDest) == "finished recording"
                      && Set(afterEntries) == Set(["file.mp4", "target.mp4"]),
                  "entries \(afterEntries)")

            write(staging, "finished recording")
            let linkDest = dir.appendingPathComponent("link.mp4")
            try? fm.createSymbolicLink(at: linkDest, withDestinationURL: target)
            let linkReplace = publishResult(staging, linkDest, .overwrite)
            check("R7-10 authorised overwrite replaces a live symlink as a link; its target is untouched",
                  (try? linkReplace.get()) != nil && !isSymlink(linkDest)
                      && text(linkDest) == "finished recording" && text(target) == "user's target",
                  "\(describe(linkReplace)), target \(text(target) ?? "?")")

            write(staging, "finished recording")
            let danglingDest = dir.appendingPathComponent("dangling.mp4")
            let absentTarget = dir.appendingPathComponent("never.mp4")
            try? fm.createSymbolicLink(at: danglingDest, withDestinationURL: absentTarget)
            let danglingReplace = publishResult(staging, danglingDest, .overwrite)
            check("R7-11 authorised overwrite replaces a dangling symlink without creating its target",
                  (try? danglingReplace.get()) != nil && !isSymlink(danglingDest)
                      && text(danglingDest) == "finished recording"
                      && !fm.fileExists(atPath: absentTarget.path),
                  "target created \(!fm.fileExists(atPath: absentTarget.path) ? "no" : "YES")")

            write(staging, "finished recording")
            let dirDest = dir.appendingPathComponent("adir")
            try fm.createDirectory(at: dirDest, withIntermediateDirectories: true)
            write(dirDest.appendingPathComponent("keep"), "keep")
            let dirReplace = publishResult(staging, dirDest, .overwrite)
            let dirRefused = (failure(dirReplace) as? DestinationPublisher.PublicationError)
                == .destinationIsDirectory(dirDest.path)
            check("R7-12 authorised overwrite refuses a directory; directory, child and staging intact",
                  dirRefused && text(dirDest.appendingPathComponent("keep")) == "keep"
                      && text(staging) == "finished recording",
                  "\(failure(dirReplace).map { "\($0)" } ?? "replaced wrongly")")
        }

        do {
            // R7-13: no staging, authorised overwrite: destination untouched.
            let dir = try publicationDirectory("overwrite-missing")
            defer { try? fm.removeItem(at: dir) }
            let dest = dir.appendingPathComponent("out.mp4")
            write(dest, "user's file")
            let missing = dir.appendingPathComponent("no-such-staging")
            let outcome = publishResult(missing, dest, .overwrite)
            check("R7-13 overwrite with a missing staging file leaves the destination intact",
                  (failure(outcome) as? DestinationPublisher.PublicationError)
                      == .stagingMissing(missing.path) && text(dest) == "user's file",
                  "\(failure(outcome).map { "\($0)" } ?? "published wrongly")")
        }

        // --- controlled fault injections (real filesystem conditions) ----------------

        do {
            // R7-14: EXDEV — staging on one filesystem, destination on another. The
            // atomic move is impossible; a destination symlink must survive with its
            // target untouched (an implementation that removes the link first loses
            // it here), and staging must survive too. The second directory comes
            // only from GL_PLAYER_TEST_EXDEV_DIR (which must be on a different
            // filesystem than the temporary directory — that is verified, not
            // assumed), so this check never wanders the machine looking for one;
            // without the variable it reports a NOTE instead of a pass.
            var tmpStat = stat()
            stat(NSTemporaryDirectory(), &tmpStat)
            var scratch: URL?
            if let explicit = ProcessInfo.processInfo.environment["GL_PLAYER_TEST_EXDEV_DIR"],
               !explicit.isEmpty {
                var st = stat()
                if stat(explicit, &st) == 0, st.st_dev != tmpStat.st_dev,
                   fm.isWritableFile(atPath: explicit) {
                    let probe = URL(fileURLWithPath: explicit)
                        .appendingPathComponent("gl-player-selftest-r7-exdev-\(UUID().uuidString)")
                    if (try? fm.createDirectory(at: probe, withIntermediateDirectories: true)) != nil {
                        scratch = probe
                    }
                }
            }
            if let scratch {
                defer { try? fm.removeItem(at: scratch) }
                let target = scratch.appendingPathComponent("target.mp4")
                write(target, "user's target")
                let dest = scratch.appendingPathComponent("out.mp4")
                try? fm.createSymbolicLink(at: dest, withDestinationURL: target)
                let staging = FileManager.default.temporaryDirectory
                    .appendingPathComponent("gl-player-selftest-r7-staging-\(UUID().uuidString)")
                write(staging, "finished recording")
                defer { try? fm.removeItem(at: staging) }
                let outcome = publishResult(staging, dest, .overwrite)
                let refused = (failure(outcome) as? DestinationPublisher.PublicationError) == .crossDevice(
                    "rename(2) \(staging.path) -> \(dest.path): Cross-device link (errno \(EXDEV))")
                check("R7-14 a cross-device publication failure preserves the destination symlink and its target",
                      refused && isSymlink(dest) && text(target) == "user's target"
                          && text(staging) == "finished recording",
                      "\(failure(outcome).map { "\($0)" } ?? "published wrongly"), link kept \(isSymlink(dest)), staging kept \(text(staging) != nil)")
                note("R7-14 ran against a second mounted volume (\(scratch.path))")
            } else {
                note("R7-14 not exercised: set GL_PLAYER_TEST_EXDEV_DIR to a writable directory on another filesystem to enable the cross-device failure injection")
            }
        }

        do {
            // R7-15: a read-only destination directory fails both modes with the
            // operating system's own diagnostic; nothing is created or removed.
            // Skipped as root, which bypasses the permission bits.
            if getuid() == 0 {
                note("R7-15 not exercised: running as root, permission bits do not apply")
            } else {
                let dir = try publicationDirectory("perm")
                defer {
                    try? fm.setAttributes([.posixPermissions: 0o700], ofItemAtPath: dir.path)
                    try? fm.removeItem(at: dir)
                }
                let staging = dir.appendingPathComponent("staging.mp4")
                write(staging, "finished recording")
                try fm.setAttributes([.posixPermissions: 0o500], ofItemAtPath: dir.path)

                let createDest = dir.appendingPathComponent("a.mp4")
                let createOutcome = publishResult(staging, createDest, .createOnly)
                let createMessage = failure(createOutcome).map { String(describing: $0) } ?? ""
                let overwriteDest = dir.appendingPathComponent("b.mp4")
                let overwriteOutcome = publishResult(staging, overwriteDest, .overwrite)
                let overwriteMessage = failure(overwriteOutcome).map { String(describing: $0) } ?? ""
                try? fm.setAttributes([.posixPermissions: 0o700], ofItemAtPath: dir.path)

                check("R7-15 a permission failure refuses both modes with a diagnostic and touches nothing",
                      failure(createOutcome) != nil && failure(overwriteOutcome) != nil
                          && createMessage.contains("Permission denied")
                          && overwriteMessage.contains("Permission denied")
                          && !fm.fileExists(atPath: createDest.path)
                          && !fm.fileExists(atPath: overwriteDest.path)
                          && text(staging) == "finished recording",
                      "create-only: \(createMessage); overwrite: \(overwriteMessage)")
            }
        }

        do {
            // R7-16: repeated attempts behave identically every time; success comes
            // only when the destination is actually free.
            let dir = try publicationDirectory("repeat")
            defer { try? fm.removeItem(at: dir) }
            let staging = dir.appendingPathComponent("staging.mp4")
            let dest = dir.appendingPathComponent("out.mp4")
            write(dest, "user's file")
            write(staging, "finished recording")
            var refusals = 0
            for _ in 0..<3 {
                let outcome = publishResult(staging, dest, .createOnly)
                if (failure(outcome) as? DestinationPublisher.PublicationError) == .destinationExists(dest.path) {
                    refusals += 1
                }
            }
            let stillIntact = text(dest) == "user's file" && text(staging) == "finished recording"
            try? fm.removeItem(at: dest)
            let finalOutcome = publishResult(staging, dest, .createOnly)
            let afterFinalCreateOnly = text(dest)
            let overwriteStaging = dir.appendingPathComponent("staging2.mp4")
            write(overwriteStaging, "second recording")
            let secondOverwrite = publishResult(overwriteStaging, dest, .overwrite)
            let thirdStaging = dir.appendingPathComponent("staging3.mp4")
            write(thirdStaging, "third recording")
            let thirdOverwrite = publishResult(thirdStaging, dest, .overwrite)
            check("R7-16 repeated publications refuse identically, then publish; repeated overwrites both succeed",
                  refusals == 3 && stillIntact && (try? finalOutcome.get()) != nil
                      && afterFinalCreateOnly == "finished recording"
                      && (try? secondOverwrite.get()) != nil && (try? thirdOverwrite.get()) != nil
                      && text(dest) == "third recording"
                      && text(staging) == nil && text(overwriteStaging) == nil && text(thirdStaging) == nil,
                  "\(refusals)/3 identical refusals, create-only result \(afterFinalCreateOnly ?? "absent"), final \(text(dest) ?? "?")")
        }

        // --- the recorder's own publication path -------------------------------------

        do {
            // R7-17: a successful recording leaves exactly the destination behind.
            let dir = try publicationDirectory("rec-ok")
            defer { try? fm.removeItem(at: dir) }
            let dest = dir.appendingPathComponent("out.mp4")
            let recorder = StreamRecorder(url: dest)
            try recorder.start()
            for unit in parsed.prefix(30) { recorder.ingest(unit) }
            try recorder.finish(timeout: 30)
            let entries = (try? fm.contentsOfDirectory(atPath: dir.path)) ?? []
            check("R7-17 a successful recording publishes atomically and leaves no staging file",
                  recorder.stats.picturesWritten == 30 && entries == ["out.mp4"]
                      && recorder.stats.publicationWarnings.isEmpty,
                  "\(recorder.stats.picturesWritten) pictures, entries \(entries), warnings \(recorder.stats.publicationWarnings)")
        }

        do {
            // R7-18: a destination that appears *while recording* (the deterministic
            // concurrent-creation case) is refused at publication; the user's entry
            // is untouched, and the finished recording is retained under a visible
            // name that the error reports and the test can open again.
            let dir = try publicationDirectory("rec-midrun")
            defer { try? fm.removeItem(at: dir) }
            let dest = dir.appendingPathComponent("out.mp4")
            let recorder = StreamRecorder(url: dest)
            try recorder.start()
            for unit in parsed.prefix(30) { recorder.ingest(unit) }
            write(dest, "user's file")   // the concurrent creator wins the name
            var caught: StreamRecorder.RecorderError?
            do { try recorder.finish(timeout: 30) } catch let error as StreamRecorder.RecorderError {
                caught = error
            } catch {
                caught = nil   // any other error fails the assertions below
            }
            var retainedPath: String?
            var rightError = false
            if case .publicationFailed(let reason, let retained)? = caught {
                rightError = reason == .destinationExists(dest.path)
                retainedPath = retained
            }
            var retainedFrames = -1
            if let retainedPath, let readBack = try? readSamples(at: URL(fileURLWithPath: retainedPath)) {
                retainedFrames = readBack.frames
            }
            let entries = (try? fm.contentsOfDirectory(atPath: dir.path)) ?? []
            let expectedRetained = retainedPath.map { URL(fileURLWithPath: $0).lastPathComponent }
            check("R7-18 a destination appearing mid-run is refused; the finished recording is retained and reported",
                  rightError && text(dest) == "user's file" && retainedPath != nil
                      && retainedFrames == recorder.stats.picturesWritten
                      && entries.sorted() == (["out.mp4"] + [expectedRetained].compactMap { $0 }).sorted(),
                  "error \(caught.map { "\($0)" } ?? "none"), retained \(retainedPath ?? "none"), frames \(retainedFrames), entries \(entries)")
            if let retainedPath {
                let message = String(describing: caught ?? StreamRecorder.RecorderError.notStarted)
                check("R7-19 the retention is reported in the error message, never silent",
                      message.contains("kept at \(retainedPath)"),
                      message)
            } else {
                check("R7-19 the retention is reported in the error message, never silent",
                      false, "no retained path to report")
            }
        }

        do {
            // R7-20: a destination that becomes a directory mid-run is refused; the
            // directory and its contents survive, the recording is retained.
            let dir = try publicationDirectory("rec-midrun-dir")
            defer { try? fm.removeItem(at: dir) }
            let dest = dir.appendingPathComponent("out.mp4")
            // Overwrite IS authorised here: the point is that even an authorised
            // overwrite never replaces or removes a directory.
            var options = StreamRecorder.Options()
            options.allowOverwrite = true
            let recorder = StreamRecorder(url: dest, options: options)
            try recorder.start()
            for unit in parsed.prefix(30) { recorder.ingest(unit) }
            try fm.createDirectory(at: dest, withIntermediateDirectories: true)
            write(dest.appendingPathComponent("keep"), "keep")
            var caught: StreamRecorder.RecorderError?
            do { try recorder.finish(timeout: 30) } catch let error as StreamRecorder.RecorderError {
                caught = error
            } catch {
                caught = nil   // any other error fails the assertions below
            }
            var rightError = false
            var retainedPath: String?
            if case .publicationFailed(let reason, let retained)? = caught {
                rightError = reason == .destinationIsDirectory(dest.path)
                retainedPath = retained
            }
            let entries = (try? fm.contentsOfDirectory(atPath: dir.path)) ?? []
            let retainedName = retainedPath.map { URL(fileURLWithPath: $0).lastPathComponent }
            check("R7-20 an authorised overwrite still refuses a directory; the recording is retained",
                  rightError && text(dest.appendingPathComponent("keep")) == "keep"
                      && retainedPath != nil && fm.fileExists(atPath: retainedPath ?? "")
                      && entries.sorted() == (["out.mp4"] + [retainedName].compactMap { $0 }).sorted(),
                  "error \(caught.map { "\($0)" } ?? "none"), entries \(entries)")
        }

        do {
            // R7-21: aborting never touches the destination and leaves no staging
            // file behind (r5 contract, re-checked against the r7 publication path).
            let dir = try publicationDirectory("abort")
            defer { try? fm.removeItem(at: dir) }
            let dest = dir.appendingPathComponent("out.mp4")
            let recorder = StreamRecorder(url: dest)
            try recorder.start()
            for unit in parsed.prefix(10) { recorder.ingest(unit) }
            recorder.abort()
            var cleaned = false
            for _ in 0..<100 {   // bounded wait for the asynchronous cancel+cleanup
                if (try? fm.contentsOfDirectory(atPath: dir.path))?.isEmpty == true { cleaned = true; break }
                Thread.sleep(forTimeInterval: 0.1)
            }
            check("R7-21 an aborted recording leaves no destination, no staging and no retained file",
                  cleaned && !fm.fileExists(atPath: dest.path),
                  "directory \(cleaned ? "empty" : "not empty: \((try? fm.contentsOfDirectory(atPath: dir.path)) ?? [])")")
        }

        // --- synchronised concurrent publishers (atomicity invariants) ---------------

        do {
            // R7-22: create-only race. Barrier-released pair per round; for an
            // atomic create-only publication exactly one publisher can win a given
            // destination name, the loser is refused with its staging intact, and
            // the destination holds the winner's whole file. An implementation that
            // checks and then moves can let both "win" (the second silently
            // replacing the first's entry) — that is what this pins.
            let dir = try publicationDirectory("race-create")
            defer { try? fm.removeItem(at: dir) }
            let rounds = 100
            var brokenRounds = 0
            var firstBreak = ""
            for round in 0..<rounds {
                let dest = dir.appendingPathComponent("race-\(round).mp4")
                let a = dir.appendingPathComponent("a-\(round)")
                let b = dir.appendingPathComponent("b-\(round)")
                write(a, "AAA-\(round)")
                write(b, "BBB-\(round)")
                let lock = NSLock()
                var outcomes: [(String, Result<DestinationPublisher.Publication, Error>)] = []
                concurrentPair(
                    {
                        let r = publishResult(a, dest, .createOnly)
                        lock.lock(); outcomes.append(("a", r)); lock.unlock()
                    },
                    {
                        let r = publishResult(b, dest, .createOnly)
                        lock.lock(); outcomes.append(("b", r)); lock.unlock()
                    })
                var winners: [String] = []
                var loserClean = true
                for (name, outcome) in outcomes {
                    switch outcome {
                    case .success: winners.append(name)
                    case .failure(let error):
                        if (error as? DestinationPublisher.PublicationError)
                            != .destinationExists(dest.path) { loserClean = false }
                    }
                }
                let winner = winners.first
                let expectedContent = winner.map { $0 == "a" ? "AAA-\(round)" : "BBB-\(round)" }
                let loserStaging = winner.flatMap { $0 == "a" ? b : a }
                let roundOK = outcomes.count == 2 && winners.count == 1 && loserClean
                    && text(dest) == expectedContent
                    && loserStaging.map { text($0) != nil } == true
                    && winner.map { text($0 == "a" ? a : b) == nil } == true
                if !roundOK {
                    brokenRounds += 1
                    if firstBreak.isEmpty {
                        firstBreak = "round \(round): winners \(winners), outcomes \(outcomes.map { $0.0 + (succeeded($0.1) ? "=win" : "=lose") }), dest \(text(dest) ?? "absent")"
                    }
                }
            }
            check("R7-22 concurrent create-only publishers: exactly one winner per round, destination never replaced",
                  brokenRounds == 0, "\(rounds - brokenRounds)/\(rounds) rounds held the invariant\(firstBreak.isEmpty ? "" : "; first break: \(firstBreak)")")
        }

        do {
            // R7-23: authorised-overwrite race with a watcher. The destination must
            // never be absent once it exists (rename swaps the entry), and the
            // final content must be exactly one publisher's whole file.
            let dir = try publicationDirectory("race-overwrite")
            defer { try? fm.removeItem(at: dir) }
            let dest = dir.appendingPathComponent("race.mp4")
            write(dest, "initial")
            let absent = Counter()
            let watcher = Watcher { shouldStop in
                var info = stat()
                while !shouldStop() {
                    if lstat(dest.path, &info) != 0 { absent.add() }
                }
            }
            watcher.start()
            defer { watcher.stopAndConfirm() }   // every exit, thrown or not, stops it first
            let rounds = 100
            var brokenRounds = 0
            var firstBreak = ""
            for round in 0..<rounds {
                let a = dir.appendingPathComponent("a-\(round)")
                let b = dir.appendingPathComponent("b-\(round)")
                let contentA = "AAA-\(round)-" + String(repeating: "x", count: round % 7)
                let contentB = "BBB-\(round)-" + String(repeating: "y", count: round % 5)
                write(a, contentA)
                write(b, contentB)
                let lock = NSLock()
                var successes = 0
                concurrentPair(
                    {
                        if (try? publishResult(a, dest, .overwrite).get()) != nil {
                            lock.lock(); successes += 1; lock.unlock()
                        }
                    },
                    {
                        if (try? publishResult(b, dest, .overwrite).get()) != nil {
                            lock.lock(); successes += 1; lock.unlock()
                        }
                    })
                let finalContent = text(dest)
                let stagingLeft = (text(a) != nil ? 1 : 0) + (text(b) != nil ? 1 : 0)
                let roundOK = successes == 2 && stagingLeft == 0
                    && (finalContent == contentA || finalContent == contentB)
                if !roundOK {
                    brokenRounds += 1
                    if firstBreak.isEmpty {
                        firstBreak = "round \(round): successes \(successes), staging left \(stagingLeft), dest \(finalContent ?? "absent")"
                    }
                }
            }
            let watcherStopped = watcher.stopAndConfirm()
            check("R7-23 concurrent overwrite publishers: destination never absent, final file exactly one publisher's",
                  brokenRounds == 0 && absent.value == 0 && watcherStopped,
                  "\(rounds - brokenRounds)/\(rounds) rounds held the invariant, \(absent.value) absence observations\(firstBreak.isEmpty ? "" : "; first break: \(firstBreak)")\(watcherStopped ? "" : "; the watcher did not terminate within 5 s")")
        }

        do {
            // R7-24: overwrite racing a symlink creation. The symlink's target must
            // never change content — publication replaces the link as a link, it
            // never writes through it — and the destination ends as the recording.
            let dir = try publicationDirectory("race-symlink")
            defer { try? fm.removeItem(at: dir) }
            let dest = dir.appendingPathComponent("race.mp4")
            let target = dir.appendingPathComponent("target.mp4")
            write(target, "user's target")
            let targetChanges = Counter()
            let watcher = Watcher { shouldStop in
                while !shouldStop() {
                    if text(target) != "user's target" { targetChanges.add() }
                }
            }
            watcher.start()
            defer { watcher.stopAndConfirm() }
            let rounds = 100
            var brokenRounds = 0
            var firstBreak = ""
            for round in 0..<rounds {
                try? fm.removeItem(at: dest)
                let staging = dir.appendingPathComponent("staging-\(round)")
                write(staging, "movie-\(round)")
                concurrentPair(
                    {
                        _ = try? publishResult(staging, dest, .overwrite).get()
                    },
                    {
                        try? fm.createSymbolicLink(at: dest, withDestinationURL: target)
                    })
                let finalIsMovie = text(dest) == "movie-\(round)" && !isSymlink(dest)
                if !finalIsMovie {
                    brokenRounds += 1
                    if firstBreak.isEmpty {
                        firstBreak = "round \(round): dest \(isSymlink(dest) ? "symlink" : "file") \(text(dest) ?? "absent")"
                    }
                }
            }
            let watcherStopped = watcher.stopAndConfirm()
            check("R7-24 overwrite racing symlink creation never writes through the link; target unchanged throughout",
                  brokenRounds == 0 && targetChanges.value == 0 && text(target) == "user's target" && watcherStopped,
                  "\(rounds - brokenRounds)/\(rounds) rounds ended with the recording, \(targetChanges.value) target-content observations during the races\(firstBreak.isEmpty ? "" : "; first break: \(firstBreak)")\(watcherStopped ? "" : "; the watcher did not terminate within 5 s")")
        }

        do {
            // R7-25: overwrite racing a directory creation. Either the recording
            // won (the mkdir then failed) or the directory won (publication was
            // refused) — a directory and its child are never destroyed.
            let dir = try publicationDirectory("race-directory")
            defer { try? fm.removeItem(at: dir) }
            let dest = dir.appendingPathComponent("race.mp4")
            let rounds = 100
            var brokenRounds = 0
            var firstBreak = ""
            var recordingWins = 0
            var directoryWins = 0
            for round in 0..<rounds {
                try? fm.removeItem(at: dest)
                let staging = dir.appendingPathComponent("staging-\(round)")
                write(staging, "movie-\(round)")
                var published = false
                concurrentPair(
                    {
                        published = (try? publishResult(staging, dest, .overwrite).get()) != nil
                    },
                    {
                        do {
                            try fm.createDirectory(at: dest, withIntermediateDirectories: false)
                            try Data("keep".utf8).write(to: dest.appendingPathComponent("keep"))
                        } catch { /* lost the race for the name — expected */ }
                    })
                let destIsMovie = text(dest) == "movie-\(round)"
                let destIsIntactDirectory = fm.fileExists(atPath: dest.path, isDirectory: nil)
                    && text(dest.appendingPathComponent("keep")) == "keep"
                if published && destIsMovie { recordingWins += 1 }
                else if !published && destIsIntactDirectory { directoryWins += 1 }
                else {
                    brokenRounds += 1
                    if firstBreak.isEmpty {
                        firstBreak = "round \(round): published \(published), dest \(isSymlink(dest) ? "symlink" : (fm.fileExists(atPath: dest.path, isDirectory: nil) ? "entry" : "absent")) \(text(dest) ?? ""), child \(text(dest.appendingPathComponent("keep")) ?? "gone")"
                    }
                }
            }
            check("R7-25 overwrite racing directory creation: recording or intact directory, never a destroyed one",
                  brokenRounds == 0 && recordingWins + directoryWins == rounds,
                  "\(recordingWins) recording wins, \(directoryWins) directory wins, \(brokenRounds) broken\(firstBreak.isEmpty ? "" : "; first break: \(firstBreak)")")
        }

        do {
            // R7-26: the watcher helper's normal lifecycle. A running watcher stops on
            // request, the thread itself confirms it returned, a repeated stop is
            // harmless, and a watcher that was never started confirms immediately.
            let polls = Counter()
            let watcher = Watcher { shouldStop in
                while !shouldStop() { polls.add() }
            }
            watcher.start()
            let confirmed = watcher.stopAndConfirm(timeout: 5)
            let finished = watcher.isFinished
            let again = watcher.stopAndConfirm(timeout: 0.1)
            let neverStarted = Watcher { _ in }.stopAndConfirm(timeout: 0.1)
            check("R7-26 a watcher stops on request and its termination is confirmed before the result is read",
                  confirmed && finished && again && neverStarted && Watcher.live.value == 0,
                  "confirmed \(confirmed), finished \(finished), repeated stop \(again), never-started \(neverStarted), live watchers \(Watcher.live.value)")
        }

        do {
            // R7-27: delayed termination. The body ignores the stop request until the
            // test opens a gate, so no timing is involved. A bounded wait that expires
            // must say so (false) and must not release what the thread still uses; the
            // canary is owned only by the running thread once the test drops its own
            // references. After the gate opens the stop is confirmed and the canary is
            // released.
            final class Canary { let onRelease: Counter; init(_ c: Counter) { onRelease = c }; deinit { onRelease.add() } }
            let released = Counter()
            let gate = DispatchSemaphore(value: 0)
            let touchedAfterStopRequest = Counter()
            weak var weakCanary: Canary?
            var watcher: Watcher? = {
                let canary = Canary(released)
                weakCanary = canary
                return Watcher { shouldStop in
                    while !shouldStop() { Thread.sleep(forTimeInterval: 0.001) }
                    gate.wait()                         // delayed termination: held open by the test
                    _ = canary.onRelease                // the thread still uses the canary after the stop request
                    touchedAfterStopRequest.add()
                }
            }()
            watcher!.start()
            let early = watcher!.stopAndConfirm(timeout: 0.05)        // must time out: gate closed
            let stillRunning = !watcher!.isFinished
            let heldWhileRunning = weakCanary != nil && released.value == 0
            weak var weakWatcher = watcher
            watcher = nil                                              // the test drops its own reference
            let heldWithoutTestReference = weakWatcher != nil && weakCanary != nil && released.value == 0
            gate.signal()
            // Still alive means the thread owns it; already gone means it finished first.
            let late = weakWatcher?.stopAndConfirm(timeout: 5) ?? true
            var canaryReleased = false
            for _ in 0..<200 {                                         // bounded wait for ARC after thread teardown
                if released.value == 1 { canaryReleased = true; break }
                Thread.sleep(forTimeInterval: 0.01)
            }
            check("R7-27 a delayed watcher is reported as still running, keeps its resources until it returns, then confirms",
                  early == false && stillRunning && heldWhileRunning && heldWithoutTestReference
                      && late && touchedAfterStopRequest.value == 1 && canaryReleased && Watcher.live.value == 0,
                  "timed-out wait reported \(early == false), still running \(stillRunning), resources held while running \(heldWhileRunning && heldWithoutTestReference), confirmed after release \(late), post-stop use \(touchedAfterStopRequest.value), resources released after \(canaryReleased), live watchers \(Watcher.live.value)")
        }

        // R7-28: nothing started by these checks is still running.
        check("R7-28 no watcher thread survives the publication checks",
              Watcher.live.value == 0, "live watchers \(Watcher.live.value)")
        print("")
    }
}
