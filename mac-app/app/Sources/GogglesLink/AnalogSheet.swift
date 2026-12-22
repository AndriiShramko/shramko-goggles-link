import GogglesLinkCore
import SwiftUI

/// The sister project: analog FPV video in the goggles. What it can do today and how to help; nothing
/// of it is in this app. The facts are those of its README and of its release page (11 December 2026).
struct AnalogSheet: View {
    let onClose: () -> Void
    /// The helper's analog command (AppModel.analogCommand); nil: the panel says the helper is missing.
    var command: BackendCommand?
    var texts: AnalogTexts = .bundled()

    private static let width: CGFloat = 480

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack(spacing: 8) {
                Text("Analog FPV in your goggles").font(Theme.headline)
                Badge(text: "NEW", tint: Theme.accent)
            }
            Text("""
                We have seen live analog video from a drone in DJI Goggles 3, received by the goggles' own radio. \
                It is a separate open project, not part of this app.
                """)
                .fixedSize(horizontal: false, vertical: true)
            VStack(alignment: .leading, spacing: 8) {
                SectionTitle(text: "Where it stands today")
                Fact(text: """
                    A third alpha for the bench. The picture is clean up close but black and white, in one \
                    eyepiece, it splits into lagging bands on fast turns, and nobody has measured the delay yet. At your own risk.
                    """)
                Fact(text: """
                    DJI Goggles 3, and DJI Goggles N3 and Goggles 2 when the signed analog channel lists them \
                    (experimental).
                    """)
            }
            AnalogPanelView(command: command, texts: texts)
            Label {
                Text("Do not fly with it. The picture can stop at any moment.")
                    .font(.callout.weight(.medium)).fixedSize(horizontal: false, vertical: true)
            } icon: {
                Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(.orange).accessibilityHidden(true)
            }
            .panel(tint: .orange, padding: 10)
            DoorGrid {
                GridRow {
                    DoorCard(title: "I want to help", detail: "Say hello and pick something", link: .analogJoin)
                    DoorCard(title: "The project", detail: "What works and what does not", link: .analogProject)
                }
                GridRow {
                    DoorCard(title: "Tasks", detail: "Everything that is open", link: .analogTasks)
                }
            }
            SheetDone(onClose: onClose)
        }
        .padding(24)
        .frame(width: Self.width)
        .background(Theme.background)
    }
}
