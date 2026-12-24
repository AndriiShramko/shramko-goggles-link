import Foundation

/// The external pieces a run needs, and where they were found.
public struct Toolchain: Equatable, Sendable {
    public enum Tool: String, Sendable, CaseIterable {
        case python, backend, upstream, pyusb, adb, ffmpeg, libusb
    }

    public let paths: [Tool: String]

    public init(paths: [Tool: String]) {
        self.paths = paths
    }

    public var missing: [Tool] {
        Tool.allCases.filter { paths[$0] == nil }
    }

    public var isComplete: Bool {
        missing.isEmpty
    }

    /// The process to start for `backendArguments`, or nil while something is missing.
    public func command(backendArguments: [String], baseEnvironment: [String: String]) -> BackendCommand? {
        guard isComplete, let python = paths[.python], let backend = paths[.backend],
              let upstream = paths[.upstream], let pyusb = paths[.pyusb], let adb = paths[.adb],
              let ffmpeg = paths[.ffmpeg], let libusb = paths[.libusb]
        else { return nil }
        // Only what the backend needs is passed on: no PYTHON* variables that could redirect imports.
        let toolDirectories = [adb, ffmpeg].map { ($0 as NSString).deletingLastPathComponent }
        var environment: [String: String] = [
            "PATH": (toolDirectories + ["/usr/bin", "/bin", "/usr/sbin", "/sbin"]).joined(separator: ":"),
            "HOME": baseEnvironment["HOME"] ?? NSHomeDirectory(),
            "TMPDIR": baseEnvironment["TMPDIR"] ?? NSTemporaryDirectory(),
            "LANG": "en_US.UTF-8",
            "PYTHONIOENCODING": "utf-8",
            "GL_UPSTREAM": upstream,
            "GL_PYDEPS": pyusb,
            "GL_LIBUSB": libusb,
            "SHRAMKO_ADB": adb,
            "SHRAMKO_FFMPEG": ffmpeg,
        ]
        // The user's own USB-port choice must reach the helpers -- the refusal of two matching
        // devices advises SHRAMKO_USB_PORT (gui/recv/usbnet.py USB_PORT_ENV, find_goggles), and the app dropped
        // it here, so the advice could not be followed. An empty value stays out (usbnet reads it as "unset").
        if let usbPort = baseEnvironment["SHRAMKO_USB_PORT"], !usbPort.isEmpty {
            environment["SHRAMKO_USB_PORT"] = usbPort
        }
        // -B: no .pyc files (they would change a signed app bundle); -s: no user site-packages;
        // -u: unbuffered, so events arrive as they happen.
        return BackendCommand(executable: python, arguments: ["-B", "-s", "-u", backend] + backendArguments,
                              environment: environment)
    }
}

public struct BackendCommand: Equatable, Sendable {
    public let executable: String
    public let arguments: [String]
    public let environment: [String: String]

    public init(executable: String, arguments: [String], environment: [String: String]) {
        self.executable = executable
        self.arguments = arguments
        self.environment = environment
    }
}

/// Finds the tools: inside the app bundle first, then in Homebrew's places.
public struct ToolLocator: Sendable {
    public static let homebrewPrefixes = ["/opt/homebrew", "/usr/local"]   // Apple Silicon, Intel

    private let resources: String?
    private let exists: @Sendable (String) -> Bool

    /// - Parameters:
    ///   - resources: the app bundle's Resources folder (or the project folder in a development run).
    ///   - exists: file check, replaced in tests.
    public init(resources: String?,
                exists: @escaping @Sendable (String) -> Bool = { FileManager.default.fileExists(atPath: $0) }) {
        self.resources = resources
        self.exists = exists
    }

    public func locate() -> Toolchain {
        let found: [(Toolchain.Tool, String?)] = [
            (.python, first(bundled: ["python/bin/python3"], homebrew: ["bin/python3"])),
            (.backend, first(bundled: ["backend/gl_backend.py"], homebrew: [])),
            (.upstream, first(bundled: ["upstream"], homebrew: [], marker: "orchestrator/deploy_goggles3.py")),
            (.pyusb, first(bundled: ["pydeps"], homebrew: [], marker: "usb/core.py")),
            (.adb, first(bundled: ["bin/adb"], homebrew: ["bin/adb"])),
            (.ffmpeg, first(bundled: ["bin/ffmpeg"], homebrew: ["bin/ffmpeg"])),
            (.libusb, first(bundled: ["lib/libusb-1.0.dylib"], homebrew: ["lib/libusb-1.0.dylib"])),
        ]
        let paths = found.reduce(into: [Toolchain.Tool: String]()) { result, entry in
            if let path = entry.1 { result[entry.0] = path }
        }
        return Toolchain(paths: paths)
    }

    private func first(bundled: [String], homebrew: [String], marker: String? = nil) -> String? {
        let inBundle = resources.map { root in bundled.map { "\(root)/\($0)" } } ?? []
        let inHomebrew = Self.homebrewPrefixes.flatMap { prefix in homebrew.map { "\(prefix)/\($0)" } }
        return (inBundle + inHomebrew).first { candidate in
            exists(marker.map { "\(candidate)/\($0)" } ?? candidate)
        }
    }
}
