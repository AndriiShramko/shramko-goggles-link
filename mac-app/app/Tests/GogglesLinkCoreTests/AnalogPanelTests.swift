import Foundation
import Testing
@testable import GogglesLinkCore

@Suite("The Analog FPV panel")
struct AnalogPanelTests {
    /// The Windows panel's texts of this repository: the app ships these (scripts/build_app.sh).
    private static let i18n = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
        .appendingPathComponent("../../../../gui/ui/i18n").standardizedFileURL

    private func push(state: String = "idle", row: String, primary: String? = nil, actions: [String] = [],
                      read: String = "null") -> String {
        let first = primary.map { "\"\($0)\"" } ?? "null"
        let list = actions.map { "\"\($0)\"" }.joined(separator: ",")
        return #"{"v":1,"event":"analog","kind":"analog","snapshot":{"state":"\#(state)","still_working":false,"# +
            #""row":{"row":"\#(row)","primary":\#(first),"actions":[\#(list)],"banner":null,"try_only":false,"# +
            #""params":{"new":"0.6.0","needs":["root_adb","x"]}},"goggles":"Goggles3-A","read":\#(read)}}"#
    }

    private func state(_ lines: String...) -> AnalogPanelState {
        var state = AnalogPanelState()
        lines.forEach { state.apply(AnalogMessage.parse(line: $0)) }
        return state
    }

    private func object(_ line: String) throws -> [String: Any] {
        try #require(try JSONSerialization.jsonObject(with: Data(line.utf8)) as? [String: Any])
    }

    @Test("The pushed snapshot gives the row and its buttons, primary first")
    func readsTheSnapshot() throws {
        let panel = state(push(row: "ready", primary: "check", actions: ["start", "install"]))
        let snapshot = try #require(panel.snapshot)

        #expect(snapshot.row == "ready")
        #expect(snapshot.goggles == "Goggles3-A")
        #expect(snapshot.params["needs"] == "root_adb, x")
        #expect(panel.verbs == [.check, .start, .install])
        #expect(panel.consentBoxes == ["analog.try_consent", "analog.keep_consent"])
    }

    @Test("What only the Windows window has is not offered")
    func windowOnlyActionsAreLeftOut() {
        let panel = state(push(row: "installed", actions: ["report", "tell_firmware", "stop_pc_screen", "remove"]))
        #expect(panel.verbs == [.remove])
        #expect(AnalogPanelState().verbs == [.check])
    }

    @Test("Try, Keep and On go out only with their box ticked; Check, Remove and Off need none")
    func consentGate() {
        var panel = state(push(row: "ready", actions: ["start", "install", "boot_on", "boot_off", "remove"]))

        #expect(!panel.canPress(.start))
        #expect(!panel.canPress(.install))
        #expect(!panel.canPress(.bootOn))
        #expect(panel.canPress(.check) && panel.canPress(.remove) && panel.canPress(.bootOff))
        panel.tryConsent = true
        #expect(panel.canPress(.start) && !panel.canPress(.install))
        panel.keepConsent = true
        #expect(panel.canPress(.install) && panel.canPress(.bootOn) && panel.canPress(.update))
    }

    @Test("A consent does not carry over to another row")
    func consentResetsWithTheRow() {
        var panel = state(push(row: "ready", actions: ["start"]))
        panel.tryConsent = true
        panel.apply(AnalogMessage.parse(line: push(row: "ready", actions: ["start"])))
        #expect(panel.tryConsent)
        panel.apply(AnalogMessage.parse(line: push(row: "running", actions: ["stop"])))
        #expect(!panel.tryConsent)
    }

    @Test("While a step runs or an answer is awaited only Stop and Cancel go out")
    func busyAllowsOnlyStop() {
        var panel = state(push(state: "writing", row: "run_live", actions: ["stop", "remove"]))
        #expect(panel.canPress(.stop) && panel.canPress(.cancel))
        #expect(!panel.canPress(.remove) && !panel.canPress(.check))
        panel = state(push(row: "ready", actions: ["remove"]))
        panel.waiting = true
        #expect(!panel.canPress(.remove) && panel.canPress(.stop))
    }

    @Test("The requests are the Windows page's calls of AnalogApi")
    func requests() throws {
        let start = try object(AnalogVerb.start.request(id: 7, consent: false))
        #expect(start["call"] as? String == "start" && start["id"] as? Int == 7)
        let startArgs = try #require(start["args"] as? [String: Any])
        #expect(startArgs["consent"] as? Bool == false && startArgs["version"] is NSNull)

        let on = try #require(try object(AnalogVerb.bootOn.request(id: 1, consent: true))["args"] as? [String: Any])
        #expect(on["on"] as? Bool == true && on["consent"] as? Bool == true)
        let off = try #require(try object(AnalogVerb.bootOff.request(id: 2, consent: true))["args"] as? [String: Any])
        #expect(off["on"] as? Bool == false && off["consent"] as? Bool == false)

        #expect(try object(AnalogVerb.retry.request(id: 3, consent: false))["call"] as? String == "open")
        let usbOff = try #require(try object(AnalogVerb.usbOff.request(id: 4, consent: true))["args"] as? [String: Any])
        #expect(usbOff.isEmpty)
        #expect(try object(AnalogRequest.snapshot(id: 5))["call"] as? String == "snapshot")
    }

    @Test("A refusal shows its code; the helper's error is kept")
    func refusals() {
        var panel = state(push(row: "ready", actions: ["install"]))
        panel.waiting = true
        panel.apply(AnalogMessage.parse(line: #"{"v":1,"event":"analog_reply","id":3,"result":{"ok":false,"code":"consent"}}"#))
        #expect(!panel.waiting && panel.lastCode == "consent" && panel.snapshot?.row == "ready")
        panel.apply(AnalogMessage.parse(line: #"{"v":1,"event":"error","code":"second_copy","text":"already running"}"#))
        #expect(panel.helperError == "already running")
        #expect(AnalogMessage.parse(line: #"{"v":1,"event":"log","level":"info","text":"x"}"#) == .other)
        #expect(AnalogMessage.parse(line: "Traceback (most recent call last):") == .other)
    }

    @Test("A refusal shows the program's own sentence where its text has {text}; no {name} stays raw")
    func refusalText() throws {
        let reply = #"{"v":1,"event":"analog_reply","id":5,"result":{"ok":false,"code":"refused","state":"error","# +
            #""last":{"verb":"start","outcome":"refused","code":"refused","text":"adb does not run"},"# +
            #""row":{"row":"ready","primary":"check","actions":["start"]}}}"#
        var panel = state(push(row: "ready", actions: ["start"]))
        panel.apply(AnalogMessage.parse(line: reply))
        #expect(panel.lastCode == "refused" && panel.lastText == "adb does not run")

        let english = try #require(AnalogTexts.load(folder: Self.i18n, language: "en"))
        let german = try #require(AnalogTexts.load(folder: Self.i18n, language: "de"))
        for shown in [panel.codeText(english), panel.codeText(german)] {
            #expect(shown.contains("adb does not run") && !shown.contains("{"))
        }
        // every refusal text of English and German, the two languages the Mac panel shows: no {name} stays raw
        for language in ["en", "de"] {
            let data = try Data(contentsOf: Self.i18n.appendingPathComponent("\(language).json"))
            let texts = try #require(AnalogTexts.load(folder: Self.i18n, language: language))
            for key in (try #require(AnalogTexts.parse(data))).keys.filter({ $0.hasPrefix("analog.code.") }) {
                #expect(!texts.text(key, ["text": "said", "code": "spawn"]).contains("{"), "\(language) \(key)")
            }
        }
        panel.apply(AnalogMessage.parse(line: #"{"v":1,"event":"analog_reply","id":6,"result":{"ok":false,"code":"consent"}}"#))
        #expect(panel.lastCode == "consent" && panel.lastText.isEmpty && !panel.codeText(english).contains("{"))
        panel.apply(AnalogMessage.parse(line: #"{"v":1,"event":"analog_reply","id":7,"result":{"ok":true,"state":"idle","row":{"row":"ready","primary":"check","actions":[]}}}"#))
        #expect(panel.lastCode == nil && panel.lastText.isEmpty && panel.codeText(english).isEmpty)
    }

    @Test("N3 or Goggles 2 from the channel's models: the model note and what Keep writes")
    func modelRead() throws {
        let read = #"{"model":{"name":"DJI Goggles N3"},"main":{"version":"0.6.0","writes":["/data/analog/run"]}}"#
        let snapshot = try #require(state(push(row: "ready", actions: ["install"], read: read)).snapshot)
        #expect(snapshot.modelName == "DJI Goggles N3")
        #expect(snapshot.mainVersion == "0.6.0" && snapshot.mainWrites == ["/data/analog/run"])
    }

    @Test("The shipped texts have every button and both consent texts, in English and German")
    func shippedTexts() throws {
        let english = try #require(AnalogTexts.load(folder: Self.i18n, language: "en"))
        let german = try #require(AnalogTexts.load(folder: Self.i18n, language: "de"))
        for verb in AnalogVerb.allCases {
            #expect(english.has(verb.buttonKey), "\(verb.buttonKey)")
        }
        for key in ["analog.try_consent", "analog.keep_consent", "analog.model_note", "analog.row.none"] {
            #expect(english.has(key), "\(key)")
            #expect(german.text(key) != english.text(key), "\(key) is not German")
        }
        #expect(english.text("analog.btn.update", ["new": "0.6.0"]) == "Update to 0.6.0")
        #expect(english.text("analog.no_such_key") == "analog.no_such_key")
    }
}
