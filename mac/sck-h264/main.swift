// sck-h264 — macOS screen -> H.264 Annex-B on stdout, for Shramko Goggles Link (DJI Goggles 3).
//
// Replaces `ffmpeg -f avfoundation ... -c:v h264_videotoolbox` with a lower-latency path:
//   - ScreenCaptureKit grabs the screen already scaled to 1920x1080 NV12 on the GPU
//     (no CPU scaling, no extra buffering of the old AVCaptureScreenInput);
//   - VideoToolbox encodes with low-latency rate control, no B-frames, 1 reference frame;
//   - each frame is written to stdout in ONE write as an Annex-B access unit:
//     AUD, then SPS+PPS on keyframes, then the slice(s) — what the goggles' decoder wants.
// When the screen doesn't change, ScreenCaptureKit sends nothing, so the last frame is
// repeated to keep a steady frame rate for the goggles.
//
//   sck-h264 [--display N] [--fps 100] [--mbit 40] [--keyint SECONDS] [--zoom Z] [--frames N]
//
// Build: bash mac/build_sck.sh.  Part of Shramko Goggles Link (AGPL-3.0-or-later).

import CoreMedia
import CoreVideo
import Foundation
import QuartzCore
import ScreenCaptureKit
import VideoToolbox

signal(SIGPIPE, SIG_IGN)   // reader gone -> write() fails -> we exit quietly

func log(_ s: String) { FileHandle.standardError.write(("sck-h264: " + s + "\n").data(using: .utf8)!) }
func fatal(_ s: String) -> Never { log(s); exit(1) }

// ---------------------------------------------------------------- options
struct Opts: Sendable {
    var display = 0, fps = 100, mbit = 40, keyS = 1, frames = 0
    var zoom = 1.0
}
func parseOpts() -> Opts {
    var o = Opts()
    var args = Array(CommandLine.arguments.dropFirst())
    while !args.isEmpty {
        let a = args.removeFirst()
        guard !args.isEmpty else { fatal("missing value for \(a)") }
        let v = args.removeFirst()
        switch a {
        case "--display": o.display = Int(v) ?? 0
        case "--fps": o.fps = max(1, Int(v) ?? 100)
        case "--mbit": o.mbit = max(1, Int(v) ?? 40)
        case "--keyint": o.keyS = max(1, Int(v) ?? 1)
        case "--zoom": o.zoom = max(1.0, Double(v) ?? 1.0)
        case "--frames": o.frames = max(0, Int(v) ?? 0)
        default: fatal("unknown option \(a)")
        }
    }
    return o
}
let opts = parseOpts()
let width = 1920, height = 1080

// ---------------------------------------------------------------- stdout
func writeAll(_ d: Data) {
    d.withUnsafeBytes { (p: UnsafeRawBufferPointer) in
        var off = 0
        while off < p.count {
            let n = write(1, p.baseAddress! + off, p.count - off)
            if n < 0 && errno == EINTR { continue }
            if n <= 0 { exit(0) }          // the streamer closed the pipe
            off += n
        }
    }
}

// ---------------------------------------------------------------- encoder
final class Encoder {
    private var session: VTCompressionSession!
    private let startCode: [UInt8] = [0, 0, 0, 1]
    private let aud: [UInt8] = [0, 0, 0, 1, 0x09, 0xF0]
    private var lastKey = -1.0e9
    private var framesOut = 0

    init() {
        var s: VTCompressionSession?
        var spec: [CFString: Any] = [kVTVideoEncoderSpecification_EnableLowLatencyRateControl: true]
        var st = VTCompressionSessionCreate(allocator: nil, width: Int32(width), height: Int32(height),
                                            codecType: kCMVideoCodecType_H264,
                                            encoderSpecification: spec as CFDictionary,
                                            imageBufferAttributes: nil, compressedDataAllocator: nil,
                                            outputCallback: nil, refcon: nil, compressionSessionOut: &s)
        if st != noErr || s == nil {
            log("low-latency encoder unavailable (\(st)), using the normal one")
            spec = [:]
            st = VTCompressionSessionCreate(allocator: nil, width: Int32(width), height: Int32(height),
                                            codecType: kCMVideoCodecType_H264,
                                            encoderSpecification: nil,
                                            imageBufferAttributes: nil, compressedDataAllocator: nil,
                                            outputCallback: nil, refcon: nil, compressionSessionOut: &s)
            guard st == noErr, s != nil else { fatal("cannot create the H.264 encoder (\(st))") }
        }
        session = s!
        set(kVTCompressionPropertyKey_RealTime, kCFBooleanTrue)
        set(kVTCompressionPropertyKey_AllowFrameReordering, kCFBooleanFalse)          // no B-frames
        if !set(kVTCompressionPropertyKey_ProfileLevel, kVTProfileLevel_H264_ConstrainedHigh_AutoLevel) {
            set(kVTCompressionPropertyKey_ProfileLevel, kVTProfileLevel_H264_High_AutoLevel)
        }
        set(kVTCompressionPropertyKey_AverageBitRate, opts.mbit * 1_000_000 as NSNumber)
        set(kVTCompressionPropertyKey_ExpectedFrameRate, opts.fps as NSNumber)
        set(kVTCompressionPropertyKey_MaxKeyFrameInterval, opts.fps * opts.keyS as NSNumber)
        set(kVTCompressionPropertyKey_MaxKeyFrameIntervalDuration, opts.keyS as NSNumber)
        set("ReferenceBufferCount" as CFString, 1 as NSNumber)                         // 1 reference frame
        set(kVTCompressionPropertyKey_MaximizePowerEfficiency, kCFBooleanFalse)
        VTCompressionSessionPrepareToEncodeFrames(session)
    }

    @discardableResult
    private func set(_ key: CFString, _ value: CFTypeRef?) -> Bool {
        let st = VTSessionSetProperty(session, key: key, value: value)
        if st != noErr { log("note: encoder ignored \(key) (\(st))") }
        return st == noErr
    }

    func encode(_ pb: CVPixelBuffer) {
        let now = CMClockGetTime(CMClockGetHostTimeClock())
        var props: CFDictionary? = nil
        if now.seconds - lastKey >= Double(opts.keyS) {
            props = [kVTEncodeFrameOptionKey_ForceKeyFrame: true] as CFDictionary
            lastKey = now.seconds
        }
        VTCompressionSessionEncodeFrame(session, imageBuffer: pb, presentationTimeStamp: now,
                                        duration: CMTime(value: 1, timescale: CMTimeScale(opts.fps)),
                                        frameProperties: props, infoFlagsOut: nil) { status, _, sb in
            guard status == noErr, let sb = sb else {
                if status != noErr { log("encode error \(status)") }
                return
            }
            self.emit(sb)
        }
    }

    private func emit(_ sb: CMSampleBuffer) {
        var out = Data(aud)
        let atts = CMSampleBufferGetSampleAttachmentsArray(sb, createIfNecessary: false) as? [[CFString: Any]]
        let notSync = (atts?.first?[kCMSampleAttachmentKey_NotSync] as? Bool) ?? false
        var nalLen: Int32 = 4
        if let fd = CMSampleBufferGetFormatDescription(sb) {
            var count = 0
            CMVideoFormatDescriptionGetH264ParameterSetAtIndex(fd, parameterSetIndex: 0,
                parameterSetPointerOut: nil, parameterSetSizeOut: nil,
                parameterSetCountOut: &count, nalUnitHeaderLengthOut: &nalLen)
            if !notSync {
                for i in 0..<count {
                    var p: UnsafePointer<UInt8>?
                    var size = 0
                    CMVideoFormatDescriptionGetH264ParameterSetAtIndex(fd, parameterSetIndex: i,
                        parameterSetPointerOut: &p, parameterSetSizeOut: &size,
                        parameterSetCountOut: nil, nalUnitHeaderLengthOut: nil)
                    if let p = p { out.append(contentsOf: startCode); out.append(p, count: size) }
                }
            }
        }
        guard let bb = CMSampleBufferGetDataBuffer(sb) else { return }
        let total = CMBlockBufferGetDataLength(bb)
        var buf = [UInt8](repeating: 0, count: total)
        guard CMBlockBufferCopyDataBytes(bb, atOffset: 0, dataLength: total, destination: &buf) == noErr else { return }
        // AVCC (length-prefixed NAL units) -> Annex-B (start codes)
        let hl = Int(nalLen)
        var i = 0
        while i + hl <= total {
            var n = 0
            for k in 0..<hl { n = (n << 8) | Int(buf[i + k]) }
            i += hl
            guard n > 0, i + n <= total else { break }
            if buf[i] & 0x1F != 9 {                     // we already wrote our own AUD
                out.append(contentsOf: startCode)
                out.append(contentsOf: buf[i..<(i + n)])
            }
            i += n
        }
        writeAll(out)
        framesOut += 1
        if opts.frames > 0 && framesOut >= opts.frames { exit(0) }
    }
}

// ---------------------------------------------------------------- capture
final class Capturer: NSObject, SCStreamOutput, SCStreamDelegate {
    let queue = DispatchQueue(label: "sck-h264.capture", qos: .userInteractive)
    let encoder = Encoder()
    private var last: CVPixelBuffer?
    private var lastTime = 0.0
    private var timer: DispatchSourceTimer?

    func startRepeater() {
        // ScreenCaptureKit only delivers a frame when the screen changes; repeat the last one so
        // the goggles keep getting a steady stream.
        let t = DispatchSource.makeTimerSource(queue: queue)
        let period = 1.0 / Double(opts.fps)
        t.schedule(deadline: .now() + period, repeating: period, leeway: .microseconds(500))
        t.setEventHandler { [weak self] in
            guard let self = self, let pb = self.last else { return }
            let now = CACurrentMediaTime()
            if now - self.lastTime >= period * 1.5 {
                self.lastTime = now
                self.encoder.encode(pb)
            }
        }
        t.resume()
        timer = t
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer sb: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .screen, sb.isValid,
              let atts = CMSampleBufferGetSampleAttachmentsArray(sb, createIfNecessary: false) as? [[SCStreamFrameInfo: Any]],
              let raw = atts.first?[.status] as? Int,
              SCFrameStatus(rawValue: raw) == .complete,
              let pb = CMSampleBufferGetImageBuffer(sb) else { return }
        last = pb
        lastTime = CACurrentMediaTime()
        encoder.encode(pb)
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        fatal("capture stopped: \(error.localizedDescription)")
    }
}

// ---------------------------------------------------------------- main
let content: SCShareableContent
do {
    content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
} catch {
    fatal("no access to the screen (\(error.localizedDescription)). Allow Screen Recording for this app "
          + "in System Settings > Privacy & Security > Screen Recording, then restart it.")
}
let mainID = CGMainDisplayID()
let displays = content.displays.sorted {
    ($0.displayID == mainID ? 0 : 1, $0.displayID) < ($1.displayID == mainID ? 0 : 1, $1.displayID)
}
guard opts.display < displays.count else { fatal("no display #\(opts.display) (have \(displays.count))") }
let display = displays[opts.display]

let cfg = SCStreamConfiguration()
cfg.width = width
cfg.height = height
cfg.pixelFormat = kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange      // NV12, straight into the encoder
cfg.colorMatrix = CGDisplayStream.yCbCrMatrix_ITU_R_709_2
cfg.minimumFrameInterval = CMTime(value: 1, timescale: CMTimeScale(opts.fps))
cfg.queueDepth = 5
cfg.showsCursor = true
if #available(macOS 14.0, *) { cfg.preservesAspectRatio = true }     // letterbox 16:10 into 16:9
if opts.zoom > 1.0 {
    let w = Double(display.width) / opts.zoom, h = Double(display.height) / opts.zoom
    cfg.sourceRect = CGRect(x: (Double(display.width) - w) / 2, y: (Double(display.height) - h) / 2,
                            width: w, height: h)
}

let capturer = Capturer()
let stream = SCStream(filter: SCContentFilter(display: display, excludingWindows: []),
                      configuration: cfg, delegate: capturer)
do {
    try stream.addStreamOutput(capturer, type: .screen, sampleHandlerQueue: capturer.queue)
    // explicit completion handler: on newer SDKs a bare startCapture() resolves to a
    // fire-and-forget overload and a failed start would go unnoticed
    let err: Error? = await withCheckedContinuation { (c: CheckedContinuation<Error?, Never>) in
        stream.startCapture { c.resume(returning: $0) }
    }
    if let err = err { throw err }
} catch {
    fatal("cannot start screen capture: \(error.localizedDescription)")
}
log("capturing display \(opts.display) (\(display.width)x\(display.height) pt) -> \(width)x\(height) @\(opts.fps) fps, \(opts.mbit) Mbit/s")
capturer.startRepeater()
while true { try? await Task.sleep(nanoseconds: 3_600_000_000_000) }
