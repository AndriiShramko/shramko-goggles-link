// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Discovery runs through the receive package, bounded, with the same read-only `--list` contract and
// without the app creating a process itself. The G4 architectural contract is checked by
// `tests/test_mac_app_contract.py` (pytest, not available on this host); these tests pin the
// behaviour the boundary move must preserve: candidates, diagnostics, and a hung enumeration
// that is killed rather than awaited.
import Foundation
import XCTest
@testable import GogglesLinkReceive

final class BridgeDiscoveryTests: XCTestCase {
    private func scratch(_ tag: String) throws -> URL {
        try ReceiveTestSupport.scratch(tag)
    }

    private func script(_ body: String, in dir: URL) throws -> URL {
        let url = dir.appendingPathComponent("list_bridge.py")
        try body.write(to: url, atomically: true, encoding: .utf8)
        return url
    }

    private func configuration(_ script: URL, in dir: URL) -> BridgeDiscoveryConfiguration {
        BridgeDiscoveryConfiguration(pythonPath: "/usr/bin/python3",
                                     bridgeScriptPath: script.path,
                                     libusbPath: nil, upstreamRoot: dir.path)
    }

    private static func pgrep(_ pattern: String) -> String {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/pgrep")
        process.arguments = ["-f", pattern]
        let out = Pipe()
        process.standardOutput = out
        do { try process.run() } catch { return "" }
        let data = out.fileHandleForReading.readDataToEndOfFile()
        process.waitUntilExit()
        return String(decoding: data, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
    }

    /// The argument vector is the documented discovery one: no device selector, no watch, no
    /// duration — discovery must not open a device.
    func testTheArgumentVectorIsTheReadOnlyDiscoveryOne() {
        let configuration = BridgeDiscoveryConfiguration(
            pythonPath: "/usr/bin/python3", bridgeScriptPath: "/tmp/bridge.py",
            libusbPath: "/opt/homebrew/lib/libusb-1.0.dylib", upstreamRoot: "/repo")
        XCTAssertEqual(configuration.arguments,
                       ["-B", "-s", "-u", "/tmp/bridge.py", "--list",
                        "--libusb", "/opt/homebrew/lib/libusb-1.0.dylib"],
                       "discovery is --list only: it enumerates and exits")
        for forbidden in ["--bus", "--port-path", "--watch-parent", "--duration", "--record"] {
            XCTAssertFalse(configuration.arguments.contains(forbidden), forbidden)
        }
    }

    func testCandidatesAreParsedFromTheBridgeList() throws {
        let dir = try scratch("discovery-ok")
        defer { try? FileManager.default.removeItem(at: dir) }
        let script = try script("""
        import argparse, json, sys
        p = argparse.ArgumentParser(); p.add_argument('--list', action='store_true')
        p.add_argument('--libusb'); p.add_argument('--bus', type=int); p.add_argument('--port-path')
        p.add_argument('--watch-parent', action='store_true'); p.add_argument('--duration', type=float)
        p.add_argument('--raw-bulk'); p.parse_args()
        json.dump([{'bus': 1, 'port_path': [1, 2]}, {'bus': 3, 'port_path': [4]}], sys.stdout)
        """, in: dir)
        let result = BridgeDiscovery.discover(configuration: configuration(script, in: dir))
        XCTAssertNil(result.diagnostic)
        XCTAssertEqual(result.candidates,
                       [BridgeDeviceCandidate(bus: 1, portPath: [1, 2]),
                        BridgeDeviceCandidate(bus: 3, portPath: [4])])
        XCTAssertEqual(result.candidates[0].id, "bus1-port1.2")
        XCTAssertEqual(result.candidates[1].place, "bus 3, port 4")
    }

    func testAnEmptyListIsAReadableDiagnosticNotAFailure() throws {
        let dir = try scratch("discovery-empty")
        defer { try? FileManager.default.removeItem(at: dir) }
        let script = try script("""
        import argparse, json, sys
        p = argparse.ArgumentParser(); p.add_argument('--list', action='store_true')
        p.add_argument('--libusb'); p.add_argument('--bus', type=int); p.add_argument('--port-path')
        p.add_argument('--watch-parent', action='store_true'); p.add_argument('--duration', type=float)
        p.add_argument('--raw-bulk'); p.parse_args()
        json.dump([], sys.stdout)
        """, in: dir)
        let result = BridgeDiscovery.discover(configuration: configuration(script, in: dir))
        XCTAssertEqual(result.candidates, [])
        XCTAssertEqual(result.diagnostic, "no DJI device found on USB")
    }

    func testANonZeroExitIsReportedWithItsStderr() throws {
        let dir = try scratch("discovery-fail")
        defer { try? FileManager.default.removeItem(at: dir) }
        let script = try script("""
        import argparse, sys
        p = argparse.ArgumentParser(); p.add_argument('--list', action='store_true')
        p.add_argument('--libusb'); p.add_argument('--bus', type=int); p.add_argument('--port-path')
        p.add_argument('--watch-parent', action='store_true'); p.add_argument('--duration', type=float)
        p.add_argument('--raw-bulk'); p.parse_args()
        sys.stderr.write('libusb: no backend\\n'); sys.exit(3)
        """, in: dir)
        let result = BridgeDiscovery.discover(configuration: configuration(script, in: dir))
        XCTAssertEqual(result.candidates, [])
        XCTAssertEqual(result.diagnostic, "bridge --list exited 3: libusb: no backend")
    }

    func testMalformedOutputIsADiagnostic() throws {
        let dir = try scratch("discovery-garbage")
        defer { try? FileManager.default.removeItem(at: dir) }
        let script = try script("""
        import argparse, sys
        p = argparse.ArgumentParser(); p.add_argument('--list', action='store_true')
        p.add_argument('--libusb'); p.add_argument('--bus', type=int); p.add_argument('--port-path')
        p.add_argument('--watch-parent', action='store_true'); p.add_argument('--duration', type=float)
        p.add_argument('--raw-bulk'); p.parse_args()
        sys.stdout.write('not json')
        """, in: dir)
        let result = BridgeDiscovery.discover(configuration: configuration(script, in: dir))
        XCTAssertEqual(result.diagnostic, "bridge --list returned no parseable candidates")
    }

    func testAMissingScriptIsADiagnosticNotACrash() throws {
        let dir = try scratch("discovery-missing")
        defer { try? FileManager.default.removeItem(at: dir) }
        let missing = dir.appendingPathComponent("nope.py")
        let result = BridgeDiscovery.discover(configuration: configuration(missing, in: dir))
        XCTAssertEqual(result.candidates, [])
        XCTAssertEqual(result.diagnostic,
                       "bridge script not found at \(missing.path) "
                       + "(set GL_DEV_ROOT to the mac-app directory)")
    }

    /// A `--list` that never answers is stopped within the bound, and its child is not
    /// left behind. Without the bound the app's discovery task would hang for ever.
    func testAHungDiscoveryIsStoppedWithinTheBound() throws {
        let dir = try scratch("discovery-hung")
        defer { try? FileManager.default.removeItem(at: dir) }
        let script = try script("""
        import argparse, time, sys
        p = argparse.ArgumentParser(); p.add_argument('--list', action='store_true')
        p.add_argument('--libusb'); p.add_argument('--bus', type=int); p.add_argument('--port-path')
        p.add_argument('--watch-parent', action='store_true'); p.add_argument('--duration', type=float)
        p.add_argument('--raw-bulk'); p.parse_args()
        sys.stderr.write('enumerating\\n'); sys.stderr.flush()
        while True: time.sleep(0.05)
        """, in: dir)
        let started = Date()
        let result = BridgeDiscovery.discover(configuration: configuration(script, in: dir),
                                              timeout: 1.0)
        let elapsed = Date().timeIntervalSince(started)
        XCTAssertEqual(result.candidates, [])
        XCTAssertEqual(result.diagnostic,
                       "the bridge did not answer --list within 1 s and was stopped")
        XCTAssertLessThan(elapsed, 8.0, "the bound (plus the kill grace) is honoured")
        var left = Self.pgrep(dir.path)
        let deadline = Date(timeIntervalSinceNow: 10)
        while !left.isEmpty, Date() < deadline {
            Thread.sleep(forTimeInterval: 0.05)
            left = Self.pgrep(dir.path)
        }
        XCTAssertEqual(left, "", "the stopped discovery child is reaped, not left behind")
    }
}