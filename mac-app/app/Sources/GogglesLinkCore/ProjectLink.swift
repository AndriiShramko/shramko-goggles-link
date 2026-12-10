import Foundation

/// Every page of the project the window opens. Fixed addresses on GitHub, and one invite to the Discord server;
/// nothing from the network.
public enum ProjectLink: String, CaseIterable, Sendable {
    case author = "https://github.com/AndriiShramko"
    // Join in
    case startHere = "https://github.com/AndriiShramko/shramko-goggles-link/discussions/55"
    case macTasks = "https://github.com/AndriiShramko/shramko-goggles-link/issues/58"
    case contributing = "https://github.com/AndriiShramko/shramko-goggles-link/blob/main/CONTRIBUTING.md"
    case roadmap = "https://github.com/AndriiShramko/shramko-goggles-link/discussions/18"
    /// GitHub's own count of who did how much.
    case ranking = "https://github.com/AndriiShramko/shramko-goggles-link/graphs/contributors"
    /// The Discord server: the same invite as in the Windows program (tests/test_discord.py).
    case discord = "https://discord.gg/PLACEHOLDER"
    // Goggles → Mac
    case whatYourMacSees = "https://github.com/AndriiShramko/shramko-goggles-link/issues/263"
    case recorder = "https://github.com/AndriiShramko/shramko-goggles-link/issues/262"
    case player = "https://github.com/AndriiShramko/shramko-goggles-link/issues/264"
    case receivePlan = "https://github.com/AndriiShramko/shramko-goggles-link/blob/main/docs/goggles-to-device/PLAN.md"
    case receivePrompt =
        "https://github.com/AndriiShramko/shramko-goggles-link/blob/main/docs/goggles-to-device/AGENT_PROMPT.md"
    // Analog FPV
    case analogProject = "https://github.com/AndriiShramko/shramko-analog-fpv-link"
    case analogTasks = "https://github.com/AndriiShramko/shramko-analog-fpv-link/issues"
    case analogJoin = "https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/28"
    case analogOnMac = "https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/29"

    public var url: URL {
        guard let url = URL(string: rawValue) else { preconditionFailure("not an address: \(rawValue)") }
        return url
    }
}
