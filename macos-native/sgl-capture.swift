// sgl-capture - low-latency screen capture + H.264 encode for Shramko Goggles Link (macOS).
//
// ScreenCaptureKit hands over the screen already scaled to 1920x1080 by the GPU; VideoToolbox
// encodes it in real-time mode with no frame reordering, so pictures come out in the order they go in.
// Each encoded picture is written to stdout at once as one record:
//
//     "SGLF"  u32 length (LE)  u8 flags (bit0 = keyframe)  u64 capture time in microseconds (LE)
//     <length bytes: one Annex-B access unit = AUD, SPS/PPS on keyframes, slices>
//
// The capture time is on the host clock (mach absolute time), the same clock Python's
// time.monotonic() reads, so the sender can show how long a frame spent on the Mac.
//
// Build:  swiftc -O -o sgl-capture sgl-capture.swift        (see build.sh)
// Usage:  sgl-capture --fps 100 --bitrate 40000000 --display 0 --keyint 100 [--frames N] [--probe]
//         sgl-capture --list                 displays and windows that can be captured, as JSON on stdout
//         sgl-capture --list --thumbs DIR    also a small picture of each one (JPEG in DIR; macOS 14+)
//         sgl-capture --window ID ...        one window (ID from --list) instead of a whole display
//         sgl-capture --zoom 1.5 ...         the centre of the display, enlarged (displays only)
//         sgl-capture --annexb ...           plain Annex-B on stdout, no SGLF record headers
//                                            (what eyepiece_pc.py reads, like ffmpeg's output)
//
// Part of Shramko Goggles Link (AGPL-3.0-or-later).

import CoreMedia
import CoreVideo
import Foundation
import ImageIO
import ScreenCaptureKit
import VideoToolbox

struct Options {
    var fps = 100
    var bitrate = 40_000_000
    var maxFrameBytes = 0          // optional stock Virtual Flight burst budget
    var testPattern = false       // deterministic local encoder check; no screen or USB
    var display = 0
    var window = 0                 // window ID from --list; 0 = capture the display
    var zoom = 1.0                 // > 1: only the centre of the display (1/zoom of each side)
    var annexB = false             // raw access units on stdout, without the SGLF header
    var list = false
    var thumbs = ""                // --list: folder for a small picture of every display and window
    var keyint = 100
    var width = 1920
    var height = 1080
    var frames = 0
    var probe = false
    // tuning / measurement (see bench.sh)
    var lowLatency = false         // VideoToolbox low-latency rate control: measured on an M-series
                                   // Mac it drops half the pictures and makes the rest ~30x larger
    var profile = "high"           // baseline | main | high
    var realPTS = false            // timestamps from the clock instead of frame index / fps
    var repeatFrames = true        // repeat the last picture while the screen is still
    var seconds = 0.0              // stop after this long and print a RESULT line to stderr
    var label = ""
}

/// Counters for --seconds runs: how many pictures, how long the encoder takes, how big they are.
final class Stats {
    private let lock = NSLock()
    private var captured = 0, repeated = 0, emitted = 0, bytes = 0
    private var callNanos: UInt64 = 0, latencyNanos: UInt64 = 0
    private let start = DispatchTime.now().uptimeNanoseconds

    func input(repeated isRepeat: Bool, callNanos n: UInt64) {
        lock.lock()
        if isRepeat { repeated += 1 } else { captured += 1 }
        callNanos += n
        lock.unlock()
    }

    func output(latencyNanos n: UInt64, bytes b: Int) {
        lock.lock()
        emitted += 1
        latencyNanos += n
        bytes += b
        lock.unlock()
    }

    func report(label: String) {
        lock.lock()
        let secs = max(Double(DispatchTime.now().uptimeNanoseconds - start) / 1e9, 0.001)
        let inputs = max(captured + repeated, 1)
        let outs = max(emitted, 1)
        let line = String(format: "RESULT %@  out %.1f fps | screen %.1f fps | repeats %.1f fps | encode call %.1f ms | encoder delay %.1f ms | %.0f KB/frame",
                          label, Double(emitted) / secs, Double(captured) / secs, Double(repeated) / secs,
                          Double(callNanos) / Double(inputs) / 1e6, Double(latencyNanos) / Double(outs) / 1e6,
                          Double(bytes) / Double(outs) / 1024.0)
        lock.unlock()
        logLine(line)
    }
}

let stats = Stats()

func parseOptions() -> Options {
    var o = Options()
    var it = CommandLine.arguments.dropFirst().makeIterator()
    while let a = it.next() {
        switch a {
        case "--probe": o.probe = true
        case "--fps": o.fps = Int(it.next() ?? "") ?? o.fps
        case "--bitrate": o.bitrate = Int(it.next() ?? "") ?? o.bitrate
        case "--max-frame-bytes": o.maxFrameBytes = max(0, Int(it.next() ?? "") ?? 0)
        case "--test-pattern": o.testPattern = true
        case "--display": o.display = Int(it.next() ?? "") ?? o.display
        case "--window": o.window = Int(it.next() ?? "") ?? o.window
        case "--zoom": o.zoom = Double(it.next() ?? "") ?? o.zoom
        case "--annexb": o.annexB = true
        case "--list": o.list = true
        case "--thumbs": o.thumbs = it.next() ?? o.thumbs
        case "--keyint": o.keyint = Int(it.next() ?? "") ?? o.keyint
        case "--width": o.width = Int(it.next() ?? "") ?? o.width
        case "--height": o.height = Int(it.next() ?? "") ?? o.height
        case "--frames": o.frames = Int(it.next() ?? "") ?? o.frames
        case "--no-lowlatency": o.lowLatency = false
        case "--lowlatency": o.lowLatency = true
        case "--profile": o.profile = it.next() ?? o.profile
        case "--pts-real": o.realPTS = true
        case "--no-repeat": o.repeatFrames = false
        case "--seconds": o.seconds = Double(it.next() ?? "") ?? o.seconds
        case "--label": o.label = it.next() ?? o.label
        default: break
        }
    }
    if o.fps < 1 { o.fps = 60 }
    if o.keyint < 1 { o.keyint = o.fps }
    if o.probe && o.frames == 0 { o.frames = 5 }
    return o
}

func logLine(_ s: String) {
    FileHandle.standardError.write((s + "\n").data(using: .utf8)!)
}

func nowMicros() -> UInt64 {
    return DispatchTime.now().uptimeNanoseconds / 1000
}

func writeAll(_ bytes: [UInt8]) {
    bytes.withUnsafeBytes { buf in
        guard let base = buf.baseAddress else { return }
        var done = 0
        while done < buf.count {
            let n = write(1, base + done, buf.count - done)
            if n <= 0 { exit(0) }          // the reader went away
            done += n
        }
    }
}

struct EncodedUnit {
    let bytes: [UInt8]
    let key: Bool
    let idr: Bool
}

// The output handler can run on VideoToolbox's queue. CompleteFrames joins the
// submitted frame, and the lock also makes its result handoff explicit.
final class EncodeResult: @unchecked Sendable {
    private let lock = NSLock()
    private var sample: CMSampleBuffer?
    private var status: OSStatus = noErr

    func store(_ status: OSStatus, _ sample: CMSampleBuffer?) {
        lock.lock()
        self.status = status
        self.sample = sample
        lock.unlock()
    }

    func take() -> (OSStatus, CMSampleBuffer?) {
        lock.lock()
        defer { lock.unlock() }
        return (status, sample)
    }
}

final class Encoder {
    private var session: VTCompressionSession?
    private let opts: Options
    private var frameIndex: Int64 = 0
    private var emitted = 0
    private var repaired = 0
    private var attempts = 0
    private var largestSent = 0
    private var supportsFrameQP = false
    // Two QPs between keyframes. A game drawn at 60 fps and sent at 100 has an unchanged picture after
    // most new ones; it costs almost nothing, and taken as a sign of room it made the next new picture
    // finer until that one overflowed. New pictures learn only from new pictures (motionQP); unchanged
    // ones sharpen the still image on their own QP (stillQP), which starts again at every new picture.
    private var motionQP = 22
    private var stillQP = 22
    private var repeats = 0
    private var rescuedRepeats = 0
    // QP at which the last keyframe fitted. Keyframes start there: started at the QP of the pictures
    // between them they are many times too large, and the retry ladder lands on the coarsest QP.
    private var keyFrameQP = 40
    private var byteCredit = 0.0
    private var rateClock: UInt64 = 0
    private var firstOutput: UInt64 = 0
    private var outputBytes = 0
    private var lastOutputQP = 0
    private var softened = 0
    private var transfer: VTPixelTransferSession?
    private let startCode: [UInt8] = [0, 0, 0, 1]
    // Below this the picture does not look better and a still screen costs megabytes per keyframe attempt.
    static let finestQP = 16

    init(opts: Options) throws {
        self.opts = opts
        // Optional low-latency rate control (--lowlatency); off by default, see Options.
        let lowLatency = [kVTVideoEncoderSpecification_EnableLowLatencyRateControl as String: true] as CFDictionary
        var created: VTCompressionSession?
        var status: OSStatus = -1
        if opts.lowLatency || opts.maxFrameBytes > 0 {
            status = VTCompressionSessionCreate(
                allocator: kCFAllocatorDefault, width: Int32(opts.width), height: Int32(opts.height),
                codecType: kCMVideoCodecType_H264, encoderSpecification: lowLatency,
                imageBufferAttributes: nil, compressedDataAllocator: nil,
                outputCallback: nil, refcon: nil, compressionSessionOut: &created)
        }
        if status != noErr || created == nil {
            if opts.lowLatency { logLine("low-latency encoder not available (\(status)); using the standard one") }
            created = nil
            status = VTCompressionSessionCreate(
                allocator: kCFAllocatorDefault, width: Int32(opts.width), height: Int32(opts.height),
                codecType: kCMVideoCodecType_H264, encoderSpecification: nil,
                imageBufferAttributes: nil, compressedDataAllocator: nil,
                outputCallback: nil, refcon: nil, compressionSessionOut: &created)
        }
        guard status == noErr, let s = created else {
            throw NSError(domain: "sgl-capture", code: Int(status),
                          userInfo: [NSLocalizedDescriptionKey: "cannot create the H.264 encoder (\(status))"])
        }
        session = s
        set(kVTCompressionPropertyKey_RealTime, kCFBooleanTrue)
        set(kVTCompressionPropertyKey_AllowFrameReordering, kCFBooleanFalse)
        var level = kVTProfileLevel_H264_High_AutoLevel
        if opts.profile == "baseline" { level = kVTProfileLevel_H264_Baseline_AutoLevel }
        if opts.profile == "main" { level = kVTProfileLevel_H264_Main_AutoLevel }
        if set(kVTCompressionPropertyKey_ProfileLevel, level) != noErr {
            set(kVTCompressionPropertyKey_ProfileLevel, kVTProfileLevel_H264_Main_AutoLevel)
        }
        // With a frame budget the keyframes are forced by us, counted in sent pictures. The encoder counts
        // rejected attempts too and would add its own keyframe, at the wrong QP, shortly before ours.
        set(kVTCompressionPropertyKey_MaxKeyFrameInterval,
            NSNumber(value: opts.maxFrameBytes > 0 ? opts.keyint * 8 : opts.keyint))
        set(kVTCompressionPropertyKey_ExpectedFrameRate, NSNumber(value: opts.fps))
        set(kVTCompressionPropertyKey_AverageBitRate, NSNumber(value: opts.bitrate))
        if opts.maxFrameBytes > 0 {
            var supported: Unmanaged<CFTypeRef>?
            let supportStatus = VTSessionCopyProperty(s, key: kVTCompressionPropertyKey_SupportsBaseFrameQP,
                                                      allocator: kCFAllocatorDefault, valueOut: &supported)
            let supportValue = supported?.takeRetainedValue()
            supportsFrameQP = supportStatus == noErr && (supportValue as? NSNumber)?.boolValue == true
            logLine("stock encoder: per-frame QP supported=\(supportsFrameQP)")
            guard supportsFrameQP else {
                throw NSError(domain: "sgl-capture", code: 8, userInfo:
                    [NSLocalizedDescriptionKey: "This Mac encoder does not support per-frame H.264 quality control"])
            }
            // Start every source frame without the old persistent QP floor.
            // Only a measured oversize retries this source frame at higher QP.
            let qpStatus = set(kVTCompressionPropertyKey_MinAllowedFrameQP, NSNumber(value: 0))
            if qpStatus != noErr {
                throw NSError(domain: "sgl-capture", code: Int(qpStatus), userInfo:
                    [NSLocalizedDescriptionKey: "per-frame H.264 compression is unavailable on this encoder"])
            }
            logLine("stock encoder: per-frame budget \(opts.maxFrameBytes) bytes, target \(opts.bitrate) bit/s @\(opts.fps)")
            let rateStatus = set(kVTCompressionPropertyKey_DataRateLimits,
                [NSNumber(value: opts.maxFrameBytes), NSNumber(value: 1.0 / Double(opts.fps))] as CFArray)
            if rateStatus != noErr { logLine("stock frame budget not supported (\(rateStatus)); sender guard remains active") }
        }
        // Newer systems only; passed by name so this still compiles against older SDKs, ignored if unknown.
        set("ReferenceBufferCount" as CFString, NSNumber(value: 1))
        set("PrioritizeEncodingSpeedOverQuality" as CFString, kCFBooleanTrue)
        set("MaxFrameDelayCount" as CFString, NSNumber(value: 0))
        VTCompressionSessionPrepareToEncodeFrames(s)
    }

    @discardableResult
    private func set(_ key: CFString, _ value: CFTypeRef) -> OSStatus {
        guard let s = session else { return -1 }
        return VTSessionSetProperty(s, key: key, value: value)
    }

    func encode(_ pixelBuffer: CVPixelBuffer, captureMicros: UInt64, isRepeat: Bool = false) {
        if opts.maxFrameBytes > 0 {
            encodeBudgeted(pixelBuffer, captureMicros: captureMicros, isRepeat: isRepeat)
            return
        }
        guard let s = session else { return }
        let began = DispatchTime.now().uptimeNanoseconds
        var pts = CMTime(value: frameIndex, timescale: CMTimeScale(opts.fps))
        if opts.realPTS {
            pts = CMTime(value: Int64(began / 1000), timescale: 1_000_000)
        }
        var props: CFDictionary?
        if frameIndex % Int64(opts.keyint) == 0 {
            props = [kVTEncodeFrameOptionKey_ForceKeyFrame as String: true] as CFDictionary
        }
        frameIndex += 1
        // VideoToolbox's data-rate limits need source timing. Supply the frame
        // duration for stock video, where oversized access units cannot be sent.
        let duration = opts.maxFrameBytes > 0 ? CMTime(value: 1, timescale: CMTimeScale(opts.fps)) : CMTime.invalid
        let status = VTCompressionSessionEncodeFrame(
            s, imageBuffer: pixelBuffer, presentationTimeStamp: pts, duration: duration,
            frameProperties: props, infoFlagsOut: nil
        ) { [weak self] status, _, sampleBuffer in
            guard status == noErr, let sb = sampleBuffer, let me = self else { return }
            me.emit(sb, captureMicros: captureMicros, began: began)
        }
        stats.input(repeated: isRepeat, callNanos: DispatchTime.now().uptimeNanoseconds - began)
        if status != noErr {
            logLine("encode failed: \(status)")
        }
    }

    private func encodeBudgeted(_ pixelBuffer: CVPixelBuffer, captureMicros: UInt64, isRepeat: Bool) {
        guard let s = session else { return }
        let began = DispatchTime.now().uptimeNanoseconds
        if rateClock == 0 { byteCredit = Double(opts.maxFrameBytes) }
        else {
            byteCredit += Double(began - rateClock) / 1e9 * Double(opts.bitrate) / 8.0
        }
        byteCredit = min(Double(opts.maxFrameBytes), byteCredit)
        rateClock = began
        let frameLimit = max(1, Int(byteCredit))
        let scheduledKey = emitted % opts.keyint == 0
        let between = isRepeat ? stillQP : motionQP
        var qp = scheduledKey ? max(between, keyFrameQP) : between
        if isRepeat { repeats += 1 }
        var source = pixelBuffer
        var scale = 1
        for attempt in 0..<12 {
            let pts = CMTime(value: frameIndex, timescale: CMTimeScale(opts.fps))
            frameIndex += 1 // VT requires strictly increasing PTS, including rejected attempts
            let properties = [kVTEncodeFrameOptionKey_ForceKeyFrame: scheduledKey || attempt > 0,
                              kVTEncodeFrameOptionKey_BaseFrameQP: qp] as [CFString: Any] as CFDictionary
            let result = EncodeResult()
            let status = VTCompressionSessionEncodeFrame(s, imageBuffer: source, presentationTimeStamp: pts,
                duration: CMTime(value: 1, timescale: CMTimeScale(opts.fps)), frameProperties: properties,
                infoFlagsOut: nil) { status, _, sample in result.store(status, sample) }
            let completed = VTCompressionSessionCompleteFrames(s, untilPresentationTimeStamp: pts)
            let (outputStatus, sample) = result.take()
            guard status == noErr, completed == noErr, outputStatus == noErr, let sample = sample,
                  let unit = accessUnit(sample) else {
                logLine("per-frame encode failed: submit=\(status), complete=\(completed), output=\(outputStatus)")
                exit(5)
            }
            attempts += 1
            // A rejected picture has changed the encoder's reference state.
            // Retrying as a verified IDR resets that state for the receiver.
            if unit.bytes.count <= frameLimit && (attempt == 0 || unit.idr) {
                if attempt > 0 { repaired += 1 }
                if scale > 1 { softened += 1 }
                let pressure = Double(unit.bytes.count) / Double(frameLimit)
                if unit.idr {
                    // Aim the next keyframe at about 80 % of the limit (the size halves every 6 QP);
                    // come down at most 3 a time, a miss costs a second encode.
                    let ideal = qp + Int((6 * log2(max(pressure, 0.01) / 0.8)).rounded(.up))
                    keyFrameQP = min(51, max(Encoder.finestQP, max(ideal, qp - 3)))
                }
                if unit.idr {
                    // The pictures after a keyframe refine it step by step. Much finer at once and the
                    // first of them carries the whole difference and overflows.
                    motionQP = max(Encoder.finestQP, qp - 2)
                    stillQP = motionQP
                    if attempt > 0 && isRepeat { rescuedRepeats += 1 }
                } else {
                    // Hold the in-between pictures near 60 % of the limit (the size halves every 6 QP), so
                    // a busier picture still fits. Finer in small steps, coarser at once: every overflow
                    // costs a coarse keyframe, which is what shows as a jump in quality on moving pictures.
                    let ideal = (6 * log2(max(pressure, 0.01) / 0.6)).rounded()
                    let next = min(51, max(Encoder.finestQP, qp + Int(min(8, max(-4, ideal)))))
                    if isRepeat { stillQP = next } else { motionQP = next; stillQP = next }
                }
                largestSent = max(largestSent, unit.bytes.count)
                lastOutputQP = qp
                byteCredit -= Double(unit.bytes.count)
                stats.input(repeated: isRepeat, callNanos: DispatchTime.now().uptimeNanoseconds - began)
                emit(unit, captureMicros: captureMicros, began: began)
                return
            }
            let ratio = max(Double(unit.bytes.count) / (Double(frameLimit) * 0.85), 1.0)
            let increase = max(3, Int(ceil(8 * log2(ratio))))
            // The retry is a keyframe: the size of a rejected in-between picture says little about it.
            let nextQP = attempt == 0 && !unit.idr ? max(keyFrameQP, min(51, qp + 3)) : min(51, max(28, qp + increase))
            logLine("FRAME_RETRY bytes=\(unit.bytes.count) qp=\(qp) next_qp=\(nextQP) idr=\(unit.idr)")
            if qp == 51 {
                // Some noise/detail cannot fit even at the strongest H.264
                // quantizer. Reduce detail for this source frame only while
                // keeping the encoded dimensions exactly 1920x1080.
                if scale >= 8 { break }
                scale *= 2
                do { source = try soften(pixelBuffer, scale: scale) }
                catch { logLine("cannot fit complex frame: \(error.localizedDescription)"); exit(7) }
                qp = 46
                continue
            }
            qp = nextQP
        }
        // Never leak an oversize AU or a reference to an untransmitted frame.
        logLine("Encoded frames exceed the Virtual Flight size limit even at maximum frame compression")
        exit(7)
    }

    private func soften(_ source: CVPixelBuffer, scale: Int) throws -> CVPixelBuffer {
        if transfer == nil { VTPixelTransferSessionCreate(allocator: kCFAllocatorDefault, pixelTransferSessionOut: &transfer) }
        guard let transfer = transfer else { throw NSError(domain: "sgl-capture", code: 9) }
        let small = try makeNV12(width: max(2, (opts.width / scale) & ~1), height: max(2, (opts.height / scale) & ~1))
        let restored = try makeNV12(width: opts.width, height: opts.height)
        let down = VTPixelTransferSessionTransferImage(transfer, from: source, to: small)
        let up = VTPixelTransferSessionTransferImage(transfer, from: small, to: restored)
        guard down == noErr && up == noErr else { throw NSError(domain: "sgl-capture", code: Int(down != noErr ? down : up)) }
        return restored
    }

    private func accessUnit(_ sb: CMSampleBuffer) -> EncodedUnit? {
        var key = true
        if let list = CMSampleBufferGetSampleAttachmentsArray(sb, createIfNecessary: false) as? [[CFString: Any]],
           let first = list.first,
           let notSync = first[kCMSampleAttachmentKey_NotSync] as? Bool, notSync {
            key = false
        }
        guard let block = CMSampleBufferGetDataBuffer(sb) else { return nil }
        let total = CMBlockBufferGetDataLength(block)
        if total <= 0 { return nil }
        var data = [UInt8](repeating: 0, count: total)
        if CMBlockBufferCopyDataBytes(block, atOffset: 0, dataLength: total, destination: &data) != noErr { return nil }

        var out = [UInt8]()
        out.reserveCapacity(total + 128)
        out += [0, 0, 0, 1, 0x09, 0xF0]                       // access unit delimiter
        var nalLength: Int32 = 4
        if let fmt = CMSampleBufferGetFormatDescription(sb) {
            var count = 0
            CMVideoFormatDescriptionGetH264ParameterSetAtIndex(
                fmt, parameterSetIndex: 0, parameterSetPointerOut: nil, parameterSetSizeOut: nil,
                parameterSetCountOut: &count, nalUnitHeaderLengthOut: &nalLength)
            if key {
                for i in 0..<count {                           // SPS, PPS in front of every keyframe
                    var p: UnsafePointer<UInt8>?
                    var n = 0
                    let st = CMVideoFormatDescriptionGetH264ParameterSetAtIndex(
                        fmt, parameterSetIndex: i, parameterSetPointerOut: &p, parameterSetSizeOut: &n,
                        parameterSetCountOut: nil, nalUnitHeaderLengthOut: nil)
                    if st == noErr, let p = p, n > 0 {
                        out += startCode
                        out += UnsafeBufferPointer(start: p, count: n)
                    }
                }
            }
        }
        let header = Int(nalLength) > 0 && Int(nalLength) <= 4 ? Int(nalLength) : 4
        var off = 0
        var idr = false
        while off + header <= total {                          // length-prefixed NAL units -> start codes
            var len = 0
            for k in 0..<header { len = (len << 8) | Int(data[off + k]) }
            off += header
            if len <= 0 || off + len > total { break }
            let type = data[off] & 0x1F
            if type == 5 { idr = true }
            if type != 9 && type != 7 && type != 8 {           // our own AUD / SPS / PPS are already in
                out += startCode
                out += data[off..<(off + len)]
            }
            off += len
        }
        return EncodedUnit(bytes: out, key: key, idr: idr)
    }

    private func emit(_ sb: CMSampleBuffer, captureMicros: UInt64, began: UInt64) {
        guard let unit = accessUnit(sb) else { return }
        emit(unit, captureMicros: captureMicros, began: began)
    }

    private func emit(_ unit: EncodedUnit, captureMicros: UInt64, began: UInt64) {
        let out = unit.bytes
        if opts.annexB {
            writeAll(out)
        } else {
            var record = [UInt8]()
            record.reserveCapacity(out.count + 17)
            record += Array("SGLF".utf8)
            var length = UInt32(out.count).littleEndian
            withUnsafeBytes(of: &length) { record += $0 }
            record.append(unit.key ? 1 : 0)
            var stamp = captureMicros.littleEndian
            withUnsafeBytes(of: &stamp) { record += $0 }
            record += out
            writeAll(record)
        }
        stats.output(latencyNanos: DispatchTime.now().uptimeNanoseconds - began, bytes: out.count)

        emitted += 1
        if opts.maxFrameBytes > 0 {
            if firstOutput == 0 { firstOutput = DispatchTime.now().uptimeNanoseconds }
            outputBytes += out.count
        }
        if opts.maxFrameBytes > 0 && (emitted % opts.fps == 0 || emitted == opts.frames) {
            let elapsed = max(Double(DispatchTime.now().uptimeNanoseconds - firstOutput) / 1e9, 0.001)
            let fps = String(format: "%.1f", Double(emitted - 1) / elapsed)
            let mbit = String(format: "%.2f", Double(outputBytes) * 8 / elapsed / 1e6)
            logLine("FRAME_BUDGET sent=\(emitted) unchanged=\(emitted - repaired) recompressed=\(repaired) softened=\(softened) repeats=\(repeats) recompressed_repeats=\(rescuedRepeats) attempts=\(attempts) max_bytes=\(largestSent) fps=\(fps) mbit=\(mbit) last_qp=\(lastOutputQP)")
        }
        if opts.frames > 0 && emitted >= opts.frames { exit(0) }
    }
}

// Test source for the same hardware encoder used by screen/window capture.
// Dense deterministic glyphs plus changes between keyframes exercise both IDR
// and P-picture retries. Pixels stay local; no screen permission or USB needed.
func makeNV12(width: Int, height: Int) throws -> CVPixelBuffer {
    var created: CVPixelBuffer?
    let status = CVPixelBufferCreate(kCFAllocatorDefault, width, height,
        kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange,
        [kCVPixelBufferIOSurfacePropertiesKey: [:]] as CFDictionary, &created)
    guard status == kCVReturnSuccess, let buffer = created else {
        throw NSError(domain: "sgl-capture", code: Int(status), userInfo:
            [NSLocalizedDescriptionKey: "cannot allocate the encoder test pattern"])
    }
    return buffer
}

func patternBuffer(_ opts: Options, variant: Int) throws -> CVPixelBuffer {
    let buffer = try makeNV12(width: opts.width, height: opts.height)
    CVPixelBufferLockBaseAddress(buffer, [])
    defer { CVPixelBufferUnlockBaseAddress(buffer, []) }
    let yPlane = CVPixelBufferGetBaseAddressOfPlane(buffer, 0)!.assumingMemoryBound(to: UInt8.self)
    let stride = CVPixelBufferGetBytesPerRowOfPlane(buffer, 0)
    for y in 0..<opts.height {
        for x in 0..<opts.width {
            let glyph = UInt32(((x / 8) * 37 + (y / 14) * 19 + variant * 47) % 97 + 1)
            let bits = glyph &* 0x45d9f3b
            let ink = y % 14 < 10 && x % 8 < 6 && ((bits >> UInt32((x % 8 + y % 14 * 3) % 24)) & 1) != 0
            yPlane[y * stride + x] = y < opts.height / 4 || variant == 2 ? (ink ? 216 : 24) : UInt8(24 + (x / 32 + y / 16) % 80)
        }
    }
    let uv = CVPixelBufferGetBaseAddressOfPlane(buffer, 1)!
    memset(uv, 128, CVPixelBufferGetBytesPerRowOfPlane(buffer, 1) * CVPixelBufferGetHeightOfPlane(buffer, 1))
    return buffer
}

func runPattern(_ opts: Options, encoder: Encoder) throws -> Never {
    let buffers = [try patternBuffer(opts, variant: 0), try patternBuffer(opts, variant: 1), try patternBuffer(opts, variant: 2)]
    let queue = DispatchQueue(label: "sgl.pattern", qos: .userInteractive)
    let timer = DispatchSource.makeTimerSource(queue: queue)
    var index = 0
    timer.schedule(deadline: .now(), repeating: 1.0 / Double(opts.fps), leeway: .microseconds(100))
    timer.setEventHandler {
        let variant = index == opts.fps / 2 ? 2 : (index / opts.fps) % 2
        encoder.encode(buffers[variant], captureMicros: nowMicros())
        index += 1
    }
    timer.resume()
    return withExtendedLifetime(timer) { dispatchMain() }
}

@available(macOS 12.3, *)
final class Capture: NSObject, SCStreamOutput, SCStreamDelegate {
    private let encoder: Encoder
    private let opts: Options
    private var stream: SCStream?
    private let queue = DispatchQueue(label: "sgl.capture", qos: .userInteractive)
    private var lastBuffer: CVPixelBuffer?
    private var lastEncodeNanos: UInt64 = 0
    private var lastCaptureMicros: UInt64 = 0
    private var generation: UInt64 = 0
    private var encodedGeneration: UInt64 = 0
    private var timer: DispatchSourceTimer?

    init(encoder: Encoder, opts: Options) {
        self.encoder = encoder
        self.opts = opts
    }

    func start() async throws {
        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
        guard !content.displays.isEmpty else {
            throw NSError(domain: "sgl-capture", code: 1, userInfo: [NSLocalizedDescriptionKey: "no display found"])
        }
        let display = content.displays[min(max(opts.display, 0), content.displays.count - 1)]
        var filter = SCContentFilter(display: display, excludingWindows: [])
        var what = "display \(display.displayID) (\(display.width)x\(display.height) points)"
        let cfg = SCStreamConfiguration()
        if opts.window != 0 {
            // One window, wherever it is and whatever covers it. It is scaled to fit 1920x1080 and
            // keeps its shape; the rest of the picture is black.
            guard let w = content.windows.first(where: { Int($0.windowID) == opts.window }) else {
                throw NSError(domain: "sgl-capture", code: 7, userInfo: [NSLocalizedDescriptionKey:
                    "window \(opts.window) not found (closed, minimised or on another desktop?)"])
            }
            filter = SCContentFilter(desktopIndependentWindow: w)
            what = "window \(w.windowID) \"\(w.title ?? "")\" of \(w.owningApplication?.applicationName ?? "?") "
                + "(\(Int(w.frame.width))x\(Int(w.frame.height)) points)"
        } else if opts.zoom > 1.0 {
            let w = Double(display.width) / opts.zoom, h = Double(display.height) / opts.zoom
            cfg.sourceRect = CGRect(x: (Double(display.width) - w) / 2, y: (Double(display.height) - h) / 2,
                                    width: w, height: h)
        }
        cfg.width = opts.width
        cfg.height = opts.height
        cfg.minimumFrameInterval = CMTime(value: 1, timescale: CMTimeScale(opts.fps))
        cfg.pixelFormat = kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange
        cfg.queueDepth = 3
        cfg.showsCursor = true
        cfg.backgroundColor = CGColor.black
        if #available(macOS 13.0, *) {
            cfg.scalesToFit = true
        }
        let s = SCStream(filter: filter, configuration: cfg, delegate: self)
        try s.addStreamOutput(self, type: .screen, sampleHandlerQueue: queue)
        try await s.startCapture()
        stream = s
        logLine("capturing \(what) -> \(opts.width)x\(opts.height) at up to \(opts.fps) fps")

        // The system only delivers frames when the screen changes. Repeat the last one when it has
        // been quiet for two frame intervals, so the goggles keep receiving a steady stream.
        let interval = 1.0 / Double(opts.fps)
        let t = DispatchSource.makeTimerSource(queue: queue)
        t.schedule(deadline: .now() + interval, repeating: interval, leeway: .milliseconds(1))
        t.setEventHandler { [weak self] in
            guard let me = self, let buffer = me.lastBuffer else { return }
            let now = DispatchTime.now().uptimeNanoseconds
            if me.opts.maxFrameBytes > 0 {
                // One clock for stock video: source callbacks only replace the
                // latest image. Timer events coalesce if encoding is slow, so
                // a missed tick cannot build a queue or a catch-up burst.
                let repeated = me.encodedGeneration == me.generation
                if repeated && !me.opts.repeatFrames { return }
                me.encoder.encode(buffer, captureMicros: me.lastCaptureMicros, isRepeat: repeated)
                me.encodedGeneration = me.generation
                me.lastEncodeNanos = now
                return
            }
            if !me.opts.repeatFrames { return }
            if now &- me.lastEncodeNanos >= UInt64(interval * 2.0 * 1_000_000_000) {
                me.lastEncodeNanos = now
                me.encoder.encode(buffer, captureMicros: now / 1000, isRepeat: true)
            }
        }
        t.resume()
        timer = t
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer sampleBuffer: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .screen, CMSampleBufferIsValid(sampleBuffer) else { return }
        if let list = CMSampleBufferGetSampleAttachmentsArray(sampleBuffer, createIfNecessary: false) as? [[SCStreamFrameInfo: Any]],
           let raw = list.first?[.status] as? Int,
           let status = SCFrameStatus(rawValue: raw), status != .complete {
            return                                             // idle / blank / suspended: no new picture
        }
        guard let pixelBuffer = CMSampleBufferGetImageBuffer(sampleBuffer) else { return }
        let pts = CMSampleBufferGetPresentationTimeStamp(sampleBuffer)
        var micros = nowMicros()
        if pts.isValid {
            let seconds = CMTimeGetSeconds(pts)
            if seconds > 0 { micros = UInt64(seconds * 1_000_000) }
        }
        lastBuffer = pixelBuffer
        lastCaptureMicros = micros
        generation += 1
        if opts.maxFrameBytes > 0 { return }
        lastEncodeNanos = DispatchTime.now().uptimeNanoseconds
        encoder.encode(pixelBuffer, captureMicros: micros)
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        logLine("screen capture stopped: \(error.localizedDescription)"
                + (opts.window != 0 ? " (was the window closed?)" : ""))
        exit(3)
    }
}

/// One still picture of a display or window, at most 640 points wide, written as JPEG. Returns the
/// path, or nil when it could not be made (macOS 13: no screenshot call; the list then has no pictures).
@available(macOS 12.3, *)
func thumbnail(_ filter: SCContentFilter, width: Int, height: Int, to path: String) async -> String? {
    guard #available(macOS 14.0, *), width > 0, height > 0 else { return nil }
    let cfg = SCStreamConfiguration()
    let scale = min(1.0, 640.0 / Double(width))
    cfg.width = max(Int(Double(width) * scale), 2)
    cfg.height = max(Int(Double(height) * scale), 2)
    cfg.showsCursor = false
    guard let image = try? await SCScreenshotManager.captureImage(contentFilter: filter, configuration: cfg),
          let dest = CGImageDestinationCreateWithURL(URL(fileURLWithPath: path) as CFURL,
                                                     "public.jpeg" as CFString, 1, nil) else { return nil }
    CGImageDestinationAddImage(dest, image, [kCGImageDestinationLossyCompressionQuality: 0.8] as CFDictionary)
    return CGImageDestinationFinalize(dest) ? path : nil
}

/// --list: what can be captured, as one JSON object on stdout:
///   {"displays": [{"index": 0, "id": 1, "width": 3440, "height": 1440}],
///    "windows":  [{"id": 1234, "app": "Safari", "title": "Apple", "width": 1200, "height": 800}]}
/// Windows: normal application windows on the current desktop, at least 160x120 points, front to back
/// as the system lists them.
@available(macOS 12.3, *)
func listContent() async throws {
    let content = try await SCShareableContent.excludingDesktopWindows(true, onScreenWindowsOnly: true)
    let me = ProcessInfo.processInfo.processIdentifier
    let thumbs = options.thumbs
    var displays = [[String: Any]]()
    for (i, d) in content.displays.enumerated() {
        var item: [String: Any] = ["index": i, "id": Int(d.displayID), "width": d.width, "height": d.height]
        if !thumbs.isEmpty, let path = await thumbnail(SCContentFilter(display: d, excludingWindows: []),
                                                       width: d.width, height: d.height,
                                                       to: "\(thumbs)/display-\(i).jpg") {
            item["thumb"] = path
        }
        displays.append(item)
    }
    var windows = [[String: Any]]()
    for w in content.windows {
        guard w.windowLayer == 0, w.isOnScreen, let app = w.owningApplication, app.processID != me,
              w.frame.width >= 160, w.frame.height >= 120 else { continue }
        var item: [String: Any] = ["id": Int(w.windowID), "app": app.applicationName, "title": w.title ?? "",
                                   "width": Int(w.frame.width), "height": Int(w.frame.height)]
        if !thumbs.isEmpty, let path = await thumbnail(SCContentFilter(desktopIndependentWindow: w),
                                                       width: Int(w.frame.width), height: Int(w.frame.height),
                                                       to: "\(thumbs)/window-\(w.windowID).jpg") {
            item["thumb"] = path
        }
        windows.append(item)
    }
    let data = try JSONSerialization.data(withJSONObject: ["displays": displays, "windows": windows])
    FileHandle.standardOutput.write(data)
    FileHandle.standardOutput.write("\n".data(using: .utf8)!)
}

// ---- main ---------------------------------------------------------------------------------------

signal(SIGPIPE, SIG_IGN)
let options = parseOptions()

if !options.list && isatty(1) != 0 {
    // Opened by hand (double-click, or run bare in a terminal): the video would be written as raw
    // bytes into the window. This program is a part the Goggles app starts, not an app of its own.
    print("""
    sgl-capture is a helper of Shramko Goggles Link, not an app: it writes video for the sender to read.

    To stream to the goggles:   open mac/Goggles.app   (button "Choose…" for a display or one window)
    To see what can be captured:   sgl-capture --list
    From a terminal, in the project folder:
        .venv/bin/python mac/goggles_link_mac.py --window <ID from --list>
        .venv/bin/python mac/goggles_link_mac.py --capture sck --display 0
    """)
    exit(64)
} else if #available(macOS 12.3, *), options.list {
    Task {
        do {
            try await listContent()
            exit(0)
        } catch {
            logLine("cannot list displays and windows: \(error.localizedDescription) "
                    + "(allow Screen Recording for this app in System Settings > Privacy & Security)")
            exit(2)
        }
    }
    dispatchMain()
} else if #available(macOS 12.3, *) {
    do {
        let encoder = try Encoder(opts: options)
        if options.testPattern { try runPattern(options, encoder: encoder) }
        let capture = Capture(encoder: encoder, opts: options)
        Task {
            do {
                try await capture.start()
            } catch {
                if (error as NSError).domain == "sgl-capture" {
                    logLine("cannot start screen capture: \(error.localizedDescription)")
                } else {
                    logLine("cannot start screen capture: \(error.localizedDescription) "
                            + "(allow Screen Recording for this app in System Settings > Privacy & Security)")
                }
                exit(2)
            }
        }
        if options.seconds > 0 {
            DispatchQueue.global().asyncAfter(deadline: .now() + options.seconds) {
                stats.report(label: options.label)
                exit(0)
            }
        }
        if options.probe {
            DispatchQueue.global().asyncAfter(deadline: .now() + 10) {
                logLine("probe: no frames within 10 s")
                exit(4)
            }
        }
        dispatchMain()
    } catch {
        logLine(error.localizedDescription)
        exit(5)
    }
} else {
    logLine("the native capture helper needs macOS 12.3 or newer")
    exit(6)
}
