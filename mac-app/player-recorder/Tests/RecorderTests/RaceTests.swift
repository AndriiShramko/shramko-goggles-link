// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Concurrency and lifecycle controls for the recorder, carried over from the earlier
// candidate unchanged in intent: exactly one create-only winner per name, an authorised
// overwrite that never leaves the destination absent, publication that never
// writes through a symlink and never destroys a directory, and watcher threads
// whose termination is confirmed before their results are read. All races run in
// disposable directories this test owns.
import AVFoundation
import Foundation
import XCTest
import GogglesLinkPlayback
@testable import GogglesLinkRecorder

final class RaceTests: XCTestCase {

    func testR7_22ConcurrentCreateOnlyPublishersHaveExactlyOneWinnerPerRound() throws {
        try withScratch("r7-22") { dir in
            let rounds = 100
            var brokenRounds = 0
            var firstBreak = ""
            for round in 0..<rounds {
                let destination = dir.appendingPathComponent("race-\(round).mp4")
                let a = dir.appendingPathComponent("a-\(round)")
                let b = dir.appendingPathComponent("b-\(round)")
                scratchWrite(a, "AAA-\(round)")
                scratchWrite(b, "BBB-\(round)")
                let outcomes = Locked<[(String, Result<DestinationPublisher.Publication, Error>)]>([])
                concurrentPair(
                    {
                        let result = publishResult(a, destination, .createOnly)
                        outcomes.update { $0.append(("a", result)) }
                    },
                    {
                        let result = publishResult(b, destination, .createOnly)
                        outcomes.update { $0.append(("b", result)) }
                    })
                var winners: [String] = []
                var loserClean = true
                for (name, outcome) in outcomes.value {
                    switch outcome {
                    case .success: winners.append(name)
                    case .failure(let error):
                        if (error as? DestinationPublisher.PublicationError)
                            != .destinationExists(destination.path) { loserClean = false }
                    }
                }
                let winner = winners.first
                let expectedContent = winner.map { $0 == "a" ? "AAA-\(round)" : "BBB-\(round)" }
                let loserStaging = winner.flatMap { $0 == "a" ? b : a }
                let roundOK = outcomes.value.count == 2 && winners.count == 1 && loserClean
                    && scratchText(destination) == expectedContent
                    && loserStaging.map { scratchText($0) != nil } == true
                    && winner.map { scratchText($0 == "a" ? a : b) == nil } == true
                if !roundOK {
                    brokenRounds += 1
                    if firstBreak.isEmpty {
                        firstBreak = "round \(round): winners \(winners), dest \(scratchText(destination) ?? "absent")"
                    }
                }
            }
            XCTAssertEqual(brokenRounds, 0,
                           "\(rounds - brokenRounds)/\(rounds) rounds held the invariant\(firstBreak.isEmpty ? "" : "; first break: \(firstBreak)")")
        }
    }

    func testR7_23ConcurrentOverwritePublishersNeverLeaveTheDestinationAbsent() throws {
        try withScratch("r7-23") { dir in
            let destination = dir.appendingPathComponent("race.mp4")
            scratchWrite(destination, "initial")
            let absent = Counter()
            let watcher = Watcher { shouldStop in
                var info = stat()
                while !shouldStop() {
                    if lstat(destination.path, &info) != 0 { absent.add() }
                }
            }
            watcher.start()
            defer { watcher.stopAndConfirm() }
            let rounds = 100
            var brokenRounds = 0
            var firstBreak = ""
            for round in 0..<rounds {
                let a = dir.appendingPathComponent("a-\(round)")
                let b = dir.appendingPathComponent("b-\(round)")
                let contentA = "AAA-\(round)-" + String(repeating: "x", count: round % 7)
                let contentB = "BBB-\(round)-" + String(repeating: "y", count: round % 5)
                scratchWrite(a, contentA)
                scratchWrite(b, contentB)
                let successes = Counter()
                concurrentPair(
                    {
                        if publishSucceeded(publishResult(a, destination, .overwrite)) {
                            successes.add()
                        }
                    },
                    {
                        if publishSucceeded(publishResult(b, destination, .overwrite)) {
                            successes.add()
                        }
                    })
                let finalContent = scratchText(destination)
                let stagingLeft = (scratchText(a) != nil ? 1 : 0) + (scratchText(b) != nil ? 1 : 0)
                let roundOK = successes.value == 2 && stagingLeft == 0
                    && (finalContent == contentA || finalContent == contentB)
                if !roundOK {
                    brokenRounds += 1
                    if firstBreak.isEmpty {
                        firstBreak = "round \(round): successes \(successes.value), staging left \(stagingLeft), dest \(finalContent ?? "absent")"
                    }
                }
            }
            let watcherStopped = watcher.stopAndConfirm()
            XCTAssertEqual(brokenRounds, 0,
                           "\(rounds - brokenRounds)/\(rounds) rounds held the invariant\(firstBreak.isEmpty ? "" : "; first break: \(firstBreak)")")
            XCTAssertEqual(absent.value, 0, "the destination was never absent")
            XCTAssertTrue(watcherStopped, "the watcher terminated before its result was read")
        }
    }

    func testR7_24OverwriteRacingSymlinkCreationNeverWritesThroughTheLink() throws {
        try withScratch("r7-24") { dir in
            let destination = dir.appendingPathComponent("race.mp4")
            let target = dir.appendingPathComponent("target.mp4")
            scratchWrite(target, "user's target")
            let targetChanges = Counter()
            let watcher = Watcher { shouldStop in
                while !shouldStop() {
                    if scratchText(target) != "user's target" { targetChanges.add() }
                }
            }
            watcher.start()
            defer { watcher.stopAndConfirm() }
            let rounds = 100
            var brokenRounds = 0
            var firstBreak = ""
            for round in 0..<rounds {
                try? FileManager.default.removeItem(at: destination)
                let staging = dir.appendingPathComponent("staging-\(round)")
                scratchWrite(staging, "movie-\(round)")
                concurrentPair(
                    {
                        _ = publishSucceeded(publishResult(staging, destination, .overwrite))
                    },
                    {
                        try? FileManager.default.createSymbolicLink(
                            at: destination, withDestinationURL: target)
                    })
                let finalIsMovie = scratchText(destination) == "movie-\(round)"
                    && !scratchIsSymlink(destination)
                if !finalIsMovie {
                    brokenRounds += 1
                    if firstBreak.isEmpty {
                        firstBreak = "round \(round): dest \(scratchIsSymlink(destination) ? "symlink" : "file") \(scratchText(destination) ?? "absent")"
                    }
                }
            }
            let watcherStopped = watcher.stopAndConfirm()
            XCTAssertEqual(brokenRounds, 0,
                           "\(rounds - brokenRounds)/\(rounds) rounds ended with the recording\(firstBreak.isEmpty ? "" : "; first break: \(firstBreak)")")
            XCTAssertEqual(targetChanges.value, 0, "the target's content never changed")
            XCTAssertEqual(scratchText(target), "user's target")
            XCTAssertTrue(watcherStopped)
        }
    }

    func testR7_25OverwriteRacingDirectoryCreationNeverDestroysADirectory() throws {
        try withScratch("r7-25") { dir in
            let destination = dir.appendingPathComponent("race.mp4")
            let rounds = 100
            var brokenRounds = 0
            var firstBreak = ""
            var recordingWins = 0
            var directoryWins = 0
            for round in 0..<rounds {
                try? FileManager.default.removeItem(at: destination)
                let staging = dir.appendingPathComponent("staging-\(round)")
                scratchWrite(staging, "movie-\(round)")
                let published = Counter()
                concurrentPair(
                    {
                        if publishSucceeded(publishResult(staging, destination, .overwrite)) {
                            published.add()
                        }
                    },
                    {
                        do {
                            try FileManager.default.createDirectory(
                                at: destination, withIntermediateDirectories: false)
                            try Data("keep".utf8).write(
                                to: destination.appendingPathComponent("keep"))
                        } catch { /* lost the race for the name — expected */ }
                    })
                let destinationIsMovie = scratchText(destination) == "movie-\(round)"
                let destinationIsIntactDirectory =
                    FileManager.default.fileExists(atPath: destination.path, isDirectory: nil)
                        && scratchText(destination.appendingPathComponent("keep")) == "keep"
                if published.value == 1 && destinationIsMovie {
                    recordingWins += 1
                } else if published.value == 0 && destinationIsIntactDirectory {
                    directoryWins += 1
                } else {
                    brokenRounds += 1
                    if firstBreak.isEmpty {
                        firstBreak = "round \(round): published \(published.value == 1), dest \(scratchIsSymlink(destination) ? "symlink" : (FileManager.default.fileExists(atPath: destination.path) ? "entry" : "absent")) \(scratchText(destination) ?? "")"
                    }
                }
            }
            XCTAssertEqual(brokenRounds, 0,
                           "\(recordingWins) recording wins, \(directoryWins) directory wins, \(brokenRounds) broken\(firstBreak.isEmpty ? "" : "; first break: \(firstBreak)")")
            XCTAssertEqual(recordingWins + directoryWins, rounds)
        }
    }

    func testR7_26WatcherStopsOnRequestAndConfirmsTermination() throws {
        let polls = Counter()
        let watcher = Watcher { shouldStop in
            while !shouldStop() { polls.add() }
        }
        watcher.start()
        let confirmed = watcher.stopAndConfirm(timeout: 5)
        let finished = watcher.isFinished
        let again = watcher.stopAndConfirm(timeout: 0.1)
        let neverStarted = Watcher { _ in }.stopAndConfirm(timeout: 0.1)
        XCTAssertTrue(confirmed, "the stop was confirmed before the result was read")
        XCTAssertTrue(finished)
        XCTAssertTrue(again, "a repeated stop is harmless")
        XCTAssertTrue(neverStarted, "a watcher that never started confirms immediately")
        XCTAssertEqual(Watcher.live.value, 0)
    }

    func testR7_27DelayedWatcherTerminationIsReportedAndResourcesSurviveUntilReturn() throws {
        final class Canary: Sendable {
            let onRelease: Counter
            init(_ counter: Counter) { onRelease = counter }
            deinit { onRelease.add() }
        }
        let released = Counter()
        let gate = DispatchSemaphore(value: 0)
        let touchedAfterStopRequest = Counter()
        weak var weakCanary: Canary?
        var watcher: Watcher? = {
            let canary = Canary(released)
            weakCanary = canary
            return Watcher { shouldStop in
                while !shouldStop() { Thread.sleep(forTimeInterval: 0.001) }
                gate.wait()                       // held open by the test
                _ = canary.onRelease              // used after the stop request
                touchedAfterStopRequest.add()
            }
        }()
        watcher!.start()
        let early = watcher!.stopAndConfirm(timeout: 0.05)   // gate closed: must time out
        let stillRunning = !watcher!.isFinished
        let heldWhileRunning = weakCanary != nil && released.value == 0
        weak var weakWatcher = watcher
        watcher = nil                                   // the test drops its reference
        let heldWithoutTestReference = weakWatcher != nil && weakCanary != nil
            && released.value == 0
        gate.signal()
        // Still alive means the thread owns it; already gone means it finished first.
        let late = weakWatcher?.stopAndConfirm(timeout: 5) ?? true
        var canaryReleased = false
        for _ in 0..<200 {                              // bounded wait for ARC
            if released.value == 1 { canaryReleased = true; break }
            Thread.sleep(forTimeInterval: 0.01)
        }
        XCTAssertFalse(early, "a bounded wait that expires must say so")
        XCTAssertTrue(stillRunning)
        XCTAssertTrue(heldWhileRunning && heldWithoutTestReference,
                      "the running thread keeps what it uses")
        XCTAssertTrue(late, "the stop is confirmed after the gate opens")
        XCTAssertEqual(touchedAfterStopRequest.value, 1)
        XCTAssertTrue(canaryReleased, "the canary is released after thread teardown")
        XCTAssertEqual(Watcher.live.value, 0)
    }

    func testR7_28NoWatcherThreadSurvivesThePublicationChecks() throws {
        XCTAssertEqual(Watcher.live.value, 0,
                       "live watchers \(Watcher.live.value)")
    }
}
