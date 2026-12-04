import Testing

@testable import GogglesLinkCore

@Suite("Sitzungszustand")
struct SessionSnapshotTests {
    private let stats = StreamStats(sendFPS: 100, shownFPS: 99, latencyP50ms: 10, latencyP95ms: 14)
    private let picture = PictureInfo(capture: "avfoundation", encoder: "h264_videotoolbox", fps: 100)

    private func run(_ events: [BackendEvent], kind: SessionKind = .stream) -> SessionSnapshot {
        events.reduce(SessionSnapshot.started(kind)) { $0.applying($1) }
    }

    @Test("Am Anfang läuft nichts")
    func startsIdle() {
        let snapshot = SessionSnapshot()

        #expect(snapshot.phase == .idle)
        #expect(!snapshot.isRunning)
    }

    @Test("Ein Ereignis verändert den alten Wert nicht")
    func applyingLeavesTheOriginalUntouched() {
        let before = SessionSnapshot.started(.stream)

        let after = before.applying(.state(.streaming))

        #expect(before.phase == .running(.starting))
        #expect(after.phase == .running(.streaming))
    }

    @Test("Normaler Lauf endet als beendet")
    func normalRun() {
        let snapshot = run([.state(.deploying), .state(.startingStream), .picture(picture), .state(.streaming),
                            .stats(stats), .state(.stopping), .state(.stopped), .exit(code: 0)])

        #expect(snapshot.phase == .finished)
    }

    @Test("Während des Streams sind Zahlen und Bildinfo sichtbar")
    func streamingShowsNumbers() {
        let snapshot = run([.picture(picture), .state(.streaming), .stats(stats)])

        #expect(snapshot.isStreaming)
        #expect(snapshot.stats == stats)
        #expect(snapshot.picture == picture)
    }

    @Test("Nach Verbindungsverlust verschwinden die alten Zahlen")
    func reconnectClearsNumbers() {
        let snapshot = run([.picture(picture), .state(.streaming), .stats(stats), .state(.reconnecting)])

        #expect(snapshot.stats == nil)
        #expect(snapshot.picture == nil)
    }

    @Test("Ein Fehler gilt erst nach dem Aufräumen als Endzustand")
    func errorWaitsForExit() {
        let failing = run([.state(.deploying), .error(code: "deploy_failed", text: "push failed"),
                           .state(.stopping)])
        let ended = failing.applying(.exit(code: 1))

        #expect(failing.isStopping)
        #expect(ended.phase == .failed(SessionProblem(code: "deploy_failed", text: "push failed")))
    }

    @Test("Absturz ohne Fehlermeldung wird trotzdem als Problem gezeigt")
    func crashWithoutErrorEvent() {
        let snapshot = run([.state(.streaming)]).ended(exitCode: 9)

        guard case .failed(let problem) = snapshot.phase else {
            Issue.record("erwartet: failed, war: \(snapshot.phase)")
            return
        }
        #expect(problem.code == "internal")
    }

    @Test("Das Prozessende nach einem exit-Ereignis ändert nichts mehr")
    func processEndAfterExitEvent() {
        let finished = run([.exit(code: 0)])
        let failed = run([.error(code: "adb_missing", text: "x"), .exit(code: 1)])

        #expect(finished.ended(exitCode: 0) == finished)
        #expect(failed.ended(exitCode: 1) == failed)
    }

    @Test("Geräteinfo bleibt über Zustandswechsel erhalten")
    func deviceIsKept() {
        let device = DeviceInfo(model: "DJI Goggles 3", firmware: "01.00.1400")

        let snapshot = run([.device(device), .state(.deploying), .state(.streaming)])

        #expect(snapshot.device == device)
    }

    @Test("Protokollzeilen haben fortlaufende IDs, auch unbekannte Zeilen landen dort")
    func logLines() {
        let snapshot = run([.log(.info, "eins"), .unparsed("Traceback"), .log(.warn, "drei")])

        #expect(snapshot.log.map(\.text) == ["eins", "Traceback", "drei"])
        #expect(snapshot.log.map(\.id) == [0, 1, 2])
        #expect(snapshot.log.last?.level == .warn)
    }

    @Test("Das Protokoll wächst nicht unbegrenzt und die IDs bleiben eindeutig")
    func logIsCapped() {
        let events = (0..<(SessionSnapshot.maxLogLines + 50)).map { BackendEvent.log(.info, "Zeile \($0)") }

        let snapshot = run(events)

        #expect(snapshot.log.count == SessionSnapshot.maxLogLines)
        #expect(snapshot.log.first?.text == "Zeile 50")
        #expect(Set(snapshot.log.map(\.id)).count == SessionSnapshot.maxLogLines)
    }

    @Test("Stoppen ist möglich, solange die Brille noch nicht zurückgesetzt wird",
          arguments: [BackendState.starting, .waitingUSB, .deploying, .streaming, .reconnecting])
    func stopIsOfferedWhileInterruptible(state: BackendState) {
        #expect(run([.state(state)]).canStop)
    }

    @Test("Kein Stoppen beim Zurücksetzen, beim Entfernen und ohne Lauf",
          arguments: [BackendState.stopping, .uninstalling])
    func stopIsNotOfferedDuringCleanup(state: BackendState) {
        #expect(!run([.state(state)]).canStop)
        #expect(!SessionSnapshot().canStop)
    }

    @Test("Ein neuer Lauf beginnt ohne Reste des alten")
    func newRunIsClean() {
        _ = run([.log(.info, "alt"), .error(code: "internal", text: "x"), .exit(code: 1)])

        let fresh = SessionSnapshot.started(.uninstall)

        #expect(fresh.log.isEmpty)
        #expect(fresh.pendingProblem == nil)
        #expect(fresh.kind == .uninstall)
    }
}
