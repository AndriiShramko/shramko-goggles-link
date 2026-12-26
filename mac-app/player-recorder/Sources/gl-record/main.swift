// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// gl-record records a single clip from an Annex-B H.264 file, pipe or FIFO
// using the explicit rational source rate. The exit code describes the result:
//
//     exit 0  a clean selected interval, structurally verified, published under
//             the requested name
//     exit 2  a validated, nonempty, contiguous prefix after a detected loss or
//             irrecoverable event, kept at the exclusive sibling
//             stem.incomplete-ID.ext (never the requested name, never replacing
//             an existing destination, even with --overwrite)
//     exit 1  anything else: invalid arguments, an unreadable input, an alias
//             between input and output, a recording that recorded nothing, a
//             writer or verification failure, a refused publication, or a
//             deliberate interruption (which keeps nothing once the writer queue
//             is free; an append still wedged at the bounded cleanup join can
//             leave the hidden partial file if the process exits first)
//
// The command consumes local H.264 bytes. USB transport is tracked in #262.
import AVFoundation
import Darwin
import Foundation
import GogglesLinkPlayback
import GogglesLinkRecorder

// MARK: command line

struct Arguments {
    var input: String?
    var output: URL?
    /// The explicit stream rate: nil until `--fps` supplies one. There is no
    /// implicit default — an absent value is rejected before any work begins.
    var fps: String?
    var maxSeconds: String?
    var overwrite = false
    var help = false
    /// The first argument that could not be accepted. Checked before any work runs.
    var problem: String?

    init(_ argv: [String]) {
        var index = 0
        while index < argv.count {
            let argument = argv[index]
            switch argument {
            case "record":
                break
            case "--help", "-h":
                help = true
            case "--out":
                if index + 1 < argv.count, !argv[index + 1].hasPrefix("--") {
                    index += 1
                    output = URL(fileURLWithPath: argv[index])
                } else {
                    problem = problem ?? "--out needs a path"
                }
            case "--overwrite":
                overwrite = true
            case "--fps":
                if index + 1 < argv.count, !argv[index + 1].hasPrefix("--") {
                    index += 1
                    fps = argv[index]
                } else {
                    problem = problem ?? "--fps needs a value"
                }
            case "--max-seconds":
                if index + 1 < argv.count, !argv[index + 1].hasPrefix("--") {
                    index += 1
                    maxSeconds = argv[index]
                } else {
                    problem = problem ?? "--max-seconds needs a value"
                }
            default:
                if argument.hasPrefix("--") {
                    problem = problem ?? "unknown option: \(argument)"
                } else if input == nil {
                    input = argument
                } else {
                    problem = problem ?? "unexpected argument: \(argument)"
                }
            }
            index += 1
        }
    }
}

let usage = """
    usage: gl-record record <stream.h264 | -> --out out.mp4 --fps 30 [--max-seconds 600] [--overwrite]

    record    write the stream to MP4 or MOV exactly as it arrives, no re-encoding
    --out     the destination file; .mov selects MOV, anything else MP4
    --fps     the required stream rate: "30", "29.97", "30000/1001" (1-240);
              there is no default — the rate must be stated explicitly
    --max-seconds  stop the selection at an exact duration limit
    --overwrite  authorise replacing an existing destination file
    -         read the stream from stdin (a pipe or named FIFO)

    Exit code 0 on a clean, verified interval. Exit code 2 when a detected loss
    or irrecoverable event left a validated contiguous prefix, kept at the
    exclusive sibling stem.incomplete-ID.ext — never under the requested name
    and never replacing an existing destination. Exit code 1 on any failure:
    invalid arguments, an unreadable input, an input that is also the output, a
    recording that could not be started, finalised or verified, a refused
    publication (the finished recording, if any, is reported where it was kept),
    or an interruption (which keeps nothing once the writer queue is free; an
    append still wedged at the bounded cleanup join can leave the hidden partial
    file if the process exits before the abandoned cleanup runs).

    """

func fail(_ message: String) -> Never {
    FileHandle.standardError.write("gl-record: \(message)\n".data(using: .utf8)!)
    exit(1)
}

// MARK: main

/// The interruption flag: one word written only from the signal handler (a
/// single `sig_atomic_t`-style store, no locks, no allocation) and read between
/// chunks on the feeding thread. Kept off the main-actor-isolated top-level
/// scope so the C signal handler can write it.
enum InterruptState {
    nonisolated(unsafe) static var flag: Int32 = 0

}

let arguments = Arguments(Array(CommandLine.arguments.dropFirst()))

if arguments.help {
    print(usage)
    exit(0)
}
if let problem = arguments.problem {
    fail("\(problem)\n\n\(usage)")
}
// The command word is required: `gl-record` alone is a usage failure.
guard CommandLine.arguments.dropFirst().first == "record" else {
    fail("the record command is required\n\n\(usage)")
}
guard let inputPath = arguments.input else {
    fail("an input stream is required\n\n\(usage)")
}
guard let outputURL = arguments.output else {
    fail("--out is required\n\n\(usage)")
}

// The explicit clock: `--fps` is required and the receive library's optional-input parse
// contract is used unchanged, so an absent value is rejected as `.absent`
// exactly as the receive library reports it. There is no default rate and
// every rejection carries its reason. This runs before the input is opened
// and before any recording output or staging file is created.
let rate: VideoRate
switch VideoRate.parse(arguments.fps) {
case .success(let parsed): rate = parsed
case .failure(.absent):
    fail("--fps is required; there is no default frame rate\n\n\(usage)")
case .failure(let reject):
    fail("--fps must be a finite frame rate above 0 and at most 240"
        + " (got \(arguments.fps ?? ""): \(reject.reason))")
}
let limit: ExactDuration?
if let text = arguments.maxSeconds {
    switch ExactDuration.parse(text) {
    case .success(let parsed): limit = parsed
    case .failure(let reject):
        fail("--max-seconds must be a finite duration above 0 (got \(text): \(reject.reason))")
    }
} else {
    limit = nil
}

_ = signal(SIGINT, { _ in InterruptState.flag = 1 })
_ = signal(SIGTERM, { _ in InterruptState.flag = 1 })

// Keep the opened input descriptor until publication so both the initial check
// and the precommit check can identify regular-file stdin and redirected paths.
let inputFD = inputPath == "-" ? STDIN_FILENO : open(inputPath, O_RDONLY | O_NONBLOCK)
guard inputFD >= 0 else { fail("cannot open \(inputPath): \(String(cString: strerror(errno)))") }
do {
    try AliasGuard.check(inputDescriptor: inputFD, input: inputPath, output: outputURL.path)
} catch {
    if inputPath != "-" { close(inputFD) }
    fail("\(error)")
}

// The feed loop waits with a finite poll timeout and classifies an idle
// descriptor with one nonblocking read, so the descriptor must never block.
// The open-file-description flag is set here for stdin as well (the flag is
// shared with any parent that kept the same description, which every
// redirection-aware shell already tolerates for its own pipelines).
let openedFlags = fcntl(inputFD, F_GETFL)
guard openedFlags >= 0, fcntl(inputFD, F_SETFL, openedFlags | O_NONBLOCK) >= 0 else {
    if inputPath != "-" { close(inputFD) }
    fail("cannot configure \(inputPath == "-" ? "stdin" : inputPath)"
        + " for nonblocking reads: \(String(cString: strerror(errno)))")
}

// End-of-stream classification (macOS named-pipe semantics).
//
// On macOS a named FIFO (a mkfifo path, or stdin redirected from one) reports
// its end-of-stream to nobody: after the last writer closes, poll(2) and
// kqueue(2) deliver no readiness change at all, and only read(2) itself
// observes the end, as a zero return. The same zero return also happens
// while no producer has opened the FIFO yet, so on a named FIFO a zero read
// ends the stream only after a writer was observed: bytes read, or an EAGAIN
// which only a connected, idle writer can produce. Regular files and
// anonymous pipes end the stream at a zero read unconditionally — an
// anonymous pipe shares the S_IFIFO mode but has no path (F_GETPATH fails),
// and unlike a named FIFO it always has a writer side until its end. This
// behavior was observed on macOS 27.0.1 and is covered by InputEndTests.
var namedFIFOPath = [CChar](repeating: 0, count: Int(MAXPATHLEN) + 1)
var inputInfo = stat()
let inputIsNamedFIFO = fstat(inputFD, &inputInfo) == 0
    && (inputInfo.st_mode & S_IFMT) == S_IFIFO
    && fcntl(inputFD, F_GETPATH, &namedFIFOPath) == 0
var inputSawWriter = false

var recorderOptions = StreamRecorder.Options()
recorderOptions.fileType = outputURL.pathExtension.lowercased() == "mov" ? .mov : .mp4
recorderOptions.allowOverwrite = arguments.overwrite
let recorder = StreamRecorder(url: outputURL, rate: rate, limit: limit,
                              options: recorderOptions)
do {
    try recorder.start()
} catch {
    // Startup fails after the descriptor flags were changed: restore the
    // original flags before exiting. An inherited descriptor (stdin) shares
    // its open-file-description flags with the parent, so a failed run must
    // leave it exactly as it was found.
    _ = fcntl(inputFD, F_SETFL, openedFlags)
    if inputPath != "-" { close(inputFD) }
    fail("cannot start recording: \(error)")
}

// MARK: feed loop

let started = DispatchTime.now()
let frameInterval = Double(rate.denominator) / Double(rate.numerator)
var chunkCount = 0
var inputReadFailed = false
var streamFailure: String?
var inputBuffer = [UInt8](repeating: 0, count: 1 << 16)

while InterruptState.flag == 0 && !recorder.shouldStopReading {
    // Polling with a finite timeout also observes interruption when a pipe is
    // open and idle, or when a writer failure stops a live input mid-run. The
    // timeout is the bounded wait only: a silent descriptor is never assumed
    // to be at its end (a closed FIFO writer is silent on macOS — see the
    // classification above), so one nonblocking read per wait classifies it.
    var descriptor = pollfd(fd: inputFD, events: Int16(POLLIN), revents: 0)
    let ready = poll(&descriptor, 1, 100)
    if InterruptState.flag != 0 { break }
    if ready < 0 && errno != EINTR {
        inputReadFailed = true
        recorder.abortInput(reason: "poll failed: \(String(cString: strerror(errno)))")
        break
    }
    let count = inputBuffer.withUnsafeMutableBytes { read(inputFD, $0.baseAddress, $0.count) }
    if count == 0 {
        // End of stream. On a named FIFO the same zero return also means "no
        // producer has connected yet": keep waiting interruptibly for a
        // delayed producer instead of finalising an empty recording.
        if inputIsNamedFIFO && !inputSawWriter { continue }
        break
    }
    if count < 0 {
        if errno == EINTR { continue }
        if errno == EAGAIN {
            // Nothing arrived. On a named FIFO EAGAIN proves a writer is
            // connected and idle, so a later zero read is a real end.
            if inputIsNamedFIFO { inputSawWriter = true }
            continue
        }
        inputReadFailed = true
        recorder.abortInput(reason: "read failed: \(String(cString: strerror(errno)))")
        break
    }
    if inputIsNamedFIFO { inputSawWriter = true }
    chunkCount += 1
    do {
        try autoreleasepool { try recorder.feed(Data(inputBuffer.prefix(count))) }
    } catch {
        streamFailure = String(describing: error)
        break
    }

    // A regular file can supply many pictures in one read. Pace it against the
    // cumulative slot clock, with short interruptible waits. A live pipe may
    // already be paced by its producer.
    let target = started + Double(recorder.picturesOffered) * frameInterval
    while InterruptState.flag == 0 && !recorder.shouldStopReading {
        let now = DispatchTime.now()
        guard now < target else { break }
        Thread.sleep(forTimeInterval: min(0.05, Double(target.uptimeNanoseconds - now.uptimeNanoseconds) / 1e9))
    }
}

// MARK: outcome

var publishedNote = ""
var exitCode = 0
let finishStarted = DispatchTime.now()
do {
    if InterruptState.flag != 0 {
        recorder.abort()
        throw StreamRecorder.RecorderError.interrupted
    }
    let outcome = try recorder.finish(timeout: 60, isInterrupted: { InterruptState.flag != 0 }) {
        try AliasGuard.check(inputDescriptor: inputFD, input: inputPath, output: outputURL.path)
    }
    switch outcome {
    case .published(let path):
        let size = (try? FileManager.default.attributesOfItem(atPath: path.path)[.size] as? Int) ?? 0
        publishedNote = "published: \(path.path) (\(size ?? 0) bytes)"
    case .publishedIncomplete(let path, let reason):
        let size = (try? FileManager.default.attributesOfItem(atPath: path.path)[.size] as? Int) ?? 0
        publishedNote = "incomplete: \(reason)\n"
            + "      kept at: \(path.path) (\(size ?? 0) bytes, validated contiguous prefix)"
        exitCode = 2
    }
} catch {
    FileHandle.standardError.write(
        "gl-record: recording failed: \(error)\n".data(using: .utf8)!)
    exitCode = 1
}

// MARK: summary (always printed, before the exit status)

// The nonblocking flag was set on a possibly shared open-file description
// (notably stdin): restore the original flags before leaving, so nothing
// inherited from a parent observes this run's read policy afterwards.
_ = fcntl(inputFD, F_SETFL, openedFlags)
if inputPath != "-" { close(inputFD) }
let ended = DispatchTime.now()
let elapsed = Double(ended.uptimeNanoseconds - started.uptimeNanoseconds) / 1e9
let finishElapsed = Double(ended.uptimeNanoseconds - finishStarted.uptimeNanoseconds) / 1e9
let peak = recorder.pendingHighWater
let stats = recorder.stats
print("""
    gl-record done in \(String(format: "%.1f", elapsed)) s
      stream: \(recorder.picturesOffered) pictures offered from \(chunkCount) chunks
      reconcile: \(stats.samplesOffered) offered = \(stats.offeredBeforeStart) before start + \(stats.offeredAfterFinish) after finish + \(stats.samplesSuppressedAfterLoss) suppressed after loss + \(stats.samplesSuppressedAfterFailure) suppressed after failure + \(stats.samplesDroppedForOverflow) dropped at the bound + \(stats.samplesQueued) queued
      queued: \(stats.samplesQueued) = \(stats.picturesWritten) written + \(stats.samplesTerminalFailure) terminal + \(stats.samplesCancelled) cancelled + \(stats.samplesDiscardedOnLoss) discarded; pending \(recorder.pendingPictures)
      writer: \(stats.picturesWritten) pictures written, \(stats.bytesWritten) bytes, \(stats.appendRefusals) refusals, \(stats.appendAttempts) attempts
      peak pending: \(peak.pictures) pictures, \(peak.bytes) bytes
      finish and publication: \(String(format: "%.3f", finishElapsed)) s
    """)
if let reason = recorder.lossReason {
    print("      loss: \(reason)")
}
if let streamFailure {
    print("      stream: \(streamFailure)")
}
if inputReadFailed {
    print("      input: the input could not be read to the end")
}
if !stats.publicationWarnings.isEmpty {
    print("      note: \(stats.publicationWarnings.joined(separator: "; "))")
}
if !publishedNote.isEmpty {
    print("      \(publishedNote)")
}

// A clean exit requires a clean run: a read or stream failure can never be
// reported as success even if some later step succeeded.
if exitCode == 0 && (inputReadFailed || streamFailure != nil) {
    exitCode = 1
}
exit(Int32(exitCode))
