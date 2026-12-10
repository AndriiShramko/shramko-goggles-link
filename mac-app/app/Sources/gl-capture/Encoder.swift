import CoreMedia
import Foundation
import GogglesLinkCore
import VideoToolbox

/// Apple's hardware H.264 encoder, set up the way the goggles' decoder wants it: High profile,
/// no B-frames, one reference frame, a key frame on a fixed period, constant bitrate, low delay.
final class Encoder: @unchecked Sendable {     // only used from the capture queue
    private let session: VTCompressionSession
    private let sink: Sink

    init(options: CaptureOptions, sink: Sink) throws(CaptureFailure) {
        var created: VTCompressionSession?
        let status = VTCompressionSessionCreate(
            allocator: nil, width: Int32(PictureFrame.gogglesSize.width),
            height: Int32(PictureFrame.gogglesSize.height), codecType: kCMVideoCodecType_H264,
            encoderSpecification: nil, imageBufferAttributes: nil, compressedDataAllocator: nil,
            outputCallback: nil, refcon: nil, compressionSessionOut: &created)
        guard status == noErr, let created else { throw .encoder("VTCompressionSessionCreate \(status)") }
        self.session = created
        self.sink = sink
        try Self.configure(created, options)
    }

    deinit {
        VTCompressionSessionInvalidate(session)
    }

    func encode(_ picture: CVPixelBuffer, at time: CMTime) {
        let status = VTCompressionSessionEncodeFrame(
            session, imageBuffer: picture, presentationTimeStamp: time, duration: .invalid,
            frameProperties: nil, infoFlagsOut: nil) { [sink] status, _, sample in
                guard status == noErr, let sample else { return }   // a dropped picture: the next one follows
                sink.write(sample)
            }
        if status != noErr {
            Report.fail("gl-capture: encoding failed (\(status))", code: 1)
        }
    }

    private static func configure(_ session: VTCompressionSession,
                                  _ options: CaptureOptions) throws(CaptureFailure) {
        let fps = options.framesPerSecond
        let bitsPerSecond = options.megabits * 1_000_000
        let required: [(CFString, CFTypeRef)] = [
            (kVTCompressionPropertyKey_RealTime, kCFBooleanTrue),
            (kVTCompressionPropertyKey_ProfileLevel, kVTProfileLevel_H264_High_AutoLevel),
            (kVTCompressionPropertyKey_AllowFrameReordering, kCFBooleanFalse),
            (kVTCompressionPropertyKey_MaxKeyFrameInterval, (fps * options.keyframeSeconds) as CFNumber),
            (kVTCompressionPropertyKey_MaxKeyFrameIntervalDuration, options.keyframeSeconds as CFNumber),
            (kVTCompressionPropertyKey_ExpectedFrameRate, fps as CFNumber),
        ]
        for (key, value) in required {
            let status = VTSessionSetProperty(session, key: key, value: value)
            guard status == noErr else { throw .encoder("\(key) refused (\(status))") }
        }
        // Constant bitrate where the encoder has it (as upstream asks ffmpeg for); else an average
        // with a hard limit per second.
        if VTSessionSetProperty(session, key: kVTCompressionPropertyKey_ConstantBitRate,
                                value: bitsPerSecond as CFNumber) != noErr {
            let average = VTSessionSetProperty(session, key: kVTCompressionPropertyKey_AverageBitRate,
                                               value: bitsPerSecond as CFNumber)
            guard average == noErr else { throw .encoder("bitrate refused (\(average))") }
            let limit = [bitsPerSecond / 8, 1] as CFArray
            _ = VTSessionSetProperty(session, key: kVTCompressionPropertyKey_DataRateLimits, value: limit)
        }
        // Wishes: encoders that do not know them still work.
        _ = VTSessionSetProperty(session, key: kVTCompressionPropertyKey_PrioritizeEncodingSpeedOverQuality,
                                 value: kCFBooleanTrue)
        _ = VTSessionSetProperty(session, key: kVTCompressionPropertyKey_ReferenceBufferCount, value: 1 as CFNumber)
        let ready = VTCompressionSessionPrepareToEncodeFrames(session)
        guard ready == noErr else { throw .encoder("prepare failed (\(ready))") }
    }
}

/// Takes encoded pictures, turns them into the Annex-B stream and writes them to stdout.
/// Ends the process when the asked number of pictures is written or the reader is gone.
final class Sink: @unchecked Sendable {        // `written` is guarded by `lock`
    private let limit: Int
    private let discards: Bool
    private let output = FileHandle.standardOutput
    private let lock = NSLock()
    private var written = 0

    init(options: CaptureOptions) {
        self.limit = options.frameLimit
        self.discards = options.discardsOutput
    }

    func write(_ sample: CMSampleBuffer) {
        let unit: Data
        do {
            unit = try Self.accessUnit(of: sample)
        } catch {
            Report.fail("gl-capture: unreadable encoder output: \(error)", code: 1)
        }
        lock.lock()
        defer { lock.unlock() }
        if !discards {
            do {
                try output.write(contentsOf: unit)
            } catch {
                exit(0)     // the sender closed the pipe: this is how a stream ends
            }
        }
        written += 1
        if limit > 0, written >= limit {
            exit(0)
        }
    }

    private static func accessUnit(of sample: CMSampleBuffer) throws -> Data {
        guard let format = sample.formatDescription, let block = sample.dataBuffer,
              let lengthSize = format.nalUnitHeaderLength else {
            throw AnnexB.ConversionError.truncated
        }
        let notSync = sample.sampleAttachments.first?[.notSync] as? Bool ?? false
        return try AnnexB.accessUnit(lengthPrefixed: try block.dataBytes(),
                                     lengthSize: lengthSize,
                                     parameterSets: notSync ? [] : Array(format.parameterSets))
    }
}
