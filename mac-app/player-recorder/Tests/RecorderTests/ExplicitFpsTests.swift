// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// MAC264-D focused regression coverage for the required explicit `--fps`.
// The recorder CLI must reject an absent or invalid rate before it opens the
// input or creates any recording output, and must accept valid explicit
// integer and fractional rates. Each case drives the built `gl-record`
// executable end to end — the real argument parser, the real validation
// order and the real exit codes — so restoring an implicit default rate
// makes the absent-rate case fail.
import Darwin
import Foundation
import XCTest

final class ExplicitFpsTests: XCTestCase {

    private func run(_ arguments: [String], in directory: URL) throws -> CLIHarness.RunResult {
        try CLIHarness.run(arguments, in: directory)
    }

    private func fixtureURL() throws -> URL {
        let url = RecorderFixtures.url("a_idr_start.h264")
        do {
            try FileHandle(forReadingFrom: url).close()
        } catch {
            throw CLIHarness.HarnessError.failed(
                "tracked receiver fixture is missing or unreadable: \(error)")
        }
        return url
    }

    private func directoryEntries(_ dir: URL) -> [String] {
        ((try? FileManager.default.contentsOfDirectory(atPath: dir.path)) ?? []).sorted()
    }

    // MARK: absent rate

    /// No `--fps` at all: exit 1, the required-rate message, and no
    /// destination and no staging file — the failure happens before any
    /// recording output is created.
    func testAbsentFpsIsRejectedBeforeAnyOutputIsCreated() throws {
        let fixture = try fixtureURL()
        try withScratch("fps-absent") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            let before = directoryEntries(dir)
            let run = try run(["record", fixture.path, "--out", destination.path], in: dir)
            XCTAssertEqual(run.status, 1, "absent --fps must fail (stderr: \(run.stderr))")
            XCTAssertTrue(run.stderr.contains("--fps is required"),
                          "the message must name the missing option: \(run.stderr)")
            XCTAssertTrue(run.stderr.contains("no default frame rate"),
                          "the message must state that there is no default: \(run.stderr)")
            XCTAssertFalse(FileManager.default.fileExists(atPath: destination.path),
                           "no destination may be created without an explicit rate")
            XCTAssertEqual(directoryEntries(dir), before,
                           "no staging file may be created without an explicit rate")
        }
    }

    // MARK: invalid rates

    /// Every invalid form the contract rejects: out of range, malformed and
    /// non-finite. Each must exit 1 with its rejection reason, before any
    /// recording output exists.
    func testInvalidFpsIsRejectedBeforeAnyOutputIsCreated() throws {
        let fixture = try fixtureURL()
        let cases: [(value: String, reason: String)] = [
            ("0", "out-of-range"),
            ("241", "out-of-range"),
            ("abc", "malformed"),
            ("nan", "nonfinite"),
        ]
        try withScratch("fps-invalid") { dir in
            let before = directoryEntries(dir)
            for (index, item) in cases.enumerated() {
                let destination = dir.appendingPathComponent("out-\(index).mp4")
                let run = try run(["record", fixture.path, "--out", destination.path,
                                   "--fps", item.value], in: dir)
                XCTAssertEqual(run.status, 1,
                               "--fps \(item.value) must fail (stderr: \(run.stderr))")
                XCTAssertTrue(run.stderr.contains("--fps"),
                              "--fps \(item.value): message must name the option: \(run.stderr)")
                XCTAssertTrue(run.stderr.contains(item.reason),
                              "--fps \(item.value): message must carry the"
                                + " \(item.reason) reason: \(run.stderr)")
                XCTAssertFalse(FileManager.default.fileExists(atPath: destination.path),
                               "--fps \(item.value): no destination may be created")
            }
            XCTAssertEqual(directoryEntries(dir), before,
                           "no staging file may be created for a rejected rate")
        }
    }

    // MARK: valid explicit rates

    /// An explicit integer rate records and publishes: exit 0, a non-empty
    /// destination at the requested path.
    func testExplicitIntegerFpsRecordsAndPublishes() throws {
        let fixture = try fixtureURL()
        try withScratch("fps-integer") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            let run = try run(["record", fixture.path, "--out", destination.path,
                               "--fps", "30"], in: dir)
            XCTAssertEqual(run.status, 0,
                           "explicit --fps 30 must record (stderr: \(run.stderr))")
            let size = (try? FileManager.default
                .attributesOfItem(atPath: destination.path)[.size] as? Int) ?? 0
            XCTAssertGreaterThan(size, 0, "the destination must hold the recording")
        }
    }

    /// An explicit fractional rate (NTSC 59.94) records and publishes: the
    /// supported fractional forms stay usable with no default to fall back on.
    func testExplicitFractionalFpsRecordsAndPublishes() throws {
        let fixture = try fixtureURL()
        try withScratch("fps-fractional") { dir in
            let destination = dir.appendingPathComponent("out.mov")
            let run = try run(["record", fixture.path, "--out", destination.path,
                               "--fps", "60000/1001"], in: dir)
            XCTAssertEqual(run.status, 0,
                           "explicit --fps 60000/1001 must record (stderr: \(run.stderr))")
            let size = (try? FileManager.default
                .attributesOfItem(atPath: destination.path)[.size] as? Int) ?? 0
            XCTAssertGreaterThan(size, 0, "the destination must hold the recording")
        }
    }
}
