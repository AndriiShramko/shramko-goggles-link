import Foundation

// The app-owned session contract. It stays when the Simulation adapter is replaced by the
// combined backend adapter (see INTEGRATION.md).

enum CaptureSelection: Sendable, Equatable {
    case synthetic, display(UInt32), window(UInt32)
}

enum SessionLimit: Sendable, Equatable {
    case continuous, timed(Int), frames(Int)

    var duration: Int? {
        if case .timed(let seconds) = self { return seconds }
        return nil
    }

    func acceptsCompletion(sent: Int?) -> Bool {
        switch self {
        case .continuous: return false
        case .timed: return (sent ?? 0) > 0
        case .frames(let expected): return sent == expected
        }
    }
}

enum SessionLength: String, CaseIterable, Identifiable {
    case continuous = "Continuous", timed = "Timed", fixed = "Fixed frames"
    var id: Self { self }
}

enum RequestError: LocalizedError, Equatable {
    case frameRate, bitrate, duration, frameCount

    var errorDescription: String? {
        switch self {
        case .frameRate: return "Choose 60 or 100 FPS."
        case .bitrate: return "Enter a bitrate from 1 to 100 Mbit/s."
        case .duration: return "Enter a duration from 1 to 300 seconds."
        case .frameCount: return "Enter a frame count from 1 to 30,000."
        }
    }
}

struct SessionRequest: Sendable, Equatable {
    static let frameRates = [60, 100]
    static let bitrates = 1...100
    static let durations = 1...300
    static let frameCounts = 1...30_000

    let capture: CaptureSelection
    let limit: SessionLimit
    let fps: Int
    let bitrate: Int

    init(capture: CaptureSelection, limit: SessionLimit, fps: Int, bitrate: Int) {
        self.capture = capture
        self.limit = limit
        self.fps = fps
        self.bitrate = bitrate
    }

    /// Validate the form's text fields into a typed request. Only the field for the chosen length is read.
    init(capture: CaptureSelection, length: SessionLength, fps: Int,
         bitrate: String, duration: String, frameCount: String) throws {
        func number(_ text: String, in range: ClosedRange<Int>, else error: RequestError) throws -> Int {
            guard let value = Int(text.trimmingCharacters(in: .whitespaces)), range.contains(value) else { throw error }
            return value
        }
        guard Self.frameRates.contains(fps) else { throw RequestError.frameRate }
        let rate = try number(bitrate, in: Self.bitrates, else: .bitrate)
        let limit: SessionLimit
        switch length {
        case .continuous: limit = .continuous
        case .timed: limit = .timed(try number(duration, in: Self.durations, else: .duration))
        case .fixed: limit = .frames(try number(frameCount, in: Self.frameCounts, else: .frameCount))
        }
        self.init(capture: capture, limit: limit, fps: fps, bitrate: rate)
    }
}

/// Translates a typed request into one supervised process that emits `BackendEvent` records.
protocol SessionBackend: Sendable {
    func command(for request: SessionRequest, in directory: URL) throws -> BackendCommand
}
