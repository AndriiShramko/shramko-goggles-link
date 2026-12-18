// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// MAC-PIPELINE Stage B root-cause reproduction (offline, deterministic): the live
// camera uses a long GOP (Burst 1: 1 IDR in 415 pictures / 13.8 s). Joining mid-GOP,
// the receiver correctly withholds dependent pictures until a validated IDR; the
// player's sync window (10 s of stream = 300 pictures at 30 fps) is applied to the
// INITIAL join as well as recovery, so it expires before the next IDR arrives.
// These tests reproduce that with the production receiver+player+driver, challenge
// alternative explanations (the IDR itself is valid; data is present), and can use an
// explicitly supplied live capture (environment variable) when available. No timeout is
// widened here — this is evidence.
import CoreMedia
import Foundation
import VideoToolbox
import XCTest
import GogglesLinkPlayback
import GogglesLinkPlayer
@testable import GogglesLinkReceive

final class LongGOPJoinTests: XCTestCase {
    private let rate = try! VideoRate.parse("30").get()

    /// Encode `frames` pictures with a single IDR at the start (long GOP).
    private func encodeLongGOP(frames: Int) throws -> Data {
        var session: VTCompressionSession?
        let created = VTCompressionSessionCreate(
            allocator: nil, width: 160, height: 90, codecType: kCMVideoCodecType_H264,
            encoderSpecification: nil, imageBufferAttributes: nil,
            compressedDataAllocator: nil, outputCallback: nil, refcon: nil,
            compressionSessionOut: &session)
        guard created == noErr, let session else { throw EncErr.create }
        defer { VTCompressionSessionInvalidate(session) }
        VTSessionSetProperty(session, key: kVTCompressionPropertyKey_ProfileLevel,
                             value: kVTProfileLevel_H264_Baseline_AutoLevel)
        VTSessionSetProperty(session, key: kVTCompressionPropertyKey_AllowFrameReordering, value: kCFBooleanFalse)
        VTSessionSetProperty(session, key: kVTCompressionPropertyKey_MaxKeyFrameInterval, value: (frames + 10) as CFNumber)
        VTCompressionSessionPrepareToEncodeFrames(session)
        let box = Box()
        for i in 0..<frames {
            var pixel: CVPixelBuffer?
            CVPixelBufferCreate(nil, 160, 90, kCVPixelFormatType_420YpCbCr8Planar, nil, &pixel)
            guard let pixel else { throw EncErr.create }
            CVPixelBufferLockBaseAddress(pixel, [])
            if let base = CVPixelBufferGetBaseAddressOfPlane(pixel, 0) {
                let stride = CVPixelBufferGetBytesPerRowOfPlane(pixel, 0)
                for row in 0..<90 { memset(base.advanced(by: row * stride), Int32((i + row) & 0xFF), 160) }
            }
            CVPixelBufferUnlockBaseAddress(pixel, [])
            let sig = DispatchSemaphore(value: 0)
            VTCompressionSessionEncodeFrame(session, imageBuffer: pixel,
                presentationTimeStamp: CMTime(value: CMTimeValue(i), timescale: 30),
                duration: CMTime(value: 1, timescale: 30), frameProperties: nil, infoFlagsOut: nil) { st, _, sample in
                defer { sig.signal() }
                guard st == noErr, let sample, let fmt = sample.formatDescription,
                      let d = Self.annexB(sample) else { return }
                box.add(d, idr: Self.hasIDR(d), sets: Self.sets(fmt))
            }
            _ = sig.wait(timeout: .now() + .milliseconds(500))
        }
        let (units, sets) = box.result
        var out = Data()
        for (u, idr) in units {
            if idr { for s in sets { out.append(Data([0, 0, 0, 1])); out.append(s) } }
            out.append(u)
        }
        return out
    }
    enum EncErr: Error { case create }
    final class Box: @unchecked Sendable {
        private let lock = NSLock(); private var units: [(Data, Bool)] = []; private var sets: [Data] = []
        func add(_ d: Data, idr: Bool, sets s: [Data]) { lock.lock(); if sets.isEmpty { sets = s }; units.append((d, idr)); lock.unlock() }
        var result: ([(Data, Bool)], [Data]) { lock.lock(); defer { lock.unlock() }; return (units, sets) }
    }
    static func hasIDR(_ d: Data) -> Bool {
        let b = [UInt8](d); var i = 0
        while i + 3 < b.count { if b[i] == 0 && b[i+1] == 0 && b[i+2] == 1 && b[i+3] & 0x1F == 5 { return true }; i += 1 }
        return false
    }
    static func sets(_ fmt: CMVideoFormatDescription) -> [Data] {
        var out: [Data] = []; var count = 0
        CMVideoFormatDescriptionGetH264ParameterSetAtIndex(fmt, parameterSetIndex: 0, parameterSetPointerOut: nil, parameterSetSizeOut: nil, parameterSetCountOut: &count, nalUnitHeaderLengthOut: nil)
        for i in 0..<count {
            var p: UnsafePointer<UInt8>?; var sz = 0
            guard CMVideoFormatDescriptionGetH264ParameterSetAtIndex(fmt, parameterSetIndex: i, parameterSetPointerOut: &p, parameterSetSizeOut: &sz, parameterSetCountOut: nil, nalUnitHeaderLengthOut: nil) == noErr, let p else { continue }
            out.append(Data(bytes: p, count: sz))
        }
        return out
    }
    static func annexB(_ sample: CMSampleBuffer) -> Data? {
        guard let block = CMSampleBufferGetDataBuffer(sample) else { return nil }
        let len = CMBlockBufferGetDataLength(block); var avcc = Data(count: len)
        guard avcc.withUnsafeMutableBytes({ CMBlockBufferCopyDataBytes(block, atOffset: 0, dataLength: len, destination: $0.baseAddress!) }) == kCMBlockBufferNoErr else { return nil }
        let b = [UInt8](avcc); var out = Data(); var pos = 0
        while pos + 4 <= b.count {
            let sz = Int(b[pos]) << 24 | Int(b[pos+1]) << 16 | Int(b[pos+2]) << 8 | Int(b[pos+3]); pos += 4
            guard sz > 0, pos + sz <= b.count else { break }
            out.append(Data([0, 0, 0, 1])); out.append(contentsOf: b[pos..<(pos+sz)]); pos += sz
        }
        return out
    }

    /// Split into NAL units (start-code delimited), returning (type, bytes-with-start-code).
    private func nals(_ data: Data) -> [(Int, Data)] {
        let b = [UInt8](data); var starts: [Int] = []; var i = 0
        while i + 3 < b.count {
            if b[i] == 0 && b[i+1] == 0 {
                if b[i+2] == 1 { starts.append(i + 3); i += 3; continue }
                if i + 4 < b.count && b[i+2] == 0 && b[i+3] == 1 { starts.append(i + 4); i += 4; continue }
            }
            i += 1
        }
        var out: [(Int, Data)] = []
        for (k, s) in starts.enumerated() {
            let end = k + 1 < starts.count ? starts[k+1] - (b[starts[k+1]-1] == 0 ? 4 : 3) : b.count
            guard s < end else { continue }
            out.append((Int(b[s] & 0x1F), data.subdata(in: s..<end)))
        }
        return out
    }

    /// Build a mid-GOP join: SPS/PPS present, the first IDR picture removed, P pictures kept.
    private func midGOP(_ stream: Data) -> Data {
        var out = Data(); var droppedIDR = false
        for (type, nal) in nals(stream) {
            if type == 7 || type == 8 { out.append(Data([0, 0, 0, 1])); out.append(nal); continue } // keep SPS/PPS
            if type == 5 && !droppedIDR { droppedIDR = true; continue }                            // drop first IDR
            if type == 9 { continue }                                                             // drop AUDs (re-added below)
            out.append(Data([0, 0, 0, 1])); out.append(nal)
        }
        return out
    }

    /// Drive receiver+driver+player over a stream; return (phase, delivered, decoded, withheld).
    private func run(_ stream: Data) -> (StreamPlayer.Phase, Int, Int, Int) {
        let session = ReceiveSession(rate: rate)
        let player = StreamPlayer(display: HeadlessDisplaySink(), scheduler: StreamPlayer.inlineScheduler)
        player.start()
        let driver = PlaybackBatchDriver(player: player, rate: rate)
        driver.beginJoin()
        let serialized = SerializedReceiveSession(session)
        var offset = 0
        let chunk = 4096
        while offset < stream.count {
            let end = min(offset + chunk, stream.count)
            let data = stream.subdata(in: offset..<end)
            offset = end
            guard let samples = try? serialized.feed(data) else { break }
            if !driver.handleBatch(samples, outcomes: serialized.outcomes, play: { player.ingest($0) }) { break }
            if case .failed = player.phase { break }
        }
        _ = try? serialized.finish()
        let stats = player.stats
        player.stop()
        return (player.phase, serialized.deliveredSamples, stats.picturesDecoded, serialized.outcomes.withheldPictures)
    }

    func testFullStreamWithIDRDecodes_IDRIsValid() throws {
        let stream = try encodeLongGOP(frames: 120)
        let (phase, delivered, decoded, _) = run(stream)
        // The IDR is valid and accepted; the stream decodes (real-encoder output varies
        // by a couple of pictures the receiver may exclude — the property is "decodes,
        // not a sync failure", not an exact encoder-dependent tally).
        XCTAssertGreaterThanOrEqual(delivered, 100, "the IDR is valid; the stream decodes")
        XCTAssertGreaterThanOrEqual(decoded, 100, "the decoder produces pictures (not a sync failure)")
        if case .failed = phase { XCTFail("a stream starting at its IDR must not fail") }
    }

    func testMidGOPJoinFailsTheInitialSyncWindow() throws {
        let stream = try encodeLongGOP(frames: 400)   // 1 IDR + 399 P, no second IDR
        let join = midGOP(stream)                      // SPS/PPS + P pictures, no IDR
        let (phase, delivered, decoded, withheld) = run(join)
        XCTAssertEqual(delivered, 0, "no validated IDR -> nothing delivered (correct validation)")
        XCTAssertEqual(decoded, 0)
        XCTAssertGreaterThan(withheld, 300, "the receiver withheld dependent pictures awaiting an IDR")
        guard case .failed(let reason) = phase else { return XCTFail("expected the initial sync window to fail, got \(phase)") }
        XCTAssertTrue(reason.contains("sync window"), "failure is the sync window: \(reason)")
    }

    func testRetainedLiveCapture_IDRValid_MidGOPJoinFails() throws {
        // Optional: a live capture explicitly supplied via GL_LONGGOP_CAPTURE. No capture is
        // bundled and no path is hardcoded; the test skips when the variable is unset.
        guard let path = ProcessInfo.processInfo.environment["GL_LONGGOP_CAPTURE"], !path.isEmpty else {
            throw XCTSkip("set GL_LONGGOP_CAPTURE to a live H.264 capture to run this optional test")
        }
        guard FileManager.default.fileExists(atPath: path) else {
            throw XCTSkip("GL_LONGGOP_CAPTURE does not name a present file")
        }
        let stream = try Data(contentsOf: URL(fileURLWithPath: path))
        // Full capture starts at its IDR: decodes (IDR valid, data present).
        let (phaseFull, deliveredFull, decodedFull, _) = run(stream)
        XCTAssertGreaterThan(deliveredFull, 400, "full live capture decodes (IDR valid)")
        if case .failed = phaseFull { XCTFail("full live capture must not fail") }
        // Mid-GOP join (first IDR removed): the initial sync window fails before any IDR.
        let join = midGOP(stream)
        let (phaseJoin, deliveredJoin, _, withheldJoin) = run(join)
        XCTAssertEqual(deliveredJoin, 0)
        XCTAssertGreaterThan(withheldJoin, 300)
        guard case .failed = phaseJoin else { return XCTFail("mid-GOP live join must fail the initial sync window, got \(phaseJoin)") }
    }

    /// A no-IDR live capture (optionally supplied via GL_BURSTB_CAPTURE): the receiver must
    /// withhold every picture because the capture contains NO IDR. Confirms correct withholding
    /// (no missed acquisition opportunity) and reports the receiver's own counters as evidence.
    /// Skips when the variable is unset; no capture is bundled and no path is hardcoded.
    func testBurstBReceiverWithholdsAllBecauseNoIDR() throws {
        guard let path = ProcessInfo.processInfo.environment["GL_BURSTB_CAPTURE"], !path.isEmpty else {
            throw XCTSkip("set GL_BURSTB_CAPTURE to a no-IDR live H.264 capture to run this optional test")
        }
        guard FileManager.default.fileExists(atPath: path) else {
            throw XCTSkip("GL_BURSTB_CAPTURE does not name a present file")
        }
        let stream = try Data(contentsOf: URL(fileURLWithPath: path))
        let session = ReceiveSession(rate: rate)
        var offset = 0
        var delivered = 0
        while offset < stream.count {
            let end = min(offset + 4096, stream.count)
            delivered += (try session.feed(stream.subdata(in: offset..<end))).count
            offset = end
        }
        delivered += (try session.finish()).count
        let o = session.outcomes
        FileHandle.standardError.write(Data(("BURST-B receiver: seen=\(o.picturesSeen) delivered=\(delivered) "
            + "leadIn=\(o.leadInPicturesExcluded) preSync=\(o.preSyncPicturesExcluded) "
            + "emitted=\(o.samplesEmitted) syncEstablished=\(o.syncEstablished) "
            + "paramChange=\(o.unsupportedParameterSetChangePictures) "
            + "frameNumDisc=\(o.frameNumDiscontinuitiesObserved) end=\(o.end)\n").utf8))
        XCTAssertEqual(delivered, 0, "no IDR in the capture -> nothing delivered (correct withholding)")
        XCTAssertFalse(o.syncEstablished, "no validated IDR -> origin never established")
        XCTAssertEqual(o.unsupportedParameterSetChangePictures, 0, "not a parameter-set rejection")
        XCTAssertGreaterThan(o.leadInPicturesExcluded + o.preSyncPicturesExcluded, 400,
                             "pictures withheld awaiting an IDR that never arrived")
    }
}