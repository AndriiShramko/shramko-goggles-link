// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// MAC-PIPELINE: cross-filesystem publication at a production file size. The R7-14 control
// uses small files; this exercises the same EXDEV refusal with a multi-megabyte recording
// (the integrated pipeline qualification requirement). It runs only when
// GL_RECORD_TEST_EXDEV_DIR names a writable directory on another filesystem; otherwise it
// skips visibly (the environment-dependent skip the downstream package documents).
import Foundation
import XCTest
@testable import GogglesLinkRecorder

final class LargeFileCrossDeviceTests: XCTestCase {
    func testLargeFileCrossDevicePublicationPreservesDestinationAndStaging() throws {
        guard let explicit = ProcessInfo.processInfo.environment["GL_RECORD_TEST_EXDEV_DIR"],
              !explicit.isEmpty else {
            throw XCTSkip("set GL_RECORD_TEST_EXDEV_DIR to a writable directory on another filesystem")
        }
        var temporaryStat = stat()
        stat(NSTemporaryDirectory(), &temporaryStat)
        var scratchStat = stat()
        guard stat(explicit, &scratchStat) == 0, scratchStat.st_dev != temporaryStat.st_dev,
              FileManager.default.isWritableFile(atPath: explicit) else {
            throw XCTSkip("GL_RECORD_TEST_EXDEV_DIR is not a writable directory on another filesystem")
        }
        let scratch = URL(fileURLWithPath: explicit)
            .appendingPathComponent("gl-large-exdev-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: scratch, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: scratch) }

        // A production-size recording (~24 MiB) staged on the temporary filesystem.
        let staging = FileManager.default.temporaryDirectory
            .appendingPathComponent("gl-large-exdev-staging-\(UUID().uuidString).mp4")
        let block = Data(repeating: 0x41, count: 1 << 20)
        FileManager.default.createFile(atPath: staging.path, contents: nil)
        let handle = try FileHandle(forWritingTo: staging)
        for _ in 0..<24 { try handle.write(contentsOf: block) }
        try handle.close()
        defer { try? FileManager.default.removeItem(at: staging) }
        let stagingSize = try FileManager.default.attributesOfItem(atPath: staging.path)[.size] as? Int
        XCTAssertEqual(stagingSize, 24 << 20, "a production-size staging file")

        // An existing destination on the OTHER filesystem, with a user file behind a link.
        let target = scratch.appendingPathComponent("target.mp4")
        try Data("user's target".utf8).write(to: target)
        let destination = scratch.appendingPathComponent("out.mp4")
        try FileManager.default.createSymbolicLink(at: destination, withDestinationURL: target)

        do {
            _ = try DestinationPublisher.publish(staging: staging, to: destination, mode: .overwrite)
            XCTFail("a cross-filesystem publication must refuse, never fall back to a copy")
        } catch let error as DestinationPublisher.PublicationError {
            guard case .crossDevice = error else {
                return XCTFail("expected crossDevice, got \(error)")
            }
        }
        // The destination link and its target survive; the large staging survives.
        var linkStat = stat()
        XCTAssertEqual(lstat(destination.path, &linkStat), 0)
        XCTAssertEqual(linkStat.st_mode & S_IFMT, S_IFLNK, "the destination link survives")
        XCTAssertEqual(try String(contentsOf: target, encoding: .utf8), "user's target",
                       "its target is untouched")
        XCTAssertTrue(FileManager.default.fileExists(atPath: staging.path), "the large staging survives")
        XCTAssertEqual(try FileManager.default.attributesOfItem(atPath: staging.path)[.size] as? Int,
                       24 << 20, "the staging bytes are intact")
        print("note: large-file EXDEV ran against a second mounted volume (\(scratch.path))")
    }
}