// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// gl-receive: the integrated receive command. It runs the complete native
// pipeline — transport source → H.264 receive → VideoToolbox playback and AVFoundation
// recording — headless (or with --window), emitting JSON-line events on stdout. It is the
// offline-qualification and CLI entry point; the native app runs the same GogglesLinkReceive
// pipeline in-process.
//
//   gl-receive --nominal --record clip.mp4 stream.h264
//   gl-receive --fps 30000/1001 --record clip.mov --mov - < stream.h264
//   gl-receive --nominal --no-playback --record clip.mp4 --no-pace stream.h264
//   gl-receive --nominal --usb --bus 1 --port-path 1,2 --python /usr/bin/python3 \
//              --bridge mac-app/backend/gl_usb_bridge.py --record clip.mp4
//
// Timing: --fps states an override, --nominal selects the documented nominal live-view rate
// (labelled), --auto derives the rate from the stream's own SPS/VUI timing. For --usb the
// default is --auto (no manual rate needed for the supported live path). Recording needs --record.
import AVFoundation
import AppKit
import CoreMedia
import Foundation
import GogglesLinkPlayback
import GogglesLinkPlayer
import GogglesLinkRecorder
import GogglesLinkReceive

struct Arguments {
    var input: String?
    var fps: String?
    var nominal = false
    var auto = false
    var record: String?
    var rawCapture: String?
    var mov = false
    var noPlayback = false
    var noPace = false
    var window = false
    var softwareFallback = false
    var duration: Double?
    var usb = false
    var bus: Int?
    var portPath: [Int]?
    var python: String?
    var bridge: String?
    var libusb: String?
    var upstream: String?
    var help = false
    var problem: String?

    init(_ argv: [String]) {
        var i = 0
        func next() -> String? {
            guard i + 1 < argv.count, !argv[i + 1].hasPrefix("--") else { return nil }
            i += 1; return argv[i]
        }
        while i < argv.count {
            let arg = argv[i]
            switch arg {
            case "--fps": if let v = next() { fps = v } else { problem = problem ?? "--fps needs a rate" }
            case "--nominal": nominal = true
            case "--auto": auto = true
            case "--record": if let v = next() { record = v } else { problem = problem ?? "--record needs a path" }
            case "--raw-capture": if let v = next() { rawCapture = v } else { problem = problem ?? "--raw-capture needs a path" }
            case "--mov": mov = true
            case "--no-playback": noPlayback = true
            case "--no-pace": noPace = true
            case "--window": window = true
            case "--software-fallback": softwareFallback = true
            case "--duration": if let v = next(), let d = Double(v) { duration = d } else { problem = problem ?? "--duration needs seconds" }
            case "--usb": usb = true
            case "--bus": if let v = next(), let b = Int(v) { bus = b } else { problem = problem ?? "--bus needs a number" }
            case "--port-path":
                if let v = next() { portPath = v.split(separator: ",").compactMap { Int($0) } }
                else { problem = problem ?? "--port-path needs a comma list" }
            case "--python": if let v = next() { python = v } else { problem = problem ?? "--python needs a path" }
            case "--bridge": if let v = next() { bridge = v } else { problem = problem ?? "--bridge needs a path" }
            case "--libusb": if let v = next() { libusb = v } else { problem = problem ?? "--libusb needs a path" }
            case "--upstream": if let v = next() { upstream = v } else { problem = problem ?? "--upstream needs a path" }
            case "--help", "-h": help = true
            default:
                if arg == "-" || !arg.hasPrefix("-") {
                    if input == nil { input = arg } else { problem = problem ?? "unexpected argument \(arg)" }
                } else { problem = problem ?? "unknown argument \(arg)" }
            }
            i += 1
        }
    }
}

let usage = """
    usage: gl-receive (--nominal | --fps RATE | --auto) [options] <stream.h264 | ->
           gl-receive [--auto | --nominal | --fps RATE] --usb --bus N --port-path P --python PATH --bridge PATH

    Timing: --fps RATE is a manual override (30, 29.97, 30000/1001); --nominal selects the
    documented nominal live-view rate (30), labelled; --auto derives the rate from the stream's
    own SPS/VUI timing (fixed_frame_rate_flag=1 exact, =0 source-declared nominal). For --usb the
    default is --auto (the supported live path needs no manual rate). A file/pipe source requires
    an explicit choice. There is no silent fixed-rate default; absent/contradictory VUI evidence
    fails honestly and asks for --fps.

    --record PATH        record to PATH (MP4 by default, --mov for MOV); without it, playback only.
    --raw-capture PATH   tee the exact received Annex-B bytes to PATH (create-only .h264), for
                         independent ffprobe / VUI timing inspection. Evidence capture only.
    --mov                record a MOV container instead of MP4.
    --no-playback        record only (no decode/display).
    --no-pace            do not pace playback in real time (offline throughput measurement).
    --window             attach the pictures to a window (needs a window server).
    --software-fallback  allow a software decoder when hardware is refused.
    --duration S         stop after S seconds (wall clock). For --usb the bridge owns the duration
                         and announces a deliberate duration completion (a clean stop, not EOF).
    --usb                read from the USB/RNDIS bridge instead of a file/pipe.
    --bus N --port-path P  the explicitly selected device (required with --usb).
    --python PATH        the Python interpreter for the bridge (required with --usb).
    --bridge PATH        gl_usb_bridge.py (required with --usb).
    --libusb PATH        libusb-1.0.dylib for the bridge.
    --upstream PATH      repository root the bridge imports the transport from (GL_UPSTREAM).

    Events are JSON lines on stdout. Exit 0 on a clean end, a deliberate duration expiry or Ctrl-C;
    exit 1 on a material failure (a parameter-set change, an unresolved sync window, an unreadable
    input, an unexpected EOF, a recording that could not be published, a bridge child that could
    not be confirmed reaped); exit 2 on a usage error. With --usb the command exits only after
    the bridge child has been reaped, or after the bounded escalation reported that it was not.
    """

func report(_ text: String) {
    FileHandle.standardError.write(Data((text + "\n").utf8))
}

@MainActor
func attachWindow(_ layer: AVSampleBufferDisplayLayer) {
    let app = NSApplication.shared
    app.setActivationPolicy(.regular)
    let rect = NSRect(x: 0, y: 0, width: 960, height: 540)
    let window = NSWindow(contentRect: rect, styleMask: [.titled, .closable, .resizable],
                          backing: .buffered, defer: false)
    window.title = "Goggles Link — gl-receive"
    let view = NSView(frame: rect)
    view.wantsLayer = true
    layer.frame = rect
    view.layer?.addSublayer(layer)
    window.contentView = view
    window.orderFrontRegardless()
}

@MainActor
func run() -> Int32 {
    let arguments = Arguments(Array(ProcessInfo.processInfo.arguments.dropFirst()))
    if arguments.help { print(usage); return 0 }
    if let problem = arguments.problem { report("gl-receive: \(problem)"); return 2 }

    let timing: ReceiveTimingPolicy
    if let fps = arguments.fps {
        switch VideoRate.parse(fps) {
        case .success(let rate): timing = .override(rate)
        case .failure(let reject): report("gl-receive: --fps refused: \(reject.reason)"); return 2
        }
    } else if arguments.nominal {
        timing = .nominal
    } else if arguments.auto {
        timing = .automatic
    } else if arguments.usb {
        // The supported integrated live path operates without a manually selected rate: the
        // rate is derived from the stream's own SPS/VUI timing evidence (never a silent 30).
        timing = .automatic
    } else {
        report("gl-receive: a rate is required for a file/pipe source: --fps RATE, --nominal or --auto")
        return 2
    }

    let source: ReceivePipeline.Source
    if arguments.usb {
        guard let bus = arguments.bus, let portPath = arguments.portPath,
              let python = arguments.python, let bridge = arguments.bridge else {
            report("gl-receive: --usb needs --bus, --port-path, --python and --bridge")
            return 2
        }
        source = .usbBridge(UsbBridgeConfiguration(
            pythonPath: python, bridgeScriptPath: bridge, bus: bus, portPath: portPath,
            libusbPath: arguments.libusb, upstreamRoot: arguments.upstream, duration: arguments.duration))
    } else {
        guard let input = arguments.input else { report(usage); return 2 }
        source = input == "-" ? .standardInput : .file(URL(fileURLWithPath: input))
    }

    let display: any DisplaySink
    let scheduler: StreamPlayer.Scheduler
    if arguments.window {
        let sink = AVSampleBufferDisplaySink()
        attachWindow(sink.layer)
        display = sink
        scheduler = StreamPlayer.mainQueueScheduler
    } else {
        display = HeadlessDisplaySink()
        scheduler = StreamPlayer.inlineScheduler   // headless: no display thread needed
    }

    var config = ReceivePipeline.Configuration(
        timing: timing, playbackEnabled: !arguments.noPlayback,
        recordingURL: arguments.record.map { URL(fileURLWithPath: $0) },
        recordingFileType: arguments.mov ? .mov : .mp4,
        allowSoftwareFallback: arguments.softwareFallback,
        pacePlayback: !arguments.noPace,
        rawCaptureURL: arguments.rawCapture.map { URL(fileURLWithPath: $0) })
    if arguments.noPlayback { config.pacePlayback = false }

    let out = FileHandle.standardOutput
    // Signalled once the terminal `exit` event has been written. The command waits for it, bounded
    // (`terminalEventWait`) so a reader that stopped reading stdout cannot hold the process; if
    // the bound expires that is said on stderr. The process exit status is the authoritative
    // result either way.
    let exitWritten = DispatchSemaphore(value: 0)
    let pipeline = ReceivePipeline(configuration: config, source: source, display: display,
                                   scheduler: scheduler,
                                   onEvent: { event in
                                       out.write(Data((event.jsonLine + "\n").utf8))
                                       if case .exit = event { exitWritten.signal() }
                                   })

    // Cancellation armed before anything slow: SIGINT cancels the run (exit 0).
    signal(SIGINT, SIG_IGN)
    let interrupt = DispatchSource.makeSignalSource(signal: SIGINT, queue: .main)
    interrupt.setEventHandler { pipeline.cancel() }   // Ctrl-C is the destructive cancel (discards), like gl-record
    interrupt.resume()

    do { try pipeline.start() } catch {
        report("gl-receive: \(error)")
        return 1
    }

    // A wall-clock duration timer for file/pipe sources. For --usb the bridge owns the duration
    // and announces a deliberate completion (the `ended` event), so no duplicate timer is armed
    // here — the pipeline classifies that completion as a clean stop, not an EOF failure.
    var timer: DispatchSourceTimer?
    if let duration = arguments.duration, !arguments.usb {
        let t = DispatchSource.makeTimerSource(queue: .main)
        t.schedule(deadline: .now() + duration)
        t.setEventHandler { pipeline.stop() }   // a timed run ends cleanly and publishes
        t.resume()
        timer = t
    }

    // Run the main loop until the pipeline exits (it sets snapshot.exitCode).
    let done = DispatchSemaphore(value: 0)
    let exitBox = ExitCodeBox()
    let watcher = Thread {
        while true {
            let snap = pipeline.snapshot
            if let code = snap.exitCode {
                exitBox.set(code)
                done.signal()
                return
            }
            Thread.sleep(forTimeInterval: 0.02)
        }
    }
    watcher.start()
    while done.wait(timeout: .now() + 0.05) == .timedOut {
        RunLoop.main.run(mode: .default, before: Date(timeIntervalSinceNow: 0.02))
    }
    // The exit code is set just before the last snapshot and the `exit` event are written.
    let terminalEventWait: TimeInterval = 2
    if exitWritten.wait(timeout: .now() + terminalEventWait) == .timedOut {
        report("gl-receive: the final snapshot and exit events were not written to stdout within "
            + "\(Int(terminalEventWait)) s; the exit status (\(exitBox.value)) is the result")
    }
    timer?.cancel()
    interrupt.cancel()
    return exitBox.value
}

/// A locked exit-code holder shared between the watcher thread and the main loop.
final class ExitCodeBox: @unchecked Sendable {
    private let lock = NSLock()
    private var code: Int32 = 0
    func set(_ value: Int32) { lock.lock(); code = value; lock.unlock() }
    var value: Int32 { lock.lock(); defer { lock.unlock() }; return code }
}

exit(MainActor.assumeIsolated { run() })