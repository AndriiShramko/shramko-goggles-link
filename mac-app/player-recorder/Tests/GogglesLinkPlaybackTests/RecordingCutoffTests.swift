// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// A recording stopped while its source keeps running ends at a confirmed access-unit boundary.
// A read boundary is not a picture boundary: these tests cut a real fixture at every kind of
// offset (inside a NAL unit, inside an access unit, inside a start code, exactly at a boundary)
// and with several chunk sizes, and require every admitted picture to be byte-identical to the
// same picture from an uncut parse. Offline, device-free.
import CoreMedia
import XCTest
@testable import GogglesLinkPlayback

final class RecordingCutoffTests: XCTestCase {
    private let fixture = "a_idr_start.h264"
    private func rate30() -> VideoRate { try! VideoRate.parse("30").get() }

    private func bytes(of sample: ReceiveSample) -> Data {
        guard let block = CMSampleBufferGetDataBuffer(sample.sample) else { return Data() }
        let length = CMBlockBufferGetDataLength(block)
        var data = Data(count: length)
        data.withUnsafeMutableBytes { raw in
            _ = CMBlockBufferCopyDataBytes(block, atOffset: 0, dataLength: length,
                                           destination: raw.baseAddress!)
        }
        return data
    }

    /// Every access unit's span (start, confirming position) from one parse fed in `chunk`-byte
    /// pieces, natural EOF included.
    private func spans(_ stream: Data, chunk: Int) -> [(start: Int, confirmedAt: Int)] {
        let parser = AnnexBParser()
        var out: [(Int, Int)] = []
        var offset = 0
        while offset < stream.count {
            let end = min(stream.count, offset + chunk)
            parser.feed(stream.subdata(in: offset..<end)) { _, _ in
                if let span = parser.lastEmittedSpan { out.append(span) }
            }
            offset = end
        }
        parser.flush { _, _ in if let span = parser.lastEmittedSpan { out.append(span) } }
        return out
    }

    private func reference(_ stream: Data) throws -> [Data] {
        let session = ReceiveSession(rate: rate30())
        var samples = try session.feed(stream)
        samples += try session.finish()
        return samples.map(bytes(of:))
    }

    private func feed(_ session: ReceiveSession, _ data: Data, chunk: Int) throws -> [ReceiveSample] {
        var out: [ReceiveSample] = []
        var offset = 0
        while offset < data.count {
            let end = min(data.count, offset + chunk)
            out += try session.feed(data.subdata(in: offset..<end))
            offset = end
        }
        return out
    }

    func testAccessUnitSpansDoNotDependOnChunking() throws {
        let stream = try TestStreams.fixtureData(fixture)
        let whole = spans(stream, chunk: stream.count)
        XCTAssertEqual(whole.count, 48)
        XCTAssertLessThanOrEqual(whole.first?.start ?? 99, 1, "the first start code (after any padding zero)")
        for (a, b) in zip(whole, whole.dropFirst()) {
            XCTAssertLessThan(a.start, a.confirmedAt)
            XCTAssertEqual(a.confirmedAt, b.start, "the unit that confirms a picture begins the next")
        }
        XCTAssertEqual(whole.last?.confirmedAt, stream.count, "natural EOF confirms the last picture")
        for chunk in [1, 3, 7, 188, 1000, 4096] {
            let pieces = spans(stream, chunk: chunk)
            XCTAssertEqual(pieces.map(\.start), whole.map(\.start), "chunk \(chunk)")
            XCTAssertEqual(pieces.map(\.confirmedAt), whole.map(\.confirmedAt), "chunk \(chunk)")
        }
    }

    /// The cutoff property: whatever the cut offset and chunk size, the clip holds exactly the
    /// pictures begun before the cut, each byte-identical, and nothing partial.
    func testACutoffAdmitsOnlyConfirmedWholePictures() throws {
        let stream = try TestStreams.fixtureData(fixture)
        let ref = try reference(stream)
        let starts = spans(stream, chunk: stream.count).map(\.start)
        XCTAssertEqual(ref.count, 48)
        // The source keeps running after the stop (the fixture again): a picture's end is
        // confirmed once the next picture's first unit is complete.
        let live = stream + stream
        var cuts = Set<Int>()
        for s in starts.dropFirst() {
            for d in [-1, 0, 1, 2, 3, 4, 5, 37] { cuts.insert(s + d) }   // around a boundary
        }
        for (a, b) in zip(starts, starts.dropFirst()) { cuts.insert((a + b) / 2) }  // mid-picture
        cuts.insert(1)
        cuts = cuts.filter { $0 > 0 && $0 < stream.count }
        var cases = 0
        for cut in cuts.sorted() {
            // Byte-at-a-time feeding for the first pictures; odd and transport sizes for all.
            for chunk in cut < starts[6] ? [1, 97, 4096] : [97, 4096, 9973] {
                let session = ReceiveSession(rate: rate30())
                var samples = try feed(session, live.subdata(in: 0..<cut), chunk: chunk)
                var sealed = session.sealAtNextBoundary()
                var offset = cut
                while !sealed, offset < live.count {
                    let end = min(live.count, offset + chunk)
                    samples += try session.feed(live.subdata(in: offset..<end))
                    offset = end
                    sealed = session.outcomes.end == .recordingCutoff
                }
                XCTAssertTrue(sealed, "cut \(cut) chunk \(chunk): sealed while the source runs")
                XCTAssertEqual(session.outcomes.end, .recordingCutoff)
                samples += try session.finish()   // never flushes after a seal
                // Exactly the pictures whose access unit began before the cut.
                let begun = starts.filter { $0 < cut }.count
                XCTAssertEqual(samples.count, begun, "cut \(cut) chunk \(chunk)")
                for (i, sample) in samples.enumerated() {
                    XCTAssertEqual(bytes(of: sample), ref[i], "cut \(cut) chunk \(chunk): picture \(i) intact")
                }
                XCTAssertEqual(session.outcomes.cutoffWithheldOpenPictures, 0)
                XCTAssertEqual(session.lastAdmittedConfirmedOffset,
                               samples.isEmpty ? nil : starts.indices.contains(samples.count)
                                   ? starts[samples.count] : stream.count + starts[0],
                               "cut \(cut) chunk \(chunk): the confirming position is the next picture's start")
                assertAccounting(session.outcomes)
                cases += 1
            }
        }
        XCTAssertGreaterThan(cases, 900, "the sweep ran")
    }

    func testACutoffWithNoOpenPictureSealsAtOnce() throws {
        let session = ReceiveSession(rate: rate30())
        XCTAssertTrue(session.sealAtNextBoundary(), "nothing open: sealed now")
        XCTAssertEqual(session.outcomes.end, .recordingCutoff)
        XCTAssertTrue(try session.feed(Data([0, 0, 1, 0x65])).isEmpty, "refused after the seal")
        XCTAssertFalse(session.outcomes.end.isTruncated, "a deliberate cutoff is not a truncation")
        XCTAssertFalse(session.outcomes.end.isComplete, "nor a natural end")
    }

    /// The liveness path: the source stalls after the stop, so the open picture's end is never
    /// confirmed. It is withheld and counted, never flushed. Cut inside picture 21's only slice:
    /// picture 20 is complete in the input but unconfirmed (the unit after it is incomplete), so
    /// it is the open picture withheld; picture 21's partial unit is withheld as bytes.
    func testSealNowWithholdsTheUnconfirmedPicture() throws {
        let stream = try TestStreams.fixtureData(fixture)
        let ref = try reference(stream)
        let starts = spans(stream, chunk: stream.count).map(\.start)
        let cut = (starts[21] + starts[22]) / 2
        let session = ReceiveSession(rate: rate30())
        let samples = try feed(session, stream.subdata(in: 0..<cut), chunk: 4096)
        XCTAssertFalse(session.sealAtNextBoundary(), "picture 20 is open")
        session.sealNow()
        XCTAssertEqual(session.outcomes.end, .recordingCutoff)
        XCTAssertEqual(session.outcomes.cutoffWithheldOpenPictures, 1)
        XCTAssertEqual(try session.finish().count, 0, "nothing flushed after the seal")
        XCTAssertEqual(samples.count, 20, "pictures 0...19, each confirmed")
        for (i, s) in samples.enumerated() { XCTAssertEqual(bytes(of: s), ref[i]) }
        XCTAssertGreaterThan(session.outcomes.retainedDiscardedBytes, starts[21] - starts[20] - 8,
                             "picture 20's bytes are discarded and counted")
        XCTAssertLessThanOrEqual(session.outcomes.retainedDiscardedBytes, cut - starts[20])
        assertAccounting(session.outcomes)
    }

    /// The natural end is unchanged: a stream that really ends flushes its last picture.
    func testANaturalEndStillFlushesTheLastPicture() throws {
        let stream = try TestStreams.fixtureData(fixture)
        let session = ReceiveSession(rate: rate30())
        var samples = try feed(session, stream, chunk: 4096)
        samples += try session.finish()
        XCTAssertEqual(samples.count, 48)
        XCTAssertEqual(session.outcomes.end, .endOfStream)
    }

    /// The defect mechanism in a naive implementation: a stop handled as `finish()` treats the
    /// read boundary as a natural end and admits a partial final picture.
    func testFinishAtAReadBoundaryWouldAdmitAPartialPicture() throws {
        let stream = try TestStreams.fixtureData(fixture)
        let ref = try reference(stream)
        let starts = spans(stream, chunk: stream.count).map(\.start)
        let cut = (starts[6] + starts[7]) / 2
        let session = ReceiveSession(rate: rate30())
        var samples = try feed(session, stream.subdata(in: 0..<cut), chunk: 4096)
        samples += try session.finish()
        XCTAssertEqual(samples.count, 7)
        XCTAssertNotEqual(bytes(of: samples[6]), ref[6], "finish() admitted picture 6 cut short")
    }
}
