import AppKit
import CoreGraphics
import Foundation
import GogglesLinkCore

/// gl-capture: grabs a screen or a window with ScreenCaptureKit, encodes it with Apple's hardware
/// encoder and writes raw Annex-B H.264 to stdout. The backend starts it in place of ffmpeg
/// (gl_capture.py); errors go to stderr as one line, which the sender shows in its log.
@main
enum Entry {
    static func main() async {
        // Only the main Goggles Link process should appear in the Dock.
        NSApplication.shared.setActivationPolicy(.prohibited)
        signal(SIGPIPE, SIG_IGN)    // a reader that went away shows up as a failed write, not a kill
        // A command-line tool has no connection to the window server until it asks for one.
        // Capturing a single window needs it and aborts without (CGS_REQUIRE_INIT).
        _ = CGMainDisplayID()
        do {
            let options = try CaptureOptions(arguments: Array(CommandLine.arguments.dropFirst()))
            let encoder = try Encoder(options: options, sink: Sink(options: options))
            let source = ScreenSource(encoder: encoder, options: options)
            try await source.start(options)
            while true {
                try await Task.sleep(for: .seconds(3600))   // the sink ends the process
            }
        } catch let CaptureOptions.ParseError.usage(text) {
            Report.fail("gl-capture: \(text)", code: 2)
        } catch {
            Report.fail("gl-capture: \(error)", code: 1)
        }
    }
}

enum CaptureFailure: Error, CustomStringConvertible {
    case encoder(String)
    case noAccess(String)
    case targetMissing(String)
    case windowClosed

    var description: String {
        switch self {
        case .encoder(let text): return "the encoder did not start: \(text)"
        case .noAccess(let text): return "no access to the screen (Screen Recording permission?): \(text)"
        case .targetMissing(let text): return text
        case .windowClosed: return CaptureOptions.windowClosed
        }
    }
}

enum Report {
    static func fail(_ text: String, code: Int32) -> Never {
        FileHandle.standardError.write(Data((text + "\n").utf8))
        exit(code)
    }
}
