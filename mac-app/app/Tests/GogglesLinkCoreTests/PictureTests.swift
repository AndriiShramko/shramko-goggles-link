import Foundation
import Testing
@testable import GogglesLinkCore

@Suite("Bildausschnitt: Einstellungen")
struct PictureSettingsTests {
    @Test("Standard: ganzer Bildschirm, mittig, kein zusätzliches Argument")
    func defaults() {
        let settings = StreamSettings()

        #expect(settings.picture == .fit)
        #expect(settings.panX == 0.5 && settings.panY == 0.5)
        #expect(settings.backendArguments == ["run", "--source", "desktop", "--", "--display", "0"])
    }

    @Test("Brille füllen steht vor dem Trenner, damit es das Backend bekommt und nicht der Sender")
    func fillArguments() {
        let settings = StreamSettings(picture: .fill, panX: 0, panY: 0.75)

        #expect(settings.backendArguments == ["run", "--source", "desktop", "--picture", "fill",
                                              "--pan-x", "0.000", "--pan-y", "0.750",
                                              "--", "--display", "0"])
    }

    @Test("Eine Position ohne Zuschnitt wird trotzdem übergeben: das Backend entscheidet")
    func positionAlone() {
        let settings = StreamSettings(zoom: 2, panX: 1)

        #expect(settings.backendArguments.contains("--pan-x"))
        #expect(settings.backendArguments.contains("--zoom"))
    }

    @Test("Das Testbild hat keinen Ausschnitt")
    func testPatternHasNoPicture() {
        let settings = StreamSettings(source: .test, picture: .fill, panX: 0)

        #expect(settings.backendArguments == ["run", "--source", "test", "--"])
    }

    @Test("Positionen außerhalb des Bildschirms werden eingefangen",
          arguments: [(-3.0, 0.0), (7.0, 1.0), (Double.nan, 0.5), (0.25, 0.25)])
    func clamps(given: Double, expected: Double) {
        #expect(StreamSettings(panX: given, panY: given).panX == expected)
        #expect(StreamSettings(panX: given, panY: given).panY == expected)
    }

    @Test("Die Position wird unabhängig von der Sprache des Macs mit Punkt geschrieben")
    func decimalPoint() {
        #expect(StreamSettings(picture: .fill, panX: 0.125).backendArguments.contains("0.125"))
    }

    @Test("Speichern und Laden behält den Ausschnitt")
    func roundTrip() throws {
        let settings = StreamSettings(picture: .fill, panX: 0.2, panY: 0.9)

        let loaded = try JSONDecoder().decode(StreamSettings.self, from: JSONEncoder().encode(settings))

        #expect(loaded == settings)
    }

    @Test("Eine ältere Datei ohne Ausschnitt ergibt den Standard")
    func olderFile() throws {
        let stored = Data(#"{"source":"desktop","displayIndex":1,"zoom":1.5}"#.utf8)

        let loaded = try JSONDecoder().decode(StreamSettings.self, from: stored)

        #expect(loaded == StreamSettings(displayIndex: 1, zoom: 1.5))
    }

    @Test("Änderungen am Ausschnitt erzeugen neue Werte und lassen den Rest stehen")
    func copies() {
        let original = StreamSettings(displayIndex: 2, zoom: 1.5, megabits: 60)

        let changed = original.with(picture: .fill).with(panX: 0.1).with(panY: 0.9)

        #expect(original.picture == .fit)
        #expect(changed == StreamSettings(displayIndex: 2, zoom: 1.5, megabits: 60,
                                          picture: .fill, panX: 0.1, panY: 0.9))
    }
}

@Suite("Bildausschnitt: Geometrie")
struct PictureFrameTests {
    private let ultrawide = PictureFrame.Size(width: 3440, height: 1440)
    private let tolerance = 0.5

    private func close(_ a: Double, _ b: Double) -> Bool { abs(a - b) < tolerance }

    @Test("Einpassen zeigt den ganzen Bildschirm und Balken in der Brille")
    func fitShowsEverything() {
        let frame = PictureFrame(screen: ultrawide, settings: StreamSettings())

        #expect(frame.visible == PictureFrame.Rect(x: 0, y: 0, width: 3440, height: 1440))
        #expect(frame.hasBars)
        #expect(!frame.canMoveHorizontally && !frame.canMoveVertically)
    }

    @Test("Füllen schneidet aus dem Ultrawide ein mittiges 16:9-Stück")
    func fillOnUltrawide() {
        let frame = PictureFrame(screen: ultrawide, settings: StreamSettings(picture: .fill))

        #expect(close(frame.visible.width, 2560) && close(frame.visible.height, 1440))
        #expect(close(frame.visible.x, 440) && close(frame.visible.y, 0))
        #expect(!frame.hasBars)
        #expect(frame.canMoveHorizontally && !frame.canMoveVertically)
    }

    @Test("Die Position schiebt den Ausschnitt an den Rand", arguments: [(0.0, 0.0), (1.0, 880.0)])
    func position(panX: Double, expectedX: Double) {
        let frame = PictureFrame(screen: ultrawide, settings: StreamSettings(picture: .fill, panX: panX))

        #expect(close(frame.visible.x, expectedX))
    }

    @Test("Ein hoher Bildschirm wird oben und unten beschnitten")
    func fillOnTallScreen() {
        let frame = PictureFrame(screen: .init(width: 1600, height: 1200),
                                 settings: StreamSettings(picture: .fill, panY: 1))

        #expect(close(frame.visible.width, 1600) && close(frame.visible.height, 900))
        #expect(close(frame.visible.y, 300))
        #expect(frame.canMoveVertically && !frame.canMoveHorizontally)
    }

    @Test("Zoom verkleinert den Ausschnitt in beiden Richtungen")
    func zoom() {
        let fit = PictureFrame(screen: ultrawide, settings: StreamSettings(zoom: 2, panX: 0, panY: 1))
        let fill = PictureFrame(screen: ultrawide, settings: StreamSettings(zoom: 2, picture: .fill))

        #expect(fit.visible == PictureFrame.Rect(x: 0, y: 720, width: 1720, height: 720))
        #expect(close(fill.visible.width, 1280) && close(fill.visible.height, 720))
        #expect(fit.canMoveHorizontally && fit.canMoveVertically)
    }

    @Test("Ein 16:9-Bildschirm füllt die Brille in beiden Modi ohne Balken")
    func sameShape() {
        let screen = PictureFrame.Size(width: 2560, height: 1440)

        #expect(!PictureFrame(screen: screen, settings: StreamSettings()).hasBars)
        #expect(PictureFrame(screen: screen, settings: StreamSettings(picture: .fill)).visible
                == PictureFrame.Rect(x: 0, y: 0, width: 2560, height: 1440))
    }

    @Test("Ziehen in der Vorschau: der Ausschnitt folgt dem Zeiger bis an den Rand",
          arguments: [(1720.0, 0.5), (0.0, 0.0), (9999.0, 1.0), (1500.0, 0.25)])
    func dragging(pointerX: Double, expectedPanX: Double) {
        let frame = PictureFrame(screen: ultrawide, settings: StreamSettings(picture: .fill))

        let pan = frame.pan(forCentreAtX: pointerX, y: 100)

        #expect(abs(pan.x - expectedPanX) < 0.001)
        #expect(pan.y == 0.5, "ohne Spielraum bleibt die Richtung mittig")
    }

    @Test("Ein unbekannter Bildschirm zählt als 16:9")
    func unknownScreen() {
        let frame = PictureFrame(screen: .init(width: 0, height: 0), settings: StreamSettings(picture: .fill))

        #expect(frame.screen == PictureFrame.gogglesSize)
    }
}
