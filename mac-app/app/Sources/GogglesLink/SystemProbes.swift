import AppKit
import CoreGraphics
import Foundation
import IOKit
import os

/// Read-only looks at the Mac: is a DJI device on USB, may the screen be recorded, which displays exist.
enum SystemProbes {
    static let djiVendorID = 0x2CA3
    private static let maxDisplays: UInt32 = 16
    private static let logger = Logger(subsystem: "app.goggleslink.mac", category: "system")

    /// True when any DJI USB device is attached. Only the USB registry is read; nothing is opened
    /// or sent. Whether it is a Goggles 3 is decided later by the backend.
    static func djiDeviceOnUSB() -> Bool {
        guard let matching = IOServiceMatching("IOUSBHostDevice") else { return false }
        (matching as NSMutableDictionary)["idVendor"] = djiVendorID
        var iterator: io_iterator_t = 0
        guard IOServiceGetMatchingServices(kIOMainPortDefault, matching, &iterator) == KERN_SUCCESS else {
            return false
        }
        defer { IOObjectRelease(iterator) }
        let service = IOIteratorNext(iterator)
        guard service != 0 else { return false }
        IOObjectRelease(service)
        return true
    }

    static func screenRecordingAllowed() -> Bool {
        CGPreflightScreenCaptureAccess()
    }

    /// Shows the system prompt once per app; later calls only return the current answer.
    @discardableResult
    static func requestScreenRecording() -> Bool {
        CGRequestScreenCaptureAccess()
    }

    /// Quits the app and opens it again a moment later: macOS applies a new Screen Recording
    /// permission only to a freshly started app. The path travels as an argument, not as shell text.
    @MainActor
    static func relaunch() {
        let reopen = Process()
        reopen.executableURL = URL(fileURLWithPath: "/bin/sh")
        reopen.arguments = ["-c", "sleep 1; /usr/bin/open \"$0\"", Bundle.main.bundlePath]
        do {
            try reopen.run()
        } catch {
            logger.error("relaunch not started: \(error.localizedDescription, privacy: .public)")
            return
        }
        NSApplication.shared.terminate(nil)
    }

    static func openScreenRecordingSettings() {
        let address = "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"
        if let url = URL(string: address) {
            NSWorkspace.shared.open(url)
        }
    }

    /// Displays in the order of CGGetActiveDisplayList, which is the order ffmpeg's AVFoundation
    /// input numbers its "Capture screen N" devices.
    @MainActor
    static func displays() -> [DisplayInfo] {
        var ids = [CGDirectDisplayID](repeating: 0, count: Int(maxDisplays))
        var count: UInt32 = 0
        guard CGGetActiveDisplayList(maxDisplays, &ids, &count) == .success else { return [] }
        let names = Dictionary(uniqueKeysWithValues: NSScreen.screens.compactMap { screen -> (CGDirectDisplayID, String)? in
            let key = NSDeviceDescriptionKey("NSScreenNumber")
            guard let number = screen.deviceDescription[key] as? NSNumber else { return nil }
            return (CGDirectDisplayID(number.uint32Value), screen.localizedName)
        })
        return ids.prefix(Int(count)).enumerated().map { index, id in
            DisplayInfo(index: index, name: names[id] ?? String(localized: "Screen \(index + 1)"),
                        width: CGDisplayPixelsWide(id), height: CGDisplayPixelsHigh(id),
                        isMain: CGDisplayIsMain(id) != 0)
        }
    }
}

struct DisplayInfo: Identifiable, Equatable {
    let index: Int
    let name: String
    let width: Int
    let height: Int
    let isMain: Bool

    var id: Int { index }

    var label: String {
        let size = "\(name) (\(width) × \(height))"
        return isMain ? String(localized: "\(size) – main display") : size
    }
}
