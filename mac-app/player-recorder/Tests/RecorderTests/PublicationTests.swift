// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Publication controls for MAC264-D: the R7-01…R7-16 DestinationPublisher checks,
// the R7-17…R7-21 recorder publication path, the R4/R5 destination-protection
// controls (E8/E9, R5-F3, R5-F5) and the EXDEV/permission fault injections —
// re-applied on A's public receive API. Every check runs in a disposable
// directory this test owns; nothing here touches a user path.
import AVFoundation
import CoreMedia
import Foundation
import XCTest
import GogglesLinkPlayback
@testable import GogglesLinkRecorder

final class PublicationTests: XCTestCase {

    // MARK: helpers

    private func rate(_ text: String) -> VideoRate {
        guard case .success(let value) = VideoRate.parse(text) else {
            preconditionFailure("test rate \(text) does not parse")
        }
        return value
    }


    /// Records `data` (or its prefix) into `destination` and returns the finish
    /// outcome, surfacing thrown failures as test failures.
    private func record(
        _ data: Data, to destination: URL, overwrite: Bool = false,
        prefix: Int? = nil, limit: String? = nil
    ) -> Result<FinishOutcome, Error> {
        do {
            var options = StreamRecorder.Options()
            options.allowOverwrite = overwrite
            let recorder = StreamRecorder(
                url: destination, rate: rate("30"),
                limit: try limit.flatMap { try ExactDuration.parse($0).get() },
                options: options)
            try recorder.start()
            if let prefix {
                try recorder.feed(data.prefix(prefix))
                try recorder.feed(data.dropFirst(prefix))
            } else {
                try recorder.feed(data)
            }
            return .success(try recorder.finish(timeout: 60))
        } catch {
            return .failure(error)
        }
    }

    /// The recorder instance for tests that need to interleave filesystem events
    /// with the run (R7-18, R7-20): start + feed are the caller's job.
    private func openRecorder(
        to destination: URL, overwrite: Bool = false
    ) throws -> StreamRecorder {
        var options = StreamRecorder.Options()
        options.allowOverwrite = overwrite
        let recorder = StreamRecorder(url: destination, rate: rate("30"), options: options)
        try recorder.start()
        return recorder
    }

    // MARK: R7-01…R7-05 create-only publication

    func testR7_01CreateOnlyPublishesToAFreeDestinationAndConsumesStaging() throws {
        try withScratch("r7-01") { dir in
            let staging = dir.appendingPathComponent("staging.mp4")
            let destination = dir.appendingPathComponent("out.mp4")
            scratchWrite(staging, "finished recording")
            let outcome = publishResult(staging, destination, .createOnly)
            XCTAssertTrue(publishSucceeded(outcome), publishDescription(outcome))
            XCTAssertEqual(scratchText(destination), "finished recording")
            XCTAssertEqual(scratchEntries(dir), ["out.mp4"],
                           "the staging name is consumed by the link")
        }
    }

    func testR7_02_05EveryExistingDestinationTypeIsRefusedUntouched() throws {
        try withScratch("r7-02..05") { dir in
            let staging = dir.appendingPathComponent("staging.mp4")
            scratchWrite(staging, "finished recording")
            let target = dir.appendingPathComponent("target.mp4")
            scratchWrite(target, "user's target")

            let fileDestination = dir.appendingPathComponent("file.mp4")
            scratchWrite(fileDestination, "user's file")
            let fileOutcome = publishResult(staging, fileDestination, .createOnly)
            XCTAssertEqual(
                publishFailure(fileOutcome) as? DestinationPublisher.PublicationError,
                .destinationExists(fileDestination.path))
            XCTAssertEqual(scratchText(fileDestination), "user's file")
            XCTAssertEqual(scratchText(staging), "finished recording")

            let linkDestination = dir.appendingPathComponent("link.mp4")
            try? FileManager.default.createSymbolicLink(
                at: linkDestination, withDestinationURL: target)
            let linkOutcome = publishResult(staging, linkDestination, .createOnly)
            XCTAssertEqual(
                publishFailure(linkOutcome) as? DestinationPublisher.PublicationError,
                .destinationExists(linkDestination.path))
            XCTAssertTrue(scratchIsSymlink(linkDestination))
            XCTAssertEqual(scratchText(target), "user's target")

            let danglingDestination = dir.appendingPathComponent("dangling.mp4")
            let absentTarget = dir.appendingPathComponent("never.mp4")
            try? FileManager.default.createSymbolicLink(
                at: danglingDestination, withDestinationURL: absentTarget)
            let danglingOutcome = publishResult(staging, danglingDestination, .createOnly)
            XCTAssertEqual(
                publishFailure(danglingOutcome) as? DestinationPublisher.PublicationError,
                .destinationExists(danglingDestination.path))
            XCTAssertTrue(scratchIsSymlink(danglingDestination))
            XCTAssertFalse(FileManager.default.fileExists(atPath: absentTarget.path),
                           "a dangling link is never written through")

            let directoryDestination = dir.appendingPathComponent("adir")
            try FileManager.default.createDirectory(
                at: directoryDestination, withIntermediateDirectories: true)
            scratchWrite(directoryDestination.appendingPathComponent("keep"), "keep")
            let directoryOutcome = publishResult(staging, directoryDestination, .createOnly)
            XCTAssertEqual(
                publishFailure(directoryOutcome) as? DestinationPublisher.PublicationError,
                .destinationExists(directoryDestination.path))
            XCTAssertEqual(scratchText(directoryDestination.appendingPathComponent("keep")), "keep")
            XCTAssertEqual(scratchText(staging), "finished recording")
        }
    }

    // MARK: R7-06…R7-08 staging validation

    func testR7_06_08InvalidStagingFilesAreNeverPublished() throws {
        try withScratch("r7-06..08") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            scratchWrite(destination, "user's file")

            let missing = dir.appendingPathComponent("no-such-staging")
            let missingOutcome = publishResult(missing, destination, .createOnly)
            XCTAssertEqual(
                publishFailure(missingOutcome) as? DestinationPublisher.PublicationError,
                .stagingMissing(missing.path))
            XCTAssertEqual(scratchText(destination), "user's file")

            let real = dir.appendingPathComponent("real.mp4")
            scratchWrite(real, "real content")
            let linkStaging = dir.appendingPathComponent("link-staging.mp4")
            try? FileManager.default.createSymbolicLink(at: linkStaging, withDestinationURL: real)
            let freeDestination = dir.appendingPathComponent("free.mp4")
            let linkOutcome = publishResult(linkStaging, freeDestination, .createOnly)
            guard case .stagingNotRegular = publishFailure(linkOutcome)
                as? DestinationPublisher.PublicationError else {
                XCTFail("a symlink staging file must be refused: \(publishDescription(linkOutcome))")
                return
            }
            XCTAssertFalse(FileManager.default.fileExists(atPath: freeDestination.path))
            XCTAssertEqual(scratchText(real), "real content")

            let directoryStaging = dir.appendingPathComponent("dir-staging")
            try FileManager.default.createDirectory(
                at: directoryStaging, withIntermediateDirectories: true)
            let directoryOutcome = publishResult(directoryStaging, freeDestination, .createOnly)
            guard case .stagingNotRegular = publishFailure(directoryOutcome)
                as? DestinationPublisher.PublicationError else {
                XCTFail("a directory staging file must be refused")
                return
            }
            XCTAssertFalse(FileManager.default.fileExists(atPath: freeDestination.path))
        }
    }

    // MARK: R7-09…R7-13 authorised overwrite

    func testR7_09_13AuthorisedOverwriteReplacesEntriesAndRefusesDirectories() throws {
        try withScratch("r7-09..13") { dir in
            let staging = dir.appendingPathComponent("staging.mp4")
            let target = dir.appendingPathComponent("target.mp4")
            scratchWrite(target, "user's target")

            // R7-09: a regular file is replaced; the staging name is consumed.
            scratchWrite(staging, "finished recording")
            let fileDestination = dir.appendingPathComponent("file.mp4")
            scratchWrite(fileDestination, "user's file")
            let replaced = publishResult(staging, fileDestination, .overwrite)
            XCTAssertTrue(publishSucceeded(replaced), publishDescription(replaced))
            XCTAssertEqual(scratchText(fileDestination), "finished recording")
            XCTAssertNil(scratchText(staging), "the move consumes staging")

            // R7-10: a live symlink is replaced as a link; its target survives.
            scratchWrite(staging, "finished recording")
            let linkDestination = dir.appendingPathComponent("link.mp4")
            try? FileManager.default.createSymbolicLink(
                at: linkDestination, withDestinationURL: target)
            let linkReplace = publishResult(staging, linkDestination, .overwrite)
            XCTAssertTrue(publishSucceeded(linkReplace), publishDescription(linkReplace))
            XCTAssertFalse(scratchIsSymlink(linkDestination))
            XCTAssertEqual(scratchText(linkDestination), "finished recording")
            XCTAssertEqual(scratchText(target), "user's target")

            // R7-11: a dangling symlink is replaced without creating its target.
            scratchWrite(staging, "finished recording")
            let danglingDestination = dir.appendingPathComponent("dangling.mp4")
            let absentTarget = dir.appendingPathComponent("never.mp4")
            try? FileManager.default.createSymbolicLink(
                at: danglingDestination, withDestinationURL: absentTarget)
            let danglingReplace = publishResult(staging, danglingDestination, .overwrite)
            XCTAssertTrue(publishSucceeded(danglingReplace), publishDescription(danglingReplace))
            XCTAssertFalse(scratchIsSymlink(danglingDestination))
            XCTAssertEqual(scratchText(danglingDestination), "finished recording")
            XCTAssertFalse(FileManager.default.fileExists(atPath: absentTarget.path))

            // R7-12: a directory is refused even with authorisation; staging and
            // the directory's child survive.
            scratchWrite(staging, "finished recording")
            let directoryDestination = dir.appendingPathComponent("adir")
            try FileManager.default.createDirectory(
                at: directoryDestination, withIntermediateDirectories: true)
            scratchWrite(directoryDestination.appendingPathComponent("keep"), "keep")
            let directoryReplace = publishResult(staging, directoryDestination, .overwrite)
            XCTAssertEqual(
                publishFailure(directoryReplace) as? DestinationPublisher.PublicationError,
                .destinationIsDirectory(directoryDestination.path))
            XCTAssertEqual(
                scratchText(directoryDestination.appendingPathComponent("keep")), "keep")
            XCTAssertEqual(scratchText(staging), "finished recording")

            // R7-13: a missing staging file leaves the destination intact.
            let destination = dir.appendingPathComponent("out.mp4")
            scratchWrite(destination, "user's file")
            let missing = dir.appendingPathComponent("no-such-staging")
            let missingOutcome = publishResult(missing, destination, .overwrite)
            XCTAssertEqual(
                publishFailure(missingOutcome) as? DestinationPublisher.PublicationError,
                .stagingMissing(missing.path))
            XCTAssertEqual(scratchText(destination), "user's file")
        }
    }

    // MARK: R7-14 EXDEV and R7-15 permission fault injections

    func testR7_14CrossDevicePublicationPreservesDestinationAndStaging() throws {
        // The second directory comes only from GL_RECORD_TEST_EXDEV_DIR (which
        // must be on another filesystem than the temporary directory — verified,
        // not assumed). Without it this reports a skip instead of a pass.
        guard let explicit = ProcessInfo.processInfo.environment["GL_RECORD_TEST_EXDEV_DIR"],
              !explicit.isEmpty else {
            throw XCTSkip(
                "R7-14 not exercised: set GL_RECORD_TEST_EXDEV_DIR to a writable directory on another filesystem")
        }
        var temporaryStat = stat()
        stat(NSTemporaryDirectory(), &temporaryStat)
        var scratchStat = stat()
        guard stat(explicit, &scratchStat) == 0, scratchStat.st_dev != temporaryStat.st_dev,
              FileManager.default.isWritableFile(atPath: explicit) else {
            throw XCTSkip(
                "R7-14 not exercised: GL_RECORD_TEST_EXDEV_DIR is not a writable directory on another filesystem")
        }
        let scratch = URL(fileURLWithPath: explicit)
            .appendingPathComponent("gl-record-tests-exdev-\(UUID().uuidString)")
        do { try FileManager.default.createDirectory(at: scratch, withIntermediateDirectories: true) }
        catch { XCTFail("cannot create the EXDEV scratch: \(error)"); return }
        defer { try? FileManager.default.removeItem(at: scratch) }

        let target = scratch.appendingPathComponent("target.mp4")
        scratchWrite(target, "user's target")
        let destination = scratch.appendingPathComponent("out.mp4")
        try? FileManager.default.createSymbolicLink(at: destination, withDestinationURL: target)
        let staging = FileManager.default.temporaryDirectory
            .appendingPathComponent("gl-record-tests-exdev-staging-\(UUID().uuidString)")
        scratchWrite(staging, "finished recording")
        defer { try? FileManager.default.removeItem(at: staging) }

        let outcome = publishResult(staging, destination, .overwrite)
        XCTAssertEqual(
            publishFailure(outcome) as? DestinationPublisher.PublicationError,
            .crossDevice("rename(2) \(staging.path) -> \(destination.path): Cross-device link (errno \(EXDEV))"))
        XCTAssertTrue(scratchIsSymlink(destination), "the destination link survives")
        XCTAssertEqual(scratchText(target), "user's target", "its target is untouched")
        XCTAssertEqual(scratchText(staging), "finished recording", "staging survives")
        print("note: R7-14 ran against a second mounted volume (\(scratch.path))")
    }

    func testR7_15PermissionFailureRefusesBothModesAndTouchesNothing() throws {
        if getuid() == 0 {
            throw XCTSkip("R7-15 not exercised: running as root, permission bits do not apply")
        }
        try withScratch("r7-15") { dir in
            let staging = dir.appendingPathComponent("staging.mp4")
            scratchWrite(staging, "finished recording")
            try? FileManager.default.setAttributes(
                [.posixPermissions: 0o500], ofItemAtPath: dir.path)
            defer {
                try? FileManager.default.setAttributes(
                    [.posixPermissions: 0o700], ofItemAtPath: dir.path)
            }
            let createDestination = dir.appendingPathComponent("a.mp4")
            let createOutcome = publishResult(staging, createDestination, .createOnly)
            let createMessage = publishFailure(createOutcome).map { String(describing: $0) } ?? ""
            let overwriteDestination = dir.appendingPathComponent("b.mp4")
            let overwriteOutcome = publishResult(staging, overwriteDestination, .overwrite)
            let overwriteMessage = publishFailure(overwriteOutcome).map { String(describing: $0) } ?? ""

            XCTAssertNotNil(publishFailure(createOutcome), "create-only must fail in a read-only directory")
            XCTAssertNotNil(publishFailure(overwriteOutcome), "overwrite must fail in a read-only directory")
            XCTAssertTrue(createMessage.contains("Permission denied"), createMessage)
            XCTAssertTrue(overwriteMessage.contains("Permission denied"), overwriteMessage)
            XCTAssertFalse(FileManager.default.fileExists(atPath: createDestination.path))
            XCTAssertFalse(FileManager.default.fileExists(atPath: overwriteDestination.path))
            XCTAssertEqual(scratchText(staging), "finished recording")
        }
    }

    // MARK: R7-16 repeated publication

    func testR7_16RepeatedPublicationsRefuseIdenticallyThenPublish() throws {
        try withScratch("r7-16") { dir in
            let staging = dir.appendingPathComponent("staging.mp4")
            let destination = dir.appendingPathComponent("out.mp4")
            scratchWrite(destination, "user's file")
            scratchWrite(staging, "finished recording")

            var refusals = 0
            for _ in 0..<3 {
                let outcome = publishResult(staging, destination, .createOnly)
                if publishFailure(outcome) as? DestinationPublisher.PublicationError
                    == .destinationExists(destination.path) { refusals += 1 }
            }
            XCTAssertEqual(refusals, 3, "three identical refusals")
            XCTAssertEqual(scratchText(destination), "user's file")
            XCTAssertEqual(scratchText(staging), "finished recording")

            try? FileManager.default.removeItem(at: destination)
            let finalCreate = publishResult(staging, destination, .createOnly)
            XCTAssertTrue(publishSucceeded(finalCreate), publishDescription(finalCreate))
            XCTAssertEqual(scratchText(destination), "finished recording")

            let secondStaging = dir.appendingPathComponent("staging2.mp4")
            scratchWrite(secondStaging, "second recording")
            XCTAssertTrue(publishSucceeded(publishResult(secondStaging, destination, .overwrite)))
            let thirdStaging = dir.appendingPathComponent("staging3.mp4")
            scratchWrite(thirdStaging, "third recording")
            XCTAssertTrue(publishSucceeded(publishResult(thirdStaging, destination, .overwrite)))
            XCTAssertEqual(scratchText(destination), "third recording")
            XCTAssertNil(scratchText(staging))
            XCTAssertNil(scratchText(secondStaging))
            XCTAssertNil(scratchText(thirdStaging))
        }
    }

    // MARK: R7-17…R7-19 the recorder's own publication path

    func testR7_17SuccessfulRecordingPublishesAtomicallyAndLeavesNoStaging() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("r7-17") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            let outcome = record(data, to: destination)
            guard case .success(.published(let url)) = outcome else {
                XCTFail("expected a clean publication, got \(outcome)"); return
            }
            XCTAssertEqual(url.path, destination.path)
            XCTAssertEqual(scratchEntries(dir), ["out.mp4"])
        }
    }

    func testR7_18DestinationAppearingMidRunIsRefusedAndTheRecordingIsRetained() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("r7-18") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = try openRecorder(to: destination)
            try recorder.feed(data.prefix(data.count / 2))
            scratchWrite(destination, "user's file")   // the concurrent creator wins
            try recorder.feed(data.dropFirst(data.count / 2))
            var caught: RecorderError?
            do {
                _ = try recorder.finish(timeout: 60)
            } catch let error as RecorderError {
                caught = error
            }
            guard case .publicationFailed(let reason, let retained)? = caught else {
                XCTFail("expected .publicationFailed, got \(caught.map(String.init(describing:)) ?? "no error")")
                return
            }
            XCTAssertEqual(reason, .destinationExists(destination.path))
            XCTAssertEqual(scratchText(destination), "user's file", "the user's entry is untouched")
            guard let retained else {
                XCTFail("the finished recording must be retained"); return
            }
            let retainedURL = URL(fileURLWithPath: retained)
            let report = StructuralVerifier.verify(
                file: retainedURL,
                expectedPTS: Array(expectedPTS(data)[0..<recorder.stats.picturesWritten]),
                expectedSync: Array(expectedSync(data)[0..<recorder.stats.picturesWritten]),
                expectedBytes: expectedBytes(data)[0..<recorder.stats.picturesWritten].reduce(0, +),
                frameDuration: rate("30").frameDuration)
            XCTAssertTrue(report.passed, "the retained recording reads back: \(report.failureSummary)")
            XCTAssertEqual(report.mediaSamples, recorder.stats.picturesWritten)
            XCTAssertEqual(scratchEntries(dir),
                           ["out.mp4", retainedURL.lastPathComponent].sorted(),
                           "exactly the destination and the reported retention")
            // R7-19: the retention is in the error message, never silent.
            XCTAssertTrue(String(describing: caught!).contains("kept at \(retained)"),
                          String(describing: caught!))
        }
    }

    func testR7_20DirectoryDestinationIsRefusedEvenWithAuthorisationAndTheRecordingIsRetained() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("r7-20") { dir in
            let destination = dir.appendingPathComponent("out.mp4")
            let recorder = try openRecorder(to: destination, overwrite: true)
            try recorder.feed(data.prefix(data.count / 2))
            try FileManager.default.createDirectory(at: destination, withIntermediateDirectories: true)
            scratchWrite(destination.appendingPathComponent("keep"), "keep")
            try recorder.feed(data.dropFirst(data.count / 2))
            var caught: RecorderError?
            do {
                _ = try recorder.finish(timeout: 60)
            } catch let error as RecorderError {
                caught = error
            }
            guard case .publicationFailed(let reason, let retained)? = caught else {
                XCTFail("expected .publicationFailed, got \(caught.map(String.init(describing:)) ?? "no error")")
                return
            }
            XCTAssertEqual(reason, .destinationIsDirectory(destination.path))
            XCTAssertEqual(scratchText(destination.appendingPathComponent("keep")), "keep",
                           "the directory and its child survive an authorised overwrite")
            XCTAssertNotNil(retained, "the finished recording is retained")
            XCTAssertEqual(scratchEntries(dir),
                           ["out.mp4", URL(fileURLWithPath: retained ?? "").lastPathComponent].sorted())
        }
    }

    // MARK: R4/R5 destination protection

    func testE8ExistingDestinationIsRefusedAndLeftUntouched() throws {
        try withScratch("e8") { dir in
            let existing = dir.appendingPathComponent("keep-me.mp4")
            scratchWrite(existing, "user's own file")
            let recorder = StreamRecorder(url: existing, rate: rate("30"))
            XCTAssertThrowsError(try recorder.start()) { error in
                XCTAssertEqual(error as? RecorderError,
                               RecorderError.destinationExists(existing.path))
            }
            XCTAssertEqual(scratchText(existing), "user's own file")
            XCTAssertEqual(scratchEntries(dir), ["keep-me.mp4"])
        }
    }

    func testE9AuthorisedOverwriteReplacesTheFileAndRecords() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("e9") { dir in
            let existing = dir.appendingPathComponent("keep-me.mp4")
            scratchWrite(existing, "user's own file")
            let outcome = record(data, to: existing, overwrite: true)
            guard case .success(.published) = outcome else {
                XCTFail("expected a clean publication, got \(outcome)"); return
            }
            XCTAssertNotEqual(scratchText(existing), "user's own file",
                              "the destination was replaced by the recording")
            XCTAssertEqual(scratchEntries(dir), ["keep-me.mp4"],
                           "no staging or retained file remains")
        }
    }

    func testR5F3ZeroPictureOverwriteFailsAndPreservesTheExistingFile() throws {
        try withScratch("r5-f3") { dir in
            let existing = dir.appendingPathComponent("keep-me.mp4")
            scratchWrite(existing, "user's own file")
            // A stream with no IDR and no valid picture content: nothing recordable.
            let junk = Data([0, 0, 0, 1, 0x41, 0x88, 0x11])
            let outcome = record(junk, to: existing, overwrite: true)
            guard case .failure(let error) = outcome else {
                XCTFail("a zero-picture recording must fail, got \(outcome)"); return
            }
            XCTAssertEqual(error as? RecorderError, RecorderError.noPicturesRecorded)
            XCTAssertEqual(scratchText(existing), "user's own file",
                           "an authorised overwrite must not destroy the file")
            XCTAssertEqual(scratchEntries(dir), ["keep-me.mp4"],
                           "no staging file is left behind")
        }
    }

    func testR5F5DanglingAndLiveDestinationSymlinksAreProtected() throws {
        let data = try fixture("a_idr_start.h264")
        try withScratch("r5-f5") { dir in
            let target = dir.appendingPathComponent("target.mp4")
            let link = dir.appendingPathComponent("out.mp4")

            // Without authorisation: the dangling link is refused and its target
            // is never created.
            try FileManager.default.createSymbolicLink(at: link, withDestinationURL: target)
            let refused = StreamRecorder(url: link, rate: rate("30"))
            XCTAssertThrowsError(try refused.start()) { error in
                XCTAssertEqual(error as? RecorderError, RecorderError.destinationExists(link.path))
            }
            XCTAssertTrue(scratchIsSymlink(link))
            XCTAssertFalse(FileManager.default.fileExists(atPath: target.path))

            // With authorisation: the dangling link is replaced as a link and the
            // dangling target is never written into existence.
            let outcome = record(data, to: link, overwrite: true)
            guard case .success(.published) = outcome else {
                XCTFail("expected a clean publication, got \(outcome)"); return
            }
            XCTAssertFalse(scratchIsSymlink(link), "the destination is now a real file")
            XCTAssertFalse(FileManager.default.fileExists(atPath: target.path),
                           "the dangling target was never created")

            // With authorisation: a live link is replaced as a link and its
            // target's content is untouched.
            let liveTarget = dir.appendingPathComponent("live-target.mp4")
            scratchWrite(liveTarget, "target content")
            let liveLink = dir.appendingPathComponent("live-out.mp4")
            try FileManager.default.createSymbolicLink(at: liveLink, withDestinationURL: liveTarget)
            let liveOutcome = record(data, to: liveLink, overwrite: true)
            guard case .success(.published) = liveOutcome else {
                XCTFail("expected a clean publication, got \(liveOutcome)"); return
            }
            XCTAssertFalse(scratchIsSymlink(liveLink))
            XCTAssertEqual(scratchText(liveTarget), "target content",
                           "the link's target content is never touched")
        }
    }

    // MARK: shared reference identities

    private func expectedPTS(_ data: Data) -> [CMTime] {
        ((try? RecorderStreams.samples(data, rate: "30")) ?? [])
            .map { CMSampleBufferGetPresentationTimeStamp($0.sample) }
    }

    private func expectedSync(_ data: Data) -> [Bool] {
        ((try? RecorderStreams.samples(data, rate: "30")) ?? []).map { $0.isSync }
    }

    private func expectedBytes(_ data: Data) -> [Int] {
        ((try? RecorderStreams.samples(data, rate: "30")) ?? [])
            .map { RecorderStreams.bytes($0)?.count ?? 0 }
    }
}
