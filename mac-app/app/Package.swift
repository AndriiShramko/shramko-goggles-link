// swift-tools-version: 6.0
// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
import PackageDescription

let package = Package(
    name: "GogglesLink",
    platforms: [.macOS(.v14)],
    targets: [
        // Pure logic: events, state, settings, tool lookup. No AppKit, fully unit-tested.
        .target(name: "GogglesLinkCore"),
        .executableTarget(name: "GogglesLink", dependencies: ["GogglesLinkCore"]),
        // Screen capture helper the backend starts in place of ffmpeg (backend/gl_capture.py).
        .executableTarget(name: "gl-capture", dependencies: ["GogglesLinkCore"]),
        .testTarget(name: "GogglesLinkCoreTests", dependencies: ["GogglesLinkCore"]),
        .testTarget(name: "GogglesLinkAppTests", dependencies: ["GogglesLink", "GogglesLinkCore"]),
    ],
    swiftLanguageModes: [.v6]
)
