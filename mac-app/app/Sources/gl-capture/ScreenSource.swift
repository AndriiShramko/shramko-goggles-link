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
final class ScreenSource: NSObject, SCStreamOutput, SCStreamDelegate, @unchecked Sendable {
    private static let queueDepth = 5

    private let queue = DispatchQueue(label: "app.goggleslink.capture.frames", qos: .userInteractive)
    private let encoder: Encoder
    private let framesPerSecond: Int
    private let showsFrameRate: Bool
    // Touched on `queue` only:
    private var latest: CVPixelBuffer?
    private var gotNewPicture = false
    private var sentThisSecond = 0
    private var sentLastSecond = 0
    private var secondBegan = CMTime.zero
    // Kept alive for the life of the process:
    private var stream: SCStream?
    private var timer: DispatchSourceTimer?

    init(encoder: Encoder, framesPerSecond: Int, showsFrameRate: Bool) {
        self.encoder = encoder
        self.framesPerSecond = framesPerSecond
        self.showsFrameRate = showsFrameRate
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
        startRepeating()
    }

    // MARK: - ScreenCaptureKit

    func stream(_ stream: SCStream, didOutputSampleBuffer sample: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .screen, sample.isValid, let picture = sample.imageBuffer else { return }
        latest = picture
        gotNewPicture = true
        send(picture)
    }

    private func send(_ picture: CVPixelBuffer) {
        let time = Self.now()
        if CMTimeGetSeconds(time - secondBegan) >= 1 {
            sentLastSecond = sentThisSecond
            sentThisSecond = 0
            secondBegan = time
        }
        sentThisSecond += 1
        if showsFrameRate {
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
        if !gotNewPicture, let latest {
            send(latest)
        }
        gotNewPicture = false
    }

    private static func now() -> CMTime {
        CMClockGetTime(CMClockGetHostTimeClock())
    }

    // MARK: - What and how

    private static func configuration(_ frame: PictureFrame, _ framesPerSecond: Int) -> SCStreamConfiguration {
        let configuration = SCStreamConfiguration()
        configuration.width = Int(PictureFrame.gogglesSize.width)
        configuration.height = Int(PictureFrame.gogglesSize.height)
        configuration.minimumFrameInterval = CMTime(value: 1, timescale: CMTimeScale(framesPerSecond))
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
                throw CaptureFailure.targetMissing("window \(id) is not open any more")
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
