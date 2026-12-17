// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// MAC264-C: run gates, the serialized session and the pipe reader. The zero-decoded gate,
// the empty run, the no-sync end and the required-window failure are separate failures;
// cancellation is not one. The serialized session counts delivered samples only.
import CoreMedia
import Foundation
import XCTest
@testable import GogglesLinkPlayback
@testable import GogglesLinkPlayer

final class RunTests: XCTestCase {
    private func summary(delivered: Int = 90, decoded: Int = 90,
                         end: SelectionEnd = .endOfStream) -> PlaybackRun.Summary {
        PlaybackRun.Summary(samplesDelivered: delivered, picturesDecoded: decoded,
                            inputFailed: false, cancelled: false,
                            syncWindowExhausted: false, end: end)
    }

    func testACleanRunHasNoFailures() {
        XCTAssertTrue(PlaybackRun.failures(summary()).isEmpty)
        XCTAssertTrue(PlaybackRun.failures(summary(end: .durationLimitReached)).isEmpty)
    }

    func testZeroDecodedAtTheEndFails() {
        // MAC264-C zero-output gate: delivered samples that never became a picture.
        let failures = PlaybackRun.failures(summary(delivered: 42, decoded: 0))
        XCTAssertEqual(failures.count, 1)
        XCTAssertTrue(failures.first?.contains("decoded nothing") == true)
    }

    func testAnEmptyRunIsASuccessOnlyInSilenceNever() {
        let failures = PlaybackRun.failures(summary(delivered: 0, decoded: 0))
        XCTAssertEqual(failures.count, 1)
        XCTAssertTrue(failures.first?.contains("no pictures") == true)
    }

    func testAStreamThatEndsWithoutSyncFails() {
        let failures = PlaybackRun.failures(
            summary(end: .failed(reason: "input ended with synchronization unresolved")))
        XCTAssertEqual(failures.count, 1)
        XCTAssertTrue(failures.first?.contains("synchronization") == true)
    }

    func testARequiredWindowFailureIsNotReportedAsADecodeFailure() {
        var window = summary(delivered: 40, decoded: 3)
        window.syncWindowExhausted = true
        let failures = PlaybackRun.failures(window)
        XCTAssertEqual(failures.count, 1)
        XCTAssertTrue(failures.first?.contains("sync window") == true)
        XCTAssertFalse(failures.first?.contains("decoded nothing") == true)
    }

    func testCancellationIsNotAFailure() {
        var cancelled = summary(delivered: 5, decoded: 5, end: .aborted(reason: "interrupted"))
        cancelled.cancelled = true
        XCTAssertTrue(PlaybackRun.failures(cancelled).isEmpty)
    }

    func testAReadErrorIsAFailure() {
        var read = summary(delivered: 5, decoded: 5)
        read.inputFailed = true
        XCTAssertFalse(PlaybackRun.failures(read).isEmpty)
    }

    func testDeliveredSamplesAreNeverReadFromSamplesEmitted() {
        let receiver = ThrowingReceiver()
        let session = SerializedReceiveSession(feeding: receiver)
        XCTAssertThrowsError(try session.feed(Data([0, 0, 0, 1])))
        XCTAssertEqual(session.deliveredSamples, 0, "a throwing feed delivers nothing")
        XCTAssertEqual(session.feedFailures, 1)
        XCTAssertEqual(session.outcomes.samplesEmitted, 2, "samplesEmitted stays a diagnostic")
    }

    func testTheSerializedSessionNeverLetsTwoCallersInAtOnce() {
        let rate = try! VideoRate.parse("30").get()
        let session = SerializedReceiveSession(ReceiveSession(rate: rate))
        let queue = DispatchQueue(label: "mac264c.session", attributes: .concurrent)
        let group = DispatchGroup()
        for _ in 0..<4 {
            queue.async(group: group) {
                for _ in 0..<50 { _ = try? session.feed(Data([0, 0, 0, 1, 9, 0xF0])) }
            }
        }
        queue.async(group: group) { _ = try? session.finish() }
        queue.async(group: group) { session.abort(reason: "cancelled by the test") }
        group.wait()
        XCTAssertNotEqual(session.outcomes.end, .active,
                          "one terminal end: finish and abort never interleave")
    }

    func testThePipeReaderCancelsDuringABlockedRead() {
        var descriptors: [Int32] = [0, 0]
        XCTAssertEqual(pipe(&descriptors), 0, "a test pipe")
        let reader = ChunkReader(fileDescriptor: descriptors[0], pollMilliseconds: 25)
        DispatchQueue.global().asyncAfter(deadline: .now() + 0.05) { reader.cancel() }
        let started = Date()
        var result = ReadResult.waiting
        while Date().timeIntervalSince(started) < 2 {
            result = reader.readChunk()
            if case .waiting = result { continue }
            break
        }
        XCTAssertEqual(result, .cancelled, "a blocked pipe read returns promptly on cancel")
        XCTAssertLessThan(Date().timeIntervalSince(started), 1.0)
        close(descriptors[1])
        reader.close()
    }

    // MARK: exit contract (MAC264-C senior integration)

    func testAnUnavailableDecoderIsItsOwnFailureAndNotAZeroOutputDuplicate() {
        var skipped = summary(delivered: 1, decoded: 0, end: .aborted(reason: "decoder unavailable"))
        skipped.decoderUnavailable = "hardware required"
        let failures = PlaybackRun.failures(skipped)
        XCTAssertEqual(failures.count, 1, "the abort and the empty output are explained by the skip")
        XCTAssertTrue(failures.first?.contains("decoder is unavailable") == true)
    }

    func testEndingWhileAwaitingAnIDRAfterDecodingIsADistinctFailure() {
        var tail = summary(delivered: 50, decoded: 40)
        tail.endedAwaitingIDR = "the decoder refused the sample"
        let failures = PlaybackRun.failures(tail)
        XCTAssertEqual(failures.count, 1)
        XCTAssertTrue(failures.first?.contains("still waiting for a validated IDR") == true)
        XCTAssertFalse(failures.first?.contains("decoded nothing") == true)
        XCTAssertFalse(failures.first?.contains("sync window") == true)
    }

    func testTheAwaitingTailIsNotReportedTwiceWhenTheReceiverAlreadyFailed() {
        var both = summary(delivered: 50, decoded: 40, end: .failed(reason: "unresolved"))
        both.endedAwaitingIDR = "loss"
        let failures = PlaybackRun.failures(both)
        XCTAssertEqual(failures.count, 1)
        XCTAssertTrue(failures.first?.contains("still waiting for a validated IDR") == true,
                      "the EOF waiting tail keeps its own reason even when A also failed")
    }

    func testLateCancellationDoesNotMaskAnAlreadyLatchedFailure() {
        var window = summary(delivered: 40, decoded: 3, end: .aborted(reason: "cancelled"))
        window.syncWindowExhausted = true
        window.cancelled = true
        let windowFailures = PlaybackRun.failures(window)
        XCTAssertEqual(windowFailures.count, 1)
        XCTAssertTrue(windowFailures.first?.contains("sync window") == true)

        var input = summary(delivered: 5, decoded: 5, end: .aborted(reason: "cancelled"))
        input.inputFailed = true
        input.cancelled = true
        XCTAssertTrue(PlaybackRun.failures(input).contains {
            $0.contains("input could not be read")
        })

        var unavailable = summary(delivered: 1, decoded: 0, end: .aborted(reason: "cancelled"))
        unavailable.decoderUnavailable = "hardware required"
        unavailable.cancelled = true
        let unavailableFailures = PlaybackRun.failures(unavailable)
        XCTAssertEqual(unavailableFailures.count, 1)
        XCTAssertTrue(unavailableFailures.first?.contains("decoder is unavailable") == true)
    }

    /// An interrupt that arrives after the stream has ended naturally explains nothing: the
    /// tail that was never shown, or the empty run, still fails. (An interrupt before the end
    /// is still not a failure.)
    func testLateCancellationDoesNotHideAFailureAtANaturalEnd() {
        var awaiting = summary(delivered: 50, decoded: 40, end: .endOfStream)
        awaiting.endedAwaitingIDR = "the decoder refused the sample"
        awaiting.cancelled = true
        let tail = PlaybackRun.failures(awaiting)
        XCTAssertEqual(tail.count, 1)
        XCTAssertTrue(tail.first?.contains("still waiting for a validated IDR") == true)

        var empty = summary(delivered: 0, decoded: 0, end: .endOfStream)
        empty.cancelled = true
        XCTAssertTrue(PlaybackRun.failures(empty).contains { $0.contains("delivered no pictures") })

        var limited = summary(delivered: 20, decoded: 0, end: .durationLimitReached)
        limited.cancelled = true
        XCTAssertTrue(PlaybackRun.failures(limited).contains { $0.contains("decoded nothing") })

        var cut = summary(delivered: 5, decoded: 5, end: .aborted(reason: "cancelled"))
        cut.cancelled = true
        XCTAssertTrue(PlaybackRun.failures(cut).isEmpty, "a deliberate interrupt before the end is not a failure")
    }

    func testAnAbortCausedByTheRunIsNotAnExtraFailure() {
        var window = summary(delivered: 40, decoded: 3, end: .aborted(reason: "sync window"))
        window.syncWindowExhausted = true
        XCTAssertEqual(PlaybackRun.failures(window).count, 1)
        var unexplained = summary(end: .aborted(reason: "something else"))
        unexplained.cancelled = false
        XCTAssertEqual(PlaybackRun.failures(unexplained).count, 1, "an unexplained abort still fails")
    }

    // MARK: what A reports while it withholds pictures (real receiver, real stream)

    func testWithheldPicturesCoverTheJoinAndAKnownLoss() throws {
        let rate = try VideoRate.parse("30").get()
        let stream = try RealStream.encode(frames: 90, keyframeInterval: 30)

        // A join with no key picture ever: A files the pictures as lead-in, not pre-sync.
        let joining = ReceiveSession(rate: rate)
        _ = try joining.feed(streamWithoutIDRs(stream))
        let waiting = joining.outcomes
        XCTAssertTrue(waiting.isWaitingForSync)
        XCTAssertGreaterThan(waiting.picturesSeen, 50)
        XCTAssertEqual(waiting.withheldPictures, waiting.picturesSeen,
                       "every picture of a stream that never syncs is withheld")

        // A clean stream is never waiting once its first key picture has been delivered.
        let clean = ReceiveSession(rate: rate)
        let delivered = try clean.feed(stream) + clean.finish()
        XCTAssertEqual(delivered.count, 90)
        XCTAssertFalse(clean.outcomes.isWaitingForSync)
        XCTAssertEqual(clean.outcomes.withheldPictures, 0)
    }

    // MARK: reader resource lifecycle

    private func isOpen(_ descriptor: Int32) -> Bool { fcntl(descriptor, F_GETFD) != -1 }

    func testTheReaderReadsAFileToTheEndInBoundedChunksAndClosesItsDescriptor() throws {
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("mac264c-reader-\(UUID().uuidString).bin")
        let payload = Data((0..<10_000).map { UInt8($0 & 0xFF) })
        try payload.write(to: url)
        defer { try? FileManager.default.removeItem(at: url) }
        let descriptor = open(url.path, O_RDONLY)
        XCTAssertGreaterThanOrEqual(descriptor, 0)
        let reader = ChunkReader(fileDescriptor: descriptor, chunkSize: 4096)
        var total = Data()
        var chunks = 0
        readLoop: while true {
            switch reader.readChunk() {
            case .chunk(let data):
                XCTAssertLessThanOrEqual(data.count, 4096, "a chunk never exceeds the bound")
                total.append(data); chunks += 1
            case .waiting: continue
            case .endOfFile: break readLoop
            default: return XCTFail("a regular file reads to its end")
            }
        }
        XCTAssertEqual(total, payload)
        XCTAssertEqual(chunks, 3)
        XCTAssertTrue(isOpen(descriptor))
        reader.close()
        XCTAssertFalse(isOpen(descriptor), "close() releases the descriptor")
        reader.close()                                    // idempotent: never a second close
        XCTAssertEqual(reader.readChunk(), .cancelled, "a closed reader refuses further reads")
    }

    func testThePipeReaderSeesEndOfFileWhenTheWriterCloses() {
        var descriptors: [Int32] = [0, 0]
        XCTAssertEqual(pipe(&descriptors), 0)
        let reader = ChunkReader(fileDescriptor: descriptors[0], pollMilliseconds: 25)
        XCTAssertEqual(write(descriptors[1], "abc", 3), 3)
        XCTAssertEqual(reader.readChunk(), .chunk(Data("abc".utf8)))
        close(descriptors[1])
        XCTAssertEqual(reader.readChunk(), .endOfFile)
        reader.close()
        XCTAssertFalse(isOpen(descriptors[0]))
    }

    /// macOS poll(2) never reports the end of a named FIFO whose writer has closed, so a
    /// poll-only reader waited on it forever (`gl-player play - < fifo`). The reader must end.
    func testANamedPipeReaderSeesEndOfFileWhenItsWriterCloses() {
        let path = FileManager.default.temporaryDirectory
            .appendingPathComponent("mac264c-fifo-\(UUID().uuidString)").path
        XCTAssertEqual(mkfifo(path, 0o600), 0, "a test FIFO")
        defer { unlink(path) }
        let readEnd = open(path, O_RDONLY | O_NONBLOCK)
        XCTAssertGreaterThanOrEqual(readEnd, 0)
        let writeEnd = open(path, O_WRONLY)
        XCTAssertGreaterThanOrEqual(writeEnd, 0)
        let reader = ChunkReader(fileDescriptor: readEnd, pollMilliseconds: 25)
        XCTAssertEqual(write(writeEnd, "abc", 3), 3)
        XCTAssertEqual(reader.readChunk(), .chunk(Data("abc".utf8)))
        XCTAssertEqual(reader.readChunk(), .waiting, "a writer that is still open is not the end")
        close(writeEnd)
        var result = ReadResult.waiting
        for _ in 0..<40 where result == .waiting { result = reader.readChunk() }
        XCTAssertEqual(result, .endOfFile, "the closed writer ends the stream within the bound")
        reader.close()
        XCTAssertFalse(isOpen(readEnd))
    }

    /// Cancellation on a named FIFO whose writer stays open: the same prompt exit
    /// as on an anonymous pipe, on the descriptor class the end-of-stream
    /// correction touches. Only the cancel ends the read; the writer never closes.
    func testANamedPipeReaderCancelsWhileItsWriterStaysOpen() {
        let path = FileManager.default.temporaryDirectory
            .appendingPathComponent("mac264c-fifo-cancel-\(UUID().uuidString)").path
        XCTAssertEqual(mkfifo(path, 0o600), 0, "a test FIFO")
        defer { unlink(path) }
        let readEnd = open(path, O_RDONLY | O_NONBLOCK)
        XCTAssertGreaterThanOrEqual(readEnd, 0)
        let writeEnd = open(path, O_WRONLY)
        XCTAssertGreaterThanOrEqual(writeEnd, 0)
        let reader = ChunkReader(fileDescriptor: readEnd, pollMilliseconds: 25)
        XCTAssertEqual(reader.readChunk(), .waiting, "an open, idle writer is not the end")
        DispatchQueue.global().asyncAfter(deadline: .now() + 0.05) { reader.cancel() }
        let started = Date()
        var result = ReadResult.waiting
        while Date().timeIntervalSince(started) < 2 {
            result = reader.readChunk()
            if case .waiting = result { continue }
            break
        }
        XCTAssertEqual(result, .cancelled, "a blocked FIFO read returns promptly on cancel")
        XCTAssertLessThan(Date().timeIntervalSince(started), 1.0)
        close(writeEnd)
        reader.close()
        XCTAssertFalse(isOpen(readEnd))
    }

    func testDroppingTheReaderClosesTheDescriptor() {
        var descriptors: [Int32] = [0, 0]
        XCTAssertEqual(pipe(&descriptors), 0)
        var reader: ChunkReader? = ChunkReader(fileDescriptor: descriptors[0])
        XCTAssertNotNil(reader)
        reader = nil
        XCTAssertFalse(isOpen(descriptors[0]), "deinit closes a descriptor that was never closed")
        close(descriptors[1])
    }
}

/// A receiver whose `feed` builds samples and then throws: the diagnostic counter grows,
/// the delivery count must not.
private final class ThrowingReceiver: ReceiveFeeding, @unchecked Sendable {
    var outcomes = ReceiveOutcomes()
    func feed(_ chunk: Data) throws -> [ReceiveSample] {
        outcomes.samplesEmitted += 2
        throw FakeFailure.unknown
    }
    func finish() throws -> [ReceiveSample] { [] }
    func abort(reason: String) {}
}
