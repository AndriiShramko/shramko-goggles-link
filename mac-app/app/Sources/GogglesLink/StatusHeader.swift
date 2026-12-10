import GogglesLinkCore
import SwiftUI

/// Top of the window: a coloured tile, what is going on in one line, and what to do about it.
struct StatusHeader: View {
    let model: AppModel

    var body: some View {
        HStack(alignment: .top, spacing: 16) {
            ConnectionIcon(isConnected: isConnected)
            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 8) {
                    StatusBadge(text: badge, tint: tint, isLive: model.snapshot.isStreaming)
                    if isSettingUp {
                        ProgressView().controlSize(.small)
                    }
                }
                Text(title).font(Theme.headline)
                    .fixedSize(horizontal: false, vertical: true)
                if let detail {
                    Text(detail).font(.callout).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if let device = model.snapshot.device, let firmware = device.firmware {
                    Label("\(deviceName(device)) · Firmware \(firmware)", systemImage: "cpu")
                        .font(.caption).foregroundStyle(.secondary)
                }
            }
        }
        // A fixed height: the text changes with every step of the setup, and the picture below
        // must not jump (nor the window resize) each time.
        .frame(maxWidth: .infinity, minHeight: Self.height, alignment: .topLeading)
    }

    private static let height: CGFloat = 104

    /// The goggles are there: seen on USB, or already talking to the app.
    private var isConnected: Bool {
        model.isGogglesConnected
    }

    private func deviceName(_ device: DeviceInfo) -> String {
        device.model ?? String(localized: "DJI goggles")
    }

    private var isSettingUp: Bool {
        model.snapshot.isRunning && !model.snapshot.isStreaming
    }

    private var title: String {
        switch model.snapshot.phase {
        case .running(let state):
            return Guidance.status(for: state, kind: model.snapshot.kind)
        case .failed(let problem):
            return Guidance.help(forErrorCode: problem.code).title
        case .finished:
            return model.snapshot.kind == .uninstall
                ? String(localized: "Receiver removed")
                : String(localized: "Stopped")
        case .idle:
            return model.djiDeviceOnUSB
                ? String(localized: "DJI device detected on USB")
                : String(localized: "No goggles detected on USB")
        }
    }

    private var detail: String? {
        switch model.snapshot.phase {
        case .running(let state):
            return Guidance.hint(for: state)
        case .failed:
            return nil
        case .finished:
            return model.snapshot.kind == .uninstall
                ? String(localized: "Switch the goggles off and on now to leave service mode.")
                : String(localized: """
                    The goggles show the DJI view again. Service mode ends when the goggles are switched off.
                    """)
        case .idle:
            return model.djiDeviceOnUSB
                ? String(localized: "Ready. Whether it is a DJI Goggles 3 is checked at start.")
                : String(localized: "You can start anyway – the app waits until the goggles appear.")
        }
    }

    private var badge: String {
        switch model.snapshot.phase {
        case .running(.streaming): return String(localized: "Live")
        case .running: return String(localized: "Running")
        case .failed: return String(localized: "Problem")
        case .finished: return String(localized: "Done")
        case .idle: return model.djiDeviceOnUSB ? String(localized: "Ready") : String(localized: "Waiting")
        }
    }

    private var tint: Color {
        switch model.snapshot.phase {
        case .failed: return .orange
        case .running(.streaming): return .green
        case .running: return .blue
        case .finished: return .gray
        case .idle: return model.djiDeviceOnUSB ? Theme.accent : .gray
        }
    }
}

/// The app's icon with a status light on its corner: green and softly blinking while the goggles
/// are connected, red while they are not.
private struct ConnectionIcon: View {
    let isConnected: Bool

    private static let size: CGFloat = 60
    private static let light: CGFloat = 13
    /// The app's own icon; in a development or test run, the one in the folder GL_DEV_ROOT names.
    @MainActor private static let icon: NSImage = {
        let devRoot = ProcessInfo.processInfo.environment["GL_DEV_ROOT"]
        let file = devRoot.map { URL(fileURLWithPath: $0).appendingPathComponent("AppIcon.icns") }
        return file.flatMap { NSImage(contentsOf: $0) } ?? NSApplication.shared.applicationIconImage
    }()

    var body: some View {
        let colour: Color = isConnected ? .green : .red
        Image(nsImage: Self.icon)
            .resizable()
            .interpolation(.high)
            .frame(width: Self.size, height: Self.size)
            .overlay(alignment: .topTrailing) {
                Image(systemName: "circle.fill")
                    .font(.system(size: Self.light))
                    .foregroundStyle(colour)
                    .symbolEffect(.pulse, options: .repeating, isActive: isConnected)
                    .background(Theme.background, in: Circle().inset(by: -2.5))
                    .shadow(color: colour.opacity(0.7), radius: 4)
                    .offset(x: -1, y: 3)
            }
            .accessibilityElement()
            .accessibilityLabel(isConnected ? Text("Goggles connected") : Text("Goggles not connected"))
    }
}

/// A small coloured capsule naming the state; its dot blinks softly while the picture is live.
private struct StatusBadge: View {
    let text: String
    let tint: Color
    let isLive: Bool

    var body: some View {
        HStack(spacing: 5) {
            Image(systemName: "circle.fill").font(.system(size: 6))
                .symbolEffect(.pulse, options: .repeating, isActive: isLive)
            Text(text).font(.caption.weight(.semibold))
        }
        .padding(.horizontal, 8)
        .padding(.vertical, 3)
        .foregroundStyle(tint)
        .background(tint.opacity(0.14), in: Capsule())
        .accessibilityElement(children: .combine)
    }
}
