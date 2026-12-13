// swift-tools-version:5.10
// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// Issue #264 candidate: a native macOS player and recorder for the goggles' H.264 picture,
// driven by a synthetic Annex-B stream (file or pipe), independent of USB transport (#262).
//
// A separate package on purpose: the main app package (mac-app/app) declares
// swift-tools-version 6.0, and this development machine only has the Command Line Tools
// (Swift 5.10, no Xcode). Moving these files into mac-app/app later is mechanical; the
// sources avoid anything that would not survive the Swift 6 language mode unchanged.
import PackageDescription

let package = Package(
    name: "GogglesLinkPlayback",
    platforms: [.macOS(.v14)],
    targets: [
        // Player (Player.swift) and recorder (Recorder.swift) live as separate files, as the
        // maintainer asked; the parser, sample builder and decoder are the shared plumbing.
        .target(name: "GogglesLinkPlayback"),
        .executableTarget(name: "gl-player", dependencies: ["GogglesLinkPlayback"]),
    ]
)
