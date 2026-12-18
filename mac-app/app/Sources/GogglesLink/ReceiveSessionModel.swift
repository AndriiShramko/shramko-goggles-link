// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// MAC-PIPELINE: the app's receive session. It runs the integrated GogglesLinkReceive
// pipeline IN-PROCESS (the reviewed receive library, VideoToolbox player and AVFoundation
// recorder), hosting the player's display layer in the receive view. The only subprocess is
// the Python USB/RNDIS bridge, which the pipeline supervises. This mirrors how the app keeps
// Swift logic in-process and delegates the Python/USB part to a supervised child (the send
// path's BackendProcess). The send path is untouched.
import Foundation
import GogglesLinkCore
import GogglesLinkPlayback
import GogglesLinkPlayer
import GogglesLinkReceive
import Observation
import os

/// One discovered DJI device candidate (bus + port path), from the bridge's read-only
/// `--list` discovery. The user picks one; the app never opens "the first DJI device".
struct ReceiveDeviceCandidate: Equatable, Identifiable, Sendable {
    let bus: Int
    let portPath: [Int]
    var id: String { "bus\(bus)-port\(portPath.map(String.init).joined(separator: "."))" }
    var place: String { "bus \(bus), port \(portPath.map(String.init).joined(separator: "."))" }
}

@MainActor
@Observable
final class ReceiveSessionModel {
    static let shared = ReceiveSessionModel()
    private static let logger = Logger(subsystem: "app.goggleslink.mac", category: "receive")

    private(set) var snapshot = ReceiveSnapshot()
    private(set) var isRunning = false
    private(set) var isStarting = false
    private(set) var lastError: String?
    private(set) var candidates: [ReceiveDeviceCandidate] = []
    private(set) var isDiscovering = false

    /// The timing choice. Automatic (the default) derives the rate from the stream's own
    /// SPS/VUI timing, so normal supported live sources need no manual rate selection; the
    /// resolved rate and its source are shown once known. Nominal is the documented live-view
    /// rate (30), labelled; override is an explicit rational rate. There is no silent fixed
    /// default: automatic reads the stream, and absent/contradictory evidence fails honestly.
    enum RateMode: String, CaseIterable, Identifiable {
        case automatic, nominal, override
        var id: String { rawValue }
    }
    var rateMode: RateMode = .automatic
    var rateText = "30"
    /// Back-compat bridge: nominal on/off maps to the nominal/override modes.
    var useNominal: Bool {
        get { rateMode == .nominal }
        set { rateMode = newValue ? .nominal : .override }
    }
    var recordEnabled = false
    var recordPath = ReceiveSessionModel.defaultRecordPath()
    var selectedDeviceID: String?

    /// The display layer the receive view hosts. Created on the main actor; the pipeline's
    /// display scheduler is the main queue, so every layer touch stays on the main actor.
    let displaySink = AVSampleBufferDisplaySink()

    /// A development/offline file source (set by tests or a debug affordance). When nil, the
    /// production source is the USB bridge for the selected device.
    var devFileURL: URL?

    private var pipeline: ReceivePipeline?
    private let pythonPath: String
    private let bridgeScriptPath: String
    private let libusbPath: String?
    private let upstreamRoot: String?

    init(pythonPath: String? = nil, bridgeScriptPath: String? = nil,
         libusbPath: String? = nil, upstreamRoot: String? = nil) {
        let root = upstreamRoot ?? ReceiveSessionModel.locateUpstream()
        self.upstreamRoot = root
        self.pythonPath = pythonPath ?? ReceiveSessionModel.locatePython()
        // The bridge script lives under the app's backend directory (GL_DEV_ROOT =
        // mac-app in a development run), NOT under the upstream root (the repository
        // root, which holds tools/goggles-recv). These are different bases.
        let devRoot = ProcessInfo.processInfo.environment["GL_DEV_ROOT"]
        self.bridgeScriptPath = bridgeScriptPath
            ?? ReceiveSessionModel.locateBridge(devRoot: devRoot)
        self.libusbPath = libusbPath ?? ReceiveSessionModel.locateLibusb()
    }

    var canStart: Bool {
        !isRunning && !isStarting && (devFileURL != nil || selectedDevice != nil)
    }

    var selectedDevice: ReceiveDeviceCandidate? {
        candidates.first { $0.id == selectedDeviceID }
    }

    var recordingOutcome: RecordingOutcome { snapshot.recordingOutcome }

    // MARK: actions

    func start() {
        guard canStart else { return }
        lastError = nil
        isStarting = true
        let timing: ReceiveTimingPolicy
        switch rateMode {
        case .automatic:
            timing = .automatic
        case .nominal:
            timing = .nominal
        case .override:
            switch VideoRate.parse(rateText) {
            case .success(let rate): timing = .override(rate)
            case .failure(let reject):
                lastError = "Rate refused: \(reject.reason)"
                isStarting = false
                return
            }
        }
        let source: ReceivePipeline.Source
        if let devFileURL {
            source = .file(devFileURL)
        } else if let device = selectedDevice {
            source = .usbBridge(UsbBridgeConfiguration(
                pythonPath: pythonPath, bridgeScriptPath: bridgeScriptPath,
                bus: device.bus, portPath: device.portPath,
                libusbPath: libusbPath, upstreamRoot: upstreamRoot))
        } else {
            lastError = "No goggles selected."
            isStarting = false
            return
        }
        let recordURL = recordEnabled ? URL(fileURLWithPath: (recordPath as NSString).expandingTildeInPath) : nil
        let config = ReceivePipeline.Configuration(
            timing: timing, playbackEnabled: true, recordingURL: recordURL,
            recordingFileType: recordURL?.pathExtension.lowercased() == "mov" ? .mov : .mp4,
            allowSoftwareFallback: true, pacePlayback: true)
        let pipeline = ReceivePipeline(
            configuration: config, source: source, display: displaySink,
            scheduler: StreamPlayer.mainQueueScheduler,
            onEvent: { [weak self] event in
                Task { @MainActor in self?.handle(event) }
            })
        self.pipeline = pipeline
        do {
            try pipeline.start()
            isRunning = true
            isStarting = false
        } catch {
            lastError = String(describing: error)
            isStarting = false
            self.pipeline = nil
        }
    }

    /// The normal Stop: end cleanly and publish the recording (the pipeline's graceful stop).
    func stop() {
        pipeline?.stop()
    }

    /// The destructive Cancel: discard the recording, publish nothing.
    func cancel() {
        pipeline?.cancel()
    }

    func stopRecording() {
        pipeline?.finishRecording()
    }

    /// Read-only discovery of DJI device candidates via the bridge's --list mode.
    func discoverDevices() {
        guard !isDiscovering else { return }
        isDiscovering = true
        let python = pythonPath
        let script = bridgeScriptPath
        let libusb = libusbPath
        let root = upstreamRoot
        Task.detached {
            let result = ReceiveSessionModel.runDiscovery(python: python, script: script,
                                                         libusb: libusb, upstream: root)
            await MainActor.run {
                self.candidates = result.candidates
                if self.selectedDeviceID == nil { self.selectedDeviceID = result.candidates.first?.id }
                if let diagnostic = result.diagnostic, result.candidates.isEmpty {
                    self.lastError = "Discovery: \(diagnostic)"
                }
                self.isDiscovering = false
            }
        }
    }

    // MARK: events

    private func handle(_ event: ReceiveEvent) {
        switch event {
        case .snapshot(let snap):
            snapshot = snap
            if snap.exitCode != nil {
                isRunning = false
                isStarting = false
                pipeline = nil
                if let reason = snap.failureReason, !snap.cancelled { lastError = reason }
            }
        case .state(let state, _):
            if state == .failed { isRunning = false; isStarting = false }
        case .error(_, let text):
            lastError = text
        case .log, .exit:
            break
        }
    }

    // MARK: tool location

    private static func defaultRecordPath() -> String {
        let movies = FileManager.default.urls(for: .moviesDirectory, in: .userDomainMask).first
        let stamp = ISO8601DateFormatter().string(from: Date()).replacingOccurrences(of: ":", with: "-")
        return (movies?.path ?? NSHomeDirectory()) + "/goggles-liveview-\(stamp).mp4"
    }

    private static func locatePython() -> String {
        for path in ["/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/usr/bin/python3"]
        where FileManager.default.isExecutableFile(atPath: path) { return path }
        return "/usr/bin/python3"
    }

    private static func locateBridge(devRoot: String?) -> String {
        if let devRoot {
            let candidate = devRoot + "/backend/gl_usb_bridge.py"
            if FileManager.default.fileExists(atPath: candidate) { return candidate }
        }
        if let resources = Bundle.main.resourcePath {
            let candidate = resources + "/backend/gl_usb_bridge.py"
            if FileManager.default.fileExists(atPath: candidate) { return candidate }
        }
        return "gl_usb_bridge.py"
    }

    private static func locateLibusb() -> String? {
        // The packaged app bundles libusb in Resources/lib; a development run uses Homebrew.
        if let resources = Bundle.main.resourcePath {
            let bundled = resources + "/lib/libusb-1.0.dylib"
            if FileManager.default.fileExists(atPath: bundled) { return bundled }
        }
        for path in ["/opt/homebrew/lib/libusb-1.0.dylib", "/usr/local/lib/libusb-1.0.dylib"]
        where FileManager.default.fileExists(atPath: path) { return path }
        return nil
    }

    /// The upstream root the bridge imports the transport from (the directory containing
    /// tools/goggles-recv): the packaged app's Resources/upstream, or a development run's
    /// mac-app/upstream symlink (→ repository root) or the repository root itself.
    private static func locateUpstream() -> String? {
        if let resources = Bundle.main.resourcePath {
            let bundled = resources + "/upstream"
            if FileManager.default.fileExists(atPath: bundled + "/tools/goggles-recv/libusb_native.py") {
                return bundled
            }
        }
        if let devRoot = ProcessInfo.processInfo.environment["GL_DEV_ROOT"] {
            for candidate in [devRoot + "/upstream", (devRoot as NSString).appendingPathComponent("..")] {
                let resolved = (candidate as NSString).standardizingPath
                if FileManager.default.fileExists(atPath: resolved + "/tools/goggles-recv/libusb_native.py") {
                    return resolved
                }
            }
        }
        return nil
    }

    private nonisolated static func runDiscovery(python: String, script: String, libusb: String?,
                                     upstream: String?) -> (candidates: [ReceiveDeviceCandidate], diagnostic: String?) {
        guard FileManager.default.isExecutableFile(atPath: python) else {
            return ([], "Python not found at \(python)")
        }
        guard FileManager.default.fileExists(atPath: script) else {
            return ([], "bridge script not found at \(script) (set GL_DEV_ROOT to the mac-app directory)")
        }
        let process = Process()
        process.executableURL = URL(fileURLWithPath: python)
        var args = ["-B", "-s", "-u", script, "--list"]
        if let libusb { args += ["--libusb", libusb] }
        process.arguments = args
        var env = ProcessInfo.processInfo.environment
        if let upstream { env["GL_UPSTREAM"] = upstream }
        process.environment = env
        let out = Pipe()
        let err = Pipe()
        process.standardOutput = out
        process.standardError = err
        do { try process.run() } catch {
            return ([], "could not start the bridge: \(error.localizedDescription)")
        }
        let data = out.fileHandleForReading.readDataToEndOfFile()
        let errData = err.fileHandleForReading.readDataToEndOfFile()
        process.waitUntilExit()
        guard process.terminationStatus == 0 else {
            let text = String(decoding: errData, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
            return ([], "bridge --list exited \(process.terminationStatus): \(text)")
        }
        guard let array = try? JSONSerialization.jsonObject(with: data) as? [[String: Any]] else {
            return ([], "bridge --list returned no parseable candidates")
        }
        let candidates = array.compactMap { entry -> ReceiveDeviceCandidate? in
            guard let bus = entry["bus"] as? Int, let path = entry["port_path"] as? [Int]
            else { return nil }
            return ReceiveDeviceCandidate(bus: bus, portPath: path)
        }
        return (candidates, candidates.isEmpty ? "no DJI device found on USB" : nil)
    }
}