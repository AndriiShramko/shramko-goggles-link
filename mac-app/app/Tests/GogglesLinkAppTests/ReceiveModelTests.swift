import Foundation
import Testing
@testable import GogglesLink
@testable import GogglesLinkCore

/// The end of a receive run: a truncated final line and a dropped oversized line make the result
/// unavailable, and an unavailable result never ends as success — not even when the helper exits 0.
/// The helper is a shell script here: offline, no goggles, no USB. It writes to stderr, which is the
/// helper's status pipe (ReceiveProcess); its stdout is the picture and stays empty.
@MainActor
@Suite("Empfang: Ende eines Laufs")
struct ReceiveModelTests {
    /// Starts `script` as the helper and returns the model after the run ended.
    private func run(_ script: String) async throws -> ReceiveModel {
        let model = ReceiveModel()
        model.start(command: BackendCommand(executable: "/bin/sh", arguments: ["-c", script],
                                            environment: ["PATH": "/usr/bin:/bin"]))
        var polls = 0
        while model.isRunning, polls < 500 {
            polls += 1
            try await Task.sleep(for: .milliseconds(20))
        }
        #expect(!model.isRunning)
        return model
    }

    @Test("Eine abgeschnittene letzte Zeile: Ergebnis nicht verfügbar, kein Erfolg")
    func truncatedFinalLineIsNotSuccess() async throws {
        let model = try await run("""
            printf '{"v":1,"event":"receive","phase":"live","message":"live"}\\n' >&2
            printf '{"v":1,"event":"recei' >&2
            """)

        #expect(model.resultUnavailable)      // the line never completed: it cannot be recovered
        #expect(model.endedBadly)             // ... so the run does not end as success,
        #expect(model.status.phase == .error) // ... even though the helper exited 0
    }

    @Test("Eine verworfene überlange Zeile: kein Erfolg, auch nicht bei Exit 0")
    func droppedLineIsNotSuccess() async throws {
        let model = try await run("""
            printf '{"v":1,"event":"receive","phase":"live","message":"live"}\\n' >&2
            head -c 1048577 /dev/zero | tr '\\0' 'x' >&2
            printf '\\n{"v":1,"event":"receive","phase":"live","message":"saved","record_file":"/tmp/a.mp4"}\\n' >&2
            """)

        #expect(model.resultUnavailable)      // the drop was known (on the base: a warning alone)...
        #expect(model.endedBadly)             // ... but the run still ended as success on the base,
        #expect(model.status.phase == .error) // ... although a result never arrived
    }

    @Test("Eine überlange Zeile ohne Zeilenende: kein Erfolg, auch nicht bei sofortigem Ende")
    func oversizedUnterminatedLineAtEndIsNotSuccess() async throws {
        let model = try await run("""
            printf '{"v":1,"event":"receive","phase":"live","message":"live"}\\n' >&2
            head -c 1048577 /dev/zero | tr '\\0' 'x' >&2
            """)

        #expect(model.resultUnavailable)
        #expect(model.endedBadly)
        #expect(model.status.phase == .error)
    }

    /// Healthy control: a run whose lines all arrive, and whose helper exits 0, ends as before.
    @Test("Kontrolle: ganze Zeilen und Exit 0 enden weiter als bereit")
    func completeLinesStillEndIdle() async throws {
        let model = try await run("""
            printf '{"v":1,"event":"receive","phase":"live","message":"saved","record_file":"/tmp/a.mp4"}\\n' >&2
            """)

        #expect(!model.resultUnavailable)
        #expect(!model.endedBadly)
        #expect(model.status.phase == .idle)
        #expect(model.status.message == "saved")
    }
}
