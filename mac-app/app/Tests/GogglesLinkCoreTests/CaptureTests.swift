import Foundation
import Testing
@testable import GogglesLinkCore

@Suite("Capture helper: command line")
struct CaptureOptionsTests {
    private static let stream = ["stream", "--display", "1", "--fps", "100", "--mbit", "40",
                                 "--keyframe-seconds", "1", "--picture", "fill", "--zoom", "1.5",
                                 "--pan-x", "0.25", "--pan-y", "1"]

    @Test("The backend's command line is understood")
    func parsesTheBackendsCommandLine() throws {
        let options = try CaptureOptions(arguments: Self.stream)

        #expect(options.target == .display(1))
        #expect(options.framesPerSecond == 100)
        #expect(options.megabits == 40)
        #expect(options.keyframeSeconds == 1)
        #expect(options.frameLimit == 0)
        #expect(!options.discardsOutput)
        #expect(options.framing.picture == .fill)
        #expect(options.framing.zoom == 1.5)
        #expect(options.framing.panX == 0.25)
        #expect(options.framing.panY == 1)
    }

    @Test("A probe asks for a few frames and no output")
    func parsesAProbe() throws {
        let options = try CaptureOptions(arguments: ["stream", "--window", "4711", "--fps", "50", "--mbit", "20",
                                                     "--frames", "6", "--discard"])

        #expect(options.target == .window(4711))
        #expect(options.frameLimit == 6)
        #expect(options.discardsOutput)
        #expect(options.framing.picture == .fit)
    }

    @Test("Bad command lines are refused", arguments: [
        [],
        ["record", "--display", "0", "--fps", "50", "--mbit", "40"],
        ["stream", "--fps", "50", "--mbit", "40"],
        ["stream", "--display", "0", "--window", "7", "--fps", "50", "--mbit", "40"],
        ["stream", "--display", "-1", "--fps", "50", "--mbit", "40"],
        ["stream", "--window", "0", "--fps", "50", "--mbit", "40"],
        ["stream", "--display", "0", "--mbit", "40"],
        ["stream", "--display", "0", "--fps", "0", "--mbit", "40"],
        ["stream", "--display", "0", "--fps", "50", "--mbit", "4000"],
        ["stream", "--display", "0", "--fps", "50", "--mbit", "40", "--picture", "stretch"],
        ["stream", "--display", "0", "--fps", "50", "--mbit", "40", "--zoom", "9"],
        ["stream", "--display", "0", "--fps", "50", "--mbit", "40", "--pan-x", "nan"],
        ["stream", "--display", "0", "--fps", "50", "--mbit", "40", "--verbose"],
        ["stream", "--display", "0", "--fps", "50", "--mbit"],
    ])
    func refusesBadCommandLines(arguments: [String]) {
        #expect(throws: CaptureOptions.ParseError.self) {
            try CaptureOptions(arguments: arguments)
        }
    }
}

@Suite("Capture helper: what the app asks the backend for")
struct CaptureArgumentsTests {
    private static let helper = "/Applications/Goggles Link.app/Contents/MacOS/gl-capture"

    @Test("The helper's path goes to the backend, before the separator")
    func theHelperGoesToTheBackend() {
        let arguments = StreamSettings(displayIndex: 1).backendArguments(captureHelper: Self.helper)

        #expect(arguments == ["run", "--source", "desktop", "--capture-helper", Self.helper,
                              "--", "--display", "1"])
    }

    @Test("A window is a screen grab to the sender, with the window id for the backend")
    func aWindowIsNamedToTheBackend() {
        let settings = StreamSettings().with(windowID: 4711).with(picture: .fill)

        let arguments = settings.backendArguments(captureHelper: Self.helper)

        #expect(settings.source == .window)
        #expect(arguments == ["run", "--source", "desktop", "--capture-helper", Self.helper, "--window", "4711",
                              "--picture", "fill", "--pan-x", "0.500", "--pan-y", "0.500", "--"])
    }

    @Test("Without a helper nothing about it is passed")
    func withoutAHelperNothingIsPassed() {
        #expect(StreamSettings().backendArguments(captureHelper: nil) == StreamSettings().backendArguments)
        #expect(!StreamSettings().backendArguments.contains("--capture-helper"))
    }

    @Test("The frame rate wish is only passed where the helper can honour it")
    func theFrameRateWishNeedsTheHelper() {
        let wished = StreamSettings(showsFrameRate: true)

        #expect(wished.backendArguments(captureHelper: Self.helper).contains("--show-fps"))
        #expect(!wished.backendArguments(captureHelper: nil).contains("--show-fps"))
        #expect(!wished.with(source: .test).backendArguments(captureHelper: Self.helper).contains("--show-fps"))
        #expect(!StreamSettings().backendArguments(captureHelper: Self.helper).contains("--show-fps"))
    }

    @Test("The helper understands the frame rate wish")
    func theHelperUnderstandsTheWish() throws {
        let plain = ["stream", "--display", "0", "--fps", "50", "--mbit", "40"]

        #expect(try CaptureOptions(arguments: plain + ["--show-fps"]).showsFrameRate)
        #expect(try !CaptureOptions(arguments: plain).showsFrameRate)
    }

    @Test("A stored window id survives saving and loading")
    func aWindowIdSurvivesStorage() throws {
        let settings = StreamSettings().with(windowID: 99)

        let loaded = try JSONDecoder().decode(StreamSettings.self, from: JSONEncoder().encode(settings))

        #expect(loaded == settings)
    }
}

@Suite("Capture helper: frame rate in the picture")
struct FrameStampTests {
    private static let width = 320
    private static let height = 120

    /// Draws into a grey picture and returns its planes.
    private func stamped(_ text: String, width: Int = width, height: Int = height) -> (luma: [UInt8], chroma: [UInt8]) {
        var luma = [UInt8](repeating: 100, count: width * height)
        var chroma = [UInt8](repeating: 60, count: width * (height / 2))
        luma.withUnsafeMutableBufferPointer { lumaBytes in
            chroma.withUnsafeMutableBufferPointer { chromaBytes in
                guard let lumaStart = lumaBytes.baseAddress, let chromaStart = chromaBytes.baseAddress else { return }
                FrameStamp.draw(text,
                                luma: .init(bytes: lumaStart, bytesPerRow: width, rows: height),
                                chroma: .init(bytes: chromaStart, bytesPerRow: width, rows: height / 2))
            }
        }
        return (luma, chroma)
    }

    @Test("The field is black with white letters, the rest of the picture untouched")
    func theFieldIsBlackWithWhiteLetters() {
        let (luma, _) = stamped("100 FPS")
        let field = FrameStamp.fieldSize(for: "100 FPS")
        let inside = (FrameStamp.margin + 1) * Self.width + FrameStamp.margin + 1

        #expect(luma[inside] == 16)
        #expect(luma.contains(235))
        #expect(luma[0] == 100)
        #expect(luma[(FrameStamp.margin + field.height) * Self.width + FrameStamp.margin] == 100)
        #expect(luma[FrameStamp.margin * Self.width + FrameStamp.margin + field.width] == 100)
    }

    @Test("The first letter is drawn dot by dot")
    func theFirstLetterIsDrawnDotByDot() {
        let (luma, _) = stamped("1")
        let left = FrameStamp.margin + FrameStamp.padding
        let top = FrameStamp.margin + FrameStamp.padding
        func dot(column: Int, row: Int) -> UInt8 {
            luma[(top + row * FrameStamp.dot) * Self.width + left + column * FrameStamp.dot]
        }

        #expect(dot(column: 2, row: 0) == 235)      // the stem of "1"
        #expect(dot(column: 0, row: 0) == 16)
        #expect(dot(column: 1, row: 6) == 235)      // its foot
        #expect(dot(column: 0, row: 6) == 16)
    }

    @Test("The colour under the field becomes neutral")
    func theColourUnderTheFieldBecomesNeutral() {
        let (_, chroma) = stamped("50 FPS")

        #expect(chroma[(FrameStamp.margin / 2 + 1) * Self.width + FrameStamp.margin + 2] == 128)
        #expect(chroma[0] == 60)
    }

    @Test("A picture too small for the field is left alone")
    func aTooSmallPictureIsLeftAlone() {
        let (luma, chroma) = stamped("100 FPS", width: 64, height: 32)

        #expect(luma.allSatisfy { $0 == 100 })
        #expect(chroma.allSatisfy { $0 == 60 })
    }

    @Test("Unknown letters stay blank instead of crashing")
    func unknownLettersStayBlank() {
        let (luma, _) = stamped("ÄÖ")

        #expect(!luma.contains(235))
        #expect(luma.contains(16))
    }
}

@Suite("Capture helper: where the picture lands")
struct PlacementTests {
    @Test("A 16:9 part fills the goggles' picture")
    func aSixteenByNinePartFillsThePicture() {
        let frame = PictureFrame(screen: .init(width: 3440, height: 1440), settings: StreamSettings(picture: .fill))

        #expect(frame.placement == .init(x: 0, y: 0, width: 1920, height: 1080))
    }

    @Test("A wide screen shown whole gets bars above and below")
    func aWideScreenGetsBarsAboveAndBelow() {
        let frame = PictureFrame(screen: .init(width: 3840, height: 1080), settings: StreamSettings())

        #expect(frame.placement == .init(x: 0, y: 270, width: 1920, height: 540))
    }

    @Test("A tall screen shown whole gets bars left and right")
    func aTallScreenGetsBarsLeftAndRight() {
        let frame = PictureFrame(screen: .init(width: 1080, height: 1080), settings: StreamSettings())

        #expect(frame.placement == .init(x: 420, y: 0, width: 1080, height: 1080))
    }
}

@Suite("Capture helper: Annex-B stream")
struct AnnexBTests {
    private static let sps = Data([0x67, 0x64, 0x00])
    private static let pps = Data([0x68, 0xEE])
    private static let idr = Data([0x65, 0x88, 0x84])
    private static let slice = Data([0x41, 0x9A])

    private func prefixed(_ units: [Data], lengthSize: Int = 4) -> Data {
        units.reduce(into: Data()) { data, unit in
            let length = (0..<lengthSize).reversed().map { UInt8(truncatingIfNeeded: unit.count >> ($0 * 8)) }
            data.append(contentsOf: length)
            data.append(unit)
        }
    }

    @Test("A picture gets a delimiter and a start code")
    func aPictureGetsADelimiterAndAStartCode() throws {
        let stream = try AnnexB.accessUnit(lengthPrefixed: prefixed([Self.slice]), lengthSize: 4, parameterSets: [])

        #expect(stream == AnnexB.accessUnitDelimiter + AnnexB.startCode + Self.slice)
    }

    @Test("A key frame carries the parameter sets in front")
    func aKeyFrameCarriesTheParameterSets() throws {
        let stream = try AnnexB.accessUnit(lengthPrefixed: prefixed([Self.idr]), lengthSize: 4,
                                           parameterSets: [Self.sps, Self.pps])

        #expect(stream == AnnexB.accessUnitDelimiter + AnnexB.startCode + Self.sps
                + AnnexB.startCode + Self.pps + AnnexB.startCode + Self.idr)
    }

    @Test("The encoder's own delimiter is not doubled")
    func theEncodersDelimiterIsNotDoubled() throws {
        let own = Data([0x09, 0x10])

        let stream = try AnnexB.accessUnit(lengthPrefixed: prefixed([own, Self.slice]), lengthSize: 4,
                                           parameterSets: [])

        #expect(stream == AnnexB.accessUnitDelimiter + AnnexB.startCode + Self.slice)
    }

    @Test("Shorter length fields are read too")
    func shorterLengthFieldsAreRead() throws {
        let stream = try AnnexB.accessUnit(lengthPrefixed: prefixed([Self.idr, Self.slice], lengthSize: 2),
                                           lengthSize: 2, parameterSets: [])

        #expect(stream == AnnexB.accessUnitDelimiter + AnnexB.startCode + Self.idr + AnnexB.startCode + Self.slice)
    }

    @Test("Cut-off data is an error, not a crash")
    func cutOffDataIsAnError() {
        let whole = prefixed([Self.idr])

        #expect(throws: AnnexB.ConversionError.truncated) {
            try AnnexB.accessUnit(lengthPrefixed: whole.dropLast(), lengthSize: 4, parameterSets: [])
        }
        #expect(throws: AnnexB.ConversionError.truncated) {
            try AnnexB.accessUnit(lengthPrefixed: Data([0, 0]), lengthSize: 4, parameterSets: [])
        }
    }

    @Test("An impossible length size is refused")
    func anImpossibleLengthSizeIsRefused() {
        #expect(throws: AnnexB.ConversionError.unsupportedLengthSize(8)) {
            try AnnexB.accessUnit(lengthPrefixed: Data(), lengthSize: 8, parameterSets: [])
        }
    }
}
