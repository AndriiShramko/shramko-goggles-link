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
                  "\(written) pictures, \(size ?? 0) bytes")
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

        // C6: malformed input never crashes and never writes garbage.
        do {
            let url2 = FileManager.default.temporaryDirectory
                .appendingPathComponent("gl-player-selftest-malformed-\(UUID().uuidString).mp4")
            let recorder = StreamRecorder(url: url2)
            try recorder.start()
            let garbageParser = AnnexBParser()
            let junk = garbageParser.feed(Data([0, 0, 0, 1, 0x41, 0x88, 0x11])) + garbageParser.flush()
            for unit in junk { recorder.ingest(unit) }
            try recorder.finish(timeout: 10)
            let empty = recorder.stats.picturesWritten == 0
            let missing = !FileManager.default.fileExists(atPath: url2.path)   // no half movie left behind
            check("C6 garbage input records nothing and leaves no file",
                  empty && missing,
                  "wrote \(recorder.stats.picturesWritten), file exists \(!missing)")
        } catch {
            check("C6 garbage input records nothing", false, "\(error)")
        }

        // C7: finishing twice is an error, not a crash; work after the end is counted.
        do {
            let recorder = StreamRecorder(url: url)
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

        // C8: the pending buffer is bounded.
        do {
            let url3 = FileManager.default.temporaryDirectory
                .appendingPathComponent("gl-player-selftest-overflow-\(UUID().uuidString).mp4")
            var options = StreamRecorder.Options()
            options.maxPendingBytes = 4096   // smaller than one 320x180 key picture
            let tiny = StreamRecorder(url: url3, options: options)
            try tiny.start()
            for unit in parsed { tiny.ingest(unit) }
            try tiny.finish(timeout: 20)
            check("C8 an overflowing recorder drops within its bound and still finishes",
                  tiny.stats.picturesDroppedForOverflow > 0 && tiny.stats.picturesWritten < fixture.frames,
                  "dropped \(tiny.stats.picturesDroppedForOverflow), wrote \(tiny.stats.picturesWritten)")
        } catch {
            check("C8 an overflowing recorder still finishes", false, "\(error)")
        }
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
                  player.stats.layerFailures > 0 || player.stats.picturesDisplayed > 0,
                  player.stats.layerFailures > 0
                      ? "display layer refused: \(player.stats.lastLayerFailure ?? "")"
                      : "\(player.stats.picturesDisplayed) enqueued to the layer")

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
    }

    /// Independent read-back through AVFoundation's own reader: the same class of evidence
    /// a player app would gather, and it does not trust the writer's own counters.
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
        var timestamps: [CMTime] = []
        var firstSampleBytes: Data?
        while let sample = output.copyNextSampleBuffer() {
            if frames == 0 {
                firstSampleBytes = sampleBytes(sample)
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
            firstSampleBytes: firstSampleBytes)
    }

    private static func sampleBytes(_ sample: CMSampleBuffer) -> Data? {
        guard let block = sample.dataBuffer else { return nil }
        var length = 0
        var pointer: UnsafeMutablePointer<Int8>?
        guard CMBlockBufferGetDataPointer(block, atOffset: 0, lengthAtOffsetOut: nil, totalLengthOut: &length, dataPointerOut: &pointer) == kCMBlockBufferNoErr,
              let pointer else { return nil }
        return Data(bytes: pointer, count: length)
    }
}
