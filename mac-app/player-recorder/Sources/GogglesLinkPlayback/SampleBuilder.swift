// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The bridge between the parser's access units and Apple's media APIs: the format
// description a decoder session and a writer input are configured from, and the
// CMSampleBuffers they both consume (H.264 in length-prefixed form, as CoreMedia wants it).
//
// Adapted from the R7 candidate (PR #327, reference only). The r4 (R4-PTR) owned-buffer
// construction, the r2 explicit sample-size entry, the AVCC length framing and the sync
// attachments are preserved exactly; the mutable experiment matrix, the experiment debug
// commands and the decoded-frame display plumbing are removed — this package builds
// compressed samples only, and one construction path is the only construction path.
import CoreMedia
import Foundation

public enum SampleBuilder {
    public enum BuildError: Error, Equatable {
        case noParameterSets
        case formatDescriptionFailed(OSStatus)
        case blockBufferFailed(OSStatus)
        case sampleBufferFailed(OSStatus)
        /// No picture content to build a sample from: an access unit with no picture
        /// slice, or an empty AVCC blob passed to `sampleBuffer(avcc:...)`.
        case noPictureContent
        /// The checked rational clock exceeded the CMTime range at this sample index;
        /// a terminal construction failure, surfaced to the caller, never clamped.
        case timingOverflow
    }

    /// NAL unit types that are byte-stream framing or parameter-set metadata: they are not
    /// written into samples, because the format description already carries the parameter
    /// sets and MP4 samples do not want delimiters. SEI stays in the samples, so an
    /// encoding tool's own SEI (and with it the "recorded by" evidence) survives recording.
    public static let omittedTypes: Set<UInt8> = [7, 8, 9, 10, 11]

    /// The format description of a stream, from its parameter sets.
    public static func formatDescription(sps: [Data], pps: [Data]) throws -> CMVideoFormatDescription {
        let sets: [[UInt8]] = sps.map { [UInt8]($0) } + pps.map { [UInt8]($0) }
        // An empty parameter set is as absent as a missing one; CoreMedia is never handed
        // a zero-length pointer range.
        guard !sets.isEmpty, !sps.isEmpty, !pps.isEmpty,
              !sets.contains(where: \.isEmpty) else { throw BuildError.noParameterSets }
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
            // Non-empty by the guard above; a missing base address would leave `status`
            // at its failure value rather than trap.
            guard let base = flatBuffer.baseAddress else { return }
            var pointers: [UnsafePointer<UInt8>] = offsets.map { base + $0 }
            pointers.withUnsafeMutableBufferPointer { pointersBuffer in
                sizes.withUnsafeBufferPointer { sizesBuffer in
                    guard let pointerBase = pointersBuffer.baseAddress,
                          let sizeBase = sizesBuffer.baseAddress else { return }
                    status = CMVideoFormatDescriptionCreateFromH264ParameterSets(
                        allocator: nil,
                        parameterSetCount: sets.count,
                        parameterSetPointers: pointerBase,
                        parameterSetSizes: UnsafeMutablePointer(mutating: sizeBase),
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
        // A sample carries at least one length prefix and one NAL byte; an empty blob is
        // refused here, in this library's own terms, before any allocation.
        guard !avcc.isEmpty else { throw BuildError.noPictureContent }
        var block: CMBlockBuffer?
        // The block buffer takes ownership of a private copy, so the sample stays valid
        // wherever the media pipeline takes it. The MP4 muxer wants a *contiguous* block
        // buffer: a bare memory-block envelope is rejected partway through the movie with
        // an unhelpful -12780, so the copy is made contiguous.
        let copy: UnsafeMutableRawPointer? = malloc(avcc.count)
        guard let copy else { throw BuildError.blockBufferFailed(-1) }
        avcc.copyBytes(to: copy.assumingMemoryBound(to: UInt8.self), count: avcc.count)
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
        // The supported subset has no B-frames (explicitly supported progressive I/P
        // pictures in decode order), so decode order is presentation order. The MP4
        // muxer needs a decode timestamp to place samples; leaving it invalid is the one
        // thing it refuses late in the write, with an unhelpful -12780, so the decode
        // timestamp equals the presentation timestamp (R7's default experiment variant,
        // now the only path).
        var timing = CMSampleTimingInfo(
            duration: duration,
            presentationTimeStamp: presentationTimeStamp,
            decodeTimeStamp: presentationTimeStamp)
        // r2 remediation, always on: exactly one explicit size entry per sample. Without
        // it, CMSampleBufferGetSampleSizeArray answers kCMSampleBufferError_
        // RequiredParameterMissing (-12735) and a writer fails partway through building
        // its sample-size table. R7's experiment matrix proved the size entry alone fixes
        // that; MAC264-A keeps the fix and drops the switch.
        let singleSize = avcc.count
        var sample: CMSampleBuffer?
        var sampleStatus: OSStatus = -1
        withUnsafePointer(to: singleSize) { sizePointer in
            sampleStatus = CMSampleBufferCreateReady(
                allocator: nil, dataBuffer: dataBuffer, formatDescription: format,
                sampleCount: 1, sampleTimingEntryCount: 1, sampleTimingArray: &timing,
                sampleSizeEntryCount: 1,
                sampleSizeArray: sizePointer,
                sampleBufferOut: &sample)
        }
        guard sampleStatus == noErr, let sample else { throw BuildError.sampleBufferFailed(sampleStatus) }
        // Tell a writer which pictures are keyframes: it keeps the file's sync table from
        // the NotSync attachment, and without it the muxer fails partway through the
        // movie with an unhelpful -12780. Non-IDR samples carry NotSync and
        // DependsOnOthers (VideoToolbox marks non-key pictures the same way).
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
                    CFDictionarySetValue(
                        attachment,
                        Unmanaged.passUnretained(kCMSampleAttachmentKey_DependsOnOthers).toOpaque(),
                        Unmanaged.passUnretained(kCFBooleanTrue).toOpaque())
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
}
