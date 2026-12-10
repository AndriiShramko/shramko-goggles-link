import Foundation
import Testing

@testable import GogglesLinkCore

@Suite("Backend-Ereignisse")
struct BackendEventTests {
    @Test("Jeder Zustand des Backends wird erkannt",
          arguments: ["starting", "waiting_usb", "usb_busy", "goggles_silent", "enabling_service", "waiting_adb", "deploying",
                      "starting_stream", "streaming", "reconnecting", "stopping", "stopped", "uninstalling",
                      "done"])
    func parsesEveryState(raw: String) {
        let event = BackendEvent.parse(line: #"{"v":1,"event":"state","state":"\#(raw)","detail":null}"#)

        #expect(event == .state(BackendState(rawValue: raw)!))
    }

    @Test("Die Zustandsliste deckt sich mit dem Python-Backend")
    func stateListMatchesBackend() {
        #expect(BackendState.allCases.count == 14)
    }

    @Test("Statistik-Zeile liefert die Zahlen")
    func parsesStats() {
        let line = #"{"v":1,"event":"stats","text":"x","send_fps":99.8,"lat_p50_ms":11.2,"lat_p95_ms":14.9,"shown_fps":98.7}"#

        #expect(BackendEvent.parse(line: line)
            == .stats(StreamStats(sendFPS: 99.8, shownFPS: 98.7, latencyP50ms: 11.2, latencyP95ms: 14.9)))
    }

    @Test("Bild-Ereignis nennt Aufnahme, Encoder und Bildrate")
    func parsesPicture() {
        let line = #"{"v":1,"event":"picture","capture":"avfoundation","encoder":"h264_videotoolbox","fps":100,"shown":42}"#

        #expect(BackendEvent.parse(line: line)
            == .picture(PictureInfo(capture: "avfoundation", encoder: "h264_videotoolbox", fps: 100)))
    }

    @Test("Geräte-Ereignis mit und ohne Brille")
    func parsesDevice() {
        let found = BackendEvent.parse(line: #"{"v":1,"event":"device","model":"DJI Goggles 3","firmware":"01.00.1400"}"#)
        let absent = BackendEvent.parse(line: #"{"v":1,"event":"device","connected":false}"#)

        #expect(found == .device(DeviceInfo(model: "DJI Goggles 3", firmware: "01.00.1400")))
        #expect(absent == .device(DeviceInfo(connected: false, model: nil, firmware: nil)))
    }

    @Test("Fehler, Protokollzeile und Ende")
    func parsesErrorLogExit() {
        #expect(BackendEvent.parse(line: #"{"v":1,"event":"error","code":"adb_missing","text":"adb not found"}"#)
            == .error(code: "adb_missing", text: "adb not found"))
        #expect(BackendEvent.parse(line: #"{"v":1,"event":"log","level":"warn","text":"Achtung – heiß"}"#)
            == .log(.warn, "Achtung – heiß"))
        #expect(BackendEvent.parse(line: #"{"v":1,"event":"exit","code":3}"#) == .exit(code: 3))
    }

    @Test("Unbekanntes wird nie ausgeführt, nur angezeigt",
          arguments: [
              "Traceback (most recent call last):",
              #"{"v":2,"event":"state","state":"streaming"}"#,
              #"{"v":1,"event":"state","state":"flying"}"#,
              #"{"v":1,"event":"launch_missiles"}"#,
              #"{"v":1,"event":"exit","code":true}"#,
              #"{"v":1,"event":"stats","send_fps":"fast"}"#,
              "",
          ])
    func unknownLinesStayText(line: String) {
        #expect(BackendEvent.parse(line: line) == .unparsed(line))
    }
}

@Suite("Zeilenpuffer")
struct LineBufferTests {
    @Test("Ganze Zeilen kommen sofort heraus")
    func completeLines() {
        let (lines, buffer) = LineBuffer().appending(Data("a\nb\n".utf8))

        #expect(lines == ["a", "b"])
        #expect(buffer.remainder == nil)
    }

    @Test("Eine geteilte Zeile wartet auf ihr Ende")
    func splitLine() {
        let (first, afterFirst) = LineBuffer().appending(Data(#"{"v":1,"ev"#.utf8))
        let (second, afterSecond) = afterFirst.appending(Data("ent\":\"x\"}\nnext".utf8))

        #expect(first.isEmpty)
        #expect(second == [#"{"v":1,"event":"x"}"#])
        #expect(afterSecond.remainder == "next")
    }

    @Test("Ein mitten im Umlaut geteilter Block wird korrekt zusammengesetzt")
    func splitInsideCharacter() {
        let bytes = Array("für\n".utf8)
        let (first, buffer) = LineBuffer().appending(Data(bytes[..<2]))
        let (second, _) = buffer.appending(Data(bytes[2...]))

        #expect(first.isEmpty)
        #expect(second == ["für"])
    }

    @Test("Eine endlose Zeile füllt den Speicher nicht")
    func oversizedLineIsDropped() {
        let (lines, buffer) = LineBuffer().appending(Data(count: LineBuffer.maxPendingBytes + 1))

        #expect(lines.isEmpty)
        #expect(buffer.remainder == nil)
    }
}
