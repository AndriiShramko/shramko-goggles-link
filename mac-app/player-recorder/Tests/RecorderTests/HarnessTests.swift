// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Harness controls for MAC264-D: the child-process harness every CLI test
// relies on must itself behave as the qualification claims — a missing
// executable fails visibly, a deadline terminates then kills and always
// reaps the owned child, huge diagnostic output cannot deadlock the run, and
// the owned scratch logs are removed again. These controls run bounded,
// offline children (`/bin/sh`) through exactly the code path the recorder
// tests use, so the claims are exercised on every suite run rather than only
// in a one-off control log. The fixture lookup is covered the same way:
// a missing fixture must fail the test, never skip it.
import Darwin
import Foundation
import XCTest

final class HarnessTests: XCTestCase {

    /// A live child must be gone (reaped) once its run returned.
    private func assertChildGone(_ pid: pid_t,
                                 file: StaticString = #filePath, line: UInt = #line) {
        errno = 0
        let alive = kill(pid, 0)
        XCTAssertTrue(alive == -1 && errno == ESRCH,
                      "the owned child \(pid) must be reaped and gone (kill errno \(errno))",
                      file: file, line: line)
    }

    // MARK: product selection

    /// A missing executable is a test failure with the resolved path — never
    /// a skip and never a silent pass.
    func testMissingExecutableFailsVisibly() throws {
        try withScratch("harness-missing") { dir in
            let absent = dir.appendingPathComponent("no-such-gl-record")
            XCTAssertThrowsError(
                try CLIHarness.run(["record"], executable: absent, in: dir, timeout: 5)
            ) { error in
                XCTAssertFalse(error is XCTSkip, "a missing executable must fail, not skip")
                XCTAssertTrue(String(describing: error).contains("missing"),
                              "the failure must name the missing product: \(error)")
                XCTAssertTrue(String(describing: error).contains(absent.path),
                              "the failure must carry the resolved path: \(error)")
            }
        }
    }

    // MARK: output volume

    /// 256 KiB on each of stdout and stderr, far beyond any pipe buffer: the
    /// harness must return promptly with the complete output instead of
    /// deadlocking against a full pipe.
    func testLargeDiagnosticOutputDoesNotDeadlockTheHarness() throws {
        try withScratch("harness-flood") { dir in
            let script = "yes 0123456789abcdef | head -c 262144 1>&2; yes 0123456789abcdef | head -c 262144"
            let run = try CLIHarness.run(
                ["-c", script], executable: URL(fileURLWithPath: "/bin/sh"),
                in: dir, timeout: 20, tolerateTimeout: true)
            XCTAssertFalse(run.timedOut, "a flooding child must not deadlock the harness")
            XCTAssertEqual(run.status, 0, "stderr: \(run.stderr.prefix(200))")
            XCTAssertEqual(run.stdout.count, 262144, "all stdout bytes must be captured")
            XCTAssertEqual(run.stderr.count, 262144, "all stderr bytes must be captured")
        }
    }

    // MARK: deadlines, escalation and reaping

    /// A child that outlives the deadline is terminated, is reported as a
    /// timeout (never as a pass) and is gone once the run returned.
    func testDeadlineTerminatesAndReapsAGracefulChild() throws {
        try withScratch("harness-term") { dir in
            var child: pid_t = 0
            let run = try CLIHarness.run(
                ["-c", "exec sleep 30"], executable: URL(fileURLWithPath: "/bin/sh"),
                in: dir, timeout: 1.5, tolerateTimeout: true) { child = $0.processIdentifier }
            XCTAssertTrue(run.timedOut, "the child outlived its deadline")
            XCTAssertNotEqual(child, 0)
            assertChildGone(child)
        }
    }

    /// A child that ignores SIGTERM is killed after the grace period — and is
    /// still gone once the run returned.
    func testDeadlineEscalatesToKillWhenTermIsIgnored() throws {
        try withScratch("harness-kill") { dir in
            var child: pid_t = 0
            let run = try CLIHarness.run(
                ["-c", "trap \"\" TERM; exec sleep 30"],
                executable: URL(fileURLWithPath: "/bin/sh"),
                in: dir, timeout: 1.5, tolerateTimeout: true) { child = $0.processIdentifier }
            XCTAssertTrue(run.timedOut, "the child outlived its deadline")
            XCTAssertNotEqual(child, 0)
            assertChildGone(child)
        }
    }

    /// A clean run reaps the child and removes the owned diagnostic logs.
    func testCleanRunReapsTheChildAndRemovesItsLogs() throws {
        try withScratch("harness-clean") { dir in
            var child: pid_t = 0
            let run = try CLIHarness.run(
                ["-c", "echo marker"], executable: URL(fileURLWithPath: "/bin/sh"),
                in: dir, timeout: 10) { child = $0.processIdentifier }
            XCTAssertEqual(run.status, 0)
            XCTAssertEqual(run.stdout, "marker\n")
            XCTAssertNotEqual(child, 0)
            assertChildGone(child)
            XCTAssertEqual(((try? FileManager.default
                .contentsOfDirectory(atPath: dir.path)) ?? []).sorted(), [],
                           "the owned scratch logs must be removed again")
        }
    }

    // MARK: fixture lookup

    /// Missing fixtures must fail the test, never skip it, and the tracked
    /// vector the recorder tests rely on must be readable from the source tree.
    func testFixtureLookupFailsVisiblyAndResolvesTheTrackedVector() throws {
        XCTAssertThrowsError(try fixture("absent-fixture.h264")) { error in
            XCTAssertFalse(error is XCTSkip, "a missing fixture must fail, not skip")
        }
        let data = try fixture("a_idr_start.h264")
        XCTAssertEqual(data.count, 43733, "the tracked vector must be complete")
    }
}
