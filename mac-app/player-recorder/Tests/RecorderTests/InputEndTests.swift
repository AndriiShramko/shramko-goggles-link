// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Input end-of-stream regression for the recorder. A named FIFO (mkfifo) is a
// supported way of feeding the recorder, and macOS gives no readiness signal
// when its last writer closes (characterised in the production feed loop).
// The FIFO cases drive the built `gl-record` executable against a real FIFO
// and require the whole lifecycle, not just process termination: complete
// input consumption, end-of-stream flushing (all 48 fixture pictures,
// including the tail that only the EOF flush can emit), a finalised and
// structurally verified movie, complete sample accounting in the summary,
// publication of the expected recording, and no staging left behind. The
// lifecycle cases cover a delayed producer, stdin fed from a FIFO, and an
// interruption while the recorder is still waiting for a producer. The
// anonymous-pipe cases are the contrast the FIFO policy must not disturb:
// a pipe ends at its close unconditionally, including when it carried no
// bytes at all.
import Darwin
import Foundation
import XCTest

final class InputEndTests: XCTestCase {

    /// The clean fixture stream: 48 pictures in 43,733 bytes (the vector the
    /// receiver suite characterises as `a_idr_start.h264`).
    private func fixtureData() throws -> Data {
        try fixture("a_idr_start.h264")
    }

    private func directoryEntries(_ dir: URL) -> [String] {
        ((try? FileManager.default.contentsOfDirectory(atPath: dir.path)) ?? []).sorted()
    }

    /// Writes `data` to a FIFO from its own thread, so the test thread can run
    /// the recorder concurrently. The connect uses a nonblocking retry loop
    /// with its own deadline: if the recorder never opens the FIFO the
    /// producer gives up and reports it instead of blocking the suite.
    private final class Producer: @unchecked Sendable {
        /// The state the producer thread and the test share.
        private final class State: @unchecked Sendable {
            let condition = NSCondition()
            var finished = false
            var failure: String?
        }

        private let state = State()
        private let thread: Thread

        init(path: String, data: Data, delay: TimeInterval = 0, chunks: Int = 3) {
            let state = self.state
            self.thread = Thread {
                if delay > 0 { Thread.sleep(forTimeInterval: delay) }
                var fd: Int32 = -1
                let deadline = Date(timeIntervalSinceNow: 15)
                while fd < 0, Date() < deadline {
                    fd = open(path, O_WRONLY | O_NONBLOCK)
                    if fd < 0, errno != ENXIO && errno != EAGAIN {
                        break // a real failure, not "no reader yet"
                    }
                    if fd < 0 { Thread.sleep(forTimeInterval: 0.05) }
                }
                var failure: String?
                if fd < 0 {
                    failure = "producer could not open \(path): \(String(cString: strerror(errno)))"
                } else {
                    // A real producer blocks when the FIFO buffer is full: the
                    // recorder paces its reads, so writes must wait (bounded)
                    // for room instead of failing on the first EAGAIN.
                    var offset = 0
                    let piece = max(1, data.count / chunks)
                    let writeDeadline = Date(timeIntervalSinceNow: 20)
                    while offset < data.count, failure == nil {
                        let end = min(data.count, offset + piece)
                        let written = data[offset..<end].withUnsafeBytes {
                            write(fd, $0.baseAddress, $0.count)
                        }
                        if written > 0 {
                            offset += written
                            continue
                        }
                        if written < 0, errno == EAGAIN || errno == EINTR {
                            if Date() > writeDeadline {
                                failure = "producer timed out writing to \(path)"
                                break
                            }
                            Thread.sleep(forTimeInterval: 0.01)
                            continue
                        }
                        failure = "producer write failed: \(String(cString: strerror(errno)))"
                        break
                    }
                    close(fd)
                }
                state.condition.lock()
                state.failure = failure
                state.finished = true
                state.condition.broadcast()
                state.condition.unlock()
            }
        }

        func start() { thread.start() }

        /// True when the producer closed (or failed) within `timeout`.
        func waitUntilClosed(timeout: TimeInterval = 15) -> Bool {
            state.condition.lock(); defer { state.condition.unlock() }
            let deadline = Date(timeIntervalSinceNow: timeout)
            while !state.finished {
                if !state.condition.wait(until: deadline) { break }
            }
            return state.finished
        }

        var errorMessage: String? {
            state.condition.lock(); defer { state.condition.unlock() }
            return state.failure
        }
    }

    /// The accounting a complete run must show: every offered picture in
    /// exactly one bucket, and every queued picture written.
    private func assertCompleteAccounting(_ stdout: String,
                                          file: StaticString = #filePath, line: UInt = #line) {
        XCTAssertTrue(stdout.contains("48 pictures offered"),
                      "the whole fixture stream must be consumed: \(stdout)", file: file, line: line)
        XCTAssertTrue(stdout.contains(
            "48 offered = 0 before start + 0 after finish + 0 suppressed after loss"
                + " + 0 suppressed after failure + 0 dropped at the bound + 48 queued"),
            "every offered picture must reconcile: \(stdout)", file: file, line: line)
        XCTAssertTrue(stdout.contains("48 = 48 written + 0 terminal + 0 cancelled + 0 discarded"),
                      "every queued picture must be written: \(stdout)", file: file, line: line)
        XCTAssertTrue(stdout.contains("48 pictures written"),
                      "the summary must count the written pictures: \(stdout)", file: file, line: line)
    }

    // MARK: producer closure

    /// The regression itself: the producer writes the fixture and closes the
    /// FIFO. The recorder must observe the end of the stream (which on macOS
    /// is invisible to poll), flush the tail picture through the parser,
    /// finalise, verify and publish the complete recording, and exit 0. The
    /// pre-correction feed loop hung here forever after the producer closed.
    func testFIFOProducerCloseEndsTheStreamAndPublishesTheCompleteRecording() throws {
        let data = try fixtureData()
        try withScratch("fifo-close") { dir in
            let fifo = try makeFIFO(named: "stream.h264", in: dir)
            let destination = dir.appendingPathComponent("out.mp4")
            let producer = Producer(path: fifo, data: data)
            producer.start()
            let run = try CLIHarness.run(
                ["record", fifo, "--out", destination.path, "--fps", "30"], in: dir, timeout: 30)
            XCTAssertTrue(producer.waitUntilClosed(), "the producer must be joined")
            XCTAssertNil(producer.errorMessage, "the producer must write the stream cleanly")
            XCTAssertEqual(run.status, 0, "a clean FIFO run must exit 0 (stderr: \(run.stderr))")
            assertCompleteAccounting(run.stdout)
            XCTAssertTrue(run.stdout.contains("published: \(destination.path)"),
                          "the recording must be published at the requested path: \(run.stdout)")
            let size = (try? FileManager.default
                .attributesOfItem(atPath: destination.path)[.size] as? Int) ?? 0
            XCTAssertGreaterThan(size, 0, "the destination must hold the recording")
            XCTAssertEqual(directoryEntries(dir), ["out.mp4", "stream.h264"],
                           "only the published recording and the FIFO may remain: \(directoryEntries(dir))")
        }
    }

    // MARK: delayed input

    /// A producer that connects late must be waited for: the pre-writer window
    /// of a named FIFO reads like an empty end-of-stream on macOS and must not
    /// end the recording. The run then consumes and publishes everything.
    func testDelayedFIFOProducerIsWaitedForAndThenRecordsCompletely() throws {
        let data = try fixtureData()
        try withScratch("fifo-delayed") { dir in
            let fifo = try makeFIFO(named: "stream.h264", in: dir)
            let destination = dir.appendingPathComponent("out.mp4")
            // Well past many poll cycles: an early false end-of-stream would
            // finalise an empty recording here (exit 1, nothing published).
            let producer = Producer(path: fifo, data: data, delay: 1.5)
            producer.start()
            let run = try CLIHarness.run(
                ["record", fifo, "--out", destination.path, "--fps", "30"], in: dir, timeout: 30)
            XCTAssertTrue(producer.waitUntilClosed(), "the producer must be joined")
            XCTAssertEqual(run.status, 0,
                           "a delayed producer must still record cleanly (stderr: \(run.stderr))")
            assertCompleteAccounting(run.stdout)
            XCTAssertEqual(directoryEntries(dir), ["out.mp4", "stream.h264"],
                           "only the published recording and the FIFO may remain")
        }
    }

    // MARK: stdin through a FIFO

    /// `-` with stdin redirected from a named FIFO follows the same policy:
    /// the descriptor classification must recognise the FIFO behind stdin.
    func testFIFOBackedStdinRecordsAndPublishes() throws {
        let data = try fixtureData()
        try withScratch("fifo-stdin") { dir in
            let fifo = try makeFIFO(named: "stream.h264", in: dir)
            let destination = dir.appendingPathComponent("out.mov")
            let producer = Producer(path: fifo, data: data, delay: 0.2)
            producer.start()
            let reader = open(fifo, O_RDONLY | O_NONBLOCK)
            guard reader >= 0 else {
                XCTFail("cannot open the FIFO for stdin: \(String(cString: strerror(errno)))")
                return
            }
            let handle = FileHandle(fileDescriptor: reader, closeOnDealloc: true)
            let run = try CLIHarness.run(
                ["record", "-", "--out", destination.path, "--fps", "30"],
                in: dir, timeout: 30, standardInput: handle)
            XCTAssertTrue(producer.waitUntilClosed(), "the producer must be joined")
            XCTAssertEqual(run.status, 0,
                           "FIFO-backed stdin must record cleanly (stderr: \(run.stderr))")
            assertCompleteAccounting(run.stdout)
            XCTAssertEqual(directoryEntries(dir), ["out.mov", "stream.h264"],
                           "only the published recording and the FIFO may remain")
        }
    }

    // MARK: interruption while waiting

    /// With no producer at all the recorder waits interruptibly. A SIGTERM
    /// while waiting cancels the run: exit 1, nothing published, no staging
    /// and no retained file left behind.
    func testInterruptionWhileWaitingForAProducerLeavesNothingBehind() throws {
        try withScratch("fifo-waiting") { dir in
            let fifo = try makeFIFO(named: "stream.h264", in: dir)
            let destination = dir.appendingPathComponent("out.mp4")
            var child: pid_t = 0
            let run = try CLIHarness.run(
                ["record", fifo, "--out", destination.path, "--fps", "30"],
                in: dir, timeout: 30) { process in
                    let pid = process.processIdentifier
                    child = pid
                    DispatchQueue.global().async {
                        Thread.sleep(forTimeInterval: 1.0)
                        kill(pid, SIGTERM)
                    }
                }
            XCTAssertNotEqual(child, 0, "the child process must have been observed")
            XCTAssertEqual(run.status, 1, "an interrupted run exits 1 (stdout: \(run.stdout))")
            XCTAssertTrue(run.stderr.contains("recording interrupted before publication"),
                          "the interruption must be reported: \(run.stderr)")
            XCTAssertFalse(FileManager.default.fileExists(atPath: destination.path),
                           "an interrupted run never publishes")
            XCTAssertEqual(directoryEntries(dir), ["stream.h264"],
                           "no staging and no retained file may remain")
        }
    }

    // MARK: anonymous pipe contrast

    /// An anonymous pipe ends at its close, exactly as before the FIFO
    /// correction: the FIFO writer-history policy must never apply to it.
    func testAnonymousPipeStdinPublishesTheCompleteRecording() throws {
        let data = try fixtureData()
        try withScratch("pipe-close") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            let pipe = Pipe()
            // A real producer writes concurrently; a full pipe buffer must not
            // block the test thread before the recorder even starts.
            let writerDone = DispatchSemaphore(value: 0)
            DispatchQueue.global().async {
                try? pipe.fileHandleForWriting.write(contentsOf: data)
                try? pipe.fileHandleForWriting.close()
                writerDone.signal()
            }
            let run = try CLIHarness.run(
                ["record", "-", "--out", destination.path, "--fps", "30"],
                in: dir, timeout: 30, standardInput: pipe.fileHandleForReading)
            XCTAssertEqual(writerDone.wait(timeout: .now() + 15), .success,
                           "the pipe writer must finish")
            XCTAssertEqual(run.status, 0, "a clean pipe run must exit 0 (stderr: \(run.stderr))")
            assertCompleteAccounting(run.stdout)
            XCTAssertEqual(directoryEntries(dir), ["out.mp4"],
                           "only the published recording may remain")
        }
    }

    /// The sharp end of the classification: a pipe that carried no bytes at
    /// all still ends its stream at close. Misclassifying it as a named FIFO
    /// would leave the recorder waiting for a producer that already left.
    func testEmptyPipeStdinEndsWithAFailureNotAHang() throws {
        try withScratch("pipe-empty") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            let pipe = Pipe()
            try pipe.fileHandleForWriting.close()
            let run = try CLIHarness.run(
                ["record", "-", "--out", destination.path, "--fps", "30"],
                in: dir, timeout: 30, standardInput: pipe.fileHandleForReading)
            XCTAssertEqual(run.status, 1,
                           "an empty recording is a failure, not a success: \(run.stdout)")
            XCTAssertTrue(run.stderr.contains("without a single picture"),
                          "the failure must say nothing was recorded: \(run.stderr)")
            XCTAssertFalse(FileManager.default.fileExists(atPath: destination.path),
                           "nothing may be published")
            XCTAssertEqual(directoryEntries(dir), [],
                           "no staging and no retained file may remain")
        }
    }

    // MARK: descriptor flag hygiene

    /// A startup failure after the input descriptor flags were changed must
    /// leave an inherited stdin exactly as it was found. The command sets
    /// O_NONBLOCK on the shared open-file description for its read loop; if it
    /// exits before the loop (here: an existing destination refuses the run)
    /// without restoring the flags, the parent's own stdin is left
    /// nonblocking — demonstrated as a failure against the uncorrected
    /// command, and guarded here permanently.
    func testStartupFailureRestoresTheInheritedStdinDescriptorFlags() throws {
        try withScratch("stdin-flags") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            scratchWrite(destination, "existing")
            let pipe = Pipe()
            let handle = pipe.fileHandleForReading
            let before = fcntl(handle.fileDescriptor, F_GETFL, 0)
            let run = try CLIHarness.run(
                ["record", "-", "--out", destination.path, "--fps", "30"],
                in: dir, timeout: 20, standardInput: handle)
            XCTAssertEqual(run.status, 1,
                           "a refused destination must fail (stderr: \(run.stderr))")
            XCTAssertTrue(run.stderr.contains("cannot start recording"),
                          "the failure must name the startup refusal: \(run.stderr)")
            XCTAssertTrue(run.stderr.contains("an entry already exists"),
                          "the failure must carry the destination reason: \(run.stderr)")
            XCTAssertEqual(scratchText(destination), "existing",
                           "the destination must be untouched")
            let after = fcntl(handle.fileDescriptor, F_GETFL, 0)
            XCTAssertGreaterThanOrEqual(before, 0, "the stdin flags must be readable")
            XCTAssertEqual(after, before,
                           "the inherited stdin descriptor flags must be restored"
                             + " (before \(before), after \(after))")
            XCTAssertEqual(after & O_NONBLOCK, 0,
                           "the inherited stdin must not be left nonblocking")
        }
    }
}
