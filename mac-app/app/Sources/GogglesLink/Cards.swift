import GogglesLinkCore
import SwiftUI

/// A boxed notice with an icon: used for the things the user has to act on.
private struct Card<Content: View>: View {
    let symbol: String
    let tint: Color
    @ViewBuilder let content: Content

    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: symbol).font(.title3).foregroundStyle(tint).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 6) { content }
            Spacer(minLength: 0)
        }
        .panel(tint: tint)
    }
}

/// Lists what is missing on this Mac and the command that installs it.
struct SystemCheckCard: View {
    let model: AppModel

    var body: some View {
        Card(symbol: "wrench.and.screwdriver.fill", tint: .orange) {
            Text("System check: something is missing").font(.subheadline.weight(.semibold))
            ForEach(model.toolchain.missing, id: \.self) { tool in
                HStack {
                    Text(verbatim: "• \(Guidance.name(of: tool))")
                    if let command = Guidance.installCommand(for: tool) {
                        Text(command).font(.system(.caption, design: .monospaced)).textSelection(.enabled)
                        Button {
                            NSPasteboard.general.clearContents()
                            NSPasteboard.general.setString(command, forType: .string)
                        } label: {
                            Image(systemName: "doc.on.doc")
                        }
                        .buttonStyle(.borderless)
                        .accessibilityLabel("Copy command")
                    } else {
                        Text("missing from the app bundle – rebuild the app").font(.caption).foregroundStyle(.secondary)
                    }
                }
                .font(.callout)
            }
            Text("Run the commands in Terminal. The app detects the installation on its own.")
                .font(.caption).foregroundStyle(.secondary)
        }
    }
}

struct ScreenRecordingCard: View {
    let model: AppModel

    var body: some View {
        Card(symbol: "rectangle.dashed.badge.record", tint: .blue) {
            Text("Allow screen recording").font(.subheadline.weight(.semibold))
            Text("""
                To show your screen in the goggles, Shramko Goggles Link needs the “Screen Recording” permission. \
                The picture only goes to the goggles over the USB cable.
                """)
                .font(.callout).fixedSize(horizontal: false, vertical: true)
            HStack {
                Button("Open System Settings", action: SystemProbes.openScreenRecordingSettings)
                Button("Restart app", action: SystemProbes.relaunch)
            }
            .controlSize(.small)
            Text("Turn on “Shramko Goggles Link” there, then restart the app – the permission only applies afterwards.")
                .font(.caption).foregroundStyle(.secondary)
        }
    }
}

/// The source is one window and it is minimised or hidden. Goes away by itself.
struct WindowAwayCard: View {
    var body: some View {
        Card(symbol: "macwindow", tint: .orange) {
            Text("The chosen window is minimised or hidden, so the goggles see nothing. Bring it back.")
                .font(.callout).fixedSize(horizontal: false, vertical: true)
        }
        .accessibilityElement(children: .combine)
    }
}

struct ProblemCard: View {
    let problem: SessionProblem

    var body: some View {
        let help = Guidance.help(forErrorCode: problem.code)
        Card(symbol: "exclamationmark.triangle.fill", tint: .orange) {
            Text(help.advice).font(.callout).fixedSize(horizontal: false, vertical: true)
            Text(problem.text)
                .font(.system(.caption, design: .monospaced))
                .foregroundStyle(.secondary)
                .textSelection(.enabled)
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}
