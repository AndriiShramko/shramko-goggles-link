// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// gl-player: the issue #264 candidate on the command line. It plays a synthetic Annex-B
// H.264 stream (a file or a pipe, the maintainer's test file included), records it without
// re-encoding, and runs the regression suite. The USB transport of #262 is deliberately
// absent: everything here is driven by plain H.264 bytes.
//
//     swift run gl-player selftest
//     swift run gl-player record work/fixtures/test-1080p30.h264 --out out.mp4
//     swift run gl-player play work/fixtures/test-1080p30.h264 --record out.mp4
//     cat stream.h264 | swift run gl-player play - --record out.mov
import AppKit
import AVFoundation
import CoreMedia
import Foundation
import GogglesLinkPlayback

// MARK: command line

struct Arguments {
    var input: String?
    var output: URL?
    var play = false
    var showWindow = false
    var framesPerSecond: Double = 30
    var maxSeconds: Double?
    var selfTest = false
    /// r4 (R4-OUTPUT): explicit permission to replace an existing destination file.
    var overwrite = false
    /// r4 (R4-CLI): the first argument that could not be accepted (unparseable, non-finite,
    /// zero or negative frame rate, non-positive duration). Checked before any work runs.
    var problem: String?

    init(_ argv: [String]) {        var i = 0
        while i < argv.count {
            let a = argv[i]
            switch a {
            case "selftest": selfTest = true
            case "record", "play":
                play = a == "play"
                if i + 1 < argv.count, !argv[i + 1].hasPrefix("--") { i += 1; input = argv[i] }
            case "--out", "--record":
                if i + 1 < argv.count { i += 1; output = URL(fileURLWithPath: argv[i]) }
            case "--window": showWindow = true
            case "--no-window": showWindow = false
            case "--overwrite": overwrite = true
            case "--fps":
                if i + 1 < argv.count, let v = Double(argv[i + 1]) {
                    i += 1
                    if v.isFinite, v > 0, v <= 240 {
                        framesPerSecond = v
                    } else {
                        problem = problem ?? "--fps must be a finite frame rate above 0 and at most 240 (got \(argv[i]))"
                    }
                } else {
                    problem = problem ?? "--fps needs a numeric value"
                }
            case "--max-seconds":
                if i + 1 < argv.count, let v = Double(argv[i + 1]) {
                    i += 1
                    if v.isFinite, v > 0 {
                        maxSeconds = v
                    } else {
                        problem = problem ?? "--max-seconds must be a finite duration above 0 (got \(argv[i]))"
                    }
                } else {
                    problem = problem ?? "--max-seconds needs a numeric value"
                }
            default:
                if input == nil, !a.hasPrefix("--") { input = a }
            }
            i += 1
        }
    }
}

// MARK: main

/// The optional live window: the app would attach the player's display layer to a view;
/// this tool offers the same native path for a visual check when a screen is available.
@MainActor
func attachWindow(player: StreamPlayer) {
    let app = NSApplication.shared
    app.setActivationPolicy(.regular)
    let rect = NSRect(x: 0, y: 0, width: 960, height: 540)
    let window = NSWindow(
        contentRect: rect, styleMask: [.titled, .closable, .resizable],
        backing: .buffered, defer: false)
    window.title = "Goggles Link — gl-player (candidate)"
    let view = NSView(frame: rect)
    view.wantsLayer = true
    player.displayLayer.frame = rect
    view.layer?.addSublayer(player.displayLayer)
    window.contentView = view
    window.orderFrontRegardless()
}

if CommandLine.arguments.dropFirst().first == "selftest" {
    exit(SelfTest.run())
}

if CommandLine.arguments.dropFirst().first == "dump" {
    exit(SelfTest.dumpComparison())
}

if CommandLine.arguments.dropFirst().first == "experiment" {
    exit(SelfTest.runExperiments())
}

if CommandLine.arguments.dropFirst().first == "readback" {
    let path = CommandLine.arguments.dropFirst().dropFirst().first ?? ""
    exit(SelfTest.readback(path))
}

let arguments = Arguments(Array(CommandLine.arguments.dropFirst()))
if let problem = arguments.problem {
    FileHandle.standardError.write("gl-player: \(problem)\n".data(using: .utf8)!)
    exit(1)
}
guard let inputPath = arguments.input, !arguments.selfTest else {
    FileHandle.standardError.write("""
        usage: gl-player selftest
               gl-player play <stream.h264 | -> [--record out.mp4] [--window] [--fps 30] [--max-seconds 600] [--overwrite]
               gl-player record <stream.h264 | -> --out out.mp4 [--fps 30] [--max-seconds 600] [--overwrite]

        selftest  the regression suite (no fixtures needed; VideoToolbox makes its own stream)
        play      show the stream live, decoded by the Mac's own hardware
        record    write it to MP4 or MOV exactly as it arrives, no re-encoding

        "-" reads the stream from stdin (a pipe). --max-seconds stops feeding after that
        much stream time. --fps must be a finite frame rate above 0. An existing output
        file is refused unless --overwrite is given: without it a recording never
        replaces a file already at the destination.

        Exit code 0 on a clean end. Exit code 1 on a failure: an unreadable input, an
        invalid argument, a recording that could not be started or finalised, a recording
        that wrote no pictures, or a run that decoded nothing although the stream held
        key pictures. Recoverable picture loss (waiting for a key picture,
        resynchronisation, backpressure drops, display layer refusals) is counted in the
        summary and is not a failure.

        """.data(using: .utf8)!)
    exit(1)
}

// The player's display layer wants the main thread; the stream can be read from anywhere.
// This tool plays it the simple way: the whole run happens on the main thread, in order.
let started = Date()
let parser = AnnexBParser()
let frameInterval = 1.0 / arguments.framesPerSecond
let streamPTS = { (picture: Int) -> CMTime in
    CMTime(value: CMTimeValue(picture), timescale: CMTimeScale(arguments.framesPerSecond))
}

var recorder: StreamRecorder?
if let output = arguments.output {
    var options = StreamRecorder.Options()
    options.fileType = output.pathExtension.lowercased() == "mov" ? .mov : .mp4
    options.framesPerSecond = arguments.framesPerSecond
    options.allowOverwrite = arguments.overwrite
    recorder = StreamRecorder(url: output, options: options)
    do { try recorder!.start() } catch {
        FileHandle.standardError.write("gl-player: cannot start recording: \(error)\n".data(using: .utf8)!)
        exit(1)
    }
}

var player: StreamPlayer?
if arguments.play {
    // The whole tool runs on the main thread; the player additionally wants the main
    // actor, which is the main thread here.
    player = MainActor.assumeIsolated {
        let player = StreamPlayer()
        player.start()
        if arguments.showWindow { attachWindow(player: player) }
        return player
    }
}

// MARK: feed loop

let handle: FileHandle
if inputPath == "-" {
    handle = FileHandle.standardInput
} else {
    guard let file = FileHandle(forReadingAtPath: inputPath) else {
        FileHandle.standardError.write("gl-player: cannot open \(inputPath)\n".data(using: .utf8)!)
        exit(1)
    }
    handle = file
}

var pictureCount = 0
var chunkCount = 0
// r4 (R4-CLI): a failed input read is a fatal run failure; only a clean end of file is
// not. The status is kept so the summary still prints and the process then exits non-zero.
var inputReadFailed = false
feedLoop: while true {
    let chunk: Data?
    do {
        chunk = try handle.read(upToCount: 1 << 16)
    } catch {
        FileHandle.standardError.write("gl-player: input read failed: \(error)\n".data(using: .utf8)!)
        inputReadFailed = true
        break
    }
    guard let chunk, !chunk.isEmpty else { break }
    chunkCount += 1
    for unit in parser.feed(chunk) where unit.hasPicture {
        pictureCount += 1
        if let maxSeconds = arguments.maxSeconds,
           Double(pictureCount) * frameInterval > maxSeconds { break feedLoop }
        recorder?.ingest(unit)
        MainActor.assumeIsolated {
            player?.ingest(unit, streamPresentationTimeStamp: streamPTS(pictureCount))
        }
        // Real-time pacing: the file is 30 pictures a second, so the run shows what the
        // goggles would ask of the Mac (the CPU number only means something at real pace).
        if arguments.play || arguments.output != nil {
            let target = started.addingTimeInterval(Double(pictureCount) * frameInterval)
            let pause = target.timeIntervalSinceNow
            if pause > 0 {
                let pauseDuration = min(pause, frameInterval * 2)
                if arguments.play {
                    // AVSampleBufferDisplayLayer presents on the main run loop. Pump it
                    // during the pause so the enqueued picture is actually presented and
                    // the window processes events; sleeping the main thread instead stalls
                    // presentation entirely (the r2 failure: frames decoded and enqueued,
                    // never shown).
                    RunLoop.main.run(mode: .default, before: Date(timeIntervalSinceNow: pauseDuration))
                } else {
                    Thread.sleep(forTimeInterval: pauseDuration)
                }
            }
        }
    }
}
for unit in parser.flush() where unit.hasPicture {
    pictureCount += 1
    recorder?.ingest(unit)
    MainActor.assumeIsolated {
        player?.ingest(unit, streamPresentationTimeStamp: streamPTS(pictureCount))
    }
}
if arguments.play {
    // Let the last enqueued pictures present before stop flushes the layer.
    RunLoop.main.run(mode: .default, before: Date(timeIntervalSinceNow: frameInterval * 4))
}
try? handle.close()

// MARK: shut down and report

var playerStats: StreamPlayer.Stats?
var playerPhase: StreamPlayer.Phase?
var layerStatusWord = "n/a"
MainActor.assumeIsolated {
    // Capture the layer's presentation state before stop flushes it, so the summary
    // reports whether the layer reached "rendering" (its readiness signal), not just
    // how many pictures were enqueued.
    if let layer = player?.displayLayer {
        switch layer.status {
        case .rendering: layerStatusWord = "rendering"
        case .failed: layerStatusWord = "failed"
        case .unknown: layerStatusWord = "unknown"
        @unknown default: layerStatusWord = "unknown"
        }
    }
    player?.stop()
    playerStats = player?.stats
    playerPhase = player?.phase
}
var recorded = 0
// r4 (R4-CLI): a recording that cannot be finalised is a fatal run failure (it used to
// print a note and still exit 0). The summary still prints before the non-zero exit.
var recordingFailed = false
if let recorder {
    do {
        try recorder.finish(timeout: 60)
        recorded = recorder.stats.picturesWritten
    } catch {
        FileHandle.standardError.write("gl-player: recording failed: \(error)\n".data(using: .utf8)!)
        recordingFailed = true
    }
}

let elapsed = Date().timeIntervalSince(started)
let decoderStats = playerStats?.decoder
print("""
    gl-player done in \(String(format: "%.1f", elapsed)) s
      stream: \(pictureCount) pictures from \(chunkCount) chunks, \(parser.stats.accessUnitsEmitted) access units, \(parser.stats.garbageBytes) garbage bytes, \(parser.stats.truncatedTailBytes) truncated tail bytes
      decoder: \(decoderStats?.framesDecoded ?? 0) frames decoded, hardware \(decoderStats?.usesHardwareAcceleratedDecoder.map { $0 ? "yes" : "no (software fallback)" } ?? "not reached"), \(decoderStats?.resynchronisations ?? 0) resynchronisations
      player: \(playerStats?.picturesEnqueued ?? 0) enqueued, \(playerStats?.picturesDroppedForBackpressure ?? 0) dropped for backpressure, layer failures \(playerStats?.layerFailures ?? 0), layer \(layerStatusWord), phase \(playerPhase?.rawValue ?? "not started")
      recorder: \(recorded) pictures written, \(recorder?.stats.picturesDroppedBeforeKeyPicture ?? 0) dropped before the first key picture, \(recorder?.stats.picturesDroppedForOverflow ?? 0) dropped for overflow
    """)
if let output = arguments.output, recorded > 0 {
    let size = (try? FileManager.default.attributesOfItem(atPath: output.path)[.size] as? Int) ?? 0
    print("      file: \(output.path) (\(size) bytes)")
}
// r7: publication can succeed with a non-fatal note (a cleanup or directory-flush
// step that failed after the destination already held the recording). Say it.
if let recorder, !recorder.stats.publicationWarnings.isEmpty {
    print("      note: \(recorder.stats.publicationWarnings.joined(separator: "; "))")
}
if arguments.play && (playerStats?.layerFailures ?? 0) > 0 {
    print("      note: the display layer refused the stream (\(playerStats?.lastLayerFailure ?? "")); decoding and recording continued headlessly")
}

// MARK: exit status (r4, R4-CLI)
//
// Fatal run failures propagate a non-zero exit: an unreadable input, a recording that
// could not be started (already exited above) or finalised, and a playback run that
// decoded nothing although the stream held key pictures (a decoder that never started
// is not recoverable picture loss). Recoverable behaviour stays non-fatal: pictures
// dropped while waiting for a key picture, resynchronisation after a decode error or a
// callback timeout, backpressure drops and display-layer refusals are counted in the
// summary and do not change the exit status.
var failures: [String] = []
if inputReadFailed { failures.append("the input could not be read to the end") }
if recordingFailed { failures.append("the recording failed to finalise") }
if arguments.play, parser.stats.idrPicturesEmitted > 0,
   (playerStats?.decoder.framesDecoded ?? 0) == 0 {
    failures.append("playback decoded nothing although the stream held key pictures")
}
if !failures.isEmpty {
    FileHandle.standardError.write("gl-player: FAILED: \(failures.joined(separator: "; "))\n".data(using: .utf8)!)
    exit(1)
}
exit(0)
