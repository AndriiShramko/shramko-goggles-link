import CoreGraphics
import CoreMedia
import Foundation
import GogglesLinkCore
import ScreenCaptureKit

/// Grabs a screen or a window with ScreenCaptureKit, already cut and scaled to the goggles'
/// 1920x1080, and hands every picture to the encoder.
///
/// ScreenCaptureKit only delivers a picture when the screen changed. The sender expects a steady
/// rate, so a timer sends the last picture again whenever a frame period passed without a new one.
/// A window that is minimised or hidden gives no pictures at all: then the goggles get black, because
/// a pilot would take the last picture for a live one (`PictureHold`).
final class ScreenSource: NSObject, SCStreamOutput, SCStreamDelegate, @unchecked Sendable {
    private static let queueDepth = 5
    /// How often the captured window is looked up in the system's window list.
    private static let windowPoll = 0.5
    /// That many looks in a row without the window, and it counts as closed.
    private static let missesUntilClosed = 2

    private let queue = DispatchQueue(label: "app.goggleslink.capture.frames", qos: .userInteractive)
    private let encoder: Encoder
    private let framesPerSecond: Int
    private let showsFrameRate: Bool
    private let windowID: UInt32?
    // Touched on `queue` only:
    private var pace: CapturePace
    private var latest: CVPixelBuffer?
    private var gotNewPicture = false
    private var sentThisSecond = 0
    private var sentLastSecond = 0
    private var secondBegan = CMTime.zero
    private var lastNewAt = ScreenSource.now()
    private var isWindowAway = false
    private var windowMisses = 0
    private lazy var black = Self.blackPicture()
    // Kept alive for the life of the process:
    private var stream: SCStream?
    private var timer: DispatchSourceTimer?
    private var watch: DispatchSourceTimer?

    init(encoder: Encoder, options: CaptureOptions) {
        self.encoder = encoder
        self.framesPerSecond = options.framesPerSecond
        self.pace = CapturePace(framesPerSecond: options.framesPerSecond)
        self.showsFrameRate = options.showsFrameRate
        if case .window(let id) = options.target {
            self.windowID = id
        } else {
            self.windowID = nil
        }
    }

    func start(_ options: CaptureOptions) async throws {
        let (filter, size) = try await Self.content(for: options.target)
        let frame = PictureFrame(screen: size, settings: options.framing)
        let stream = SCStream(filter: filter, configuration: Self.configuration(frame, framesPerSecond), delegate: self)
        try stream.addStreamOutput(self, type: .screen, sampleHandlerQueue: queue)
        do {
            try await stream.startCapture()
        } catch {
            throw CaptureFailure.noAccess(error.localizedDescription)
        }
        self.stream = stream
        if let windowID {
            startWatching(windowID)
        }
        startRepeating()
    }

    // MARK: - ScreenCaptureKit

    func stream(_ stream: SCStream, didOutputSampleBuffer sample: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .screen, sample.isValid, let picture = sample.imageBuffer else { return }
        latest = picture
        gotNewPicture = true
        lastNewAt = Self.now()
        // One over the asked rate is only kept: the next one, or the timer on a still screen, follows it.
        guard pace.takes(at: CMTimeGetSeconds(lastNewAt)) else { return }
        send(picture, stamped: showsFrameRate)
    }

    private func send(_ picture: CVPixelBuffer, stamped: Bool) {
        let time = Self.now()
        if CMTimeGetSeconds(time - secondBegan) >= 1 {
            sentLastSecond = sentThisSecond
            sentThisSecond = 0
            secondBegan = time
        }
        sentThisSecond += 1
        if stamped {
            Self.stamp("\(sentLastSecond) FPS", on: picture)
        }
        encoder.encode(picture, at: time)
    }

    /// Writes into the picture's own memory. A picture that cannot be opened for writing goes out
    /// without the text: the stream matters more than the number.
    private static func stamp(_ text: String, on picture: CVPixelBuffer) {
        guard CVPixelBufferGetPlaneCount(picture) == 2,
              CVPixelBufferLockBaseAddress(picture, []) == kCVReturnSuccess else { return }
        defer { CVPixelBufferUnlockBaseAddress(picture, []) }
        guard let luma = plane(0, of: picture) else { return }
        FrameStamp.draw(text, luma: luma, chroma: plane(1, of: picture))
    }

    private static func plane(_ index: Int, of picture: CVPixelBuffer) -> FrameStamp.Plane? {
        guard let start = CVPixelBufferGetBaseAddressOfPlane(picture, index) else { return nil }
        return .init(bytes: start.assumingMemoryBound(to: UInt8.self),
                     bytesPerRow: CVPixelBufferGetBytesPerRowOfPlane(picture, index),
                     rows: CVPixelBufferGetHeightOfPlane(picture, index))
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        if let windowID, WindowPresence.now(windowID) == .closed {
            Self.endWindowClosed()
        }
        Report.fail("gl-capture: the capture stopped: \(error.localizedDescription)", code: 1)
    }

    // MARK: - Steady rate

    private func startRepeating() {
        let timer = DispatchSource.makeTimerSource(queue: queue)
        let period = 1.0 / Double(framesPerSecond)
        timer.schedule(deadline: .now() + period, repeating: period, leeway: .milliseconds(1))
        timer.setEventHandler { [weak self] in self?.repeatIfStill() }
        timer.resume()
        self.timer = timer
    }

    private func repeatIfStill() {
        defer { gotNewPicture = false }
        guard !gotNewPicture else { return }
        let silence = CMTimeGetSeconds(Self.now() - lastNewAt)
        switch PictureHold.next(isWindowAway: isWindowAway, secondsWithoutNew: silence, hasPicture: latest != nil) {
        case .last:
            if let latest { send(latest, stamped: showsFrameRate) }
        case .black:
            if let black { send(black, stamped: false) }
        case .nothing:
            break
        }
    }

    // MARK: - The captured window

    private func startWatching(_ id: UInt32) {
        let timer = DispatchSource.makeTimerSource(queue: DispatchQueue(label: "app.goggleslink.capture.window",
                                                                        qos: .utility))
        timer.schedule(deadline: .now(), repeating: Self.windowPoll)
        timer.setEventHandler { [weak self] in
            let presence = WindowPresence.now(id)
            self?.queue.async { [weak self] in self?.note(presence) }
        }
        timer.resume()
        watch = timer
    }

    private func note(_ presence: WindowPresence) {
        isWindowAway = presence != .onScreen
        windowMisses = presence == .closed ? windowMisses + 1 : 0
        if windowMisses >= Self.missesUntilClosed {
            Self.endWindowClosed()
        }
    }

    private static func endWindowClosed() -> Never {
        Report.fail("gl-capture: \(CaptureOptions.windowClosed)", code: 1)
    }

    /// A black picture in the stream's own format (NV12, video range).
    private static func blackPicture() -> CVPixelBuffer? {
        let attributes: [String: Any] = [kCVPixelBufferIOSurfacePropertiesKey as String: [String: Any]()]
        var created: CVPixelBuffer?
        guard CVPixelBufferCreate(nil, Int(PictureFrame.gogglesSize.width), Int(PictureFrame.gogglesSize.height),
                                  kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange, attributes as CFDictionary,
                                  &created) == kCVReturnSuccess,
              let created, CVPixelBufferLockBaseAddress(created, []) == kCVReturnSuccess else { return nil }
        defer { CVPixelBufferUnlockBaseAddress(created, []) }
        for (index, value) in [(0, UInt8(16)), (1, UInt8(128))] {
            guard let area = plane(index, of: created) else { return nil }
            area.bytes.initialize(repeating: value, count: area.bytesPerRow * area.rows)
        }
        return created
    }

    private static func now() -> CMTime {
        CMClockGetTime(CMClockGetHostTimeClock())
    }

    // MARK: - What and how

    private static func configuration(_ frame: PictureFrame, _ framesPerSecond: Int) -> SCStreamConfiguration {
        let configuration = SCStreamConfiguration()
        configuration.width = Int(PictureFrame.gogglesSize.width)
        configuration.height = Int(PictureFrame.gogglesSize.height)
        configuration.minimumFrameInterval = CapturePace.captureInterval(framesPerSecond: framesPerSecond)
        configuration.pixelFormat = kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange
        configuration.showsCursor = true
        configuration.queueDepth = queueDepth
        configuration.scalesToFit = true
        configuration.backgroundColor = CGColor.black
        configuration.sourceRect = CGRect(x: frame.visible.x, y: frame.visible.y,
                                          width: frame.visible.width, height: frame.visible.height)
        configuration.destinationRect = CGRect(x: frame.placement.x, y: frame.placement.y,
                                               width: frame.placement.width, height: frame.placement.height)
        return configuration
    }

    /// The thing to capture and its size in points (the unit of `sourceRect`).
    private static func content(for target: CaptureOptions.Target) async throws -> (SCContentFilter, PictureFrame.Size) {
        let shareable: SCShareableContent
        do {
            shareable = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: false)
        } catch {
            throw CaptureFailure.noAccess(error.localizedDescription)
        }
        switch target {
        case .display(let index):
            guard let id = activeDisplays().dropFirst(index).first,
                  let display = shareable.displays.first(where: { $0.displayID == id }) else {
                throw CaptureFailure.targetMissing("screen \(index) is not connected")
            }
            return (SCContentFilter(display: display, excludingWindows: []),
                    .init(width: Double(display.width), height: Double(display.height)))
        case .window(let id):
            guard let window = shareable.windows.first(where: { $0.windowID == id }) else {
                throw CaptureFailure.windowClosed
            }
            return (SCContentFilter(desktopIndependentWindow: window),
                    .init(width: window.frame.width, height: window.frame.height))
        }
    }

    /// Displays in the order ffmpeg's AVFoundation grabber and the app number them.
    private static func activeDisplays() -> [CGDirectDisplayID] {
        let most: UInt32 = 16
        var ids = [CGDirectDisplayID](repeating: 0, count: Int(most))
        var count: UInt32 = 0
        guard CGGetActiveDisplayList(most, &ids, &count) == .success else { return [] }
        return Array(ids.prefix(Int(count)))
    }
}
