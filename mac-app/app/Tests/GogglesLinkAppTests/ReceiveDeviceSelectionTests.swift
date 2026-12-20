// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// The app's device selection follows the repository's no-guess rule (AGENTS.md /
// CONTRIBUTING.md: never open "the first DJI device"). With several candidates and no valid
// remembered choice nothing is selected and Start is disabled until the user picks one. Driven
// through the model's real discovery path with a fake `--list` child (no USB, no libusb).
import Foundation
import Testing
@testable import GogglesLink
import GogglesLinkReceive

@MainActor
@Suite("Receive device selection (no-guess)")
struct ReceiveDeviceSelectionTests {
    private func scratch() throws -> URL {
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("app-selection-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        return url
    }

    /// A fake `gl_usb_bridge.py --list`: prints the given candidates and exits.
    private func listBridge(in dir: URL, _ json: String) throws -> URL {
        let script = dir.appendingPathComponent("gl_usb_bridge.py")
        try "import sys\nsys.stdout.write('\(json)\\n')\n".write(to: script, atomically: true, encoding: .utf8)
        return script
    }

    private func discover(_ model: ReceiveSessionModel) async {
        model.discoverDevices()
        let deadline = Date(timeIntervalSinceNow: 15)
        while model.isDiscovering, Date() < deadline {
            try? await Task.sleep(nanoseconds: 10_000_000)
        }
    }

    private static let two = #"[{"bus": 1, "port_path": [1]}, {"bus": 2, "port_path": [1, 4]}]"#
    private static let one = #"[{"bus": 2, "port_path": [1, 4]}]"#

    @Test("Two discovered devices and no choice: nothing is selected and Start is disabled")
    func twoCandidatesNeedADeliberateChoice() async throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        let model = ReceiveSessionModel(pythonPath: "/usr/bin/python3",
                                        bridgeScriptPath: try listBridge(in: dir, Self.two).path)
        await discover(model)
        #expect(model.candidates.count == 2)
        #expect(model.selectedDeviceID == nil, "never the first device")
        #expect(model.selectedDevice == nil)
        #expect(model.needsDeviceChoice)
        #expect(!model.canStart, "Start stays disabled until the user chooses")
        model.start()   // a guarded no-op: nothing is started without a choice
        #expect(!model.isRunning && !model.isStarting)

        // The user's deliberate choice enables Start for exactly that device.
        model.selectedDeviceID = model.candidates[1].id
        #expect(model.selectedDevice == ReceiveDeviceCandidate(bus: 2, portPath: [1, 4]))
        #expect(!model.needsDeviceChoice)
        #expect(model.canStart)
    }

    @Test("A single discovered device is the unambiguous choice")
    func oneCandidateIsSelected() async throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        let model = ReceiveSessionModel(pythonPath: "/usr/bin/python3",
                                        bridgeScriptPath: try listBridge(in: dir, Self.one).path)
        await discover(model)
        #expect(model.selectedDeviceID == "bus2-port1.4")
        #expect(!model.needsDeviceChoice)
        #expect(model.canStart)
    }

    @Test("A remembered choice is kept only while that exact device is still present")
    func rememberedSelection() async throws {
        let dir = try scratch(); defer { try? FileManager.default.removeItem(at: dir) }
        let model = ReceiveSessionModel(pythonPath: "/usr/bin/python3",
                                        bridgeScriptPath: try listBridge(in: dir, Self.two).path)
        model.selectedDeviceID = "bus2-port1.4"
        await discover(model)
        #expect(model.selectedDeviceID == "bus2-port1.4", "a valid remembered choice is kept")
        #expect(model.canStart)

        model.selectedDeviceID = "bus9-port9"   // remembered, but no longer connected
        await discover(model)
        #expect(model.selectedDeviceID == nil, "a stale choice is never redirected to another device")
        #expect(!model.canStart)
    }

    @Test("The selection rule, case by case")
    func resolutionTable() {
        let a = ReceiveDeviceCandidate(bus: 1, portPath: [1])
        let b = ReceiveDeviceCandidate(bus: 2, portPath: [1, 4])
        #expect(ReceiveSessionModel.resolveSelection(previous: nil, candidates: []) == nil)
        #expect(ReceiveSessionModel.resolveSelection(previous: nil, candidates: [a]) == a.id)
        #expect(ReceiveSessionModel.resolveSelection(previous: nil, candidates: [a, b]) == nil)
        #expect(ReceiveSessionModel.resolveSelection(previous: b.id, candidates: [a, b]) == b.id)
        #expect(ReceiveSessionModel.resolveSelection(previous: "gone", candidates: [a, b]) == nil)
        #expect(ReceiveSessionModel.resolveSelection(previous: "gone", candidates: [b]) == b.id)
        #expect(ReceiveSessionModel.resolveSelection(previous: a.id, candidates: []) == nil)
    }
}
