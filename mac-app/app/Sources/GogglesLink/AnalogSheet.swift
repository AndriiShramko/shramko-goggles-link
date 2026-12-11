import GogglesLinkCore
import SwiftUI

/// The sister project: analog FPV video in the goggles. What it can do today and how to help; nothing
/// of it is in this app. The facts are those of its README and of its release page (11 December 2026).
struct AnalogSheet: View {
    let onClose: () -> Void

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
                Fact(text: "Only Goggles 3 with firmware 01.00.1400.")
                Fact(text: """
                    It starts from a Windows PC. Help us bring it to the Mac: you can begin without goggles.
                    """)
            }
            Label {
                Text("Do not fly with it. The picture can stop at any moment.")
                    .font(.callout.weight(.medium)).fixedSize(horizontal: false, vertical: true)
            } icon: {
                Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(.orange).accessibilityHidden(true)
            }
            .panel(tint: .orange, padding: 10)
            DoorGrid {
                GridRow {
                    DoorCard(title: "Start it on a Mac", detail: "The Mac task. No goggles needed to begin.",
                             link: .analogOnMac)
                    DoorCard(title: "I want to help", detail: "Say hello and pick something", link: .analogJoin)
                }
                GridRow {
                    DoorCard(title: "The project", detail: "What works and what does not", link: .analogProject)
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
