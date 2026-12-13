// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The bridge between the parser's access units and Apple's media APIs: the format
// description a decoder session and a writer input are configured from, and the CMSampleBuffers
// they both consume (H.264 in length-prefixed form, as CoreMedia wants it).
import CoreMedia
import Foundation

public enum SampleBuilder {
    public enum BuildError: Error, Equatable {
        case noParameterSets
        case formatDescriptionFailed(OSStatus)
        case blockBufferFailed(OSStatus)
        case sampleBufferFailed(OSStatus)
        case noPictureContent
    }

    /// NAL unit types that are byte-stream framing or parameter-set metadata: they are not
    /// written into samples, because the format description already carries the parameter
    /// sets and MP4 samples do not want delimiters. SEI stays in the samples, so an
    /// encoding tool's own SEI (and with it the "recorded by" evidence) survives recording.
    public static let omittedTypes: Set<UInt8> = [7, 8, 9, 10, 11]

    /// r2 remediation: every sample carries an explicit size entry. Without it,
    /// CMSampleBufferGetSampleSizeArray answers kCMSampleBufferError_RequiredParameterMissing
    /// (-12735) and AVAssetWriter's MP4 muxer fails partway through the movie with
    /// -11800/-12780 when it builds the sample-size table. The one-variable experiment
    /// matrix (`gl-player experiment`) pins this: size entry alone fixes the write;
    /// decode timestamps and dependency attachments do not. `experimentVariant` bit 1 is
    /// on by default — variant 0 (the 6f0510d construction) exists so the experiment
    /// driver can reproduce the original defect on demand.
    public static var experimentVariant = 1
    static var experimentCarriesSizeEntry: Bool { experimentVariant & 1 != 0 }
    static var experimentInvalidDecodeTimeStamp: Bool { experimentVariant & 2 != 0 }
    static var experimentSetsDependsOnOthers: Bool { experimentVariant & 4 != 0 }

    /// The format description of a stream, from its parameter sets.
    public static func formatDescription(sps: [Data], pps: [Data]) throws -> CMVideoFormatDescription {
        let sets: [[UInt8]] = sps.map { [UInt8]($0) } + pps.map { [UInt8]($0) }
        guard !sets.isEmpty, !sps.isEmpty, !pps.isEmpty else { throw BuildError.noParameterSets }
        var description: CMVideoFormatDescription?
        var status: OSStatus = -1
        // r4 (R4-PTR): the pointers handed to CoreMedia must stay valid for the whole
        // call. The r3 construction returned pointers out of nested
        // `withUnsafeBufferPointer` closures, whose documented validity ends when each
        // closure returns — formally use-after-scope, even though the arrays' storage
        // happened to stay alive. Here every parameter set is copied into one flat,
        // owned buffer and the pointers point into that single buffer, which is kept
        // alive by one `withUnsafeBufferPointer` scope spanning the entire CoreMedia
        // call. Sample bytes and the resulting format description are unchanged.
        let flat: [UInt8] = sets.flatMap { $0 }
        var offsets: [Int] = []
        var run = 0
        for bytes in sets { offsets.append(run); run += bytes.count }
        let sizes = sets.map { $0.count }
        flat.withUnsafeBufferPointer { flatBuffer in
            let base = flatBuffer.baseAddress!
            var pointers: [UnsafePointer<UInt8>] = offsets.map { base + $0 }
            pointers.withUnsafeMutableBufferPointer { pointersBuffer in
                sizes.withUnsafeBufferPointer { sizesBuffer in
                    status = CMVideoFormatDescriptionCreateFromH264ParameterSets(
                        allocator: nil,
                        parameterSetCount: sets.count,
                        parameterSetPointers: pointersBuffer.baseAddress!,
                        parameterSetSizes: UnsafeMutablePointer(mutating: sizesBuffer.baseAddress!),
                        nalUnitHeaderLength: 4,
                        formatDescriptionOut: &description)
                }
            }
        }
        guard status == noErr, let description else { throw BuildError.formatDescriptionFailed(status) }
        return description
    }

    /// The access unit as one AVCC blob: every NAL unit behind a 4-byte big-endian length,
    /// parameter sets and delimiters omitted. nil when no picture content is left.
    public static func avccData(from unit: AccessUnit) -> Data? {
        var out = Data()
        var hasPicture = false
        for nal in unit.nalUnits where !omittedTypes.contains(nal.type) {
            var length = UInt32(nal.bytes.count).bigEndian
            withUnsafeBytes(of: &length) { out.append(contentsOf: $0) }
            out.append(nal.bytes)
            if nal.isPictureSlice { hasPicture = true }
        }
        return hasPicture ? out : nil
    }

    /// One sample carrying one picture, ready for a decode session or a writer input.
    public static func sampleBuffer(avcc: Data, format: CMVideoFormatDescription,
                             presentationTimeStamp: CMTime, duration: CMTime) throws -> CMSampleBuffer {
        var block: CMBlockBuffer?
        // The block buffer takes ownership of a private copy, so the sample stays valid
        // wherever the media pipeline takes it. The MP4 muxer wants a *contiguous* block
        // buffer: a bare memory-block envelope is rejected partway through the movie with
        // an unhelpful -12780, so the copy is made contiguous.
        let copy: UnsafeMutableRawPointer? = malloc(avcc.count)
        guard let copy else { throw BuildError.blockBufferFailed(-1) }
        avcc.withUnsafeBytes { raw in
            _ = memcpy(copy, raw.baseAddress!, avcc.count)
        }
        let envelopeStatus = CMBlockBufferCreateWithMemoryBlock(
            allocator: nil, memoryBlock: copy, blockLength: avcc.count,
            blockAllocator: kCFAllocatorMalloc, customBlockSource: nil,
            offsetToData: 0, dataLength: avcc.count, flags: 0, blockBufferOut: &block)
        guard envelopeStatus == kCMBlockBufferNoErr, let envelope = block else {
            free(copy)
            throw BuildError.blockBufferFailed(envelopeStatus)
        }
        var dataBuffer = envelope
        if let contiguous = contiguousCopy(of: envelope, length: avcc.count) {
            dataBuffer = contiguous
        }
        // The stream has no B-frames (the goggles' encoder is configured that way, and so
        // is the maintainer's test file), so decode order is presentation order. The MP4
        // muxer needs a decode timestamp to place samples; leaving it invalid is the one
        // thing it refuses late in the write, with an unhelpful -12780.
        var timing = CMSampleTimingInfo(
            duration: duration,
            presentationTimeStamp: presentationTimeStamp,
            decodeTimeStamp: experimentInvalidDecodeTimeStamp
                ? CMTime.invalid : presentationTimeStamp)
        var singleSize = avcc.count
        var sample: CMSampleBuffer?
        var sampleStatus: OSStatus = -1
        withUnsafePointer(to: singleSize) { sizePointer in
            sampleStatus = CMSampleBufferCreateReady(
                allocator: nil, dataBuffer: dataBuffer, formatDescription: format,
                sampleCount: 1, sampleTimingEntryCount: 1, sampleTimingArray: &timing,
                sampleSizeEntryCount: experimentCarriesSizeEntry ? 1 : 0,
                sampleSizeArray: experimentCarriesSizeEntry ? sizePointer : nil,
                sampleBufferOut: &sample)
        }
        guard sampleStatus == noErr, let sample else { throw BuildError.sampleBufferFailed(sampleStatus) }
        // Tell the writer which pictures are keyframes: it keeps the file's sync table
        // from the NotSync attachment, and without it the muxer fails partway through the
        // movie with an unhelpful -12780. (RTMP-style passthrough recorders do the same.)
        if !Self.carriesIDRSlice(avcc) {
            if let attachments = CMSampleBufferGetSampleAttachmentsArray(sample, createIfNecessary: true) {
                let count = CFArrayGetCount(attachments)
                if count > 0,
                   let attachment = unsafeBitCast(
                       CFArrayGetValueAtIndex(attachments, 0), to: CFMutableDictionary?.self) {
                    CFDictionarySetValue(
                        attachment,
                        Unmanaged.passUnretained(kCMSampleAttachmentKey_NotSync).toOpaque(),
                        Unmanaged.passUnretained(kCFBooleanTrue).toOpaque())
                    if Self.experimentSetsDependsOnOthers {
                        // VideoToolbox marks non-key pictures this way; the writer's
                        // muxer may group them by it.
                        CFDictionarySetValue(
                            attachment,
                            Unmanaged.passUnretained(kCMSampleAttachmentKey_DependsOnOthers).toOpaque(),
                            Unmanaged.passUnretained(kCFBooleanTrue).toOpaque())
                    }
                }
            }
        }
        return sample
    }

    /// Whether an AVCC blob's first picture slice is an IDR: the sample is then a sync
    /// sample and needs no NotSync marker.
    static func carriesIDRSlice(_ avcc: Data) -> Bool {
        let bytes = [UInt8](avcc)
        var position = 0
        while position + 4 < bytes.count {
            let size = (Int(bytes[position]) << 24) | (Int(bytes[position + 1]) << 16)
                     | (Int(bytes[position + 2]) << 8) | Int(bytes[position + 3])
            guard size > 0, position + 4 + size <= bytes.count else { break }
            let type = bytes[position + 4] & 0x1F
            if (1...5).contains(type) { return type == 5 }
            position += 4 + size
        }
        return false
    }

    /// A contiguous copy of a block buffer's data: what the MP4 muxer accepts.
    private static func contiguousCopy(of source: CMBlockBuffer, length: Int) -> CMBlockBuffer? {
        var contiguous: CMBlockBuffer?
        let status = CMBlockBufferCreateContiguous(
            allocator: nil, sourceBuffer: source, blockAllocator: kCFAllocatorMalloc,
            customBlockSource: nil, offsetToData: 0, dataLength: length, flags: 0,
            blockBufferOut: &contiguous)
        return status == kCMBlockBufferNoErr ? contiguous : nil
    }

    /// One sample from a whole access unit. Convenience for the decode path.
    public static func sampleBuffer(from unit: AccessUnit, format: CMVideoFormatDescription,
                             presentationTimeStamp: CMTime, duration: CMTime) throws -> CMSampleBuffer {
        guard let avcc = avccData(from: unit) else { throw BuildError.noPictureContent }
        return try sampleBuffer(avcc: avcc, format: format,
                                 presentationTimeStamp: presentationTimeStamp, duration: duration)
    }

    /// One decoded frame as a sample: what VideoToolbox hands out (a pixel buffer with its
    /// timing) wrapped the way a display layer or a writer input wants it.
    public static func decodedFrameSample(from imageBuffer: CVImageBuffer,
                                   presentationTimeStamp: CMTime, duration: CMTime) -> CMSampleBuffer? {
        var format: CMVideoFormatDescription?
        guard CMVideoFormatDescriptionCreateForImageBuffer(
            allocator: nil, imageBuffer: imageBuffer, formatDescriptionOut: &format) == noErr,
            let format else { return nil }
        var timing = CMSampleTimingInfo(
            duration: duration,
            presentationTimeStamp: presentationTimeStamp,
            decodeTimeStamp: CMTime.invalid)
        var sample: CMSampleBuffer?
        guard CMSampleBufferCreateForImageBuffer(
            allocator: nil, imageBuffer: imageBuffer, dataReady: true,
            makeDataReadyCallback: nil, refcon: nil, formatDescription: format,
            sampleTiming: &timing, sampleBufferOut: &sample) == noErr, let sample else { return nil }
        return sample
    }
}
